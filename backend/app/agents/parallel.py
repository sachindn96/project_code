import asyncio
from pydantic import BaseModel, Field

from app.agents.orchestrator import AgentRoleName, AgentStepRecord, orchestrator
from app.providers.base import ProviderType


class FileConflictError(Exception):
    """Raised when two parallel agent tasks claim write ownership of the same file."""


class ParallelSubtask(BaseModel):
    task_id: str
    role: AgentRoleName
    prompt: str
    owned_files: list[str] = Field(default_factory=list)


def detect_file_conflicts(subtasks: list[ParallelSubtask]) -> list[str]:
    """Return any file paths claimed by more than one parallel subtask."""
    seen: dict[str, str] = {}
    conflicts: list[str] = []
    for st in subtasks:
        for path in st.owned_files:
            if path in seen and seen[path] != st.task_id:
                conflicts.append(path)
            seen[path] = st.task_id
    return sorted(set(conflicts))


async def run_parallel_subtasks(
    subtasks: list[ParallelSubtask],
    fallback_provider: ProviderType,
    fallback_model: str,
    secondary_provider: tuple[ProviderType, str] | None = None,
) -> list[AgentStepRecord]:
    """Execute independent agent subtasks concurrently after verifying no file conflicts."""
    conflicts = detect_file_conflicts(subtasks)
    if conflicts:
        raise FileConflictError(f"File ownership conflict detected: {', '.join(conflicts)}")

    async def _run_one(st: ParallelSubtask) -> AgentStepRecord:
        res = await orchestrator.run_role(st.role, st.prompt, fallback_provider, fallback_model)
        if res.status == "failed" and secondary_provider is not None:
            sec_prov, sec_model = secondary_provider
            res = await orchestrator.run_role(st.role, st.prompt, sec_prov, sec_model)
        return res

    return list(await asyncio.gather(*(_run_one(st) for st in subtasks)))
