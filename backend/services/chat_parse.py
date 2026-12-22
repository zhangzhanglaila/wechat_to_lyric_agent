"""
Chat record parsing: plain text, WeChat export text, generic JSON, WeFlow API
and ChatLab export formats.
"""
from __future__ import annotations

import json
import re
from datetime import datetime
from typing import Any, Dict, List, Optional

from backend.services.chat_models import ChatMessage


_MEDIA_PLACEHOLDER = re.compile(r"^\[(图片|语音|视频|表情|动画表情|文件|位置|链接|名片|转账|红包|通话)\]$")

_SYSTEM_PATTERNS = [
    re.compile(r"撤回了一条消息"),
    re.compile(r"以下为新消息"),
    re.compile(r"以上是打招呼的内容"),
    re.compile(r"你已添加了"),
    re.compile(r"现在可以开始聊天了"),
    re.compile(r"拍了拍"),
    re.compile(r"加入了群聊"),
    re.compile(r"修改群名为"),
]


# ==================== 时间工具 ====================


def _to_datetime(value: Any) -> Optional[datetime]:
    """把各种时间格式统一成 datetime。"""
    if value is None or value == "":
        return None
    if isinstance(value, (int, float)):
        ts = float(value)
        # 兼容毫秒/微秒/纳秒（参考 WeFlow normalizeTimestampSeconds）
        while ts > 1e11:
            ts /= 1000.0
        try:
            return datetime.fromtimestamp(ts)
        except (OSError, ValueError, OverflowError):
            return None
    text = str(value).strip()
    if not text:
        return None
    if re.fullmatch(r"\d{9,19}", text):
        return _to_datetime(int(text))
    for fmt in (
        "%Y-%m-%d %H:%M:%S",
        "%Y/%m/%d %H:%M:%S",
        "%Y-%m-%d %H:%M",
        "%Y/%m/%d %H:%M",
        "%Y-%m-%d",
        "%Y/%m/%d",
        "%Y年%m月%d日 %H:%M:%S",
        "%Y年%m月%d日 %H:%M",
        "%Y年%m月%d日",
    ):
        try:
            return datetime.strptime(text, fmt)
        except ValueError:
            continue
    return None


def _to_timestamp(value: Any) -> Optional[float]:
    dt = _to_datetime(value)
    return dt.timestamp() if dt else None


# ==================== 文本格式解析 ====================

# `小明：内容` 或 `小明: 内容`
_SPEAKER_LINE = re.compile(r"^(?P<speaker>[^：:\n]{1,24})[：:]\s?(?P<content>.*)$")
# 微信导出：`小明 2024-01-01 12:00:00`
_WECHAT_HEADER = re.compile(
    r"^(?P<speaker>\S.{0,30}?)\s+(?P<ts>\d{4}[-/年]\d{1,2}[-/月]\d{1,2}日?(?:\s+\d{1,2}:\d{2}(?::\d{2})?)?)\s*$"
)
# 单独一行的日期时间
_DATE_LINE = re.compile(
    r"^\s*(?P<ts>\d{4}[-/年]\d{1,2}[-/月]\d{1,2}日?(?:\s+\d{1,2}:\d{2}(?::\d{2})?)?)\s*$"
)

# 时间本身不像说话人
def _looks_like_speaker(name: str) -> bool:
    name = name.strip()
    if not name or len(name) > 24:
        return False
    if _to_datetime(name) is not None:
        return False
    if re.fullmatch(r"[\d\s:：/\-.年月日]+", name):
        return False
    return True


def parse_text(text: str) -> List[ChatMessage]:
    """
    解析纯文本聊天记录。

    支持：
    - `小明：新年快乐`
    - 微信导出样式：`小明 2024-01-01 12:00:00` 换行 `内容`
    - 顶部单独时间戳行（如示例文件）会被当作时间背景，忽略作为消息
    """
    messages: List[ChatMessage] = []
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    current_ts: Optional[float] = None
    i = 0
    while i < len(lines):
        raw = lines[i]
        line = raw.strip()
        i += 1
        if not line:
            continue

        date_match = _DATE_LINE.match(line)
        if date_match:
            current_ts = _to_timestamp(date_match.group("ts"))
            continue

        header = _WECHAT_HEADER.match(line)
        if header and _looks_like_speaker(header.group("speaker")):
            # 下一行（或下一非空行）是内容
            content_lines: List[str] = []
            while i < len(lines):
                nxt = lines[i].strip()
                if not nxt:
                    i += 1
                    continue
                if _WECHAT_HEADER.match(nxt) or _SPEAKER_LINE.match(nxt):
                    break
                content_lines.append(nxt)
                i += 1
            content = "\n".join(content_lines).strip()
            if content:
                messages.append(
                    ChatMessage(
                        speaker=header.group("speaker").strip(),
                        content=content,
                        timestamp=_to_timestamp(header.group("ts")),
                        msg_type=_classify_content(content),
                    )
                )
            continue

        speaker_match = _SPEAKER_LINE.match(line)
        if speaker_match and _looks_like_speaker(speaker_match.group("speaker")):
            speaker = speaker_match.group("speaker").strip()
            content = speaker_match.group("content").strip()
            # 内容可能跨行（下一行不是新的说话人）
            while i < len(lines):
                nxt = lines[i].strip()
                if not nxt or _SPEAKER_LINE.match(nxt) or _WECHAT_HEADER.match(nxt) or _DATE_LINE.match(nxt):
                    break
                content = (content + "\n" + nxt).strip() if content else nxt
                i += 1
            if content:
                messages.append(
                    ChatMessage(
                        speaker=speaker,
                        content=content,
                        timestamp=None,
                        msg_type=_classify_content(content),
                    )
                )
            continue

        # 没有说话人格式的自由文本：当作一行旁白/关键词
        messages.append(ChatMessage(speaker="", content=line, msg_type=_classify_content(line)))

    return messages


