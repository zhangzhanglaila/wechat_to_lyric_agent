"""
Transparent rule-based lyric quality scoring.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

from backend.services.chat_parser import ChatSummary
from backend.services.lyric_styles import BANNED_CLICHES, resolve_rhyme_mode
from backend.services.lyric_validation import check_rhyme, double_rhyme_rate
from backend.services.lyric_utils import extract_hook, flatten_sections, to_plain_text

# ==================== 质量检查评分（透明规则，不做伪评分） ====================


def _detail_hits(plain: str, summary: Optional[ChatSummary]) -> int:
    if summary is None:
        return 0
    hit = 0
    seen: set = set()
    items: List[str] = list(summary.keywords) + list(summary.golden_lines) + [summary.last_message]
    for p in summary.participants:
        items.append(p.get("name", ""))
    for item in items:
        if not item or len(item) < 2 or item in seen:
            continue
        seen.add(item)
        if item[:2] in plain or (len(item) >= 4 and item[:4] in plain):
            hit += 1
    return hit


def evaluate_quality(
    payload: Dict[str, Any],
    mode: str,
    summary: Optional[ChatSummary],
    style: Optional[str] = None,
) -> Tuple[float, Dict[str, float]]:
    """
    用可解释的规则给出 0-1 质量分（只用于展示/对比，不假装是审美判断）：
    - structure: 有副歌重复、段落完整
    - line_length: 行长度合规率
    - rhyme: 段落押韵率
    - detail: 聊天素材命中率
    - hook: Hook 是否简洁可记
    - freshness: 未出现禁用套话
    """
    sections = payload.get("sections") or []
    all_lines = [line for _, line in flatten_sections(sections)]
    details: Dict[str, float] = {}

    # structure
    if mode == "poem":
        details["structure"] = 1.0 if len(sections) >= 3 else 0.5
    else:
        choruses = [s.get("lines", []) for s in sections if s.get("type") in ("chorus", "hook")]
        if len(choruses) >= 2 and choruses[0] == choruses[1]:
            details["structure"] = 1.0
        elif len(choruses) >= 1:
            details["structure"] = 0.6
        else:
            details["structure"] = 0.2

    # line length
    if all_lines:
        ok = sum(1 for x in all_lines if 4 <= len(x) <= 20)
        details["line_length"] = round(ok / len(all_lines), 2)
    else:
        details["line_length"] = 0.0

    # rhyme average across sections (respects style rhyme mode)
    rhyme_mode = resolve_rhyme_mode(style, mode)
    rates: List[float] = []
    for s in sections:
        lines = s.get("lines", [])
        if len(lines) >= 2:
            _, rate = check_rhyme(lines, rhyme_mode)
            rates.append(rate)
    details["rhyme"] = round(sum(rates) / len(rates), 2) if rates else (1.0 if mode == "poem" else 0.0)

    # double rhyme (双押) for rap
    non_chorus_lines: List[str] = []
    for s in sections:
        if s.get("type") not in ("chorus", "hook"):
            non_chorus_lines.extend(s.get("lines", []))
    if mode != "poem" and rhyme_mode == "all":
        details["double_rhyme"] = round(double_rhyme_rate(non_chorus_lines), 2)

    # detail
    plain = to_plain_text(payload)
    if summary is not None:
        hits = _detail_hits(plain, summary)
        details["detail"] = round(min(1.0, hits / 4.0), 2)
    else:
        details["detail"] = 1.0  # 非聊天输入不适用

    # hook
    hook = extract_hook(payload) if mode != "poem" else ""
    if mode == "poem":
        details["hook"] = 1.0
    elif hook and 3 <= len(hook) <= 12:
        details["hook"] = 1.0
    elif hook:
        details["hook"] = 0.6
    else:
        details["hook"] = 0.0

    # freshness
    banned_hit = any(c in plain for c in BANNED_CLICHES)
    details["freshness"] = 0.0 if banned_hit else 1.0

    weights = {
        "structure": 0.20,
        "line_length": 0.15,
        "rhyme": 0.15,
        "detail": 0.25,
        "hook": 0.15,
        "freshness": 0.10,
    }
    if "double_rhyme" in details:
        weights = {**weights, "double_rhyme": 0.10}
        weights["rhyme"] = 0.10
    total = sum(details[k] * w for k, w in weights.items())
    details["total"] = round(min(1.0, total), 2)
    return details["total"], details
