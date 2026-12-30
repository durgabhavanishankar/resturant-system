"""Live PostgreSQL restaurant integration tests."""

import asyncio
import os
from decimal import Decimal
from uuid import UUID, uuid4

import pytest
import pytest_asyncio
from fastapi import FastAPI, HTTPException
from httpx import ASGITransport, AsyncClient
from sqlalchemy import delete, func, select, text
from sqlalchemy.exc import IntegrityError

from app.api.routes.restaurants import router
from app.core.security import get_current_user
from app.db.models import Restaurant, StaffMember
from app.db.session import SessionLocal, engine
from app.schemas.restaurant import RestaurantCreate, RestaurantUpdate
from app.schemas.restaurant_query import RestaurantListQuery
from app.services.restaurant_service import RestaurantService

pytestmark = pytest.mark.integration

BASE = "/api/v1/restaurants"

DAYS = (
    "monday",
    "tuesday",
    "wednesday",
    "thursday",
    "friday",
    "saturday",
    "sunday",
)


# ============================================================
# DATABASE CONNECTION POOL LIFECYCLE
# ============================================================


@pytest_asyncio.fixture(autouse=True)
async def isolate_database_connection_pool():
    """Prevent pooled connections crossing asyncio event loops."""

    assert engine is not None, "Database engine is not configured."

    await engine.dispose()

    try:
        yield
    finally:
        await engine.dispose()


# ============================================================
# INTEGRATION SAFETY AND TEST ISOLATION
# ============================================================


@pytest_asyncio.fixture
async def live_environment(
    isolate_database_connection_pool,
):
    """Create isolated identities and clean up their records."""

    if os.getenv("RESTAURANT_LIVE_TESTS") != "1":
        pytest.fail(
            "Live restaurant integration tests require "
            "RESTAURANT_LIVE_TESTS=1 and a development database."
        )

    assert SessionLocal is not None, "Database session factory is not configured."

    token = uuid4().hex

    environment = {
        "token": token,
        "owner_a": uuid4(),
        "owner_b": uuid4(),
        "admin": uuid4(),
        "manager": uuid4(),
        "staff": uuid4(),
        "outsider": uuid4(),
        "restaurant_ids": set(),
    }

    identities = [
        environment["owner_a"],
        environment["owner_b"],
        environment["admin"],
        environment["manager"],
        environment["staff"],
        environment["outsider"],
    ]

    async with SessionLocal() as db:
        result = await db.execute(text("SELECT 1"))

        assert result.scalar_one() == 1

    try:
        yield environment

    finally:
        # Discover records belonging exclusively to this test.

        async with SessionLocal() as db:
            owned_ids = (
                (
                    await db.execute(
                        select(StaffMember.restaurant_id).where(
                            StaffMember.user_id.in_(identities),
                            StaffMember.role == "owner",
                        )
                    )
                )
                .scalars()
                .all()
            )

            restaurant_ids = set(owned_ids)

            restaurant_ids.update(environment["restaurant_ids"])

            if restaurant_ids:
                await db.execute(
                    delete(StaffMember).where(
                        StaffMember.restaurant_id.in_(restaurant_ids),
                        StaffMember.user_id.in_(identities),
                    )
                )

                await db.execute(
                    delete(Restaurant).where(Restaurant.id.in_(restaurant_ids))
                )

            await db.commit()

        # Verify cleanup using an independent database session.

        async with SessionLocal() as db:
            remaining_memberships = await db.scalar(
                select(func.count())
                .select_from(StaffMember)
                .where(StaffMember.user_id.in_(identities))
            )

            assert remaining_memberships == 0, (
                "Integration-test memberships were not cleaned up."
            )

            if restaurant_ids:
                remaining_restaurants = await db.scalar(
                    select(func.count())
                    .select_from(Restaurant)
                    .where(Restaurant.id.in_(restaurant_ids))
                )

                assert remaining_restaurants == 0, (
                    "Integration-test restaurants were not cleaned up."
                )


# ============================================================
# TEST APPLICATION AND HTTP CLIENT
# ============================================================


def create_test_app(user_id: UUID) -> FastAPI:
    """Inject identity only into an isolated test application."""

    app = FastAPI()

    app.include_router(router)

    async def authenticated_user():
        return {
            "id": str(user_id),
            "role": "authenticated",
            "email": f"{user_id.hex}@example.test",
        }

    app.dependency_overrides[get_current_user] = authenticated_user

    return app


