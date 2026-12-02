import pytest
from fastapi.testclient import TestClient

from app.agents.checkpoints import checkpoint_manager
from app.config import settings
from app.main import app


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "db_path", tmp_path / "test_p3.db")
    with TestClient(app) as c:
        yield c


def test_scan_and_checkpoint_approval_rollback(client, tmp_path):
    workspace = tmp_path / "repo"
    workspace.mkdir()
    target = workspace / "app.py"
    target.write_text("x = 1\n", encoding="utf-8")

    proj_resp = client.post("/api/projects", json={"path": str(workspace)})
    project_id = proj_resp.json()["id"]

    # Scan workspace
    scan_resp = client.get(f"/api/agent/scan?project_id={project_id}")
    assert scan_resp.status_code == 200
    assert scan_resp.json()["languages"]["Python"] == 1

    # Propose change, approve, and rollback
    proposal = checkpoint_manager.propose_change(workspace, "app.py", "x = 2\n")
    assert "-x = 1" in proposal.diff
    assert "+x = 2" in proposal.diff

    approve_resp = client.post(
        f"/api/agent/proposals/{proposal.change_id}/approve?project_id={project_id}"
    )
    assert approve_resp.status_code == 200
    cp_id = approve_resp.json()["checkpoint_id"]
    assert target.read_text(encoding="utf-8") == "x = 2\n"

    rollback_resp = client.post(
        f"/api/agent/rollback/{cp_id}?project_id={project_id}"
    )
    assert rollback_resp.status_code == 200
    assert target.read_text(encoding="utf-8") == "x = 1\n"
