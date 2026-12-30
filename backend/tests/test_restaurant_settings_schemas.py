"""Automated tests for restaurant settings and taxation schemas."""

import json
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from uuid import UUID, uuid4

import pytest
from pydantic import ValidationError
from sqlalchemy import inspect

from app.db.models import Restaurant
from app.schemas.restaurant import (
    RestaurantResponse,
    RestaurantUpdate,
)
from app.schemas.restaurant_settings import (
    RestaurantSettingsResponse,
    RestaurantSettingsUpdate,
    RestaurantStatusUpdate,
)

pytestmark = pytest.mark.unit


# ============================================================
# TEST CONSTANTS
# ============================================================

RESPONSE_FIELDS = {
    "id",
    "country",
    "currency",
    "timezone",
    "gstin",
    "tax_enabled",
    "tax_rate",
    "updated_at",
}

UPDATE_FIELDS = {
    "country",
    "currency",
    "timezone",
    "gstin",
    "tax_enabled",
    "tax_rate",
}

NON_NULLABLE_UPDATE_FIELDS = (
    "country",
    "currency",
    "timezone",
    "tax_enabled",
    "tax_rate",
)

PROTECTED_FIELDS = (
    "id",
    "restaurant_id",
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
    "logo_url",
    "is_active",
    "operating_hours",
    "created_at",
    "updated_at",
    "owner_id",
    "user_id",
    "role",
    "unknown_field",
)

INVALID_BOOLEAN_VALUES = (
    None,
    0,
    1,
    -1,
    2,
    0.0,
    1.0,
    Decimal("0"),
    Decimal("1"),
    "true",
    "false",
    "True",
    "False",
    "0",
    "1",
    "yes",
    "no",
    "on",
    "off",
    "",
    " ",
    [],
    {},
    [True],
    {"value": True},
    (True,),
    b"true",
)

INVALID_TAX_VALUES = (
    -1,
    101,
    -0.01,
    100.01,
    "100.01",
    "-0.01",
    "18.555",
    Decimal("0.001"),
    Decimal("18.555"),
    Decimal("100.01"),
    Decimal("-0.01"),
    Decimal("NaN"),
    Decimal("Infinity"),
    Decimal("-Infinity"),
    float("nan"),
    float("inf"),
    float("-inf"),
    "NaN",
    "Infinity",
    "-Infinity",
    True,
    False,
    None,
    "",
    " ",
    "invalid",
    "18%",
    [],
    {},
    (18,),
    b"18.00",
)


# ============================================================
# FIXTURES AND HELPERS
# ============================================================


@pytest.fixture
def timestamp():
    """Return a deterministic timezone-aware timestamp."""

    return datetime(
        2026,
        11,
        29,
        10,
        0,
        0,
        tzinfo=timezone.utc,
    )


@pytest.fixture
def response_payload(timestamp):
    """Return a complete valid settings response payload."""

    return {
        "id": uuid4(),
        "country": "IN",
        "currency": "INR",
        "timezone": "Asia/Kolkata",
        "gstin": "37ABCDE1234F1Z5",
        "tax_enabled": True,
        "tax_rate": Decimal("18.00"),
        "updated_at": timestamp,
    }


@pytest.fixture
def update_payload():
    """Return a complete valid settings update payload."""

    return {
        "country": "IN",
        "currency": "INR",
        "timezone": "Asia/Kolkata",
        "gstin": "37ABCDE1234F1Z5",
        "tax_enabled": True,
        "tax_rate": "18.00",
    }


@pytest.fixture
def restaurant(response_payload, timestamp):
    """Return a transient SQLAlchemy Restaurant instance."""

    return Restaurant(
        **response_payload,
        name="MVR Restaurant",
        slug="mvr-restaurant",
        description="Family restaurant",
        email="restaurant@example.com",
        phone="+919876543210",
        address_line_1="MVP Colony",
        address_line_2=None,
        city="Visakhapatnam",
        state="Andhra Pradesh",
        postal_code="530017",
        logo_url="https://example.com/logo.png",
        operating_hours=None,
        is_active=True,
        created_at=timestamp,
    )


def assert_field_error(exc_info, field):
    """Assert that validation failed at the expected field."""

    assert any(error["loc"] == (field,) for error in exc_info.value.errors())


def get_schema_types(definition):
    """Extract types from a JSON Schema definition."""

    types = set()
    field_type = definition.get("type")

    if isinstance(field_type, str):
        types.add(field_type)
    elif isinstance(field_type, list):
        types.update(field_type)

    for keyword in ("anyOf", "oneOf"):
        for item in definition.get(keyword, []):
            types.update(get_schema_types(item))

    return types


def snapshot(instance):
    """Capture all mapped restaurant column values."""

    return {
        column.key: getattr(instance, column.key)
        for column in Restaurant.__table__.columns
    }


# ============================================================
# 1. RESPONSE SCHEMA STRUCTURE
# ============================================================


class TestRestaurantSettingsResponseStructure:
    """Verify the response schema contract."""

    def test_exact_fields(self):
        assert set(RestaurantSettingsResponse.model_fields) == RESPONSE_FIELDS

    def test_field_count(self):
        assert len(RestaurantSettingsResponse.model_fields) == 8

    @pytest.mark.parametrize(
        "field",
        sorted(RESPONSE_FIELDS),
    )
    def test_all_fields_required(self, field):
        assert RestaurantSettingsResponse.model_fields[field].is_required()

    @pytest.mark.parametrize(
        ("key", "expected"),
        (
            ("from_attributes", True),
            ("strict", True),
            ("extra", "forbid"),
            ("frozen", True),
        ),
    )
    def test_model_configuration(self, key, expected):
        assert RestaurantSettingsResponse.model_config[key] == expected

    def test_all_fields_exist_in_orm(self):
        columns = set(Restaurant.__table__.columns.keys())

        assert RESPONSE_FIELDS.issubset(columns)

    def test_valid_complete_response(
        self,
        response_payload,
    ):
        response = RestaurantSettingsResponse.model_validate(response_payload)

        assert response.model_dump() == response_payload


# ============================================================
# 2. RESPONSE REQUIRED AND NULLABLE FIELDS
# ============================================================


