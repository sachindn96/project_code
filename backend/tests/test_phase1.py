import pytest
from fastapi.testclient import TestClient

from app.config import settings
from app.main import app


@pytest.fixture
def client(tmp_path, monkeypatch):
    db_file = tmp_path / "test.db"
    monkeypatch.setattr(settings, "db_path", db_file)
    with TestClient(app) as c:
        yield c


def test_health(client):
    resp = client.get("/api/health")
    assert resp.status_code == 200
    assert resp.json()["status"] == "ok"


def test_project_files_and_terminal(client, tmp_path):
    workspace = tmp_path / "sample_repo"
    workspace.mkdir()
    (workspace / "hello.py").write_text("print('hello')\n", encoding="utf-8")

    # Open project
    resp = client.post("/api/projects", json={"path": str(workspace)})
    assert resp.status_code == 200
    project_id = resp.json()["id"]

    # List projects
    list_resp = client.get("/api/projects")
    assert list_resp.status_code == 200
    assert len(list_resp.json()) == 1

    # File tree
    tree_resp = client.get(f"/api/files/tree?project_id={project_id}")
    assert tree_resp.status_code == 200
    assert tree_resp.json()[0]["name"] == "hello.py"

    # Read file
    read_resp = client.get(f"/api/files/content?project_id={project_id}&path=hello.py")
    assert read_resp.status_code == 200
    assert "print('hello')" in read_resp.json()["content"]

    # Path traversal blocked
    bad_resp = client.get(f"/api/files/content?project_id={project_id}&path=../outside.txt")
    assert bad_resp.status_code == 403

    # Write file
    write_resp = client.put(
        "/api/files/content",
        json={"project_id": project_id, "path": "new_dir/test.txt", "content": "ok"},
    )
    assert write_resp.status_code == 200
    assert (workspace / "new_dir" / "test.txt").read_text(encoding="utf-8") == "ok"

    # Terminal run
    term_resp = client.post(
        "/api/terminal/run",
        json={"project_id": project_id, "command": "echo phase1_ok"},
    )
    assert term_resp.status_code == 200
    assert term_resp.json()["exit_code"] == 0
    assert "phase1_ok" in term_resp.json()["stdout"]
