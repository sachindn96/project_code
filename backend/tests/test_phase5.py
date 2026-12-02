import pytest
from fastapi.testclient import TestClient

from app.config import settings
from app.main import app


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "db_path", tmp_path / "test_p5.db")
    with TestClient(app) as c:
        yield c


def test_syntax_aware_indexing_and_hybrid_search(client, tmp_path):
    workspace = tmp_path / "rag_repo"
    workspace.mkdir()
    (workspace / "auth.py").write_text(
        "def verify_jwt_token(token: str) -> bool:\n    return token.startswith('valid_')\n\n"
        "def hash_password(pw: str) -> str:\n    return f'hashed:{pw}'\n",
        encoding="utf-8",
    )

    proj_resp = client.post("/api/projects", json={"path": str(workspace)})
    project_id = proj_resp.json()["id"]

    idx_resp = client.post(f"/api/context/index?project_id={project_id}")
    assert idx_resp.status_code == 200
    assert idx_resp.json()["chunks"] == 2

    search_resp = client.get(f"/api/context/search?project_id={project_id}&q=verify_jwt_token")
    assert search_resp.status_code == 200
    hits = search_resp.json()
    assert len(hits) >= 1
    assert hits[0]["chunk"]["symbol"] == "verify_jwt_token"
    assert hits[0]["untrusted"] is True