class TestRestaurantSettingsResponseRequiredFields:
    """Verify required fields and nullability."""

    @pytest.mark.parametrize(
        "field",
        sorted(RESPONSE_FIELDS),
    )
    def test_missing_required_field(
        self,
        response_payload,
        field,
    ):
        response_payload.pop(field)

        with pytest.raises(ValidationError) as exc:
            RestaurantSettingsResponse.model_validate(response_payload)

        assert_field_error(exc, field)

    @pytest.mark.parametrize(
        "field",
        sorted(RESPONSE_FIELDS - {"gstin"}),
    )
    def test_non_nullable_field(
        self,
        response_payload,
        field,
    ):
        response_payload[field] = None

        with pytest.raises(ValidationError) as exc:
            RestaurantSettingsResponse.model_validate(response_payload)

        assert_field_error(exc, field)

    def test_nullable_gstin(self, response_payload):
        response_payload["gstin"] = None

        response = RestaurantSettingsResponse.model_validate(response_payload)

        assert response.gstin is None

    def test_empty_response_rejected(self):
        with pytest.raises(ValidationError):
            RestaurantSettingsResponse.model_validate({})


# ============================================================
# 3. RESPONSE UUID AND REGIONAL VALIDATION
# ============================================================


class TestRestaurantSettingsResponseRegionalFields:
    """Verify persisted identity and regional field types."""

    def test_uuid_preserved(self, response_payload):
        response = RestaurantSettingsResponse.model_validate(response_payload)

        assert isinstance(response.id, UUID)
        assert response.id == response_payload["id"]

    @pytest.mark.parametrize(
        "value",
        (
            "invalid-uuid",
            123,
            True,
            [],
            {},
        ),
    )
    def test_invalid_uuid(self, response_payload, value):
        response_payload["id"] = value

        with pytest.raises(ValidationError) as exc:
            RestaurantSettingsResponse.model_validate(response_payload)

        assert_field_error(exc, "id")

    def test_python_uuid_string_rejected(
        self,
        response_payload,
    ):
        response_payload["id"] = str(response_payload["id"])

        with pytest.raises(ValidationError) as exc:
            RestaurantSettingsResponse.model_validate(response_payload)

        assert_field_error(exc, "id")

    @pytest.mark.parametrize(
        "value",
        (
            "IN",
            "US",
            "GB",
            "AU",
            "JP",
        ),
    )
    def test_valid_country(self, response_payload, value):
        response_payload["country"] = value

        response = RestaurantSettingsResponse.model_validate(response_payload)

        assert response.country == value

    @pytest.mark.parametrize(
        "value",
        (
            "",
            "I",
            "IND",
            "in",
            "In",
            "12",
            "I1",
            " IN",
            "IN ",
            123,
            True,
        ),
    )
    def test_invalid_country(
        self,
        response_payload,
        value,
    ):
        response_payload["country"] = value

        with pytest.raises(ValidationError) as exc:
            RestaurantSettingsResponse.model_validate(response_payload)

        assert_field_error(exc, "country")

    @pytest.mark.parametrize(
        "value",
        (
            "INR",
            "USD",
            "GBP",
            "EUR",
            "JPY",
        ),
    )
    def test_valid_currency(
        self,
        response_payload,
        value,
    ):
        response_payload["currency"] = value

        response = RestaurantSettingsResponse.model_validate(response_payload)

        assert response.currency == value

    @pytest.mark.parametrize(
        "value",
        (
            "",
            "IN",
            "INRR",
            "inr",
            "Inr",
            "123",
            "I1R",
            " INR",
            "INR ",
            123,
            False,
        ),
    )
    def test_invalid_currency(
        self,
        response_payload,
        value,
    ):
        response_payload["currency"] = value

        with pytest.raises(ValidationError) as exc:
            RestaurantSettingsResponse.model_validate(response_payload)

        assert_field_error(exc, "currency")

    @pytest.mark.parametrize(
        "value",
        (
            "Asia/Kolkata",
            "UTC",
            "America/New_York",
            "Europe/London",
            "Asia/Tokyo",
        ),
    )
    def test_valid_timezone(
        self,
        response_payload,
        value,
    ):
        response_payload["timezone"] = value

        response = RestaurantSettingsResponse.model_validate(response_payload)

        assert response.timezone == value

    @pytest.mark.parametrize(
        "value",
        (
            "",
            "A" * 101,
            123,
            True,
            [],
            {},
        ),
    )
    def test_invalid_timezone(
        self,
        response_payload,
        value,
    ):
        response_payload["timezone"] = value

        with pytest.raises(ValidationError) as exc:
            RestaurantSettingsResponse.model_validate(response_payload)

        assert_field_error(exc, "timezone")


# ============================================================
# 4. RESPONSE GSTIN VALIDATION
# ============================================================


class TestRestaurantSettingsResponseGSTIN:
    """Verify response GSTIN preservation."""

    @pytest.mark.parametrize(
        "value",
        (
            None,
            "37ABCDE1234F1Z5",
            "27ABCDE1234F1Z5",
            "A" * 15,
        ),
    )
    def test_gstin_preserved(
        self,
        response_payload,
        value,
    ):
        response_payload["gstin"] = value

        response = RestaurantSettingsResponse.model_validate(response_payload)

        assert response.gstin == value

    @pytest.mark.parametrize(
        "value",
        (
            "A" * 16,
            "A" * 100,
            123,
            True,
            [],
            {},
        ),
    )
    def test_invalid_gstin_type_or_length(
        self,
        response_payload,
        value,
    ):
        response_payload["gstin"] = value

        with pytest.raises(ValidationError) as exc:
            RestaurantSettingsResponse.model_validate(response_payload)

        assert_field_error(exc, "gstin")


# ============================================================
# 5. RESPONSE TAX STATUS VALIDATION
# ============================================================


class TestRestaurantSettingsResponseTaxStatus:
    """Verify strict Boolean taxation status."""

    @pytest.mark.parametrize("value", (True, False))
    def test_valid_tax_status(
        self,
        response_payload,
        value,
    ):
        response_payload["tax_enabled"] = value

        response = RestaurantSettingsResponse.model_validate(response_payload)

        assert response.tax_enabled is value

    @pytest.mark.parametrize(
        "value",
        INVALID_BOOLEAN_VALUES,
    )
    def test_invalid_tax_status(
        self,
        response_payload,
        value,
    ):
        response_payload["tax_enabled"] = value

        with pytest.raises(ValidationError) as exc:
            RestaurantSettingsResponse.model_validate(response_payload)

        assert_field_error(exc, "tax_enabled")

    def test_disabled_tax_preserves_rate(
        self,
        response_payload,
    ):
        response_payload["tax_enabled"] = False

        response = RestaurantSettingsResponse.model_validate(response_payload)

        assert response.tax_enabled is False
        assert response.tax_rate == Decimal("18.00")


# ============================================================
# 6. RESPONSE TAX RATE VALIDATION
# ============================================================


