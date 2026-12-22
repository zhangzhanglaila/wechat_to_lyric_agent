import base64
import json

import pytest

from backend.services import music_providers
from backend.services.music_providers import (
    HttpMusicProvider,
    MusicProviderError,
    resolve_provider_name,
)


class FakeResponse:
    def __init__(self, status_code=200, data=None, content=b""):
        self.status_code = status_code
        self._data = data
        self.content = content
        self.text = json.dumps(data or {}, ensure_ascii=False)

    def json(self):
        return self._data


class FakeAsyncClient:
    def __init__(self, handler):
        self._handler = handler
        self.calls = []

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        return False

    async def post(self, url, json=None, headers=None):
        self.calls.append(("POST", url, json, headers))
        return await self._handler("POST", url, json)

    async def get(self, url, headers=None):
        self.calls.append(("GET", url, None, headers))
        return await self._handler("GET", url, None)


def _patch_client(monkeypatch, handler):
    created = []

    def factory(*args, **kwargs):
        client = FakeAsyncClient(handler)
        created.append(client)
        return client

    monkeypatch.setattr("httpx.AsyncClient", factory)
    return created


@pytest.mark.asyncio
async def test_http_provider_sync_audio_base64(tmp_path, monkeypatch):
    audio = b"RIFF" + b"\x00" * 100

    async def handler(method, url, body):
        assert url == "https://music.example.com/generate"
        return FakeResponse(200, {"audio_base64": base64.b64encode(audio).decode(), "duration": 123.4})

    created = _patch_client(monkeypatch, handler)
    provider = HttpMusicProvider(api_base="https://music.example.com", api_key="k")
    assert provider.configured()
    result = await provider.generate("歌词", "douyin_sad", output_dir=str(tmp_path), request_id="abc123")
    assert result["filename"] == "abc123.wav"
    assert result["format"] == "wav"
    assert result["duration"] == 123.4
    assert open(result["audio_path"], "rb").read().startswith(b"RIFF")
    headers = created[0].calls[0][3]
    assert headers["Authorization"] == "Bearer k"


@pytest.mark.asyncio
async def test_http_provider_async_task_poll(tmp_path, monkeypatch):
    audio = b"ID3" + b"\x00" * 20
    state = {"polls": 0}

    async def handler(method, url, body):
        if method == "POST":
            return FakeResponse(200, {"task_id": "t1"})
        if url.endswith("/tasks/t1"):
            state["polls"] += 1
            if state["polls"] < 2:
                return FakeResponse(200, {"status": "running"})
            return FakeResponse(200, {"status": "succeeded", "audio_url": "https://cdn.example.com/song.mp3"})
        if url == "https://cdn.example.com/song.mp3":
            return FakeResponse(200, {}, content=audio)
        raise AssertionError(url)

    _patch_client(monkeypatch, handler)
    provider = HttpMusicProvider(api_base="https://music.example.com/", poll_interval=0.01)
    result = await provider.generate("歌词", "pop", output_dir=str(tmp_path), request_id="r1")
    assert result["format"] == "mp3"
    assert result["filename"] == "r1.mp3"
    assert open(result["audio_path"], "rb").read() == audio
    assert state["polls"] == 2


@pytest.mark.asyncio
async def test_http_provider_failed_task_and_http_error(tmp_path, monkeypatch):
    async def handler(method, url, body):
        if method == "POST":
            return FakeResponse(200, {"task_id": "t2"})
        return FakeResponse(200, {"status": "failed", "error": "quota exceeded"})

    _patch_client(monkeypatch, handler)
    provider = HttpMusicProvider(api_base="https://m", poll_interval=0.01)
    with pytest.raises(MusicProviderError) as exc:
        await provider.generate("x", "pop", output_dir=str(tmp_path))
    assert "quota exceeded" in str(exc.value)

    async def handler400(method, url, body):
        return FakeResponse(400, {"detail": "bad"})

    _patch_client(monkeypatch, handler400)
    provider2 = HttpMusicProvider(api_base="https://m")
    with pytest.raises(MusicProviderError) as exc2:
        await provider2.generate("x", "pop", output_dir=str(tmp_path))
    assert "HTTP 400" in str(exc2.value)


@pytest.mark.asyncio
async def test_http_provider_unconfigured():
    provider = HttpMusicProvider(api_base="")
    with pytest.raises(MusicProviderError):
        await provider.generate("x", "pop")


def test_resolve_provider_name(monkeypatch):
    from backend.config import get_settings

    settings = get_settings()
    monkeypatch.setattr(settings, "music_provider", "http")
    assert resolve_provider_name() == "http"
    monkeypatch.setattr(settings, "music_provider", "unknown")
    assert resolve_provider_name() == "local"


@pytest.mark.asyncio
async def test_singer_falls_back_to_local_when_provider_fails(tmp_path, monkeypatch):
    from backend.config import get_settings
    from backend.schemas.sing import SingRequest
    from backend.services import singer

    settings = get_settings()
    monkeypatch.setattr(settings, "music_provider", "http")
    monkeypatch.setattr(settings, "sing_output_dir", str(tmp_path))

    class FailingProvider:
        def configured(self):
            return True

        async def generate(self, **kwargs):
            raise MusicProviderError("boom")

    monkeypatch.setattr(music_providers, "get_http_provider", lambda: FailingProvider())
    monkeypatch.setattr(singer, "get_http_provider", lambda: FailingProvider(), raising=False)

    req = SingRequest(lyrics="樱花开了 你没来\n白裙子 还停在脑海", style="douyin_sad", mode="full")
    steps = []
    final = None
    async for evt in singer.stream_sing_async(req):
        steps.append(evt["step"])
        if evt["step"] == "final":
            final = evt["data"]
    assert "provider" in steps
    assert final is not None
    assert final["provider"] == "local"
    assert final["vocal_mode"] == "formant"
    assert final["filename"].endswith((".mp3", ".wav"))
