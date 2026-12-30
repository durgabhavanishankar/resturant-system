"""Exercise defensive paths without accessing a live database."""

from decimal import localcontext
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from fastapi import HTTPException, Response
from sqlalchemy.exc import SQLAlchemyError
from starlette.requests import Request

from app.api.routes.tables import listing, resolve
from app.core.table_permissions import TablePermission
from app.schemas.validators import validate_tax_rate
from app.services.staff_invitation_service import StaffInvitationService
from app.services.table_service import TableService


@pytest.mark.parametrize("query", [b"page=1&page=2", b"unknown=1"])
async def test_invalid_query(query):
    request = Request({"type": "http", "query_string": query})
    with pytest.raises(HTTPException) as error:
        await listing(
            uuid4(), AsyncMock(), uuid4(), Response(), request, 1, 20, "all", ""
        )
    assert error.value.status_code == 422


async def test_invalid_public_token():
    db = AsyncMock()
    with pytest.raises(HTTPException) as error:
        await resolve("invalid", db, Response())
    assert error.value.status_code == 404
    db.execute.assert_not_awaited()


async def test_database_failure_rolls_back():
    db = AsyncMock()
    with pytest.raises(HTTPException) as error:
        async with TableService(db, uuid4()).transaction(write=True):
            raise SQLAlchemyError("database unavailable")
    assert error.value.status_code == 503
    db.rollback.assert_awaited_once()
    db.commit.assert_not_awaited()


async def test_invalid_stored_role():
    service = TableService(AsyncMock(), uuid4())
    service.repo = AsyncMock()
    service.repo.membership.return_value = SimpleNamespace(
        is_active=True, role="invalid"
    )
    service.repo.restaurant.return_value = SimpleNamespace(is_active=True)
    with pytest.raises(HTTPException) as error:
        await service.authorize(uuid4(), TablePermission.VIEW)
    assert error.value.status_code == 403


async def test_missing_table():
    db = AsyncMock()
    db.execute.return_value = SimpleNamespace(scalar_one_or_none=lambda: None)
    with pytest.raises(HTTPException) as error:
        await TableService(db, uuid4()).target(uuid4(), uuid4())
    assert error.value.status_code == 404


def test_legacy_qr_rejected():
    with pytest.raises(HTTPException) as error:
        TableService.qr_payload(SimpleNamespace(qr_token="legacy"))
    assert error.value.status_code == 409


def test_tax_precision_failure():
    with localcontext() as context:
        context.prec = 2
        with pytest.raises(ValueError, match="Invalid tax rate precision"):
            validate_tax_rate("12.34")


async def test_invitation_role_denied():
    from app.db.models import StaffRole

    service = StaffInvitationService(AsyncMock(), uuid4())
    service.authorize = AsyncMock(return_value=StaffRole.admin)
    service.repo = AsyncMock()
    service.repo.get.return_value = SimpleNamespace(role="admin")

    with pytest.raises(HTTPException) as error:
        await service.change_invitation(uuid4(), uuid4(), True)

    assert error.value.status_code == 403
    service.repo.save.assert_not_awaited()