class TestRestaurantSettingsResponseTaxRate:
    """Verify strict Decimal taxation values."""

    @pytest.mark.parametrize(
        ("value", "expected"),
        (
            (Decimal("0"), "0.00"),
            (Decimal("-0.00"), "0.00"),
            (Decimal("0.01"), "0.01"),
            (Decimal("5"), "5.00"),
            (Decimal("5.25"), "5.25"),
            (Decimal("12.5"), "12.50"),
            (Decimal("18"), "18.00"),
            (Decimal("18.000"), "18.00"),
            (Decimal("28"), "28.00"),
            (Decimal("99.99"), "99.99"),
            (Decimal("100"), "100.00"),
            (Decimal("100.000"), "100.00"),
        ),
    )
    def test_valid_decimal_rate(
        self,
        response_payload,
        value,
        expected,
    ):
        response_payload["tax_rate"] = value

        response = RestaurantSettingsResponse.model_validate(response_payload)

        assert isinstance(response.tax_rate, Decimal)
        assert response.tax_rate == Decimal(expected)
        assert response.tax_rate.as_tuple().exponent == -2

        assert response.model_dump(mode="json")["tax_rate"] == expected

    @pytest.mark.parametrize(
        "value",
        INVALID_TAX_VALUES + (18, 18.0, "18.00"),
    )
    def test_invalid_decimal_rate(
        self,
        response_payload,
        value,
    ):
        response_payload["tax_rate"] = value

        with pytest.raises(ValidationError) as exc:
            RestaurantSettingsResponse.model_validate(response_payload)

        assert_field_error(exc, "tax_rate")


# ============================================================
# 7. RESPONSE TIMESTAMP VALIDATION
# ============================================================


class TestRestaurantSettingsResponseTimestamp:
    """Verify timezone-aware timestamp handling."""

    @pytest.mark.parametrize(
        "offset",
        (
            timezone.utc,
            timezone(timedelta(hours=5, minutes=30)),
            timezone(timedelta(hours=-5)),
            timezone(timedelta(hours=9)),
        ),
    )
    def test_timezone_offset_preserved(
        self,
        response_payload,
        offset,
    ):
        value = datetime(
            2026,
            11,
            29,
            10,
            0,
            tzinfo=offset,
        )

        response_payload["updated_at"] = value

        response = RestaurantSettingsResponse.model_validate(response_payload)

        assert response.updated_at == value
        assert response.updated_at.utcoffset() == value.utcoffset()

    @pytest.mark.parametrize(
        "value",
        (
            None,
            datetime(2026, 1, 1),
            "2026-01-01T10:00:00Z",
            123,
            True,
            [],
            {},
        ),
    )
    def test_invalid_python_timestamp(
        self,
        response_payload,
        value,
    ):
        response_payload["updated_at"] = value

        with pytest.raises(ValidationError) as exc:
            RestaurantSettingsResponse.model_validate(response_payload)

        assert_field_error(exc, "updated_at")


# ============================================================
# 8. RESPONSE SERIALIZATION AND IMMUTABILITY
# ============================================================


class TestRestaurantSettingsResponseSerialization:
    """Verify response serialization and immutability."""

    def test_python_serialization(self, response_payload):
        response = RestaurantSettingsResponse.model_validate(response_payload)

        result = response.model_dump(mode="python")

        assert set(result) == RESPONSE_FIELDS
        assert isinstance(result["id"], UUID)
        assert isinstance(result["tax_rate"], Decimal)
        assert isinstance(result["updated_at"], datetime)

    def test_json_serialization(self, response_payload):
        response = RestaurantSettingsResponse.model_validate(response_payload)

        result = response.model_dump(mode="json")

        assert set(result) == RESPONSE_FIELDS
        assert result["id"] == str(response.id)
        assert result["tax_rate"] == "18.00"
        assert isinstance(result["updated_at"], str)

    def test_json_round_trip(self, response_payload):
        response = RestaurantSettingsResponse.model_validate(response_payload)

        restored = RestaurantSettingsResponse.model_validate_json(
            response.model_dump_json()
        )

        assert restored == response

    def test_json_string_consistency(
        self,
        response_payload,
    ):
        response = RestaurantSettingsResponse.model_validate(response_payload)

        assert json.loads(response.model_dump_json()) == response.model_dump(
            mode="json"
        )

    def test_json_nullable_gstin(self, response_payload):
        response_payload["gstin"] = None

        response = RestaurantSettingsResponse.model_validate(response_payload)

        assert response.model_dump(mode="json")["gstin"] is None

    @pytest.mark.parametrize(
        "field",
        sorted(RESPONSE_FIELDS),
    )
    def test_response_immutable(
        self,
        response_payload,
        field,
    ):
        response = RestaurantSettingsResponse.model_validate(response_payload)

        with pytest.raises(ValidationError) as exc:
            setattr(
                response,
                field,
                getattr(response, field),
            )

        assert any(error["type"] == "frozen_instance" for error in exc.value.errors())

    @pytest.mark.parametrize(
        "field",
        sorted(set(PROTECTED_FIELDS) - RESPONSE_FIELDS),
    )
    def test_extra_dictionary_fields_rejected(
        self,
        response_payload,
        field,
    ):
        response_payload[field] = "unexpected"

        with pytest.raises(ValidationError) as exc:
            RestaurantSettingsResponse.model_validate(response_payload)

        assert any(error["type"] == "extra_forbidden" for error in exc.value.errors())


# ============================================================
# 9. UPDATE SCHEMA STRUCTURE
# ============================================================


class TestRestaurantSettingsUpdateStructure:
    """Verify partial update schema configuration."""

    def test_exact_update_fields(self):
        assert set(RestaurantSettingsUpdate.model_fields) == UPDATE_FIELDS

    def test_update_field_count(self):
        assert len(RestaurantSettingsUpdate.model_fields) == 6

    @pytest.mark.parametrize(
        "field",
        sorted(UPDATE_FIELDS),
    )
    def test_individually_omittable_fields(self, field):
        assert not (RestaurantSettingsUpdate.model_fields[field].is_required())

    @pytest.mark.parametrize(
        ("key", "expected"),
        (
            ("strict", True),
            ("extra", "forbid"),
            ("validate_default", False),
        ),
    )
    def test_update_configuration(self, key, expected):
        assert RestaurantSettingsUpdate.model_config[key] == expected

    def test_all_fields_exist_in_orm(self):
        columns = set(Restaurant.__table__.columns.keys())

        assert UPDATE_FIELDS.issubset(columns)

    def test_complete_update(self, update_payload):
        update = RestaurantSettingsUpdate.model_validate(update_payload)

        assert update.model_fields_set == UPDATE_FIELDS
        assert update.tax_rate == Decimal("18.00")

    def test_empty_update_rejected(self):
        with pytest.raises(
            ValidationError,
            match="At least one restaurant settings field",
        ):
            RestaurantSettingsUpdate.model_validate({})

    @pytest.mark.parametrize(
        "value",
        (None, [], "invalid", True, 123),
    )
    def test_invalid_top_level_request(self, value):
        with pytest.raises(ValidationError):
            RestaurantSettingsUpdate.model_validate(value)


