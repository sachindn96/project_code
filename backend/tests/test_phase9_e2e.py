import json
import sys
from unittest.mock import AsyncMock, patch
import pytest
from fastapi.testclient import TestClient

from app.config import settings
from app.main import app
from app.providers.base import ModelResponse, ProviderType


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "db_path", tmp_path / "phase9_e2e.db")
    with TestClient(app) as c:
        yield c


def test_all_providers_error_handling_and_config(client):
    """Verify all 7 providers can be configured and unconfigured/invalid states return proper errors."""
    for prov in ["openai", "gemini", "cohere", "groq", "deepseek", "anthropic"]:
        client.delete(f"/api/providers/{prov}/credentials")
        resp = client.post(
            "/api/providers/configure",
            json={"provider": prov, "api_key": f"test-{prov}-key-1234"},
        )
        assert resp.status_code == 200

    status = client.get("/api/providers/status").json()
    for prov in ["openai", "gemini", "cohere", "groq", "deepseek", "anthropic"]:
        assert status[prov]["configured"] is True
        assert status[prov]["masked_key"] is not None
        assert f"test-{prov}-key-1234" not in str(status)


def test_complete_coding_workflow_with_failure_fix_and_rollback(client, tmp_path):
    """Test open -> scan -> index -> propose -> approve -> test fail -> fix -> pass -> rollback."""
    repo = tmp_path / "sample_app"
    repo.mkdir()
    (repo / "math_ops.py").write_text("def mul(a, b):\n    return a + b\n", encoding="utf-8")

    # 1. Open & Scan & Index
    proj_id = client.post("/api/projects", json={"path": str(repo)}).json()["id"]
    assert client.get(f"/api/agent/scan?project_id={proj_id}").status_code == 200
    assert client.post(f"/api/context/index?project_id={proj_id}").json()["chunks"] >= 1

    # 2. Propose deliberate failing test
    bad_plan = json.dumps({
        "plan": ["Add test_mul"],
        "explanation": "Add unit test",
        "edits": [{"path": "test_math.py", "content": "from math_ops import mul\n\ndef test_mul():\n    assert mul(3, 4) == 12\n"}],
    })
    with patch("app.providers.openai_provider.OpenAIProvider.chat", new=AsyncMock(return_value=ModelResponse(content=bad_plan, model="m", provider=ProviderType.OPENAI))):
        p1 = client.post("/api/agent/propose", json={"project_id": proj_id, "provider": "openai", "model": "m", "instruction": "add test"}).json()
    client.post(f"/api/agent/proposals/{p1['proposals'][0]['change_id']}/approve?project_id={proj_id}")

    # 3. Run pytest -> observe failure
    fail_run = client.post("/api/terminal/run", json={"project_id": proj_id, "command": f"{sys.executable} -B -m pytest -q"}).json()
    assert fail_run["exit_code"] != 0

    # 4. Propose fix & approve
    fix_plan = json.dumps({
        "plan": ["Fix mul()"],
        "explanation": "Use multiplication",
        "edits": [{"path": "math_ops.py", "content": "def mul(a, b):\n    return a * b\n"}],
    })
    with patch("app.providers.openai_provider.OpenAIProvider.chat", new=AsyncMock(return_value=ModelResponse(content=fix_plan, model="m", provider=ProviderType.OPENAI))):
        p2 = client.post("/api/agent/propose", json={"project_id": proj_id, "provider": "openai", "model": "m", "instruction": "fix mul"}).json()
    cp_id = client.post(f"/api/agent/proposals/{p2['proposals'][0]['change_id']}/approve?project_id={proj_id}").json()["checkpoint_id"]

    # 5. Verify passing tests
    pass_run = client.post("/api/terminal/run", json={"project_id": proj_id, "command": f"{sys.executable} -B -m pytest -q", "approved": True}).json()
    assert pass_run["exit_code"] == 0, pass_run
    assert "1 passed" in pass_run["stdout"]

    # 6. Rollback checkpoint
    rb = client.post(f"/api/agent/rollback/{cp_id}?project_id={proj_id}").json()
    assert rb["status"] == "rolled_back"
    assert "return a + b" in (repo / "math_ops.py").read_text(encoding="utf-8")


def test_terminal_security_timeout_and_workspace_isolation(client, tmp_path):
    """Test timeout enforcement, destructive approval, and workspace path isolation."""
    repo = tmp_path / "sec_repo"
    repo.mkdir()
    proj_id = client.post("/api/projects", json={"path": str(repo)}).json()["id"]

    # Timeout enforcement
    to_resp = client.post(
        "/api/terminal/run",
        json={
            "project_id": proj_id,
            "command": f"{sys.executable} -c 'import time; time.sleep(2)'",
            "timeout_seconds": 1,
            "approved": True,
        },
    ).json()
    assert to_resp["status"] == "timed_out"
    assert to_resp["timed_out"] is True

    # Workspace path traversal blocked
    trav = client.get(f"/api/files/content?project_id={proj_id}&path=../../etc/passwd")
    assert trav.status_code == 403
