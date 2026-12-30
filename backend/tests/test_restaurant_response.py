"""Comprehensive automated tests for RestaurantResponse."""

import json
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest
from pydantic import ValidationError

from app.db.models import Restaurant
from app.schemas.restaurant import (
    RestaurantCreate,
    RestaurantResponse,
    RestaurantUpdate,
)

pytestmark = pytest.mark.unit


# ============================================================
# TEST CONSTANTS
# ============================================================

RESTAURANT_ID = UUID("550e8400-e29b-41d4-a716-446655440000")

CREATED_AT = datetime(
    2026,
    1,
    1,
    10,
    0,
    0,
    tzinfo=timezone.utc,
)

UPDATED_AT = CREATED_AT + timedelta(hours=1)

VALID_PAYLOAD = {
    "id": RESTAURANT_ID,
    "name": "MVR Restaurant",
    "slug": "mvr-restaurant",
    "description": "Multi-cuisine family restaurant",
    "email": "restaurant@example.com",
    "phone": "+919876543210",
    "address_line_1": "MVP Colony",
    "address_line_2": "First Floor",
    "city": "Visakhapatnam",
    "state": "Andhra Pradesh",
    "postal_code": "530017",
    "country": "IN",
    "currency": "INR",
    "timezone": "Asia/Kolkata",
    "gstin": "37ABCDE1234F1Z5",
    "logo_url": "https://example.com/logo.png",
    "is_active": True,
    "created_at": CREATED_AT,
    "updated_at": UPDATED_AT,
}

EXPECTED_FIELDS = set(VALID_PAYLOAD)

NULLABLE_FIELDS = (
    "description",
    "email",
    "phone",
    "address_line_1",
    "address_line_2",
    "city",
    "state",
    "postal_code",
    "gstin",
    "logo_url",
)

NON_NULLABLE_FIELDS = (
    "id",
    "name",
    "slug",
    "country",
    "currency",
    "timezone",
    "is_active",
    "created_at",
    "updated_at",
)

PROTECTED_FIELDS = (
    "tax_enabled",
    "tax_rate",
    "operating_hours",
    "owner_id",
    "user_id",
    "restaurant_id",
    "role",
    "password",
    "access_token",
    "refresh_token",
    "unknown_field",
)

STRING_FIELDS = (
    "name",
    "slug",
    "description",
    "email",
    "phone",
    "address_line_1",
    "address_line_2",
    "city",
    "state",
    "postal_code",
    "country",
    "currency",
    "timezone",
    "gstin",
    "logo_url",
)

TEXT_LIMITS = (
    ("email", 255),
    ("phone", 30),
    ("address_line_1", 255),
    ("address_line_2", 255),
    ("city", 100),
    ("state", 100),
    ("postal_code", 20),
    ("gstin", 15),
)

FIELD_LIMITS = {
    "name": 200,
    "slug": 120,
    "email": 255,
    "phone": 30,
    "address_line_1": 255,
    "address_line_2": 255,
    "city": 100,
    "state": 100,
    "postal_code": 20,
    "country": 2,
    "currency": 3,
    "timezone": 100,
    "gstin": 15,
}


# ============================================================
# TEST FIXTURES
# ============================================================


@pytest.fixture
def valid_payload():
    """Return an independent valid response payload."""

    return VALID_PAYLOAD.copy()


@pytest.fixture
def valid_response(valid_payload):
    """Return a validated RestaurantResponse instance."""

    return RestaurantResponse.model_validate(valid_payload)


@pytest.fixture
def restaurant_model(valid_payload):
    """Return an in-memory SQLAlchemy restaurant object."""

    return Restaurant(
        **valid_payload,
        tax_enabled=True,
        tax_rate=Decimal("5.00"),
        operating_hours=None,
    )


# ============================================================
# 1. RESPONSE SCHEMA STRUCTURE
# ============================================================


class TestRestaurantResponseStructure:
    def test_exact_fields(self):
        assert set(RestaurantResponse.model_fields) == EXPECTED_FIELDS

    def test_total_fields(self):
        assert len(RestaurantResponse.model_fields) == 19

    def test_all_fields_required(self):
        assert all(
            field.is_required() for field in RestaurantResponse.model_fields.values()
        )

    @pytest.mark.parametrize(
        ("setting", "expected"),
        [
            ("from_attributes", True),
            ("extra", "forbid"),
            ("strict", True),
            ("frozen", True),
        ],
    )
    def test_model_configuration(self, setting, expected):
        assert RestaurantResponse.model_config[setting] == expected

    def test_nullable_field_count(self):
        assert len(NULLABLE_FIELDS) == 10

    def test_non_nullable_field_count(self):
        assert len(NON_NULLABLE_FIELDS) == 9

    def test_complete_field_partition(self):
        nullable = set(NULLABLE_FIELDS)
        non_nullable = set(NON_NULLABLE_FIELDS)

        assert not nullable.intersection(non_nullable)

        assert (nullable | non_nullable) == EXPECTED_FIELDS

    def test_create_schema_preserved(self):
        assert len(RestaurantCreate.model_fields) == 14

    def test_update_schema_preserved(self):
        assert len(RestaurantUpdate.model_fields) == 14

    def test_request_fields_in_response(self):
        assert set(RestaurantCreate.model_fields).issubset(EXPECTED_FIELDS)

        assert set(RestaurantUpdate.model_fields).issubset(EXPECTED_FIELDS)

    def test_response_only_fields(self):
        request_fields = set(RestaurantCreate.model_fields)

        assert EXPECTED_FIELDS - request_fields == {
            "id",
            "slug",
            "is_active",
            "created_at",
            "updated_at",
        }


