from collections.abc import AsyncIterator
import json
import time
import httpx

from app.providers.base import (
    BaseLLMProvider,
    ChatMessage,
    ModelConfig,
    ModelInfo,
    ModelResponse,
    ProviderError,
    ProviderHealth,
    ProviderType,
    StreamChunk,
    TokenUsage,
)


class CohereProvider(BaseLLMProvider):
    """Adapter for Cohere v2 Chat API."""

    provider_type = ProviderType.COHERE

    def __init__(self, api_key: str | None = None, base_url: str | None = None):
        super().__init__(api_key=api_key, base_url=(base_url or "https://api.cohere.com/v2").rstrip("/"))

    def _headers(self) -> dict[str, str]:
        return {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {self.api_key or ''}",
        }

    async def list_models(self) -> list[ModelInfo]:
        if not self.api_key:
            return []
        return [
            ModelInfo(id="command-a-03-2025", name="Command A", provider=self.provider_type),
            ModelInfo(id="command-r-plus-08-2024", name="Command R+", provider=self.provider_type),
            ModelInfo(id="command-r-08-2024", name="Command R", provider=self.provider_type),
        ]

    async def health_check(self) -> ProviderHealth:
        if not self.api_key:
            return ProviderHealth(provider=self.provider_type, status="unconfigured")
        return ProviderHealth(provider=self.provider_type, status="ok")

    async def chat(self, messages: list[ChatMessage], config: ModelConfig) -> ModelResponse:
        if not self.api_key:
            raise ProviderError("Cohere API key not configured", 401, self.provider_type.value)
        start = time.perf_counter()
        payload = {
            "model": config.model,
            "messages": [{"role": m.role, "content": m.content} for m in messages],
            "temperature": config.temperature,
        }
        if config.max_tokens is not None:
            payload["max_tokens"] = config.max_tokens

        async with httpx.AsyncClient(timeout=config.timeout_seconds) as client:
            resp = await client.post(f"{self.base_url}/chat", headers=self._headers(), json=payload)
            if resp.status_code >= 400:
                raise ProviderError(resp.text, resp.status_code, self.provider_type.value)
            data = resp.json()

        parts = data.get("message", {}).get("content", [])
        text = "".join(p.get("text", "") for p in parts if p.get("type") == "text")
        tokens = data.get("usage", {}).get("tokens", {})
        usage = (
            TokenUsage(
                input_tokens=tokens.get("input_tokens"),
                output_tokens=tokens.get("output_tokens"),
            )
            if tokens
            else None
        )
        return ModelResponse(
            content=text,
            model=config.model,
            provider=self.provider_type,
            usage=usage,
            duration_ms=round((time.perf_counter() - start) * 1000, 2),
        )

    async def stream_chat(
        self, messages: list[ChatMessage], config: ModelConfig
    ) -> AsyncIterator[StreamChunk]:
        if not self.api_key:
            raise ProviderError("Cohere API key not configured", 401, self.provider_type.value)
        payload = {
            "model": config.model,
            "messages": [{"role": m.role, "content": m.content} for m in messages],
            "temperature": config.temperature,
            "stream": True,
        }
        if config.max_tokens is not None:
            payload["max_tokens"] = config.max_tokens

        async with httpx.AsyncClient(timeout=config.timeout_seconds) as client:
            async with client.stream("POST", f"{self.base_url}/chat", headers=self._headers(), json=payload) as resp:
                if resp.status_code >= 400:
                    body = await resp.aread()
                    raise ProviderError(body.decode("utf-8", errors="replace"), resp.status_code, self.provider_type.value)
                async for line in resp.aiter_lines():
                    if not line.startswith("data: "):
                        continue
                    event = json.loads(line[6:].strip())
                    if event.get("type") == "content-delta":
                        delta = event.get("delta", {}).get("message", {}).get("content", {}).get("text", "")
                        if delta:
                            yield StreamChunk(delta_text=delta)
                    elif event.get("type") == "message-end":
                        yield StreamChunk(finish_reason="stop")
