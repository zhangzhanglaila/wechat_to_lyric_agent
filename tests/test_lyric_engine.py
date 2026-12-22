import json

import pytest

from backend.services.chat_parser import analyze_chat
from backend.services.lyric_engine import (
    BANNED_CLICHES,
    build_lyric_messages,
    build_rewrite_prompt,
    check_rhyme,
    evaluate_quality,
    extract_hook,
    extract_json_object,
    extract_partial_lines,
    generate_lyrics,
    normalize_payload,
    parse_judge,
    double_rhyme_rate,
    resolve_rhyme_mode,
    select_fewshot,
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


def test_rhyme_modes_even_all_aabb_abab():
    even_lines = ["樱花开了 你没来", "白裙子 还停在脑海", "说好的 永远都在", "怎么就散成尘埃"]
    ok, rate = check_rhyme(even_lines, "even")
    assert ok and rate == 1.0
    # 句句押（rap 模式）：奇数行不押韵 -> 押韵率不足
    mixed = ["我假装一点都不在意", "白裙子 还停在脑海", "相册翻到 那一页樱花", "怎么就散成尘埃"]
    ok_even, rate_even = check_rhyme(mixed, "even")
    ok_all, rate_all = check_rhyme(mixed, "all")
    assert ok_even and rate_even == 1.0
    assert rate_all < 0.75

    # AABB：前两行押 ai（来/海），后两行押 an（年/面）不押（花/去）
    aabb_half = ["樱花开了 你没来", "白裙子 还停在脑海", "相册翻到 那一页樱花", "一句一句 都写成了过去"]
    ok_aabb, rate_aabb = check_rhyme(aabb_half, "aabb")
    assert rate_aabb == 0.5
    ok_aabb2, rate_aabb2 = check_rhyme(["樱花开了 你没来", "白裙子 还停在脑海", "说好的 永远都在", "怎么就散成尘埃"], "aabb")
    assert ok_aabb2 and rate_aabb2 == 1.0

    # ABAB：1-3、2-4
    abab = ["我说爱你不后悔", "你说我们不配", "流过泪也不后退", "可是爱已太贵"]
    _, rate_abab = check_rhyme(abab, "abab")
    assert rate_abab >= 0.5
    assert check_rhyme(["x", "y"], "free") == (True, 1.0)


def test_resolve_rhyme_mode_and_prompt_rules():
    assert resolve_rhyme_mode("rap") == "all"
    assert resolve_rhyme_mode("classical") == "aabb"
    assert resolve_rhyme_mode("folk") == "even"
    assert resolve_rhyme_mode("modern", "poem") == "free"

    _, rap_user = build_lyric_messages("x", None, "rap")
    assert "句句押韵" in rap_user
    assert "双押" in rap_user
    _, poem_user = build_lyric_messages("x", None, "classical", mode="poem")
    assert "自由押韵" in poem_user
    _, sad_user = build_lyric_messages("x", None, "douyin_sad")
    assert "偶数行尾字押韵" in sad_user
    _, chat_user = build_lyric_messages("x", _summary(), "douyin_sad")
    assert "关系：" in chat_user
    assert "恋人" in chat_user


def test_per_style_fewshot_selection():
    assert "出租屋" in select_fewshot("rap", "lyrics")
    assert "行李箱" in select_fewshot("folk", "lyrics")
    assert "操场" in select_fewshot("pop", "lyrics")
    assert "站台" in select_fewshot("modern", "poem")
    assert "樱花与白裙" in select_fewshot(None, "lyrics")
    assert "樱花与白裙" in select_fewshot("douyin_sad", "lyrics")


def test_normalize_payload_keeps_story():
    raw = {
        "title": "t",
        "story": {"relationship": "恋人", "turning_point": "车站告别", "ending": "回程", "extra": "x"},
        "sections": [{"type": "verse", "lines": ["第一行歌词", "第二行歌词"]}],
    }
    payload = normalize_payload(raw, "lyrics", "rap", None, "")
    assert payload["story"] == {"relationship": "恋人", "turning_point": "车站告别", "ending": "回程"}


def test_rap_validation_uses_all_rhyme_and_double_rhyme_score():
    rap_payload = {
        "title": "出租屋的月亮",
        "sections": [
            {"type": "verse", "lines": ["出租屋的灯 亮到凌晨三点半", "泡面泡软 我的脾气和晚饭", "合同签完 才发现是坑我半年", "他们说熬过今晚 明天就会变"]},
            {"type": "chorus", "lines": ["出租屋的月亮 照着我这摊", "口袋比脸干净 心气却没断", "别人怎么看我 我懒得去管", "熬过今晚 明天就得算"]},
            {"type": "chorus", "lines": ["出租屋的月亮 照着我这摊", "口袋比脸干净 心气却没断", "别人怎么看我 我懒得去管", "熬过今晚 明天就得算"]},
        ],
    }
    issues = validate_payload(rap_payload, "lyrics", None, "rap")
    assert not any("押韵" in x for x in issues), issues
    score, details = evaluate_quality(rap_payload, "lyrics", None, "rap")
    assert "double_rhyme" in details
    assert score <= 1.0


def test_double_rhyme_rate():
    # 放弃(fang qi) / 忘记(wang ji)：ang + i 两字都押
    lines = ["我从未想过要放弃", "可就是没有办法忘记"]
    assert double_rhyme_rate(lines) == 1.0
    assert double_rhyme_rate(["完全无关的一句", "另外完全不同的话"]) == 0.0


def test_rhyme_groups_follow_thirteen_rhymes():
    from backend.services.lyric_validation import RHYME_GROUPS, _normalize_rhyme, _rhyme_of

    # 发花辙：花/家/沙（a/ia/ua）互押
    assert {_normalize_rhyme(_rhyme_of(c)) for c in "花家沙"} == {"发花"}
    # 言前辙：天/年/先/元（ian/uan/üan）互押，山（an）也在同辙
    assert {_normalize_rhyme(_rhyme_of(c)) for c in "天年先元山"} == {"言前"}
    # 江阳辙：想/光/长（iang/uang/ang）互押，与言前辙不同
    assert {_normalize_rhyme(_rhyme_of(c)) for c in "想光长"} == {"江阳"}
    # 中东辙：风/星/红/中/用（eng/ing/ong/iong）
    assert {_normalize_rhyme(_rhyme_of(c)) for c in "风星红中用"} == {"中东"}
    # 怀来（来/外）、灰堆（杯/泪/水）、遥条（桥/条/笑）、由求（秋/楼/收）
    assert {_normalize_rhyme(_rhyme_of(c)) for c in "来外"} == {"怀来"}
    assert {_normalize_rhyme(_rhyme_of(c)) for c in "杯泪水"} == {"灰堆"}
    assert {_normalize_rhyme(_rhyme_of(c)) for c in "桥条笑"} == {"遥条"}
    assert {_normalize_rhyme(_rhyme_of(c)) for c in "秋楼收"} == {"由求"}
    # 衣期（西/鱼/二）、姑苏（书/木/湖）、乜斜（雪/月/姐）、梭波（歌/波/火）
    assert {_normalize_rhyme(_rhyme_of(c)) for c in "西鱼二"} == {"衣期"}
    assert {_normalize_rhyme(_rhyme_of(c)) for c in "书木湖"} == {"姑苏"}
    assert {_normalize_rhyme(_rhyme_of(c)) for c in "雪月姐"} == {"乜斜"}
    assert {_normalize_rhyme(_rhyme_of(c)) for c in "歌波火"} == {"梭波"}
    # 表外输入保留原值且不抛异常
    assert _normalize_rhyme("") == ""
    assert _normalize_rhyme("xyz") == "xyz"
    # 十三辙共 13 组，且每组至少 1 个韵母
    assert len(RHYME_GROUPS) == 13
    assert all(finals for finals in RHYME_GROUPS.values())
    # 天/年 与 风/星 不同辙 → 押韵检查应判定不押
    ok, rate = check_rhyme(["我们走过那条街", "风吹过我的耳边"], "all")
    assert rate < 1.0 or ok is False