# ============================================================
# 10. PARTIAL UPDATE AND NULLABILITY
# ============================================================


class TestRestaurantSettingsPartialUpdate:
    """Verify omitted fields and explicit null handling."""

    @pytest.mark.parametrize(
        ("field", "value", "expected"),
        (
            ("country", "in", "IN"),
            ("currency", "inr", "INR"),
            (
                "timezone",
                "Asia/Kolkata",
                "Asia/Kolkata",
            ),
            (
                "gstin",
                "37abcde1234f1z5",
                "37ABCDE1234F1Z5",
            ),
            ("gstin", None, None),
            ("tax_enabled", True, True),
            ("tax_enabled", False, False),
            ("tax_rate", "18.00", Decimal("18.00")),
        ),
    )
    def test_single_field_update(
        self,
        field,
        value,
        expected,
    ):
        update = RestaurantSettingsUpdate.model_validate({field: value})

        assert update.model_fields_set == {field}
        assert update.to_update_dict() == {field: expected}

    @pytest.mark.parametrize(
        "field",
        NON_NULLABLE_UPDATE_FIELDS,
    )
    def test_explicit_null_rejected(self, field):
        with pytest.raises(ValidationError) as exc:
            RestaurantSettingsUpdate.model_validate({field: None})

        assert_field_error(exc, field)

    def test_explicit_gstin_null_preserved(self):
        update = RestaurantSettingsUpdate(gstin=None)

        assert update.to_update_dict() == {"gstin": None}

    def test_omitted_gstin_excluded(self):
        update = RestaurantSettingsUpdate(tax_enabled=False)

        assert "gstin" not in update.to_update_dict()

    def test_omitted_fields_excluded(self):
        update = RestaurantSettingsUpdate(tax_rate="5.00")

        assert update.to_update_dict() == {"tax_rate": Decimal("5.00")}

    def test_multiple_fields(self):
        update = RestaurantSettingsUpdate(
            country="US",
            currency="USD",
            timezone="America/New_York",
        )

        assert update.to_update_dict() == {
            "country": "US",
            "currency": "USD",
            "timezone": "America/New_York",
        }

    def test_independent_update_dictionary(self):
        update = RestaurantSettingsUpdate(tax_enabled=True)

        result = update.to_update_dict()
        result["tax_enabled"] = False

        assert update.tax_enabled is True


# ============================================================
# 11. UPDATE COUNTRY VALIDATION
# ============================================================


class TestRestaurantSettingsUpdateCountry:
    """Verify ISO country validation and normalization."""

    @pytest.mark.parametrize(
        ("value", "expected"),
        (
            ("IN", "IN"),
            ("in", "IN"),
            (" In ", "IN"),
            ("US", "US"),
            ("us", "US"),
            ("GB", "GB"),
            ("au", "AU"),
            ("jp", "JP"),
            ("DE", "DE"),
            ("FR", "FR"),
        ),
    )
    def test_valid_country(self, value, expected):
        update = RestaurantSettingsUpdate(country=value)

        assert update.country == expected

    @pytest.mark.parametrize(
        "value",
        (
            None,
            "",
            " ",
            "I",
            "IND",
            "ZZ",
            "12",
            "I1",
            "U S",
            "IN\x00",
            123,
            True,
            [],
            {},
        ),
    )
    def test_invalid_country(self, value):
        with pytest.raises(ValidationError) as exc:
            RestaurantSettingsUpdate(country=value)

        assert_field_error(exc, "country")


# ============================================================
# 12. UPDATE CURRENCY VALIDATION
# ============================================================


class TestRestaurantSettingsUpdateCurrency:
    """Verify ISO currency validation and normalization."""

    @pytest.mark.parametrize(
        ("value", "expected"),
        (
            ("INR", "INR"),
            ("inr", "INR"),
            (" Inr ", "INR"),
            ("USD", "USD"),
            ("usd", "USD"),
            ("GBP", "GBP"),
            ("eur", "EUR"),
            ("JPY", "JPY"),
            ("AUD", "AUD"),
            ("CAD", "CAD"),
        ),
    )
    def test_valid_currency(self, value, expected):
        update = RestaurantSettingsUpdate(currency=value)

        assert update.currency == expected

    @pytest.mark.parametrize(
        "value",
        (
            None,
            "",
            " ",
            "IN",
            "INRR",
            "ZZZ",
            "123",
            "I1R",
            "I R",
            "INR\x00",
            123,
            False,
            [],
            {},
        ),
    )
    def test_invalid_currency(self, value):
        with pytest.raises(ValidationError) as exc:
            RestaurantSettingsUpdate(currency=value)

        assert_field_error(exc, "currency")


# ============================================================
# 13. UPDATE TIMEZONE VALIDATION
# ============================================================


class TestRestaurantSettingsUpdateTimezone:
    """Verify IANA timezone validation."""

    @pytest.mark.parametrize(
        ("value", "expected"),
        (
            ("UTC", "UTC"),
            ("Asia/Kolkata", "Asia/Kolkata"),
            (
                " Asia/Kolkata ",
                "Asia/Kolkata",
            ),
            (
                "America/New_York",
                "America/New_York",
            ),
            ("Europe/London", "Europe/London"),
            ("Asia/Tokyo", "Asia/Tokyo"),
            (
                "Australia/Sydney",
                "Australia/Sydney",
            ),
            (
                "America/Los_Angeles",
                "America/Los_Angeles",
            ),
        ),
    )
    def test_valid_timezone(self, value, expected):
        update = RestaurantSettingsUpdate(timezone=value)

        assert update.timezone == expected

    @pytest.mark.parametrize(
        "value",
        (
            None,
            "",
            " ",
            "Invalid/Timezone",
            "Asia/Invalid",
            "asia/kolkata",
            "A" * 101,
            "UTC\x00",
            123,
            True,
            [],
            {},
        ),
    )
    def test_invalid_timezone(self, value):
        with pytest.raises(ValidationError) as exc:
            RestaurantSettingsUpdate(timezone=value)

        assert_field_error(exc, "timezone")


# ============================================================
# 14. UPDATE GSTIN VALIDATION
# ============================================================


