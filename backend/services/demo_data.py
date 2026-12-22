"""
Demo data used when no LLM API key is configured (or DEMO_MODE=1).

Lets anyone clone the repo and experience the full UI without a key:
lyrics are generated locally from a built-in sample, and Sing can still run
the local synth/TTS engine.
"""
from __future__ import annotations

from typing import Any, Dict, Optional

from backend.services.chat_parser import ChatSummary

def demo_lyric_payload(mode: str, style: Optional[str], summary: Optional[ChatSummary]) -> Dict[str, Any]:
    if mode == "poem":
        return {
            "title": "站台",
            "style": style or "modern",
            "bpm": 0,
            "emotion": "sadness",
            "sections": [
                {"type": "verse", "lines": ["雨落在站台的边缘", "行李箱的轮子停住", "你把伞递给我", "自己却站在雨里"]},
                {"type": "verse", "lines": ["广播念着陌生的地名", "我数着屏幕上的数字", "车要开了", "你只说了一句路上小心"]},
                {"type": "chorus", "lines": ["有些告别没有回头", "像雨落进水里", "没有声音"]},
                {"type": "verse", "lines": ["后来我学会看天气", "也学会给伞留一个位置"]},
                {"type": "outro", "lines": ["站台很长", "雨一直没有停"]},
            ],
        }

    names = [p.get("name", "") for p in (summary.participants if summary else [])][:2]
    who = names[0] if names else "你"

    intro = ["咖啡店 靠窗的座位", "你穿着白裙 低下头笑"]
    gold_line = "你说的每句 我都刻进时节"
    verse1 = [
        f"{who}说我紧张得 话都说不清",
        "我只好把喜欢 藏进那杯拿铁",
        gold_line,
        "你说这是 我们说好的誓约",
    ]
    pre = ["可后来 消息停在了那天"]
    verse2 = [
        "相册翻到 那一页樱花",
        "我们说好 要一起看日出",
        "现在只剩 聊天框里的话",
        "一句一句 都写成了过去",
    ]
    chorus = ["樱花开了 你没来", "白裙子 还停在脑海", "说好的 永远都在", "怎么就散成尘埃"]
    outro = ["下次樱花 开的时候", "就当我 替你去了吧"]
    return {
        "title": "樱花与白裙",
        "style": style or "douyin_sad",
        "bpm": 92,
        "emotion": summary.emotion if summary else "warmth",
        "sections": [
            {"type": "intro", "lines": intro},
            {"type": "verse", "lines": verse1},
            {"type": "pre_hook", "lines": pre},
            {"type": "chorus", "lines": chorus},
            {"type": "verse", "lines": verse2},
            {"type": "chorus", "lines": chorus},
            {"type": "outro", "lines": outro},
        ],
    }
