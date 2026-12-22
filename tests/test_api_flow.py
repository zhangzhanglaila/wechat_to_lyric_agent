import json
import os

import pytest

import backend.services.generator as generator
from backend.schemas.generate import GenerateRequest
from backend.services.chat_parser import analyze_chat
from backend.services.demo_data import demo_lyric_payload
from backend.services.llm_client import LLMError
from backend.services.singer import stream_sing_async
from backend.schemas.sing import SingRequest


CHAT_TEXT = open("examples/example_chat.txt", encoding="utf-8").read()


def _good_payload():
    summary = analyze_chat(open("examples/example_chat.txt", encoding="utf-8").read())
    return demo_lyric_payload("lyrics", "douyin_sad", summary)


async def _collect(async_gen):
    events = []
    async for evt in async_gen:
        events.append(evt)
    return events


@pytest.mark.asyncio
async def test_generate_stream_demo_mode(monkeypatch):
    monkeypatch.setattr(generator, "_demo_mode", lambda: True)
    req = GenerateRequest(text=CHAT_TEXT, mode="lyrics", style="douyin_sad")
    events = await _collect(generator.stream_generate_async(req))
    steps = [e["step"] for e in events]
    assert "parse" in steps and "final" in steps
    final = events[-1]
    assert final["step"] == "final"
    data = final["data"]
    assert data["path"] == "demo"
    assert data["title"]
    assert data["lyric_text"]
    assert data["sections"]
    assert data["lrc"].startswith("[00:00.00]")
    assert data["chat_summary"]["message_count"] == 33
    assert data["optimized_score"] > 0


@pytest.mark.asyncio
async def test_generate_stream_empty_input(monkeypatch):
    monkeypatch.setattr(generator, "_demo_mode", lambda: True)
    req = GenerateRequest(text="   ", mode="lyrics")
    events = await _collect(generator.stream_generate_async(req))
    assert events[-1]["step"] == "error"
    assert events[-1]["data"]["code"] == "EMPTY_INPUT"


@pytest.mark.asyncio
async def test_generate_stream_topic_input_no_summary(monkeypatch):
    monkeypatch.setattr(generator, "_demo_mode", lambda: True)
    req = GenerateRequest(text="毕业季告别", mode="lyrics", style="pop")
    events = await _collect(generator.stream_generate_async(req))
    final = events[-1]
    assert final["step"] == "final"
    assert final["data"]["chat_summary"] is None


class _FakeClient:
    def __init__(self, payload, judge=None):
        self.payload = payload
        self.judge = judge

    async def stream(self, system, user, temperature=0.75, timeout=None):
        raw = json.dumps(self.payload, ensure_ascii=False)
        for i in range(0, len(raw), 30):
            yield raw[i:i + 30]

    async def complete(self, system, user, temperature=0.75, timeout=None, max_tokens=None):
        if self.judge and "选出最适合" in user:
            return json.dumps(self.judge, ensure_ascii=False)
        return json.dumps(self.payload, ensure_ascii=False)


@pytest.mark.asyncio
async def test_generate_simple_with_fake_llm(monkeypatch):
    fake = _FakeClient(_good_payload())
    monkeypatch.setattr(generator, "_demo_mode", lambda: False)
    monkeypatch.setattr(generator, "get_client", lambda: fake)
    req = GenerateRequest(text=CHAT_TEXT, mode="lyrics", style="douyin_sad")
    events = await _collect(generator.stream_generate_async(req))
    steps = [e["step"] for e in events]
    assert steps.count("token") > 0
    final = events[-1]
    assert final["step"] == "final"
    assert final["data"]["title"] == "樱花与白裙"
    assert final["data"]["optimized_score"] == 1.0
    # 增量的 token 应包含歌词行内容（partial_text 可能截掉行首符号）
    first_token = next(e for e in events if e["step"] == "token")
    first_line = _good_payload()["sections"][0]["lines"][0]
    assert "写了又删" in first_token["data"]["partial_text"] or first_line[:6] in first_token["data"]["partial_text"]


@pytest.mark.asyncio
async def test_generate_advanced_with_fake_llm(monkeypatch):
    payload = _good_payload()
    judge = {
        "scores": [
            {"index": 1, "hook": 8, "imagery": 9, "fit": 9, "craft": 8, "total": 34},
            {"index": 2, "hook": 7, "imagery": 8, "fit": 8, "craft": 7, "total": 30},
        ],
        "best": 1,
        "reason": "候选1更有画面",
    }
    fake = _FakeClient(payload, judge)
    monkeypatch.setattr(generator, "_demo_mode", lambda: False)
    monkeypatch.setattr(generator, "get_client", lambda: fake)
    req = GenerateRequest(text=CHAT_TEXT, mode="lyrics", style="douyin_sad", advanced_mode=True, candidates=2)
    events = await _collect(generator.stream_generate_async(req))
    steps = [e["step"] for e in events]
    assert steps.count("candidate") == 2
    assert "rank" in steps
    final = events[-1]
    assert final["data"]["path"] == "advanced"
    assert len(final["data"]["candidates"]) == 2
    assert final["data"]["explanation"]["judge_reason"] == "候选1更有画面"


@pytest.mark.asyncio
async def test_generate_llm_error_is_sanitized(monkeypatch):
    class _Boom:
        async def stream(self, *a, **kw):
            raise LLMError("LLM 鉴权失败", code="LLM_AUTH_ERROR")
            yield  # pragma: no cover

    monkeypatch.setattr(generator, "_demo_mode", lambda: False)
    monkeypatch.setattr(generator, "get_client", lambda: _Boom())
    req = GenerateRequest(text=CHAT_TEXT, mode="lyrics")
    events = await _collect(generator.stream_generate_async(req))
    assert events[-1]["step"] == "error"
    assert events[-1]["data"]["code"] == "LLM_AUTH_ERROR"


@pytest.mark.asyncio
async def test_sing_stream_full_and_vocal_only(tmp_path):
    from backend.config import get_settings

    settings = get_settings()
    lyrics = "樱花开了 你没来\n白裙子 还停在脑海\n说好的 永远都在\n怎么就散成尘埃"
    for mode in ("full", "vocal_only"):
        req = SingRequest(lyrics=lyrics, style="douyin_sad", mode=mode)
        events = await _collect(stream_sing_async(req))
        steps = [e["step"] for e in events]
        assert "melody" in steps and "final" in steps, events
        final = events[-1]["data"]
        assert final["audio_url"].startswith("/api/sing/audio/")
        assert final["duration"] > 0
        # 清理测试生成的音频
        try:
            for name in (final["filename"], os.path.basename(final.get("audio_path", ""))):
                p = settings.sing_output_path / name
                if p.exists():
                    p.unlink()
        except Exception:
            pass