# ==================== 结构化格式解析 ====================


def _classify_content(content: str) -> str:
    if not content:
        return "text"
    stripped = content.strip()
    if _MEDIA_PLACEHOLDER.match(stripped):
        kind = stripped.strip("[]")
        mapping = {"图片": "image", "语音": "voice", "视频": "video", "表情": "emoji", "动画表情": "emoji", "文件": "file"}
        return mapping.get(kind, "other")
    if any(p.search(stripped) for p in _SYSTEM_PATTERNS):
        return "system"
    return "text"


def _pick(d: Dict[str, Any], *keys: str, default: Any = None) -> Any:
    for k in keys:
        if k in d and d[k] is not None:
            return d[k]
    return default


def _resolve_sender(msg: Dict[str, Any], names: Dict[str, str]) -> str:
    """按 WeFlow 的显示名回退链：groupNickname → accountName → sender。"""
    sender = str(_pick(msg, "sender", "senderUsername", "wxid", "from", default="") or "")
    return (
        str(_pick(msg, "groupNickname", default="") or "")
        or str(_pick(msg, "accountName", default="") or "")
        or names.get(sender, "")
        or str(_pick(msg, "speaker", "name", "nickname", "displayName", default="") or "")
        or sender
        or "我"
    )


def parse_json(data: Any) -> List[ChatMessage]:
    """
    解析 JSON 聊天数据。

    兼容：
    - `[...]` 消息数组
    - WeFlow API 响应 `{"messages": [...]}`（字段 senderUsername / isSend / createTime / content）
    - ChatLab 导出 `{"members": [...], "messages": [...]}`
    """
    members: Dict[str, str] = {}
    raw_messages: List[Dict[str, Any]] = []

    if isinstance(data, str):
        data = json.loads(data)

    if isinstance(data, dict):
        raw_messages = list(data.get("messages") or [])
        for m in data.get("members") or []:
            if not isinstance(m, dict):
                continue
            pid = str(_pick(m, "platformId", "wxid", "username", "id", default="") or "")
            name = (
                str(_pick(m, "groupNickname", default="") or "")
                or str(_pick(m, "accountName", "displayName", "nickname", "name", default="") or "")
            )
            if pid and name:
                members[pid] = name
    elif isinstance(data, list):
        raw_messages = [m for m in data if isinstance(m, dict)]
    else:
        raise ValueError("不支持的 JSON 结构：需要消息数组或包含 messages 的对象")

    messages: List[ChatMessage] = []
    for m in raw_messages:
        content = _pick(m, "parsedContent", "content", "text", "message", "msg", default="")
        if content is None:
            continue
        content = str(content).strip()
        if not content:
            continue
        speaker = _resolve_sender(m, members)
        ts = _to_timestamp(_pick(m, "createTime", "timestamp", "time", "date", "ts"))
        is_send = bool(_pick(m, "isSend", "is_send", default=False))
        msg_type = str(_pick(m, "type", default="") or "")
        if msg_type not in {"text", "image", "voice", "video", "emoji", "file", "system", "other"}:
            msg_type = _classify_content(content)
        elif msg_type == "text":
            msg_type = _classify_content(content)
        messages.append(
            ChatMessage(speaker=speaker, content=content, timestamp=ts, is_send=is_send, msg_type=msg_type)
        )
    return messages


def parse_any(data: Any) -> List[ChatMessage]:
    """统一入口：自动判断文本或 JSON 结构。"""
    if isinstance(data, (list, dict)):
        return parse_json(data)
    text = str(data or "").strip()
    if not text:
        return []
    if text[0] in "[{":
        try:
            return parse_json(json.loads(text))
        except (json.JSONDecodeError, ValueError):
            pass
    return parse_text(text)

