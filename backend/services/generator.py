"""
Generator Service - 歌词 / 诗歌生成编排（SSE 流式 + JSON 结构化输出）

新链路（v2）：
  parse(聊天素材抽取) → prompt → llm 流式生成 JSON → 校验/定向重写 → final

- Simple Mode：单次 LLM，结构化 JSON，规则校验（押韵/字数/Hook 重复/素材引用）
- Advanced Mode：多候选生成 + LLM 评审（hook/imagery/fit/craft），可选 baseline 对比
- 未配置 API Key 或 DEMO_MODE=1 时返回内置样例，保证 clone 即可完整预览
"""
from __future__ import annotations

import asyncio
import json
import logging
import time
import uuid
from typing import Any, AsyncIterator, Dict, List, Optional

from backend.config import get_settings
from backend.services.chat_parser import ChatSummary, analyze_chat, parse_any, summarize
from backend.services.demo_data import demo_lyric_payload
from backend.services.llm_client import LLMClient, LLMError, get_client
from backend.services.lyric_engine import (
    STYLE_LABELS,
    build_judge_prompt,
    build_lyric_messages,
    evaluate_quality,
    extract_hook,
    extract_json_object,
    extract_partial_lines,
    flatten_sections,
    generate_lyrics,
    normalize_payload,
    parse_judge,
    style_label,
    to_lrc,
    to_plain_text,
    validate_payload,
)

logger = logging.getLogger(__name__)


def _log(request_id: str, status: str, **fields: Any) -> None:
    logger.info(
        json.dumps({"event": "generation", "request_id": request_id, "status": status, **fields}, ensure_ascii=False)
    )


def _emit(step: str, msg: str, data: Any, elapsed: float) -> Dict[str, Any]:
    payload: Dict[str, Any] = {"step": step, "msg": msg, "elapsed": round(elapsed, 2)}
    if data is not None:
        payload["data"] = data
    return payload


def _demo_mode() -> bool:
    settings = get_settings()
    return settings.demo_mode or not settings.llm_configured


# ==================== 聊天输入解析 ====================


def parse_input(text: Any) -> tuple[str, Optional[ChatSummary]]:
    """
    输入可能是：
    - 微信聊天纯文本（含说话人）
    - 很短的“关键词/一句话题目” → 不当聊天记录，summary=None
    - JSON 字符串 / 列表（WeFlow / ChatLab 导出）→ 聊天记录
    """
    raw_text = ""
    if isinstance(text, list):
        raw_text = json.dumps(text, ensure_ascii=False)
    else:
        raw_text = str(text or "")

    stripped = raw_text.strip()
    if not stripped:
        return "", None

    looks_structured = stripped[0] in "[{"
    try:
        messages = parse_any(stripped)
    except Exception:
        messages = []

    speakers = {m.speaker for m in messages if m.speaker}
    is_chat = (looks_structured and bool(messages)) or (len(messages) >= 3 and len(speakers) >= 2)
    if not is_chat:
        return stripped, None

    summary = summarize(messages)
    return stripped, summary


# ==================== 主入口 ====================


