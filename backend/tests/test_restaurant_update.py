"""Comprehensive automated tests for RestaurantUpdate."""

import json

import pytest
from pydantic import ValidationError

from app.db.models import Restaurant
from app.schemas.restaurant import (
    RestaurantCreate,
    RestaurantUpdate,
)

pytestmark = pytest.mark.unit


# ============================================================
# TEST CONSTANTS
# ============================================================

VALID_PAYLOAD = {
    "name": "MVR Restaurant",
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
}

EXPECTED_FIELDS = set(VALID_PAYLOAD)

NON_NULLABLE_FIELDS = (
    "name",
    "country",
    "currency",
    "timezone",
)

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

PROTECTED_FIELDS = (
    "id",
    "slug",
    "restaurant_id",
    "user_id",
    "owner_id",
    "role",
    "is_active",
    "created_at",
    "updated_at",
    "tax_enabled",
    "tax_rate",
    "operating_hours",
    "unknown_field",
)

TEXT_LIMITS = (
    ("description", 2000),
    ("address_line_1", 255),
    ("address_line_2", 255),
    ("city", 100),
    ("state", 100),
    ("postal_code", 20),
)

FIELD_LIMITS = {
    "name": 150,
    "description": 2000,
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
    "logo_url": 2083,
}


@pytest.fixture
def valid_payload():
    """Return an independent valid restaurant payload."""

    return VALID_PAYLOAD.copy()


# ============================================================
# 1. SCHEMA STRUCTURE
# ============================================================


class TestRestaurantUpdateStructure:
    def test_exact_fields(self):
        assert set(RestaurantUpdate.model_fields) == EXPECTED_FIELDS

    def test_field_count(self):
        assert len(RestaurantUpdate.model_fields) == 14

    def test_matches_create_schema(self):
        assert set(RestaurantUpdate.model_fields) == set(RestaurantCreate.model_fields)

    def test_all_fields_omittable(self):
        assert not any(
            field.is_required() for field in RestaurantUpdate.model_fields.values()
        )

    @pytest.mark.parametrize(
        ("setting", "expected"),
        [
            ("extra", "forbid"),
            ("strict", True),
            ("validate_default", False),
        ],
    )
    def test_configuration(self, setting, expected):
        assert RestaurantUpdate.model_config[setting] == expected

    def test_empty_request_rejected(self):
        with pytest.raises(ValidationError) as exc:
            RestaurantUpdate.model_validate({})

        assert any(
            error["loc"] == () and error["type"] == "value_error"
            for error in exc.value.errors()
        )


# ============================================================
# 2. PARTIAL UPDATE VALIDATION
# ============================================================


class TestRestaurantUpdatePartialFields:
    @pytest.mark.parametrize(
        ("field", "value"),
        list(VALID_PAYLOAD.items()),
    )
    def test_single_field_update(self, field, value):
        update = RestaurantUpdate.model_validate({field: value})

        assert update.to_update_dict() == {field: value}

        assert update.model_fields_set == {field}

    @pytest.mark.parametrize(
        ("field", "value"),
        list(VALID_PAYLOAD.items()),
    )
    def test_omitted_fields_preserved(self, field, value):
        update = RestaurantUpdate.model_validate({field: value})

        result = update.to_update_dict()

        assert set(result) == {field}
        assert result[field] == value

    def test_multiple_fields(self):
        update = RestaurantUpdate(
            name="MVR Grand Restaurant",
            city="Hyderabad",
            email="orders@example.com",
        )

        assert update.to_update_dict() == {
            "name": "MVR Grand Restaurant",
            "city": "Hyderabad",
            "email": "orders@example.com",
        }

    def test_complete_payload(self, valid_payload):
        update = RestaurantUpdate.model_validate(valid_payload)

        assert update.to_update_dict() == valid_payload
        assert update.model_fields_set == EXPECTED_FIELDS

    def test_no_regional_defaults(self):
        update = RestaurantUpdate(city="Hyderabad")

        assert update.country is None
        assert update.currency is None
        assert update.timezone is None

        assert update.to_update_dict() == {"city": "Hyderabad"}

    def test_original_input_unchanged(self):
        payload = {
            "name": "  MVR Restaurant  ",
            "country": " in ",
        }

        original = payload.copy()

        RestaurantUpdate.model_validate(payload)

        assert payload == original


