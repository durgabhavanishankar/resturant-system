"""Isolated behavioral tests for menu pricing, authorization and storage."""

from decimal import Decimal
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import httpx
import pytest
from fastapi import HTTPException
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from app.core.menu_permissions import MenuPermission
from app.services import customer_cart as cart
from app.services import menu_storage as storage
from app.services.menu_service import MenuService


@pytest.mark.parametrize(
    "case,status",
    [
        ("ok", None),
        ("missing", 404),
        ("inactive_actor", 404),
        ("missing_restaurant", 404),
        ("invalid_role", 403),
        ("waiter", 403),
        ("inactive_restaurant", 409),
        ("integrity", 409),
        ("database", 503),
        ("body", 422),
        ("read", None),
    ],
)
async def test_menu_transaction(case, status):
    db = AsyncMock()
    service = MenuService(db, uuid4())
    actor = NS(role="owner", is_active=True)
    restaurant = NS(is_active=True)
    if case == "missing":
        actor = None
    if case == "inactive_actor":
        actor.is_active = False
    if case == "missing_restaurant":
        restaurant = None
    if case == "invalid_role":
        actor.role = "invalid"
    if case == "waiter":
        actor.role = "waiter"
    if case == "inactive_restaurant":
        restaurant.is_active = False
    service.repo = NS(
        membership=AsyncMock(return_value=actor),
        restaurant=AsyncMock(return_value=restaurant),
    )

    async def run():
        async with service.transaction(
            uuid4(), MenuPermission.EDIT, write=case != "read"
        ):
            if case == "integrity":
                raise IntegrityError("test", {}, Exception())
            if case == "database":
                raise SQLAlchemyError("test")
            if case == "body":
                raise HTTPException(422, "test")

    if status:
        with pytest.raises(HTTPException) as exc:
            await run()
        assert exc.value.status_code == status
        db.rollback.assert_awaited_once()
        db.commit.assert_not_awaited()
    else:
        await run()
        (db.rollback if case == "read" else db.commit).assert_awaited_once()


@pytest.mark.parametrize(
    "case,status",
    [
        ("base", None),
        ("variant", None),
        ("unavailable", 409),
        ("foreign_variant", 422),
        ("foreign_option", 422),
        ("required", 422),
        ("addon", None),
    ],
)
async def test_menu_quote(case, status):
    rid, iid, gid, vid, oid = [uuid4() for _ in range(5)]
    item = NS(
        price=Decimal("10.00"),
        category_id=uuid4(),
        is_active=True,
        is_available=case != "unavailable",
    )
    variant = NS(
        menu_item_id=uuid4() if case == "foreign_variant" else iid,
        is_active=True,
        is_available=True,
        price=Decimal("15.00"),
    )
    option = NS(
        group_id=uuid4() if case == "foreign_option" else gid,
        is_active=True,
        is_available=True,
        price=Decimal("2.00"),
    )
    group = NS(id=gid, min_selections=int(case == "required"), max_selections=1)
    db = AsyncMock()
    db.scalars.return_value = NS(all=lambda: [group])
    service = MenuService(db, rid)
    body = NS(
        variant_id=vid if case in ("variant", "foreign_variant") else None,
        option_ids=[oid] if case in ("addon", "foreign_option") else [],
        quantity=2,
    )
    service.target = AsyncMock(
        side_effect=[item]
        + ([variant] if body.variant_id else [])
        + ([option] if body.option_ids else [])
    )
    service.parent = AsyncMock()
    if status:
        with pytest.raises(HTTPException) as exc:
            await service.quote(rid, iid, body)
        assert exc.value.status_code == status
    else:
        result = await service.quote(rid, iid, body)
        assert Decimal(result["subtotal"]) == Decimal(
            {"base": 20, "variant": 30, "addon": 24}[case]
        )
        assert result["quantity"] == 2


@pytest.mark.parametrize(
    "case,status",
    [("success", None), ("missing", 503), ("network", 503), ("remote_error", 503)],
)
async def test_storage(monkeypatch, case, status):
    monkeypatch.setattr(
        storage, "get_settings", lambda: NS(supabase_url="https://example.invalid")
    )
    monkeypatch.setenv("SUPABASE_MENU_STORAGE_KEY", "test-only")
    if case == "missing":
        monkeypatch.delenv("SUPABASE_MENU_STORAGE_KEY")
    client = AsyncMock()
    client.request.return_value = httpx.Response(
        500 if case == "remote_error" else 200, content=b"image"
    )
    if case == "network":
        client.request.side_effect = httpx.ConnectError("offline")
    context = MagicMock()
    context.__aenter__ = AsyncMock(return_value=client)
    context.__aexit__ = AsyncMock(return_value=False)
    monkeypatch.setattr(storage.httpx, "AsyncClient", lambda **kw: context)
    if status:
        with pytest.raises(HTTPException) as exc:
            await storage.storage_request("GET", "object/test")
        assert exc.value.status_code == status
    else:
        result = await storage.storage_request("GET", "object/test")
        assert result.content == b"image"
        assert (
            client.request.call_args.kwargs["headers"]["Authorization"]
            == "Bearer test-only"
        )
    assert storage.object_path("a/b c") == "object/menu-images/a/b%20c"


@pytest.mark.parametrize(
    "case,status",
    [
        ("missing", 404),
        ("variant_missing", 422),
        ("option_missing", 422),
        ("ancestry", 422),
        ("required", 422),
        ("success", None),
    ],
)
async def test_cart_price(case, status):
    rid, iid, vid, gid, oid = [uuid4() for _ in range(5)]
    item = NS(price=Decimal("10.00"))
    variant = NS(price=Decimal("15.00"))
    group = NS(id=gid, min_selections=int(case == "required"), max_selections=1)
    option = NS(group_id=uuid4() if case == "ancestry" else gid, price=Decimal("2.00"))
    db = AsyncMock()
    db.scalar.side_effect = [
        None if case == "missing" else item,
        None if case == "variant_missing" else variant,
    ]
    db.scalars.side_effect = [
        NS(all=lambda: [group]),
        NS(all=lambda: [] if case == "option_missing" else [option]),
    ]
    options = [] if case == "required" else [oid]
    if status:
        with pytest.raises(HTTPException) as exc:
            await cart.price(db, rid, iid, vid, options, 2)
        assert exc.value.status_code == status
    else:
        values, selected = await cart.price(db, rid, iid, vid, options, 2)
        assert values["subtotal"] == Decimal("34.00")
        assert selected == [option]


@pytest.mark.parametrize("case", ["success", "missing", "inactive"])
async def test_menu_parent(case):
    db = AsyncMock()
    row = None if case == "missing" else NS(is_active=case != "inactive")
    db.execute.return_value = NS(scalar_one_or_none=lambda: row)
    service = MenuService(db, uuid4())
    from app.db.models import MenuCategory

    if case == "success":
        assert await service.parent(MenuCategory, uuid4(), uuid4()) is row
    else:
        with pytest.raises(HTTPException) as exc:
            await service.parent(MenuCategory, uuid4(), uuid4())
        assert exc.value.status_code == (404 if case == "missing" else 409)