def client_for(user_id: UUID) -> AsyncClient:
    """Use real HTTP routing and database dependencies."""

    return AsyncClient(
        transport=ASGITransport(app=create_test_app(user_id)),
        base_url="http://integration.test",
        timeout=60.0,
    )


# ============================================================
# TEST DATA HELPERS
# ============================================================


async def create_restaurant(
    environment,
    user_id,
    suffix,
    **fields,
):
    """Create a restaurant through the production REST API."""

    payload = {
        "name": (f"Integration {environment['token']} {suffix}"),
        "owner_name": "Integration Test Owner",
        "city": "Visakhapatnam",
        "state": "Andhra Pradesh",
        **fields,
    }

    async with client_for(user_id) as client:
        response = await client.post(
            BASE,
            json=payload,
        )

    assert response.status_code == 201, response.text

    record = response.json()["data"]

    environment["restaurant_ids"].add(UUID(record["id"]))

    return record


async def add_membership(
    restaurant_id,
    user_id,
    role,
    active=True,
):
    """Create a test membership directly in PostgreSQL."""

    async with SessionLocal() as db:
        membership = StaffMember(
            restaurant_id=UUID(str(restaurant_id)),
            user_id=user_id,
            full_name="Integration Test Member",
            role=role,
            is_active=active,
        )

        db.add(membership)

        await db.commit()


async def set_membership_active(
    restaurant_id,
    user_id,
    active,
):
    """Activate or revoke an existing test membership."""

    async with SessionLocal() as db:
        membership = await db.scalar(
            select(StaffMember).where(
                StaffMember.restaurant_id == UUID(str(restaurant_id)),
                StaffMember.user_id == user_id,
            )
        )

        assert membership is not None

        membership.is_active = active

        await db.commit()


@pytest_asyncio.fixture
async def restaurants(live_environment):
    """Create two restaurants owned by independent identities."""

    env = live_environment

    first = await create_restaurant(
        env,
        env["owner_a"],
        "Alpha",
    )

    second = await create_restaurant(
        env,
        env["owner_b"],
        "Beta",
    )

    return env, first, second


# ============================================================
# TEST 1: ATOMIC ONBOARDING AND COMMITTED PERSISTENCE
# ============================================================


async def test_atomic_onboarding_persistence(
    live_environment,
):
    env = live_environment

    record = await create_restaurant(
        env,
        env["owner_a"],
        "Onboarding",
    )

    restaurant_id = UUID(record["id"])

    async with SessionLocal() as db:
        restaurant = await db.get(
            Restaurant,
            restaurant_id,
        )

        assert restaurant is not None

        assert restaurant.name == record["name"]

        assert restaurant.is_active is True

        memberships = (
            (
                await db.execute(
                    select(StaffMember).where(
                        StaffMember.restaurant_id == restaurant_id
                    )
                )
            )
            .scalars()
            .all()
        )

        assert len(memberships) == 1

        owner = memberships[0]

        assert owner.user_id == env["owner_a"]

        assert owner.role == "owner"

        assert owner.is_active is True

    async with client_for(env["owner_a"]) as client:
        response = await client.get(f"{BASE}/{restaurant_id}/membership")

    assert response.status_code == 200, response.text

    membership = response.json()["data"]

    assert membership["user_id"] == str(env["owner_a"])

    assert membership["restaurant_id"] == str(restaurant_id)

    assert membership["role"] == "owner"


# ============================================================
# TEST 2: CROSS-TENANT ENDPOINT ISOLATION
# ============================================================


