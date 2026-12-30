import httpx
import pytest
import respx

from app.core.config import get_settings

TEST_USER = {
    "id": "11111111-1111-4111-8111-111111111111",
    "email": "test@example.com",
    "role": "authenticated",
}


@pytest.fixture
def auth_url(monkeypatch):
    settings = get_settings()

    monkeypatch.setattr(
        settings,
        "supabase_url",
        "https://test-project.supabase.co",
    )

    monkeypatch.setattr(
        settings,
        "supabase_anon_key",
        "test-api-key",
    )

    return "https://test-project.supabase.co/auth/v1/user"


@pytest.mark.unit
def test_missing_token(client):
    response = client.get("/api/v1/auth/me")

    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"


@pytest.mark.unit
def test_invalid_token(client, auth_url):
    with respx.mock:
        route = respx.get(auth_url).mock(
            return_value=httpx.Response(
                401,
                json={"message": "Invalid token"},
            )
        )

        response = client.get(
            "/api/v1/auth/me",
            headers={"Authorization": "Bearer invalid-token"},
        )

        assert route.called
        assert response.status_code == 401


@pytest.mark.unit
def test_valid_token(client, auth_url):
    with respx.mock:
        route = respx.get(auth_url).mock(
            return_value=httpx.Response(
                200,
                json=TEST_USER,
            )
        )

        response = client.get(
            "/api/v1/auth/me",
            headers={"Authorization": "Bearer test-valid-token"},
        )

        assert route.called
        assert response.status_code == 200

        data = response.json()

        assert data["authenticated"] is True
        assert data["user"]["id"] == TEST_USER["id"]
        assert data["user"]["email"] == TEST_USER["email"]

        request = route.calls.last.request

        assert request.headers["authorization"] == "Bearer test-valid-token"


@pytest.mark.unit
def test_expired_token(client, auth_url):
    with respx.mock:
        respx.get(auth_url).mock(
            return_value=httpx.Response(
                401,
                json={"message": "Token expired"},
            )
        )

        response = client.get(
            "/api/v1/auth/me",
            headers={"Authorization": "Bearer expired-token"},
        )

        assert response.status_code == 401


@pytest.mark.unit
def test_auth_service_unavailable(client, auth_url):
    with respx.mock:
        respx.get(auth_url).mock(
            return_value=httpx.Response(
                503,
                json={"message": "Service unavailable"},
            )
        )

        response = client.get(
            "/api/v1/auth/me",
            headers={"Authorization": "Bearer test-token"},
        )

        assert response.status_code == 503


@pytest.mark.unit
def test_auth_network_failure(client, auth_url):
    with respx.mock:
        respx.get(auth_url).mock(
            side_effect=httpx.ConnectError("Simulated connection failure")
        )

        response = client.get(
            "/api/v1/auth/me",
            headers={"Authorization": "Bearer test-token"},
        )

        assert response.status_code == 503


@pytest.mark.unit
def test_invalid_user_response(client, auth_url):
    with respx.mock:
        respx.get(auth_url).mock(
            return_value=httpx.Response(
                200,
                json={"email": "test@example.com"},
            )
        )

        response = client.get(
            "/api/v1/auth/me",
            headers={"Authorization": "Bearer test-token"},
        )

        assert response.status_code == 401


@pytest.mark.unit
def test_auth_configuration_missing(client, monkeypatch):
    settings = get_settings()

    monkeypatch.setattr(settings, "supabase_url", "")
    monkeypatch.setattr(settings, "supabase_anon_key", "")

    response = client.get(
        "/api/v1/auth/me",
        headers={"Authorization": "Bearer test-token"},
    )

    assert response.status_code == 503


@pytest.mark.unit
def test_malformed_auth_response(client, auth_url):
    with respx.mock:
        respx.get(auth_url).mock(
            return_value=httpx.Response(
                200,
                text="Invalid JSON response",
            )
        )

        response = client.get(
            "/api/v1/auth/me",
            headers={"Authorization": "Bearer test-token"},
        )

        assert response.status_code == 503
