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


class AnthropicProvider(BaseLLMProvider):
    """Adapter for Anthropic Claude Messages API."""

    provider_type = ProviderType.ANTHROPIC

    def __init__(self, api_key: str | None = None, base_url: str | None = None):
        super().__init__(api_key=api_key, base_url=(base_url or "https://api.anthropic.com/v1").rstrip("/"))

    def _headers(self) -> dict[str, str]:
        return {
            "Content-Type": "application/json",
            "x-api-key": self.api_key or "",
            "anthropic-version": "2023-06-01",
        }

    async def list_models(self) -> list[ModelInfo]:
        if not self.api_key:
            return []
        return [
            ModelInfo(id="claude-sonnet-4-20250514", name="Claude Sonnet 4", provider=self.provider_type),
            ModelInfo(id="claude-3-5-haiku-20241022", name="Claude 3.5 Haiku", provider=self.provider_type),
        ]

    async def health_check(self) -> ProviderHealth:
        if not self.api_key:
            return ProviderHealth(provider=self.provider_type, status="unconfigured")
        return ProviderHealth(provider=self.provider_type, status="ok")

    async def chat(self, messages: list[ChatMessage], config: ModelConfig) -> ModelResponse:
        if not self.api_key:
            raise ProviderError("Anthropic API key not configured", 401, self.provider_type.value)
        start = time.perf_counter()
        system_text = "\n".join(m.content for m in messages if m.role == "system")
        chat_msgs = [{"role": m.role, "content": m.content} for m in messages if m.role != "system"]
        payload: dict = {
            "model": config.model,
            "messages": chat_msgs,
            "max_tokens": config.max_tokens or 4096,
            "temperature": config.temperature,
        }
        if system_text:
            payload["system"] = system_text

        async with httpx.AsyncClient(timeout=config.timeout_seconds) as client:
            resp = await client.post(f"{self.base_url}/messages", headers=self._headers(), json=payload)
            if resp.status_code >= 400:
                raise ProviderError(resp.text, resp.status_code, self.provider_type.value)
            data = resp.json()

        content = "".join(b.get("text", "") for b in data.get("content", []) if b.get("type") == "text")
        raw_usage = data.get("usage")
        usage = (
            TokenUsage(
                input_tokens=raw_usage.get("input_tokens"),
                output_tokens=raw_usage.get("output_tokens"),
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
        if not self.api_key:
            raise ProviderError("Anthropic API key not configured", 401, self.provider_type.value)
        system_text = "\n".join(m.content for m in messages if m.role == "system")
        chat_msgs = [{"role": m.role, "content": m.content} for m in messages if m.role != "system"]
        payload: dict = {
            "model": config.model,
            "messages": chat_msgs,
            "max_tokens": config.max_tokens or 4096,
            "temperature": config.temperature,
            "stream": True,
        }
        if system_text:
            payload["system"] = system_text

        async with httpx.AsyncClient(timeout=config.timeout_seconds) as client:
            async with client.stream("POST", f"{self.base_url}/messages", headers=self._headers(), json=payload) as resp:
                if resp.status_code >= 400:
                    body = await resp.aread()
                    raise ProviderError(body.decode("utf-8", errors="replace"), resp.status_code, self.provider_type.value)
                async for line in resp.aiter_lines():
                    if not line.startswith("data: "):
                        continue
                    event = json.loads(line[6:].strip())
                    if event.get("type") == "content_block_delta":
                        delta = event.get("delta", {}).get("text", "")
                        if delta:
                            yield StreamChunk(delta_text=delta)
                    elif event.get("type") == "message_stop":
                        yield StreamChunk(finish_reason="stop")
