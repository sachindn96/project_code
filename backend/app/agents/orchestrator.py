from enum import Enum
import uuid
from pydantic import BaseModel, Field

from app.providers.base import ChatMessage, ModelConfig, ModelRole, ProviderType
from app.providers.router import registry


class AgentRoleName(str, Enum):
    PLANNER = "planner"
    ANALYZER = "analyzer"
    RESEARCHER = "researcher"
    CODER = "coder"
    DEBUGGER = "debugger"
    TESTER = "tester"
    REVIEWER = "reviewer"


ROLE_TO_MODEL_ROLE: dict[AgentRoleName, ModelRole] = {
    AgentRoleName.PLANNER: ModelRole.PLANNING,
    AgentRoleName.ANALYZER: ModelRole.PLANNING,
    AgentRoleName.RESEARCHER: ModelRole.FAST,
    AgentRoleName.CODER: ModelRole.CODING,
    AgentRoleName.DEBUGGER: ModelRole.DEBUGGING,
    AgentRoleName.TESTER: ModelRole.CODING,
    AgentRoleName.REVIEWER: ModelRole.REVIEW,
}


class AgentStepRecord(BaseModel):
    role: AgentRoleName
    provider: ProviderType
    model: str
    status: str  # "completed" | "failed" | "skipped"
    output: str


class OrchestrationTask(BaseModel):
    task_id: str
    instruction: str
    status: str = "pending"  # "pending" | "running" | "completed" | "failed"
    steps: list[AgentStepRecord] = Field(default_factory=list)


class AgentOrchestrator:
    """Coordinates logical agent roles with per-role model routing and retry limits."""

    def __init__(self, max_retries: int = 1) -> None:
        self.max_retries = max_retries
        self._tasks: dict[str, OrchestrationTask] = {}

    def create_task(self, instruction: str) -> OrchestrationTask:
        task_id = str(uuid.uuid4())[:8]
        task = OrchestrationTask(task_id=task_id, instruction=instruction, status="pending")
        self._tasks[task_id] = task
        return task

    def get_task(self, task_id: str) -> OrchestrationTask | None:
        return self._tasks.get(task_id)

    def resolve_model_for_role(
        self,
        role: AgentRoleName,
        fallback_provider: ProviderType,
        fallback_model: str,
    ) -> tuple[ProviderType, str]:
        model_role = ROLE_TO_MODEL_ROLE[role]
        assigned = registry.get_role_assignment(model_role)
        return assigned if assigned else (fallback_provider, fallback_model)

    async def run_role(
        self,
        role: AgentRoleName,
        prompt: str,
        fallback_provider: ProviderType,
        fallback_model: str,
    ) -> AgentStepRecord:
        provider, model = self.resolve_model_for_role(role, fallback_provider, fallback_model)
        adapter = registry.get_provider(provider)
        system_msg = f"You are the {role.value.upper()} agent in a multi-agent coding system. Be concise and accurate."

        last_err = ""
        for _ in range(self.max_retries + 1):
            try:
                resp = await adapter.chat(
                    [
                        ChatMessage(role="system", content=system_msg),
                        ChatMessage(role="user", content=prompt),
                    ],
                    ModelConfig(model=model, temperature=0.2),
                )
                return AgentStepRecord(
                    role=role,
                    provider=provider,
                    model=model,
                    status="completed",
                    output=resp.content,
                )
            except Exception as exc:
                last_err = str(exc)

        return AgentStepRecord(
            role=role,
            provider=provider,
            model=model,
            status="failed",
            output=last_err,
        )


orchestrator = AgentOrchestrator()