class TestRestaurantSettingsUpdateGSTIN:
    """Verify GSTIN normalization and removal."""

    @pytest.mark.parametrize(
        ("value", "expected"),
        (
            (None, None),
            ("", None),
            (" ", None),
            ("\t\n", None),
            (
                "37ABCDE1234F1Z5",
                "37ABCDE1234F1Z5",
            ),
            (
                "37abcde1234f1z5",
                "37ABCDE1234F1Z5",
            ),
            (
                " 37ABCDE1234F1Z5 ",
                "37ABCDE1234F1Z5",
            ),
            (
                "27ABCDE1234F1Z5",
                "27ABCDE1234F1Z5",
            ),
        ),
    )
    def test_valid_gstin(self, value, expected):
        update = RestaurantSettingsUpdate(gstin=value)

        assert update.gstin == expected
        assert update.to_update_dict() == {"gstin": expected}

    @pytest.mark.parametrize(
        "value",
        (
            "INVALID",
            "37ABCDE1234F1Z",
            "37ABCDE1234F1Z55",
            "AAABCDE1234F1Z5",
            "37ABCDE1234F0Z5",
            "37ABCDE1234F1A5",
            "37ABCDE1234F1Z!",
            "37ABCDE1234F1Z\x00",
            123,
            True,
            [],
            {},
        ),
    )
    def test_invalid_gstin(self, value):
        with pytest.raises(ValidationError) as exc:
            RestaurantSettingsUpdate(gstin=value)

        assert_field_error(exc, "gstin")


# ============================================================
# 15. UPDATE TAX STATUS VALIDATION
# ============================================================


class TestRestaurantSettingsUpdateTaxStatus:
    """Verify strict Boolean update behavior."""

    @pytest.mark.parametrize("value", (True, False))
    def test_valid_tax_status(self, value):
        update = RestaurantSettingsUpdate(tax_enabled=value)

        assert update.tax_enabled is value

        assert update.to_update_dict() == {"tax_enabled": value}

    @pytest.mark.parametrize(
        "value",
        INVALID_BOOLEAN_VALUES,
    )
    def test_invalid_tax_status(self, value):
        with pytest.raises(ValidationError) as exc:
            RestaurantSettingsUpdate(tax_enabled=value)

        assert_field_error(exc, "tax_enabled")

    def test_tax_status_does_not_supply_rate(self):
        update = RestaurantSettingsUpdate(tax_enabled=False)

        assert "tax_rate" not in update.to_update_dict()


# ============================================================
# 16. UPDATE TAX RATE VALIDATION
# ============================================================


class TestRestaurantSettingsUpdateTaxRate:
    """Verify tax normalization and numeric boundaries."""

    @pytest.mark.parametrize(
        ("value", "expected"),
        (
            (0, "0.00"),
            (0.0, "0.00"),
            (-0.0, "0.00"),
            ("-0.00", "0.00"),
            ("0.01", "0.01"),
            (5, "5.00"),
            (5.25, "5.25"),
            ("5.25", "5.25"),
            (12.5, "12.50"),
            ("12.5", "12.50"),
            (18, "18.00"),
            (18.0, "18.00"),
            ("18", "18.00"),
            ("18.00", "18.00"),
            ("18.000", "18.00"),
            (" 18.50 ", "18.50"),
            (Decimal("18.00"), "18.00"),
            (Decimal("18.500"), "18.50"),
            (Decimal("0"), "0.00"),
            (Decimal("-0.00"), "0.00"),
            (28, "28.00"),
            ("99.99", "99.99"),
            (100, "100.00"),
            (100.0, "100.00"),
            ("100.000", "100.00"),
            (Decimal("100"), "100.00"),
        ),
    )
    def test_valid_tax_rate(self, value, expected):
        update = RestaurantSettingsUpdate(tax_rate=value)

        assert isinstance(update.tax_rate, Decimal)
        assert update.tax_rate == Decimal(expected)
        assert update.tax_rate.as_tuple().exponent == -2

        assert update.to_update_dict() == {"tax_rate": Decimal(expected)}

    @pytest.mark.parametrize(
        "value",
        INVALID_TAX_VALUES,
    )
    def test_invalid_tax_rate(self, value):
        with pytest.raises(ValidationError) as exc:
            RestaurantSettingsUpdate(tax_rate=value)

        assert_field_error(exc, "tax_rate")

    def test_rate_update_does_not_enable_tax(self):
        update = RestaurantSettingsUpdate(tax_rate="18.00")

        assert "tax_enabled" not in update.to_update_dict()

    @pytest.mark.parametrize(
        "enabled",
        (True, False),
    )
    def test_combined_tax_configuration(self, enabled):
        update = RestaurantSettingsUpdate(
            tax_enabled=enabled,
            tax_rate="18.00",
        )

        assert update.to_update_dict() == {
            "tax_enabled": enabled,
            "tax_rate": Decimal("18.00"),
        }


# ============================================================
# 17. UPDATE PROTECTED FIELDS
# ============================================================


class TestRestaurantSettingsUpdateProtectedFields:
    """Verify protected-field rejection."""

    @pytest.mark.parametrize(
        "field",
        PROTECTED_FIELDS,
    )
    def test_protected_field_rejected(self, field):
        with pytest.raises(ValidationError) as exc:
            RestaurantSettingsUpdate.model_validate({field: "unexpected"})

        assert any(
            error["loc"] == (field,) and error["type"] == "extra_forbidden"
            for error in exc.value.errors()
        )

    @pytest.mark.parametrize(
        "field",
        PROTECTED_FIELDS,
    )
    def test_protected_field_with_valid_update(
        self,
        field,
    ):
        payload = {
            "tax_enabled": True,
            field: "unexpected",
        }

        with pytest.raises(ValidationError) as exc:
            RestaurantSettingsUpdate.model_validate(payload)

        assert any(
            error["loc"] == (field,) and error["type"] == "extra_forbidden"
            for error in exc.value.errors()
        )


# ============================================================
# 18. UPDATE SERIALIZATION
# ============================================================


