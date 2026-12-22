import httpx
import pytest

from backend.main import app


@pytest.mark.asyncio
async def test_health_and_request_id_header():
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        resp = await client.get("/api/health", headers={"X-Request-ID": "test-req-1"})
        assert resp.status_code == 200
        assert resp.headers.get("x-request-id") == "test-req-1"
        data = resp.json()
        assert data["status"] == "ok"
        assert "demo_mode" in data

        resp2 = await client.get("/api/health")
        assert resp2.headers.get("x-request-id")


@pytest.mark.asyncio
async def test_chat_parse_endpoint_and_error():
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        ok = await client.post(
            "/api/chat/parse",
            json={"text": "小明：亲爱的，新年快乐！\n小红：新年快乐呀\n小明：拉钩上吊，一百年不许变"},
        )
        assert ok.status_code == 200
        data = ok.json()
        assert data["message_count"] == 3
        assert data["relationship"] == "恋人"
        assert data["participants"]

        bad = await client.post("/api/chat/parse", json={"text": "   "})
        assert bad.status_code == 400


@pytest.mark.asyncio
async def test_generate_stream_demo_via_http(monkeypatch):
    import backend.services.generator as generator

    monkeypatch.setattr(generator, "_demo_mode", lambda: True)
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test", timeout=30) as client:
        async with client.stream(
            "POST",
            "/api/generate/stream",
            json={"text": "小明：新年快乐\n小红：记得我们第一次见面是在咖啡店\n小明：下周去看樱花吧", "mode": "lyrics", "style": "douyin_sad"},
        ) as resp:
            assert resp.status_code == 200
            steps = []
            async for line in resp.aiter_lines():
                if line.startswith("data: "):
                    import json as _json

                    evt = _json.loads(line[6:])
                    steps.append(evt["step"])
            assert "final" in steps
