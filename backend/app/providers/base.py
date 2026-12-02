from abc import ABC, abstractmethod
from collections.abc import AsyncIterator
from enum import Enum
from pydantic import BaseModel, Field


class ProviderType(str, Enum):
    OPENAI = "openai"
    GEMINI = "gemini"
    OLLAMA = "ollama"
    ANTHROPIC = "anthropic"
    GROQ = "groq"
    COHERE = "cohere"
    DEEPSEEK = "deepseek"
    CUSTOM = "custom"


class ModelRole(str, Enum):
    CODING = "coding"
    PLANNING = "planning"
    FAST = "fast"
    REVIEW = "review"
    DEBUGGING = "debugging"
    LOCAL = "local"


class ChatMessage(BaseModel):
    role: str  # "system" | "user" | "assistant" | "tool"
    content: str


class ModelConfig(BaseModel):
    model: str
    temperature: float = 0.2
    max_tokens: int | None = None
    context_window: int | None = None
    timeout_seconds: int = 60


class TokenUsage(BaseModel):
    input_tokens: int | None = None
    output_tokens: int | None = None


class ModelInfo(BaseModel):
    id: str
    name: str
    provider: ProviderType
    context_window: int | None = None
    supports_streaming: bool = True


class ProviderHealth(BaseModel):
    provider: ProviderType
    status: str  # "ok" | "error" | "unconfigured"
    latency_ms: float | None = None
    error: str | None = None


class StreamChunk(BaseModel):
    delta_text: str = ""
    finish_reason: str | None = None
    usage: TokenUsage | None = None


class ModelResponse(BaseModel):
    content: str
    model: str
    provider: ProviderType
    usage: TokenUsage | None = None
    duration_ms: float = 0.0


class ProviderError(Exception):
    """Normalized provider error."""

    def __init__(self, message: str, status_code: int = 500, provider: str = "unknown"):
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.provider = provider


class BaseLLMProvider(ABC):
    """Unified interface that all LLM provider adapters must implement."""

    provider_type: ProviderType

    def __init__(self, api_key: str | None = None, base_url: str | None = None):
        self.api_key = api_key
        self.base_url = base_url

    @abstractmethod
    async def list_models(self) -> list[ModelInfo]:
        """Discover available models from the provider or return configured defaults."""

    @abstractmethod
    async def health_check(self) -> ProviderHealth:
        """Check provider connectivity and authentication."""

    @abstractmethod
    async def chat(self, messages: list[ChatMessage], config: ModelConfig) -> ModelResponse:
        """Execute a non-streaming chat completion."""

    @abstractmethod
    async def stream_chat(
        self, messages: list[ChatMessage], config: ModelConfig
    ) -> AsyncIterator[StreamChunk]:
        """Execute a streaming chat completion."""
