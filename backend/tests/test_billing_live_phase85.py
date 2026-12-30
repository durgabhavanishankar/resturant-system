"""Disposable database HTTP acceptance for kitchen checkout and preparation."""

import asyncio
import os
from decimal import Decimal
from uuid import UUID, uuid4

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool
from test_kitchen_extended_phase71 import execute, rejected, seed

from app.api.dependencies.restaurant_access import get_authenticated_user_id
from app.core.config import get_settings
from app.db.session import get_db
from app.main import app


@pytest.mark.integration
async def test_billing_live_phase85():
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

            assert not (await call("GET", billing + "/settings", 200))["configured"]
            settings = {
                "inclusive": False,
                "classification": "intra",
                "item_rates": {str(d["item"]): 18},
                "charge_rate": 5,
                "round_to_rupee": False,
            }
            await call("PUT", billing + "/settings", 200, settings)
            assert (
                Decimal(
                    (await call("GET", billing + "/settings", 200))["item_rates"][
                        str(d["item"])
                    ]
                )
                == 18
            )
            first = await served()
            second = await served()
            request = {"order_ids": [first]}
            eligible = await call("GET", billing + "/eligible-orders", 200)
            assert first in {x["id"] for x in eligible["items"]}
            quote = await call("POST", billing + "/quote", 200, request)
            assert Decimal(quote["totals"]["total"]) == Decimal("11.80")
            adjusted = await call(
                "POST",
                billing + "/quote",
                200,
                request | {"discount": "1", "charge": "2"},
            )
            assert Decimal(adjusted["totals"]["total"]) == Decimal("12.72")
            await call("POST", billing + "/quote", 422, {"order_ids": [first, first]})
            for role in ("waiter", "kitchen"):
                await call("GET", billing + "/settings", 403)
            role = "cashier"
            await call("PUT", billing + "/settings", 403, settings)
            await call("POST", billing + "/quote", 403, request | {"discount": "1"})
            role = "manager"
            draft = await call("POST", billing + "/bills", 201, request)
            path = billing + "/bills/" + draft["id"]
            await call("POST", path + "/cancel", 200)
            assert (await call("GET", path, 200))["status"] == "cancelled"
            role = "admin"
            responses = await asyncio.gather(
                *(client.post(billing + "/bills", json=request) for _ in range(2))
            )
            assert sorted(r.status_code for r in responses) == [201, 409]
            bill = next(r.json()["data"] for r in responses if r.status_code == 201)
            other = await call("POST", billing + "/bills", 201, {"order_ids": [second]})
            path = billing + "/bills/" + bill["id"]
            other_path = billing + "/bills/" + other["id"]
            role = "cashier"
            responses = await asyncio.gather(
                client.post(path + "/finalize"), client.post(other_path + "/finalize")
            )
            assert [r.status_code for r in responses] == [200, 200]
            invoices = [r.json()["data"]["invoice_number"] for r in responses]
            assert len(set(invoices)) == 2
            assert {int(x.rsplit("-", 1)[1]) for x in invoices} == {1, 2}
            assert (await call("POST", path + "/finalize", 200))[
                "invoice_number"
            ] == invoices[0]
            await call("GET", path + "/events", 403)
            role = "owner"
            await call("POST", path + "/cancel", 409)
            await call("POST", billing + "/quote", 409, request)
            events = await call("GET", path + "/events", 200)
            assert {x["action"] for x in events["items"]} == {"created", "finalized"}
            listing = await call("GET", billing + "/bills?status=finalized", 200)
            assert len(listing["items"]) == 2
            await call("GET", f"/restaurants/{d['b']}/billing/bills/{bill['id']}", 404)
            async with engine.connect() as conn:
                tx = await conn.begin()
                try:
                    params = {
                        "bid": bill["id"],
                        "rid": d["a"],
                        "oid": first,
                        "new": uuid4(),
                        "uid": users["owner"],
                    }
                    # UUID parameters are native UUID objects for asyncpg.
                    params["bid"] = UUID(params["bid"])
                    params["oid"] = UUID(params["oid"])
                    for sql in (
                        "UPDATE bills SET total=0 WHERE id=:bid",
                        "DELETE FROM bills WHERE id=:bid",
                        "UPDATE bill_events SET action='changed' WHERE bill_id=:bid",
                        "DELETE FROM bill_events WHERE bill_id=:bid",
                        "DELETE FROM bill_orders WHERE bill_id=:bid",
                        "UPDATE bill_orders SET order_id=:oid WHERE bill_id=:bid",
                        "INSERT INTO bill_orders (restaurant_id,bill_id,order_id) VALUES (:rid,:bid,:oid)",
                        "INSERT INTO bills (id,restaurant_id,actor_user_id,status,currency,snapshot,total,invoice_number) VALUES (:new,:rid,:uid,'finalized','INR','{}',0,'BAD')",
                    ):
                        await rejected(conn, sql, "P0001", **params)
                    assert (
                        await execute(
                            conn,
                            "SELECT count(*) FROM billing_year_sequences WHERE restaurant_id=:rid AND last_number=2",
                            **params,
                        )
                    ).scalar_one() == 1
                finally:
                    await tx.rollback()
    finally:
        app.dependency_overrides.clear()
        app.dependency_overrides.update(old)
        await engine.dispose()
