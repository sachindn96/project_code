from fastapi.testclient import TestClient

from app.main import app


def test_provider_config_and_roles():
    with TestClient(app) as client:
        # Configure OpenAI (key should never be returned in status)
        resp = client.post(
            "/api/providers/configure",
            json={"provider": "openai", "api_key": "sk-secret-test"},
        )
        assert resp.status_code == 200

        status_resp = client.get("/api/providers/status")
        assert status_resp.status_code == 200
        data = status_resp.json()
        assert data["openai"]["configured"] is True
        assert "sk-secret-test" not in str(data)

        # Assign role
        role_resp = client.post(
            "/api/providers/roles",
            json={"role": "coding", "provider": "openai", "model": "gpt-4o"},
        )
        assert role_resp.status_code == 200

        roles_list = client.get("/api/providers/roles")
        assert roles_list.status_code == 200
        assert roles_list.json()["coding"] == {"provider": "openai", "model": "gpt-4o"}
