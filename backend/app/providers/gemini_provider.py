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


class GeminiProvider(BaseLLMProvider):
    """Adapter for Google Gemini API."""

    provider_type = ProviderType.GEMINI

    def __init__(self, api_key: str | None = None, base_url: str | None = None):
        super().__init__(
            api_key=api_key,
            base_url=(base_url or "https://generativelanguage.googleapis.com/v1beta").rstrip("/"),
        )

    async def list_models(self) -> list[ModelInfo]:
        if not self.api_key:
            return []
        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.get(f"{self.base_url}/models", params={"key": self.api_key})
            if resp.status_code >= 400:
                raise ProviderError(resp.text, resp.status_code, self.provider_type.value)
            models = resp.json().get("models", [])
            result: list[ModelInfo] = []
            for m in models:
                if "generateContent" in m.get("supportedGenerationMethods", []):
                    model_id = m["name"].replace("models/", "")
                    result.append(
                        ModelInfo(
                            id=model_id,
                            name=m.get("displayName", model_id),
                            provider=self.provider_type,
                            context_window=m.get("inputTokenLimit"),
                        )
                    )
            return result

    async def health_check(self) -> ProviderHealth:
        if not self.api_key:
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

    def _to_gemini_payload(self, messages: list[ChatMessage], config: ModelConfig) -> dict:
        contents = []
        system_parts = []
        for msg in messages:
            if msg.role == "system":
                system_parts.append({"text": msg.content})
            else:
                role = "model" if msg.role == "assistant" else "user"
                contents.append({"role": role, "parts": [{"text": msg.content}]})

        payload: dict = {
            "contents": contents,
            "generationConfig": {"temperature": config.temperature},
        }
        if config.max_tokens is not None:
            payload["generationConfig"]["maxOutputTokens"] = config.max_tokens
        if system_parts:
            payload["systemInstruction"] = {"parts": system_parts}
        return payload

    async def chat(self, messages: list[ChatMessage], config: ModelConfig) -> ModelResponse:
        if not self.api_key:
            raise ProviderError("Gemini API key is not configured", 401, self.provider_type.value)
        start = time.perf_counter()
        payload = self._to_gemini_payload(messages, config)
        url = f"{self.base_url}/models/{config.model}:generateContent"

        async with httpx.AsyncClient(timeout=config.timeout_seconds) as client:
            resp = await client.post(url, params={"key": self.api_key}, json=payload)
            if resp.status_code >= 400:
                raise ProviderError(resp.text, resp.status_code, self.provider_type.value)
            data = resp.json()

        candidates = data.get("candidates", [])
        text = ""
        if candidates:
            parts = candidates[0].get("content", {}).get("parts", [])
            text = "".join(p.get("text", "") for p in parts)

        meta = data.get("usageMetadata")
        usage = (
            TokenUsage(
                input_tokens=meta.get("promptTokenCount"),
                output_tokens=meta.get("candidatesTokenCount"),
            )
            if meta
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
            raise ProviderError("Gemini API key is not configured", 401, self.provider_type.value)
        payload = self._to_gemini_payload(messages, config)
        url = f"{self.base_url}/models/{config.model}:streamGenerateContent"

        async with httpx.AsyncClient(timeout=config.timeout_seconds) as client:
            async with client.stream(
                "POST", url, params={"key": self.api_key, "alt": "sse"}, json=payload
            ) as resp:
                if resp.status_code >= 400:
                    body = await resp.aread()
                    raise ProviderError(body.decode("utf-8", errors="replace"), resp.status_code, self.provider_type.value)
                async for line in resp.aiter_lines():
                    if not line.startswith("data: "):
                        continue
                    chunk_data = json.loads(line[6:].strip())
                    candidates = chunk_data.get("candidates", [])
                    if candidates:
                        parts = candidates[0].get("content", {}).get("parts", [])
                        delta = "".join(p.get("text", "") for p in parts)
                        finish_reason = candidates[0].get("finishReason")
                        if delta or finish_reason:
                            yield StreamChunk(delta_text=delta, finish_reason=finish_reason)
