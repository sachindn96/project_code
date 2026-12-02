import json
from pathlib import Path
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
import aiosqlite

from app.agents.checkpoints import Checkpoint, FileChangeProposal, checkpoint_manager
from app.agents.orchestrator import AgentRoleName, OrchestrationTask, orchestrator
from app.agents.scanner import ProjectSummary, scan_project
from app.agents.single_loop import SingleModelTask, single_engine
from app.db.database import get_db
from app.providers.base import ChatMessage, ModelConfig, ProviderError, ProviderType
from app.providers.router import registry

router = APIRouter(prefix="/api/agent", tags=["agent"])


class AgentTaskRequest(BaseModel):
    project_id: int
    provider: ProviderType
    model: str
    instruction: str


class AgentTaskResponse(BaseModel):
    plan: list[str]
    explanation: str
    proposals: list[FileChangeProposal]


async def _get_root(project_id: int, db: aiosqlite.Connection) -> Path:
    cursor = await db.execute("SELECT path FROM projects WHERE id = ?", (project_id,))
    row = await cursor.fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Project not found")
    return Path(row["path"]).resolve()


@router.get("/scan", response_model=ProjectSummary)
async def scan_workspace(
    project_id: int = Query(...),
    db: aiosqlite.Connection = Depends(get_db),
):
    """Scan a project directory and return languages, config files, and sample files."""
    root = await _get_root(project_id, db)
    return scan_project(root)


@router.post("/propose", response_model=AgentTaskResponse)
async def plan_and_propose(
    payload: AgentTaskRequest,
    db: aiosqlite.Connection = Depends(get_db),
):
    """Analyze instruction against project summary and propose file diffs for approval."""
    root = await _get_root(payload.project_id, db)
    summary = scan_project(root)

    system_prompt = (
        "You are an expert coding agent. Given a project summary and user instruction, "
        "respond ONLY with valid JSON matching this schema:\n"
        '{"plan": ["step 1", ...], "explanation": "...", "edits": [{"path": "relative/path", "content": "full file content"}]}'
    )
    user_prompt = (
        f"Project root: {summary.root}\n"
        f"Languages: {summary.languages}\n"
        f"Config files: {summary.config_files}\n"
        f"Sample files: {summary.sample_files[:25]}\n\n"
        f"Instruction: {payload.instruction}"
    )

    adapter = registry.get_provider(payload.provider)
    try:
        resp = await adapter.chat(
            [
                ChatMessage(role="system", content=system_prompt),
                ChatMessage(role="user", content=user_prompt),
            ],
            ModelConfig(model=payload.model, temperature=0.1),
        )
    except ProviderError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc

    try:
        raw = resp.content.strip()
        if raw.startswith("```"):
            raw = raw.split("\n", 1)[1].rsplit("```", 1)[0].strip()
        parsed = json.loads(raw)
    except Exception:
        return AgentTaskResponse(plan=[], explanation=resp.content, proposals=[])

    proposals: list[FileChangeProposal] = []
    for edit in parsed.get("edits", []):
        rel_path = edit.get("path")
        content = edit.get("content")
        if isinstance(rel_path, str) and isinstance(content, str):
            try:
                proposals.append(checkpoint_manager.propose_change(root, rel_path, content))
            except PermissionError:
                continue

    return AgentTaskResponse(
        plan=parsed.get("plan", []),
        explanation=parsed.get("explanation", ""),
        proposals=proposals,
    )


@router.post("/proposals/{change_id}/approve", response_model=Checkpoint)
async def approve_proposal(
    change_id: str,
    project_id: int = Query(...),
    db: aiosqlite.Connection = Depends(get_db),
):
    """Approve and apply a proposed file change, creating a rollback checkpoint."""
    root = await _get_root(project_id, db)
    try:
        return checkpoint_manager.apply_proposal(root, change_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc


@router.post("/proposals/{change_id}/reject", response_model=FileChangeProposal)
async def reject_proposal(change_id: str):
    """Reject a proposed file change."""
    try:
        return checkpoint_manager.reject_proposal(change_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/rollback/{checkpoint_id}")
async def rollback_checkpoint(
    checkpoint_id: str,
    project_id: int = Query(...),
    db: aiosqlite.Connection = Depends(get_db),
):
    """Roll back a previously applied file change."""
    root = await _get_root(project_id, db)
    try:
        restored_path = checkpoint_manager.rollback(root, checkpoint_id)
        return {"status": "rolled_back", "path": restored_path}
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


class OrchestrateRequest(BaseModel):
    instruction: str
    fallback_provider: ProviderType
    fallback_model: str
    roles: list[AgentRoleName] = [
        AgentRoleName.PLANNER,
        AgentRoleName.CODER,
        AgentRoleName.REVIEWER,
    ]


@router.post("/orchestrate", response_model=OrchestrationTask)
async def orchestrate_task(payload: OrchestrateRequest):
    """Run a multi-agent pipeline across configured logical roles."""
    task = orchestrator.create_task(payload.instruction)
    task.status = "running"
    context = payload.instruction
    for role in payload.roles:
        step = await orchestrator.run_role(
            role=role,
            prompt=context,
            fallback_provider=payload.fallback_provider,
            fallback_model=payload.fallback_model,
        )
        task.steps.append(step)
        if step.status == "failed":
            task.status = "failed"
            return task
        context = f"{context}\n\n[{role.value} output]:\n{step.output}"
    task.status = "completed"
    return task


@router.get("/tasks/{task_id}", response_model=OrchestrationTask)
async def get_orchestration_task(task_id: str):
    """Retrieve the state and step outputs of an orchestration task."""
    task = orchestrator.get_task(task_id)
    if not task:
        raise HTTPException(status_code=404, detail="Task not found")
    return task


class SingleRunRequest(BaseModel):
    project_id: int
    instruction: str


@router.post("/run", response_model=SingleModelTask)
async def run_single_model_agent(
    payload: SingleRunRequest,
    db: aiosqlite.Connection = Depends(get_db),
):
    """Run the coding workflow using strictly the single active model."""
    root = await _get_root(payload.project_id, db)
    try:
        return await single_engine.run(payload.project_id, root, payload.instruction)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/tasks/{task_id}/cancel")
async def cancel_single_model_task(task_id: str) -> dict[str, str]:
    """Cancel an active single-model agent task."""
    if not single_engine.cancel_task(task_id):
        raise HTTPException(status_code=404, detail="Task not found")
    return {"status": "cancelled", "task_id": task_id}