# ============================================================
# 3. NULLABLE FIELD VALIDATION
# ============================================================


class TestRestaurantUpdateNullableFields:
    @pytest.mark.parametrize("field", NULLABLE_FIELDS)
    def test_explicit_null(self, field):
        update = RestaurantUpdate.model_validate({field: None})

        assert update.to_update_dict() == {field: None}

        assert update.model_fields_set == {field}

    @pytest.mark.parametrize("field", NULLABLE_FIELDS)
    @pytest.mark.parametrize(
        "value",
        ["", " ", "   ", "\t\n"],
    )
    def test_blank_values(self, field, value):
        update = RestaurantUpdate.model_validate({field: value})

        assert update.to_update_dict() == {field: None}

    @pytest.mark.parametrize("field", NULLABLE_FIELDS)
    @pytest.mark.parametrize(
        "value",
        [123, True, [], {}],
    )
    def test_invalid_types(self, field, value):
        with pytest.raises(ValidationError) as exc:
            RestaurantUpdate.model_validate({field: value})

        assert any(error["loc"] == (field,) for error in exc.value.errors())

    def test_clear_all_nullable_fields(self):
        payload = dict.fromkeys(NULLABLE_FIELDS)

        update = RestaurantUpdate.model_validate(payload)

        assert update.to_update_dict() == payload

    def test_mixed_null_and_non_null(self):
        update = RestaurantUpdate(
            name="MVR Restaurant",
            email=None,
            phone=None,
        )

        assert update.to_update_dict() == {
            "name": "MVR Restaurant",
            "email": None,
            "phone": None,
        }


# ============================================================
# 4. NON-NULLABLE FIELD VALIDATION
# ============================================================


class TestRestaurantUpdateNonNullableFields:
    @pytest.mark.parametrize(
        "field",
        NON_NULLABLE_FIELDS,
    )
    def test_explicit_null_rejected(self, field):
        with pytest.raises(ValidationError) as exc:
            RestaurantUpdate.model_validate({field: None})

        assert any(error["loc"] == (field,) for error in exc.value.errors())

    @pytest.mark.parametrize(
        "field",
        NON_NULLABLE_FIELDS,
    )
    @pytest.mark.parametrize(
        "value",
        ["", " ", "\t\n", 123, True, [], {}],
    )
    def test_invalid_values(self, field, value):
        with pytest.raises(ValidationError) as exc:
            RestaurantUpdate.model_validate({field: value})

        assert any(error["loc"] == (field,) for error in exc.value.errors())

    @pytest.mark.parametrize(
        "field",
        NON_NULLABLE_FIELDS,
    )
    def test_omission_allowed(self, field):
        update = RestaurantUpdate(city="Hyderabad")

        assert field not in update.to_update_dict()


# ============================================================
# 5. RESTAURANT NAME VALIDATION
# ============================================================


class TestRestaurantUpdateName:
    @pytest.mark.parametrize(
        ("value", "expected"),
        [
            ("AB", "AB"),
            ("A" * 150, "A" * 150),
            ("  MVR Restaurant  ", "MVR Restaurant"),
            ("Cafe & Bistro", "Cafe & Bistro"),
            ("Café Restaurant", "Café Restaurant"),
            ("రుచికరమైన రెస్టారెంట్", "రుచికరమైన రెస్టారెంట్"),
        ],
    )
    def test_valid_names(self, value, expected):
        update = RestaurantUpdate(name=value)

        assert update.name == expected

    @pytest.mark.parametrize(
        "value",
        [
            "A",
            " A ",
            "A" * 151,
            "Restaurant\x00Name",
            "Restaurant\nName",
            "Restaurant\tName",
            "Restaurant\rName",
        ],
    )
    def test_invalid_names(self, value):
        with pytest.raises(ValidationError):
            RestaurantUpdate(name=value)


