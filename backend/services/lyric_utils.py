"""
Lyric JSON parsing / normalization / formatting helpers.

Split out of lyric_engine so validation, scoring and generation can share them
without pulling in the whole prompt/template layer.
"""
from __future__ import annotations

import json
import re
from typing import Any, Dict, List, Optional, Tuple

from backend.services.chat_parser import ChatSummary
from backend.services.lyric_styles import SECTION_ALIASES, SECTION_LABELS

# ==================== JSON 解析与规范化 ====================


def _strip_code_fence(raw: str) -> str:
    text = (raw or "").strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    return text.strip()


def extract_json_object(raw: str) -> Optional[Dict[str, Any]]:
    """从模型输出中尽力提取 JSON 对象。"""
    text = _strip_code_fence(raw)
    try:
        obj = json.loads(text)
        return obj if isinstance(obj, dict) else None
    except json.JSONDecodeError:
        pass
    match = re.search(r"\{[\s\S]*\}", text)
    if not match:
        return None
    candidate = match.group(0)
    try:
        obj = json.loads(candidate)
        return obj if isinstance(obj, dict) else None
    except json.JSONDecodeError:
        # 常见修复：去掉尾逗号
        fixed = re.sub(r",\s*([}\]])", r"\1", candidate)
        try:
            obj = json.loads(fixed)
            return obj if isinstance(obj, dict) else None
        except json.JSONDecodeError:
            return None


def normalize_section_type(value: Any) -> str:
    raw = str(value or "").strip().lower()
    raw = raw.strip("【】[]")
    return SECTION_ALIASES.get(raw, "verse")


def normalize_payload(
    payload: Dict[str, Any],
    mode: str,
    style: Optional[str],
    summary: Optional[ChatSummary],
    user_text: str,
) -> Dict[str, Any]:
    """把模型输出规整成固定结构，容忍缺字段 / 别名。"""
    title = str(payload.get("title") or "").strip() or _fallback_title(summary, user_text)
    bpm = payload.get("bpm")
    try:
        bpm = int(float(bpm))
    except (TypeError, ValueError):
        bpm = 90 if mode != "poem" else 0
    bpm = max(0, min(200, bpm))

    sections_raw = payload.get("sections")
    sections: List[Dict[str, Any]] = []
    if isinstance(sections_raw, list):
        for item in sections_raw:
            if not isinstance(item, dict):
                continue
            sec_type = normalize_section_type(item.get("type") or item.get("section"))
            lines_raw = item.get("lines")
            if isinstance(lines_raw, str):
                lines_raw = [lines_raw]
            lines = [
                _clean_line(x)
                for x in (lines_raw or [])
                if isinstance(x, str) and _clean_line(x)
            ]
            if lines:
                sections.append({"type": sec_type, "lines": lines[:8]})
    if not sections:
        # 兜底：没有 sections 时使用 lines 字段
        flat = payload.get("lines") or payload.get("text") or []
        if isinstance(flat, str):
            flat = [x for x in flat.splitlines() if x.strip()]
        flat = [_clean_line(x) for x in flat if isinstance(x, str) and _clean_line(x)]
        if flat:
            sections = [{"type": "verse", "lines": flat[:8]}]

    emotion = str(payload.get("emotion") or (summary.emotion if summary else "nostalgic")).strip().lower()
    story_raw = payload.get("story")
    story: Dict[str, str] = {}
    if isinstance(story_raw, dict):
        for key in ("relationship", "turning_point", "ending"):
            val = story_raw.get(key)
            if isinstance(val, str) and val.strip():
                story[key] = val.strip()[:30]
    return {
        "title": title[:20],
        "style": style or str(payload.get("style") or ("modern" if mode == "poem" else "douyin_sad")),
        "bpm": bpm,
        "emotion": emotion,
        "story": story,
        "sections": sections,
    }


def _clean_line(line: str) -> str:
    text = line.strip()
    text = re.sub(r"^[【\[]([^】\]]{1,10})[】\]]\s*", "", text)
    text = re.sub(r"^\s*\d+[.、)]\s*", "", text)
    text = text.strip("「」\"'“” ")
    return text.strip()


def _fallback_title(summary: Optional[ChatSummary], text: str) -> str:
    if summary and summary.keywords:
        return summary.keywords[0][:10]
    clean = re.sub(r"\s+", " ", (text or "").strip())
    return (clean[:10] or "未命名")


def flatten_sections(sections: List[Dict[str, Any]]) -> List[Tuple[str, str]]:
    rows: List[Tuple[str, str]] = []
    for section in sections:
        for line in section.get("lines", []):
            rows.append((section.get("type", "verse"), line))
    return rows


def to_plain_text(payload: Dict[str, Any], with_markers: bool = False) -> str:
    """把结构化结果转成纯文本（可选保留【段落】标记）。"""
    lines: List[str] = []
    for section in payload.get("sections", []):
        sec_type = section.get("type", "verse")
        if with_markers:
            lines.append(f"【{SECTION_LABELS.get(sec_type, sec_type)}】")
        lines.extend(section.get("lines", []))
    return "\n".join(lines)


def to_lrc(payload: Dict[str, Any], bpm: Optional[int] = None) -> str:
    """生成 LRC 时间轴：按 BPM 与每行字数估算时间。"""
    effective_bpm = bpm or payload.get("bpm") or 90
    if effective_bpm <= 0:
        effective_bpm = 90
    beat_sec = 60.0 / effective_bpm
    lines_out: List[str] = []
    t = 0.0
    for section in payload.get("sections", []):
        sec_type = section.get("type", "verse")
        if sec_type in ("chorus", "hook"):
            t += beat_sec * 2
        for line in section.get("lines", []):
            ms = int(t * 1000)
            mm = ms // 60000
            ss = (ms % 60000) // 1000
            cs = (ms % 1000) // 10
            lines_out.append(f"[{mm:02d}:{ss:02d}.{cs:02d}] {line}")
            # 每字约半拍，最短 1 拍
            t += max(1.0, len(line) * 0.5) * beat_sec
    return "\n".join(lines_out)


def extract_hook(payload: Dict[str, Any]) -> str:
    """优先取第一次副歌的第一行，其次取出现次数最多的行。"""
    sections = payload.get("sections") or []
    for section in sections:
        if section.get("type") in ("chorus", "hook") and section.get("lines"):
            return section["lines"][0]
    lines = [line for _, line in flatten_sections(sections)]
    if not lines:
        return ""
    counts = {line: lines.count(line) for line in set(lines)}
    return max(counts, key=counts.get)
