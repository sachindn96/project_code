import pytest
from fastapi.testclient import TestClient

from app.agents.orchestrator import AgentRoleName
from app.agents.parallel import FileConflictError, ParallelSubtask, detect_file_conflicts, run_parallel_subtasks
from app.config import settings
from app.context.graph import build_codebase_graph
from app.main import app
from app.providers.base import ProviderType


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "db_path", tmp_path / "phase10.db")
    with TestClient(app) as c:
        yield c


def test_multilang_codebase_graph(tmp_path):
    (tmp_path / "api.py").write_text("from db import get_user\ndef handle():\n    pass\n", encoding="utf-8")
    (tmp_path / "ui.ts").write_text("import { api } from './client';\nexport function App() {}\n", encoding="utf-8")
    (tmp_path / "main.go").write_text('package main\nimport "fmt"\nfunc main() {}\n', encoding="utf-8")

    graph = build_codebase_graph(tmp_path)
    assert "handle" in graph.files["api.py"].symbols
    assert "db" in graph.files["api.py"].imports
    assert "App" in graph.files["ui.ts"].symbols
    assert "./client" in graph.files["ui.ts"].imports
    assert "main" in graph.files["main.go"].symbols


@pytest.mark.anyio
async def test_parallel_file_conflict_detection():
    t1 = ParallelSubtask(task_id="t1", role=AgentRoleName.CODER, prompt="a", owned_files=["app.py"])
    t2 = ParallelSubtask(task_id="t2", role=AgentRoleName.CODER, prompt="b", owned_files=["app.py"])
    assert detect_file_conflicts([t1, t2]) == ["app.py"]

    with pytest.raises(FileConflictError):
        await run_parallel_subtasks([t1, t2], ProviderType.OLLAMA, "qwen2.5-coder")


def test_git_approval_gate(client, tmp_path):
    repo = tmp_path / "git_repo"
    repo.mkdir()
    proj_id = client.post("/api/projects", json={"path": str(repo)}).json()["id"]

    res = client.post("/api/git/branch", json={"project_id": proj_id, "branch_name": "feat/test", "approved": False})
    assert res.status_code == 200
    assert res.json()["status"] == "approval_required"