# ============================================================
# 6. TEXT FIELD VALIDATION
# ============================================================


class TestRestaurantUpdateTextFields:
    @pytest.mark.parametrize(
        ("field", "limit"),
        TEXT_LIMITS,
    )
    def test_maximum_length(self, field, limit):
        value = "A" * limit

        update = RestaurantUpdate.model_validate({field: value})

        assert getattr(update, field) == value

    @pytest.mark.parametrize(
        ("field", "limit"),
        TEXT_LIMITS,
    )
    def test_excessive_length(self, field, limit):
        with pytest.raises(ValidationError):
            RestaurantUpdate.model_validate({field: "A" * (limit + 1)})

    @pytest.mark.parametrize(
        ("field", "limit"),
        TEXT_LIMITS,
    )
    def test_trim_before_validation(self, field, limit):
        value = "A" * limit

        update = RestaurantUpdate.model_validate({field: f"  {value}  "})

        assert getattr(update, field) == value

    @pytest.mark.parametrize(
        ("field", "limit"),
        TEXT_LIMITS,
    )
    def test_null_character_rejected(self, field, limit):
        with pytest.raises(ValidationError):
            RestaurantUpdate.model_validate({field: "A\x00B"})

    def test_postal_code_leading_zero(self):
        update = RestaurantUpdate(postal_code="00123")

        assert update.postal_code == "00123"

    def test_multiline_description(self):
        value = "Family restaurant\nOpen every day."

        update = RestaurantUpdate(description=value)

        assert update.description == value


# ============================================================
# 7. EMAIL VALIDATION
# ============================================================


class TestRestaurantUpdateEmail:
    @pytest.mark.parametrize(
        ("value", "expected"),
        [
            (
                "orders@example.com",
                "orders@example.com",
            ),
            (
                "  orders@EXAMPLE.COM  ",
                "orders@example.com",
            ),
            (
                "orders+food@example.com",
                "orders+food@example.com",
            ),
            (
                "Orders@EXAMPLE.COM",
                "Orders@example.com",
            ),
        ],
    )
    def test_valid_email(self, value, expected):
        update = RestaurantUpdate(email=value)

        assert update.email == expected

    @pytest.mark.parametrize(
        "value",
        [
            "invalid-email",
            "orders@",
            "@example.com",
            "orders@@example.com",
            "orders@example",
            "orders\x00@example.com",
            "a" * 256 + "@example.com",
        ],
    )
    def test_invalid_email(self, value):
        with pytest.raises(ValidationError):
            RestaurantUpdate(email=value)


# ============================================================
# 8. PHONE VALIDATION
# ============================================================