# ============================================================
# 2. COMPLETE RESPONSE VALIDATION
# ============================================================


class TestRestaurantResponseCompletePayload:
    def test_complete_valid_payload(self, valid_payload):
        response = RestaurantResponse.model_validate(valid_payload)

        assert response.model_dump() == valid_payload

    def test_all_fields_set(self, valid_response):
        assert valid_response.model_fields_set == EXPECTED_FIELDS

    def test_original_payload_unchanged(self, valid_payload):
        original = valid_payload.copy()

        RestaurantResponse.model_validate(valid_payload)

        assert valid_payload == original

    def test_independent_response_instances(
        self,
        valid_payload,
    ):
        first = RestaurantResponse.model_validate(valid_payload)

        second = RestaurantResponse.model_validate(valid_payload)

        assert first == second
        assert first is not second

    def test_validate_existing_response(self, valid_response):
        result = RestaurantResponse.model_validate(valid_response)

        assert result == valid_response

    def test_preserve_stored_values(self, valid_payload):
        valid_payload["name"] = "  MVR Restaurant  "
        valid_payload["email"] = "Orders@EXAMPLE.COM"

        response = RestaurantResponse.model_validate(valid_payload)

        assert response.name == "  MVR Restaurant  "
        assert response.email == "Orders@EXAMPLE.COM"


# ============================================================
# 3. REQUIRED FIELD VALIDATION
# ============================================================


class TestRestaurantResponseRequiredFields:
    @pytest.mark.parametrize(
        "field",
        sorted(EXPECTED_FIELDS),
    )
    def test_missing_field_rejected(
        self,
        valid_payload,
        field,
    ):
        valid_payload.pop(field)

        with pytest.raises(ValidationError) as exc:
            RestaurantResponse.model_validate(valid_payload)

        assert any(
            error["loc"] == (field,) and error["type"] == "missing"
            for error in exc.value.errors()
        )

    def test_empty_dictionary_rejected(self):
        with pytest.raises(ValidationError) as exc:
            RestaurantResponse.model_validate({})

        missing_fields = {
            error["loc"][0]
            for error in exc.value.errors()
            if error["type"] == "missing"
        }

        assert missing_fields == EXPECTED_FIELDS

    def test_multiple_missing_fields(self, valid_payload):
        valid_payload.pop("id")
        valid_payload.pop("name")
        valid_payload.pop("slug")

        with pytest.raises(ValidationError) as exc:
            RestaurantResponse.model_validate(valid_payload)

        missing_fields = {
            error["loc"][0]
            for error in exc.value.errors()
            if error["type"] == "missing"
        }

        assert missing_fields == {
            "id",
            "name",
            "slug",
        }


# ============================================================
# 4. NULLABLE FIELD VALIDATION
# ============================================================


class TestRestaurantResponseNullableFields:
    @pytest.mark.parametrize(
        "field",
        NULLABLE_FIELDS,
    )
    def test_explicit_null_allowed(
        self,
        valid_payload,
        field,
    ):
        valid_payload[field] = None

        response = RestaurantResponse.model_validate(valid_payload)

        assert getattr(response, field) is None

        assert response.model_dump()[field] is None

    @pytest.mark.parametrize(
        "field",
        NULLABLE_FIELDS,
    )
    @pytest.mark.parametrize(
        "value",
        ["", " ", "   "],
    )
    def test_stored_blank_values_preserved(
        self,
        valid_payload,
        field,
        value,
    ):
        valid_payload[field] = value

        response = RestaurantResponse.model_validate(valid_payload)

        assert getattr(response, field) == value

    def test_all_nullable_fields_null(
        self,
        valid_payload,
    ):
        for field in NULLABLE_FIELDS:
            valid_payload[field] = None

        response = RestaurantResponse.model_validate(valid_payload)

        for field in NULLABLE_FIELDS:
            assert getattr(response, field) is None

        assert len(response.model_dump()) == 19

    def test_null_fields_retained_in_json(
        self,
        valid_payload,
    ):
        for field in NULLABLE_FIELDS:
            valid_payload[field] = None

        response = RestaurantResponse.model_validate(valid_payload)

        result = response.model_dump(mode="json")

        for field in NULLABLE_FIELDS:
            assert field in result
            assert result[field] is None


# ============================================================
# 5. NON-NULLABLE FIELD VALIDATION
# ============================================================


