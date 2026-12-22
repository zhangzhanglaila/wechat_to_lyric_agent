"""
Chat Parser - 微信聊天记录解析与素材提取

支持格式：
1. 纯文本 `昵称：内容`（如 examples/example_chat.txt）
2. 微信导出文本 `昵称 2024-01-01 12:00:00` + 下一行内容
3. JSON 数组：`[{"sender": "小明", "content": "...", "timestamp": ...}]`
4. WeFlow HTTP API 消息格式（messages[]）
5. ChatLab 导出格式（members[] + messages[]）

借鉴 WeFlow（https://github.com/hicccc77/WeFlow）的聊天记录结构与导出思路：
- 时间戳统一到秒级
- 消息类型归一（text/image/voice/video/emoji/file/system）
- 保留 sender / accountName / groupNickname 的显示名回退链

输出 ChatSummary：说话人统计、时间跨度、关键词、金句、情绪倾向，
供歌词生成 prompt 直接引用，避免模型凭空发挥。
"""
from __future__ import annotations

import json
import logging
import re
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Dict, Iterable, List, Optional, Tuple

import jieba
import jieba.analyse

jieba.setLogLevel(logging.ERROR)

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
            "story_hint": self.story_hint,
        }

    def to_prompt_block(self, max_chars: int = 4000) -> str:
        """格式化为 LLM prompt 中的「聊天素材」段落。"""
        lines: List[str] = []
        names = " / ".join(p["name"] for p in self.participants[:6]) or "未知"
        lines.append(f"【聊天素材】共 {self.message_count} 条消息，说话人：{names}")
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


# ==================== 情绪词典 ====================

EMOTION_LEXICON: Dict[str, List[str]] = {
    "sadness": ["分手", "再也不见", "再见", "难过", "哭", "泪", "心痛", "遗憾", "错过", "失落", "离开", "结束", "回不去", "算了", "对不起", "别了", "不爱", "累了", "散了"],
    "nostalgic": ["以前", "曾经", "那年", "记得", "回忆", "第一次", "当初", "小时候", "照片", "以前我们", "那时候", "很久", "好久"],
    "joy": ["开心", "快乐", "幸福", "美好", "甜蜜", "喜欢", "爱你", "哈哈", "太好了", "期待", "生日", "节日快乐", "新年快乐"],
    "anger": ["生气", "凭什么", "为什么", "过分", "讨厌", "恨", "烦", "吵", "滚", "受够", "不公平"],
    "warmth": ["温暖", "谢谢", "想你", "拥抱", "陪", "照顾", "心疼", "早安", "晚安", "辛苦", "礼物", "一起"],
    "loneliness": ["孤独", "寂寞", "一个人", "没人", "空", "失眠", "深夜", "凌晨"],
    "hope": ["希望", "相信", "未来", "梦想", "一起", "以后", "约定", "加油", "等", "下次", "明年", "以后"],
    "regret": ["如果", "要是", "当初", "本该", "后悔", "早知", "要是那时", "应该"],
}

# 常见聊天填充词，建关键词时过滤
_STOPWORDS = {
    "我们", "你们", "他们", "这个", "那个", "什么", "怎么", "时候", "可以", "没有",
    "知道", "觉得", "真的", "就是", "不是", "因为", "所以", "但是", "然后", "还是",
    "已经", "现在", "今天", "明天", "昨天", "一下", "一样", "这样", "那样", "自己",
    "是不是", "有没有", "好不好", "对不起", "谢谢", "好的", "好吧", "嗯嗯", "哈哈",
    "一个", "这里", "那里", "如果", "还有", "只是", "而且", "不过", "其实", "应该",
    "时候", "得话", "上吊", "带你去", "这样", "那样", "没有", "可以", "知道",
}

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


# ==================== 素材提取 ====================


def _is_meaningful(msg: ChatMessage) -> bool:
    if msg.msg_type != "text":
        return False
    content = msg.content.strip()
    if not content or _MEDIA_PLACEHOLDER.match(content):
        return False
    if any(p.search(content) for p in _SYSTEM_PATTERNS):
        return False
    if re.fullmatch(r"[哈嘿嗯哦啊呀额唔\s~～.。!！?？]+", content):
        return False
    return True


def _extract_keywords(texts: Iterable[str], top_k: int = 12) -> List[str]:
    corpus = "\n".join(texts)
    if not corpus.strip():
        return []
    try:
        tags = jieba.analyse.extract_tags(
            corpus,
            topK=top_k * 2,
            withWeight=False,
            allowPOS=("n", "nr", "ns", "nz", "vn", "an", "a", "v"),
        )
    except Exception:
        tags = []
    keywords: List[str] = []
    for word in tags:
        w = word.strip()
        if len(w) < 2 or w in _STOPWORDS or w.isdigit():
            continue
        if w not in keywords:
            keywords.append(w)
        if len(keywords) >= top_k:
            break
    return keywords


