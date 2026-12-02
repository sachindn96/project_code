import json
from unittest.mock import AsyncMock, patch
import pytest
from fastapi.testclient import TestClient

from app.agents.single_loop import single_engine
from app.config import settings
from app.main import app
from app.providers.base import ModelResponse, ProviderError, ProviderType


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "db_path", tmp_path / "phase11.db")
    with TestClient(app) as c:
        yield c


def test_single_active_model_only_and_switching(client, tmp_path):
    repo = tmp_path / "single_repo"
    repo.mkdir()
    (repo / "app.py").write_text("def greet():\n    return 'hi'\n", encoding="utf-8")
    proj_id = client.post("/api/projects", json={"path": str(repo)}).json()["id"]

    # Set active model to OpenAI gpt-4o
    client.post("/api/providers/active", json={"provider": "openai", "model": "gpt-4o"})
    active = client.get("/api/providers/active").json()
    assert active == {"provider": "openai", "model": "gpt-4o"}

    mock_json = json.dumps({"plan": ["step 1"], "explanation": "ok", "edits": []})
    openai_mock = AsyncMock(return_value=ModelResponse(content=mock_json, model="gpt-4o", provider=ProviderType.OPENAI))
    gemini_mock = AsyncMock(return_value=ModelResponse(content=mock_json, model="gemini-2.5-flash", provider=ProviderType.GEMINI))

    with patch("app.providers.openai_provider.OpenAIProvider.chat", new=openai_mock), \
         patch("app.providers.gemini_provider.GeminiProvider.chat", new=gemini_mock):
        res1 = client.post("/api/agent/run", json={"project_id": proj_id, "instruction": "analyze"}).json()
        assert res1["provider"] == "openai"
        assert res1["model"] == "gpt-4o"
        assert openai_mock.await_count == 1
        assert gemini_mock.await_count == 0

        # Switch active model to Gemini
        client.post("/api/providers/active", json={"provider": "gemini", "model": "gemini-2.5-flash"})
        res2 = client.post("/api/agent/run", json={"project_id": proj_id, "instruction": "analyze again"}).json()
        assert res2["provider"] == "gemini"
        assert res2["model"] == "gemini-2.5-flash"
        assert gemini_mock.await_count == 1


def test_active_model_failure_does_not_silently_switch(client, tmp_path):
    repo = tmp_path / "fail_repo"
    repo.mkdir()
    (repo / "main.py").write_text("x = 1\n", encoding="utf-8")
    proj_id = client.post("/api/projects", json={"path": str(repo)}).json()["id"]

    client.post("/api/providers/active", json={"provider": "openai", "model": "gpt-4o"})
    failing_mock = AsyncMock(side_effect=ProviderError("Rate limit exceeded", 429, "openai"))
    gemini_mock = AsyncMock()

    with patch("app.providers.openai_provider.OpenAIProvider.chat", new=failing_mock), \
         patch("app.providers.gemini_provider.GeminiProvider.chat", new=gemini_mock):
        res = client.post("/api/agent/run", json={"project_id": proj_id, "instruction": "edit"}).json()

    assert res["status"] == "failed"
    assert "429" in res["error"]
    assert gemini_mock.await_count == 0


def test_single_model_task_cancellation(client):
    task_id = "cancel_test"
    from app.agents.single_loop import SingleModelTask
    single_engine._tasks[task_id] = SingleModelTask(
        task_id=task_id, instruction="x", provider="openai", model="gpt-4o"
    )
    resp = client.post(f"/api/agent/tasks/{task_id}/cancel")
    assert resp.status_code == 200
    assert single_engine.get_task(task_id).status == "cancelled"
