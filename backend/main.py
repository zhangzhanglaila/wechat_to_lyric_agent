"""
WeChat2Song / GenWriter Agent - FastAPI Backend
"""
from __future__ import annotations

import json
import logging
import os
import time
from contextlib import asynccontextmanager

from backend.config import get_settings

# 尽早加载 .env（pydantic-settings 在 get_settings() 时读取；这里兼容其他模块直接读 os.environ）
try:
    from dotenv import load_dotenv

    load_dotenv(override=False)
except Exception:  # pragma: no cover
    pass

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from backend.api.generate import router as generate_router
from backend.api.sing import router as sing_router
from agent_os.audio_engine import prune_output_dir

logging.basicConfig(
    level=os.getenv("LOG_LEVEL", "INFO"),
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
logger = logging.getLogger("backend.main")


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    settings.sing_output_path.mkdir(parents=True, exist_ok=True)
    removed = prune_output_dir(
        str(settings.sing_output_path),
        settings.output_retention_hours,
        settings.max_output_files,
    )
    if removed:
        logger.info("pruned %s stale output files", removed)
    if not settings.llm_configured:
        logger.warning("LLM API Key 未配置：将以 Demo 模式运行（返回内置样例）")
    yield


app = FastAPI(
    title="WeChat2Song API",
    description="微信聊天记录、关键词或故事转中文歌词，并继续生成可播放歌曲 demo。",
    version="2.0.0",
    docs_url="/docs",
    redoc_url="/redoc",
    lifespan=lifespan,
)

# CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def request_logging_middleware(request: Request, call_next):
    """请求级日志：方法、路径、状态码、耗时、X-Request-ID。"""
    import uuid

    incoming = request.headers.get("x-request-id") or ""
    req_id = incoming[:32] if incoming else uuid.uuid4().hex[:12]
    t0 = time.perf_counter()
    try:
        response = await call_next(request)
    except Exception:
        elapsed = time.perf_counter() - t0
        logger.exception(
            json.dumps(
                {
                    "event": "http_request",
                    "request_id": req_id,
                    "method": request.method,
                    "path": request.url.path,
                    "status": 500,
                    "duration_ms": round(elapsed * 1000, 1),
                },
                ensure_ascii=False,
            )
        )
        raise
    elapsed = time.perf_counter() - t0
    response.headers["X-Request-ID"] = req_id
    # 静态资源和文档页面不刷屏
    path = request.url.path
    if not (path.startswith("/assets/") or path in ("/favicon.ico", "/docs", "/redoc", "/openapi.json")):
        logger.info(
            json.dumps(
                {
                    "event": "http_request",
                    "request_id": req_id,
                    "method": request.method,
                    "path": path,
                    "status": response.status_code,
                    "duration_ms": round(elapsed * 1000, 1),
                },
                ensure_ascii=False,
            )
        )
    return response


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception):
    logger.exception("unhandled error on %s %s", request.method, request.url.path)
    return JSONResponse(
        status_code=500,
        content={"detail": f"服务内部错误：{type(exc).__name__}"},
    )


@app.get("/api/health", tags=["系统"])
async def health():
    settings = get_settings()
    return {
        "status": "ok",
        "llm_configured": settings.llm_configured,
        "demo_mode": settings.demo_mode or not settings.llm_configured,
        "model": settings.model_name,
        "time": int(time.time()),
    }


app.include_router(generate_router)
app.include_router(sing_router)

# 输出目录静态文件服务（兼容直接访问 /output/sing/<file>）
output_dir = os.path.join(os.path.dirname(__file__), "..", "output")
os.makedirs(os.path.join(output_dir, "sing"), exist_ok=True)
app.mount("/output", StaticFiles(directory=output_dir), name="output")

# 前端静态文件（打包后）
dist_dir = os.path.join(os.path.dirname(__file__), "..", "frontend", "dist")
if os.path.isdir(dist_dir):
    app.mount("/", StaticFiles(directory=dist_dir, html=True), name="static")
else:
    @app.get("/")
    async def root():
        return {"msg": "frontend/dist not found. Run: cd frontend && npm run build"}


if __name__ == "__main__":
    import uvicorn

    print()
    print("WeChat2Song / GenWriter Agent")
    print("   Server:  http://localhost:8000")
    print("   API:     http://localhost:8000/docs")
    print()
    uvicorn.run("backend.main:app", host="0.0.0.0", port=8000, reload=True)