async def test_cross_tenant_endpoint_isolation(
    restaurants,
):
    env, first, second = restaurants

    for user_id, own, foreign in (
        (env["owner_a"], first, second),
        (env["owner_b"], second, first),
    ):
        async with client_for(user_id) as client:
            response = await client.get(f"{BASE}/{own['id']}")

            assert response.status_code == 200

            foreign_path = f"{BASE}/{foreign['id']}"

            cases = [
                (
                    "GET",
                    foreign_path,
                    None,
                ),
                (
                    "PATCH",
                    foreign_path,
                    {"name": "Unauthorized Name"},
                ),
                (
                    "GET",
                    f"{foreign_path}/settings",
                    None,
                ),
                (
                    "PATCH",
                    f"{foreign_path}/settings",
                    {"tax_enabled": True},
                ),
                (
                    "PATCH",
                    f"{foreign_path}/status",
                    {"is_active": False},
                ),
                (
                    "GET",
                    f"{foreign_path}/operating-hours",
                    None,
                ),
                (
                    "PATCH",
                    f"{foreign_path}/operating-hours",
                    {"operation": "clear"},
                ),
                (
                    "GET",
                    f"{foreign_path}/membership",
                    None,
                ),
            ]

            for method, path, payload in cases:
                response = await client.request(
                    method,
                    path,
                    json=payload,
                )

                assert response.status_code == 404, (
                    method,
                    path,
                    response.text,
                )

            response = await client.get(
                BASE,
                params={"status": "all"},
            )

            assert response.status_code == 200

            data = response.json()["data"]

            assert data["total"] == 1

            assert [item["id"] for item in data["items"]] == [own["id"]]

    # Verify denied operations did not modify either tenant.

    async with SessionLocal() as db:
        for record in (first, second):
            restaurant = await db.get(
                Restaurant,
                UUID(record["id"]),
            )

            assert restaurant is not None

            assert restaurant.name == record["name"]

            assert restaurant.is_active is True

            assert restaurant.tax_enabled is False

            assert restaurant.operating_hours is None


# ============================================================
# TEST 3: OUTSIDER AND UNKNOWN RESTAURANT ACCESS
# ============================================================


async def test_outsider_and_unknown_restaurant(
    restaurants,
):
    env, first, _ = restaurants

    async with client_for(env["outsider"]) as client:
        response = await client.get(f"{BASE}/{first['id']}")

        assert response.status_code == 404

        response = await client.get(f"{BASE}/{uuid4()}")

        assert response.status_code == 404

        response = await client.get(BASE)

        assert response.status_code == 200

        data = response.json()["data"]

        assert data["total"] == 0

        assert data["total_pages"] == 0

        assert data["items"] == []

        assert data["has_next"] is False

        assert data["has_previous"] is False

        response = await client.get(f"{BASE}/summary")

        assert response.status_code == 200

        summary = response.json()["data"]

        assert summary["total_restaurants"] == 0

        assert summary["active_restaurants"] == 0

        assert summary["inactive_restaurants"] == 0


# ============================================================
# TEST 4: ROLE-BASED PERMISSIONS
# ============================================================


async def test_role_permissions(
    restaurants,
):
    env, first, _ = restaurants

    restaurant_id = first["id"]

    path = f"{BASE}/{restaurant_id}"

    for role in (
        "admin",
        "manager",
        "staff",
    ):
        await add_membership(
            restaurant_id,
            env[role],
            role,
        )

    # Administrator permissions.

    async with client_for(env["admin"]) as client:
        response = await client.patch(
            path,
            json={"description": "Admin update"},
        )

        assert response.status_code == 200

        response = await client.patch(
            f"{path}/settings",
            json={"tax_enabled": True},
        )

        assert response.status_code == 200

        response = await client.patch(
            f"{path}/status",
            json={"is_active": False},
        )

        assert response.status_code == 403

    # Manager permissions.

    async with client_for(env["manager"]) as client:
        response = await client.get(path)

        assert response.status_code == 200

        response = await client.patch(
            path,
            json={"description": "Denied update"},
        )

        assert response.status_code == 403

        response = await client.patch(
            f"{path}/operating-hours",
            json={"operation": "clear"},
        )

        assert response.status_code == 200

    # General staff permissions.

    async with client_for(env["staff"]) as client:
        response = await client.get(path)

        assert response.status_code == 200

        response = await client.patch(
            path,
            json={"description": "Denied update"},
        )

        assert response.status_code == 403

        response = await client.get(f"{path}/settings")

        assert response.status_code == 403

    # Verify committed state.

    async with SessionLocal() as db:
        restaurant = await db.get(
            Restaurant,
            UUID(restaurant_id),
        )

        assert restaurant is not None

        assert restaurant.description == "Admin update"

        assert restaurant.tax_enabled is True

        assert restaurant.is_active is True


# ============================================================
# TEST 5: MEMBERSHIP REVOCATION
# ============================================================


