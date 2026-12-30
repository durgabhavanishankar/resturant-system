"""Development PostgreSQL tests; authentication overridden, persistence real."""

import asyncio
import os
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
import pytest_asyncio
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.api.routes.staff import accept_router, router
from app.core.config import get_settings
from app.core.security import get_confirmed_email_user, get_current_user
from app.db.models import Restaurant, StaffAuditEvent, StaffInvitation, StaffMember
from app.db.session import get_db
from app.repositories.staff_repository import StaffRepository

pytestmark = pytest.mark.integration


@pytest_asyncio.fixture
async def env():
    assert os.getenv("RESTAURANT_LIVE_TESTS") == "1", "Development DB opt-in required"
    engine = create_async_engine(get_settings().database_url, poolclass=NullPool)
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    rid, other, owner, outsider, recipient = (uuid4() for _ in range(5))
    email = f"{recipient.hex}@example.com"
    try:
        async with sessions.begin() as db:
            for r, u in [(rid, owner), (other, outsider)]:
                db.add(
                    Restaurant(
                        id=r,
                        name=f"Staff integration {r.hex}",
                        slug=f"staff-test-{r.hex}",
                    )
                )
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
        yield sessions, rid, other, owner, outsider, recipient, email
    finally:
        try:
            async with sessions.begin() as db:
                for model in (StaffAuditEvent, StaffInvitation, StaffMember):
                    await db.execute(
                        delete(model).where(model.restaurant_id.in_([rid, other]))
                    )
                await db.execute(
                    delete(Restaurant).where(Restaurant.id.in_([rid, other]))
                )
            async with sessions() as db:
                for model in (
                    StaffAuditEvent,
                    StaffInvitation,
                    StaffMember,
                    Restaurant,
                ):
                    col = Restaurant.id if model is Restaurant else model.restaurant_id
                    assert (
                        await db.scalar(
                            select(func.count())
                            .select_from(model)
                            .where(col.in_([rid, other]))
                        )
                        == 0
                    )
        finally:
            await engine.dispose()


def client(env, uid, email=None):
    sessions = env[0]
    app = FastAPI()
    app.include_router(router)
    app.include_router(accept_router)

    async def database():
        async with sessions() as db:
            yield db

    async def identity():
        return {"id": str(uid), "email": email or env[6], "role": "authenticated"}

    app.dependency_overrides[get_db] = database
    app.dependency_overrides[get_current_user] = identity
    app.dependency_overrides[get_confirmed_email_user] = identity
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


def base(env):
    return f"/api/v1/restaurants/{env[1]}/staff"


ACCEPT = "/api/v1/staff/invitations/accept"


async def issue(c, env, email=None, role="waiter"):
    response = await c.post(
        base(env) + "/invitations", json={"email": email or env[6], "role": role}
    )
    assert response.status_code == 201, response.status_code
    return response.json()["data"]


async def accept(c, token):
    return await c.post(ACCEPT, json={"token": token, "full_name": "Test Recipient"})


async def test_lifecycle(env):
    async with client(env, env[3]) as owner, client(env, env[5]) as recipient:
        url = base(env)
        invitation = await issue(owner, env)
        iid = invitation["invitation"]["id"]
        token = invitation["token"]
        assert (await owner.get(url + "/invitations")).json()["data"]["total"] == 1
        assert (await owner.get(url + "/invitations/" + iid)).json()["data"][
            "status"
        ] == "pending"
        assert (
            await owner.post(
                url + "/invitations", json={"email": env[6], "role": "waiter"}
            )
        ).status_code == 409
        response = await accept(recipient, token)
        assert response.status_code == 200
        sid = response.json()["data"]["id"]
        assert (await accept(recipient, token)).status_code == 409
        assert (await owner.get(url + "/" + sid)).status_code == 200
        assert (
            await owner.patch(url + "/" + sid, json={"full_name": "Updated % Staff"})
        ).status_code == 200
        assert (
            await owner.patch(url + "/" + sid + "/role", json={"role": "cashier"})
        ).status_code == 200
        assert (
            await owner.patch(url + "/" + sid + "/status", json={"is_active": False})
        ).status_code == 200
        assert (await recipient.get(url)).status_code == 404
        summary = (await owner.get(url + "/summary")).json()["data"]
        assert (
            summary["total_staff"],
            summary["active_staff"],
            summary["inactive_staff"],
            summary["pending_invitations"],
        ) == (2, 1, 1, 0)
        result = (
            await owner.get(
                url, params={"role": "cashier", "status": "inactive", "search": "%"}
            )
        ).json()["data"]
        assert result["total"] == 1 and result["items"][0]["id"] == sid
        assert (await owner.get(url, params={"page": 3, "limit": 1})).json()["data"][
            "items"
        ] == []
        assert (
            await owner.patch(url + "/" + sid + "/status", json={"is_active": True})
        ).status_code == 200
        assert (await recipient.get(url)).status_code == 403
        audit = await owner.get(url + "/audit-events")
        assert audit.status_code == 200
        assert audit.json()["data"]["total"] == 6
        assert token not in audit.text and "token_hash" not in audit.text
        assert {x["action"] for x in audit.json()["data"]["items"]} == {
            "invited",
            "invitation_accepted",
            "profile_updated",
            "role_updated",
            "status_updated",
        }


