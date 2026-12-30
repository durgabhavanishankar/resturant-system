from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest
from fastapi import FastAPI, HTTPException

from app.api.routes.staff import accept_router, router
from app.core import security
from app.db.models import StaffRole
from app.services.staff_invitation_service import digest, issue_token, normalize_email
from app.services.staff_service import StaffService


def test_token_generation():
    tokens = [issue_token() for _ in range(100)]
    assert len({t for t, _ in tokens}) == 100
    assert all(len(t) == 43 and len(h) == 64 and digest(t) == h for t, h in tokens)
    assert normalize_email(" Test@EXAMPLE.COM ") == "test@example.com"


@pytest.mark.asyncio
@pytest.mark.parametrize("confirmed", [None, "", "invalid", "2026-01-01"])
async def test_unconfirmed(monkeypatch, confirmed):
    monkeypatch.setattr(
        security,
        "get_verified_auth_user",
        AsyncMock(
            return_value={
                "id": str(uuid4()),
                "email": "test@example.com",
                "email_confirmed_at": confirmed,
            }
        ),
    )
    with pytest.raises(HTTPException) as exc:
        await security.get_confirmed_email_user(None)
    assert exc.value.status_code == 403


@pytest.mark.asyncio
async def test_confirmed(monkeypatch):
    uid = str(uuid4())
    monkeypatch.setattr(
        security,
        "get_verified_auth_user",
        AsyncMock(
            return_value={
                "id": uid,
                "email": "test@example.com",
                "email_confirmed_at": "2026-01-01T00:00:00Z",
            }
        ),
    )
    assert await security.get_confirmed_email_user(None) == {
        "id": uid,
        "email": "test@example.com",
    }


def test_routes():
    app = FastAPI()
    app.include_router(router)
    app.include_router(accept_router)
    paths = app.openapi()["paths"]
    assert sum(len(v) for v in paths.values()) == 13


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "role,write,admin,expected",
    [
        ("owner", True, False, 200),
        ("admin", True, False, 200),
        ("manager", False, False, 200),
        ("manager", True, False, 403),
        ("manager", False, True, 403),
        ("waiter", False, False, 403),
        ("staff", False, False, 403),
    ],
)
async def test_authorization(role, write, admin, expected):
    db = MagicMock()
    db.refresh = AsyncMock()
    service = StaffService(db, uuid4())
    service.repo = MagicMock()
    service.repo.membership = AsyncMock(
        return_value=MagicMock(role=role, is_active=True)
    )
    service.repo.restaurant = AsyncMock(return_value=MagicMock(is_active=True))
    if expected == 200:
        assert await service.authorize(uuid4(), write, admin) == StaffRole(role)
    else:
        with pytest.raises(HTTPException) as exc:
            await service.authorize(uuid4(), write, admin)
        assert exc.value.status_code == expected


@pytest.mark.asyncio
async def test_transaction_rollback():
    db = MagicMock(commit=AsyncMock(), rollback=AsyncMock())
    service = StaffService(db, uuid4())
    with pytest.raises(RuntimeError):
        async with service.transaction(write=True):
            raise RuntimeError("test")
    db.rollback.assert_awaited_once()
    db.commit.assert_not_awaited()
