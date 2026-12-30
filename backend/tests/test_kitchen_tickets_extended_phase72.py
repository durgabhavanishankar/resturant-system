"""Disposable database HTTP acceptance for kitchen checkout and preparation."""

import os
from uuid import uuid4

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool
from test_kitchen_extended_phase71 import rejected, seed

from app.api.dependencies.restaurant_access import get_authenticated_user_id
from app.core.config import get_settings
from app.core.table_qr import generate_table_qr_token
from app.db.session import get_db
from app.main import app


@pytest.mark.integration
async def test_kitchen_ticket_extended():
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
            qr = generate_table_qr_token()
            await conn.execute(
                text(
                    "UPDATE restaurant_tables SET qr_token=:qr,is_active=true WHERE restaurant_id=:a"
                ),
                {**d, "qr": qr},
            )
            second, third, cat2, item2, item3 = [uuid4() for _ in range(5)]
            await conn.execute(
                text(
                    "INSERT INTO menu_categories (id,restaurant_id,name) VALUES (:id,:a,'Other')"
                ),
                {**d, "id": cat2},
            )
            for item, cat in [(item2, d["cat"]), (item3, cat2)]:
                await conn.execute(
                    text(
                        "INSERT INTO menu_items (id,restaurant_id,category_id,name,price,is_available) VALUES (:id,:a,:cat,:name,10,true)"
                    ),
                    {
                        **d,
                        "id": item,
                        "cat": cat,
                        "name": "Category item" if item == item2 else "Default item",
                    },
                )
            await conn.execute(
                text("DELETE FROM kitchen_stations WHERE restaurant_id=:a"), d
            )
            for name, uid in users.items():
                await conn.execute(
                    text(
                        "INSERT INTO staff_members (id,restaurant_id,user_id,role,full_name,is_active) VALUES (:id,:rid,:uid,:role,'Kitchen test',true)"
                    ),
                    dict(id=uuid4(), rid=d["a"], uid=uid, role=name),
                )
            await conn.execute(
                text("UPDATE restaurants SET is_active=true WHERE id IN (:a,:b)"), d
            )
            await conn.execute(
                text(
                    "INSERT INTO staff_members (id,restaurant_id,user_id,role,full_name,is_active) VALUES (:id,:rid,:uid,'owner','Kitchen test',true)"
                ),
                dict(id=uuid4(), rid=d["b"], uid=users["owner"]),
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

            async def cart(items):
                session = await call(
                    "POST", f"/public/tables/{qr}/customer-sessions", 201
                )
                headers = {"Authorization": "Bearer " + session["session_token"]}
                version = session["cart"]["version"]
                for item in items:
                    c = await call(
                        "POST",
                        "/public/cart/items",
                        201,
                        {
                            "version": version,
                            "menu_item_id": str(item),
                            "quantity": 1,
                            "variant_id": None,
                            "option_ids": [],
                        },
                        headers,
                    )
                    version = c["version"]
                return headers, {"version": version, "idempotency_key": uuid4().hex}

            h, body = await cart([d["item"]])
            legacy = await call("POST", "/public/orders", 201, body, h)
            assert not await call("GET", base + "/kitchen/tickets", 200)
            assert legacy["id"]
            async with engine.begin() as conn:
                for station, name in [
                    (d["s"], "Item"),
                    (second, "Category"),
                    (third, "Default"),
                ]:
                    await conn.execute(
                        text(
                            "INSERT INTO kitchen_stations (id,restaurant_id,name) VALUES (:id,:a,:name)"
                        ),
                        {**d, "id": station, "name": name},
                    )
            await call(
                "POST",
                base + "/kitchen/assignments",
                201,
                {"station_id": str(d["s"]), "menu_item_id": str(d["item"])},
            )
            await call(
                "POST",
                base + "/kitchen/assignments",
                201,
                {"station_id": str(second), "category_id": str(d["cat"])},
            )
            h, body = await cart([d["item"], item2, item3])

            async def counts():
                async with engine.connect() as conn:
                    return tuple(
                        (
                            await conn.execute(
                                text(
                                    "SELECT (SELECT count(*) FROM orders WHERE restaurant_id=:a),(SELECT count(*) FROM kitchen_tickets WHERE restaurant_id=:a),(SELECT count(*) FROM kitchen_ticket_items WHERE restaurant_id=:a),(SELECT count(*) FROM kitchen_ticket_events WHERE restaurant_id=:a)"
                                ),
                                d,
                            )
                        ).one()
                    )

            before = await counts()
            await call("POST", "/public/orders", 409, body, h)
            assert await counts() == before
            await call(
                "PATCH",
                base + "/kitchen/settings",
                200,
                {"default_station_id": str(third)},
            )
            order = await call("POST", "/public/orders", 201, body, h)
            tickets = [
                t
                for t in await call("GET", base + "/kitchen/tickets", 200)
                if t["order_id"] == order["id"]
            ]
            assert len(tickets) == 3
            expected = {
                str(d["s"]): "Rice",
                str(second): "Category item",
                str(third): "Default item",
            }
            for ticket in tickets:
                path = base + "/kitchen/tickets/" + ticket["id"]
                rows = await call("GET", path + "/items", 200)
                assert len(rows) == 1 and rows[0]["name"] == expected.pop(
                    ticket["station_id"]
                )
                foreign = f"/restaurants/{d['b']}/kitchen/tickets/{ticket['id']}"
                await call("GET", foreign, 404)
                await call("GET", foreign + "/items", 404)
                await call(
                    "PATCH",
                    foreign + "/items/" + rows[0]["id"] + "/status",
                    404,
                    {"expected": "pending", "status": "preparing"},
                )
            assert not expected
            async with engine.begin() as conn:
                event_id = (
                    await conn.execute(
                        text(
                            "SELECT id FROM kitchen_ticket_events WHERE restaurant_id=:a LIMIT 1"
                        ),
                        d,
                    )
                ).scalar_one()
                await rejected(
                    conn,
                    "UPDATE kitchen_ticket_events SET event_type='changed' WHERE id=:id",
                    "P0001",
                    id=event_id,
                )
                await rejected(
                    conn,
                    "DELETE FROM kitchen_ticket_events WHERE id=:id",
                    "P0001",
                    id=event_id,
                )
                await conn.execute(
                    text("UPDATE kitchen_stations SET is_active=false WHERE id=:id"),
                    {"id": third},
                )
            h, body = await cart([item3])
            before = await counts()
            await call("POST", "/public/orders", 409, body, h)
            assert await counts() == before
    finally:
        app.dependency_overrides.clear()
        app.dependency_overrides.update(old)
        await engine.dispose()
