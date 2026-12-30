"""Disposable database HTTP acceptance for kitchen checkout and preparation."""

import asyncio
import os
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
async def test_kitchen_ticket_live():
    assert os.getenv("RESTAURANT_LIVE_TESTS") == "1"
    assert os.getenv("PHASE71_DISPOSABLE_CONFIRMED") == "1"
    engine = create_async_engine(get_settings().database_url, poolclass=NullPool)
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    users = {r: uuid4() for r in ("owner", "kitchen", "waiter", "cashier")}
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
                text("UPDATE restaurants SET is_active=true WHERE id=:a"), d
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

            h, body = await cart()
            await call("POST", "/public/orders", 409, body, h)
            await call(
                "PATCH",
                base + "/kitchen/settings",
                200,
                {"default_station_id": str(d["s"])},
            )
            checkout_responses = await asyncio.gather(
                client.post("/public/orders", json=body, headers=h),
                client.post("/public/orders", json=body, headers=h),
            )
            assert [r.status_code for r in checkout_responses] == [201, 201]
            orders = [r.json()["data"] for r in checkout_responses]
            assert orders[0]["id"] == orders[1]["id"]
            order = orders[0]
            assert (await call("POST", "/public/orders", 201, body, h))["id"] == order[
                "id"
            ]
            oid = order["id"]
            queue = await call("GET", base + "/kitchen/tickets", 200)
            tickets = [t for t in queue if t["order_id"] == oid]
            assert len(tickets) == 1 and tickets[0]["station_id"] == str(d["s"])
            path = base + "/kitchen/tickets/" + tickets[0]["id"]
            op = base + "/orders/" + oid + "/status"
            await call(
                "PATCH",
                path + "/status",
                409,
                {"expected": "pending", "status": "preparing"},
            )
            await call("PATCH", op, 200, {"expected": "pending", "status": "accepted"})
            await call("PATCH", path + "/priority", 200, {"priority": 80})
            role = "waiter"
            await call(
                "PATCH",
                path + "/status",
                403,
                {"expected": "pending", "status": "preparing"},
            )
            role = "cashier"
            await call("GET", path, 403)
            role = "kitchen"
            await call("PATCH", path + "/priority", 403, {"priority": 90})
            responses = await asyncio.gather(
                *(
                    client.patch(
                        path + "/status",
                        json={"expected": "pending", "status": "preparing"},
                    )
                    for _ in range(2)
                )
            )
            assert sorted(r.status_code for r in responses) == [200, 409]
            rows = await call("GET", path + "/items", 200)
            assert len(rows) == 1 and rows[0]["started_at"] is not None
            item_responses = await asyncio.gather(
                *(
                    client.patch(
                        path + "/items/" + rows[0]["id"] + "/status",
                        json={"expected": "preparing", "status": "ready"},
                    )
                    for _ in range(2)
                )
            )
            assert sorted(r.status_code for r in item_responses) == [200, 409]
            assert (await call("GET", path, 200))["status"] == "ready"
            assert (await call("GET", "/public/orders/" + oid, 200, headers=h))[
                "status"
            ] == "ready"
            role = "owner"
            assert len(await call("GET", path + "/events", 200)) >= 4
            await call(
                "GET", f"/restaurants/{d['b']}/kitchen/tickets/{tickets[0]['id']}", 404
            )
            role = "waiter"
            service_responses = await asyncio.gather(
                *(
                    client.patch(
                        op,
                        json={"expected": "ready", "status": "served"},
                    )
                    for _ in range(2)
                )
            )
            assert sorted(r.status_code for r in service_responses) == [200, 409]
            assert (await call("GET", "/public/orders/" + oid, 200, headers=h))[
                "status"
            ] == "served"
            role = "owner"
            h, body = await cart()
            order = await call("POST", "/public/orders", 201, body, h)
            await call(
                "PATCH",
                base + "/orders/" + order["id"] + "/status",
                200,
                {
                    "expected": "pending",
                    "status": "cancelled",
                    "reason": "Acceptance test",
                },
            )
            queue = await call("GET", base + "/kitchen/tickets?status=cancelled", 200)
            assert any(t["order_id"] == order["id"] for t in queue)
    finally:
        app.dependency_overrides.clear()
        app.dependency_overrides.update(old)
        await engine.dispose()
