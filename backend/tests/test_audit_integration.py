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
    monkeypatch.setattr(settings, "db_path", tmp_path / "audit.db")
    with TestClient(app) as c:
        yield c


def test_end_to_end_agent_propose_approve_and_run_tests(client, tmp_path):
    """Test opening a project, proposing multi-file edits, approving, and running pytest."""
    repo = tmp_path / "calc_repo"
    repo.mkdir()
    (repo / "calc.py").write_text("def add(a, b):\n    return a - b\n", encoding="utf-8")

    proj_id = client.post("/api/projects", json={"path": str(repo)}).json()["id"]

    mock_llm_json = json.dumps({
        "plan": ["Fix add() in calc.py", "Add unit test in test_calc.py"],
        "explanation": "Fixed subtraction bug in add() and added pytest test.",
        "edits": [
            {"path": "calc.py", "content": "def add(a, b):\n    return a + b\n"},
            {"path": "test_calc.py", "content": "from calc import add\n\ndef test_add():\n    assert add(2, 3) == 5\n"},
        ],
    })
    mock_resp = ModelResponse(
        content=mock_llm_json,
        model="mock-model",
        provider=ProviderType.OPENAI,
    )

    with patch("app.providers.openai_provider.OpenAIProvider.chat", new=AsyncMock(return_value=mock_resp)):
        propose_resp = client.post(
            "/api/agent/propose",
            json={
                "project_id": proj_id,
                "provider": "openai",
                "model": "mock-model",
                "instruction": "Fix add() and add a test",
            },
        )
    assert propose_resp.status_code == 200
    data = propose_resp.json()
    assert len(data["proposals"]) == 2

    # Approve both proposals
    for p in data["proposals"]:
        app_resp = client.post(f"/api/agent/proposals/{p['change_id']}/approve?project_id={proj_id}")
        assert app_resp.status_code == 200

    # Run pytest in the project via terminal API
    term_resp = client.post(
        "/api/terminal/run",
        json={"project_id": proj_id, "command": f"{sys.executable} -m pytest -q"},
    )
    assert term_resp.status_code == 200
    assert term_resp.json()["exit_code"] == 0
    assert "1 passed" in term_resp.json()["stdout"]


def test_unconfigured_provider_error_handling(client):
    """Verify unconfigured Gemini/Anthropic return 401 rather than crashing."""
    client.delete("/api/providers/gemini/credentials")
    resp = client.post(
        "/api/providers/chat",
        json={
            "provider": "gemini",
            "model": "gemini-2.5-flash",
            "messages": [{"role": "user", "content": "hi"}],
            "stream": False,
        },
    )
    assert resp.status_code == 401


def test_mcp_stdio_discovery_and_call(client):
    """Test real STDIO MCP JSON-RPC 2.0 tool discovery and invocation."""
    mcp_script = (
        "import sys, json; "
        "req = json.loads(sys.stdin.readline()); "
        "m = req['method']; "
        "res = {'tools': [{'name': 'ping', 'description': 'Ping tool', 'inputSchema': {}}]} "
        "if m == 'tools/list' else {'content': [{'type': 'text', 'text': 'pong'}]}; "
        "print(json.dumps({'jsonrpc': '2.0', 'id': req['id'], 'result': res}))"
    )
    reg = client.post(
        "/api/external/mcp/servers",
        json={"name": "test-stdio", "transport": "stdio", "command": sys.executable, "args": ["-c", mcp_script]},
    )
    assert reg.status_code == 200

    tools_resp = client.get("/api/external/mcp/test-stdio/tools")
    assert tools_resp.status_code == 200
    assert tools_resp.json()[0]["name"] == "ping"

    call_resp = client.post(
        "/api/external/mcp/call",
        json={"server": "test-stdio", "tool": "ping", "arguments": {}},
    )
    assert call_resp.status_code == 200
    assert call_resp.json()["content"] == "pong"
    assert call_resp.json()["untrusted"] is True