class TestRestaurantSettingsUpdateSerialization:
    """Verify partial update serialization."""

    def test_python_decimal_preserved(self):
        update = RestaurantSettingsUpdate(tax_rate="12.50")

        result = update.to_update_dict()

        assert isinstance(result["tax_rate"], Decimal)
        assert result["tax_rate"] == Decimal("12.50")

    def test_json_decimal_string(self):
        update = RestaurantSettingsUpdate(tax_rate="12.50")

        assert update.model_dump(
            mode="json",
            exclude_unset=True,
        ) == {"tax_rate": "12.50"}

    def test_json_round_trip(self, update_payload):
        update = RestaurantSettingsUpdate.model_validate(update_payload)

        restored = RestaurantSettingsUpdate.model_validate_json(
            update.model_dump_json(exclude_unset=True)
        )

        assert restored == update

    def test_explicit_null_json_round_trip(self):
        update = RestaurantSettingsUpdate(gstin=None)

        serialized = update.model_dump_json(exclude_unset=True)

        assert json.loads(serialized) == {"gstin": None}

        restored = RestaurantSettingsUpdate.model_validate_json(serialized)

        assert restored.to_update_dict() == {"gstin": None}

    @pytest.mark.parametrize(
        ("payload", "expected"),
        (
            ('{"tax_rate": 18}', "18.00"),
            ('{"tax_rate": 18.5}', "18.50"),
            ('{"tax_rate": "18.50"}', "18.50"),
            ('{"tax_rate": 0}', "0.00"),
            ('{"tax_rate": 100}', "100.00"),
        ),
    )
    def test_valid_json_tax_rate(
        self,
        payload,
        expected,
    ):
        update = RestaurantSettingsUpdate.model_validate_json(payload)

        assert update.tax_rate == Decimal(expected)

    @pytest.mark.parametrize(
        "payload",
        (
            "{}",
            '{"tax_rate": null}',
            '{"tax_rate": true}',
            '{"tax_rate": false}',
            '{"tax_rate": -1}',
            '{"tax_rate": 101}',
            '{"tax_rate": "18.555"}',
            '{"tax_rate": "NaN"}',
            '{"tax_enabled": "true"}',
            '{"tax_enabled": 1}',
            '{"country": null}',
            '{"currency": null}',
            '{"timezone": null}',
            '{"is_active": true}',
            "null",
            "[]",
            '{"tax_rate":',
        ),
    )
    def test_invalid_json_request(self, payload):
        with pytest.raises(ValidationError):
            RestaurantSettingsUpdate.model_validate_json(payload)


# ============================================================
# 19. STATUS SCHEMA STRUCTURE
# ============================================================


class TestRestaurantStatusUpdateStructure:
    """Verify activation schema configuration."""

    def test_exact_status_field(self):
        assert set(RestaurantStatusUpdate.model_fields) == {"is_active"}

    def test_status_field_required(self):
        assert RestaurantStatusUpdate.model_fields["is_active"].is_required()

    def test_status_field_annotation(self):
        assert RestaurantStatusUpdate.model_fields["is_active"].annotation is bool

    @pytest.mark.parametrize(
        ("key", "expected"),
        (
            ("strict", True),
            ("extra", "forbid"),
            ("frozen", True),
        ),
    )
    def test_status_configuration(self, key, expected):
        assert RestaurantStatusUpdate.model_config[key] == expected

    def test_status_orm_compatibility(self):
        column = Restaurant.__table__.columns["is_active"]

        assert column.nullable is False

    def test_missing_status_rejected(self):
        with pytest.raises(ValidationError) as exc:
            RestaurantStatusUpdate.model_validate({})

        assert_field_error(exc, "is_active")


# ============================================================
# 20. STATUS VALIDATION
# ============================================================


class TestRestaurantStatusUpdateValidation:
    """Verify strict activation request validation."""

    @pytest.mark.parametrize("value", (True, False))
    def test_valid_status(self, value):
        update = RestaurantStatusUpdate(is_active=value)

        assert update.is_active is value
        assert update.to_update_dict() == {"is_active": value}

    @pytest.mark.parametrize(
        "value",
        INVALID_BOOLEAN_VALUES,
    )
    def test_invalid_status(self, value):
        with pytest.raises(ValidationError) as exc:
            RestaurantStatusUpdate(is_active=value)

        assert_field_error(exc, "is_active")

    @pytest.mark.parametrize(
        "value",
        (None, [], "true", True, 123),
    )
    def test_invalid_top_level_request(self, value):
        with pytest.raises(ValidationError):
            RestaurantStatusUpdate.model_validate(value)

    @pytest.mark.parametrize(
        "field",
        sorted((set(PROTECTED_FIELDS) | UPDATE_FIELDS) - {"is_active"}),
    )
    def test_unrelated_field_rejected(self, field):
        payload = {
            "is_active": True,
            field: "unexpected",
        }

        with pytest.raises(ValidationError) as exc:
            RestaurantStatusUpdate.model_validate(payload)

        assert any(
            error["loc"] == (field,) and error["type"] == "extra_forbidden"
            for error in exc.value.errors()
        )


# ============================================================
# 21. STATUS SERIALIZATION AND IMMUTABILITY
# ============================================================


class TestRestaurantStatusUpdateSerialization:
    """Verify activation serialization and immutability."""

    @pytest.mark.parametrize("value", (True, False))
    def test_python_serialization(self, value):
        update = RestaurantStatusUpdate(is_active=value)

        assert update.model_dump(mode="python") == {"is_active": value}

    @pytest.mark.parametrize("value", (True, False))
    def test_json_serialization(self, value):
        update = RestaurantStatusUpdate(is_active=value)

        assert update.model_dump(mode="json") == {"is_active": value}

    @pytest.mark.parametrize("value", (True, False))
    def test_json_round_trip(self, value):
        update = RestaurantStatusUpdate(is_active=value)

        restored = RestaurantStatusUpdate.model_validate_json(update.model_dump_json())

        assert restored == update

    @pytest.mark.parametrize(
        "payload",
        (
            "{}",
            '{"is_active": null}',
            '{"is_active": "true"}',
            '{"is_active": "false"}',
            '{"is_active": 1}',
            '{"is_active": 0}',
            '{"is_active": 1.0}',
            '{"is_active": 0.0}',
            '{"is_active": []}',
            '{"is_active": {}}',
            '{"is_active": true, "role": "owner"}',
            '{"is_active": false, "tax_rate": 18}',
            "null",
            "[]",
            "true",
            '{"is_active":',
        ),
    )
    def test_invalid_json_request(self, payload):
        with pytest.raises(ValidationError):
            RestaurantStatusUpdate.model_validate_json(payload)

    @pytest.mark.parametrize("value", (True, False))
    def test_immutable_status(self, value):
        update = RestaurantStatusUpdate(is_active=value)

        with pytest.raises(ValidationError) as exc:
            update.is_active = not value

        assert any(error["type"] == "frozen_instance" for error in exc.value.errors())

    def test_independent_update_dictionary(self):
        update = RestaurantStatusUpdate(is_active=True)

        result = update.to_update_dict()
        result["is_active"] = False

        assert update.is_active is True


# ============================================================
# 22. JSON SCHEMA CONTRACTS
# ============================================================


