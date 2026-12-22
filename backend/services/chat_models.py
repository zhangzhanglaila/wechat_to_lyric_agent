"""
Chat parser data structures: ChatMessage and ChatSummary.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional


# ==================== 数据结构 ====================


@dataclass
class ChatMessage:
    speaker: str
    content: str
    timestamp: Optional[float] = None  # 秒级 Unix 时间戳
    is_send: bool = False
    msg_type: str = "text"

    def to_dict(self) -> Dict[str, Any]:
        return {
            "speaker": self.speaker,
            "content": self.content,
            "timestamp": self.timestamp,
            "is_send": self.is_send,
            "type": self.msg_type,
        }


@dataclass
class ChatSummary:
    message_count: int
    participants: List[Dict[str, Any]] = field(default_factory=list)
    keywords: List[str] = field(default_factory=list)
    golden_lines: List[str] = field(default_factory=list)
    last_message: str = ""
    time_span: str = ""
    emotion: str = "nostalgic"
    emotion_scores: Dict[str, float] = field(default_factory=dict)
    relationship: str = ""
    story_hint: str = ""
    messages: List[Dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "message_count": self.message_count,
            "participants": self.participants,
            "keywords": self.keywords,
            "golden_lines": self.golden_lines,
            "last_message": self.last_message,
            "time_span": self.time_span,
            "emotion": self.emotion,
            "emotion_scores": self.emotion_scores,
            "relationship": self.relationship,
            "story_hint": self.story_hint,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "ChatSummary":
        """从前端回传的 chat_summary 重建对象（缺失字段使用默认值）。"""
        d = data or {}
        return cls(
            message_count=int(d.get("message_count", 0) or 0),
            participants=list(d.get("participants") or []),
            keywords=list(d.get("keywords") or []),
            golden_lines=list(d.get("golden_lines") or []),
            last_message=str(d.get("last_message") or ""),
            time_span=str(d.get("time_span") or ""),
            emotion=str(d.get("emotion") or "nostalgic"),
            emotion_scores=dict(d.get("emotion_scores") or {}),
            relationship=str(d.get("relationship") or ""),
            story_hint=str(d.get("story_hint") or ""),
        )

    def to_prompt_block(self, max_chars: int = 4000) -> str:
        """格式化为 LLM prompt 中的「聊天素材」段落。"""
        lines: List[str] = []
        names = " / ".join(p["name"] for p in self.participants[:6]) or "未知"
        lines.append(f"【聊天素材】共 {self.message_count} 条消息，说话人：{names}")
        if self.relationship:
            lines.append(f"关系推测：{self.relationship}")
        if self.time_span:
            lines.append(f"时间跨度：{self.time_span}")
        if self.keywords:
            lines.append("高频词：" + "、".join(self.keywords))
        if self.last_message:
            lines.append(f"最后一条消息：「{self.last_message}」")
        if self.golden_lines:
            lines.append("值得写进歌词的原话/金句：")
            for g in self.golden_lines:
                lines.append(f"  - 「{g}」")
        if self.story_hint:
            lines.append(f"故事线索：{self.story_hint}")
        if self.messages:
            lines.append("对话节选：")
            excerpt: List[str] = []
            budget = max_chars - sum(len(x) + 1 for x in lines)
            for m in self.messages:
                row = f"{m['speaker']}：{m['content']}"
                if len(row) + 1 > budget:
                    break
                excerpt.append(row)
                budget -= len(row) + 1
            lines.extend(excerpt)
        return "\n".join(lines)