class TestRestaurantUpdatePhone:
    @pytest.mark.parametrize(
        ("value", "expected"),
        [
            (
                "+919876543210",
                "+919876543210",
            ),
            (
                "+91 98765 43210",
                "+919876543210",
            ),
            (
                "+12025550123",
                "+12025550123",
            ),
            (
                "+442079460958",
                "+442079460958",
            ),
        ],
    )
    def test_international_phone(self, value, expected):
        update = RestaurantUpdate(phone=value)

        assert update.to_update_dict() == {"phone": expected}

    @pytest.mark.parametrize(
        ("phone", "country", "expected"),
        [
            (
                "9876543210",
                "IN",
                "+919876543210",
            ),
            (
                "98765 43210",
                " in ",
                "+919876543210",
            ),
            (
                "2025550123",
                "US",
                "+12025550123",
            ),
            (
                "020 7946 0958",
                "GB",
                "+442079460958",
            ),
        ],
    )
    def test_national_phone(self, phone, country, expected):
        update = RestaurantUpdate(
            phone=phone,
            country=country,
        )

        assert update.to_update_dict() == {
            "phone": expected,
            "country": country.strip().upper(),
        }

    @pytest.mark.parametrize(
        "phone",
        [
            "9876543210",
            "2025550123",
            "02079460958",
        ],
    )
    def test_missing_country(self, phone):
        with pytest.raises(ValidationError) as exc:
            RestaurantUpdate(phone=phone)

        assert any(
            error["loc"] == () and "Country is required" in error["msg"]
            for error in exc.value.errors()
        )

    @pytest.mark.parametrize(
        ("phone", "country"),
        [
            ("12345", "IN"),
            ("invalid-phone", "IN"),
            ("+999123456789", "IN"),
            ("+910000000000", "IN"),
            ("+91", "IN"),
            ("+919876543210 ext 123", "IN"),
            ("9876543210", "AQ"),
        ],
    )
    def test_invalid_phone(self, phone, country):
        with pytest.raises(ValidationError) as exc:
            RestaurantUpdate(
                phone=phone,
                country=country,
            )

        assert any(error["loc"] == () for error in exc.value.errors())

    def test_excessive_phone_length(self):
        with pytest.raises(ValidationError):
            RestaurantUpdate(phone="+" + "1" * 31)

    def test_country_only(self):
        update = RestaurantUpdate(country="gb")

        assert update.to_update_dict() == {"country": "GB"}

    def test_country_and_null_phone(self):
        update = RestaurantUpdate(
            country="US",
            phone=None,
        )

        assert update.to_update_dict() == {
            "country": "US",
            "phone": None,
        }

    def test_international_phone_different_country(self):
        update = RestaurantUpdate(
            phone="+12025550123",
            country="IN",
        )

        assert update.phone == "+12025550123"
        assert update.country == "IN"

    def test_international_phone_unsupported_region(self):
        update = RestaurantUpdate(
            phone="+919876543210",
            country="AQ",
        )

        assert update.phone == "+919876543210"

    def test_invalid_country(self):
        with pytest.raises(ValidationError) as exc:
            RestaurantUpdate(
                phone="9876543210",
                country="ZZ",
            )

        assert any(error["loc"] == ("country",) for error in exc.value.errors())


# ============================================================
# 9. REGIONAL CONFIGURATION
# ============================================================


class TestRestaurantUpdateRegionalFields:
    @pytest.mark.parametrize(
        ("field", "value", "expected"),
        [
            ("country", " in ", "IN"),
            ("country", "us", "US"),
            ("country", "gb", "GB"),
            ("country", "AE", "AE"),
            ("currency", " inr ", "INR"),
            ("currency", "usd", "USD"),
            ("currency", "eur", "EUR"),
            ("currency", "GBP", "GBP"),
            (
                "timezone",
                " Asia/Kolkata ",
                "Asia/Kolkata",
            ),
            (
                "timezone",
                "America/New_York",
                "America/New_York",
            ),
            (
                "timezone",
                "Europe/London",
                "Europe/London",
            ),
            ("timezone", "UTC", "UTC"),
        ],
    )
    def test_valid_values(self, field, value, expected):
        update = RestaurantUpdate.model_validate({field: value})

        assert update.to_update_dict() == {field: expected}

    @pytest.mark.parametrize(
        ("field", "value"),
        [
            ("country", "ZZ"),
            ("country", "IND"),
            ("country", "I"),
            ("country", "UK"),
            ("country", "12"),
            ("currency", "ZZZ"),
            ("currency", "IN"),
            ("currency", "INRR"),
            ("currency", "123"),
            ("currency", "₹"),
            ("timezone", "Invalid/Timezone"),
            ("timezone", "../UTC"),
            ("timezone", "/UTC"),
            ("timezone", "+05:30"),
            ("timezone", "A" * 101),
        ],
    )
    def test_invalid_values(self, field, value):
        with pytest.raises(ValidationError) as exc:
            RestaurantUpdate.model_validate({field: value})

        assert any(error["loc"] == (field,) for error in exc.value.errors())

    def test_country_independent(self):
        update = RestaurantUpdate(country="US")

        assert "currency" not in update.to_update_dict()
        assert "timezone" not in update.to_update_dict()

    def test_currency_independent(self):
        update = RestaurantUpdate(currency="USD")

        assert "country" not in update.to_update_dict()
        assert "timezone" not in update.to_update_dict()

    def test_timezone_independent(self):
        update = RestaurantUpdate(timezone="UTC")

        assert "country" not in update.to_update_dict()
        assert "currency" not in update.to_update_dict()


