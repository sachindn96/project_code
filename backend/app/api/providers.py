import json
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
import aiosqlite

from app.db.database import get_db

from app.providers.base import (
    ChatMessage,
    ModelConfig,
    ModelInfo,
    ModelRole,
    ProviderError,
    ProviderHealth,
    ProviderType,
)
from app.providers.router import registry

router = APIRouter(prefix="/api/providers", tags=["providers"])


class ProviderConfigRequest(BaseModel):
    provider: ProviderType
    api_key: str | None = None
    base_url: str | None = None


class RoleAssignmentRequest(BaseModel):
    role: ModelRole
    provider: ProviderType
    model: str


class ActiveModelRequest(BaseModel):
    provider: ProviderType
    model: str


class ChatRequest(BaseModel):
    provider: ProviderType
    model: str
    messages: list[ChatMessage]
    temperature: float = 0.2
    max_tokens: int | None = None
    stream: bool = True


@router.get("/status")
async def get_providers_status() -> dict[str, dict]:
    """Return configuration status (never exposing API keys) for all providers."""
    return {
        p.value: {
            "configured": registry.is_configured(p),
            "masked_key": registry.get_masked_key(p),
        }
        for p in ProviderType
    }


@router.delete("/{provider}/credentials")
async def delete_provider_credentials(provider: ProviderType) -> dict[str, str]:
    """Delete stored credentials for a provider from the OS keyring."""
    registry.delete_credentials(provider)
    return {"status": "deleted", "provider": provider.value}


@router.post("/configure")
async def configure_provider(payload: ProviderConfigRequest) -> dict[str, str]:
    """Configure API key and/or base URL for a provider."""
    registry.configure_provider(payload.provider, payload.api_key, payload.base_url)
    return {"status": "ok", "provider": payload.provider.value}


@router.get("/{provider}/health", response_model=ProviderHealth)
async def check_provider_health(provider: ProviderType) -> ProviderHealth:
    """Check connectivity and authentication for a provider."""
    return await registry.health_check(provider)


@router.get("/{provider}/models", response_model=list[ModelInfo])
async def list_provider_models(provider: ProviderType) -> list[ModelInfo]:
    """Discover available models for a provider."""
    try:
        return await registry.list_all_models(provider)
    except ProviderError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc


@router.get("/active")
async def get_active_model() -> dict[str, str]:
    """Get the single active provider and model."""
    prov, model = registry.get_active_model()
    return {"provider": prov.value, "model": model}


@router.post("/active")
async def set_active_model(
    payload: ActiveModelRequest,
    db: aiosqlite.Connection = Depends(get_db),
) -> dict[str, str]:
    """Set and persist the single active provider and model."""
    registry.set_active_model(payload.provider, payload.model)
    await db.execute(
        "INSERT INTO app_settings (key, value) VALUES ('active_provider', ?) "
        "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
        (payload.provider.value,),
    )
    await db.execute(
        "INSERT INTO app_settings (key, value) VALUES ('active_model', ?) "
        "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
        (payload.model,),
    )
    await db.commit()
    return {"status": "ok", "provider": payload.provider.value, "model": payload.model}


@router.get("/roles")
async def get_role_assignments() -> dict[str, dict[str, str]]:
    """Get current model assignments per logical role."""
    return registry.list_role_assignments()


@router.post("/roles")
async def set_role_assignment(payload: RoleAssignmentRequest) -> dict[str, str]:
    """Assign a provider + model to a logical role."""
    registry.assign_role(payload.role, payload.provider, payload.model)
    return {
        "status": "ok",
        "role": payload.role.value,
        "provider": payload.provider.value,
        "model": payload.model,
    }


@router.post("/chat")
async def chat_completion(payload: ChatRequest):
    """Execute a streaming or non-streaming chat completion."""
    adapter = registry.get_provider(payload.provider)
    config = ModelConfig(
        model=payload.model,
        temperature=payload.temperature,
        max_tokens=payload.max_tokens,
    )

    if not payload.stream:
        try:
            resp = await adapter.chat(payload.messages, config)
            return resp.model_dump()
        except ProviderError as exc:
            raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc

    async def event_stream():
        try:
            async for chunk in adapter.stream_chat(payload.messages, config):
                yield f"data: {json.dumps(chunk.model_dump())}\n\n"
            yield "data: [DONE]\n\n"
        except ProviderError as exc:
            yield f"data: {json.dumps({'error': exc.message, 'status_code': exc.status_code})}\n\n"

    return StreamingResponse(event_stream(), media_type="text/event-stream")
