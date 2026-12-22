import json

import pytest

import backend.api.generate as generate_api
from backend.schemas.generate import SectionRewriteRequest
from backend.services.chat_parser import analyze_chat
from backend.services.demo_data import demo_lyric_payload
from backend.services.llm_client import LLMError
from backend.services.lyric_engine import (
    apply_section_rewrite,
    build_section_rewrite_messages,
    extract_rewritten_section,
    to_plain_text,
)
from backend.services import section_rewriter


def _payload():
    summary = analyze_chat(open("examples/example_chat.txt", encoding="utf-8").read())
    return {**demo_lyric_payload("lyrics", "douyin_sad", summary), "mode": "lyrics"}


def test_build_section_rewrite_messages_contains_target_and_rules():
    payload = _payload()
    system, user = build_section_rewrite_messages(
        payload, 1, instruction="更口语化一点", preset="shorter", style="rap", mode="lyrics"
    )
    assert "只输出合法 JSON" in system
    assert "第 2 段" in user
    assert "更口语化一点" in user
    assert "更短、更凝练" in user
    assert "中文说唱" in user
    assert "句句押韵" in user
    with pytest.raises(ValueError):
        build_section_rewrite_messages(payload, 99)


def test_extract_rewritten_section_variants():
    assert extract_rewritten_section('{"sections":[{"type":"verse","lines":["一行歌词","两行歌词"]}]}') == ["一行歌词", "两行歌词"]
    assert extract_rewritten_section('{"lines":["甲行","乙行"]}') == ["甲行", "乙行"]
    assert extract_rewritten_section('```json\n["丙行","丁行"]\n```') == ["丙行", "丁行"]
    assert extract_rewritten_section("not json") is None


def test_apply_section_rewrite_syncs_all_choruses():
    payload = _payload()
    new_payload = apply_section_rewrite(payload, 1, ["改了第一行", "改了第二行"])
    assert new_payload["sections"][1]["lines"] == ["改了第一行", "改了第二行"]
    assert payload["sections"][1]["lines"] != ["改了第一行", "改了第二行"]  # 原对象未被修改
    # 改副歌 → 所有副歌同步
    chorus_idx = next(i for i, s in enumerate(payload["sections"]) if s["type"] == "chorus")
    synced = apply_section_rewrite(payload, chorus_idx, ["新副歌一", "新副歌二", "新副歌三", "新副歌四"])
    choruses = [s["lines"] for s in synced["sections"] if s["type"] == "chorus"]
    assert len(choruses) == 2 and choruses[0] == choruses[1] == ["新副歌一", "新副歌二", "新副歌三", "新副歌四"]


@pytest.mark.asyncio
async def test_rewrite_section_demo_mode(monkeypatch):
    monkeypatch.setattr(section_rewriter, "_demo_mode", lambda: True)
    payload = _payload()
    summary = analyze_chat(open("examples/example_chat.txt", encoding="utf-8").read())
    req = SectionRewriteRequest(
        lyric=payload, section_index=1, preset="keep_meaning",
        style="douyin_sad", chat_summary=summary.to_dict(),
    )
    resp = await generate_api.rewrite_section(req)
    assert resp["demo"] is True
    assert resp["title"] == "樱花与白裙"
    assert "（改写）" in resp["lyric_marked"]
    assert resp["previous_text"] == to_plain_text(payload) or "（改写）" not in resp["previous_text"]
    assert resp["optimized_score"] > 0


@pytest.mark.asyncio
async def test_rewrite_section_chorus_preset_change_hook(monkeypatch):
    monkeypatch.setattr(section_rewriter, "_demo_mode", lambda: True)
    payload = _payload()
    chorus_idx = next(i for i, s in enumerate(payload["sections"]) if s["type"] == "chorus")
    req = SectionRewriteRequest(lyric=payload, section_index=chorus_idx, preset="change_hook", style="douyin_sad")
    resp = await generate_api.rewrite_section(req)
    assert resp["hook"] == "樱花开了 你会来"
    choruses = [s["lines"] for s in resp["sections"] if s["type"] == "chorus"]
    assert choruses[0] == choruses[1]


@pytest.mark.asyncio
async def test_rewrite_section_with_fake_llm(monkeypatch):
    monkeypatch.setattr(section_rewriter, "_demo_mode", lambda: False)

    class FakeClient:
        async def complete(self, system, user, temperature=0.75, timeout=None, max_tokens=None):
            return json.dumps({"sections": [{"type": "verse", "lines": ["假模型改的第一行", "假模型改的第二行"]}]}, ensure_ascii=False)

    monkeypatch.setattr(section_rewriter, "get_client", lambda: FakeClient())
    payload = _payload()
    req = SectionRewriteRequest(lyric=payload, section_index=1, instruction="改一下", style="douyin_sad")
    resp = await generate_api.rewrite_section(req)
    assert resp["demo"] is False
    assert resp["sections"][1]["lines"] == ["假模型改的第一行", "假模型改的第二行"]
    assert resp["elapsed"] >= 0


@pytest.mark.asyncio
async def test_rewrite_section_llm_error_maps_to_http(monkeypatch):
    monkeypatch.setattr(section_rewriter, "_demo_mode", lambda: False)

    class Boom:
        async def complete(self, *a, **kw):
            raise LLMError("LLM 鉴权失败", code="LLM_AUTH_ERROR")

    monkeypatch.setattr(section_rewriter, "get_client", lambda: Boom())
    payload = _payload()
    req = SectionRewriteRequest(lyric=payload, section_index=0)
    with pytest.raises(Exception) as exc:
        await generate_api.rewrite_section(req)
    assert getattr(exc.value, "status_code", None) == 503


@pytest.mark.asyncio
async def test_rewrite_section_out_of_range(monkeypatch):
    monkeypatch.setattr(section_rewriter, "_demo_mode", lambda: True)
    payload = _payload()
    req = SectionRewriteRequest(lyric=payload, section_index=999)
    with pytest.raises(Exception) as exc:
        await generate_api.rewrite_section(req)
    assert getattr(exc.value, "status_code", None) == 400
