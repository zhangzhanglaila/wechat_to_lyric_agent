import json

import pytest

from backend.services.chat_parser import (
    analyze_chat,
    parse_any,
    parse_json,
    parse_text,
)


def test_parse_plain_speaker_text():
    text = "小明：新年快乐\n小红：记得第一次见面是在咖啡店\n小明：下周一起去看樱花吧"
    msgs = parse_text(text)
    assert [m.speaker for m in msgs] == ["小明", "小红", "小明"]
    assert msgs[1].content == "记得第一次见面是在咖啡店"


def test_parse_wechat_export_header():
    text = (
        "小明 2024-01-01 12:00:00\n"
        "新年快乐\n\n"
        "小红 2024-01-02 13:30:00\n"
        "你也是呀\n"
        "下周一起看樱花\n"
        "小明 2024-01-03 09:00:00\n"
        "说定了不许反悔\n"
    )
    msgs = parse_text(text)
    assert len(msgs) == 3
    assert msgs[0].speaker == "小明"
    assert msgs[1].content == "你也是呀\n下周一起看樱花"
    assert msgs[1].timestamp is not None


def test_parse_weflow_api_json():
    data = {
        "success": True,
        "talker": "wxid_a",
        "messages": [
            {"senderUsername": "wxid_a", "accountName": "阿明", "isSend": 0, "createTime": 1738713600, "content": "新年快乐"},
            {"senderUsername": "wxid_b", "accountName": "小美", "isSend": 1, "createTime": 1738713700, "content": "新年快乐呀"},
            {"senderUsername": "wxid_a", "accountName": "阿明", "isSend": 0, "createTime": 1738713800, "content": "明天一起吃饭吧"},
        ],
    }
    msgs = parse_json(data)
    assert len(msgs) == 3
    assert msgs[0].speaker == "阿明"
    assert msgs[1].is_send is True
    assert msgs[2].timestamp == 1738713800


def test_parse_chatlab_export_members():
    data = {
        "chatlab": {"version": "1.0"},
        "meta": {"name": "测试会话", "type": "group"},
        "members": [
            {"platformId": "wxid_1", "accountName": "老周"},
            {"platformId": "wxid_2", "accountName": "阿宁", "groupNickname": "宁宁"},
        ],
        "messages": [
            {"sender": "wxid_1", "timestamp": 1738713600, "type": "text", "content": "车要开了"},
            {"sender": "wxid_2", "timestamp": 1738713700, "type": "text", "content": "把伞带上"},
            {"sender": "wxid_1", "timestamp": 1738713800, "type": "text", "content": "不用了你留着"},
        ],
    }
    msgs = parse_any(data)
    speakers = [m.speaker for m in msgs]
    assert speakers == ["老周", "宁宁", "老周"]


def test_parse_json_string_and_media_types():
    raw = json.dumps(
        [
            {"speaker": "A", "content": "[图片]"},
            {"speaker": "B", "content": "好看"},
            {"speaker": "A", "content": "我也觉得"},
        ],
        ensure_ascii=False,
    )
    msgs = parse_any(raw)
    assert msgs[0].msg_type == "image"
    assert msgs[1].msg_type == "text"


def test_analyze_summary_extracts_material():
    text = open("examples/example_chat.txt", encoding="utf-8").read()
    summary = analyze_chat(text)
    assert summary.message_count == 33
    assert [p["name"] for p in summary.participants] == ["小明", "小红"]
    assert summary.keywords
    assert summary.golden_lines
    assert summary.last_message
    assert summary.emotion in summary.emotion_scores
    block = summary.to_prompt_block()
    assert "聊天素材" in block and "小明" in block


def test_analyze_rejects_empty():
    with pytest.raises(ValueError):
        analyze_chat("   ")


def test_system_and_emoji_messages_excluded_from_golden_lines():
    text = "A：哈哈哈哈哈\nB：撤回了一条消息\nA：再见，再也不见\nB：嗯嗯\nA：我会记得你的"
    summary = analyze_chat(text)
    joined = "\n".join(summary.golden_lines)
    assert "撤回" not in joined
    assert "再见" in joined or "记得" in joined


def test_weighted_emotion_detection_and_negation():
    from backend.services.chat_parser import detect_emotion

    emo, scores = detect_emotion("分手后的聊天记录，最后一句是再也不见")
    assert emo == "sadness"
    assert scores["sadness"] > 0.5
    assert scores["nostalgic"] == 0.0

    # 否定：不开心 / 不想你
    emo2, scores2 = detect_emotion("我不开心，一点都不想你")
    assert emo2 == "sadness"
    assert scores2["joy"] < 0.1 and scores2["warmth"] < 0.1

    # 正向情感：温暖 > 喜悦 的同分优先级
    emo3, _ = detect_emotion("亲爱的，新年快乐！")
    assert emo3 == "warmth"

    # 空/无情绪词回落
    emo4, _ = detect_emotion("嗯")
    assert emo4 == "nostalgic"


