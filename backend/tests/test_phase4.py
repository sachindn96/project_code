from fastapi.testclient import TestClient

from app.main import app


def test_mcp_server_registration():
    with TestClient(app) as client:
        resp = client.post(
            "/api/external/mcp/servers",
            json={"name": "local-fs", "transport": "stdio", "command": "echo", "args": []},
        )
        assert resp.status_code == 200
        assert resp.json()["server"] == "local-fs"

        list_resp = client.get("/api/external/mcp/servers")
        assert list_resp.status_code == 200
        names = [s["name"] for s in list_resp.json()]
        assert "local-fs" in names
