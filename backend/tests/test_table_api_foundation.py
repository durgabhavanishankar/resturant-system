from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from fastapi import HTTPException

from app.core.table_permissions import TablePermission
from app.services.table_service import TableService


@pytest.mark.parametrize(
    "role,permission,allowed",
    [
        ("owner", TablePermission.ROTATE, True),
        ("admin", TablePermission.EDIT, True),
        ("manager", TablePermission.ROTATE, False),
        ("waiter", TablePermission.VIEW, True),
        ("cashier", TablePermission.EDIT, False),
        ("kitchen", TablePermission.VIEW, False),
    ],
)
async def test_authorize(role, permission, allowed):
    service = TableService(AsyncMock(), uuid4())
    service.repo.membership = AsyncMock(
        return_value=SimpleNamespace(role=role, is_active=True)
    )
    service.repo.restaurant = AsyncMock(return_value=SimpleNamespace(is_active=True))
    if allowed:
        await service.authorize(uuid4(), permission)
    else:
        with pytest.raises(HTTPException) as exc:
            await service.authorize(uuid4(), permission)
        assert exc.value.status_code == 403


async def test_revoked_after_lock():
    service = TableService(AsyncMock(), uuid4())
    service.repo.membership = AsyncMock(
        side_effect=[SimpleNamespace(is_active=True), SimpleNamespace(is_active=False)]
    )
    service.repo.restaurant = AsyncMock(return_value=SimpleNamespace(is_active=True))
    with pytest.raises(HTTPException) as exc:
        await service.authorize(uuid4(), TablePermission.EDIT, write=True)
    assert exc.value.status_code == 404


async def test_rollback_on_failure():
    db = AsyncMock()
    with pytest.raises(HTTPException):
        async with TableService(db, uuid4()).transaction(write=True):
            raise HTTPException(409, "Conflict")
    db.rollback.assert_awaited_once()
    db.commit.assert_not_awaited()
