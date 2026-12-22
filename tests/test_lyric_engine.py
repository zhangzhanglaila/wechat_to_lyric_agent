import json

import pytest

from backend.services.chat_parser import analyze_chat
from backend.services.lyric_engine import (
    BANNED_CLICHES,
    build_judge_prompt,
    build_lyric_messages,
    build_rewrite_prompt,
    check_rhyme,
    evaluate_quality,
    extract_hook,
    extract_json_object,
    extract_partial_lines,
    flatten_sections,
    generate_lyrics,
    normalize_payload,
    parse_judge,
    to_lrc,
    to_plain_text,
    validate_payload,
)


GOOD_PAYLOAD = {
    "title": "樱花与白裙",
    "style": "douyin_sad",
    "bpm": 92,
    "emotion": "warmth",
    "sections": [
        {"type": "intro", "lines": ["咖啡店 靠窗的座位", "你穿着白裙 低下头笑"]},
        {"type": "verse", "lines": ["你说我紧张得 话都说不清", "我只好把喜欢 藏进那杯拿铁", "拉钩上吊 一百年不许变", "你说这是 我们说好的永远"]},
        {"type": "pre_hook", "lines": ["可后来 消息停在了那天"]},
        {"type": "chorus", "lines": ["樱花开了 你没来", "白裙子 还停在脑海", "说好的 永远都在", "怎么就散成尘埃"]},
        {"type": "verse", "lines": ["相册翻到 那一页樱花", "我们说好 要一起看日出", "现在只剩 聊天框里的话", "一句一句 都成了昨天"]},
        {"type": "chorus", "lines": ["樱花开了 你没来", "白裙子 还停在脑海", "说好的 永远都在", "怎么就散成尘埃"]},
        {"type": "outro", "lines": ["下次樱花 开的时候", "就当我 替你去了吧"]},
    ],
}


def _summary():
    text = open("examples/example_chat.txt", encoding="utf-8").read()
    return analyze_chat(text)


def test_extract_json_object_handles_fence_and_trailing_comma():
    raw = '```json\n{"title": "x", "sections": [],}\n```'
    obj = extract_json_object(raw)
    assert obj == {"title": "x", "sections": []}


def test_extract_json_object_invalid_returns_none():
    assert extract_json_object("不是 JSON") is None


def test_normalize_payload_aliases_and_markers():
    raw = {
        "title": "测试",
        "sections": [
            {"type": "【主歌】", "lines": ["【主歌】第一行歌词", "2. 第二行歌词"]},
            {"type": "hook", "lines": ["副歌一句"]},
        ],
        "bpm": "88.7",
    }
    payload = normalize_payload(raw, "lyrics", "rap", _summary(), "input")
    assert payload["bpm"] == 88
    assert payload["sections"][0]["type"] == "verse"
    assert payload["sections"][0]["lines"][0] == "第一行歌词"
    assert payload["sections"][0]["lines"][1] == "第二行歌词"
    assert payload["sections"][1]["type"] == "chorus"


def test_validate_good_payload_has_no_blocking_structure_issues():
    summary = _summary()
    issues = validate_payload(GOOD_PAYLOAD, "lyrics", summary)
    # Allow derivative text checks to be lenient; structural rules must pass
    assert not any("sections" in x for x in issues)
    assert not any("副歌" in x for x in issues)
    assert not any("字数" in x for x in issues)


def test_validate_catches_missing_chorus_and_banned_cliche():
    bad = {
        "title": "x",
        "sections": [
            {"type": "verse", "lines": ["雨打湿空荡的站台", "烟灰缸堆满了烟头", "第二行歌词在这里", "第四行歌词在这里"]},
        ],
    }
    issues = validate_payload(bad, "lyrics", None)
    joined = "\n".join(issues)
    assert "副歌" in joined
    assert "套话" in joined


def test_validate_requires_material_reference():
    generic = {
        "title": "x",
        "sections": [
            {"type": "verse", "lines": ["今天天气真的很好", "我走在路上想起你", "风轻轻吹过我的脸", "太阳慢慢落下去了"]},
            {"type": "chorus", "lines": ["我在夜里想着你", "月亮代表我的心", "我在夜里想着你", "月亮带走我的心"]},
            {"type": "chorus", "lines": ["我在夜里想着你", "月亮代表我的心", "我在夜里想着你", "月亮带走我的心"]},
        ],
    }
    issues = validate_payload(generic, "lyrics", _summary())
    assert any("素材" in x for x in issues)


