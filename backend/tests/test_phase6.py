from app.agents.orchestrator import AgentRoleName, orchestrator
from app.providers.base import ModelRole, ProviderType
from app.providers.router import registry


def test_role_routing_resolution():
    registry.assign_role(ModelRole.REVIEW, ProviderType.GEMINI, "gemini-2.5-pro")
    prov, model = orchestrator.resolve_model_for_role(
        AgentRoleName.REVIEWER,
        fallback_provider=ProviderType.OLLAMA,
        fallback_model="qwen2.5-coder",
    )
    assert prov == ProviderType.GEMINI
    assert model == "gemini-2.5-pro"

    prov2, model2 = orchestrator.resolve_model_for_role(
        AgentRoleName.DEBUGGER,
        fallback_provider=ProviderType.OLLAMA,
        fallback_model="qwen2.5-coder",
    )
    assert prov2 == ProviderType.OLLAMA
    assert model2 == "qwen2.5-coder"