async def stream_generate_async(req) -> AsyncIterator[Dict[str, Any]]:
    """SSE 事件生成器。事件：parse / prompt / llm / token / candidate / rank / final / error"""
    t0 = time.time()
    request_id = uuid.uuid4().hex[:12]
    settings = get_settings()

    def emit(step: str, msg: str, data: Any = None) -> Dict[str, Any]:
        if isinstance(data, dict):
            data["request_id"] = request_id
        return _emit(step, msg, data, time.time() - t0)

    mode = getattr(req, "mode", "lyrics") or "lyrics"
    style = getattr(req, "style", None)
    advanced = bool(getattr(req, "advanced_mode", False))
    path = "advanced" if advanced else "fast"

    try:
        # -------- Step 1: 解析聊天素材 --------
        yield emit("parse", "解析输入与聊天素材...")
        raw_text, summary = await asyncio.to_thread(parse_input, req.text)
        if not raw_text:
            yield emit(
                "error",
                "输入为空，请粘贴聊天记录或一段描述。",
                {"code": "EMPTY_INPUT"},
            )
            return

        if summary is not None:
            yield emit(
                "parse",
                f"识别到聊天记录：{summary.message_count} 条消息 / {len(summary.participants)} 位说话人",
                {
                    "kind": "chat",
                    "summary": summary.to_dict(),
                },
            )
            yield emit(
                "emotion",
                f"情绪倾向：{summary.emotion}",
                {
                    "emotion": summary.emotion,
                    "emotion_scores": summary.emotion_scores,
                    "keywords": summary.keywords,
                    "golden_lines": summary.golden_lines,
                },
            )
        else:
            yield emit("parse", "按主题/关键词生成", {"kind": "topic"})
        await asyncio.sleep(0)

        # -------- Demo 模式 --------
        if _demo_mode():
            yield emit("prompt", "构造 prompt（Demo 模式，使用内置样例）", {"mode": "demo"})
            payload = demo_lyric_payload(mode, style, summary)
            for chunk in _demo_chunks(to_plain_text(payload)):
                yield emit("token", "", {"partial_text": chunk, "candidate_index": 1, "total": 1})
                await asyncio.sleep(0.04)
            score, details = evaluate_quality(payload, mode, summary)
            yield emit("final", "生成完成（Demo 模式）", _build_final(
                request_id, mode, path, style, raw_text, summary, payload, score, details,
                llm_calls=0, elapsed=time.time() - t0, demo=True,
            ))
            return

        client = get_client()

        # -------- 流式生成单个候选的辅助函数 --------
        async def stream_one_candidate(index: int, total: int) -> AsyncIterator[Dict[str, Any]]:
            system, user = build_lyric_messages(
                raw_text,
                summary,
                style,
                mode=mode,
                expression=getattr(req, "expression", None),
                lyric_density=getattr(req, "lyric_density", None),
                intensity=getattr(req, "intensity", None),
                seed_words=None,
            )
            raw_chunks: List[str] = []
            last_partial = ""
            try:
                async for delta in client.stream(system, user, temperature=0.75):
                    raw_chunks.append(delta)
                    raw = "".join(raw_chunks)
                    partial = extract_partial_lines(raw) or last_partial
                    if partial != last_partial:
                        last_partial = partial
                        yield emit(
                            "token",
                            "",
                            {
                                "candidate_index": index + 1,
                                "total": total,
                                "partial_text": partial,
                            },
                        )
            except LLMError as e:
                yield {"final_state": {"error": e}}
                return
            raw = "".join(raw_chunks)
            obj = extract_json_object(raw)
            if obj is None:
                yield {"final_state": {"raw": raw, "parse_failed": True}}
                return
            payload = normalize_payload(obj, mode, style, summary, raw_text)
            issues = validate_payload(payload, mode, summary)
            yield {"final_state": {"payload": payload, "issues": issues, "raw": raw}}

        # -------- Simple Mode --------
        if not advanced:
            yield emit("prompt", f"构造歌词 prompt（风格：{style_label(style, mode)}）", {
                "mode": "fast",
                "style": style_label(style, mode),
            })
            yield emit("llm", "LLM 正在创作...", None)
            await asyncio.sleep(0)

            state: Dict[str, Any] = {}
            async for item in stream_one_candidate(0, 1):
                if "final_state" in item:
                    state = item["final_state"]
                elif item.get("step") == "token":
                    yield item

            if state.get("error"):
                err: LLMError = state["error"]
                yield emit("error", str(err), {"code": err.code})
                return

            if state.get("parse_failed"):
                # 模型没按 JSON 输出：用文本兜底，但仍告知用户
                from backend.services.lyric_engine import _fallback_payload

                payload = _fallback_payload(state.get("raw", ""), raw_text, mode, style, summary)
                issues = validate_payload(payload, mode, summary)
            else:
                payload = state["payload"]
                issues = state.get("issues", [])

            llm_calls = 1
            # 定向重写一次
            if issues:
                yield emit("rewrite", f"校验发现 {len(issues)} 个问题，定向重写一次...", {"issues": issues})
                try:
                    result = await _rewrite_once(client, payload, issues, summary, raw_text, mode, style, req)
                    llm_calls += 1
                    if result is not None:
                        payload = result
                except LLMError as e:
                    logger.warning("rewrite failed: %s", e)

            score, details = evaluate_quality(payload, mode, summary)
            _log(request_id, "completed", path="fast", elapsed=round(time.time() - t0, 2), llm_calls=llm_calls)
            yield emit("final", "创作完成", _build_final(
                request_id, mode, path, style, raw_text, summary, payload, score, details,
                llm_calls=llm_calls, elapsed=time.time() - t0,
            ))
            return

        # -------- Advanced Mode --------
        num_candidates = max(1, min(int(getattr(req, "candidates", 2) or 2), 3))
        _log(request_id, "started", path="advanced", candidates=num_candidates, mode=mode, style=style)
        yield emit("prompt", f"构造 {num_candidates} 个候选 prompt", {"mode": "advanced"})
        yield emit("generate", f"并发生成 {num_candidates} 个候选歌词...", {"count": num_candidates})
        await asyncio.sleep(0)

        # 不同候选使用不同创作侧重，提高多样性
        angles = [
            "",
            "本候选请更侧重画面细节和具体动作，减少直接抒情。",
            "本候选请更侧重口语节奏与 Hook 的记忆点，副歌更短更有力。",
        ]
        candidate_payloads: List[Dict[str, Any]] = []
        errors: List[LLMError] = []

        async def run_candidate(idx: int) -> Optional[Dict[str, Any]]:
            extra = angles[idx % len(angles)]
            system, user = build_lyric_messages(
                raw_text,
                summary,
                style,
                mode=mode,
                expression=getattr(req, "expression", None),
                lyric_density=getattr(req, "lyric_density", None),
                intensity=getattr(req, "intensity", None),
                extra_instruction=extra,
            )
            raw_chunks: List[str] = []
            try:
                async for delta in client.stream(system, user, temperature=0.75 + idx * 0.05):
                    raw_chunks.append(delta)
            except LLMError as e:
                errors.append(e)
                return None
            raw = "".join(raw_chunks)
            obj = extract_json_object(raw)
            if obj is None:
                return None
            payload = normalize_payload(obj, mode, style, summary, raw_text)
            issues = validate_payload(payload, mode, summary)
            if issues:
                try:
                    rewritten = await _rewrite_once(
                        client, payload, issues, summary, raw_text, mode, style, req
                    )
                    if rewritten is not None:
                        payload = rewritten
                except LLMError:
                    pass
            score, details = evaluate_quality(payload, mode, summary)
            return {"payload": payload, "quality": score, "details": details}

        tasks = [asyncio.create_task(run_candidate(i)) for i in range(num_candidates)]
        results = await asyncio.gather(*tasks, return_exceptions=True)
        for r in results:
            if isinstance(r, dict):
                payload = r["payload"]
                candidate_payloads.append(r)
                yield emit(
                    "candidate",
                    f"候选 {len(candidate_payloads)} 生成完成",
                    {
                        "index": len(candidate_payloads),
                        "score": r["quality"],
                        "hook": extract_hook(payload),
                        "preview": to_plain_text(payload)[:80],
                        "text": to_plain_text(payload),
                    },
                )

        if not candidate_payloads:
            err = errors[0] if errors else LLMError("所有候选生成失败，请稍后重试")
            yield emit("error", str(err), {"code": getattr(err, "code", "LLM_ERROR")})
            return

        # LLM 评审
        best_entry = max(candidate_payloads, key=lambda x: x["quality"])
        judge_reason = ""
        if len(candidate_payloads) > 1:
            yield emit("rank", "LLM 评审候选中...", None)
            try:
                j_system, j_user = build_judge_prompt(
                    [c["payload"] for c in candidate_payloads], summary, style, mode
                )
                j_raw = await client.complete(j_system, j_user, temperature=0.2)
                judged = parse_judge(j_raw, len(candidate_payloads))
                if judged:
                    best_index = judged["best"] - 1
                    best_entry = candidate_payloads[best_index]
                    judge_reason = judged.get("reason", "")
                    yield emit("rank", f"评审已选出最佳候选（{judge_reason or '综合评分最高'}）", {
                        "scores": [
                            {"index": s["index"], "total": s["total"]} for s in judged["scores"]
                        ],
                        "best": judged["best"],
                        "reason": judge_reason,
                    })
            except LLMError as e:
                logger.warning("judge failed: %s", e)
                yield emit("rank", "评审失败，使用规则分最高候选", None)

        payload = best_entry["payload"]
        score, details = evaluate_quality(payload, mode, summary)
        _log(request_id, "completed", path="advanced", elapsed=round(time.time() - t0, 2))
        final_data = _build_final(
            request_id, mode, path, style, raw_text, summary, payload, score, details,
            llm_calls=num_candidates + 1, elapsed=time.time() - t0,
        )
        final_data["candidates"] = [
            {
                "index": i + 1,
                "text": to_plain_text(c["payload"]),
                "score": c["quality"],
                "hook": extract_hook(c["payload"]),
            }
            for i, c in enumerate(candidate_payloads)
        ]
        final_data["explanation"]["judge_reason"] = judge_reason
        yield emit("final", "创作完成", final_data)

    except LLMError as e:
        _log(request_id, "failed", error=str(e), code=e.code)
        yield emit("error", str(e), {"code": e.code, "elapsed": round(time.time() - t0, 2)})
    except Exception as e:  # pragma: no cover - defensive
        logger.exception("generation failed")
        _log(request_id, "failed", error=type(e).__name__)
        yield emit("error", f"生成失败：{type(e).__name__}", {"code": "GENERATION_ERROR"})


