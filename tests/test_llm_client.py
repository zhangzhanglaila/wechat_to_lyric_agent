import asyncio

import pytest

from backend.services.llm_client import (
    LLMAuthError,
    LLMClient,
    LLMConfigError,
    LLMError,
    LLMRateLimitError,
    LLMTimeoutError,
)


class FakeMsg:
    def __init__(self, content):
        self.content = content


class FakeChoice:
    def __init__(self, content):
        self.message = FakeMsg(content)


class FakeResp:
    def __init__(self, content):
        self.choices = [FakeChoice(content)]


class FakeCompletions:
    def __init__(self, behaviours):
        self.behaviours = list(behaviours)
        self.calls = []

    async def create(self, **kwargs):
        self.calls.append(kwargs)
        behaviour = self.behaviours.pop(0) if self.behaviours else FakeResp("ok")
        if callable(behaviour):
            behaviour = behaviour()
        if isinstance(behaviour, Exception):
            raise behaviour
        return behaviour


class FakeChat:
    def __init__(self, behaviours):
        self.completions = FakeCompletions(behaviours)


class FakeOpenAI:
    def __init__(self, behaviours):
        self.chat = FakeChat(behaviours)


def _client(behaviours, max_retries=2):
    c = LLMClient(api_key="sk-test", base_url="https://example.com/v1", model="m", max_retries=max_retries)
    fake = FakeOpenAI(behaviours)
    c._client = fake
    return c, fake


@pytest.mark.asyncio
async def test_complete_retries_on_rate_limit_then_succeeds(monkeypatch):
    monkeypatch.setattr(asyncio, "sleep", _fake_sleep)
    err = LLMRateLimitError("rate limited")

    def raise_err():
        raise err

    client, fake = _client([raise_err, raise_err, FakeResp("结果正常")])
    out = await client.complete("sys", "user")
    assert out == "结果正常"
    assert len(fake.chat.completions.calls) == 3


async def _fake_sleep(_):
    return None


@pytest.mark.asyncio
async def test_complete_does_not_retry_auth_error(monkeypatch):
    monkeypatch.setattr(asyncio, "sleep", _fake_sleep)

    def raise_auth():
        raise LLMAuthError("bad key")

    client, fake = _client([raise_auth, FakeResp("不应到达")])
    with pytest.raises(LLMAuthError):
        await client.complete("sys", "user")
    assert len(fake.chat.completions.calls) == 1


@pytest.mark.asyncio
async def test_complete_empty_response_raises(monkeypatch):
    monkeypatch.setattr(asyncio, "sleep", _fake_sleep)
    client, fake = _client([FakeResp("   ")])
    with pytest.raises(LLMError) as exc:
        await client.complete("sys", "user")
    assert exc.value.code == "LLM_EMPTY"


@pytest.mark.asyncio
async def test_timeout_is_classified(monkeypatch):
    monkeypatch.setattr(asyncio, "sleep", _fake_sleep)

    def slow():
        raise asyncio.TimeoutError()

    client, _ = _client([slow], max_retries=0)
    with pytest.raises(LLMTimeoutError):
        await client.complete("sys", "user", timeout=0.01)


@pytest.mark.asyncio
async def test_unconfigured_client_raises_config_error():
    client = LLMClient(api_key="your-api-key-here", base_url="x", model="m")
    with pytest.raises(LLMConfigError):
        await client.complete("sys", "user")


@pytest.mark.asyncio
async def test_stream_yields_and_does_not_retry_after_partial(monkeypatch):
    monkeypatch.setattr(asyncio, "sleep", _fake_sleep)

    class FakeDelta:
        def __init__(self, content):
            self.content = content

    class FakeStreamChunk:
        def __init__(self, content):
            self.choices = [type("C", (), {"delta": FakeDelta(content)})()]

    class FakeStream:
        def __init__(self, chunks, fail_after=False):
            self.chunks = chunks
            self.fail_after = fail_after

        def __aiter__(self):
            return self._gen()

        async def _gen(self):
            for c in self.chunks:
                yield FakeStreamChunk(c)
            if self.fail_after:
                raise LLMRateLimitError("interrupted")

    client, fake = _client([])
    fake.chat.completions.create = _make_create([FakeStream(["你", "好"], fail_after=True)])
    out = []
    with pytest.raises(LLMRateLimitError):
        async for tok in client.stream("sys", "user"):
            out.append(tok)
    assert out == ["你", "好"]


def _make_create(streams):
    state = {"i": 0}

    async def create(**kwargs):
        s = streams[min(state["i"], len(streams) - 1)]
        state["i"] += 1
        return s

    return create
