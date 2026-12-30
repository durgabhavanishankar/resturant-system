"""Permanent restaurant membership and summary schema tests."""

import json
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from types import SimpleNamespace
from uuid import UUID

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.db.models import StaffMember, StaffRole
from app.schemas.restaurant_membership import (
    RestaurantMembershipResponse,
)
from app.schemas.restaurant_summary import (
    RestaurantSummaryResponse,
)

pytestmark = pytest.mark.unit

MEMBERSHIP_FIELDS = {
    "id",
    "restaurant_id",
    "user_id",
    "role",
    "full_name",
    "is_active",
    "created_at",
    "updated_at",
}

SUMMARY_FIELDS = {
    "total_restaurants",
    "active_restaurants",
    "inactive_restaurants",
}


@pytest.fixture
def membership_payload():
    """Return a fresh valid membership payload."""

    created_at = datetime(2026, 1, 1, 10, 30, tzinfo=UTC)

    return {
        "id": UUID(int=1),
        "restaurant_id": UUID(int=2),
        "user_id": UUID(int=3),
        "role": StaffRole.owner,
        "full_name": "Restaurant Owner",
        "is_active": True,
        "created_at": created_at,
        "updated_at": created_at + timedelta(days=1),
    }


@pytest.fixture
def summary_payload():
    """Return a fresh valid summary payload."""

    return {
        "total_restaurants": 12,
        "active_restaurants": 9,
        "inactive_restaurants": 3,
    }


# ============================================================
# Membership: valid records and role compatibility
# ============================================================


class TestMembershipValidRecords:
    def test_valid_membership(self, membership_payload):
        membership = RestaurantMembershipResponse(**membership_payload)

        assert membership.id == UUID(int=1)
        assert membership.restaurant_id == UUID(int=2)
        assert membership.user_id == UUID(int=3)
        assert membership.role is StaffRole.owner
        assert membership.full_name == "Restaurant Owner"
        assert membership.is_active is True

    @pytest.mark.parametrize("role", list(StaffRole))
    def test_all_enum_roles(self, membership_payload, role):
        membership = RestaurantMembershipResponse(
            **(membership_payload | {"role": role})
        )

        assert membership.role is role

    @pytest.mark.parametrize("role", list(StaffRole))
    def test_all_string_roles(self, membership_payload, role):
        membership = RestaurantMembershipResponse(
            **(membership_payload | {"role": role.value})
        )

        assert membership.role is role

    def test_exact_supported_roles(self):
        assert {role.value for role in StaffRole} == {
            "owner",
            "admin",
            "manager",
            "waiter",
            "kitchen",
            "cashier",
            "staff",
        }

    @pytest.mark.parametrize("active", [True, False])
    def test_membership_status(
        self,
        membership_payload,
        active,
    ):
        membership = RestaurantMembershipResponse(
            **(membership_payload | {"is_active": active})
        )

        assert membership.is_active is active

    @pytest.mark.parametrize(
        "name",
        [
            "A",
            "Restaurant Manager",
            "Café Manager",
            "రెస్టారెంట్ మేనేజర్",
            "A" * 150,
        ],
    )
    def test_valid_names(self, membership_payload, name):
        membership = RestaurantMembershipResponse(
            **(membership_payload | {"full_name": name})
        )

        assert membership.full_name == name

    def test_equal_timestamps(self, membership_payload):
        membership_payload["updated_at"] = membership_payload["created_at"]

        membership = RestaurantMembershipResponse(**membership_payload)

        assert membership.created_at == membership.updated_at

    def test_attribute_validation(self, membership_payload):
        record = SimpleNamespace(**membership_payload)

        membership = RestaurantMembershipResponse.model_validate(record)

        assert membership.role is StaffRole.owner

    def test_sqlalchemy_model_validation(
        self,
        membership_payload,
    ):
        record = StaffMember(**(membership_payload | {"role": StaffRole.owner.value}))

        membership = RestaurantMembershipResponse.model_validate(record)

        assert membership.role is StaffRole.owner
        assert membership.user_id == record.user_id
        assert membership.restaurant_id == record.restaurant_id


# ============================================================
# Membership: invalid values
# ============================================================