async def test_rotation_revocation_expiry(env):
    async with (
        client(env, env[3]) as owner,
        client(env, env[5]) as recipient,
        client(env, env[4], "wrong@example.com") as wrong,
    ):
        url = base(env) + "/invitations"
        first = await issue(owner, env)
        iid = first["invitation"]["id"]
        assert (await accept(wrong, first["token"])).status_code == 404
        rotated = await owner.post(f"{url}/{iid}/resend")
        assert rotated.status_code == 200
        token = rotated.json()["data"]["token"]
        assert token != first["token"]
        assert (await accept(recipient, first["token"])).status_code == 404
        assert (await owner.post(f"{url}/{iid}/revoke")).status_code == 200
        assert (await accept(recipient, token)).status_code == 409
        second = await issue(owner, env)
        async with env[0].begin() as db:
            now = datetime.now(UTC)
            await db.execute(
                update(StaffInvitation)
                .where(
                    StaffInvitation.restaurant_id == env[1],
                    StaffInvitation.status == "pending",
                )
                .values(
                    created_at=now - timedelta(days=3),
                    expires_at=now - timedelta(days=1),
                )
            )
        assert (await accept(recipient, second["token"])).status_code == 409
        assert (await owner.get(url, params={"status": "expired"})).json()["data"][
            "total"
        ] == 1
        await issue(owner, env)


async def test_tenant_and_owner_protection(env):
    async with client(env, env[3]) as owner, client(env, env[4]) as outsider:
        url = base(env)
        sid = (await owner.get(url)).json()["data"]["items"][0]["id"]
        for suffix in ("", "/summary", "/audit-events", "/invitations", "/" + sid):
            assert (await outsider.get(url + suffix)).status_code == 404
        assert (
            await outsider.patch(url + "/" + sid + "/status", json={"is_active": False})
        ).status_code == 404
        assert (
            await owner.patch(url + "/" + sid + "/status", json={"is_active": False})
        ).status_code == 403
        assert (
            await owner.post(
                url + "/invitations", json={"email": env[6], "role": "owner"}
            )
        ).status_code == 422
        assert (await owner.get(url + "?page=1&page=2")).status_code == 422
        assert (await owner.get(url + "?unknown=1")).status_code == 422


async def test_concurrent_acceptance(env):
    async with (
        client(env, env[3]) as owner,
        client(env, env[5]) as a,
        client(env, env[5]) as b,
    ):
        invitation = await issue(owner, env)
        responses = await asyncio.wait_for(
            asyncio.gather(
                accept(a, invitation["token"]), accept(b, invitation["token"])
            ),
            timeout=90,
        )
        assert sorted(r.status_code for r in responses) == [200, 409]
        async with env[0]() as db:
            assert (
                await db.scalar(
                    select(func.count())
                    .select_from(StaffMember)
                    .where(
                        StaffMember.restaurant_id == env[1],
                        StaffMember.user_id == env[5],
                    )
                )
                == 1
            )
            assert (
                await db.scalar(
                    select(func.count())
                    .select_from(StaffAuditEvent)
                    .where(
                        StaffAuditEvent.restaurant_id == env[1],
                        StaffAuditEvent.action == "invitation_accepted",
                    )
                )
                == 1
            )


async def test_concurrent_creation(env):
    async with client(env, env[3]) as a, client(env, env[3]) as b:
        payload = {"email": env[6], "role": "waiter"}
        responses = await asyncio.wait_for(
            asyncio.gather(
                a.post(base(env) + "/invitations", json=payload),
                b.post(base(env) + "/invitations", json=payload),
            ),
            timeout=90,
        )
        assert sorted(r.status_code for r in responses) == [201, 409]
        async with env[0]() as db:
            assert (
                await db.scalar(
                    select(func.count())
                    .select_from(StaffInvitation)
                    .where(StaffInvitation.restaurant_id == env[1])
                )
                == 1
            )
            assert (
                await db.scalar(
                    select(func.count())
                    .select_from(StaffAuditEvent)
                    .where(StaffAuditEvent.restaurant_id == env[1])
                )
                == 1
            )


