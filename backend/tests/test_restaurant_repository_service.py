"""Restaurant repository and service regression tests."""

from datetime import UTC, datetime
from decimal import Decimal
from unittest.mock import AsyncMock, MagicMock
from uuid import UUID

import pytest
from fastapi import HTTPException
from sqlalchemy.dialects import postgresql
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from app.db.models import Restaurant, StaffMember
from app.repositories.restaurant_repository import (
    RestaurantRepository,
    escape_search,
)
from app.schemas.operating_hours import OperatingHoursUpdate
from app.schemas.restaurant import (
    RestaurantCreate,
    RestaurantUpdate,
)
from app.schemas.restaurant_query import RestaurantListQuery
from app.schemas.restaurant_settings import (
    RestaurantSettingsUpdate,
    RestaurantStatusUpdate,
)
from app.services.restaurant_service import (
    PROFILE_FIELDS,
    RestaurantService,
    apply_allowed_fields,
    generate_restaurant_slug,
    validate_owner_name,
)

pytestmark = pytest.mark.unit

USER_A = UUID(int=1)
USER_B = UUID(int=2)
RESTAURANT_A = UUID(int=101)
RESTAURANT_B = UUID(int=102)

NOW = datetime(2026, 1, 1, tzinfo=UTC)


def make_restaurant():
    return Restaurant(
        id=RESTAURANT_A,
        name="Test Restaurant",
        slug="test-restaurant",
        description=None,
        email=None,
        phone=None,
        address_line_1=None,
        address_line_2=None,
        city="Visakhapatnam",
        state="Andhra Pradesh",
        postal_code=None,
        country="IN",
        currency="INR",
        timezone="Asia/Kolkata",
        gstin=None,
        logo_url=None,
        tax_enabled=False,
        tax_rate=Decimal("0.00"),
        operating_hours=None,
        is_active=True,
        created_at=NOW,
        updated_at=NOW,
    )


def make_membership(role="owner"):
    return StaffMember(
        id=UUID(int=201),
        restaurant_id=RESTAURANT_A,
        user_id=USER_A,
        full_name="Test Owner",
        role=role,
        is_active=True,
        created_at=NOW,
        updated_at=NOW,
    )


def make_database():
    """Create an asynchronous session with synchronous results."""

    db = MagicMock()

    result = MagicMock()

    db.execute = AsyncMock(return_value=result)
    db.flush = AsyncMock()
    db.refresh = AsyncMock()
    db.commit = AsyncMock()
    db.rollback = AsyncMock()

    return db


def compile_query(db):
    statement = db.execute.await_args.args[0]

    compiled = statement.compile(dialect=postgresql.dialect())

    return str(compiled), compiled.params


@pytest.fixture
def service():
    db = make_database()

    service = RestaurantService(
        db=db,
        user_id=USER_A,
    )

    service.repository = AsyncMock(spec=RestaurantRepository)

    restaurant = make_restaurant()

    service.repository.get_restaurant.return_value = restaurant

    service.repository.get_membership.return_value = make_membership()

    service.repository.save.return_value = restaurant

    service.repository.create_with_owner.return_value = restaurant

    service.repository.list_restaurants.return_value = (
        [restaurant],
        1,
    )

    service.repository.get_summary.return_value = (1, 0)

    return service


# ============================================================
# Business utility tests
# ============================================================


@pytest.mark.parametrize(
    "name",
    [
        "Test Restaurant",
        "Café Restaurant",
        "తెలుగు రెస్టారెంట్",
        "Restaurant & Bar",
        "A" * 200,
        "---",
    ],
)
def test_slug_generation(name):
    import re

    slug = generate_restaurant_slug(name)

    assert len(slug) <= 120

    assert re.fullmatch(
        r"[a-z0-9]+(-[a-z0-9]+)*",
        slug,
    )

    assert slug != generate_restaurant_slug(name)


@pytest.mark.parametrize(
    "value,expected",
    [
        ("Owner", "Owner"),
        ("  Owner  ", "Owner"),
        ("A", "A"),
        ("A" * 150, "A" * 150),
        ("తెలుగు", "తెలుగు"),
    ],
)
def test_valid_owner_names(value, expected):
    assert validate_owner_name(value) == expected


@pytest.mark.parametrize(
    "value",
    [
        None,
        True,
        1,
        "",
        "   ",
        "A" * 151,
        "John\nDoe",
        "John\x00Doe",
        "John\x7fDoe",
    ],
)
def test_invalid_owner_names(value):
    with pytest.raises(HTTPException) as error:
        validate_owner_name(value)

    assert error.value.status_code == 422