class TestMembershipInvalidRecords:
    @pytest.mark.parametrize(
        "role",
        [
            "",
            "OWNER",
            "Admin",
            " owner",
            "owner ",
            "superadmin",
            "customer",
            "authenticated",
            None,
            True,
            False,
            1,
            [],
            {},
            b"owner",
        ],
    )
    def test_invalid_roles(self, membership_payload, role):
        with pytest.raises(ValidationError):
            RestaurantMembershipResponse(**(membership_payload | {"role": role}))

    @pytest.mark.parametrize(
        "name",
        [
            "",
            " ",
            "   ",
            "\u2003",
            "A" * 151,
            "John\nDoe",
            "John\tDoe",
            "John\rDoe",
            "John\x00Doe",
            "John\x1fDoe",
            "John\x7fDoe",
            None,
            123,
            True,
            [],
        ],
    )
    def test_invalid_names(self, membership_payload, name):
        with pytest.raises(ValidationError):
            RestaurantMembershipResponse(**(membership_payload | {"full_name": name}))

    @pytest.mark.parametrize(
        "field",
        ["id", "restaurant_id", "user_id"],
    )
    @pytest.mark.parametrize(
        "value",
        [
            None,
            1,
            True,
            "invalid-uuid",
            "00000000-0000-0000-0000-000000000001",
        ],
    )
    def test_strict_uuid_fields(
        self,
        membership_payload,
        field,
        value,
    ):
        with pytest.raises(ValidationError):
            RestaurantMembershipResponse(**(membership_payload | {field: value}))

    @pytest.mark.parametrize(
        "value",
        [None, 0, 1, "true", "false", "1", [], {}],
    )
    def test_strict_boolean(
        self,
        membership_payload,
        value,
    ):
        with pytest.raises(ValidationError):
            RestaurantMembershipResponse(**(membership_payload | {"is_active": value}))

    @pytest.mark.parametrize(
        "field",
        ["created_at", "updated_at"],
    )
    @pytest.mark.parametrize(
        "value",
        [
            None,
            datetime(2026, 1, 1),
            "2026-01-01T10:30:00Z",
            123456789,
        ],
    )
    def test_invalid_timestamps(
        self,
        membership_payload,
        field,
        value,
    ):
        with pytest.raises(ValidationError):
            RestaurantMembershipResponse(**(membership_payload | {field: value}))

    def test_reversed_timestamps(self, membership_payload):
        membership_payload["updated_at"] = membership_payload["created_at"] - timedelta(
            seconds=1
        )

        with pytest.raises(
            ValidationError,
            match="cannot precede",
        ):
            RestaurantMembershipResponse(**membership_payload)

    @pytest.mark.parametrize(
        "field",
        sorted(MEMBERSHIP_FIELDS),
    )
    def test_required_fields(self, membership_payload, field):
        membership_payload.pop(field)

        with pytest.raises(ValidationError):
            RestaurantMembershipResponse(**membership_payload)

    @pytest.mark.parametrize(
        "field",
        [
            "password",
            "access_token",
            "refresh_token",
            "owner_id",
            "permissions",
            "tenant_id",
            "unknown_field",
        ],
    )
    def test_unknown_fields(
        self,
        membership_payload,
        field,
    ):
        with pytest.raises(ValidationError):
            RestaurantMembershipResponse(**(membership_payload | {field: "value"}))


# ============================================================
# Membership: immutability and serialization
# ============================================================


class TestMembershipContracts:
    def test_frozen_membership(self, membership_payload):
        membership = RestaurantMembershipResponse(**membership_payload)

        with pytest.raises(ValidationError):
            membership.role = StaffRole.admin

    def test_revalidate_constructed_instance(
        self,
        membership_payload,
    ):
        invalid = RestaurantMembershipResponse.model_construct(
            **(membership_payload | {"role": "superadmin"})
        )

        with pytest.raises(ValidationError):
            RestaurantMembershipResponse.model_validate(invalid)

    def test_revalidate_copied_instance(
        self,
        membership_payload,
    ):
        membership = RestaurantMembershipResponse(**membership_payload)

        invalid = membership.model_copy(update={"full_name": ""})

        with pytest.raises(ValidationError):
            RestaurantMembershipResponse.model_validate(invalid)

    def test_python_round_trip(self, membership_payload):
        membership = RestaurantMembershipResponse(**membership_payload)

        payload = membership.model_dump(mode="python")

        assert isinstance(payload["id"], UUID)
        assert isinstance(payload["created_at"], datetime)

        restored = RestaurantMembershipResponse.model_validate(payload)

        assert restored == membership

    def test_json_round_trip(self, membership_payload):
        membership = RestaurantMembershipResponse(**membership_payload)

        encoded = membership.model_dump_json()
        payload = membership.to_response_dict()

        assert payload == json.loads(encoded)
        assert set(payload) == MEMBERSHIP_FIELDS
        assert payload["role"] == "owner"
        assert isinstance(payload["id"], str)
        assert isinstance(payload["created_at"], str)

        restored = RestaurantMembershipResponse.model_validate_json(encoded)

        assert restored == membership

    def test_attribute_extras_not_serialized(
        self,
        membership_payload,
    ):
        record = SimpleNamespace(
            **membership_payload,
            password="not-for-serialization",
            access_token="not-for-serialization",
        )

        membership = RestaurantMembershipResponse.model_validate(record)

        assert set(membership.to_response_dict()) == MEMBERSHIP_FIELDS

    @pytest.mark.parametrize(
        "mode",
        ["validation", "serialization"],
    )
    def test_json_schema(self, mode):
        schema = RestaurantMembershipResponse.model_json_schema(mode=mode)

        assert set(schema["required"]) == MEMBERSHIP_FIELDS
        assert set(schema["properties"]) == MEMBERSHIP_FIELDS
        assert schema["additionalProperties"] is False

        properties = schema["properties"]

        assert properties["id"]["format"] == "uuid"

        assert properties["created_at"]["format"] == "date-time"

        assert properties["full_name"]["minLength"] == 1
        assert properties["full_name"]["maxLength"] == 150

        role_schema = schema

        for part in properties["role"]["$ref"][2:].split("/"):
            role_schema = role_schema[part]

        assert set(role_schema["enum"]) == {role.value for role in StaffRole}


