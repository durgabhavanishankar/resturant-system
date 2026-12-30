import pytest


@pytest.mark.unit
@pytest.mark.parametrize(
    "path, status",
    [
        ("/api/v1/health", 200),
        ("/api/v1/auth/me", 401),
        ("/api/v1/missing-phase11", 404),
    ],
)
def test_api_response_security(client, path, status):
    response = client.get(path)
    assert response.status_code == status
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["x-frame-options"] == "DENY"
    assert response.headers["referrer-policy"] == "no-referrer"
    assert response.headers["cache-control"] == "no-store"


@pytest.mark.unit
def test_unknown_cors_header_rejected(client):
    response = client.options(
        "/api/v1/auth/me",
        headers={
            "Origin": "http://localhost:3000",
            "Access-Control-Request-Method": "GET",
            "Access-Control-Request-Headers": "x-unapproved-phase11",
        },
    )
    assert response.status_code == 400


@pytest.mark.unit
def test_unknown_cors_method_rejected(client):
    response = client.options(
        "/api/v1/auth/me",
        headers={
            "Origin": "http://localhost:3000",
            "Access-Control-Request-Method": "TRACE",
        },
    )
    assert response.status_code == 400
