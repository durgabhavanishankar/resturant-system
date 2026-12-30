"""Opt-in integration tests against a development database only."""

import asyncio
import os
from uuid import uuid4

import pytest
import pytest_asyncio
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.api.dependencies.restaurant_access import get_authenticated_user_id
from app.api.routes.tables import public_router, router
from app.core.config import get_settings
from app.db.models import Restaurant, RestaurantTable, StaffMember, TableSession
from app.db.session import get_db
from app.repositories.staff_repository import StaffRepository

pytestmark = pytest.mark.integration


@pytest_asyncio.fixture
async def env():
    assert os.getenv("RESTAURANT_LIVE_TESTS") == "1", "Development DB opt-in required"
    engine = create_async_engine(get_settings().database_url, poolclass=NullPool)
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    rid, other, owner, outsider = [uuid4() for _ in range(4)]
    try:
        async with sessions.begin() as db:
            for r, u in [(rid, owner), (other, outsider)]:
                db.add(Restaurant(id=r, name="Table test", slug=f"table-test-{r.hex}"))
                await db.flush()
                db.add(
                    StaffMember(
                        restaurant_id=r,
                        user_id=u,
                        role="owner",
                        full_name="Test Owner",
                        is_active=True,
                    )
                )
        yield sessions, rid, other, owner, outsider
    finally:
        try:
            async with sessions.begin() as db:
                for model in (TableSession, RestaurantTable, StaffMember):
                    await db.execute(
                        delete(model).where(model.restaurant_id.in_([rid, other]))
                    )
                await db.execute(
                    delete(Restaurant).where(Restaurant.id.in_([rid, other]))
                )
        finally:
            await engine.dispose()


def client(env, uid=None):
    app = FastAPI()
    app.include_router(router)
    app.include_router(public_router)

    async def database():
        async with env[0]() as db:
            yield db

    async def identity():
        return uid or env[3]

    app.dependency_overrides[get_db] = database
    app.dependency_overrides[get_authenticated_user_id] = identity
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


def root(env):
    return f"/api/v1/restaurants/{env[1]}/tables"


def draft(n, name=None):
    return {"table_number": n, "capacity": 4, "table_name": name, "section": "Indoor"}


async def create(c, env, n=1, name=None):
    r = await c.post(root(env), json=draft(n, name))
    assert r.status_code == 201, r.status_code
    return root(env) + "/" + r.json()["data"]["id"]


async def test_lifecycle(env):
    async with client(env) as c, client(env, env[4]) as outsider:
        path = await create(c, env)
        assert (await outsider.get(path)).status_code == 404
        assert (await c.patch(path, json={"capacity": 6})).status_code == 200
        detail = (await c.get(path)).json()["data"]
        assert detail["capacity"] == 6 and "qr_token" not in detail
        assert (await c.get(root(env) + "/summary")).json()["data"]["total_tables"] == 1
        q = (await c.get(path + "/qr")).json()["data"]
        public = "/api/v1/public/tables/"
        assert (await c.get(public + q["qr_token"])).status_code == 200
        r = await c.post(path + "/qr/rotate")
        assert r.status_code == 200
        new = r.json()["data"]
        assert new["qr_version"] == q["qr_version"] + 1
        assert (await c.get(public + q["qr_token"])).status_code == 404
        assert (
            await c.patch(path + "/status", json={"is_active": False})
        ).status_code == 200
        assert (await c.get(public + new["qr_token"])).status_code == 404
        assert (
            await c.patch(path + "/status", json={"is_active": True})
        ).status_code == 200
        assert (await c.get(public + new["qr_token"])).status_code == 200
        async with env[0].begin() as db:
            await db.execute(
                update(Restaurant)
                .where(Restaurant.id == env[1])
                .values(is_active=False)
            )
        assert (await c.get(public + new["qr_token"])).status_code == 404
        assert (await c.patch(path, json={"capacity": 7})).status_code == 409


async def test_bulk_rollback_and_search(env):
    async with client(env) as c:
        await create(c, env, 1, "Literal % marker")
        r = await c.post(root(env) + "/bulk", json={"tables": [draft(2), draft(1)]})
        assert r.status_code == 409
        assert (await c.get(root(env))).json()["data"]["total"] == 1
        assert (
            await c.post(root(env) + "/bulk", json={"tables": [draft(2), draft(3)]})
        ).status_code == 201
        assert (await c.get(root(env), params={"search": "%"})).json()["data"][
            "total"
        ] == 1
        d = (await c.get(root(env), params={"page": 10, "limit": 1})).json()["data"]
        assert d["items"] == [] and d["total"] == 3


async def test_concurrent_creation(env):
    async with client(env) as a, client(env) as b:
        results = await asyncio.wait_for(
            asyncio.gather(
                a.post(root(env), json=draft(1)), b.post(root(env), json=draft(1))
            ),
            90,
        )
        assert sorted(r.status_code for r in results) == [201, 409]
        assert (await a.get(root(env))).json()["data"]["total"] == 1


async def test_concurrent_rotation(env):
    async with client(env) as a, client(env) as b:
        path = await create(a, env)
        results = await asyncio.wait_for(
            asyncio.gather(a.post(path + "/qr/rotate"), b.post(path + "/qr/rotate")), 90
        )
        assert all(r.status_code == 200 for r in results)
        data = sorted(
            (r.json()["data"] for r in results), key=lambda d: d["qr_version"]
        )
        assert [d["qr_version"] for d in data] == [2, 3]
        assert (
            await a.get("/api/v1/public/tables/" + data[0]["qr_token"])
        ).status_code == 404
        assert (
            await a.get("/api/v1/public/tables/" + data[1]["qr_token"])
        ).status_code == 200


async def test_unfinished_session(env):
    from uuid import UUID

    async with client(env) as c:
        path = await create(c, env)
        async with env[0].begin() as db:
            db.add(
                TableSession(
                    restaurant_id=env[1],
                    table_id=UUID(path.rsplit("/", 1)[1]),
                    status="open",
                )
            )
        assert (await c.post(path + "/qr/rotate")).status_code == 409
        assert (
            await c.patch(path + "/status", json={"is_active": False})
        ).status_code == 409


async def test_revocation_between_checks(env, monkeypatch):
    original = StaffRepository.restaurant
    reached = asyncio.Event()
    proceed = asyncio.Event()

    async def pause(self, rid, lock=False):
        if rid == env[1] and lock:
            reached.set()
            await asyncio.wait_for(proceed.wait(), 30)
        return await original(self, rid, lock=lock)

    async with client(env) as c:
        monkeypatch.setattr(StaffRepository, "restaurant", pause)
        task = asyncio.create_task(c.post(root(env), json=draft(1)))
        try:
            await asyncio.wait_for(reached.wait(), 30)
            async with env[0].begin() as db:
                await db.execute(
                    update(StaffMember)
                    .where(StaffMember.restaurant_id == env[1])
                    .values(is_active=False)
                )
        finally:
            proceed.set()
            result = await asyncio.wait_for(task, 90)
        assert result.status_code == 404
        async with env[0]() as db:
            assert (
                await db.execute(
                    select(RestaurantTable).where(
                        RestaurantTable.restaurant_id == env[1]
                    )
                )
            ).scalars().all() == []