class TestRestaurantSettingsJSONSchema:
    """Verify validation and serialization contracts."""

    @pytest.mark.parametrize(
        "mode",
        ("validation", "serialization"),
    )
    def test_response_contract(self, mode):
        schema = RestaurantSettingsResponse.model_json_schema(mode=mode)

        assert schema["type"] == "object"
        assert schema["additionalProperties"] is False

        assert set(schema["properties"]) == RESPONSE_FIELDS
        assert set(schema["required"]) == RESPONSE_FIELDS

    @pytest.mark.parametrize(
        "mode",
        ("validation", "serialization"),
    )
    def test_update_contract(self, mode):
        schema = RestaurantSettingsUpdate.model_json_schema(mode=mode)

        assert schema["type"] == "object"
        assert schema["additionalProperties"] is False
        assert schema["minProperties"] == 1
        assert not schema.get("required")

        assert set(schema["properties"]) == UPDATE_FIELDS

    @pytest.mark.parametrize(
        "mode",
        ("validation", "serialization"),
    )
    def test_status_contract(self, mode):
        schema = RestaurantStatusUpdate.model_json_schema(mode=mode)

        assert schema["type"] == "object"
        assert schema["additionalProperties"] is False
        assert schema["required"] == ["is_active"]

        assert set(schema["properties"]) == {"is_active"}

        assert schema["properties"]["is_active"]["type"] == "boolean"

    @pytest.mark.parametrize(
        "mode",
        ("validation", "serialization"),
    )
    @pytest.mark.parametrize(
        "model",
        (
            RestaurantSettingsResponse,
            RestaurantSettingsUpdate,
        ),
    )
    def test_nullable_fields(self, model, mode):
        schema = model.model_json_schema(mode=mode)

        nullable_fields = {
            name
            for name, definition in schema["properties"].items()
            if "null" in get_schema_types(definition)
        }

        assert nullable_fields == {"gstin"}

    @pytest.mark.parametrize(
        "mode",
        ("validation", "serialization"),
    )
    @pytest.mark.parametrize(
        "field",
        NON_NULLABLE_UPDATE_FIELDS,
    )
    def test_non_nullable_update_contract(
        self,
        mode,
        field,
    ):
        schema = RestaurantSettingsUpdate.model_json_schema(mode=mode)

        definition = schema["properties"][field]

        assert "null" not in get_schema_types(definition)

        assert "default" not in definition

    @pytest.mark.parametrize(
        "model",
        (
            RestaurantSettingsResponse,
            RestaurantSettingsUpdate,
        ),
    )
    def test_tax_validation_types(self, model):
        schema = model.model_json_schema(mode="validation")

        assert get_schema_types(schema["properties"]["tax_rate"]) == {
            "number",
            "string",
        }

    @pytest.mark.parametrize(
        "model",
        (
            RestaurantSettingsResponse,
            RestaurantSettingsUpdate,
        ),
    )
    def test_tax_serialization_type(self, model):
        schema = model.model_json_schema(mode="serialization")

        assert get_schema_types(schema["properties"]["tax_rate"]) == {"string"}

    @pytest.mark.parametrize(
        "mode",
        ("validation", "serialization"),
    )
    def test_response_formats(self, mode):
        schema = RestaurantSettingsResponse.model_json_schema(mode=mode)

        properties = schema["properties"]

        assert properties["id"]["format"] == "uuid"

        assert properties["updated_at"]["format"] == "date-time"

    @pytest.mark.parametrize(
        "model",
        (
            RestaurantSettingsResponse,
            RestaurantSettingsUpdate,
        ),
    )
    def test_tax_numeric_boundaries(self, model):
        schema = model.model_json_schema(mode="validation")

        definition = schema["properties"]["tax_rate"]

        numeric = next(
            item for item in definition["anyOf"] if item.get("type") == "number"
        )

        assert numeric["minimum"] == 0
        assert numeric["maximum"] == 100


# ============================================================
# 23. ORM RESPONSE COMPATIBILITY
# ============================================================


class TestRestaurantSettingsORMResponse:
    """Verify response serialization from ORM attributes."""

    def test_transient_orm_response(self, restaurant):
        response = RestaurantSettingsResponse.model_validate(restaurant)

        assert inspect(restaurant).transient
        assert response.id == restaurant.id
        assert response.country == restaurant.country
        assert response.currency == restaurant.currency
        assert response.timezone == restaurant.timezone
        assert response.gstin == restaurant.gstin
        assert response.tax_enabled is True
        assert response.tax_rate == Decimal("18.00")

    def test_unrelated_attributes_excluded(
        self,
        restaurant,
    ):
        response = RestaurantSettingsResponse.model_validate(restaurant)

        assert set(response.model_dump()) == RESPONSE_FIELDS

    def test_nullable_gstin(self, restaurant):
        restaurant.gstin = None

        response = RestaurantSettingsResponse.model_validate(restaurant)

        assert response.gstin is None

    def test_disabled_tax(self, restaurant):
        restaurant.tax_enabled = False

        response = RestaurantSettingsResponse.model_validate(restaurant)

        assert response.tax_enabled is False
        assert response.tax_rate == Decimal("18.00")

    def test_response_snapshot(self, restaurant):
        response = RestaurantSettingsResponse.model_validate(restaurant)

        restaurant.tax_rate = Decimal("5.00")

        assert response.tax_rate == Decimal("18.00")

        refreshed = RestaurantSettingsResponse.model_validate(restaurant)

        assert refreshed.tax_rate == Decimal("5.00")

    @pytest.mark.parametrize(
        ("field", "value"),
        (
            ("id", None),
            ("country", "in"),
            ("currency", "inr"),
            ("timezone", ""),
            ("gstin", "A" * 16),
            ("tax_enabled", 1),
            ("tax_rate", "18.00"),
            ("tax_rate", Decimal("101")),
            ("tax_rate", Decimal("18.555")),
            ("updated_at", datetime(2026, 1, 1)),
        ),
    )
    def test_invalid_orm_attributes(
        self,
        restaurant,
        field,
        value,
    ):
        setattr(restaurant, field, value)

        with pytest.raises(ValidationError) as exc:
            RestaurantSettingsResponse.model_validate(restaurant)

        assert_field_error(exc, field)

    def test_incomplete_orm_rejected(self):
        restaurant = Restaurant(
            name="MVR Restaurant",
            slug="mvr-restaurant",
        )

        with pytest.raises(ValidationError):
            RestaurantSettingsResponse.model_validate(restaurant)

    def test_materialized_defaults(self, restaurant):
        restaurant.tax_enabled = False
        restaurant.tax_rate = Decimal("0.00")
        restaurant.gstin = None

        response = RestaurantSettingsResponse.model_validate(restaurant)

        assert response.tax_enabled is False
        assert response.tax_rate == Decimal("0.00")
        assert response.gstin is None
        assert inspect(restaurant).transient


