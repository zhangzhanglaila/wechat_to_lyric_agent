"""
LLM Client - OpenAI-compatible async client via the official `openai` SDK.

Replaces the hand-rolled urllib code in art_layer.py and fixes:
- typed errors (auth / rate limit / timeout / empty response)
- retries with exponential backoff on transient failures
- real async streaming (no polling thread)
- no tracebacks leaked to clients
"""
from __future__ import annotations

import asyncio
import logging
import time
from typing import AsyncIterator, Optional, Tuple

from backend.config import get_settings

logger = logging.getLogger(__name__)


class LLMError(Exception):
    """Base class for LLM failures (safe to show to users)."""

    code = "LLM_ERROR"

    def __init__(self, message: str, code: Optional[str] = None):
        super().__init__(message)
        if code:
            self.code = code


class LLMConfigError(LLMError):
    code = "LLM_NOT_CONFIGURED"


class LLMAuthError(LLMError):
    code = "LLM_AUTH_ERROR"


class LLMRateLimitError(LLMError):
    code = "LLM_RATE_LIMIT"


class LLMTimeoutError(LLMError):
    code = "LLM_TIMEOUT"


class LLMClient:
    """Thin async wrapper around AsyncOpenAI chat completions."""

    def __init__(
        self,
        api_key: Optional[str] = None,
        base_url: Optional[str] = None,
        model: Optional[str] = None,
        max_retries: Optional[int] = None,
    ):
        settings = get_settings()
        self.api_key = api_key if api_key is not None else settings.openai_api_key
        self.base_url = base_url or settings.openai_api_base
        self.model = model or settings.model_name
        self.max_retries = settings.llm_max_retries if max_retries is None else max_retries
        self._client = None

    def _configured(self) -> bool:
        key = (self.api_key or "").strip()
        return bool(key) and "your-api-key" not in key

    def _get_client(self):
        if not self._configured():
            raise LLMConfigError(
                "未配置 LLM API Key：请在 .env 中设置 OPENAI_API_KEY（参考 .env.example）"
            )
        if self._client is None:
            from openai import AsyncOpenAI

            self._client = AsyncOpenAI(
                api_key=self.api_key,
                base_url=self.base_url,
                timeout=get_settings().llm_timeout_seconds,
                max_retries=0,  # we handle retries ourselves
            )
        return self._client

    @staticmethod
    def _classify(exc: Exception) -> LLMError:
        name = type(exc).__name__.lower()
        status = getattr(exc, "status_code", None)
        if status in (401, 403) or "authentication" in name:
            return LLMAuthError("LLM 鉴权失败（API Key 无效或无权限），请检查 .env 配置")
        if status == 429 or "ratelimit" in name:
            return LLMRateLimitError("LLM 请求过于频繁（限流），请稍后重试")
        if "timeout" in name or isinstance(exc, asyncio.TimeoutError):
            return LLMTimeoutError("LLM 响应超时，请稍后重试")
        if status and status >= 500:
            return LLMError("LLM 服务暂时不可用，请稍后重试", code="LLM_UPSTREAM")
        return LLMError(f"LLM 调用失败：{type(exc).__name__}", code="LLM_ERROR")

    @staticmethod
    def _retryable(err: LLMError) -> bool:
        return err.code in ("LLM_RATE_LIMIT", "LLM_TIMEOUT", "LLM_UPSTREAM")

    def _messages(self, system: str, user: str) -> list:
        msgs = []
        if system:
            msgs.append({"role": "system", "content": system})
        msgs.append({"role": "user", "content": user})
        return msgs

    async def complete(
        self,
        system: str,
        user: str,
        temperature: float = 0.75,
        timeout: Optional[float] = None,
        max_tokens: Optional[int] = None,
    ) -> str:
        """Return full completion text, with retries on transient errors."""
        client = self._get_client()
        effective_timeout = timeout or get_settings().llm_timeout_seconds
        last_err: Optional[LLMError] = None
        attempts = self.max_retries + 1
        for attempt in range(attempts):
            try:
                kwargs = {
                    "model": self.model,
                    "messages": self._messages(system, user),
                    "temperature": temperature,
                }
                if max_tokens:
                    kwargs["max_tokens"] = max_tokens
                resp = await asyncio.wait_for(
                    client.chat.completions.create(**kwargs), timeout=effective_timeout
                )
                content = ""
                if resp.choices:
                    content = (resp.choices[0].message.content or "").strip()
                if not content:
                    raise LLMError("LLM 返回了空内容", code="LLM_EMPTY")
                return content
            except LLMError as e:
                last_err = e
            except Exception as e:  # openai.* errors and timeouts
                last_err = self._classify(e)
            if last_err and self._retryable(last_err) and attempt < attempts - 1:
                wait = min(8.0, 1.5 * (2 ** attempt))
                logger.warning("LLM retry %s/%s after %.1fs: %s", attempt + 1, attempts - 1, wait, last_err)
                await asyncio.sleep(wait)
                continue
            break
        raise last_err or LLMError("LLM 调用失败")

    async def stream(
        self,
        system: str,
        user: str,
        temperature: float = 0.75,
        timeout: Optional[float] = None,
    ) -> AsyncIterator[str]:
        """
        Stream token deltas. Retries only if failure happens before first token.
        """
        client = self._get_client()
        effective_timeout = timeout or get_settings().llm_timeout_seconds
        attempts = self.max_retries + 1
        last_err: Optional[LLMError] = None

        for attempt in range(attempts):
            emitted = False
            try:
                kwargs = {
                    "model": self.model,
                    "messages": self._messages(system, user),
                    "temperature": temperature,
                    "stream": True,
                }
                stream_obj = await asyncio.wait_for(
                    client.chat.completions.create(**kwargs), timeout=effective_timeout
                )
                deadline = time.monotonic() + effective_timeout
                async for chunk in stream_obj:
                    if time.monotonic() > deadline:
                        raise LLMTimeoutError("LLM 流式响应超时，请稍后重试")
                    if not chunk.choices:
                        continue
                    delta = chunk.choices[0].delta
                    content = getattr(delta, "content", None)
                    if content:
                        emitted = True
                        yield content
                return
            except LLMError as e:
                last_err = e
            except Exception as e:
                last_err = self._classify(e)
            if emitted:
                # partial output already sent; don't retry (would duplicate text)
                raise last_err or LLMError("LLM 流式输出中断")
            if last_err and self._retryable(last_err) and attempt < attempts - 1:
                wait = min(8.0, 1.5 * (2 ** attempt))
                logger.warning("LLM stream retry %s: %s", attempt + 1, last_err)
                await asyncio.sleep(wait)
                continue
            break
        raise last_err or LLMError("LLM 调用失败")


_client: Optional[LLMClient] = None


def get_client() -> LLMClient:
    global _client
    if _client is None:
        _client = LLMClient()
    return _client


def reset_client() -> None:
    """For tests / after settings reload."""
    global _client
    _client = None


async def ping() -> Tuple[bool, str, float]:
    """Connectivity check used by /api/test_llm."""
    t0 = time.time()
    try:
        client = get_client()
        reply = await client.complete(
            "You are a connectivity test. Reply with exactly: OK",
            "ping",
            temperature=0.0,
            timeout=15,
            max_tokens=8,
        )
        return True, reply.strip(), round(time.time() - t0, 2)
    except LLMError as e:
        return False, str(e), round(time.time() - t0, 2)
    except Exception as e:  # pragma: no cover - defensive
        return False, f"未知错误：{type(e).__name__}", round(time.time() - t0, 2)