async def test_membership_revocation(
    restaurants,
):
    env, first, _ = restaurants

    restaurant_id = first["id"]

    await add_membership(
        restaurant_id,
        env["admin"],
        "admin",
    )

    async with client_for(env["admin"]) as client:
        response = await client.get(f"{BASE}/{restaurant_id}")

        assert response.status_code == 200

        await set_membership_active(
            restaurant_id,
            env["admin"],
            False,
        )

        response = await client.get(f"{BASE}/{restaurant_id}")

        assert response.status_code == 404

        response = await client.patch(
            f"{BASE}/{restaurant_id}",
            json={"description": "Revoked member"},
        )

        assert response.status_code == 404

        response = await client.get(
            BASE,
            params={"status": "all"},
        )

        assert response.status_code == 200

        assert response.json()["data"]["total"] == 0

        response = await client.get(f"{BASE}/summary")

        assert response.status_code == 200

        assert response.json()["data"]["total_restaurants"] == 0


# ============================================================
# TEST 6: PAGINATION, SEARCH AND DASHBOARD SUMMARY
# ============================================================


async def test_pagination_search_and_summary(
    live_environment,
):
    env = live_environment

    records = []

    for suffix in (
        "Alpha",
        "Bravo",
        "Charlie",
        "Delta",
        "Echo",
    ):
        records.append(
            await create_restaurant(
                env,
                env["owner_a"],
                suffix,
            )
        )

    await create_restaurant(
        env,
        env["owner_b"],
        "Foreign",
    )

    async with client_for(env["owner_a"]) as client:
        response = await client.patch(
            f"{BASE}/{records[-1]['id']}/status",
            json={"is_active": False},
        )

        assert response.status_code == 200

        collected = []

        # Verify all three pages.

        for page in (1, 2, 3):
            response = await client.get(
                BASE,
                params={
                    "page": page,
                    "limit": 2,
                    "status": "all",
                },
            )

            assert response.status_code == 200

            data = response.json()["data"]

            assert data["total"] == 5

            assert data["total_pages"] == 3

            assert data["page"] == page

            assert data["has_next"] is (page < 3)

            assert data["has_previous"] is (page > 1)

            collected.extend(item["id"] for item in data["items"])

        assert collected == [record["id"] for record in records]

        assert len(set(collected)) == 5

        # Verify out-of-range page.

        response = await client.get(
            BASE,
            params={
                "page": 4,
                "limit": 2,
                "status": "all",
            },
        )

        assert response.status_code == 200

        data = response.json()["data"]

        assert data["total"] == 5

        assert data["items"] == []

        assert data["has_next"] is False

        # Verify status filtering.

        for status_filter, expected in (
            ("active", 4),
            ("inactive", 1),
            ("all", 5),
        ):
            response = await client.get(
                BASE,
                params={"status": status_filter},
            )

            assert response.status_code == 200

            assert response.json()["data"]["total"] == expected

        # Verify search and tenant isolation.

        for search, expected in (
            ("aLpHa", 1),
            ("VISAKHAPATNAM", 5),
            ("Andhra Pradesh", 5),
            ("Foreign", 0),
            ("not-existing-restaurant", 0),
        ):
            response = await client.get(
                BASE,
                params={
                    "status": "all",
                    "search": search,
                },
            )

            assert response.status_code == 200

            assert response.json()["data"]["total"] == expected

        # Verify summary counts.

        response = await client.get(f"{BASE}/summary")

        assert response.status_code == 200

        summary = response.json()["data"]

        assert summary["total_restaurants"] == 5

        assert summary["active_restaurants"] == 4

        assert summary["inactive_restaurants"] == 1


# ============================================================
# TEST 7: LITERAL SEARCH WILDCARD ESCAPING
# ============================================================


async def test_literal_search_wildcards(
    live_environment,
):
    env = live_environment

    literal = await create_restaurant(
        env,
        env["owner_a"],
        "Cafe 100%_Special",
    )

    await create_restaurant(
        env,
        env["owner_a"],
        "Cafe 100ABSpecial",
    )

    async with client_for(env["owner_a"]) as client:
        for search in (
            "%",
            "_",
            "%_",
        ):
            response = await client.get(
                BASE,
                params={
                    "search": search,
                    "status": "all",
                },
            )

            assert response.status_code == 200

            data = response.json()["data"]

            assert data["total"] == 1

            assert data["items"][0]["id"] == (literal["id"])


# ============================================================
# TEST 8: PROFILE, SETTINGS AND STATUS PERSISTENCE
# ============================================================


