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


class OllamaProvider(BaseLLMProvider):
    """Adapter for local Ollama server."""

    provider_type = ProviderType.OLLAMA

    def __init__(self, api_key: str | None = None, base_url: str | None = None):
        super().__init__(api_key=api_key, base_url=(base_url or "http://127.0.0.1:11434").rstrip("/"))

    async def list_models(self) -> list[ModelInfo]:
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.get(f"{self.base_url}/api/tags")
            if resp.status_code >= 400:
                raise ProviderError(resp.text, resp.status_code, self.provider_type.value)
            models = resp.json().get("models", [])
            return [
                ModelInfo(id=m["name"], name=m["name"], provider=self.provider_type)
                for m in models
                if "name" in m
            ]

    async def health_check(self) -> ProviderHealth:
        start = time.perf_counter()
        try:
            await self.list_models()
            return ProviderHealth(
                provider=self.provider_type,
                status="ok",
                latency_ms=round((time.perf_counter() - start) * 1000, 2),
            )
        except Exception as exc:
            return ProviderHealth(provider=self.provider_type, status="error", error=str(exc))

    async def chat(self, messages: list[ChatMessage], config: ModelConfig) -> ModelResponse:
        start = time.perf_counter()
        payload = {
            "model": config.model,
            "messages": [{"role": m.role, "content": m.content} for m in messages],
            "stream": False,
            "options": {"temperature": config.temperature},
        }
        async with httpx.AsyncClient(timeout=config.timeout_seconds) as client:
            resp = await client.post(f"{self.base_url}/api/chat", json=payload)
            if resp.status_code >= 400:
                raise ProviderError(resp.text, resp.status_code, self.provider_type.value)
            data = resp.json()

        content = data.get("message", {}).get("content", "")
        usage = TokenUsage(
            input_tokens=data.get("prompt_eval_count"),
            output_tokens=data.get("eval_count"),
        )
        return ModelResponse(
            content=content,
            model=config.model,
            provider=self.provider_type,
            usage=usage,
            duration_ms=round((time.perf_counter() - start) * 1000, 2),
        )

    async def stream_chat(
        self, messages: list[ChatMessage], config: ModelConfig
    ) -> AsyncIterator[StreamChunk]:
        payload = {
            "model": config.model,
            "messages": [{"role": m.role, "content": m.content} for m in messages],
            "stream": True,
            "options": {"temperature": config.temperature},
        }
        async with httpx.AsyncClient(timeout=config.timeout_seconds) as client:
            async with client.stream("POST", f"{self.base_url}/api/chat", json=payload) as resp:
                if resp.status_code >= 400:
                    body = await resp.aread()
                    raise ProviderError(body.decode("utf-8", errors="replace"), resp.status_code, self.provider_type.value)
                async for line in resp.aiter_lines():
                    if not line.strip():
                        continue
                    data = json.loads(line)
                    delta = data.get("message", {}).get("content", "")
                    done = data.get("done", False)
                    if delta or done:
                        yield StreamChunk(
                            delta_text=delta,
                            finish_reason="stop" if done else None,
                        )
