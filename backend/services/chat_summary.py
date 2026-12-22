"""
Chat material extraction: keywords, golden lines, time span, story hint,
and ChatSummary assembly.
"""
from __future__ import annotations

import re
from collections import Counter
from datetime import datetime
from typing import Any, Dict, Iterable, List, Tuple

import jieba
import jieba.analyse

from backend.services.chat_emotion import detect_emotion, detect_relationship
from backend.services.chat_models import ChatMessage, ChatSummary
from backend.services.chat_parse import parse_any

jieba.setLogLevel(40)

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


def _time_span(messages: List[ChatMessage]) -> str:
    stamps = sorted(m.timestamp for m in messages if m.timestamp)
    if not stamps:
        return ""
    start = datetime.fromtimestamp(stamps[0])
    end = datetime.fromtimestamp(stamps[-1])
    if start.date() == end.date():
        return start.strftime("%Y-%m-%d")
    return f"{start.strftime('%Y-%m-%d')} ~ {end.strftime('%Y-%m-%d')}"


def _build_story_hint(
    participants: List[Dict[str, Any]], last_message: str, keywords: List[str], relationship: str = ""
) -> str:
    names = [p["name"] for p in participants if p.get("name")]
    if len(names) >= 2:
        who = f"{names[0]} 与 {names[1]}"
    elif names:
        who = names[0]
    else:
        who = "对话双方"
    label = f"（{relationship}）" if relationship else ""
    parts = [f"{who}{label}之间的对话"]
    if keywords:
        parts.append("围绕「" + "、".join(keywords[:5]) + "」")
    if last_message:
        parts.append(f"最后落在「{last_message[:24]}」")
    return "，".join(parts)


def _gift_words(keywords: List[str], limit: int = 4) -> List[str]:
    """从高频词里挑出适合写进歌词的「意象词」（去重，优先具象名词）。"""
    from backend.services.lyric_styles import BANNED_CLICHES

    out: List[str] = []
    for w in keywords:
        if not w or len(w) < 2 or len(w) > 6:
            continue
        if any(c in w for c in BANNED_CLICHES):
            continue
        if w in out:
            continue
        out.append(w)
        if len(out) >= limit:
            break
    return out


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
    emotion, emotion_scores = detect_emotion(corpus + "\n" + last_message)
    relationship = detect_relationship(corpus)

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
        relationship=relationship,
        story_hint=_build_story_hint(participants, last_message, keywords, relationship),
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