async def test_profile_settings_and_status_persistence(
    restaurants,
):
    env, first, _ = restaurants

    path = f"{BASE}/{first['id']}"

    async with client_for(env["owner_a"]) as client:
        # Update restaurant profile.

        response = await client.patch(
            path,
            json={
                "name": "Updated Integration Restaurant",
                "description": "Updated profile",
                "city": "Hyderabad",
                "state": "Telangana",
            },
        )

        assert response.status_code == 200, response.text

        data = response.json()["data"]

        assert data["name"] == ("Updated Integration Restaurant")

        assert data["slug"] == first["slug"]

        # Update settings.

        response = await client.patch(
            f"{path}/settings",
            json={
                "tax_enabled": True,
                "tax_rate": "5.00",
                "currency": "INR",
                "timezone": "Asia/Kolkata",
            },
        )

        assert response.status_code == 200, response.text

        response = await client.get(f"{path}/settings")

        assert response.status_code == 200

        settings = response.json()["data"]

        assert settings["tax_enabled"] is True

        assert Decimal(str(settings["tax_rate"])) == Decimal("5.00")

        # Deactivate restaurant.

        response = await client.patch(
            f"{path}/status",
            json={"is_active": False},
        )

        assert response.status_code == 200

        assert response.json()["data"]["is_active"] is False

        # Verify default active listing.

        response = await client.get(BASE)

        assert response.status_code == 200

        assert response.json()["data"]["total"] == 0

        # Verify inactive listing.

        response = await client.get(
            BASE,
            params={"status": "inactive"},
        )

        assert response.status_code == 200

        assert response.json()["data"]["total"] == 1

        # Reactivate restaurant.

        response = await client.patch(
            f"{path}/status",
            json={"is_active": True},
        )

        assert response.status_code == 200

    # Verify all changes in an independent database session.

    async with SessionLocal() as db:
        restaurant = await db.get(
            Restaurant,
            UUID(first["id"]),
        )

        assert restaurant is not None

        assert restaurant.name == ("Updated Integration Restaurant")

        assert restaurant.description == "Updated profile"

        assert restaurant.city == "Hyderabad"

        assert restaurant.state == "Telangana"

        assert restaurant.tax_enabled is True

        assert restaurant.tax_rate == Decimal("5.00")

        assert restaurant.is_active is True

        assert restaurant.slug == first["slug"]


# ============================================================
# TEST 9: OPERATING HOURS LIFECYCLE
# ============================================================


async def test_operating_hours_lifecycle(
    restaurants,
):
    env, first, _ = restaurants

    path = f"{BASE}/{first['id']}/operating-hours"

    schedule = {
        day: {
            "is_closed": True,
            "intervals": [],
        }
        for day in DAYS
    }

    schedule["monday"] = {
        "is_closed": False,
        "intervals": [
            {
                "opens_at": "09:00",
                "closes_at": "18:00",
                "closes_next_day": False,
            }
        ],
    }

    async with client_for(env["owner_a"]) as client:
        # Initially unconfigured.

        response = await client.get(path)

        assert response.status_code == 200

        assert response.json()["data"]["operating_hours"] is None

        # Replace complete weekly schedule.
        # Correct API field: operating_hours.

        response = await client.patch(
            path,
            json={
                "operation": "replace",
                "operating_hours": schedule,
            },
        )

        assert response.status_code == 200, response.text

        # Retrieve persisted schedule.

        response = await client.get(path)

        assert response.status_code == 200

        hours = response.json()["data"]["operating_hours"]

        assert hours["monday"]["intervals"][0]["opens_at"] == "09:00"

        assert hours["monday"]["intervals"][0]["closes_at"] == "18:00"

        # Patch only Tuesday.
        # Correct API field: operating_hours.

        response = await client.patch(
            path,
            json={
                "operation": "patch",
                "operating_hours": {
                    "tuesday": {
                        "is_closed": False,
                        "intervals": [
                            {
                                "opens_at": "10:00",
                                "closes_at": "20:00",
                                "closes_next_day": False,
                            }
                        ],
                    }
                },
            },
        )

        assert response.status_code == 200, response.text

        hours = response.json()["data"]["operating_hours"]

        assert hours["monday"]["is_closed"] is False

        assert hours["tuesday"]["is_closed"] is False

        assert hours["wednesday"]["is_closed"] is True

    # Verify the patched schedule directly in PostgreSQL.

    async with SessionLocal() as db:
        restaurant = await db.get(
            Restaurant,
            UUID(first["id"]),
        )

        assert restaurant is not None

        assert restaurant.operating_hours is not None

        assert (
            restaurant.operating_hours["tuesday"]["intervals"][0]["opens_at"] == "10:00"
        )

    async with client_for(env["owner_a"]) as client:
        # Clear operating hours.
        # The operating_hours field must be omitted.

        response = await client.patch(
            path,
            json={"operation": "clear"},
        )

        assert response.status_code == 200, response.text

        assert response.json()["data"]["operating_hours"] is None

        # Patching an unconfigured schedule must fail.
        # Correct API field: operating_hours.

        response = await client.patch(
            path,
            json={
                "operation": "patch",
                "operating_hours": {
                    "monday": {
                        "is_closed": True,
                        "intervals": [],
                    }
                },
            },
        )

        assert response.status_code == 422, response.text

    # Verify failed patch did not modify database state.

    async with SessionLocal() as db:
        restaurant = await db.get(
            Restaurant,
            UUID(first["id"]),
        )

        assert restaurant is not None

        assert restaurant.operating_hours is None