async def test_concurrent_accept_revoke(env):
    async with client(env, env[3]) as owner, client(env, env[5]) as recipient:
        invitation = await issue(owner, env)
        iid = invitation["invitation"]["id"]
        responses = await asyncio.wait_for(
            asyncio.gather(
                accept(recipient, invitation["token"]),
                owner.post(base(env) + f"/invitations/{iid}/revoke"),
            ),
            timeout=90,
        )
        assert sorted(r.status_code for r in responses) == [200, 409]
        async with env[0]() as db:
            row = (
                await db.execute(
                    select(StaffInvitation).where(
                        StaffInvitation.restaurant_id == env[1]
                    )
                )
            ).scalar_one()
            count = await db.scalar(
                select(func.count())
                .select_from(StaffMember)
                .where(
                    StaffMember.restaurant_id == env[1], StaffMember.user_id == env[5]
                )
            )
            assert (row.status, count) == (
                ("accepted", 1) if responses[0].status_code == 200 else ("revoked", 0)
            )


def break_audit(monkeypatch):
    original = StaffRepository.audit

    def invalid(self, rid, uid, action, **kwargs):
        original(self, rid, uid, "invalid_test_action", **kwargs)

    monkeypatch.setattr(StaffRepository, "audit", invalid)


async def test_accept_audit_rollback(env, monkeypatch):
    async with client(env, env[3]) as owner, client(env, env[5]) as recipient:
        invitation = await issue(owner, env)
        with monkeypatch.context() as patch:
            break_audit(patch)
            assert (await accept(recipient, invitation["token"])).status_code == 409
        async with env[0]() as db:
            row = (
                await db.execute(
                    select(StaffInvitation).where(
                        StaffInvitation.restaurant_id == env[1]
                    )
                )
            ).scalar_one()
            assert row.status == "pending" and row.accepted_by is None
            assert (
                await db.scalar(
                    select(func.count())
                    .select_from(StaffMember)
                    .where(
                        StaffMember.restaurant_id == env[1],
                        StaffMember.user_id == env[5],
                    )
                )
                == 0
            )
            assert (
                await db.scalar(
                    select(func.count())
                    .select_from(StaffAuditEvent)
                    .where(StaffAuditEvent.restaurant_id == env[1])
                )
                == 1
            )
        assert (await accept(recipient, invitation["token"])).status_code == 200


async def test_mutation_audit_rollback(env, monkeypatch):
    async with client(env, env[3]) as owner, client(env, env[5]) as recipient:
        invitation = await issue(owner, env)
        member = (await accept(recipient, invitation["token"])).json()["data"]
        url = base(env) + "/" + member["id"] + "/role"
        with monkeypatch.context() as patch:
            break_audit(patch)
            assert (await owner.patch(url, json={"role": "cashier"})).status_code == 409
        result = await owner.get(base(env) + "/" + member["id"])
        assert result.json()["data"]["role"] == "waiter"
        assert (await owner.get(base(env) + "/audit-events")).json()["data"][
            "total"
        ] == 2
        assert (await owner.patch(url, json={"role": "cashier"})).status_code == 200


async def test_admin_and_manager_permissions(env):
    admin, manager = uuid4(), uuid4()
    async with env[0].begin() as db:
        for uid, role in [(admin, "admin"), (manager, "manager")]:
            db.add(
                StaffMember(
                    restaurant_id=env[1],
                    user_id=uid,
                    role=role,
                    full_name=role.title(),
                    is_active=True,
                )
            )
    async with client(env, admin) as a, client(env, manager) as m:
        url = base(env)
        assert (await m.get(url)).status_code == 200
        assert (await m.get(url + "/audit-events")).status_code == 403
        assert (await m.get(url + "/invitations")).status_code == 403
        assert (
            await m.post(url + "/invitations", json={"email": env[6], "role": "waiter"})
        ).status_code == 403
        assert (
            await a.post(url + "/invitations", json={"email": env[6], "role": "admin"})
        ).status_code == 403
        await issue(a, env, role="manager")
        rows = (await a.get(url)).json()["data"]["items"]
        sid = next(x["id"] for x in rows if x["role"] == "manager")
        assert (
            await a.patch(url + "/" + sid + "/role", json={"role": "admin"})
        ).status_code == 403
        assert (
            await a.patch(url + "/" + sid + "/role", json={"role": "waiter"})
        ).status_code == 200
        assert (await m.get(url)).status_code == 403


