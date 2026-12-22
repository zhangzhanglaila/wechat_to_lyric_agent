"""
Lyric rule validation: rhyme checks, structure / duplication / banned clichés,
and required material coverage.
"""
from __future__ import annotations

import re
from collections import Counter
from typing import Any, Dict, List, Optional, Tuple

from pypinyin import Style, lazy_pinyin

from backend.services.chat_parser import ChatSummary
from backend.services.lyric_styles import BANNED_CLICHES, RHYME_MODE_LABELS, resolve_rhyme_mode
from backend.services.lyric_utils import flatten_sections, to_plain_text

# ==================== 校验（押韵 / 结构 / 重复） ====================


def _line_final(text: str) -> str:
    clean = re.sub(r"[^一-鿿A-Za-z0-9]", "", text or "")
    return clean[-1] if clean else ""


def _rhyme_of(char: str) -> str:
    """返回单字韵母（pypinyin strict 拼写，便于与十三辙对照表匹配）。"""
    if not char or not re.match(r"[一-鿿]", char):
        return ""
    try:
        finals = lazy_pinyin(char, style=Style.FINALS, strict=True)
        return finals[0] if finals else ""
    except Exception:
        return ""


def _rhyme_tail(text: str, n: int = 1) -> List[str]:
    """取一行最后 n 个汉字的韵母组（用于双押检查）。"""
    clean = re.sub(r"[^一-鿿]", "", text or "")
    chars = list(clean[-n:])
    while len(chars) < n:
        chars.insert(0, "")
    return [_normalize_rhyme(_rhyme_of(c)) for c in chars]


def check_rhyme(lines: List[str], mode: str = "even") -> Tuple[bool, float]:
    """
    按指定模式检查押韵（返回 是否合格, 押韵率）：
    - even：偶数行互押
    - all ：所有行互押（任意两行碰韵，取最多数组）
    - aabb：1-2 押、3-4 押 …
    - abab：1-3 押、2-4 押 …
    - free：直接通过
    """
    if mode == "free" or len(lines) < 2:
        return True, 1.0

    if mode == "even":
        groups = [_normalize_rhyme(_rhyme_of(_line_final(x))) for x in lines[1::2]]
        groups = [g for g in groups if g]
        if len(groups) < 2:
            return True, 1.0
        main = Counter(groups).most_common(1)[0][0]
        rate = sum(1 for g in groups if g == main) / len(groups)
        return rate >= 0.75, rate

    if mode == "all":
        groups = [_normalize_rhyme(_rhyme_of(_line_final(x))) for x in lines]
        groups = [g for g in groups if g]
        if len(groups) < 2:
            return True, 1.0
        main = Counter(groups).most_common(1)[0][0]
        rate = sum(1 for g in groups if g == main) / len(groups)
        return rate >= 0.7, rate

    if mode in ("aabb", "abab"):
        pairs = []
        if mode == "aabb":
            pairs = [(lines[i], lines[i + 1]) for i in range(0, len(lines) - 1, 2)]
        else:
            pairs = [(lines[i], lines[i + 2]) for i in range(0, len(lines) - 2, 2)]
        if not pairs:
            return True, 1.0
        ok_pairs = 0
        for a, b in pairs:
            ra = _normalize_rhyme(_rhyme_of(_line_final(a)))
            rb = _normalize_rhyme(_rhyme_of(_line_final(b)))
            if ra and rb and ra == rb:
                ok_pairs += 1
        rate = ok_pairs / len(pairs)
        return rate >= 0.75, rate

    return True, 1.0


def double_rhyme_rate(lines: List[str]) -> float:
    """双押率：相邻行最后两个字的韵母组都相同或相近的比例。"""
    if len(lines) < 2:
        return 0.0
    hits = 0
    total = 0
    for a, b in zip(lines, lines[1:]):
        ta, tb = _rhyme_tail(a, 2), _rhyme_tail(b, 2)
        if not all(ta) or not all(tb):
            continue
        total += 1
        if ta == tb:
            hits += 1
    return hits / total if total else 0.0


