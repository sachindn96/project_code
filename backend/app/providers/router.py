from app.providers.base import (
    BaseLLMProvider,
    ModelInfo,
    ModelRole,
    ProviderHealth,
    ProviderType,
)
from app.providers.anthropic_provider import AnthropicProvider
from app.providers.cohere_provider import CohereProvider
from app.providers.credentials import credential_store, mask_api_key
from app.providers.gemini_provider import GeminiProvider
from app.providers.ollama_provider import OllamaProvider
from app.providers.openai_provider import OpenAIProvider


DEFAULT_BASE_URLS: dict[ProviderType, str] = {
    ProviderType.OPENAI: "https://api.openai.com/v1",
    ProviderType.GROQ: "https://api.groq.com/openai/v1",
    ProviderType.DEEPSEEK: "https://api.deepseek.com/v1",
    ProviderType.OLLAMA: "http://127.0.0.1:11434",
}


class ProviderRegistry:
    """Manages configured LLM providers and role-to-model assignments."""

    def __init__(self) -> None:
        self._configs: dict[ProviderType, dict[str, str | None]] = {
            ProviderType.OLLAMA: {"api_key": None, "base_url": DEFAULT_BASE_URLS[ProviderType.OLLAMA]}
        }
        self._role_assignments: dict[ModelRole, tuple[ProviderType, str]] = {}
        self._active_provider: ProviderType = ProviderType.OLLAMA
        self._active_model: str = ""

    def configure_provider(
        self, provider: ProviderType, api_key: str | None = None, base_url: str | None = None
    ) -> None:
        if api_key:
            credential_store.set_key(provider.value, api_key)
        self._configs[provider] = {
            "base_url": base_url or DEFAULT_BASE_URLS.get(provider),
        }

    def delete_credentials(self, provider: ProviderType) -> None:
        credential_store.delete_key(provider.value)

    def get_masked_key(self, provider: ProviderType) -> str | None:
        return mask_api_key(credential_store.get_key(provider.value))

    def get_provider(self, provider: ProviderType) -> BaseLLMProvider:
        cfg = self._configs.get(provider, {})
        api_key = credential_store.get_key(provider.value)
        base_url = cfg.get("base_url") or DEFAULT_BASE_URLS.get(provider)

        if provider == ProviderType.GEMINI:
            return GeminiProvider(api_key=api_key, base_url=base_url)
        if provider == ProviderType.ANTHROPIC:
            return AnthropicProvider(api_key=api_key, base_url=base_url)
        if provider == ProviderType.COHERE:
            return CohereProvider(api_key=api_key, base_url=base_url)
        if provider == ProviderType.OLLAMA:
            return OllamaProvider(api_key=api_key, base_url=base_url)
        return OpenAIProvider(api_key=api_key, base_url=base_url, provider_type=provider)

    def set_active_model(self, provider: ProviderType, model: str) -> None:
        self._active_provider = provider
        self._active_model = model

    def get_active_model(self) -> tuple[ProviderType, str]:
        return self._active_provider, self._active_model

    def assign_role(self, role: ModelRole, provider: ProviderType, model: str) -> None:
        self._role_assignments[role] = (provider, model)

    def get_role_assignment(self, role: ModelRole) -> tuple[ProviderType, str] | None:
        return self._role_assignments.get(role)

    def list_role_assignments(self) -> dict[str, dict[str, str]]:
        return {
            role.value: {"provider": prov.value, "model": model}
            for role, (prov, model) in self._role_assignments.items()
        }

    def is_configured(self, provider: ProviderType) -> bool:
        if provider == ProviderType.OLLAMA:
            return True
        if credential_store.get_key(provider.value):
            return True
        cfg = self._configs.get(provider)
        return bool(cfg and cfg.get("base_url"))

    async def list_all_models(self, provider: ProviderType) -> list[ModelInfo]:
        adapter = self.get_provider(provider)
        return await adapter.list_models()

    async def health_check(self, provider: ProviderType) -> ProviderHealth:
        adapter = self.get_provider(provider)
        return await adapter.health_check()


registry = ProviderRegistry()