# ============================================================
# Summary: valid count combinations
# ============================================================


class TestSummaryValidRecords:
    @pytest.mark.parametrize(
        ("active", "inactive"),
        [
            (0, 0),
            (1, 0),
            (0, 1),
            (9, 3),
            (10, 10),
            (100, 0),
            (0, 100),
            (100, 200),
            (1_000_000, 2_000_000),
            (10**30, 10**30),
        ],
    )
    def test_valid_counts(self, active, inactive):
        summary = RestaurantSummaryResponse(
            total_restaurants=active + inactive,
            active_restaurants=active,
            inactive_restaurants=inactive,
        )

        assert summary.total_restaurants == active + inactive
        assert summary.active_restaurants == active
        assert summary.inactive_restaurants == inactive

        assert summary.has_restaurants is (active + inactive > 0)

        assert summary.has_active_restaurants is (active > 0)

        assert summary == (
            RestaurantSummaryResponse.from_counts(
                active=active,
                inactive=inactive,
            )
        )

    def test_attribute_validation(self, summary_payload):
        record = SimpleNamespace(**summary_payload)

        summary = RestaurantSummaryResponse.model_validate(record)

        assert summary.to_response_dict() == summary_payload


# ============================================================
# Summary: invalid counts and consistency
# ============================================================


class TestSummaryInvalidRecords:
    @pytest.mark.parametrize(
        "field",
        sorted(SUMMARY_FIELDS),
    )
    @pytest.mark.parametrize(
        "value",
        [
            -1,
            -100,
            True,
            False,
            None,
            1.0,
            1.5,
            "1",
            "0",
            Decimal("1"),
            [],
            {},
        ],
    )
    def test_invalid_counts(
        self,
        summary_payload,
        field,
        value,
    ):
        with pytest.raises(ValidationError):
            RestaurantSummaryResponse(**(summary_payload | {field: value}))

    @pytest.mark.parametrize(
        ("total", "active", "inactive"),
        [
            (0, 1, 0),
            (0, 0, 1),
            (1, 0, 0),
            (5, 3, 3),
            (10, 4, 5),
            (10, 11, 0),
            (10, 0, 11),
        ],
    )
    def test_inconsistent_counts(
        self,
        total,
        active,
        inactive,
    ):
        with pytest.raises(
            ValidationError,
            match="must equal the sum",
        ):
            RestaurantSummaryResponse(
                total_restaurants=total,
                active_restaurants=active,
                inactive_restaurants=inactive,
            )

    @pytest.mark.parametrize(
        "value",
        [True, False, "1", 1.0, None, Decimal("1")],
    )
    def test_factory_invalid_active_count(self, value):
        with pytest.raises(
            ValueError,
            match="Active restaurant count",
        ):
            RestaurantSummaryResponse.from_counts(
                active=value,
                inactive=0,
            )

    @pytest.mark.parametrize(
        "value",
        [True, False, "1", 1.0, None, Decimal("1")],
    )
    def test_factory_invalid_inactive_count(self, value):
        with pytest.raises(
            ValueError,
            match="Inactive restaurant count",
        ):
            RestaurantSummaryResponse.from_counts(
                active=0,
                inactive=value,
            )

    @pytest.mark.parametrize(
        ("active", "inactive"),
        [(-1, 0), (0, -1), (-1, -1)],
    )
    def test_factory_negative_counts(self, active, inactive):
        with pytest.raises(ValidationError):
            RestaurantSummaryResponse.from_counts(
                active=active,
                inactive=inactive,
            )

    @pytest.mark.parametrize(
        "field",
        sorted(SUMMARY_FIELDS),
    )
    def test_required_fields(self, summary_payload, field):
        summary_payload.pop(field)

        with pytest.raises(ValidationError):
            RestaurantSummaryResponse(**summary_payload)

    @pytest.mark.parametrize(
        "field",
        [
            "user_id",
            "restaurant_id",
            "tenant_id",
            "owner_id",
            "global_restaurants",
            "unknown_field",
        ],
    )
    def test_unknown_fields(
        self,
        summary_payload,
        field,
    ):
        with pytest.raises(ValidationError):
            RestaurantSummaryResponse(**(summary_payload | {field: 1}))


