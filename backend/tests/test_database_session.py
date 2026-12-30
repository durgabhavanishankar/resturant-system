from unittest.mock import AsyncMock, MagicMock

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import session as db_session


@pytest.fixture
def mock_session_factory(monkeypatch):
    """
    Create an isolated asynchronous database session.

    No real database connection is established.
    """

    mock_session = MagicMock(spec=AsyncSession)

    context_manager = MagicMock()

    context_manager.__aenter__ = AsyncMock(return_value=mock_session)

    context_manager.__aexit__ = AsyncMock(return_value=False)

    session_factory = MagicMock(return_value=context_manager)

    monkeypatch.setattr(
        db_session,
        "SessionLocal",
        session_factory,
    )

    return (
        mock_session,
        context_manager,
        session_factory,
    )


@pytest.mark.unit
@pytest.mark.asyncio
async def test_get_db_without_configuration(
    monkeypatch,
):
    """
    Verify that missing database configuration
    raises the expected exception.
    """

    monkeypatch.setattr(
        db_session,
        "SessionLocal",
        None,
    )

    generator = db_session.get_db()

    try:
        with pytest.raises(
            RuntimeError,
            match="DATABASE_URL is not configured",
        ):
            await anext(generator)

    finally:
        await generator.aclose()


@pytest.mark.unit
@pytest.mark.asyncio
async def test_get_db_yields_session(
    mock_session_factory,
):
    """
    Verify that get_db yields the session created
    by the configured session factory.
    """

    (
        mock_session,
        context_manager,
        session_factory,
    ) = mock_session_factory

    generator = db_session.get_db()

    try:
        result = await anext(generator)

        assert result is mock_session

        session_factory.assert_called_once_with()

        context_manager.__aenter__.assert_awaited_once()

        context_manager.__aexit__.assert_not_awaited()

    finally:
        await generator.aclose()

    context_manager.__aexit__.assert_awaited_once()


@pytest.mark.unit
@pytest.mark.asyncio
async def test_get_db_normal_completion(
    mock_session_factory,
):
    """
    Verify session cleanup when the dependency
    completes normally.
    """

    (
        mock_session,
        context_manager,
        session_factory,
    ) = mock_session_factory

    generator = db_session.get_db()

    try:
        result = await anext(generator)

        assert result is mock_session

        with pytest.raises(StopAsyncIteration):
            await anext(generator)

        session_factory.assert_called_once_with()

        context_manager.__aexit__.assert_awaited_once_with(
            None,
            None,
            None,
        )

    finally:
        await generator.aclose()


@pytest.mark.unit
@pytest.mark.asyncio
async def test_get_db_cleanup_on_early_close(
    mock_session_factory,
):
    """
    Verify that closing the dependency early
    still exits the session context.
    """

    (
        mock_session,
        context_manager,
        _,
    ) = mock_session_factory

    generator = db_session.get_db()

    try:
        result = await anext(generator)

        assert result is mock_session

    finally:
        await generator.aclose()

    context_manager.__aexit__.assert_awaited_once()

    exception_type = context_manager.__aexit__.await_args.args[0]

    assert exception_type is GeneratorExit


@pytest.mark.unit
@pytest.mark.asyncio
async def test_get_db_cleanup_on_exception(
    mock_session_factory,
):
    """
    Verify that an exception raised while using
    the session is propagated and cleanup occurs.
    """

    (
        mock_session,
        context_manager,
        _,
    ) = mock_session_factory

    generator = db_session.get_db()

    error = RuntimeError("Simulated database operation failure")

    try:
        result = await anext(generator)

        assert result is mock_session

        with pytest.raises(
            RuntimeError,
            match="Simulated database operation failure",
        ):
            await generator.athrow(error)

    finally:
        await generator.aclose()

    context_manager.__aexit__.assert_awaited_once()

    exit_arguments = context_manager.__aexit__.await_args.args

    assert exit_arguments[0] is RuntimeError
    assert exit_arguments[1] is error


@pytest.mark.unit
@pytest.mark.asyncio
async def test_get_db_session_creation_failure(
    mock_session_factory,
):
    """
    Verify that failure to enter the database
    session context is propagated.
    """

    (
        _,
        context_manager,
        session_factory,
    ) = mock_session_factory

    context_manager.__aenter__.side_effect = RuntimeError(
        "Unable to create database session"
    )

    generator = db_session.get_db()

    try:
        with pytest.raises(
            RuntimeError,
            match="Unable to create database session",
        ):
            await anext(generator)

    finally:
        await generator.aclose()

    session_factory.assert_called_once_with()

    context_manager.__aenter__.assert_awaited_once()

    context_manager.__aexit__.assert_not_awaited()
