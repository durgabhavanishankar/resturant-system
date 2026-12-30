import httpx
import respx

from app.core.config import get_settings


def test_invalid_identity(client, monkeypatch):
    settings = get_settings()
    monkeypatch.setattr(settings, "supabase_url", "https://test-project.supabase.co")
    monkeypatch.setattr(settings, "supabase_anon_key", "test-key")
    with respx.mock:
        respx.get("https://test-project.supabase.co/auth/v1/user").mock(
            return_value=httpx.Response(200, json={"id": "not-a-uuid"})
        )
        response = client.get(
            "/api/v1/auth/me", headers={"Authorization": "Bearer test-token"}
        )
    assert response.status_code == 401


def test_oversized_token(client):
    response = client.get(
        "/api/v1/auth/me", headers={"Authorization": "Bearer " + "a" * 8193}
    )
    assert response.status_code == 401