class TestRestaurantResponseNonNullableFields:
    @pytest.mark.parametrize(
        "field",
        NON_NULLABLE_FIELDS,
    )
    def test_null_rejected(
        self,
        valid_payload,
        field,
    ):
        valid_payload[field] = None

        with pytest.raises(ValidationError) as exc:
            RestaurantResponse.model_validate(valid_payload)

        assert any(error["loc"] == (field,) for error in exc.value.errors())


# ============================================================
# 6. STRICT TYPE VALIDATION
# ============================================================


class TestRestaurantResponseStrictTypes:
    @pytest.mark.parametrize(
        "field",
        STRING_FIELDS,
    )
    @pytest.mark.parametrize(
        "value",
        [123, True, [], {}, b"restaurant"],
    )
    def test_non_string_values_rejected(
        self,
        valid_payload,
        field,
        value,
    ):
        valid_payload[field] = value

        with pytest.raises(ValidationError) as exc:
            RestaurantResponse.model_validate(valid_payload)

        assert any(error["loc"] == (field,) for error in exc.value.errors())

    @pytest.mark.parametrize(
        "value",
        [[], "restaurant", 123, True, None],
    )
    def test_non_object_input_rejected(self, value):
        with pytest.raises(ValidationError):
            RestaurantResponse.model_validate(value)


# ============================================================
# 7. UUID VALIDATION
# ============================================================


class TestRestaurantResponseUUID:
    def test_valid_uuid(self, valid_response):
        assert isinstance(valid_response.id, UUID)

        assert valid_response.id == RESTAURANT_ID

    def test_random_uuid(self, valid_payload):
        identifier = uuid4()

        valid_payload["id"] = identifier

        response = RestaurantResponse.model_validate(valid_payload)

        assert response.id == identifier

    @pytest.mark.parametrize(
        "value",
        [
            "550e8400-e29b-41d4-a716-446655440000",
            "invalid-uuid",
            123,
            True,
            [],
            {},
            b"invalid-uuid",
        ],
    )
    def test_invalid_python_uuid(
        self,
        valid_payload,
        value,
    ):
        valid_payload["id"] = value

        with pytest.raises(ValidationError) as exc:
            RestaurantResponse.model_validate(valid_payload)

        assert any(error["loc"] == ("id",) for error in exc.value.errors())

    def test_uuid_json_serialization(self, valid_response):
        result = valid_response.model_dump(mode="json")

        assert result["id"] == str(RESTAURANT_ID)

    def test_uuid_json_validation(self, valid_response):
        restored = RestaurantResponse.model_validate_json(
            valid_response.model_dump_json()
        )

        assert isinstance(restored.id, UUID)
        assert restored.id == RESTAURANT_ID

    @pytest.mark.parametrize(
        "value",
        ["invalid-uuid", "", 123, True, None],
    )
    def test_invalid_json_uuid(
        self,
        valid_response,
        value,
    ):
        payload = valid_response.model_dump(mode="json")
        payload["id"] = value

        with pytest.raises(ValidationError):
            RestaurantResponse.model_validate_json(json.dumps(payload))


# ============================================================
# 8. RESTAURANT NAME VALIDATION
# ============================================================


class TestRestaurantResponseName:
    @pytest.mark.parametrize(
        "name",
        [
            "AB",
            "MVR Restaurant",
            "A" * 150,
            "A" * 151,
            "A" * 200,
            "Café Restaurant",
            "రుచికరమైన రెస్టారెంట్",
            "Restaurant & Bistro",
        ],
    )
    def test_valid_name(self, valid_payload, name):
        valid_payload["name"] = name

        response = RestaurantResponse.model_validate(valid_payload)

        assert response.name == name

    @pytest.mark.parametrize(
        "name",
        ["", "A", "A" * 201],
    )
    def test_invalid_name_length(
        self,
        valid_payload,
        name,
    ):
        valid_payload["name"] = name

        with pytest.raises(ValidationError) as exc:
            RestaurantResponse.model_validate(valid_payload)

        assert any(error["loc"] == ("name",) for error in exc.value.errors())


# ============================================================
# 9. RESTAURANT SLUG VALIDATION
# ============================================================


class TestRestaurantResponseSlug:
    @pytest.mark.parametrize(
        "slug",
        [
            "a",
            "mvr",
            "mvr-restaurant",
            "restaurant-123",
            "123",
            "mvr-grand-family-restaurant",
            "a" * 120,
        ],
    )
    def test_valid_slug(self, valid_payload, slug):
        valid_payload["slug"] = slug

        response = RestaurantResponse.model_validate(valid_payload)

        assert response.slug == slug

    @pytest.mark.parametrize(
        "slug",
        [
            "",
            "MVR-Restaurant",
            "mvr restaurant",
            "mvr_restaurant",
            "-restaurant",
            "restaurant-",
            "restaurant--name",
            "restaurant/name",
            "restaurant.name",
            "restaurant@name",
            "restaurant\nname",
            "restaurant\tname",
            "a" * 121,
            "రెస్టారెంట్",
        ],
    )
    def test_invalid_slug(self, valid_payload, slug):
        valid_payload["slug"] = slug

        with pytest.raises(ValidationError) as exc:
            RestaurantResponse.model_validate(valid_payload)

        assert any(error["loc"] == ("slug",) for error in exc.value.errors())