def test_rhyme_check_simple_cases():
    ok, rate = check_rhyme(["樱花开了 你没来", "白裙子 还停在脑海", "说好的 永远都在", "怎么就散成尘埃"])
    assert ok and rate >= 0.5
    ok2, rate2 = check_rhyme(["今天下雨了", "我吃了苹果", "明天刮风了", "你去了外地"])
    assert rate2 <= 0.5


def test_quality_score_is_bounded_and_transparent():
    summary = _summary()
    score, details = evaluate_quality(GOOD_PAYLOAD, "lyrics", summary)
    assert 0.0 <= score <= 1.0
    for key in ("structure", "line_length", "rhyme", "detail", "hook", "freshness", "total"):
        assert key in details
        assert 0.0 <= details[key] <= 1.0
    assert details["structure"] == 1.0
    assert details["freshness"] == 1.0


def test_extract_hook_prefers_first_chorus_line():
    assert extract_hook(GOOD_PAYLOAD) == "樱花开了 你没来"


def test_to_plain_text_and_lrc():
    plain = to_plain_text(GOOD_PAYLOAD)
    assert "樱花开了 你没来" in plain
    marked = to_plain_text(GOOD_PAYLOAD, with_markers=True)
    assert "【副歌】" in marked
    lrc = to_lrc(GOOD_PAYLOAD)
    assert lrc.startswith("[00:00.00]")
    assert "[00:" in lrc


def test_extract_partial_lines_from_truncated_json():
    raw = '{"title": "樱花", "sections": [{"type": "verse", "lines": ["咖啡店 靠窗的座位", "你穿着白裙'
    assert extract_partial_lines(raw) == "咖啡店 靠窗的座位"


def test_prompt_contains_material_rules_and_fewshot():
    summary = _summary()
    system, user = build_lyric_messages(
        "fake", summary, "douyin_sad", mode="lyrics", lyric_density="short", intensity=0.8
    )
    assert "只输出合法 JSON" in system
    assert "小明" in user and "小红" in user
    assert "樱花" in user
    assert "参考示例" in user
    assert BANNED_CLICHES[0] in user
    assert "JSON" in user


def test_poem_prompt_uses_poem_rules():
    system, user = build_lyric_messages("todo", None, "modern", mode="poem")
    assert "现代诗" in user
    assert "不强制押韵" in user


def test_rewrite_prompt_includes_issues():
    system, user = build_rewrite_prompt(GOOD_PAYLOAD, ["副歌（chorus）不足 2 次"], _summary(), "lyrics", "rap")
    assert "副歌（chorus）不足 2 次" in user
    assert "修正后的完整 JSON" in user


def test_parse_judge_picks_best():
    raw = json.dumps(
        {
            "scores": [
                {"index": 1, "hook": 7, "imagery": 6, "fit": 8, "craft": 6, "total": 27},
                {"index": 2, "hook": 9, "imagery": 8, "fit": 9, "craft": 8, "total": 34},
            ],
            "best": 2,
            "reason": "候选2更有画面",
        },
        ensure_ascii=False,
    )
    judged = parse_judge(raw, 2)
    assert judged["best"] == 2
    assert judged["reason"] == "候选2更有画面"


@pytest.mark.asyncio
async def test_generate_lyrics_end_to_end_with_fake_llm():
    summary = _summary()
    calls = []

    async def fake_llm(system: str, user: str, temperature: float) -> str:
        calls.append(user)
        return json.dumps(GOOD_PAYLOAD, ensure_ascii=False)

    result = await generate_lyrics(
        "input",
        summary,
        style="douyin_sad",
        mode="lyrics",
        llm_fn=fake_llm,
    )
    assert result.payload["title"] == "樱花与白裙"
    assert result.llm_calls <= 2
    assert calls
    assert "樱花开了 你没来" in result.text


@pytest.mark.asyncio
async def test_generate_lyrics_rewrites_when_invalid():
    summary = _summary()
    response = [
        json.dumps({"title": "bad", "sections": [{"type": "verse", "lines": ["只有一行"]}]}, ensure_ascii=False),
        json.dumps(GOOD_PAYLOAD, ensure_ascii=False),
    ]
    idx = {"n": 0}

    async def fake_llm(system: str, user: str, temperature: float) -> str:
        out = response[min(idx["n"], len(response) - 1)]
        idx["n"] += 1
        return out

    result = await generate_lyrics("input", summary, style="douyin_sad", mode="lyrics", llm_fn=fake_llm)
    assert result.attempted_rewrite is True
    assert result.llm_calls == 2
    assert result.payload["title"] == "樱花与白裙"
