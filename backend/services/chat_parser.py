"""
Chat Parser - 微信聊天记录解析与素材提取（兼容入口）

实现已按职责拆分：
- chat_models.py  : ChatMessage / ChatSummary
- chat_parse.py   : 纯文本 / 微信导出 / JSON / WeFlow / ChatLab 解析
- chat_emotion.py : 加权情绪识别与关系推测
- chat_summary.py : 关键词 / 金句 / 时间跨度 / 故事线索提取

本模块 re-export 全部公开与常用私有符号，原有 `from backend.services.chat_parser import ...`
无需修改。
"""
from __future__ import annotations

from backend.services.chat_emotion import (  # noqa: F401
    EMOTION_LEXICON,
    EMOTION_WEIGHTS,
    _NEGATIONS,
    _NEGATIVE_EMOTIONS,
    _POSITIVE_EMOTIONS,
    _RELATIONSHIP_CUES,
    _detect_emotion,
    detect_emotion,
    detect_relationship,
)
from backend.services.chat_models import ChatMessage, ChatSummary  # noqa: F401
from backend.services.chat_parse import (  # noqa: F401
    _classify_content,
    _looks_like_speaker,
    _pick,
    _resolve_sender,
    _to_datetime,
    _to_timestamp,
    parse_any,
    parse_json,
    parse_text,
)
from backend.services.chat_summary import (  # noqa: F401
    _MEDIA_PLACEHOLDER,
    _STOPWORDS,
    _SYSTEM_PATTERNS,
    _build_story_hint,
    _extract_golden_lines,
    _extract_keywords,
    _is_meaningful,
    _score_line,
    _time_span,
    analyze_chat,
    summarize,
)

__all__ = [
    "ChatMessage", "ChatSummary", "parse_text", "parse_json", "parse_any",
    "summarize", "analyze_chat", "detect_emotion", "detect_relationship",
    "EMOTION_WEIGHTS", "EMOTION_LEXICON",
]
