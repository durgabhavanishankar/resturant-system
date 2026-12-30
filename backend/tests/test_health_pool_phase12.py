from unittest.mock import AsyncMock

import pytest

from app.api.routes import health
from app.db import session
from app.main import app, lifespan


@pytest.mark.unit
def test_health_pool_is_separate():
    if session.engine is None:
        assert health.engine is None
    else:
        assert health.engine is not session.engine
        assert health.engine.pool.size() == 1
        assert health.engine.pool._pre_ping is True


@pytest.mark.unit
@pytest.mark.asyncio
async def test_health_pool_disposed(monkeypatch):
    mock = AsyncMock()
    monkeypatch.setattr(health, "engine", mock)
    async with lifespan(app):
        mock.dispose.assert_not_awaited()
    mock.dispose.assert_awaited_once()