# ============================================================
# Summary: immutability and serialization
# ============================================================


class TestSummaryContracts:
    def test_frozen_summary(self, summary_payload):
        summary = RestaurantSummaryResponse(**summary_payload)

        with pytest.raises(ValidationError):
            summary.total_restaurants = 100

    def test_revalidate_constructed_instance(self):
        invalid = RestaurantSummaryResponse.model_construct(
            total_restaurants=0,
            active_restaurants=1,
            inactive_restaurants=0,
        )

        with pytest.raises(ValidationError):
            RestaurantSummaryResponse.model_validate(invalid)

    def test_revalidate_copied_instance(self, summary_payload):
        summary = RestaurantSummaryResponse(**summary_payload)

        invalid = summary.model_copy(update={"total_restaurants": 100})

        with pytest.raises(ValidationError):
            RestaurantSummaryResponse.model_validate(invalid)

    def test_serialization(self, summary_payload):
        summary = RestaurantSummaryResponse(**summary_payload)

        assert summary.to_response_dict() == summary_payload

        assert json.loads(summary.model_dump_json()) == summary_payload

        assert (
            RestaurantSummaryResponse.model_validate(summary.model_dump(mode="python"))
            == summary
        )

        assert (
            RestaurantSummaryResponse.model_validate_json(summary.model_dump_json())
            == summary
        )

    @pytest.mark.parametrize(
        "mode",
        ["validation", "serialization"],
    )
    def test_json_schema(self, mode):
        schema = RestaurantSummaryResponse.model_json_schema(mode=mode)

        assert set(schema["required"]) == SUMMARY_FIELDS
        assert set(schema["properties"]) == SUMMARY_FIELDS
        assert schema["additionalProperties"] is False

        for field in SUMMARY_FIELDS:
            assert schema["properties"][field]["type"] == "integer"

            assert schema["properties"][field]["minimum"] == 0


# ============================================================
# FastAPI response contract integration
# ============================================================


@pytest.fixture
def schema_client(membership_payload, summary_payload):
    """Create an isolated API for response contract testing."""

    app = FastAPI()

    @app.get(
        "/membership",
        response_model=RestaurantMembershipResponse,
    )
    def membership():
        return membership_payload

    @app.get(
        "/summary",
        response_model=RestaurantSummaryResponse,
    )
    def summary():
        return summary_payload

    @app.get(
        "/invalid-membership",
        response_model=RestaurantMembershipResponse,
    )
    def invalid_membership():
        return membership_payload | {"role": "superadmin"}

    @app.get(
        "/invalid-summary",
        response_model=RestaurantSummaryResponse,
    )
    def invalid_summary():
        return summary_payload | {"total_restaurants": 999}

    @app.get(
        "/membership-extra",
        response_model=RestaurantMembershipResponse,
    )
    def membership_extra():
        return membership_payload | {"password": "not-for-serialization"}

    with TestClient(
        app,
        raise_server_exceptions=False,
    ) as client:
        yield client


class TestFastAPIResponseContracts:
    def test_membership_response(self, schema_client):
        response = schema_client.get("/membership")

        assert response.status_code == 200
        assert set(response.json()) == MEMBERSHIP_FIELDS
        assert response.json()["role"] == "owner"

        assert response.json()["id"] == str(UUID(int=1))

    def test_summary_response(
        self,
        schema_client,
        summary_payload,
    ):
        response = schema_client.get("/summary")

        assert response.status_code == 200
        assert response.json() == summary_payload

    @pytest.mark.parametrize(
        "path",
        [
            "/invalid-membership",
            "/invalid-summary",
            "/membership-extra",
        ],
    )
    def test_invalid_response_rejected(
        self,
        schema_client,
        path,
    ):
        response = schema_client.get(path)

        assert response.status_code == 500
        assert "not-for-serialization" not in response.text

    def test_openapi_contract(self, schema_client):
        response = schema_client.get("/openapi.json")

        assert response.status_code == 200

        document = response.json()
        schemas = document["components"]["schemas"]

        membership = schemas["RestaurantMembershipResponse"]

        summary = schemas["RestaurantSummaryResponse"]

        assert set(membership["required"]) == MEMBERSHIP_FIELDS

        assert set(summary["required"]) == SUMMARY_FIELDS

        assert membership["additionalProperties"] is False
        assert summary["additionalProperties"] is False