async def test_creation_audit_rollback(env, monkeypatch):
    async with client(env, env[3]) as owner:
        with monkeypatch.context() as patch:
            break_audit(patch)
            response = await owner.post(
                base(env) + "/invitations", json={"email": env[6], "role": "waiter"}
            )
            assert response.status_code == 409
        async with env[0]() as db:
            for model in (StaffInvitation, StaffAuditEvent):
                assert (
                    await db.scalar(
                        select(func.count())
                        .select_from(model)
                        .where(model.restaurant_id == env[1])
                    )
                    == 0
                )
        await issue(owner, env)


@pytest.mark.parametrize("change,expected", [("is_active", 404), ("role", 403)])
async def test_cross_module_revocation_order(env, monkeypatch, change, expected):
    from fastapi import HTTPException
    from sqlalchemy import text

    from app.schemas.restaurant import RestaurantUpdate
    from app.services.restaurant_service import RestaurantService
    from app.services.staff_service import StaffService

    sessions, rid, _, owner, _, recipient, _ = env
    async with sessions.begin() as db:
        member = StaffMember(
            restaurant_id=rid,
            user_id=recipient,
            role="admin",
            full_name="Concurrent Admin",
            is_active=True,
        )
        db.add(member)
        await db.flush()
        sid = member.id

    ready = asyncio.Event()
    release = asyncio.Event()
    async with sessions() as staff_db, sessions() as restaurant_db:
        staff = StaffService(staff_db, owner)
        restaurant = RestaurantService(restaurant_db, recipient)
        original = staff.repo.target

        async def pause_target(*args):
            ready.set()
            await asyncio.wait_for(release.wait(), 60)
            return await original(*args)

        monkeypatch.setattr(staff.repo, "target", pause_target)
        blocker = await staff_db.scalar(text("SELECT pg_backend_pid()"))
        waiter = await restaurant_db.scalar(text("SELECT pg_backend_pid()"))
        first = asyncio.create_task(
            staff.mutate(rid, sid, change, False if change == "is_active" else "waiter")
        )
        second = None
        try:
            await asyncio.wait_for(ready.wait(), 30)
            second = asyncio.create_task(
                restaurant.update_restaurant(
                    rid, RestaurantUpdate(name="Denied change")
                )
            )
            async with sessions() as observer:
                async with asyncio.timeout(30):
                    while not await observer.scalar(
                        text("SELECT :blocker = ANY(pg_blocking_pids(:waiter))"),
                        {"blocker": blocker, "waiter": waiter},
                    ):
                        await asyncio.sleep(0.05)
            release.set()
            await asyncio.wait_for(first, 60)
            with pytest.raises(HTTPException) as error:
                await asyncio.wait_for(second, 60)
            assert error.value.status_code == expected
        finally:
            release.set()
            tasks = [t for t in (first, second) if t is not None]
            for task in tasks:
                if not task.done():
                    task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
    async with sessions() as db:
        assert (await db.get(Restaurant, rid)).name != "Denied change"


async def test_staff_missing_and_noop_coverage(env):
    async with client(env, env[3]) as owner:
        url = base(env)
        missing = str(uuid4())
        assert (await owner.get(url + "/" + missing)).status_code == 404
        assert (
            await owner.patch(url + "/" + missing, json={"full_name": "Missing"})
        ).status_code == 404
        assert (await owner.get(url + "/invitations/" + missing)).status_code == 404
        assert (
            await owner.post(url + "/invitations/" + missing + "/revoke")
        ).status_code == 404
        issued = await issue(owner, env)
        iid = issued["invitation"]["id"]
        assert (
            await owner.post(url + "/invitations/" + iid + "/revoke")
        ).status_code == 200
        assert (
            await owner.post(url + "/invitations/" + iid + "/resend")
        ).status_code == 409
    async with client(env, env[3]) as owner, client(env, env[5]) as recipient:
        issued = await issue(owner, env)
        response = await accept(recipient, issued["token"])
        assert response.status_code == 200
        sid = response.json()["data"]["id"]
        assert (
            await owner.patch(base(env) + "/" + sid + "/role", json={"role": "waiter"})
        ).status_code == 200