# ============================================================
# 10. TEXT FIELD BOUNDARIES
# ============================================================


class TestRestaurantResponseTextFields:
    @pytest.mark.parametrize(
        ("field", "maximum"),
        TEXT_LIMITS,
    )
    def test_maximum_length(
        self,
        valid_payload,
        field,
        maximum,
    ):
        value = "A" * maximum

        valid_payload[field] = value

        response = RestaurantResponse.model_validate(valid_payload)

        assert getattr(response, field) == value

    @pytest.mark.parametrize(
        ("field", "maximum"),
        TEXT_LIMITS,
    )
    def test_excessive_length(
        self,
        valid_payload,
        field,
        maximum,
    ):
        valid_payload[field] = "A" * (maximum + 1)

        with pytest.raises(ValidationError) as exc:
            RestaurantResponse.model_validate(valid_payload)

        assert any(error["loc"] == (field,) for error in exc.value.errors())

    def test_long_description(self, valid_payload):
        value = "A" * 3000

        valid_payload["description"] = value

        response = RestaurantResponse.model_validate(valid_payload)

        assert response.description == value

    def test_multiline_description(self, valid_payload):
        value = "Family restaurant\nOpen every day."

        valid_payload["description"] = value

        response = RestaurantResponse.model_validate(valid_payload)

        assert response.description == value

    def test_long_logo_url(self, valid_payload):
        value = "https://example.com/" + "a" * 3000

        valid_payload["logo_url"] = value

        response = RestaurantResponse.model_validate(valid_payload)

        assert response.logo_url == value

    def test_postal_code_leading_zero(self, valid_payload):
        valid_payload["postal_code"] = "00123"

        response = RestaurantResponse.model_validate(valid_payload)

        assert response.postal_code == "00123"


# ============================================================
# 11. REGIONAL CONFIGURATION
# ============================================================


class TestRestaurantResponseRegionalFields:
    @pytest.mark.parametrize(
        ("field", "value"),
        [
            ("country", "IN"),
            ("country", "US"),
            ("country", "GB"),
            ("country", "AE"),
            ("currency", "INR"),
            ("currency", "USD"),
            ("currency", "GBP"),
            ("currency", "EUR"),
            ("timezone", "Asia/Kolkata"),
            ("timezone", "America/New_York"),
            ("timezone", "Europe/London"),
            ("timezone", "UTC"),
        ],
    )
    def test_valid_regional_values(
        self,
        valid_payload,
        field,
        value,
    ):
        valid_payload[field] = value

        response = RestaurantResponse.model_validate(valid_payload)

        assert getattr(response, field) == value

    @pytest.mark.parametrize(
        ("field", "value"),
        [
            ("country", ""),
            ("country", "I"),
            ("country", "IND"),
            ("country", "in"),
            ("country", "12"),
            ("country", "I1"),
            ("country", " I"),
            ("currency", ""),
            ("currency", "IN"),
            ("currency", "INRR"),
            ("currency", "inr"),
            ("currency", "123"),
            ("currency", "I1R"),
            ("currency", "₹₹₹"),
            ("timezone", ""),
            ("timezone", "A" * 101),
        ],
    )
    def test_invalid_regional_values(
        self,
        valid_payload,
        field,
        value,
    ):
        valid_payload[field] = value

        with pytest.raises(ValidationError) as exc:
            RestaurantResponse.model_validate(valid_payload)

        assert any(error["loc"] == (field,) for error in exc.value.errors())

    def test_timezone_maximum_length(
        self,
        valid_payload,
    ):
        valid_payload["timezone"] = "A" * 100

        response = RestaurantResponse.model_validate(valid_payload)

        assert len(response.timezone) == 100

    def test_country_currency_independence(
        self,
        valid_payload,
    ):
        valid_payload["country"] = "US"

        response = RestaurantResponse.model_validate(valid_payload)

        assert response.country == "US"
        assert response.currency == "INR"
        assert response.timezone == "Asia/Kolkata"

    def test_preserve_stored_regional_codes(
        self,
        valid_payload,
    ):
        valid_payload["country"] = "ZZ"
        valid_payload["currency"] = "ZZZ"

        response = RestaurantResponse.model_validate(valid_payload)

        assert response.country == "ZZ"
        assert response.currency == "ZZZ"


# ============================================================
# 12. RESTAURANT STATUS VALIDATION
# ============================================================


