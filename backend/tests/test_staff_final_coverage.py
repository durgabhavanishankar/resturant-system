from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from fastapi import HTTPException
from sqlalchemy.exc import SQLAlchemyError

from app.repositories.staff_repository import StaffRepository
from app.services.staff_service import StaffService


@pytest.mark.asyncio
async def test_staff_database_error_rollback():
    db = AsyncMock()
    service = StaffService(db, uuid4())

    with pytest.raises(HTTPException) as exc:
        async with service.transaction(write=True):
            raise SQLAlchemyError("Simulated database failure")

    assert exc.value.status_code == 503
    db.rollback.assert_awaited_once()
    db.commit.assert_not_awaited()


@pytest.mark.asyncio
async def test_staff_authorize_missing_restaurant():
    db = AsyncMock()
    service = StaffService(db, uuid4())

    service.repo.membership = AsyncMock(
        return_value=SimpleNamespace(
            is_active=True,
            role="owner",
        )
    )
    service.repo.restaurant = AsyncMock(return_value=None)

    with pytest.raises(HTTPException) as exc:
        await service.authorize(uuid4(), write=True)

    assert exc.value.status_code == 404


@pytest.mark.asyncio
async def test_staff_authorize_revoked_after_refresh():
    db = AsyncMock()
    service = StaffService(db, uuid4())

    actor = SimpleNamespace(
        is_active=True,
        role="admin",
    )

    service.repo.membership = AsyncMock(return_value=actor)
    service.repo.restaurant = AsyncMock(return_value=SimpleNamespace(is_active=True))

    async def refresh(record):
        record.is_active = False

    db.refresh.side_effect = refresh

    with pytest.raises(HTTPException) as exc:
        await service.authorize(uuid4(), write=True)

    assert exc.value.status_code == 404
    db.refresh.assert_awaited_once_with(actor)


@pytest.mark.asyncio
async def test_staff_authorize_inactive_restaurant():
    db = AsyncMock()
    service = StaffService(db, uuid4())

    service.repo.membership = AsyncMock(
        return_value=SimpleNamespace(
            is_active=True,
            role="owner",
        )
    )

    service.repo.restaurant = AsyncMock(return_value=SimpleNamespace(is_active=False))

    with pytest.raises(HTTPException) as exc:
        await service.authorize(uuid4(), write=True)

    assert exc.value.status_code == 409


@pytest.mark.asyncio
async def test_staff_repository_membership_lock():
    db = AsyncMock()
    repository = StaffRepository(db)

    restaurant_id = uuid4()
    user_id = uuid4()
    member = SimpleNamespace(
        restaurant_id=restaurant_id,
        user_id=user_id,
        is_active=True,
    )

    db.execute.return_value = SimpleNamespace(scalar_one_or_none=lambda: member)

    result = await repository.membership(
        restaurant_id,
        user_id,
        lock=True,
    )

    assert result is member

    statement = db.execute.await_args.args[0]

    assert "FOR UPDATE" in str(statement)