# ============================================================
# TEST 10: POSTGRESQL CONSTRAINT ROLLBACK
# ============================================================


async def test_database_constraint_rollback(
    restaurants,
):
    env, first, _ = restaurants

    restaurant_id = UUID(first["id"])

    async with SessionLocal() as db:
        restaurant = await db.get(
            Restaurant,
            restaurant_id,
        )

        assert restaurant is not None

        original_name = restaurant.name

        restaurant.name = "Uncommitted Name"

        # First statement succeeds inside the transaction.

        await db.flush()

        # Duplicate membership must violate the unique constraint.

        duplicate = StaffMember(
            restaurant_id=restaurant_id,
            user_id=env["owner_a"],
            full_name="Duplicate Owner",
            role="owner",
            is_active=True,
        )

        db.add(duplicate)

        with pytest.raises(IntegrityError):
            await db.flush()

        await db.rollback()

        # Verify session recovery after rollback.

        assert await db.scalar(text("SELECT 1")) == 1

    # Verify the original data was preserved.

    async with SessionLocal() as db:
        restaurant = await db.get(
            Restaurant,
            restaurant_id,
        )

        assert restaurant is not None

        assert restaurant.name == original_name

        count = await db.scalar(
            select(func.count())
            .select_from(StaffMember)
            .where(
                StaffMember.restaurant_id == restaurant_id,
                StaffMember.user_id == env["owner_a"],
            )
        )

        assert count == 1


# ============================================================
# TEST 11: ATOMIC ONBOARDING FAILURE ROLLBACK
# ============================================================


async def test_onboarding_failure_rolls_back(
    live_environment,
    monkeypatch,
):
    env = live_environment

    restaurant_id = uuid4()

    env["restaurant_ids"].add(restaurant_id)

    name = f"Integration {env['token']} Rollback"

    async with SessionLocal() as db:
        service = RestaurantService(
            db=db,
            user_id=env["owner_a"],
        )

        original_create = service.repository.create_with_owner

        async def create_with_constraint_failure(
            *,
            restaurant,
            user_id,
            full_name,
        ):
            restaurant.id = restaurant_id

            result = await original_create(
                restaurant=restaurant,
                user_id=user_id,
                full_name=full_name,
            )

            # Trigger an actual PostgreSQL unique constraint.

            db.add(
                StaffMember(
                    restaurant_id=restaurant_id,
                    user_id=user_id,
                    full_name="Duplicate Membership",
                    role="owner",
                    is_active=True,
                )
            )

            await db.flush()

            return result

        monkeypatch.setattr(
            service.repository,
            "create_with_owner",
            create_with_constraint_failure,
        )

        with pytest.raises(HTTPException) as error:
            await service.create_restaurant(
                data=RestaurantCreate(name=name),
                owner_name="Integration Owner",
            )

        assert error.value.status_code == 409

        assert await db.scalar(text("SELECT 1")) == 1

    # Verify that no partial onboarding records remain.

    async with SessionLocal() as db:
        assert (
            await db.get(
                Restaurant,
                restaurant_id,
            )
            is None
        )

        count = await db.scalar(
            select(func.count())
            .select_from(StaffMember)
            .where(StaffMember.restaurant_id == restaurant_id)
        )

        assert count == 0