# ============================================================
# 10. GSTIN VALIDATION
# ============================================================


class TestRestaurantUpdateGSTIN:
    @pytest.mark.parametrize(
        "value",
        [
            "37ABCDE1234F1Z5",
            "37abcde1234f1z5",
            "  37ABCDE1234F1Z5  ",
        ],
    )
    def test_valid_gstin(self, value):
        update = RestaurantUpdate(gstin=value)

        assert update.gstin == "37ABCDE1234F1Z5"

    @pytest.mark.parametrize(
        "value",
        [
            "INVALID",
            "37ABCDE1234F1Z",
            "37ABCDE1234F1Z55",
            "AAABCDE1234F1Z5",
            "37ABCDE1234F0Z5",
            "37ABCDE1234F1A5",
            "37ABCDE1234F1Z!",
        ],
    )
    def test_invalid_gstin(self, value):
        with pytest.raises(ValidationError):
            RestaurantUpdate(gstin=value)


# ============================================================
# 11. LOGO URL VALIDATION
# ============================================================


class TestRestaurantUpdateLogoURL:
    @pytest.mark.parametrize(
        ("value", "expected"),
        [
            (
                "https://example.com/logo.png",
                "https://example.com/logo.png",
            ),
            (
                "http://example.com/logo.png",
                "http://example.com/logo.png",
            ),
            (
                "https://example.com",
                "https://example.com/",
            ),
            (
                "  https://EXAMPLE.COM/logo.png  ",
                "https://example.com/logo.png",
            ),
        ],
    )
    def test_valid_url(self, value, expected):
        update = RestaurantUpdate(logo_url=value)

        assert update.logo_url == expected

    @pytest.mark.parametrize(
        "value",
        [
            "invalid-url",
            "example.com/logo.png",
            "ftp://example.com/logo.png",
            "file:///logo.png",
            "javascript:alert(1)",
            "data:image/png;base64,AAAA",
            "https://",
            "https://user:password@example.com/logo.png",
            "https://user@example.com/logo.png",
            "https://example.com/\x00logo.png",
            "https://example.com/" + "a" * 2100,
        ],
    )
    def test_invalid_url(self, value):
        with pytest.raises(ValidationError):
            RestaurantUpdate(logo_url=value)


# ============================================================
# 12. PROTECTED FIELD VALIDATION
# ============================================================


class TestRestaurantUpdateProtectedFields:
    @pytest.mark.parametrize(
        "field",
        PROTECTED_FIELDS,
    )
    @pytest.mark.parametrize(
        "value",
        ["unexpected", None],
    )
    def test_protected_field_rejected(self, field, value):
        with pytest.raises(ValidationError) as exc:
            RestaurantUpdate.model_validate(
                {
                    "name": "MVR Restaurant",
                    field: value,
                }
            )

        assert any(
            error["type"] == "extra_forbidden" and error["loc"] == (field,)
            for error in exc.value.errors()
        )

    def test_multiple_protected_fields(self):
        payload = {
            "name": "MVR Restaurant",
            "slug": "custom-slug",
            "role": "owner",
            "is_active": False,
            "tax_enabled": True,
        }

        with pytest.raises(ValidationError) as exc:
            RestaurantUpdate.model_validate(payload)

        rejected = {
            error["loc"][0]
            for error in exc.value.errors()
            if error["type"] == "extra_forbidden"
        }

        assert rejected == {
            "slug",
            "role",
            "is_active",
            "tax_enabled",
        }


