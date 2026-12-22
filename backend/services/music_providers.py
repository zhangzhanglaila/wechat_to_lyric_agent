"""
Music providers - 可插拔的音乐生成后端

当前支持：
- local: 内置引擎（确定性旋律 + 多轨编曲 + 共振峰歌声 + 混音），默认
- http : 通用的「外部音乐生成服务」适配器（Suno 兼容 / MiniMax / Mureka 等可由网关适配）

HTTP 协议约定（便于任何服务用薄网关接入）：
  POST {MUSIC_API_BASE}/generate
    Header: Authorization: Bearer {MUSIC_API_KEY}
    Body: {"lyrics": "...", "style": "douyin_sad", "mode": "full", "tempo": 0}
    Response (同步): {"audio_url": "https://..."} 或 {"audio_base64": "..."}
    Response (异步): {"task_id": "..."} → 轮询 GET {MUSIC_API_BASE}/tasks/{task_id}
      直到 {"status": "succeeded", "audio_url": "..."} / {"status": "failed", "error": "..."}

任何失败都会向上抛出，由 singer 自动回退到 local 引擎并告知用户。
"""
from __future__ import annotations

import base64
import logging
import os
from typing import Any, Dict, Optional

from backend.config import get_settings

logger = logging.getLogger(__name__)

SUPPORTED_PROVIDERS = ("local", "http")


class MusicProviderError(Exception):
    """外部音乐服务失败（可回退 local）。"""


class HttpMusicProvider:
    """通用 HTTP 音乐生成适配器。"""

    def __init__(
        self,
        api_base: Optional[str] = None,
        api_key: Optional[str] = None,
        timeout: float = 180.0,
        poll_interval: float = 3.0,
        max_polls: int = 60,
    ):
        settings = get_settings()
        self.api_base = (api_base or settings.music_api_base or "").rstrip("/")
        self.api_key = (api_key or settings.music_api_key or "").strip()
        self.timeout = timeout
        self.poll_interval = poll_interval
        self.max_polls = max_polls

    def configured(self) -> bool:
        return bool(self.api_base)

    def _headers(self) -> Dict[str, str]:
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        return headers

    async def generate(
        self,
        lyrics: str,
        style: str,
        mode: str = "full",
        tempo: int = 0,
        output_dir: str = "",
        request_id: str = "",
    ) -> Dict[str, Any]:
        """调用外部服务生成歌曲，把音频保存到 output_dir，返回 {audio_path, filename, format, duration?}。"""

        import httpx

        if not self.configured():
            raise MusicProviderError("未配置 MUSIC_API_BASE")

        payload = {"lyrics": lyrics, "style": style, "mode": mode, "tempo": tempo, "request_id": request_id}
        try:
            async with httpx.AsyncClient(timeout=self.timeout) as client:
                resp = await client.post(f"{self.api_base}/generate", json=payload, headers=self._headers())
                if resp.status_code >= 400:
                    raise MusicProviderError(f"音乐服务返回 HTTP {resp.status_code}: {resp.text[:200]}")
                data = resp.json()
                if data.get("task_id") and not data.get("audio_url") and not data.get("audio_base64"):
                    data = await self._poll(client, str(data["task_id"]))
                return await self._save_audio(client, data, output_dir, request_id)
        except MusicProviderError:
            raise
        except Exception as e:  # network / timeout / parse
            raise MusicProviderError(f"音乐服务请求失败：{type(e).__name__}") from e

    async def _poll(self, client, task_id: str) -> Dict[str, Any]:
        import asyncio

        for _ in range(self.max_polls):
            await asyncio.sleep(self.poll_interval)
            resp = await client.get(f"{self.api_base}/tasks/{task_id}", headers=self._headers())
            if resp.status_code >= 400:
                raise MusicProviderError(f"查询任务失败 HTTP {resp.status_code}")
            data = resp.json()
            status = str(data.get("status", "")).lower()
            if status in ("succeeded", "success", "done", "completed") or data.get("audio_url") or data.get("audio_base64"):
                return data
            if status in ("failed", "error", "cancelled"):
                raise MusicProviderError(f"音乐服务生成失败：{data.get('error') or status}")
        raise MusicProviderError("音乐服务生成超时")

    async def _save_audio(
        self, client, data: Dict[str, Any], output_dir: str, request_id: str
    ) -> Dict[str, Any]:
        audio_bytes: Optional[bytes] = None
        if data.get("audio_base64"):
            try:
                audio_bytes = base64.b64decode(data["audio_base64"])
            except Exception as e:
                raise MusicProviderError("audio_base64 解码失败") from e
        elif data.get("audio_url"):
            try:
                r = await client.get(str(data["audio_url"]))
                if r.status_code >= 400:
                    raise MusicProviderError(f"下载音频失败 HTTP {r.status_code}")
                audio_bytes = r.content
            except MusicProviderError:
                raise
            except Exception as e:
                raise MusicProviderError(f"下载音频失败：{type(e).__name__}") from e
        else:
            raise MusicProviderError("音乐服务没有返回音频")

        if not audio_bytes:
            raise MusicProviderError("音乐服务返回了空音频")

        fmt = str(data.get("format") or "").lower().lstrip(".")
        if fmt not in ("mp3", "wav"):
            fmt = "wav" if audio_bytes[:4] == b"RIFF" else "mp3"
        os.makedirs(output_dir, exist_ok=True)
        filename = f"{request_id or 'music'}.{fmt}"
        audio_path = os.path.join(output_dir, filename)
        with open(audio_path, "wb") as f:
            f.write(audio_bytes)
        return {
            "audio_path": audio_path,
            "filename": filename,
            "format": fmt,
            "duration": float(data.get("duration") or 0),
            "provider": "http",
        }


def get_http_provider() -> HttpMusicProvider:
    return HttpMusicProvider()


def resolve_provider_name() -> str:
    """读取配置并规范化；未知值回退 local。"""
    name = (get_settings().music_provider or "local").strip().lower()
    if name not in SUPPORTED_PROVIDERS:
        logger.warning("未知 MUSIC_PROVIDER=%s，回退 local", name)
        return "local"
    return name