class TestRestaurantResponseStatus:
    @pytest.mark.parametrize(
        "status",
        [True, False],
    )
    def test_valid_boolean_status(
        self,
        valid_payload,
        status,
    ):
        valid_payload["is_active"] = status

        response = RestaurantResponse.model_validate(valid_payload)

        assert response.is_active is status

    @pytest.mark.parametrize(
        "value",
        [
            0,
            1,
            "true",
            "false",
            "True",
            "False",
            "1",
            "0",
            [],
            {},
            None,
        ],
    )
    def test_invalid_boolean_status(
        self,
        valid_payload,
        value,
    ):
        valid_payload["is_active"] = value

        with pytest.raises(ValidationError) as exc:
            RestaurantResponse.model_validate(valid_payload)

        assert any(error["loc"] == ("is_active",) for error in exc.value.errors())

    def test_status_json_serialization(
        self,
        valid_response,
    ):
        result = valid_response.model_dump(mode="json")

        assert result["is_active"] is True


# ============================================================
# 13. TIMESTAMP VALIDATION
# ============================================================


class TestRestaurantResponseTimestamps:
    def test_valid_timestamps(self, valid_response):
        assert valid_response.created_at == CREATED_AT
        assert valid_response.updated_at == UPDATED_AT

    def test_equal_timestamps_allowed(
        self,
        valid_payload,
    ):
        valid_payload["updated_at"] = CREATED_AT

        response = RestaurantResponse.model_validate(valid_payload)

        assert response.created_at == response.updated_at

    def test_later_update_allowed(
        self,
        valid_payload,
    ):
        valid_payload["updated_at"] = CREATED_AT + timedelta(days=1)

        response = RestaurantResponse.model_validate(valid_payload)

        assert response.updated_at > response.created_at

    def test_earlier_update_rejected(
        self,
        valid_payload,
    ):
        valid_payload["updated_at"] = CREATED_AT - timedelta(seconds=1)

        with pytest.raises(ValidationError) as exc:
            RestaurantResponse.model_validate(valid_payload)

        assert any(
            error["loc"] == () and "Updated timestamp cannot be earlier" in error["msg"]
            for error in exc.value.errors()
        )

    @pytest.mark.parametrize(
        "field",
        ["created_at", "updated_at"],
    )
    def test_naive_datetime_rejected(
        self,
        valid_payload,
        field,
    ):
        valid_payload[field] = datetime(2026, 1, 1, 10, 0, 0)

        with pytest.raises(ValidationError) as exc:
            RestaurantResponse.model_validate(valid_payload)

        assert any(
            error["loc"] == (field,) and error["type"] == "timezone_aware"
            for error in exc.value.errors()
        )

    @pytest.mark.parametrize(
        "field",
        ["created_at", "updated_at"],
    )
    @pytest.mark.parametrize(
        "value",
        [
            "2026-01-01T10:00:00Z",
            "invalid-datetime",
            1767261600,
            True,
            [],
            {},
            None,
        ],
    )
    def test_invalid_python_datetime(
        self,
        valid_payload,
        field,
        value,
    ):
        valid_payload[field] = value

        with pytest.raises(ValidationError) as exc:
            RestaurantResponse.model_validate(valid_payload)

        assert any(error["loc"] == (field,) for error in exc.value.errors())

    def test_positive_timezone_offset(
        self,
        valid_payload,
    ):
        india_timezone = timezone(timedelta(hours=5, minutes=30))

        valid_payload["created_at"] = CREATED_AT.astimezone(india_timezone)

        valid_payload["updated_at"] = UPDATED_AT.astimezone(india_timezone)

        response = RestaurantResponse.model_validate(valid_payload)

        assert response.created_at.utcoffset() == timedelta(hours=5, minutes=30)

    def test_negative_timezone_offset(
        self,
        valid_payload,
    ):
        offset = timezone(timedelta(hours=-5))

        valid_payload["created_at"] = CREATED_AT.astimezone(offset)

        valid_payload["updated_at"] = UPDATED_AT.astimezone(offset)

        response = RestaurantResponse.model_validate(valid_payload)

        assert response.created_at.utcoffset() == timedelta(hours=-5)

    def test_equal_instants_different_offsets(
        self,
        valid_payload,
    ):
        offset = timezone(timedelta(hours=5, minutes=30))

        valid_payload["updated_at"] = CREATED_AT.astimezone(offset)

        response = RestaurantResponse.model_validate(valid_payload)

        assert response.created_at == response.updated_at

    def test_earlier_instant_different_offsets(
        self,
        valid_payload,
    ):
        offset = timezone(timedelta(hours=5, minutes=30))

        valid_payload["updated_at"] = (CREATED_AT - timedelta(minutes=1)).astimezone(
            offset
        )

        with pytest.raises(ValidationError):
            RestaurantResponse.model_validate(valid_payload)

    def test_later_instant_different_offsets(
        self,
        valid_payload,
    ):
        offset = timezone(timedelta(hours=-5))

        valid_payload["updated_at"] = (CREATED_AT + timedelta(minutes=1)).astimezone(
            offset
        )

        response = RestaurantResponse.model_validate(valid_payload)

        assert response.updated_at > response.created_at

    @pytest.mark.parametrize(
        "field",
        ["created_at", "updated_at"],
    )
    @pytest.mark.parametrize(
        "value",
        [
            "2026-01-01T10:00:00",
            "invalid-datetime",
            "",
            None,
        ],
    )
    def test_invalid_json_datetime(
        self,
        valid_response,
        field,
        value,
    ):
        payload = valid_response.model_dump(mode="json")
        payload[field] = value

        with pytest.raises(ValidationError):
            RestaurantResponse.model_validate_json(json.dumps(payload))


