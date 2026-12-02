import json
from pathlib import Path
import uuid
from pydantic import BaseModel, Field

from app.agents.checkpoints import FileChangeProposal, checkpoint_manager
from app.agents.scanner import scan_project
from app.context.graph import build_codebase_graph
from app.context.retriever import HybridRetriever, retrievers
from app.providers.base import ChatMessage, ModelConfig, ProviderError
from app.providers.router import registry
from app.providers.usage import UsageRecord, usage_tracker


class SingleModelTask(BaseModel):
    task_id: str
    instruction: str
    provider: str
    model: str
    status: str = "running"  # "running" | "completed" | "failed" | "cancelled"
    plan: list[str] = Field(default_factory=list)
    explanation: str = ""
    proposals: list[FileChangeProposal] = Field(default_factory=list)
    context_sources: list[str] = Field(default_factory=list)
    error: str | None = None


class SingleModelAgentEngine:
    """Executes the full coding workflow using strictly one user-selected model."""

    def __init__(self) -> None:
        self._tasks: dict[str, SingleModelTask] = {}
        self._cancelled: set[str] = set()

    def cancel_task(self, task_id: str) -> bool:
        if task_id not in self._tasks:
            return False
        self._cancelled.add(task_id)
        self._tasks[task_id].status = "cancelled"
        return True

    def get_task(self, task_id: str) -> SingleModelTask | None:
        return self._tasks.get(task_id)

    async def run(self, project_id: int, root: Path, instruction: str) -> SingleModelTask:
        provider, model = registry.get_active_model()
        if not model:
            raise ValueError("No active model selected. Configure an active provider and model first.")

        task_id = str(uuid.uuid4())[:8]
        task = SingleModelTask(
            task_id=task_id,
            instruction=instruction,
            provider=provider.value,
            model=model,
        )
        self._tasks[task_id] = task

        # 1. Gather deduplicated project context
        summary = scan_project(root)
        graph = build_codebase_graph(root)
        retriever = retrievers.get(project_id)
        if retriever is None:
            retriever = HybridRetriever()
            retriever.index_directory(root)
            retrievers[project_id] = retriever

        hits = retriever.retrieve(instruction, top_k=5)
        seen_sources: set[str] = set()
        context_snippets: list[str] = []
        for h in hits:
            loc = f"{h.chunk.file_path}:{h.chunk.start_line}-{h.chunk.end_line}"
            if loc not in seen_sources:
                seen_sources.add(loc)
                task.context_sources.append(loc)
                context_snippets.append(f"[{loc}]\n{h.chunk.content}")

        if task_id in self._cancelled:
            task.status = "cancelled"
            return task

        # 2. Invoke the single active model (never silently switch on error)
        system_prompt = (
            "You are an expert coding agent. Respond ONLY with valid JSON:\n"
            '{"plan": ["step 1", ...], "explanation": "...", "edits": [{"path": "relative/path", "content": "full file content"}]}'
        )
        user_prompt = (
            f"Project languages: {summary.languages}\n"
            f"Graph files: {list(graph.files.keys())[:20]}\n"
            f"Retrieved context:\n" + "\n---\n".join(context_snippets) + f"\n\nInstruction: {instruction}"
        )

        adapter = registry.get_provider(provider)
        try:
            resp = await adapter.chat(
                [ChatMessage(role="system", content=system_prompt), ChatMessage(role="user", content=user_prompt)],
                ModelConfig(model=model, temperature=0.1),
            )
        except ProviderError as exc:
            task.status = "failed"
            task.error = f"{provider.value}/{model} failed ({exc.status_code}): {exc.message}"
            return task

        usage_tracker.record(
            UsageRecord(
                provider=provider.value,
                model=model,
                input_tokens=resp.usage.input_tokens if resp.usage else None,
                output_tokens=resp.usage.output_tokens if resp.usage else None,
                duration_ms=resp.duration_ms,
            )
        )

        if task_id in self._cancelled:
            task.status = "cancelled"
            return task

        try:
            raw = resp.content.strip()
            if raw.startswith("```"):
                raw = raw.split("\n", 1)[1].rsplit("```", 1)[0].strip()
            parsed = json.loads(raw)
        except Exception:
            task.explanation = resp.content
            task.status = "completed"
            return task

        task.plan = parsed.get("plan", [])
        task.explanation = parsed.get("explanation", "")
        for edit in parsed.get("edits", []):
            rel_path, content = edit.get("path"), edit.get("content")
            if isinstance(rel_path, str) and isinstance(content, str):
                try:
                    task.proposals.append(checkpoint_manager.propose_change(root, rel_path, content))
                except PermissionError:
                    continue

        task.status = "completed"
        return task


single_engine = SingleModelAgentEngine()