# ==================== 辅助 ====================


async def _rewrite_once(
    client: LLMClient,
    payload: Dict[str, Any],
    issues: List[str],
    summary: Optional[ChatSummary],
    raw_text: str,
    mode: str,
    style: Optional[str],
    req,
) -> Optional[Dict[str, Any]]:
    from backend.services.lyric_engine import build_rewrite_prompt

    system, user = build_rewrite_prompt(
        payload,
        issues,
        summary,
        mode,
        style,
        getattr(req, "expression", None),
        getattr(req, "lyric_density", None),
    )
    raw = await client.complete(system, user, temperature=0.55)
    obj = extract_json_object(raw)
    if obj is None:
        return None
    new_payload = normalize_payload(obj, mode, style, summary, raw_text)
    new_issues = validate_payload(new_payload, mode, summary)
    if len(new_issues) <= len(issues):
        return new_payload
    return None


def _build_final(
    request_id: str,
    mode: str,
    path: str,
    style: Optional[str],
    raw_text: str,
    summary: Optional[ChatSummary],
    payload: Dict[str, Any],
    score: float,
    details: Dict[str, float],
    llm_calls: int,
    elapsed: float,
    demo: bool = False,
) -> Dict[str, Any]:
    hook = extract_hook(payload) if mode != "poem" else ""
    plain = to_plain_text(payload)
    marked = to_plain_text(payload, with_markers=True)
    label = STYLE_LABELS.get(style or "", style or payload.get("style", ""))
    return {
        "request_id": request_id,
        "mode": mode,
        "path": "demo" if demo else path,
        "title": payload.get("title", ""),
        "style": label,
        "style_key": style or payload.get("style", ""),
        "bpm": payload.get("bpm", 0),
        "emotion": payload.get("emotion") or (summary.emotion if summary else "nostalgic"),
        "lyric_text": plain,
        "lyric_marked": marked,
        "lrc": to_lrc(payload, payload.get("bpm")),
        "sections": payload.get("sections", []),
        "hook": hook,
        # 兼容旧前端/旧字段
        "optimized_text": plain,
        "optimized_hook": hook,
        "optimized_score": score,
        "optimized_score_details": details,
        "baseline_text": "",
        "baseline_hook": "",
        "baseline_score": 0.0,
        "baseline_score_details": {},
        "delta": 0.0,
        "explanation": {
            "emotion_arc": f"{payload.get('emotion', 'nostalgic')}",
            "style_decisions": {
                "style": label,
                "expression": getattr_for_explanation(payload),
                "bpm": payload.get("bpm", 0),
            },
            "structure_type": "sections-json",
            "hook_strategy": "chorus-repeat",
            "objective_weights": None,
            "optimization_steps": [],
            "final_refine_steps": 0,
        },
        "candidates": [
            {"index": 1, "text": plain, "score": score, "hook": hook}
        ],
        "chat_summary": summary.to_dict() if summary else None,
        "observability": {
            "request_id": request_id,
            "total_elapsed": round(elapsed, 2),
            "llm_calls": llm_calls,
            "demo": demo,
        },
    }


def getattr_for_explanation(payload: Dict[str, Any]) -> str:
    return "direct"


def _demo_chunks(text: str, size: int = 12) -> List[str]:
    out: List[str] = []
    for i in range(0, len(text), size):
        out.append(text[: i + size])
    return out or [text]
