import httpx
import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool

from app.api.routes import health
from app.core.config import get_settings
from app.main import app


@pytest_asyncio.fixture
async def database_health_client(monkeypatch):
    settings = get_settings()

    test_engine = create_async_engine(
        settings.database_url,
        poolclass=NullPool,
        pool_pre_ping=True,
    )

    monkeypatch.setattr(
        health,
        "engine",
        test_engine,
    )

    transport = httpx.ASGITransport(app=app)

    try:
        async with httpx.AsyncClient(
            transport=transport,
            base_url="http://testserver",
        ) as client:
            yield client

    finally:
        await test_engine.dispose()


@pytest.mark.integration
@pytest.mark.asyncio
async def test_database_health_endpoint(
    database_health_client,
):
    response = await database_health_client.get("/api/v1/health/database")

    assert response.status_code == 200, response.text

    data = response.json()

    assert data["status"] == "connected"
    assert data["database"] == "PostgreSQL"
    assert "message" in data


@pytest.mark.integration
@pytest.mark.asyncio
async def test_database_health_response_structure(
    database_health_client,
):
    response = await database_health_client.get("/api/v1/health/database")

    assert response.status_code == 200, response.text

    assert response.headers["content-type"].startswith("application/json")

    data = response.json()

    required_fields = {
        "status",
        "database",
        "message",
    }

    assert required_fields.issubset(data.keys())

    assert isinstance(data["status"], str)
    assert isinstance(data["database"], str)
    assert isinstance(data["message"], str)


@pytest.mark.integration
@pytest.mark.asyncio
async def test_database_health_repeated_requests(
    database_health_client,
):
    for _ in range(3):
        response = await database_health_client.get("/api/v1/health/database")

        assert response.status_code == 200, response.text
        assert response.json()["status"] == "connected"
