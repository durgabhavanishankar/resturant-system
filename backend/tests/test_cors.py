import pytest

ALLOWED_ORIGIN = "http://localhost:3000"
DISALLOWED_ORIGIN = "https://untrusted.example"


@pytest.mark.unit
def test_allowed_origin(client):
    response = client.get(
        "/api/v1/health",
        headers={
            "Origin": ALLOWED_ORIGIN,
        },
    )

    assert response.status_code == 200

    assert response.headers.get("access-control-allow-origin") == ALLOWED_ORIGIN


@pytest.mark.unit
def test_disallowed_origin(client):
    response = client.get(
        "/api/v1/health",
        headers={
            "Origin": DISALLOWED_ORIGIN,
        },
    )

    assert response.status_code == 200

    assert "access-control-allow-origin" not in response.headers


@pytest.mark.unit
def test_authorized_preflight_request(client):
    response = client.options(
        "/api/v1/auth/me",
        headers={
            "Origin": ALLOWED_ORIGIN,
            "Access-Control-Request-Method": "GET",
            "Access-Control-Request-Headers": ("authorization"),
        },
    )

    assert response.status_code == 200

    assert response.headers.get("access-control-allow-origin") == ALLOWED_ORIGIN

    allowed_headers = response.headers.get(
        "access-control-allow-headers",
        "",
    ).lower()

    assert "authorization" in allowed_headers or "*" in allowed_headers


@pytest.mark.unit
def test_disallowed_preflight_request(client):
    response = client.options(
        "/api/v1/auth/me",
        headers={
            "Origin": DISALLOWED_ORIGIN,
            "Access-Control-Request-Method": "GET",
            "Access-Control-Request-Headers": ("authorization"),
        },
    )

    assert response.status_code == 400

    assert "access-control-allow-origin" not in response.headers