# ============================================================
# 13. SERIALIZATION
# ============================================================


class TestRestaurantUpdateSerialization:
    def test_exact_update_dictionary(self):
        update = RestaurantUpdate(
            name="MVR Restaurant",
            email=None,
        )

        assert update.to_update_dict() == {
            "name": "MVR Restaurant",
            "email": None,
        }

    @pytest.mark.parametrize(
        "mode",
        ["python", "json"],
    )
    def test_model_dump(self, mode):
        update = RestaurantUpdate(
            city="Hyderabad",
            email=None,
        )

        assert (
            update.model_dump(
                mode=mode,
                exclude_unset=True,
            )
            == update.to_update_dict()
        )

    def test_json_string(self):
        update = RestaurantUpdate(
            city="Hyderabad",
            email=None,
        )

        result = json.loads(update.model_dump_json(exclude_unset=True))

        assert result == {
            "city": "Hyderabad",
            "email": None,
        }

    def test_json_round_trip(self):
        original = RestaurantUpdate(
            name="MVR Restaurant",
            email=None,
        )

        restored = RestaurantUpdate.model_validate_json(
            original.model_dump_json(exclude_unset=True)
        )

        assert restored.to_update_dict() == (original.to_update_dict())

        assert restored.model_fields_set == (original.model_fields_set)

    def test_json_explicit_null(self):
        update = RestaurantUpdate.model_validate_json('{"email": null}')

        assert update.to_update_dict() == {"email": None}

    def test_empty_json_rejected(self):
        with pytest.raises(ValidationError):
            RestaurantUpdate.model_validate_json("{}")

    def test_invalid_json_rejected(self):
        with pytest.raises(ValidationError):
            RestaurantUpdate.model_validate_json('{"city": "Hyderabad"')

    @pytest.mark.parametrize(
        "value",
        [[], "restaurant", 123, True, None],
    )
    def test_non_object_json_rejected(self, value):
        with pytest.raises(ValidationError):
            RestaurantUpdate.model_validate_json(json.dumps(value))

    def test_numeric_phone_rejected(self):
        with pytest.raises(ValidationError):
            RestaurantUpdate.model_validate_json('{"phone": 9876543210}')

    def test_independent_dictionary(self):
        update = RestaurantUpdate(city="Hyderabad")

        payload = update.to_update_dict()
        payload["city"] = "Mumbai"

        assert update.city == "Hyderabad"

    def test_repeated_serialization(self):
        update = RestaurantUpdate(
            city="Hyderabad",
            email=None,
        )

        assert update.to_update_dict() == (update.to_update_dict())

    def test_protected_fields_not_serialized(self):
        update = RestaurantUpdate(name="MVR Restaurant")

        assert not set(PROTECTED_FIELDS).intersection(update.to_update_dict())


# ============================================================
# 14. JSON SCHEMA CONTRACT
# ============================================================