# ============================================================
# 24. ORM UPDATE COMPATIBILITY
# ============================================================


class TestRestaurantSettingsORMUpdate:
    """Verify partial settings application to ORM objects."""

    @pytest.mark.parametrize(
        ("payload", "expected"),
        (
            (
                {"country": "us"},
                {"country": "US"},
            ),
            (
                {"currency": "usd"},
                {"currency": "USD"},
            ),
            (
                {"timezone": "America/New_York"},
                {"timezone": "America/New_York"},
            ),
            (
                {"gstin": None},
                {"gstin": None},
            ),
            (
                {"gstin": "27abcde1234f1z5"},
                {"gstin": "27ABCDE1234F1Z5"},
            ),
            (
                {"tax_enabled": False},
                {"tax_enabled": False},
            ),
            (
                {"tax_rate": "5.50"},
                {"tax_rate": Decimal("5.50")},
            ),
            (
                {
                    "tax_enabled": False,
                    "tax_rate": "28.00",
                },
                {
                    "tax_enabled": False,
                    "tax_rate": Decimal("28.00"),
                },
            ),
        ),
    )
    def test_partial_orm_update(
        self,
        restaurant,
        payload,
        expected,
    ):
        before = snapshot(restaurant)

        update = RestaurantSettingsUpdate.model_validate(payload)

        changes = update.to_update_dict()

        assert changes == expected
        assert snapshot(restaurant) == before

        for field, value in changes.items():
            setattr(restaurant, field, value)

        after = snapshot(restaurant)

        for field, value in expected.items():
            assert after[field] == value

        for field in before:
            if field not in changes:
                assert after[field] == before[field]

        response = RestaurantSettingsResponse.model_validate(restaurant)

        for field, value in expected.items():
            assert getattr(response, field) == value

        assert inspect(restaurant).transient

    def test_disable_tax_preserves_rate(
        self,
        restaurant,
    ):
        update = RestaurantSettingsUpdate(tax_enabled=False)

        for field, value in update.to_update_dict().items():
            setattr(restaurant, field, value)

        assert restaurant.tax_enabled is False
        assert restaurant.tax_rate == Decimal("18.00")

    def test_rate_update_preserves_disabled_status(
        self,
        restaurant,
    ):
        restaurant.tax_enabled = False

        update = RestaurantSettingsUpdate(tax_rate="5.00")

        for field, value in update.to_update_dict().items():
            setattr(restaurant, field, value)

        assert restaurant.tax_enabled is False
        assert restaurant.tax_rate == Decimal("5.00")

    def test_country_update_preserves_region_settings(
        self,
        restaurant,
    ):
        update = RestaurantSettingsUpdate(country="US")

        for field, value in update.to_update_dict().items():
            setattr(restaurant, field, value)

        assert restaurant.country == "US"
        assert restaurant.currency == "INR"
        assert restaurant.timezone == "Asia/Kolkata"


# ============================================================
# 25. STATUS ORM ISOLATION
# ============================================================


class TestRestaurantStatusORMIsolation:
    """Verify activation changes preserve unrelated fields."""

    @pytest.mark.parametrize("status", (True, False))
    def test_status_update_isolation(
        self,
        restaurant,
        status,
    ):
        before = snapshot(restaurant)

        original_settings = RestaurantSettingsResponse.model_validate(restaurant)

        update = RestaurantStatusUpdate(is_active=status)

        assert snapshot(restaurant) == before

        for field, value in update.to_update_dict().items():
            setattr(restaurant, field, value)

        after = snapshot(restaurant)

        assert restaurant.is_active is status

        for field in before:
            if field != "is_active":
                assert after[field] == before[field]

        profile = RestaurantResponse.model_validate(restaurant)

        assert profile.is_active is status

        settings = RestaurantSettingsResponse.model_validate(restaurant)

        assert settings == original_settings
        assert inspect(restaurant).transient

    def test_deactivation_and_reactivation(
        self,
        restaurant,
    ):
        original_id = restaurant.id

        for status in (False, True, False, True):
            update = RestaurantStatusUpdate(is_active=status)

            for field, value in update.to_update_dict().items():
                setattr(restaurant, field, value)

            assert restaurant.is_active is status

        assert restaurant.id == original_id
        assert restaurant.tax_rate == Decimal("18.00")
        assert restaurant.is_active is True

    def test_repeated_status_request(
        self,
        restaurant,
    ):
        before = snapshot(restaurant)

        update = RestaurantStatusUpdate(is_active=True)

        for field, value in update.to_update_dict().items():
            setattr(restaurant, field, value)

        assert snapshot(restaurant) == before


# ============================================================
# 26. CROSS-SCHEMA PROTECTION
# ============================================================


class TestRestaurantSettingsCrossSchemaProtection:
    """Verify separation of profile, settings and status."""

    @pytest.mark.parametrize(
        ("model", "payload"),
        (
            (
                RestaurantSettingsUpdate,
                {"is_active": False},
            ),
            (
                RestaurantUpdate,
                {"is_active": False},
            ),
            (
                RestaurantUpdate,
                {"tax_enabled": True},
            ),
            (
                RestaurantUpdate,
                {"tax_rate": "18.00"},
            ),
            (
                RestaurantSettingsUpdate,
                {"operating_hours": {}},
            ),
            (
                RestaurantStatusUpdate,
                {
                    "is_active": True,
                    "tax_rate": "18.00",
                },
            ),
            (
                RestaurantStatusUpdate,
                {
                    "is_active": True,
                    "tax_enabled": False,
                },
            ),
            (
                RestaurantStatusUpdate,
                {
                    "is_active": True,
                    "country": "US",
                },
            ),
        ),
    )
    def test_cross_schema_protected_fields(
        self,
        model,
        payload,
    ):
        with pytest.raises(ValidationError) as exc:
            model.model_validate(payload)

        assert any(error["type"] == "extra_forbidden" for error in exc.value.errors())

    def test_shared_regional_fields_consistent(self):
        payload = {
            "country": " in ",
            "currency": " inr ",
            "timezone": " Asia/Kolkata ",
            "gstin": "37abcde1234f1z5",
        }

        profile_update = RestaurantUpdate.model_validate(payload)

        settings_update = RestaurantSettingsUpdate.model_validate(payload)

        assert profile_update.to_update_dict() == settings_update.to_update_dict()
