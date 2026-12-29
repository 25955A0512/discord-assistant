import httpx
import pytest

from discord_assistant.client import BackendClient
from discord_assistant.config import Settings
from discord_assistant.errors import ServiceError
from discord_assistant.provider import LLMProvider

KEY = "test-key-for-local-automated-tests-only"


async def test_llm_provider_with_mocked_endpoint():
    settings = Settings(
        bot_api_key=KEY,
        chat_mode="llm",
        llm_base_url="https://example.test/v1",
        llm_api_key="dummy",
        llm_model="test-model",
    )

    async def handler(request):
        assert request.url.path == "/v1/chat/completions"
        return httpx.Response(200, json={"choices": [{"message": {"content": "answer"}}]})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        provider = LLMProvider(settings, client)
        assert await provider.answer("hello", []) == "answer"


async def test_backend_transport_handles_failure():
    settings = Settings(bot_api_key=KEY)

    async def handler(request):
        assert request.headers["Authorization"] == f"Bearer {KEY}"
        return httpx.Response(429, json={"error": {"code": "rate_limited", "message": "Slow down"}})

    client = BackendClient(settings, transport=httpx.MockTransport(handler))
    with pytest.raises(ServiceError) as exc:
        await client.request("POST", "/chat", {})
    assert exc.value.status == 429
    await client.close()