# ============================================================
# 14. PROTECTED AND EXTRA FIELDS
# ============================================================


class TestRestaurantResponseProtectedFields:
    @pytest.mark.parametrize(
        "field",
        PROTECTED_FIELDS,
    )
    @pytest.mark.parametrize(
        "value",
        ["unexpected", None],
    )
    def test_extra_dictionary_field_rejected(
        self,
        valid_payload,
        field,
        value,
    ):
        valid_payload[field] = value

        with pytest.raises(ValidationError) as exc:
            RestaurantResponse.model_validate(valid_payload)

        assert any(
            error["loc"] == (field,) and error["type"] == "extra_forbidden"
            for error in exc.value.errors()
        )

    def test_multiple_extra_fields(
        self,
        valid_payload,
    ):
        valid_payload.update(
            {
                "tax_enabled": True,
                "tax_rate": Decimal("5.00"),
                "owner_id": uuid4(),
            }
        )

        with pytest.raises(ValidationError) as exc:
            RestaurantResponse.model_validate(valid_payload)

        rejected = {
            error["loc"][0]
            for error in exc.value.errors()
            if error["type"] == "extra_forbidden"
        }

        assert rejected == {
            "tax_enabled",
            "tax_rate",
            "owner_id",
        }

    def test_extra_orm_attributes_excluded(
        self,
        restaurant_model,
    ):
        response = RestaurantResponse.model_validate(restaurant_model)

        result = response.model_dump()

        assert "tax_enabled" not in result
        assert "tax_rate" not in result
        assert "operating_hours" not in result

    def test_arbitrary_object_extra_attributes_excluded(
        self,
        valid_payload,
    ):
        source = SimpleNamespace(
            **valid_payload,
            password="not-a-real-password",
            access_token="not-a-real-token",
        )

        response = RestaurantResponse.model_validate(source)

        result = response.model_dump()

        assert "password" not in result
        assert "access_token" not in result

        assert set(result) == EXPECTED_FIELDS


# ============================================================
# 15. RESPONSE IMMUTABILITY
# ============================================================


class TestRestaurantResponseImmutability:
    @pytest.mark.parametrize(
        ("field", "value"),
        [
            ("name", "Updated Restaurant"),
            ("slug", "updated-restaurant"),
            ("email", "updated@example.com"),
            ("country", "US"),
            ("currency", "USD"),
            ("is_active", False),
            ("id", uuid4()),
            ("updated_at", UPDATED_AT + timedelta(days=1)),
        ],
    )
    def test_field_assignment_rejected(
        self,
        valid_response,
        field,
        value,
    ):
        with pytest.raises(ValidationError) as exc:
            setattr(valid_response, field, value)

        assert any(error["type"] == "frozen_instance" for error in exc.value.errors())

    def test_field_deletion_rejected(
        self,
        valid_response,
    ):
        with pytest.raises(ValidationError) as exc:
            delattr(valid_response, "name")

        assert any(error["type"] == "frozen_instance" for error in exc.value.errors())

    def test_dictionary_mutation_is_independent(
        self,
        valid_response,
    ):
        result = valid_response.model_dump()

        result["name"] = "Modified Dictionary"

        assert valid_response.name == "MVR Restaurant"

    def test_failed_assignment_preserves_value(
        self,
        valid_response,
    ):
        with pytest.raises(ValidationError):
            valid_response.name = "Changed Restaurant"

        assert valid_response.name == "MVR Restaurant"


# ============================================================
# 16. RESPONSE SERIALIZATION
# ============================================================


