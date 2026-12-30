import pytest


@pytest.mark.unit
def test_root_endpoint(client):
    response = client.get("/")

    assert response.status_code == 200

    data = response.json()

    assert data["status"] == "healthy"
    assert data["service"] == "restaurant-api"
    assert "version" in data


@pytest.mark.unit
def test_health_endpoint(client):
    response = client.get("/api/v1/health")

    assert response.status_code == 200

    data = response.json()

    assert data["status"] == "healthy"
    assert data["service"] == "restaurant-api"


@pytest.mark.unit
def test_openapi_schema(client):
    response = client.get("/openapi.json")

    assert response.status_code == 200

    paths = response.json()["paths"]

    assert "/" in paths
    assert "/api/v1/health" in paths
    assert "/api/v1/health/database" in paths
    assert "/api/v1/auth/me" in paths


@pytest.mark.unit
def test_swagger_documentation(client):
    response = client.get("/docs")

    assert response.status_code == 200


@pytest.mark.unit
def test_unknown_endpoint(client):
    response = client.get("/api/v1/nonexistent")

    assert response.status_code == 404
