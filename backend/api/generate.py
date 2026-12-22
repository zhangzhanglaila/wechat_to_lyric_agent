from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse
from backend.schemas.generate import (
    ChatParseRequest,
    GenerateRequest,
    GenerateResponse,
    SectionRewriteRequest,
)
from backend.services.chat_parser import analyze_chat
from backend.services.generator import stream_generate_async

router = APIRouter(prefix="/api", tags=["歌词生成"])


@router.get("/test_llm")
async def test_llm():
    """测试 LLM 连通性。"""
    from backend.services.llm_client import ping

    ok, message, elapsed = await ping()
    if ok:
        return {"status": "success", "elapsed": elapsed, "response": message}
    return {"status": "error", "elapsed": elapsed, "error": message}


@router.post("/chat/parse")
async def parse_chat(req: ChatParseRequest):
    """解析聊天记录并抽取素材（说话人、关键词、金句、情绪）。"""
    try:
        summary = analyze_chat(req.text)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    return summary.to_dict()


@router.post("/generate/rewrite-section")
async def rewrite_section(req: SectionRewriteRequest):
    """
    局部改写：只重写结构化歌词中的某一段（保留其它段落）。
    返回更新后的完整结构化歌词（含重新计算的 LRC / 质量分 / Hook）。
    """
    from backend.services.llm_client import LLMError
    from backend.services.section_rewriter import rewrite_section_service

    try:
        return await rewrite_section_service(req)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except LLMError as e:
        status = 503 if e.code in ("LLM_NOT_CONFIGURED", "LLM_AUTH_ERROR") else 502
        raise HTTPException(status_code=status, detail=str(e))


@router.post("/generate", response_model=GenerateResponse)
async def generate(req: GenerateRequest):
    """同步生成接口。"""
    final_event = None
    async for evt in stream_generate_async(req):
        if evt.get("step") == "final":
            final_event = evt
        elif evt.get("step") == "error":
            code = (evt.get("data") or {}).get("code", "GENERATION_ERROR")
            status = 503 if code in ("LLM_NOT_CONFIGURED", "LLM_AUTH_ERROR") else 500
            raise HTTPException(status_code=status, detail=evt.get("msg", "生成失败"))
    return final_event["data"] if final_event else {}


@router.post("/generate/stream")
async def generate_stream(req: GenerateRequest):
    """SSE 流式生成接口，实时推送生成步骤和 token。"""
    import json

    async def event_stream():
        try:
            async for evt in stream_generate_async(req):
                yield f"data: {json.dumps(evt, ensure_ascii=False)}\n\n"
        except Exception as e:
            import traceback

            traceback.print_exc()
            error_payload = json.dumps(
                {"step": "error", "msg": f"服务内部错误：{type(e).__name__}", "data": {"code": "INTERNAL_ERROR"}},
                ensure_ascii=False,
            )
            yield f"data: {error_payload}\n\n"

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )
