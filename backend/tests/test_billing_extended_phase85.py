"""Disposable database HTTP acceptance for kitchen checkout and preparation."""

import os
from decimal import Decimal
from uuid import uuid4

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool
from test_kitchen_extended_phase71 import seed

from app.api.dependencies.restaurant_access import get_authenticated_user_id
from app.core.config import get_settings
from app.db.session import get_db
from app.main import app


@pytest.mark.integration
async def test_billing_extended_phase85(monkeypatch):
    assert os.getenv("RESTAURANT_LIVE_TESTS") == "1"
    assert os.getenv("PHASE71_DISPOSABLE_CONFIRMED") == "1"
    engine = create_async_engine(get_settings().database_url, poolclass=NullPool)
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    users = {
        r: uuid4()
        for r in ("owner", "admin", "manager", "kitchen", "waiter", "cashier")
    }
    role = "owner"
    old = app.dependency_overrides.copy()

    async def db():
        async with sessions() as session:
            yield session

    async def identity():
        return users[role]

    try:
        async with engine.begin() as conn:
            d = await seed(conn)
            item2 = uuid4()
            await conn.execute(
                text(
                    "INSERT INTO menu_items (id,restaurant_id,category_id,name,price,is_available) VALUES (:id,:a,:cat,'Tea',20,true)"
                ),
                d | {"id": item2},
            )
            # Phase 7.2B QR fixture correction
            from app.core.table_qr import generate_table_qr_token, valid_table_qr_token

            valid_qr = generate_table_qr_token()
            assert valid_table_qr_token(valid_qr)
            await conn.execute(
                text(
                    "UPDATE restaurant_tables "
                    "SET qr_token=:qr, is_active=true "
                    "WHERE restaurant_id=:rid"
                ),
                {"qr": valid_qr, "rid": d["a"]},
            )
            qr = (
                await conn.execute(
                    text(
                        "SELECT qr_token FROM restaurant_tables WHERE restaurant_id=:a"
                    ),
                    d,
                )
            ).scalar_one()
            for name, uid in users.items():
                await conn.execute(
                    text(
                        "INSERT INTO staff_members (id,restaurant_id,user_id,role,full_name,is_active) VALUES (:id,:rid,:uid,:role,'Kitchen test',true)"
                    ),
                    dict(id=uuid4(), rid=d["a"], uid=uid, role=name),
                )
            await conn.execute(
                text(
                    "UPDATE restaurants SET is_active=true, tax_enabled=true, tax_rate=5 WHERE id=:a"
                ),
                d,
            )
        app.dependency_overrides[get_db] = db
        app.dependency_overrides[get_authenticated_user_id] = identity
        base = f"/restaurants/{d['a']}"
        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://test/api/v1", timeout=60
        ) as client:

            async def call(method, path, status, body=None, headers=None):
                r = await client.request(method, path, json=body, headers=headers)
                assert r.status_code == status, (method, path, r.status_code, r.text)
                return r.json().get("data")

            async def cart():
                session = await call(
                    "POST", f"/public/tables/{qr}/customer-sessions", 201
                )
                headers = {"Authorization": "Bearer " + session["session_token"]}
                c = await call(
                    "POST",
                    "/public/cart/items",
                    201,
                    {
                        "version": session["cart"]["version"],
                        "menu_item_id": str(d["item"]),
                        "quantity": 1,
                        "variant_id": None,
                        "option_ids": [],
                    },
                    headers,
                )
                c = await call(
                    "POST",
                    "/public/cart/items",
                    201,
                    {
                        "version": c["version"],
                        "menu_item_id": str(item2),
                        "quantity": 1,
                        "variant_id": None,
                        "option_ids": [],
                    },
                    headers,
                )
                return headers, {
                    "version": c["version"],
                    "idempotency_key": uuid4().hex,
                }

            await call(
                "PATCH",
                base + "/kitchen/settings",
                200,
                {"default_station_id": str(d["s"])},
            )
            billing = base + "/billing"

            async def served():
                h, body = await cart()
                order = await call("POST", "/public/orders", 201, body, h)
                oid = order["id"]
                queue = await call("GET", base + "/kitchen/tickets", 200)
                ticket = next(t for t in queue if t["order_id"] == oid)
                path = base + "/kitchen/tickets/" + ticket["id"]
                op = base + "/orders/" + oid + "/status"
                await call(
                    "PATCH", op, 200, {"expected": "pending", "status": "accepted"}
                )
                await call(
                    "PATCH",
                    path + "/status",
                    200,
                    {"expected": "pending", "status": "preparing"},
                )
                rows = await call("GET", path + "/items", 200)
                for item in rows:
                    await call(
                        "PATCH",
                        path + "/items/" + item["id"] + "/status",
                        200,
                        {"expected": "preparing", "status": "ready"},
                    )
                await call("PATCH", op, 200, {"expected": "ready", "status": "served"})
                return oid

            from datetime import datetime

            from sqlalchemy.exc import SQLAlchemyError
            from sqlalchemy.ext.asyncio import AsyncSession

            from app.api.routes import billing as billing_module

            settings = {
                "inclusive": False,
                "classification": "intra",
                "item_rates": {str(d["item"]): 18},
                "charge_rate": 5,
                "round_to_rupee": False,
            }
            await call("PUT", billing + "/settings", 200, settings)
            first = await served()
            second = await served()
            request = {"order_ids": [first]}

            async def quote(expected, **extra):
                q = await call("POST", billing + "/quote", 200, request | extra)
                assert Decimal(q["totals"]["total"]) == Decimal(expected), q
                return q

            q = await quote("32.80")
            assert {Decimal(x["tax_rate"]) for x in q["items"]} == {
                Decimal(5),
                Decimal(18),
            }
            q = await quote("29.52", discount_percent="10")
            assert Decimal(q["totals"]["discount"]) == 3
            q = await quote("29.52", discount="3")
            assert {Decimal(x["discount"]) for x in q["items"]} == {
                Decimal(1),
                Decimal(2),
            }
            await quote("65.60", order_ids=[first, second])
            await call(
                "PUT", billing + "/settings", 200, settings | {"inclusive": True}
            )
            await quote("30.00")
            await call(
                "PUT",
                billing + "/settings",
                200,
                settings | {"classification": "inter"},
            )
            q = await quote("32.80")
            assert Decimal(q["totals"]["igst"]) == Decimal("2.80")
            assert Decimal(q["totals"]["cgst"]) == 0
            await call(
                "PUT", billing + "/settings", 200, settings | {"round_to_rupee": True}
            )
            q = await quote("33")
            assert Decimal(q["totals"]["rounding_adjustment"]) == Decimal("0.20")
            async with engine.begin() as conn:
                await conn.execute(
                    text("UPDATE restaurants SET tax_enabled=false WHERE id=:a"), d
                )
            await quote("30")
            async with engine.begin() as conn:
                await conn.execute(
                    text("UPDATE restaurants SET tax_enabled=true WHERE id=:a"), d
                )
            await call("PUT", billing + "/settings", 200, settings)
            for invalid in (
                {"charge_rate": 101},
                {"item_rates": {str(uuid4()): 5}},
                {"item_rates": {str(d["item"]): -1}},
            ):
                await call("PUT", billing + "/settings", 422, settings | invalid)
            await quote("32.80")
            for role in ("owner", "admin", "manager", "cashier", "waiter", "kitchen"):
                await call(
                    "GET",
                    billing + "/settings",
                    403 if role in ("waiter", "kitchen") else 200,
                )
                await call(
                    "POST",
                    billing + "/quote",
                    403 if role in ("waiter", "kitchen") else 200,
                    request,
                )
            role = "owner"
            await call("POST", f"/restaurants/{d['b']}/billing/quote", 404, request)
            # Inject a failure after the real flushes, before commit.
            original_commit = AsyncSession.commit

            async def fail_commit(self):
                raise SQLAlchemyError("injected pre-commit failure")

            with monkeypatch.context() as patch:
                patch.setattr(AsyncSession, "commit", fail_commit)
                await call("POST", billing + "/bills", 503, request)
            assert AsyncSession.commit is original_commit
            assert not (await call("GET", billing + "/bills", 200))["items"]
            await quote("32.80")
            bill = await call("POST", billing + "/bills", 201, request)
            path = billing + "/bills/" + bill["id"]
            await call("PUT", billing + "/settings", 200, settings | {"item_rates": {}})
            assert (await call("GET", path, 200))["snapshot"] == bill["snapshot"]
            other = await call("POST", billing + "/bills", 201, {"order_ids": [second]})

            class March(datetime):
                @classmethod
                def now(cls, tz=None):
                    return cls(2027, 3, 31, 23, 59, tzinfo=tz)

            class April(datetime):
                @classmethod
                def now(cls, tz=None):
                    return cls(2027, 4, 1, 0, 0, tzinfo=tz)

            with monkeypatch.context() as patch:
                patch.setattr(billing_module, "datetime", March)
                with monkeypatch.context() as failure:
                    failure.setattr(AsyncSession, "commit", fail_commit)
                    await call("POST", path + "/finalize", 503)
                assert (await call("GET", path, 200))["status"] == "draft"
                assert (await call("POST", path + "/finalize", 200))[
                    "invoice_number"
                ] == "B2627-000000001"
                patch.setattr(billing_module, "datetime", April)
                assert (
                    await call(
                        "POST", billing + "/bills/" + other["id"] + "/finalize", 200
                    )
                )["invoice_number"] == "B2728-000000001"
    finally:
        app.dependency_overrides.clear()
        app.dependency_overrides.update(old)
        await engine.dispose()
