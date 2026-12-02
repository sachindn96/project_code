import pytest
from fastapi.testclient import TestClient

from app.agents.checkpoints import checkpoint_manager
from app.config import settings
from app.main import app
from app.providers.base import ProviderType
from app.providers.router import registry


def test_active_model_persists_across_restarts(tmp_path, monkeypatch):
    db_file = tmp_path / "persist.db"
    monkeypatch.setattr(settings, "db_path", db_file)

    with TestClient(app) as c1:
        resp = c1.post("/api/providers/active", json={"provider": "anthropic", "model": "claude-sonnet-4-20250514"})
        assert resp.status_code == 200

    # Reset in-memory state to simulate process restart
    registry.set_active_model(ProviderType.OLLAMA, "")

    with TestClient(app) as c2:
        active = c2.get("/api/providers/active").json()
        assert active == {"provider": "anthropic", "model": "claude-sonnet-4-20250514"}


def test_rejected_diff_not_applied_and_security_gates(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "db_path", tmp_path / "sec12.db")
    repo = tmp_path / "repo"
    repo.mkdir()
    target = repo / "app.py"
    target.write_text("v = 1\n", encoding="utf-8")

    with TestClient(app) as client:
        proj_id = client.post("/api/projects", json={"path": str(repo)}).json()["id"]

        # 1. Rejected diff does not modify file
        prop = checkpoint_manager.propose_change(repo, "app.py", "v = 999\n")
        rej = client.post(f"/api/agent/proposals/{prop.change_id}/reject")
        assert rej.status_code == 200
        assert rej.json()["status"] == "rejected"
        assert target.read_text(encoding="utf-8") == "v = 1\n"

        # 2. Git commit without approval is blocked
        git_res = client.post("/api/git/commit", json={"project_id": proj_id, "message": "test", "approved": False})
        assert git_res.status_code == 200
        assert git_res.json()["status"] == "approval_required"

        # 3. Write outside workspace is blocked (403)
        trav = client.put("/api/files/content", json={"project_id": proj_id, "path": "../escape.txt", "content": "bad"})
        assert trav.status_code == 403