def _score_line(line: str, is_last: bool) -> float:
    """给一句聊天打分，作为「金句」候选。"""
    s = line.strip()
    if len(s) < 4 or len(s) > 40:
        return 0.0
    score = 0.0
    if 6 <= len(s) <= 20:
        score += 1.0
    if any(p in s for p in "！!？?…"):
        score += 0.8
    if any(k in s for k in ["再也不见", "再见", "分手", "爱你", "想你", "喜欢", "永远", "以后", "再也", "其实", "原来", "如果", "对不起", "谢谢", "晚安", "等我", "好想你", "回不去"]):
        score += 1.5
    if re.search(r"[，,。.、；;]", s):
        score += 0.3
    if is_last:
        score += 2.0
    return score


def _extract_golden_lines(messages: List[ChatMessage], limit: int = 5) -> Tuple[List[str], str]:
    meaningful = [m for m in messages if _is_meaningful(m)]
    if not meaningful:
        return [], ""
    last_msg = meaningful[-1].content.strip()
    scored: List[Tuple[float, int, str]] = []
    seen: set = set()
    for idx, m in enumerate(meaningful):
        content = m.content.strip()
        if content in seen:
            continue
        seen.add(content)
        score = _score_line(content, is_last=(idx == len(meaningful) - 1))
        if score >= 1.5:
            scored.append((score, idx, content))
    scored.sort(key=lambda x: (-x[0], -x[1]))
    golden: List[str] = []
    for _, _, content in scored:
        if content != last_msg and content not in golden:
            golden.append(content)
        if len(golden) >= limit - (1 if last_msg else 0):
            break
    if last_msg and last_msg not in golden:
        golden.append(last_msg)
    return golden[:limit], last_msg


def _detect_emotion(text: str) -> Tuple[str, Dict[str, float]]:
    scores: Dict[str, float] = {}
    for emotion, words in EMOTION_LEXICON.items():
        hits = sum(1 for w in words if w in text)
        scores[emotion] = round(min(1.0, hits * 0.2), 2)
    if max(scores.values(), default=0) == 0:
        return "nostalgic", scores
    primary = max(scores, key=scores.get)
    return primary, scores


def _time_span(messages: List[ChatMessage]) -> str:
    stamps = sorted(m.timestamp for m in messages if m.timestamp)
    if not stamps:
        return ""
    start = datetime.fromtimestamp(stamps[0])
    end = datetime.fromtimestamp(stamps[-1])
    if start.date() == end.date():
        return start.strftime("%Y-%m-%d")
    return f"{start.strftime('%Y-%m-%d')} ~ {end.strftime('%Y-%m-%d')}"


def _build_story_hint(participants: List[Dict[str, Any]], last_message: str, keywords: List[str]) -> str:
    names = [p["name"] for p in participants if p.get("name")]
    if len(names) >= 2:
        who = f"{names[0]} 与 {names[1]}"
    elif names:
        who = names[0]
    else:
        who = "对话双方"
    parts = [f"{who}之间的对话"]
    if keywords:
        parts.append("围绕「" + "、".join(keywords[:5]) + "」")
    if last_message:
        parts.append(f"最后落在「{last_message[:24]}」")
    return "，".join(parts)


def summarize(messages: List[ChatMessage], max_excerpt_messages: int = 80) -> ChatSummary:
    """从消息列表提取结构化素材。"""
    meaningful = [m for m in messages if _is_meaningful(m)]
    speakers = Counter(m.speaker for m in messages if m.speaker)
    total = len(messages)
    participants = [
        {"name": name, "count": count, "ratio": round(count / total, 2) if total else 0.0}
        for name, count in speakers.most_common()
    ]
    corpus = "\n".join(m.content for m in meaningful)
    keywords = _extract_keywords([m.content for m in meaningful])
    golden, last_message = _extract_golden_lines(messages)
    emotion, emotion_scores = _detect_emotion(corpus + "\n" + last_message)

    # 节选：优先保留头部与尾部，避免超长聊天撑爆 prompt
    if len(meaningful) > max_excerpt_messages:
        half = max_excerpt_messages // 2
        excerpt = meaningful[:half] + meaningful[-half:]
    else:
        excerpt = meaningful

    return ChatSummary(
        message_count=total,
        participants=participants,
        keywords=keywords,
        golden_lines=golden,
        last_message=last_message,
        time_span=_time_span(messages),
        emotion=emotion,
        emotion_scores=emotion_scores,
        story_hint=_build_story_hint(participants, last_message, keywords),
        messages=[
            {"speaker": m.speaker, "content": m.content}
            for m in excerpt
        ],
    )


def analyze_chat(data: Any) -> ChatSummary:
    """解析 + 素材提取一步到位。"""
    messages = parse_any(data)
    if not messages:
        raise ValueError("没有解析到任何聊天消息，请检查输入格式")
    return summarize(messages)