# 十三辙（北方曲艺/歌词常用押韵分组），按 pypinyin strict finals 的韵母拼写归类。
# 每组分「韵母本身」与「介音 i/u/ü 开头 + 韵腹」：传统上发花(花家)只收 a/ia/ua，
# 言前收 an/ian/uan/üan，而 iang/uang 归江阳辙；不能简单按韵腹粗暴合并。
RHYME_GROUPS: Dict[str, List[str]] = {
    "发花": ["a", "ia", "ua"],
    "梭波": ["o", "uo", "e", "io"],
    "乜斜": ["ie", "ve", "ue"],
    "姑苏": ["u"],
    "衣期": ["i", "v", "er"],
    "怀来": ["ai", "uai"],
    "灰堆": ["ei", "ui", "uei"],
    "遥条": ["ao", "iao"],
    "由求": ["ou", "iu", "iou"],
    "言前": ["an", "ian", "uan", "van"],
    "人辰": ["en", "in", "uen", "un", "vn"],
    "江阳": ["ang", "iang", "uang"],
    "中东": ["eng", "ing", "ong", "iong", "ueng"],
}

_FINAL_TO_GROUP: Dict[str, str] = {}
for _group, _finals in RHYME_GROUPS.items():
    for _f in _finals:
        _FINAL_TO_GROUP[_f] = _group


def _normalize_rhyme(r: str) -> str:
    """把韵母归到十三辙分组；表外韵母保留原值（同类仍可互押）。"""
    if not r:
        return ""
    if r in _FINAL_TO_GROUP:
        return _FINAL_TO_GROUP[r]
    # 兼容 pypinyin 非 strict 输出：ui/iu/un 等已是简写，直接查表；包/紧/群算法兜底
    # 去掉可能的声调数字与空白
    key = r.strip().lower()
    if key in _FINAL_TO_GROUP:
        return _FINAL_TO_GROUP[key]
    if key.startswith("ü"):
        key = "v" + key[1:]
    if key in _FINAL_TO_GROUP:
        return _FINAL_TO_GROUP[key]
    # 介音开头但不在表内（罕见）：剥掉介音再查
    if key[0] in "iyu" and len(key) > 1:
        return _normalize_rhyme(key[1:])
    return key


def _same_rhyme(a: str, b: str) -> bool:
    if not a or not b:
        return False
    na, nb = _normalize_rhyme(a), _normalize_rhyme(b)
    return a == b or na == nb


def validate_payload(
    payload: Dict[str, Any],
    mode: str,
    summary: Optional[ChatSummary],
    style: Optional[str] = None,
) -> List[str]:
    """返回问题列表，空列表表示通过。"""
    issues: List[str] = []
    sections = payload.get("sections") or []
    if not sections:
        return ["sections 为空，没有任何歌词行"]

    all_lines = [line for _, line in flatten_sections(sections)]
    if len(all_lines) < 6:
        issues.append(f"总行数太少（只有 {len(all_lines)} 行），至少需要 6 行")

    bad_len = [x for x in all_lines if len(x) < 4 or len(x) > 20]
    if bad_len:
        issues.append(f"有 {len(bad_len)} 行字数不在 4-20 字范围内，例如「{bad_len[0][:24]}」")

    rhyme_mode = resolve_rhyme_mode(style, mode)
    if mode != "poem":
        choruses = [s.get("lines", []) for s in sections if s.get("type") in ("chorus", "hook")]
        if len(choruses) < 2:
            issues.append("副歌（chorus）不足 2 次，必须重复至少 2 次")
        elif choruses[0] != choruses[1]:
            issues.append("两次副歌文字不一致，必须完全重复")
        if not payload.get("title"):
            issues.append("缺少歌名 title")
        for sec_index, s in enumerate(sections):
            if s.get("type") in ("chorus", "hook") or len(s.get("lines", [])) < 2:
                continue
            ok, rate = check_rhyme(s.get("lines", []), rhyme_mode)
            if not ok:
                issues.append(
                    f"第 {sec_index + 1} 段（{s.get('type')}）押韵率偏低（{rate:.0%}），请按「{RHYME_MODE_LABELS.get(rhyme_mode, rhyme_mode)}」修改"
                )
                break

    plain = to_plain_text(payload)
    banned_hit = [c for c in BANNED_CLICHES if c in plain]
    if banned_hit:
        issues.append(f"出现了禁止的套话：「{banned_hit[0]}」")

    if summary is not None:
        details = summary.keywords + summary.golden_lines + [summary.last_message]
        # 统计命中的具体素材（取 2 字以上的词，人名词也算）
        hit = 0
        for item in details:
            if not item:
                continue
            if len(item) >= 2 and item[:2] in plain:
                hit += 1
        for p in summary.participants:
            name = p.get("name", "")
            if name and name in plain:
                hit += 1
        if hit < 2:
            issues.append("歌词没有引用足够的聊天素材，至少需要 2 个具体细节（人名/高频词/原话）")

    return issues
