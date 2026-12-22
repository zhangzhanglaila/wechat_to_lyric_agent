"""
Chat emotion and relationship detection: weighted lexicon with longest-match,
non-overlapping scoring and negation handling.
"""
from __future__ import annotations

from typing import Dict, List, Tuple

# ==================== 情绪词典（加权 + 否定处理） ====================

EMOTION_WEIGHTS: Dict[str, Dict[str, float]] = {
    "sadness": {
        "分手": 3.0, "再也不见": 3.0, "再见": 1.2, "难过": 2.0, "哭": 1.5, "泪": 1.0,
        "心痛": 2.5, "遗憾": 1.5, "错过": 1.5, "失落": 1.5, "离开": 1.2, "结束": 1.0,
        "回不去": 2.0, "算了": 1.0, "对不起": 1.0, "不爱": 2.0, "累了": 1.0, "散了": 1.5,
        "舍不得": 1.5, "别等": 1.5, "欠你的": 1.2,
    },
    "nostalgic": {
        "以前": 1.0, "曾经": 1.2, "那年": 1.2, "记得": 1.5, "回忆": 1.2, "第一次": 1.5,
        "当初": 1.2, "小时候": 1.2, "照片": 1.0, "那时候": 1.2, "很久": 0.8, "好久": 0.8,
    },
    "joy": {
        "开心": 1.5, "快乐": 1.5, "幸福": 2.0, "美好": 1.0, "甜蜜": 1.5, "喜欢": 1.2,
        "爱你": 2.0, "哈哈": 0.5, "太好了": 1.0, "期待": 1.0, "生日": 0.8,
        "新年快乐": 1.5, "节日快乐": 1.5, "喜欢你": 1.8, "告白": 1.5, "表白": 1.5, "心动": 1.5,
    },
    "anger": {
        "生气": 1.5, "凭什么": 2.0, "讨厌": 1.5, "恨": 1.5, "烦": 0.8, "吵": 0.8,
        "滚": 1.5, "受够": 2.0, "不公平": 1.5,
    },
    "warmth": {
        "温暖": 1.5, "谢谢": 1.2, "想你": 1.5, "拥抱": 1.5, "陪我": 1.2, "陪": 1.0,
        "照顾": 1.2, "心疼": 1.5, "早安": 0.8, "晚安": 1.0, "辛苦": 1.0, "礼物": 1.2,
        "一起": 1.0, "亲爱的": 1.8, "爱你哟": 1.5, "拉钩": 1.5,
    },
    "loneliness": {
        "孤独": 2.0, "寂寞": 2.0, "一个人": 1.5, "没人": 1.5, "失眠": 1.5,
        "深夜": 1.0, "凌晨": 1.0,
    },
    "hope": {
        "希望": 1.2, "相信": 1.0, "未来": 1.0, "梦想": 1.0, "以后": 0.8, "约定": 1.0,
        "加油": 1.2, "下次": 0.8, "明年": 0.8, "说定了": 1.2, "绝不反悔": 1.2,
    },
    "regret": {
        "如果": 0.8, "要是": 1.2, "当初": 1.0, "本该": 1.5, "后悔": 2.0, "早知": 2.0,
        "应该": 0.6,
    },
}

# 兼容旧代码：词表形式（singer 等模块引用）
EMOTION_LEXICON: Dict[str, List[str]] = {k: list(v.keys()) for k, v in EMOTION_WEIGHTS.items()}

# 否定前缀（出现在情绪词前 1~2 字时反转）
_NEGATIONS = ("不", "没", "别", "未", "不再", "没有", "从不", "并不", "不太", "不是")
_POSITIVE_EMOTIONS = ("joy", "warmth", "hope")
_NEGATIVE_EMOTIONS = ("sadness", "anger", "loneliness", "regret")

# 关系线索
_RELATIONSHIP_CUES = {
    "恋人": [
        "亲爱的", "宝贝", "老公", "老婆", "爱你", "喜欢你", "在一起", "想你", "抱抱", "约会", "恋爱",
        "男朋友", "女朋友", "告白", "表白", "心动", "牵手",
    ],
    "家人": ["妈妈", "爸爸", "妈", "爸", "儿子", "女儿", "回家", "家人", "奶奶", "爷爷"],
    "朋友": [
        "兄弟", "姐妹", "哥们", "室友", "舍友", "开黑", "约饭", "聚餐", "闺蜜", "同学", "班长", "同桌",
        "散伙饭", "毕业", "母校",
    ],
}


def detect_emotion(text: str) -> Tuple[str, Dict[str, float]]:
    """
    加权情绪检测：
    - 多字词优先、命中的字符区间不重复计分（避免「再也不见」被「再见」重复计数）
    - 否定前缀（不开心 / 不想你）把正向情绪权重部分转给伤感，反之亦然
    - 每个词最多计 2 次，避免单句刷屏
    - 同分时按 温暖 > 喜悦 > 怀旧 > 希望 > 遗憾 的优先级
    """
    text = text or ""
    raw: Dict[str, float] = {emo: 0.0 for emo in EMOTION_WEIGHTS}
    used = [False] * len(text)

    # 所有词按长度降序匹配
    pairs = []
    for emo, words in EMOTION_WEIGHTS.items():
        for word, weight in words.items():
            pairs.append((word, emo, weight))
    pairs.sort(key=lambda x: -len(x[0]))

    counts: Dict[Tuple[str, str], int] = {}
    for word, emo, weight in pairs:
        if counts.get((emo, word), 0) >= 2:
            continue
        start = 0
        while True:
            idx = text.find(word, start)
            if idx < 0:
                break
            start = idx + len(word)
            if any(used[idx:idx + len(word)]):
                continue
            for k in range(idx, idx + len(word)):
                used[k] = True
            if counts.get((emo, word), 0) >= 2:
                break
            counts[(emo, word)] = counts.get((emo, word), 0) + 1
            prefix = text[max(0, idx - 2):idx]
            negated = any(prefix.endswith(neg) for neg in _NEGATIONS)
            if negated:
                if emo in _POSITIVE_EMOTIONS:
                    raw["sadness"] += weight * 0.6
                elif emo in _NEGATIVE_EMOTIONS:
                    raw["joy"] += weight * 0.4
                # 被否定的词本身不计分
            else:
                raw[emo] += weight

    scores = {emo: round(min(1.0, val / 8.0), 2) for emo, val in raw.items()}
    best = max(raw.values(), default=0.0)
    if best <= 0:
        return "nostalgic", scores
    priority = {"warmth": 0, "joy": 1, "nostalgic": 2, "hope": 3, "regret": 4, "sadness": 5, "anger": 6, "loneliness": 7}
    candidates = [emo for emo, val in raw.items() if val >= best * 0.92]
    primary = min(candidates, key=lambda e: priority.get(e, 99))
    return primary, scores


def _detect_emotion(text: str) -> Tuple[str, Dict[str, float]]:
    """兼容旧调用名。"""
    return detect_emotion(text)


def detect_relationship(text: str) -> str:
    """从聊天文本粗判人物关系（恋人 / 家人 / 朋友），无明确线索返回空字符串。"""
    text = text or ""
    scores = {rel: sum(1 for cue in cues if cue in text) for rel, cues in _RELATIONSHIP_CUES.items()}
    best_rel = max(scores, key=scores.get)
    if scores[best_rel] == 0:
        return ""
    return best_rel

