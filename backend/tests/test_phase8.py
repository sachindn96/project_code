from unittest.mock import AsyncMock, patch
import pytest
from fastapi.testclient import TestClient

from app.config import settings
from app.main import app
from app.providers.base import ModelResponse, ProviderType
from app.providers.credentials import mask_api_key


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "db_path", tmp_path / "phase8.db")
    with TestClient(app) as c:
        yield c


def test_credential_masking_and_deletion(client):
    assert mask_api_key("sk-1234567890abcd") == "sk-***abcd"
    assert mask_api_key(None) is None

    client.post("/api/providers/configure", json={"provider": "openai", "api_key": "sk-1234567890abcd"})
    status = client.get("/api/providers/status").json()
    assert status["openai"]["masked_key"] == "sk-***abcd"
    assert "sk-1234567890abcd" not in str(status)

    del_resp = client.delete("/api/providers/openai/credentials")
    assert del_resp.status_code == 200
    status2 = client.get("/api/providers/status").json()
    assert status2["openai"]["masked_key"] is None


def test_cohere_adapter_and_routing(client):
    client.delete("/api/providers/cohere/credentials")
    unconf = client.post(
        "/api/providers/chat",
        json={
            "provider": "cohere",
            "model": "command-a-03-2025",
            "messages": [{"role": "user", "content": "hi"}],
            "stream": False,
        },
    )
    assert unconf.status_code == 401

    client.post("/api/providers/configure", json={"provider": "cohere", "api_key": "co-test-key-1234"})
    mock_resp = ModelResponse(content="hello from cohere", model="command-a-03-2025", provider=ProviderType.COHERE)
    with patch("app.providers.cohere_provider.CohereProvider.chat", new=AsyncMock(return_value=mock_resp)):
        ok = client.post(
            "/api/providers/chat",
            json={
                "provider": "cohere",
                "model": "command-a-03-2025",
                "messages": [{"role": "user", "content": "hi"}],
                "stream": False,
            },
        )
    assert ok.status_code == 200
    assert ok.json()["content"] == "hello from cohere"


def test_terminal_approval_gate(client, tmp_path):
    repo = tmp_path / "term_repo"
    repo.mkdir()
    proj_id = client.post("/api/projects", json={"path": str(repo)}).json()["id"]

    # Destructive command without approval -> blocked with approval_required
    blocked = client.post(
        "/api/terminal/run",
        json={"project_id": proj_id, "command": "rm -rf ./nonexistent", "approved": False},
    )
    assert blocked.status_code == 200
    assert blocked.json()["status"] == "approval_required"
    assert blocked.json()["risk_level"] == "destructive"

    # Safe read-only command -> runs immediately
    safe = client.post(
        "/api/terminal/run",
        json={"project_id": proj_id, "command": "echo safe_ok", "approved": False},
    )
    assert safe.status_code == 200
    assert safe.json()["status"] == "completed"
    assert "safe_ok" in safe.json()["stdout"]