def test_relationship_detection():
    from backend.services.chat_parser import analyze_chat, detect_relationship

    text = open("examples/example_chat.txt", encoding="utf-8").read()
    summary = analyze_chat(text)
    assert summary.relationship == "恋人"
    assert "恋人" in summary.story_hint
    assert "关系推测：恋人" in summary.to_prompt_block()
    assert detect_relationship("兄弟，今晚开黑吗") == "朋友"
    assert detect_relationship("今天天气不错") == ""


def test_emotion_and_relationship_in_summary_dict():
    text = open("examples/example_chat.txt", encoding="utf-8").read()
    summary = analyze_chat(text)
    d = summary.to_dict()
    assert d["relationship"] == "恋人"
    assert d["emotion"] in ("warmth", "joy")


def test_parse_weflow_txt_export_format():
    text = (
        "2024-01-01 12:00:00 '小明'\n新年快乐\n\n"
        "2024-01-01 12:00:05 '小红'\n新年快乐呀\n\n"
        "2024-01-02 09:30:00 '小明'\n下周一起看樱花吧\n"
    )
    msgs = parse_text(text)
    assert [m.speaker for m in msgs] == ["小明", "小红", "小明"]
    assert msgs[0].content == "新年快乐"
    assert msgs[0].timestamp is not None and msgs[0].timestamp != msgs[1].timestamp


def test_parse_weflow_markdown_export_format():
    text = (
        "## 2024-01-01 12:00:00 小明\n\n新年快乐\n\n"
        "## 2024-01-01 12:00:05 小红\n\n> 新年快乐呀\n\n下周一起看樱花吧\n"
    )
    msgs = parse_text(text)
    assert [m.speaker for m in msgs] == ["小明", "小红"]
    assert msgs[1].content == "新年快乐呀\n下周一起看樱花吧"


def test_parse_chatlab_jsonl_format():
    lines = [
        json.dumps({"_type": "header", "chatlab": {"version": "1.0"}, "meta": {"name": "测试"}}, ensure_ascii=False),
        json.dumps({"_type": "member", "platformId": "wxid_1", "accountName": "老周"}, ensure_ascii=False),
        json.dumps({"_type": "member", "platformId": "wxid_2", "accountName": "阿宁", "groupNickname": "宁宁"}, ensure_ascii=False),
        json.dumps({"_type": "message", "sender": "wxid_1", "timestamp": 1738713600, "type": "text", "content": "车要开了"}, ensure_ascii=False),
        json.dumps({"_type": "message", "sender": "wxid_2", "timestamp": 1738713700, "type": "text", "content": "把伞带上"}, ensure_ascii=False),
        json.dumps({"_type": "message", "sender": "wxid_1", "timestamp": 1738713800, "type": "text", "content": "不用了你留着"}, ensure_ascii=False),
    ]
    msgs = parse_any("\n".join(lines))
    assert [m.speaker for m in msgs] == ["老周", "宁宁", "老周"]
    assert msgs[0].content == "车要开了"


def test_parse_jsonl_invalid_falls_back_to_text():
    text = '{"broken json line"\n小明：你好\n小红：你好呀\n小明：明天见'
    msgs = parse_any(text)
    assert len(msgs) >= 2
    assert any(m.speaker == "小明" for m in msgs)


def test_parse_weflow_arkme_json_senders():
    data = {
        "weflow": {"version": "1.0", "format": "arkme-json"},
        "session": {"wxid": "wxid_a", "displayName": "小美"},
        "senders": [
            {"senderID": 1, "wxid": "wxid_a", "displayName": "阿明", "nickname": "阿明"},
            {"senderID": 2, "wxid": "wxid_b", "displayName": "小美", "nickname": "小美", "groupNickname": "美美"},
        ],
        "messages": [
            {"createTime": 1738713600, "type": "text", "content": "新年快乐", "isSend": 0, "senderID": 1},
            {"createTime": 1738713700, "type": "text", "content": "新年快乐呀", "isSend": 0, "senderID": 2},
        ],
    }
    msgs = parse_json(data)
    assert [m.speaker for m in msgs] == ["阿明", "美美"]


def test_parse_text_strips_bom():
    text = "﻿小明：新年快乐\n小红：新年快乐呀\n"
    msgs = parse_any(text)
    assert [m.speaker for m in msgs] == ["小明", "小红"]