class TestRestaurantResponseSerialization:
    def test_python_dictionary(
        self,
        valid_response,
        valid_payload,
    ):
        assert valid_response.model_dump() == valid_payload

    def test_python_types_preserved(
        self,
        valid_response,
    ):
        result = valid_response.model_dump(mode="python")

        assert isinstance(result["id"], UUID)

        assert isinstance(
            result["created_at"],
            datetime,
        )

        assert isinstance(
            result["updated_at"],
            datetime,
        )

        assert isinstance(result["is_active"], bool)

    def test_json_dictionary(self, valid_response):
        result = valid_response.model_dump(mode="json")

        assert len(result) == 19
        assert set(result) == EXPECTED_FIELDS

        assert isinstance(result["id"], str)

        assert isinstance(
            result["created_at"],
            str,
        )

        assert isinstance(
            result["updated_at"],
            str,
        )

    def test_json_string(self, valid_response):
        result = json.loads(valid_response.model_dump_json())

        assert result == valid_response.model_dump(mode="json")

    def test_json_round_trip(self, valid_response):
        restored = RestaurantResponse.model_validate_json(
            valid_response.model_dump_json()
        )

        assert restored == valid_response

    def test_python_round_trip(self, valid_response):
        restored = RestaurantResponse.model_validate(valid_response.model_dump())

        assert restored == valid_response

    def test_json_datetime_values(
        self,
        valid_response,
    ):
        result = valid_response.model_dump(mode="json")

        assert datetime.fromisoformat(result["created_at"]) == CREATED_AT

        assert datetime.fromisoformat(result["updated_at"]) == UPDATED_AT

    def test_json_null_preserved(
        self,
        valid_payload,
    ):
        valid_payload["email"] = None

        response = RestaurantResponse.model_validate(valid_payload)

        result = json.loads(response.model_dump_json())

        assert "email" in result
        assert result["email"] is None

    def test_exclude_none(self, valid_payload):
        valid_payload["email"] = None
        valid_payload["phone"] = None

        response = RestaurantResponse.model_validate(valid_payload)

        result = response.model_dump(exclude_none=True)

        assert "email" not in result
        assert "phone" not in result
        assert len(result) == 17

    def test_exclude_unset(self, valid_response):
        result = valid_response.model_dump(exclude_unset=True)

        assert set(result) == EXPECTED_FIELDS

    def test_selective_serialization(
        self,
        valid_response,
    ):
        result = valid_response.model_dump(include={"id", "name", "slug"})

        assert result == {
            "id": RESTAURANT_ID,
            "name": "MVR Restaurant",
            "slug": "mvr-restaurant",
        }

    def test_repeated_serialization(
        self,
        valid_response,
    ):
        assert valid_response.model_dump_json() == valid_response.model_dump_json()

    def test_invalid_json_syntax(self):
        with pytest.raises(ValidationError):
            RestaurantResponse.model_validate_json('{"name": "MVR Restaurant"')

    @pytest.mark.parametrize(
        "value",
        [[], "restaurant", 123, True, None],
    )
    def test_non_object_json(self, value):
        with pytest.raises(ValidationError):
            RestaurantResponse.model_validate_json(json.dumps(value))

    def test_empty_json_object(self):
        with pytest.raises(ValidationError):
            RestaurantResponse.model_validate_json("{}")


# ============================================================
# 17. JSON SCHEMA CONTRACT
# ============================================================


class TestRestaurantResponseJSONSchema:
    def test_schema_title(self):
        schema = RestaurantResponse.model_json_schema()

        assert schema["title"] == "RestaurantResponse"

    def test_schema_type(self):
        schema = RestaurantResponse.model_json_schema()

        assert schema["type"] == "object"

    def test_additional_properties(self):
        schema = RestaurantResponse.model_json_schema()

        assert schema["additionalProperties"] is False

    def test_exact_properties(self):
        schema = RestaurantResponse.model_json_schema()

        assert set(schema["properties"]) == EXPECTED_FIELDS

    def test_all_properties_required(self):
        schema = RestaurantResponse.model_json_schema()

        assert set(schema["required"]) == EXPECTED_FIELDS

    @pytest.mark.parametrize(
        "field",
        NULLABLE_FIELDS,
    )
    def test_nullable_properties(self, field):
        schema = RestaurantResponse.model_json_schema()

        definition = schema["properties"][field]

        types = {item.get("type") for item in definition["anyOf"]}

        assert types == {"string", "null"}

    @pytest.mark.parametrize(
        "field",
        NON_NULLABLE_FIELDS,
    )
    def test_non_nullable_properties(self, field):
        schema = RestaurantResponse.model_json_schema()

        definition = schema["properties"][field]

        assert "anyOf" not in definition
        assert definition.get("type") != "null"

    @pytest.mark.parametrize(
        "field",
        sorted(EXPECTED_FIELDS),
    )
    def test_no_default_values(self, field):
        schema = RestaurantResponse.model_json_schema()

        assert "default" not in schema["properties"][field]

    def test_uuid_format(self):
        schema = RestaurantResponse.model_json_schema()

        definition = schema["properties"]["id"]

        assert definition["type"] == "string"
        assert definition["format"] == "uuid"

    @pytest.mark.parametrize(
        "field",
        ["created_at", "updated_at"],
    )
    def test_datetime_format(self, field):
        schema = RestaurantResponse.model_json_schema()

        definition = schema["properties"][field]

        assert definition["type"] == "string"
        assert definition["format"] == "date-time"

    def test_boolean_type(self):
        schema = RestaurantResponse.model_json_schema()

        assert schema["properties"]["is_active"]["type"] == "boolean"

    @pytest.mark.parametrize(
        ("field", "maximum"),
        list(FIELD_LIMITS.items()),
    )
    def test_maximum_length(self, field, maximum):
        schema = RestaurantResponse.model_json_schema()

        definition = schema["properties"][field]

        if field in NULLABLE_FIELDS:
            definition = next(
                item for item in definition["anyOf"] if item.get("type") == "string"
            )

        assert definition["maxLength"] == maximum

    @pytest.mark.parametrize(
        ("field", "minimum"),
        [
            ("name", 2),
            ("slug", 1),
            ("country", 2),
            ("currency", 3),
            ("timezone", 1),
        ],
    )
    def test_minimum_length(self, field, minimum):
        schema = RestaurantResponse.model_json_schema()

        assert schema["properties"][field]["minLength"] == minimum

    @pytest.mark.parametrize(
        ("field", "pattern"),
        [
            (
                "slug",
                r"^[a-z0-9]+(-[a-z0-9]+)*$",
            ),
            ("country", r"^[A-Z]{2}$"),
            ("currency", r"^[A-Z]{3}$"),
        ],
    )
    def test_string_patterns(self, field, pattern):
        schema = RestaurantResponse.model_json_schema()

        assert schema["properties"][field]["pattern"] == pattern

    def test_serialization_schema(self):
        schema = RestaurantResponse.model_json_schema(mode="serialization")

        assert set(schema["properties"]) == EXPECTED_FIELDS

        assert set(schema["required"]) == EXPECTED_FIELDS

    def test_repeated_schema_generation(self):
        assert (
            RestaurantResponse.model_json_schema()
            == RestaurantResponse.model_json_schema()
        )

    def test_create_schema_unchanged(self):
        schema = RestaurantCreate.model_json_schema()

        assert schema["required"] == ["name"]

        assert len(schema["properties"]) == 14

    def test_update_schema_unchanged(self):
        schema = RestaurantUpdate.model_json_schema()

        assert schema["minProperties"] == 1

        assert len(schema["properties"]) == 14


