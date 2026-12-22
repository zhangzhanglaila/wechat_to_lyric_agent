"""
Sing API - 唱歌功能路由

提供歌词→歌曲的生成接口，SSE 流式推送进度。
"""
import os
import json

from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse, FileResponse

from backend.config import get_settings
from backend.schemas.sing import SingRequest
from backend.services.singer import stream_sing_async

router = APIRouter(prefix="/api", tags=["唱歌"])


@router.post("/sing")
async def sing(req: SingRequest):
    """同步唱歌接口（内部消费 SSE 流，返回最终结果）。"""
    result = None
    async for evt in stream_sing_async(req):
        if evt.get("step") == "final":
            result = evt.get("data")
        elif evt.get("step") == "error":
            code = (evt.get("data") or {}).get("code", "SING_ERROR")
            raise HTTPException(status_code=400 if code in ("EMPTY_LYRICS", "INVALID_LYRICS") else 500, detail=evt.get("msg", "未知错误"))
    if result is None:
        raise HTTPException(status_code=500, detail="未生成结果")
    return result


@router.post("/sing/stream")
async def sing_stream(req: SingRequest):
    """SSE 流式唱歌接口：parse → melody → midi → synth → vocal → mix → final"""
    async def event_stream():
        try:
            async for evt in stream_sing_async(req):
                yield f"data: {json.dumps(evt, ensure_ascii=False)}\n\n"
        except Exception as e:
            error_payload = json.dumps(
                {"step": "error", "msg": f"服务内部错误：{type(e).__name__}", "data": {"code": "INTERNAL_ERROR"}},
                ensure_ascii=False,
            )
            yield f"data: {error_payload}\n\n"

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.get("/sing/audio/{filename}")
async def get_sing_audio(filename: str):
    """获取生成的音频文件（支持 wav / mp3）。"""
    if ".." in filename or "/" in filename or "\\" in filename:
        raise HTTPException(status_code=400, detail="无效文件名")

    output_dir = str(get_settings().sing_output_path)
    file_path = os.path.join(output_dir, filename)
    if not os.path.isfile(file_path):
        raise HTTPException(status_code=404, detail="音频文件不存在")

    if filename.endswith(".mp3"):
        media_type = "audio/mpeg"
    elif filename.endswith(".wav"):
        media_type = "audio/wav"
    else:
        media_type = "application/octet-stream"
    return FileResponse(file_path, media_type=media_type, filename=filename)
