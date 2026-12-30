"""Live database and ASGI configuration acceptance; disposable environment only."""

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
async def test_kitchen_configuration_live():
    assert os.getenv("RESTAURANT_LIVE_TESTS") == "1"
    assert os.getenv("PHASE71_DISPOSABLE_CONFIRMED") == "1"
    engine = create_async_engine(get_settings().database_url, poolclass=NullPool)
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    users = {
        role: uuid4()
        for role in (
            "owner",
            "admin",
            "manager",
            "kitchen",
            "waiter",
            "cashier",
            "staff",
            "inactive",
            "outsider",
        )
    }

    async def db():
        async with sessions() as session:
            yield session

    async def identity():
        return users["owner"]

    old = app.dependency_overrides.copy()
    try:
        async with engine.begin() as conn:
            d = await seed(conn)
            for role, uid in users.items():
                if role == "outsider":
                    continue
                await conn.execute(
                    text(
                        "INSERT INTO staff_members (id,restaurant_id,user_id,role,full_name,is_active) VALUES (:id,:rid,:uid,:role,'Kitchen test',:active)"
                    ),
                    dict(
                        id=uuid4(),
                        rid=d["a"],
                        uid=uid,
                        role="manager" if role == "inactive" else role,
                        active=role != "inactive",
                    ),
                )
        app.dependency_overrides[get_db] = db
        app.dependency_overrides[get_authenticated_user_id] = identity
        base = f"/api/v1/restaurants/{d['a']}/kitchen"
        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://test"
        ) as client:

            async def call(method, path, status, body=None):
                response = await client.request(method, base + path, json=body)
                assert response.status_code == status, (
                    method,
                    path,
                    response.status_code,
                    response.text,
                )
                return response.json().get("data")

            await call("GET", "/stations", 200)
            station = (await call("POST", "/stations", 201, {"name": "Prep"}))["id"]
            await call("GET", f"/stations/{station}", 200)
            await call("PATCH", f"/stations/{station}", 200, {"name": "Prep renamed"})
            await call("POST", "/stations", 409, {"name": "Prep renamed"})
            await call("POST", "/stations", 422, {"name": " "})
            await call("GET", "/assignments", 200)
            body = {"station_id": station, "menu_item_id": str(d["item"])}
            assignment = (await call("POST", "/assignments", 201, body))["id"]
            await call("POST", "/assignments", 409, body)
            await call("POST", "/assignments", 422, {"station_id": station})
            category = (
                await call(
                    "POST",
                    "/assignments",
                    201,
                    {"station_id": station, "category_id": str(d["cat"])},
                )
            )["id"]
            await call("GET", "/settings", 200)
            await call("PATCH", "/settings", 200, {"default_station_id": station})
            settings = await call("PATCH", "/settings", 200, {"target_minutes": 35})
            assert (
                settings["default_station_id"] == station
                and settings["target_minutes"] == 35
            )
            await call("PATCH", "/settings", 422, {"target_minutes": 0})
            await call("POST", f"/stations/{station}/deactivate", 409)
            await call(
                "PATCH", f"/assignments/{assignment}", 200, {"station_id": str(d["s"])}
            )
            for aid in (assignment, category):
                await call("DELETE", f"/assignments/{aid}", 200)
            await call("POST", f"/stations/{station}/deactivate", 409)
            await call("PATCH", "/settings", 200, {"default_station_id": None})
            await call("POST", f"/stations/{station}/deactivate", 200)
            await call("POST", "/assignments", 409, body)
            await call("GET", f"/stations/{d['t']}", 404)
            await call("POST", "/assignments", 404, body | {"station_id": str(d["t"])})
            await call("PATCH", "/settings", 404, {"default_station_id": str(d["t"])})
            for role in users:

                async def actor(role=role):
                    return users[role]

                app.dependency_overrides[get_authenticated_user_id] = actor
                read = (
                    404
                    if role in ("inactive", "outsider")
                    else 403
                    if role in ("cashier", "staff")
                    else 200
                )
                write = (
                    201
                    if role in ("owner", "admin", "manager")
                    else 404
                    if role in ("inactive", "outsider")
                    else 403
                )
                await call("GET", "/stations", read)
                await call("POST", "/stations", write, {"name": "Role " + role})
            app.dependency_overrides[get_authenticated_user_id] = identity
            responses = await asyncio.gather(
                *(
                    client.post(base + "/stations", json={"name": "Concurrent"})
                    for _ in range(2)
                )
            )
            assert sorted(r.status_code for r in responses) == [201, 409]
            listing = await call("GET", "/stations?limit=100", 200)
            assert sum(row["name"] == "Concurrent" for row in listing["items"]) == 1
            async with engine.begin() as conn:
                await conn.execute(
                    text("UPDATE restaurants SET is_active=false WHERE id=:rid"),
                    {"rid": d["a"]},
                )
            await call("GET", "/stations", 409)
    finally:
        app.dependency_overrides.clear()
        app.dependency_overrides.update(old)
        await engine.dispose()