# ============================================================
# 18. SQLALCHEMY ORM COMPATIBILITY
# ============================================================


class TestRestaurantResponseORMCompatibility:
    def test_response_fields_exist_in_orm(self):
        columns = set(Restaurant.__table__.columns.keys())

        assert EXPECTED_FIELDS.issubset(columns)

    @pytest.mark.parametrize(
        "field",
        NULLABLE_FIELDS,
    )
    def test_nullable_orm_columns(self, field):
        column = Restaurant.__table__.columns[field]

        assert column.nullable is True

    @pytest.mark.parametrize(
        "field",
        NON_NULLABLE_FIELDS,
    )
    def test_non_nullable_orm_columns(self, field):
        column = Restaurant.__table__.columns[field]

        assert column.nullable is False

    def test_orm_response_conversion(
        self,
        restaurant_model,
        valid_payload,
    ):
        response = RestaurantResponse.model_validate(restaurant_model)

        assert response.model_dump() == valid_payload

    @pytest.mark.parametrize(
        "field",
        sorted(EXPECTED_FIELDS),
    )
    def test_individual_orm_attributes(
        self,
        restaurant_model,
        field,
    ):
        response = RestaurantResponse.model_validate(restaurant_model)

        assert getattr(response, field) == getattr(
            restaurant_model,
            field,
        )

    @pytest.mark.parametrize(
        "field",
        NULLABLE_FIELDS,
    )
    def test_orm_nullable_values(
        self,
        restaurant_model,
        field,
    ):
        setattr(restaurant_model, field, None)

        response = RestaurantResponse.model_validate(restaurant_model)

        assert getattr(response, field) is None

    def test_inactive_restaurant(
        self,
        restaurant_model,
    ):
        restaurant_model.is_active = False

        response = RestaurantResponse.model_validate(restaurant_model)

        assert response.is_active is False

    def test_response_does_not_modify_orm(
        self,
        restaurant_model,
    ):
        before = {field: getattr(restaurant_model, field) for field in EXPECTED_FIELDS}

        RestaurantResponse.model_validate(restaurant_model)

        after = {field: getattr(restaurant_model, field) for field in EXPECTED_FIELDS}

        assert before == after

    def test_response_independent_of_orm_changes(
        self,
        restaurant_model,
    ):
        response = RestaurantResponse.model_validate(restaurant_model)

        restaurant_model.name = "Changed Restaurant"

        assert response.name == "MVR Restaurant"

    def test_uninitialized_orm_rejected(self):
        restaurant = Restaurant(
            name="MVR Restaurant",
            slug="mvr-restaurant",
        )

        with pytest.raises(ValidationError):
            RestaurantResponse.model_validate(restaurant)

    def test_missing_object_attribute(
        self,
        valid_payload,
    ):
        valid_payload.pop("name")

        source = SimpleNamespace(**valid_payload)

        with pytest.raises(ValidationError) as exc:
            RestaurantResponse.model_validate(source)

        assert any(
            error["loc"] == ("name",) and error["type"] == "missing"
            for error in exc.value.errors()
        )

    def test_orm_json_round_trip(
        self,
        restaurant_model,
    ):
        response = RestaurantResponse.model_validate(restaurant_model)

        restored = RestaurantResponse.model_validate_json(response.model_dump_json())

        assert restored == response

    def test_settings_not_exposed(
        self,
        restaurant_model,
    ):
        response = RestaurantResponse.model_validate(restaurant_model)

        result = response.model_dump(mode="json")

        assert set(result) == EXPECTED_FIELDS

        assert not {
            "tax_enabled",
            "tax_rate",
            "operating_hours",
        }.intersection(result)
