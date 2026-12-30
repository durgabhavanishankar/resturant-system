from unittest.mock import AsyncMock, MagicMock

import httpx
import pytest
import pytest_asyncio
from sqlalchemy.exc import OperationalError

from app.api.routes import health
from app.main import app

DATABASE_HEALTH_URL = "/api/v1/health/database"


@pytest_asyncio.fixture
async def health_client():
    """
    Create an asynchronous HTTP client for
    isolated health endpoint testing.
    """

    transport = httpx.ASGITransport(app=app)

    async with httpx.AsyncClient(
        transport=transport,
        base_url="http://testserver",
    ) as client:
        yield client


@pytest.fixture
def mock_database_engine(monkeypatch):
    """
    Replace the real database engine with
    an isolated mock engine.
    """

    connection = MagicMock()

    connection.execute = AsyncMock()

    context_manager = MagicMock()

    context_manager.__aenter__ = AsyncMock(return_value=connection)

    context_manager.__aexit__ = AsyncMock(return_value=False)

    engine = MagicMock()

    engine.connect.return_value = context_manager

    monkeypatch.setattr(
        health,
        "engine",
        engine,
    )

    return engine, connection, context_manager


@pytest.mark.unit
@pytest.mark.asyncio
async def test_database_health_not_configured(
    health_client,
    monkeypatch,
):
    """
    Verify HTTP 503 when the database engine
    is not configured.
    """

    monkeypatch.setattr(
        health,
        "engine",
        None,
    )

    response = await health_client.get(DATABASE_HEALTH_URL)

    assert response.status_code == 503

    assert response.json() == {"detail": "Database is not configured"}


@pytest.mark.unit
@pytest.mark.asyncio
async def test_database_health_connection_failure(
    health_client,
    mock_database_engine,
):
    """
    Verify HTTP 503 when the database connection
    cannot be established.
    """

    (
        engine,
        connection,
        context_manager,
    ) = mock_database_engine

    context_manager.__aenter__.side_effect = ConnectionError(
        "Simulated database connection failure"
    )

    response = await health_client.get(DATABASE_HEALTH_URL)

    assert response.status_code == 503

    assert response.json() == {"detail": "Database unavailable"}

    engine.connect.assert_called_once_with()

    connection.execute.assert_not_awaited()

    context_manager.__aexit__.assert_not_awaited()


@pytest.mark.unit
@pytest.mark.asyncio
async def test_database_health_query_failure(
    health_client,
    mock_database_engine,
):
    """
    Verify HTTP 503 when the health query fails.
    """

    (
        engine,
        connection,
        context_manager,
    ) = mock_database_engine

    connection.execute.side_effect = OperationalError(
        "SELECT 1",
        {},
        RuntimeError("Simulated query failure"),
    )

    response = await health_client.get(DATABASE_HEALTH_URL)

    assert response.status_code == 503

    assert response.json() == {"detail": "Database unavailable"}

    engine.connect.assert_called_once_with()

    connection.execute.assert_awaited_once()

    context_manager.__aexit__.assert_awaited_once()


@pytest.mark.unit
@pytest.mark.asyncio
async def test_database_health_connection_timeout(
    health_client,
    mock_database_engine,
):
    """
    Verify that a database connection timeout
    returns HTTP 503.
    """

    (
        _,
        connection,
        context_manager,
    ) = mock_database_engine

    context_manager.__aenter__.side_effect = TimeoutError("Simulated database timeout")

    response = await health_client.get(DATABASE_HEALTH_URL)

    assert response.status_code == 503

    assert response.json() == {"detail": "Database unavailable"}

    connection.execute.assert_not_awaited()


@pytest.mark.unit
@pytest.mark.asyncio
async def test_database_health_does_not_expose_errors(
    health_client,
    mock_database_engine,
):
    """
    Verify that internal exception details
    are not exposed in API responses.
    """

    (
        _,
        connection,
        _,
    ) = mock_database_engine

    sensitive_message = "Internal database credentials: password=FAKE_TEST_PASSWORD"

    connection.execute.side_effect = RuntimeError(sensitive_message)

    response = await health_client.get(DATABASE_HEALTH_URL)

    assert response.status_code == 503

    assert response.json() == {"detail": "Database unavailable"}

    assert sensitive_message not in response.text

    assert "FAKE_TEST_PASSWORD" not in response.text


@pytest.mark.unit
@pytest.mark.asyncio
async def test_database_health_recovery(
    health_client,
    mock_database_engine,
):
    """
    Verify that the health endpoint can recover
    after a temporary database failure.
    """

    (
        engine,
        connection,
        context_manager,
    ) = mock_database_engine

    connection.execute.side_effect = [
        ConnectionError("Temporary database failure"),
        MagicMock(),
    ]

    failed_response = await health_client.get(DATABASE_HEALTH_URL)

    assert failed_response.status_code == 503

    assert failed_response.json() == {"detail": "Database unavailable"}

    recovered_response = await health_client.get(DATABASE_HEALTH_URL)

    assert recovered_response.status_code == 200

    assert recovered_response.json() == {
        "status": "connected",
        "database": "PostgreSQL",
        "message": "Database connection successful",
    }

    assert engine.connect.call_count == 2

    assert connection.execute.await_count == 2

    assert context_manager.__aexit__.await_count == 2

    for call in connection.execute.await_args_list:
        statement = call.args[0]

        assert str(statement) == "SELECT 1"


@pytest.mark.unit
@pytest.mark.asyncio
async def test_application_health_during_database_failure(
    health_client,
    monkeypatch,
):
    """
    Verify that application liveness remains
    healthy when the database is unavailable.
    """

    monkeypatch.setattr(
        health,
        "engine",
        None,
    )

    application_response = await health_client.get("/api/v1/health")

    database_response = await health_client.get(DATABASE_HEALTH_URL)

    assert application_response.status_code == 200

    assert application_response.json()["status"] == "healthy"

    assert database_response.status_code == 503