class TestRestaurantUpdateJSONSchema:
    def test_schema_title(self):
        schema = RestaurantUpdate.model_json_schema()

        assert schema["title"] == "RestaurantUpdate"

    def test_schema_type(self):
        schema = RestaurantUpdate.model_json_schema()

        assert schema["type"] == "object"

    def test_minimum_properties(self):
        schema = RestaurantUpdate.model_json_schema()

        assert schema["minProperties"] == 1

    def test_additional_properties(self):
        schema = RestaurantUpdate.model_json_schema()

        assert schema["additionalProperties"] is False

    def test_no_required_fields(self):
        schema = RestaurantUpdate.model_json_schema()

        assert not schema.get("required", [])

    def test_exact_properties(self):
        schema = RestaurantUpdate.model_json_schema()

        assert set(schema["properties"]) == EXPECTED_FIELDS

    @pytest.mark.parametrize(
        "field",
        NON_NULLABLE_FIELDS,
    )
    def test_non_nullable_fields(self, field):
        schema = RestaurantUpdate.model_json_schema()
        definition = schema["properties"][field]

        assert definition["type"] == "string"
        assert "anyOf" not in definition
        assert "default" not in definition

    @pytest.mark.parametrize(
        "field",
        NULLABLE_FIELDS,
    )
    def test_nullable_fields(self, field):
        schema = RestaurantUpdate.model_json_schema()
        definition = schema["properties"][field]

        assert any(item.get("type") == "null" for item in definition["anyOf"])

        assert definition["default"] is None

    @pytest.mark.parametrize(
        ("field", "maximum"),
        list(FIELD_LIMITS.items()),
    )
    def test_maximum_length(self, field, maximum):
        schema = RestaurantUpdate.model_json_schema()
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
            ("country", 2),
            ("currency", 3),
        ],
    )
    def test_minimum_length(self, field, minimum):
        schema = RestaurantUpdate.model_json_schema()

        assert schema["properties"][field]["minLength"] == minimum

    def test_repeated_schema_generation(self):
        assert (
            RestaurantUpdate.model_json_schema() == RestaurantUpdate.model_json_schema()
        )

    def test_create_schema_unchanged(self):
        schema = RestaurantCreate.model_json_schema()

        assert schema["required"] == ["name"]
        assert "minProperties" not in schema

        assert schema["properties"]["country"]["default"] == "IN"

        assert schema["properties"]["currency"]["default"] == "INR"


# ============================================================
# 15. SQLALCHEMY ORM COMPATIBILITY
# ============================================================


class TestRestaurantUpdateORMCompatibility:
    def test_all_fields_exist_in_orm(self):
        columns = set(Restaurant.__table__.columns.keys())

        assert EXPECTED_FIELDS.issubset(columns)

    @pytest.mark.parametrize(
        "field",
        NULLABLE_FIELDS,
    )
    def test_nullable_columns(self, field):
        column = Restaurant.__table__.columns[field]

        assert column.nullable is True

    @pytest.mark.parametrize(
        "field",
        NON_NULLABLE_FIELDS,
    )
    def test_non_nullable_columns(self, field):
        column = Restaurant.__table__.columns[field]

        assert column.nullable is False

    def test_partial_update(self, valid_payload):
        restaurant = Restaurant(
            **valid_payload,
            slug="mvr-restaurant",
        )

        update = RestaurantUpdate(name="MVR Grand Restaurant")

        for field, value in update.to_update_dict().items():
            setattr(restaurant, field, value)

        assert restaurant.name == "MVR Grand Restaurant"

        for field in EXPECTED_FIELDS - {"name"}:
            assert getattr(restaurant, field) == (valid_payload[field])

        assert restaurant.slug == "mvr-restaurant"

    @pytest.mark.parametrize(
        "field",
        NULLABLE_FIELDS,
    )
    def test_clear_nullable_column(
        self,
        valid_payload,
        field,
    ):
        restaurant = Restaurant(
            **valid_payload,
            slug="mvr-restaurant",
        )

        update = RestaurantUpdate.model_validate({field: None})

        for key, value in update.to_update_dict().items():
            setattr(restaurant, key, value)

        assert getattr(restaurant, field) is None

        for omitted in EXPECTED_FIELDS - {field}:
            assert getattr(restaurant, omitted) == (valid_payload[omitted])

    def test_preserve_system_fields(self, valid_payload):
        restaurant = Restaurant(
            **valid_payload,
            slug="mvr-restaurant",
            is_active=True,
        )

        update = RestaurantUpdate(
            name="MVR Grand Restaurant",
            email=None,
            city="Hyderabad",
        )

        for field, value in update.to_update_dict().items():
            setattr(restaurant, field, value)

        assert restaurant.name == "MVR Grand Restaurant"
        assert restaurant.email is None
        assert restaurant.city == "Hyderabad"

        assert restaurant.slug == "mvr-restaurant"
        assert restaurant.is_active is True
        assert restaurant.country == "IN"
        assert restaurant.currency == "INR"
        assert restaurant.timezone == "Asia/Kolkata"