@pytest.mark.parametrize(
    "value,expected",
    [
        ("restaurant", "restaurant"),
        ("100%", "100\\%"),
        ("a_b", "a\\_b"),
        ("a\\b", "a\\\\b"),
        ("%_\\", "\\%\\_\\\\"),
    ],
)
def test_escape_search(value, expected):
    assert escape_search(value) == expected


def test_allowed_field_updates():
    restaurant = make_restaurant()

    apply_allowed_fields(
        restaurant,
        {"name": "Updated Restaurant"},
        PROFILE_FIELDS,
    )

    assert restaurant.name == "Updated Restaurant"


@pytest.mark.parametrize(
    "field",
    [
        "id",
        "slug",
        "owner_id",
        "user_id",
        "restaurant_id",
        "is_active",
        "tax_enabled",
        "created_at",
        "updated_at",
    ],
)
def test_protected_field_updates(field):
    restaurant = make_restaurant()

    with pytest.raises(HTTPException) as error:
        apply_allowed_fields(
            restaurant,
            {field: "invalid"},
            PROFILE_FIELDS,
        )

    assert error.value.status_code == 422


# ============================================================
# Repository tests
# ============================================================


class TestRestaurantRepository:
    async def test_create_restaurant_and_owner(self):
        db = make_database()

        repository = RestaurantRepository(db)

        restaurant = make_restaurant()

        result = await repository.create_with_owner(
            restaurant=restaurant,
            user_id=USER_A,
            full_name="Test Owner",
        )

        assert result is restaurant
        assert db.add.call_count == 2

        membership = db.add.call_args_list[1].args[0]

        assert isinstance(membership, StaffMember)
        assert membership.restaurant_id == restaurant.id
        assert membership.user_id == USER_A
        assert membership.role == "owner"
        assert membership.is_active is True

        assert db.flush.await_count == 2

        db.commit.assert_not_awaited()

    @pytest.mark.parametrize("lock", [True, False])
    async def test_membership_scope(self, lock):
        db = make_database()

        membership = make_membership()

        db.execute.return_value.scalar_one_or_none.return_value = membership

        repository = RestaurantRepository(db)

        result = await repository.get_membership(
            restaurant_id=RESTAURANT_A,
            user_id=USER_A,
            lock=lock,
        )

        assert result is membership

        sql, params = compile_query(db)

        assert "staff_members.restaurant_id =" in sql
        assert "staff_members.user_id =" in sql
        assert "staff_members.is_active IS true" in sql

        assert USER_A in params.values()
        assert RESTAURANT_A in params.values()
        assert USER_B not in params.values()

        assert ("FOR UPDATE" in sql) is lock

    @pytest.mark.parametrize("lock", [True, False])
    async def test_restaurant_scope(self, lock):
        db = make_database()

        restaurant = make_restaurant()

        db.execute.return_value.scalar_one_or_none.return_value = restaurant

        repository = RestaurantRepository(db)

        result = await repository.get_restaurant(
            restaurant_id=RESTAURANT_A,
            user_id=USER_A,
            lock=lock,
        )

        assert result is restaurant

        sql, params = compile_query(db)

        assert "staff_members.user_id =" in sql
        assert "staff_members.is_active IS true" in sql

        assert USER_A in params.values()
        assert RESTAURANT_A in params.values()

        assert ("FOR UPDATE" in sql) is lock

    @pytest.mark.parametrize(
        "status",
        ["active", "inactive", "all"],
    )
    @pytest.mark.parametrize(
        "search",
        [None, "Café", "100%_"],
    )
    async def test_list_query(self, status, search):
        db = make_database()

        restaurant = make_restaurant()

        db.execute.return_value.all.return_value = [(1, restaurant)]

        repository = RestaurantRepository(db)

        query = RestaurantListQuery(
            page=1,
            limit=20,
            status=status,
            search=search,
        )

        records, total = await repository.list_restaurants(
            user_id=USER_A,
            query=query,
        )

        assert records == [restaurant]
        assert total == 1

        sql, params = compile_query(db)

        assert "staff_members.user_id =" in sql
        assert "staff_members.is_active IS true" in sql
        assert "count(" in sql.lower()
        assert "ORDER BY" in sql
        assert USER_A in params.values()

        if status == "active":
            assert "restaurants.is_active IS true" in sql

        elif status == "inactive":
            assert "restaurants.is_active IS false" in sql

        else:
            assert "restaurants.is_active IS true" not in sql
            assert "restaurants.is_active IS false" not in sql

        if search is not None:
            assert "ILIKE" in sql

            assert f"%{escape_search(search)}%" in params.values()

        db.execute.assert_awaited_once()

    @pytest.mark.parametrize("total", [0, 100])
    async def test_empty_page(self, total):
        db = make_database()

        db.execute.return_value.all.return_value = [(total, None)]

        repository = RestaurantRepository(db)

        records, count = await repository.list_restaurants(
            user_id=USER_A,
            query=RestaurantListQuery(
                page=100,
                limit=20,
            ),
        )

        assert records == []
        assert count == total

    async def test_summary_query(self):
        db = make_database()

        db.execute.return_value.one.return_value = (9, 3)

        repository = RestaurantRepository(db)

        result = await repository.get_summary(user_id=USER_A)

        assert result == (9, 3)

        sql, params = compile_query(db)

        assert "staff_members.user_id =" in sql
        assert "staff_members.is_active IS true" in sql

        assert USER_A in params.values()

    async def test_save_does_not_commit(self):
        db = make_database()

        repository = RestaurantRepository(db)

        restaurant = make_restaurant()

        assert await repository.save(restaurant) is restaurant

        db.flush.assert_awaited_once()
        db.refresh.assert_awaited_once_with(restaurant)
        db.commit.assert_not_awaited()