# ============================================================
# TEST 12: CONCURRENT PROFILE UPDATES
# ============================================================


async def test_concurrent_profile_updates(
    restaurants,
):
    env, first, _ = restaurants

    restaurant_id = UUID(first["id"])

    async def update_profile(changes):
        async with SessionLocal() as db:
            service = RestaurantService(
                db=db,
                user_id=env["owner_a"],
            )

            return await service.update_restaurant(
                restaurant_id,
                RestaurantUpdate(**changes),
            )

    await asyncio.wait_for(
        asyncio.gather(
            update_profile({"description": "Concurrent description"}),
            update_profile({"city": "Concurrent City"}),
        ),
        timeout=60,
    )

    # Verify neither concurrent update was lost.

    async with SessionLocal() as db:
        restaurant = await db.get(
            Restaurant,
            restaurant_id,
        )

        assert restaurant is not None

        assert restaurant.description == ("Concurrent description")

        assert restaurant.city == "Concurrent City"


# ============================================================
# TEST 13: CONCURRENT MEMBERSHIP REVOCATION
# ============================================================


async def test_concurrent_revocation_blocks_write(
    restaurants,
    monkeypatch,
):
    env, first, _ = restaurants

    restaurant_id = UUID(first["id"])

    await add_membership(
        restaurant_id,
        env["admin"],
        "admin",
    )

    membership_lookup_started = asyncio.Event()

    async with SessionLocal() as revocation_db:
        membership = await revocation_db.scalar(
            select(StaffMember)
            .where(
                StaffMember.restaurant_id == restaurant_id,
                StaffMember.user_id == env["admin"],
            )
            .with_for_update()
        )

        assert membership is not None

        membership.is_active = False

        # Keep the membership row locked until commit.

        await revocation_db.flush()

        async def attempted_write():
            async with SessionLocal() as db:
                service = RestaurantService(
                    db=db,
                    user_id=env["admin"],
                )

                original_lookup = service.repository.get_membership

                async def observed_lookup(**kwargs):
                    assert kwargs["lock"] is True

                    membership_lookup_started.set()

                    return await original_lookup(**kwargs)

                monkeypatch.setattr(
                    service.repository,
                    "get_membership",
                    observed_lookup,
                )

                return await service.update_restaurant(
                    restaurant_id,
                    RestaurantUpdate(description="Revoked write"),
                )

        task = asyncio.create_task(attempted_write())

        try:
            await asyncio.wait_for(
                membership_lookup_started.wait(),
                timeout=30,
            )

            await revocation_db.commit()

            with pytest.raises(HTTPException) as error:
                await asyncio.wait_for(
                    task,
                    timeout=60,
                )

            assert error.value.status_code == 404

        finally:
            await revocation_db.rollback()

            if not task.done():
                task.cancel()

            await asyncio.gather(
                task,
                return_exceptions=True,
            )

    # Verify the revoked member did not modify the restaurant.

    async with SessionLocal() as db:
        restaurant = await db.get(
            Restaurant,
            restaurant_id,
        )

        assert restaurant is not None

        assert restaurant.description is None


# ============================================================
# TEST 14: DIRECT SERVICE PAGINATION
# ============================================================


async def test_service_pagination_live(
    live_environment,
):
    env = live_environment

    await create_restaurant(
        env,
        env["owner_a"],
        "Service A",
    )

    await create_restaurant(
        env,
        env["owner_a"],
        "Service B",
    )

    async with SessionLocal() as db:
        service = RestaurantService(
            db=db,
            user_id=env["owner_a"],
        )

        first = await service.list_restaurants(
            RestaurantListQuery(
                page=1,
                limit=1,
                status="all",
            )
        )

        second = await service.list_restaurants(
            RestaurantListQuery(
                page=2,
                limit=1,
                status="all",
            )
        )

        empty = await service.list_restaurants(
            RestaurantListQuery(
                page=3,
                limit=1,
                status="all",
            )
        )

        assert first.total == 2

        assert second.total == 2

        assert empty.total == 2

        assert len(first.items) == 1

        assert len(second.items) == 1

        assert first.items[0].id != second.items[0].id

        assert first.has_next is True

        assert second.has_next is False

        assert empty.items == ()
