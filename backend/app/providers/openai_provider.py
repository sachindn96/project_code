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


class OpenAIProvider(BaseLLMProvider):
    """Adapter for OpenAI and OpenAI-compatible APIs."""

    def __init__(
        self,
        api_key: str | None = None,
        base_url: str | None = None,
        provider_type: ProviderType = ProviderType.OPENAI,
    ):
        super().__init__(api_key=api_key, base_url=(base_url or "https://api.openai.com/v1").rstrip("/"))
        self.provider_type = provider_type

    def _headers(self) -> dict[str, str]:
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        return headers

    async def list_models(self) -> list[ModelInfo]:
        if not self.api_key and self.provider_type == ProviderType.OPENAI:
            return []
        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.get(f"{self.base_url}/models", headers=self._headers())
            if resp.status_code >= 400:
                raise ProviderError(resp.text, resp.status_code, self.provider_type.value)
            data = resp.json().get("data", [])
            return [
                ModelInfo(id=m["id"], name=m["id"], provider=self.provider_type)
                for m in data
                if "id" in m
            ]

    async def health_check(self) -> ProviderHealth:
        if not self.api_key and self.provider_type == ProviderType.OPENAI:
            return ProviderHealth(provider=self.provider_type, status="unconfigured")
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
            "temperature": config.temperature,
        }
        if config.max_tokens is not None:
            payload["max_tokens"] = config.max_tokens

        async with httpx.AsyncClient(timeout=config.timeout_seconds) as client:
            resp = await client.post(
                f"{self.base_url}/chat/completions", headers=self._headers(), json=payload
            )
            if resp.status_code >= 400:
                raise ProviderError(resp.text, resp.status_code, self.provider_type.value)
            data = resp.json()

        content = data["choices"][0]["message"]["content"] or ""
        raw_usage = data.get("usage")
        usage = (
            TokenUsage(
                input_tokens=raw_usage.get("prompt_tokens"),
                output_tokens=raw_usage.get("completion_tokens"),
            )
            if raw_usage
            else None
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
            "temperature": config.temperature,
            "stream": True,
        }
        if config.max_tokens is not None:
            payload["max_tokens"] = config.max_tokens

        async with httpx.AsyncClient(timeout=config.timeout_seconds) as client:
            async with client.stream(
                "POST", f"{self.base_url}/chat/completions", headers=self._headers(), json=payload
            ) as resp:
                if resp.status_code >= 400:
                    body = await resp.aread()
                    raise ProviderError(body.decode("utf-8", errors="replace"), resp.status_code, self.provider_type.value)
                async for line in resp.aiter_lines():
                    if not line.startswith("data: "):
                        continue
                    raw = line[6:].strip()
                    if raw == "[DONE]":
                        break
                    chunk_data = json.loads(raw)
                    choice = chunk_data["choices"][0]
                    delta = choice.get("delta", {}).get("content") or ""
                    finish_reason = choice.get("finish_reason")
                    if delta or finish_reason:
                        yield StreamChunk(delta_text=delta, finish_reason=finish_reason)