# ============================================================
# Service authorization and transactions
# ============================================================


class TestRestaurantService:
    def test_invalid_identity(self):
        with pytest.raises(HTTPException) as error:
            RestaurantService(
                db=make_database(),
                user_id="invalid",
            )

        assert error.value.status_code == 401

    async def test_create_restaurant(self, service):
        response = await service.create_restaurant(
            data=RestaurantCreate(name="Test Restaurant"),
            owner_name="Test Owner",
        )

        assert response.id == RESTAURANT_A

        arguments = service.repository.create_with_owner.await_args.kwargs

        assert arguments["user_id"] == USER_A
        assert arguments["full_name"] == "Test Owner"

        service.db.commit.assert_awaited_once()
        service.db.rollback.assert_not_awaited()

    async def test_list_restaurants(self, service):
        response = await service.list_restaurants(RestaurantListQuery())

        assert response.total == 1
        assert response.items[0].id == RESTAURANT_A

        service.db.rollback.assert_awaited_once()
        service.db.commit.assert_not_awaited()

    async def test_get_restaurant(self, service):
        response = await service.get_restaurant(RESTAURANT_A)

        assert response.id == RESTAURANT_A

        service.repository.get_membership.assert_awaited_once_with(
            restaurant_id=RESTAURANT_A,
            user_id=USER_A,
            lock=False,
        )

    async def test_cross_tenant_access(self, service):
        service.repository.get_membership.return_value = None

        with pytest.raises(HTTPException) as error:
            await service.get_restaurant(RESTAURANT_B)

        assert error.value.status_code == 404

        service.repository.get_restaurant.assert_not_awaited()
        service.db.rollback.assert_awaited_once()

    async def test_invalid_stored_role(self, service):
        service.repository.get_membership.return_value = make_membership("superadmin")

        with pytest.raises(HTTPException) as error:
            await service.get_restaurant(RESTAURANT_A)

        assert error.value.status_code == 403

    async def test_missing_restaurant(self, service):
        service.repository.get_restaurant.return_value = None

        with pytest.raises(HTTPException) as error:
            await service.get_restaurant(RESTAURANT_A)

        assert error.value.status_code == 404

    @pytest.mark.parametrize("role", ["owner", "admin"])
    async def test_profile_update(self, service, role):
        service.repository.get_membership.return_value = make_membership(role)

        response = await service.update_restaurant(
            RESTAURANT_A,
            RestaurantUpdate(name="Updated Restaurant"),
        )

        assert response.name == "Updated Restaurant"

        service.repository.get_membership.assert_awaited_once_with(
            restaurant_id=RESTAURANT_A,
            user_id=USER_A,
            lock=True,
        )

        service.db.commit.assert_awaited_once()

    @pytest.mark.parametrize(
        "role",
        ["manager", "waiter", "kitchen", "cashier", "staff"],
    )
    async def test_profile_update_denied(
        self,
        service,
        role,
    ):
        service.repository.get_membership.return_value = make_membership(role)

        with pytest.raises(HTTPException) as error:
            await service.update_restaurant(
                RESTAURANT_A,
                RestaurantUpdate(name="Unauthorized Update"),
            )

        assert error.value.status_code == 403

        service.repository.save.assert_not_awaited()
        service.db.commit.assert_not_awaited()

    async def test_get_settings(self, service):
        response = await service.get_settings(RESTAURANT_A)

        assert response.currency == "INR"
        assert response.tax_enabled is False

    async def test_update_settings(self, service):
        response = await service.update_settings(
            RESTAURANT_A,
            RestaurantSettingsUpdate(
                tax_enabled=True,
                tax_rate=Decimal("5.00"),
            ),
        )

        assert response.tax_enabled is True
        assert response.tax_rate == Decimal("5.00")

        service.db.commit.assert_awaited_once()

    async def test_settings_access_denied(self, service):
        service.repository.get_membership.return_value = make_membership("staff")

        with pytest.raises(HTTPException) as error:
            await service.get_settings(RESTAURANT_A)

        assert error.value.status_code == 403

    @pytest.mark.parametrize("active", [True, False])
    async def test_owner_status_update(
        self,
        service,
        active,
    ):
        response = await service.update_status(
            RESTAURANT_A,
            RestaurantStatusUpdate(is_active=active),
        )

        assert response.is_active is active

        service.db.commit.assert_awaited_once()

    async def test_admin_cannot_change_status(
        self,
        service,
    ):
        service.repository.get_membership.return_value = make_membership("admin")

        with pytest.raises(HTTPException) as error:
            await service.update_status(
                RESTAURANT_A,
                RestaurantStatusUpdate(is_active=False),
            )

        assert error.value.status_code == 403

    async def test_get_operating_hours(self, service):
        response = await service.get_operating_hours(RESTAURANT_A)

        assert response.operating_hours is None

    async def test_replace_operating_hours(self, service):
        schedule = {
            day: {
                "is_closed": True,
                "intervals": [],
            }
            for day in (
                "monday",
                "tuesday",
                "wednesday",
                "thursday",
                "friday",
                "saturday",
                "sunday",
            )
        }

        response = await service.update_operating_hours(
            RESTAURANT_A,
            OperatingHoursUpdate.model_validate(
                {
                    "operation": "replace",
                    "operating_hours": schedule,
                }
            ),
        )

        assert response.operating_hours is not None

        service.db.commit.assert_awaited_once()

    async def test_clear_operating_hours(self, service):
        response = await service.update_operating_hours(
            RESTAURANT_A,
            OperatingHoursUpdate(operation="clear"),
        )

        assert response.operating_hours is None

        service.db.commit.assert_awaited_once()

    async def test_patch_unconfigured_hours(self, service):
        data = OperatingHoursUpdate.model_validate(
            {
                "operation": "patch",
                "operating_hours": {
                    "monday": {
                        "is_closed": True,
                        "intervals": [],
                    }
                },
            }
        )

        with pytest.raises(HTTPException) as error:
            await service.update_operating_hours(
                RESTAURANT_A,
                data,
            )

        assert error.value.status_code == 422

        service.db.rollback.assert_awaited_once()

    async def test_get_membership(self, service):
        response = await service.get_membership(RESTAURANT_A)

        assert response.user_id == USER_A
        assert response.restaurant_id == RESTAURANT_A
        assert response.role.value == "owner"

    async def test_get_summary(self, service):
        response = await service.get_summary()

        assert response.total_restaurants == 1
        assert response.active_restaurants == 1
        assert response.inactive_restaurants == 0

        service.repository.get_summary.assert_awaited_once_with(user_id=USER_A)

    async def test_database_failure(self, service):
        service.repository.get_membership.side_effect = SQLAlchemyError(
            "Private database error"
        )

        with pytest.raises(HTTPException) as error:
            await service.get_restaurant(RESTAURANT_A)

        assert error.value.status_code == 503

        assert "Private database" not in error.value.detail

        service.db.rollback.assert_awaited_once()

    async def test_integrity_conflict(self, service):
        service.repository.create_with_owner.side_effect = IntegrityError(
            "INSERT",
            {},
            Exception("Private constraint error"),
        )

        with pytest.raises(HTTPException) as error:
            await service.create_restaurant(
                data=RestaurantCreate(name="Test Restaurant"),
                owner_name="Test Owner",
            )

        assert error.value.status_code == 409

        service.db.rollback.assert_awaited_once()
        service.db.commit.assert_not_awaited()

    async def test_commit_failure(self, service):
        service.db.commit.side_effect = SQLAlchemyError("Commit failed")

        with pytest.raises(HTTPException) as error:
            await service.update_status(
                RESTAURANT_A,
                RestaurantStatusUpdate(is_active=False),
            )

        assert error.value.status_code == 503

        service.db.rollback.assert_awaited_once()

    async def test_unexpected_failure_rolls_back(
        self,
        service,
    ):
        service.repository.get_membership.side_effect = RuntimeError(
            "Unexpected failure"
        )

        with pytest.raises(RuntimeError):
            await service.get_restaurant(RESTAURANT_A)

        service.db.rollback.assert_awaited_once()
