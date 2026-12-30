import pytest
import pytest_asyncio
from fastapi.testclient import TestClient

from app.main import app


@pytest.fixture
def client():
    with TestClient(app) as test_client:
        yield test_client


@pytest_asyncio.fixture
async def phase93_application_engine_lifecycle():
    """Release application connections before the test event loop closes."""
    from app.db.session import engine

    try:
        yield
    finally:
        if engine is not None:
            await engine.dispose()
