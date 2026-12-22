"""
Section Rewriter - 局部改写服务

把「只改这一段」的能力独立成可测试的服务：
- Demo 模式：确定性改写，便于前端/测试演示
- 真实模式：单次 LLM 调用，只返回目标段；副歌改写时自动同步所有副歌段
"""
from __future__ import annotations

import time
from typing import Any, Dict, List, Optional

from backend.config import get_settings
from backend.schemas.generate import SectionRewriteRequest
from backend.services.chat_parser import ChatSummary
from backend.services.demo_data import demo_lyric_payload
from backend.services.llm_client import LLMError, get_client
from backend.services.lyric_engine import (
    STYLE_LABELS,
    apply_section_rewrite,
    build_section_rewrite_messages,
    evaluate_quality,
    extract_hook,
    extract_rewritten_section,
    normalize_payload,
    to_lrc,
    to_plain_text,
    validate_payload,
)


def _demo_mode() -> bool:
    settings = get_settings()
    return settings.demo_mode or not settings.llm_configured


def _demo_new_lines(payload: Dict[str, Any], index: int, mode: str, style: Optional[str], summary: Optional[ChatSummary], preset: Optional[str]) -> List[str]:
    sections = payload.get("sections") or []
    target = sections[index]
    if target.get("type") in ("chorus", "hook"):
        if preset == "change_hook":
            return ["樱花开了 你会来", "白裙子 又飘回人海", "说好的 永远都在", "风吹散了阴霾"]
        base = demo_lyric_payload(mode, style, summary)
        chorus = next((s["lines"] for s in base.get("sections", []) if s.get("type") == "chorus"), [])
        return list(chorus)
    return [f"{line}（改写）" if len(line) < 16 else line[:16] for line in target.get("lines", [])]


async def rewrite_section_service(req: SectionRewriteRequest) -> Dict[str, Any]:
    """执行局部改写，返回完整的新歌词与对比信息。"""
    payload = dict(req.lyric or {})
    sections = payload.get("sections") or []
    if not (0 <= req.section_index < len(sections)):
        raise ValueError("section_index 超出范围")

    style = req.style or payload.get("style")
    mode = req.mode or payload.get("mode") or "lyrics"
    summary = ChatSummary.from_dict(req.chat_summary) if req.chat_summary else None

    if _demo_mode():
        new_lines = _demo_new_lines(payload, req.section_index, mode, style, summary, req.preset)
        new_payload = apply_section_rewrite(payload, req.section_index, new_lines)
        new_payload = normalize_payload(new_payload, mode, style, summary, "")
        score, details = evaluate_quality(new_payload, mode, summary, style)
        return _build_response(
            payload, new_payload, mode, style, summary, score, details,
            demo=True, issues=validate_payload(new_payload, mode, summary, style),
        )

    client = get_client()
    system, user = build_section_rewrite_messages(
        payload, req.section_index, instruction=req.instruction, preset=req.preset,
        style=style, mode=mode, summary=summary,
    )
    t0 = time.time()
    try:
        raw = await client.complete(system, user, temperature=0.6)
    except LLMError as e:
        raise e
    new_lines = extract_rewritten_section(raw)
    if not new_lines:
        raise LLMError("模型没有返回可用的改写结果，请重试", code="REWRITE_PARSE_ERROR")
    new_payload = apply_section_rewrite(payload, req.section_index, new_lines)
    new_payload = normalize_payload(new_payload, mode, style, summary, "")
    score, details = evaluate_quality(new_payload, mode, summary, style)
    return _build_response(
        payload, new_payload, mode, style, summary, score, details,
        demo=False, issues=validate_payload(new_payload, mode, summary, style),
        elapsed=round(time.time() - t0, 2),
    )


def _build_response(
    old_payload, new_payload, mode, style, summary, score, details,
    demo=False, issues=None, elapsed=0.0,
) -> Dict[str, Any]:
    hook = extract_hook(new_payload) if mode != "poem" else ""
    plain = to_plain_text(new_payload)
    marked = to_plain_text(new_payload, with_markers=True)
    label = STYLE_LABELS.get(style or "", style or new_payload.get("style", ""))
    return {
        "lyric": {**new_payload, "mode": mode, "title": new_payload.get("title", "")},
        "title": new_payload.get("title", ""),
        "style": label,
        "style_key": style or new_payload.get("style", ""),
        "bpm": new_payload.get("bpm", 0),
        "emotion": new_payload.get("emotion") or (summary.emotion if summary else "nostalgic"),
        "lyric_text": plain,
        "lyric_marked": marked,
        "lrc": to_lrc(new_payload, new_payload.get("bpm")),
        "sections": new_payload.get("sections", []),
        "story": new_payload.get("story", {}),
        "hook": hook,
        "optimized_text": plain,
        "optimized_hook": hook,
        "optimized_score": score,
        "optimized_score_details": details,
        "issues": issues or [],
        "demo": demo,
        "elapsed": elapsed,
        "chat_summary": summary.to_dict() if summary else None,
        "previous_text": to_plain_text(old_payload),
    }
