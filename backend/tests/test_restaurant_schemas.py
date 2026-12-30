"""Automated tests for restaurant management Pydantic schemas."""

import json

import pytest
from pydantic import ValidationError

from app.db.models import Restaurant
from app.schemas.restaurant import (
    RestaurantCreate,
    RestaurantUpdate,
)

pytestmark = pytest.mark.unit


EXPECTED_FIELDS = {
    "name",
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
}


OPTIONAL_FIELDS = (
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


TEXT_FIELD_LIMITS = (
    ("description", 2000),
    ("address_line_1", 255),
    ("address_line_2", 255),
    ("city", 100),
    ("state", 100),
    ("postal_code", 20),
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


# ============================================================
# SHARED TEST FIXTURES
# ============================================================


@pytest.fixture
def valid_payload():
    """Return a fresh valid restaurant creation payload."""

    return {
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


# ============================================================
# SCHEMA STRUCTURE AND CONFIGURATION
# ============================================================


class TestRestaurantCreateStructure:
    def test_exact_schema_fields(self):
        assert set(RestaurantCreate.model_fields) == EXPECTED_FIELDS

    def test_total_schema_fields(self):
        assert len(RestaurantCreate.model_fields) == 14

    def test_only_name_is_required(self):
        required = {
            name
            for name, field in RestaurantCreate.model_fields.items()
            if field.is_required()
        }

        assert required == {"name"}

    @pytest.mark.parametrize(
        ("setting", "expected"),
        [
            ("extra", "forbid"),
            ("strict", True),
            ("validate_default", True),
        ],
    )
    def test_model_configuration(self, setting, expected):
        assert RestaurantCreate.model_config[setting] == expected


# ============================================================
# MINIMAL REQUEST AND DEFAULT VALUES
# ============================================================


class TestRestaurantCreateDefaults:
    def test_minimal_valid_request(self):
        restaurant = RestaurantCreate(name="MVR Restaurant")

        assert restaurant.name == "MVR Restaurant"

    @pytest.mark.parametrize(
        ("field", "expected"),
        [
            ("country", "IN"),
            ("currency", "INR"),
            ("timezone", "Asia/Kolkata"),
        ],
    )
    def test_regional_defaults(self, field, expected):
        restaurant = RestaurantCreate(name="MVR Restaurant")

        assert getattr(restaurant, field) == expected

    @pytest.mark.parametrize("field", OPTIONAL_FIELDS)
    def test_optional_field_defaults(self, field):
        restaurant = RestaurantCreate(name="MVR Restaurant")

        assert getattr(restaurant, field) is None

    def test_missing_required_name(self):
        with pytest.raises(ValidationError) as exc:
            RestaurantCreate.model_validate({})

        assert any(
            error["loc"] == ("name",) and error["type"] == "missing"
            for error in exc.value.errors()
        )

    def test_minimal_request_fields_set(self):
        restaurant = RestaurantCreate(name="MVR Restaurant")

        assert restaurant.model_fields_set == {"name"}


# ============================================================
# COMPLETE REQUEST VALIDATION
# ============================================================


class TestRestaurantCreateCompleteRequest:
    def test_complete_valid_request(self, valid_payload):
        restaurant = RestaurantCreate.model_validate(valid_payload)

        assert restaurant.model_dump() == valid_payload

    def test_all_fields_supplied(self, valid_payload):
        restaurant = RestaurantCreate.model_validate(valid_payload)

        assert restaurant.model_fields_set == EXPECTED_FIELDS

    def test_complete_request_normalization(self):
        restaurant = RestaurantCreate(
            name="  MVR Restaurant  ",
            description="  Multi-cuisine restaurant  ",
            email="restaurant@EXAMPLE.COM",
            phone="9876543210",
            address_line_1="  MVP Colony  ",
            address_line_2="   ",
            city="  Visakhapatnam  ",
            state="  Andhra Pradesh  ",
            postal_code=" 530017 ",
            country=" in ",
            currency=" inr ",
            timezone=" Asia/Kolkata ",
            gstin="37abcde1234f1z5",
            logo_url="  https://example.com/logo.png  ",
        )

        assert restaurant.model_dump() == {
            "name": "MVR Restaurant",
            "description": "Multi-cuisine restaurant",
            "email": "restaurant@example.com",
            "phone": "+919876543210",
            "address_line_1": "MVP Colony",
            "address_line_2": None,
            "city": "Visakhapatnam",
            "state": "Andhra Pradesh",
            "postal_code": "530017",
            "country": "IN",
            "currency": "INR",
            "timezone": "Asia/Kolkata",
            "gstin": "37ABCDE1234F1Z5",
            "logo_url": "https://example.com/logo.png",
        }

    def test_input_payload_not_modified(self, valid_payload):
        valid_payload["name"] = "  MVR Restaurant  "
        original = valid_payload.copy()

        RestaurantCreate.model_validate(valid_payload)

        assert valid_payload == original


# ============================================================
# RESTAURANT NAME VALIDATION
# ============================================================


class TestRestaurantCreateName:
    @pytest.mark.parametrize(
        ("value", "expected"),
        [
            ("AB", "AB"),
            ("MVR Restaurant", "MVR Restaurant"),
            ("  MVR Restaurant  ", "MVR Restaurant"),
            ("Café & Bistro", "Café & Bistro"),
            ("రుచికరమైన రెస్టారెంట్", "రుచికరమైన రెస్టారెంట్"),
            ("Restaurant 123", "Restaurant 123"),
            ("A" * 150, "A" * 150),
            ("  " + "A" * 150 + "  ", "A" * 150),
        ],
    )
    def test_valid_names(self, value, expected):
        restaurant = RestaurantCreate(name=value)

        assert restaurant.name == expected

    @pytest.mark.parametrize(
        "value",
        [
            "",
            " ",
            "A",
            " A ",
            "A" * 151,
            "Restaurant\x00Name",
            "Restaurant\nName",
            "Restaurant\tName",
            "Restaurant\rName",
            None,
            123,
            True,
            [],
            {},
        ],
    )
    def test_invalid_names(self, value):
        with pytest.raises(ValidationError) as exc:
            RestaurantCreate(name=value)

        assert any(error["loc"] == ("name",) for error in exc.value.errors())


# ============================================================
# OPTIONAL FIELD NORMALIZATION
# ============================================================


class TestRestaurantCreateOptionalFields:
    @pytest.mark.parametrize("field", OPTIONAL_FIELDS)
    @pytest.mark.parametrize(
        "value",
        [None, "", "   ", "\t\n"],
    )
    def test_empty_optional_fields(self, field, value):
        restaurant = RestaurantCreate.model_validate(
            {
                "name": "MVR Restaurant",
                field: value,
            }
        )

        assert getattr(restaurant, field) is None

    @pytest.mark.parametrize("field", OPTIONAL_FIELDS)
    @pytest.mark.parametrize(
        "value",
        [123, True, [], {}],
    )
    def test_invalid_optional_field_types(self, field, value):
        with pytest.raises(ValidationError) as exc:
            RestaurantCreate.model_validate(
                {
                    "name": "MVR Restaurant",
                    field: value,
                }
            )

        assert any(error["loc"] == (field,) for error in exc.value.errors())


# ============================================================
# DESCRIPTION AND ADDRESS LENGTH VALIDATION
# ============================================================


class TestRestaurantCreateTextFields:
    @pytest.mark.parametrize(
        ("field", "limit"),
        TEXT_FIELD_LIMITS,
    )
    def test_exact_maximum_length(self, field, limit):
        value = "A" * limit

        restaurant = RestaurantCreate.model_validate(
            {
                "name": "MVR Restaurant",
                field: value,
            }
        )

        assert getattr(restaurant, field) == value

    @pytest.mark.parametrize(
        ("field", "limit"),
        TEXT_FIELD_LIMITS,
    )
    def test_excessive_length_rejected(self, field, limit):
        with pytest.raises(ValidationError) as exc:
            RestaurantCreate.model_validate(
                {
                    "name": "MVR Restaurant",
                    field: "A" * (limit + 1),
                }
            )

        assert any(error["loc"] == (field,) for error in exc.value.errors())

    @pytest.mark.parametrize(
        ("field", "limit"),
        TEXT_FIELD_LIMITS,
    )
    def test_length_checked_after_trimming(self, field, limit):
        value = "A" * limit

        restaurant = RestaurantCreate.model_validate(
            {
                "name": "MVR Restaurant",
                field: f"  {value}  ",
            }
        )

        assert getattr(restaurant, field) == value

    @pytest.mark.parametrize(
        ("field", "limit"),
        TEXT_FIELD_LIMITS,
    )
    def test_null_characters_rejected(self, field, limit):
        with pytest.raises(ValidationError):
            RestaurantCreate.model_validate(
                {
                    "name": "MVR Restaurant",
                    field: "A\x00B",
                }
            )

    def test_multiline_description(self):
        description = "Family restaurant\nOpen every day."

        restaurant = RestaurantCreate(
            name="MVR Restaurant",
            description=description,
        )

        assert restaurant.description == description

    def test_postal_code_preserves_leading_zero(self):
        restaurant = RestaurantCreate(
            name="MVR Restaurant",
            postal_code="00123",
        )

        assert restaurant.postal_code == "00123"


# ============================================================
# EMAIL ADDRESS VALIDATION
# ============================================================


class TestRestaurantCreateEmail:
    @pytest.mark.parametrize(
        ("value", "expected"),
        [
            (
                "restaurant@example.com",
                "restaurant@example.com",
            ),
            (
                "  restaurant@example.com  ",
                "restaurant@example.com",
            ),
            (
                "restaurant@EXAMPLE.COM",
                "restaurant@example.com",
            ),
            (
                "restaurant+orders@example.com",
                "restaurant+orders@example.com",
            ),
            (
                "Restaurant@example.com",
                "Restaurant@example.com",
            ),
        ],
    )
    def test_valid_email(self, value, expected):
        restaurant = RestaurantCreate(
            name="MVR Restaurant",
            email=value,
        )

        assert restaurant.email == expected

    @pytest.mark.parametrize(
        "value",
        [
            "invalid-email",
            "restaurant@",
            "@example.com",
            "restaurant@@example.com",
            "restaurant example@example.com",
            "restaurant@example",
            "restaurant\x00@example.com",
            "a" * 256 + "@example.com",
        ],
    )
    def test_invalid_email(self, value):
        with pytest.raises(ValidationError) as exc:
            RestaurantCreate(
                name="MVR Restaurant",
                email=value,
            )

        assert any(error["loc"] == ("email",) for error in exc.value.errors())


# ============================================================
# COUNTRY-AWARE PHONE VALIDATION
# ============================================================


class TestRestaurantCreatePhone:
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
                "+91 98765 43210",
                "IN",
                "+919876543210",
            ),
            (
                "2025550123",
                "US",
                "+12025550123",
            ),
            (
                "(202) 555-0123",
                "US",
                "+12025550123",
            ),
            (
                "020 7946 0958",
                "GB",
                "+442079460958",
            ),
            (
                "+442079460958",
                "GB",
                "+442079460958",
            ),
            (
                "+12025550123",
                "IN",
                "+12025550123",
            ),
            (
                "+919876543210",
                "AQ",
                "+919876543210",
            ),
        ],
    )
    def test_valid_phone_numbers(
        self,
        phone,
        country,
        expected,
    ):
        restaurant = RestaurantCreate(
            name="MVR Restaurant",
            phone=phone,
            country=country,
        )

        assert restaurant.phone == expected

    def test_national_phone_uses_default_country(self):
        restaurant = RestaurantCreate(
            name="MVR Restaurant",
            phone="9876543210",
        )

        assert restaurant.country == "IN"
        assert restaurant.phone == "+919876543210"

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
    def test_invalid_phone_numbers(self, phone, country):
        with pytest.raises(ValidationError) as exc:
            RestaurantCreate(
                name="MVR Restaurant",
                phone=phone,
                country=country,
            )

        # The current phone validator is a model-level validator.
        # Its validation errors therefore use an empty location.
        assert any(
            error["loc"] == () and error["type"] == "value_error"
            for error in exc.value.errors()
        )

    def test_excessive_phone_length(self):
        with pytest.raises(ValidationError) as exc:
            RestaurantCreate(
                name="MVR Restaurant",
                phone="+" + "1" * 31,
            )

        assert any(error["loc"] == ("phone",) for error in exc.value.errors())

    def test_invalid_country_rejected_before_phone_validation(self):
        with pytest.raises(ValidationError) as exc:
            RestaurantCreate(
                name="MVR Restaurant",
                country="ZZ",
                phone="9876543210",
            )

        assert any(error["loc"] == ("country",) for error in exc.value.errors())


# ============================================================
# COUNTRY VALIDATION
# ============================================================


class TestRestaurantCreateCountry:
    @pytest.mark.parametrize(
        ("value", "expected"),
        [
            ("IN", "IN"),
            ("in", "IN"),
            ("  in  ", "IN"),
            ("US", "US"),
            ("gb", "GB"),
            ("AE", "AE"),
            ("SG", "SG"),
            ("AU", "AU"),
            ("JP", "JP"),
        ],
    )
    def test_valid_country(self, value, expected):
        restaurant = RestaurantCreate(
            name="MVR Restaurant",
            country=value,
        )

        assert restaurant.country == expected

    @pytest.mark.parametrize(
        "value",
        [
            "",
            " ",
            "I",
            "IND",
            "ZZ",
            "UK",
            "12",
            "I1",
            None,
            123,
            True,
        ],
    )
    def test_invalid_country(self, value):
        with pytest.raises(ValidationError) as exc:
            RestaurantCreate(
                name="MVR Restaurant",
                country=value,
            )

        assert any(error["loc"] == ("country",) for error in exc.value.errors())


# ============================================================
# CURRENCY VALIDATION
# ============================================================


class TestRestaurantCreateCurrency:
    @pytest.mark.parametrize(
        ("value", "expected"),
        [
            ("INR", "INR"),
            ("inr", "INR"),
            ("  inr  ", "INR"),
            ("USD", "USD"),
            ("eur", "EUR"),
            ("GBP", "GBP"),
            ("AED", "AED"),
            ("SGD", "SGD"),
            ("JPY", "JPY"),
        ],
    )
    def test_valid_currency(self, value, expected):
        restaurant = RestaurantCreate(
            name="MVR Restaurant",
            currency=value,
        )

        assert restaurant.currency == expected

    @pytest.mark.parametrize(
        "value",
        [
            "",
            " ",
            "IN",
            "INRR",
            "ZZZ",
            "123",
            "US1",
            "₹",
            "$",
            None,
            123,
            True,
        ],
    )
    def test_invalid_currency(self, value):
        with pytest.raises(ValidationError) as exc:
            RestaurantCreate(
                name="MVR Restaurant",
                currency=value,
            )

        assert any(error["loc"] == ("currency",) for error in exc.value.errors())


# ============================================================
# TIMEZONE VALIDATION
# ============================================================


class TestRestaurantCreateTimezone:
    @pytest.mark.parametrize(
        ("value", "expected"),
        [
            ("Asia/Kolkata", "Asia/Kolkata"),
            ("UTC", "UTC"),
            ("Europe/London", "Europe/London"),
            ("America/New_York", "America/New_York"),
            ("Asia/Dubai", "Asia/Dubai"),
            ("Asia/Singapore", "Asia/Singapore"),
            ("Asia/Tokyo", "Asia/Tokyo"),
            ("Australia/Sydney", "Australia/Sydney"),
            ("  Asia/Kolkata  ", "Asia/Kolkata"),
        ],
    )
    def test_valid_timezone(self, value, expected):
        restaurant = RestaurantCreate(
            name="MVR Restaurant",
            timezone=value,
        )

        assert restaurant.timezone == expected

    @pytest.mark.parametrize(
        "value",
        [
            "",
            " ",
            "Invalid/Timezone",
            "Asia/InvalidCity",
            "GMT+05:30",
            "+05:30",
            "../UTC",
            "/UTC",
            "A" * 101,
            None,
            123,
            True,
        ],
    )
    def test_invalid_timezone(self, value):
        with pytest.raises(ValidationError) as exc:
            RestaurantCreate(
                name="MVR Restaurant",
                timezone=value,
            )

        assert any(error["loc"] == ("timezone",) for error in exc.value.errors())


# ============================================================
# REGIONAL CONFIGURATION POLICY
# ============================================================


class TestRestaurantCreateRegionalConfiguration:
    def test_explicit_international_configuration(self):
        restaurant = RestaurantCreate(
            name="International Restaurant",
            country="US",
            currency="USD",
            timezone="America/New_York",
        )

        assert restaurant.country == "US"
        assert restaurant.currency == "USD"
        assert restaurant.timezone == "America/New_York"

    def test_country_does_not_override_defaults(self):
        restaurant = RestaurantCreate(
            name="International Restaurant",
            country="US",
        )

        assert restaurant.country == "US"
        assert restaurant.currency == "INR"
        assert restaurant.timezone == "Asia/Kolkata"

    def test_independent_regional_configuration(self):
        restaurant = RestaurantCreate(
            name="International Restaurant",
            country="IN",
            currency="USD",
            timezone="UTC",
        )

        assert restaurant.country == "IN"
        assert restaurant.currency == "USD"
        assert restaurant.timezone == "UTC"


# ============================================================
# GSTIN STRUCTURAL VALIDATION
# ============================================================


class TestRestaurantCreateGSTIN:
    @pytest.mark.parametrize(
        ("value", "expected"),
        [
            (
                "37ABCDE1234F1Z5",
                "37ABCDE1234F1Z5",
            ),
            (
                "37abcde1234f1z5",
                "37ABCDE1234F1Z5",
            ),
            (
                "  37ABCDE1234F1Z5  ",
                "37ABCDE1234F1Z5",
            ),
            (
                "27ABCDE1234F2Z9",
                "27ABCDE1234F2Z9",
            ),
        ],
    )
    def test_valid_gstin_format(self, value, expected):
        restaurant = RestaurantCreate(
            name="MVR Restaurant",
            gstin=value,
        )

        assert restaurant.gstin == expected

    @pytest.mark.parametrize(
        "value",
        [
            "INVALID",
            "37ABCDE1234F1Z",
            "37ABCDE1234F1Z55",
            "AAABCDE1234F1Z5",
            "37AB1DE1234F1Z5",
            "37ABCDEABCDF1Z5",
            "37ABCDE1234F0Z5",
            "37ABCDE1234F1A5",
            "37ABCDE1234F1Z!",
        ],
    )
    def test_invalid_gstin_format(self, value):
        with pytest.raises(ValidationError) as exc:
            RestaurantCreate(
                name="MVR Restaurant",
                gstin=value,
            )

        assert any(error["loc"] == ("gstin",) for error in exc.value.errors())


# ============================================================
# LOGO URL VALIDATION
# ============================================================


class TestRestaurantCreateLogoURL:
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
                "  https://example.com/logo.png  ",
                "https://example.com/logo.png",
            ),
            (
                "https://EXAMPLE.COM/logo.png",
                "https://example.com/logo.png",
            ),
            (
                "https://example.com/logo.png?v=1",
                "https://example.com/logo.png?v=1",
            ),
        ],
    )
    def test_valid_logo_url(self, value, expected):
        restaurant = RestaurantCreate(
            name="MVR Restaurant",
            logo_url=value,
        )

        assert restaurant.logo_url == expected
        assert isinstance(restaurant.logo_url, str)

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
    def test_invalid_logo_url(self, value):
        with pytest.raises(ValidationError) as exc:
            RestaurantCreate(
                name="MVR Restaurant",
                logo_url=value,
            )

        assert any(error["loc"] == ("logo_url",) for error in exc.value.errors())


# ============================================================
# PROTECTED FIELDS AND MASS ASSIGNMENT
# ============================================================


class TestRestaurantCreateProtectedFields:
    @pytest.mark.parametrize("field", PROTECTED_FIELDS)
    def test_protected_field_rejected(self, field):
        with pytest.raises(ValidationError) as exc:
            RestaurantCreate.model_validate(
                {
                    "name": "MVR Restaurant",
                    field: "unexpected",
                }
            )

        assert any(
            error["type"] == "extra_forbidden" and error["loc"] == (field,)
            for error in exc.value.errors()
        )

    def test_multiple_protected_fields_rejected(self):
        payload = {
            "name": "MVR Restaurant",
            "slug": "custom-slug",
            "role": "owner",
            "is_active": False,
            "tax_enabled": True,
        }

        with pytest.raises(ValidationError) as exc:
            RestaurantCreate.model_validate(payload)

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

    def test_unknown_field_with_null_value_rejected(self):
        with pytest.raises(ValidationError) as exc:
            RestaurantCreate.model_validate(
                {
                    "name": "MVR Restaurant",
                    "owner_id": None,
                }
            )

        assert any(
            error["type"] == "extra_forbidden" and error["loc"] == ("owner_id",)
            for error in exc.value.errors()
        )


# ============================================================
# SERIALIZATION AND JSON REQUEST VALIDATION
# ============================================================


class TestRestaurantCreateSerialization:
    def test_python_serialization(self, valid_payload):
        restaurant = RestaurantCreate.model_validate(valid_payload)

        assert restaurant.model_dump(mode="python") == valid_payload

    def test_json_serialization(self, valid_payload):
        restaurant = RestaurantCreate.model_validate(valid_payload)

        assert restaurant.model_dump(mode="json") == valid_payload

    def test_json_string_serialization(self, valid_payload):
        restaurant = RestaurantCreate.model_validate(valid_payload)

        serialized = restaurant.model_dump_json()

        assert json.loads(serialized) == valid_payload

    def test_json_request_validation(self, valid_payload):
        serialized = json.dumps(valid_payload)

        restaurant = RestaurantCreate.model_validate_json(serialized)

        assert restaurant.model_dump() == valid_payload

    def test_json_round_trip(self, valid_payload):
        original = RestaurantCreate.model_validate(valid_payload)

        restored = RestaurantCreate.model_validate_json(original.model_dump_json())

        assert restored == original

    def test_exclude_none_serialization(self):
        restaurant = RestaurantCreate(name="MVR Restaurant")

        assert restaurant.model_dump(exclude_none=True) == {
            "name": "MVR Restaurant",
            "country": "IN",
            "currency": "INR",
            "timezone": "Asia/Kolkata",
        }

    def test_exclude_unset_serialization(self):
        restaurant = RestaurantCreate(name="MVR Restaurant")

        assert restaurant.model_dump(exclude_unset=True) == {
            "name": "MVR Restaurant",
        }

    def test_serialization_excludes_protected_fields(self, valid_payload):
        restaurant = RestaurantCreate.model_validate(valid_payload)

        serialized = restaurant.model_dump()

        assert not set(PROTECTED_FIELDS).intersection(serialized)

    def test_invalid_json_rejected(self):
        with pytest.raises(ValidationError):
            RestaurantCreate.model_validate_json('{"name": "MVR Restaurant"')

    @pytest.mark.parametrize(
        "value",
        [
            [],
            "MVR Restaurant",
            123,
            True,
            None,
        ],
    )
    def test_non_object_json_rejected(self, value):
        with pytest.raises(ValidationError):
            RestaurantCreate.model_validate_json(json.dumps(value))

    def test_numeric_json_phone_rejected(self):
        with pytest.raises(ValidationError):
            RestaurantCreate.model_validate_json(
                '{"name": "MVR Restaurant", "phone": 9876543210}'
            )


# ============================================================
# GENERATED JSON SCHEMA
# ============================================================


class TestRestaurantCreateJSONSchema:
    def test_json_schema_title(self):
        schema = RestaurantCreate.model_json_schema()

        assert schema["title"] == "RestaurantCreate"

    def test_json_schema_object_type(self):
        schema = RestaurantCreate.model_json_schema()

        assert schema["type"] == "object"

    def test_json_schema_forbids_additional_properties(self):
        schema = RestaurantCreate.model_json_schema()

        assert schema["additionalProperties"] is False

    def test_json_schema_required_fields(self):
        schema = RestaurantCreate.model_json_schema()

        assert schema["required"] == ["name"]

    def test_json_schema_exact_properties(self):
        schema = RestaurantCreate.model_json_schema()

        assert set(schema["properties"]) == EXPECTED_FIELDS

    def test_json_schema_name_constraints(self):
        schema = RestaurantCreate.model_json_schema()

        name = schema["properties"]["name"]

        assert name["type"] == "string"
        assert name["minLength"] == 2
        assert name["maxLength"] == 150

    @pytest.mark.parametrize(
        ("field", "expected"),
        [
            ("country", "IN"),
            ("currency", "INR"),
            ("timezone", "Asia/Kolkata"),
        ],
    )
    def test_json_schema_defaults(self, field, expected):
        schema = RestaurantCreate.model_json_schema()

        assert schema["properties"][field]["default"] == expected

    @pytest.mark.parametrize(
        ("field", "limit"),
        [
            ("description", 2000),
            ("email", 255),
            ("phone", 30),
            ("address_line_1", 255),
            ("address_line_2", 255),
            ("city", 100),
            ("state", 100),
            ("postal_code", 20),
            ("gstin", 15),
            ("logo_url", 2083),
        ],
    )
    def test_optional_field_json_schema_constraints(
        self,
        field,
        limit,
    ):
        schema = RestaurantCreate.model_json_schema()

        definition = schema["properties"][field]

        assert definition["default"] is None

        string_definition = next(
            item for item in definition["anyOf"] if item.get("type") == "string"
        )

        assert string_definition["maxLength"] == limit

        assert any(item.get("type") == "null" for item in definition["anyOf"])


# ============================================================
# SQLALCHEMY MODEL COMPATIBILITY
# ============================================================


class TestRestaurantCreateORMCompatibility:
    def test_schema_fields_exist_in_orm_model(self):
        orm_columns = set(Restaurant.__table__.columns.keys())

        assert EXPECTED_FIELDS.issubset(orm_columns)

    @pytest.mark.parametrize(
        ("field", "api_limit"),
        [
            ("name", 150),
            ("email", 255),
            ("phone", 30),
            ("address_line_1", 255),
            ("address_line_2", 255),
            ("city", 100),
            ("state", 100),
            ("postal_code", 20),
            ("country", 2),
            ("currency", 3),
            ("timezone", 100),
            ("gstin", 15),
        ],
    )
    def test_api_limits_compatible_with_orm(
        self,
        field,
        api_limit,
    ):
        column = Restaurant.__table__.columns[field]

        assert column.type.length >= api_limit

        schema = RestaurantCreate.model_json_schema()
        definition = schema["properties"][field]

        if "anyOf" in definition:
            definition = next(
                item for item in definition["anyOf"] if item.get("type") == "string"
            )

        assert definition["maxLength"] == api_limit

    @pytest.mark.parametrize("field", OPTIONAL_FIELDS)
    def test_optional_fields_are_nullable_in_database(self, field):
        column = Restaurant.__table__.columns[field]

        assert column.nullable is True

    @pytest.mark.parametrize(
        "field",
        ["name", "country", "currency", "timezone"],
    )
    def test_required_database_fields_are_non_nullable(self, field):
        column = Restaurant.__table__.columns[field]

        assert column.nullable is False

    @pytest.mark.parametrize(
        ("field", "expected"),
        [
            ("country", "IN"),
            ("currency", "INR"),
            ("timezone", "Asia/Kolkata"),
        ],
    )
    def test_regional_defaults_match_orm(self, field, expected):
        column = Restaurant.__table__.columns[field]

        assert column.default.arg == expected

        restaurant = RestaurantCreate(name="MVR Restaurant")

        assert getattr(restaurant, field) == expected

    def test_validated_payload_constructs_orm_instance(
        self,
        valid_payload,
    ):
        schema = RestaurantCreate.model_validate(valid_payload)

        restaurant = Restaurant(
            **schema.model_dump(),
            slug="mvr-restaurant",
        )

        for field, expected in valid_payload.items():
            assert getattr(restaurant, field) == expected

        assert restaurant.slug == "mvr-restaurant"


class TestRestaurantUpdateStructure:
    """Verify the restaurant update schema structure."""

    def test_exact_schema_fields(self):
        assert set(RestaurantUpdate.model_fields) == set(RestaurantCreate.model_fields)

    def test_total_schema_fields(self):
        assert len(RestaurantUpdate.model_fields) == 14

    def test_no_individually_required_fields(self):
        assert not any(
            field.is_required() for field in RestaurantUpdate.model_fields.values()
        )

    def test_partial_update(self):
        update = RestaurantUpdate(name="MVR Grand Restaurant")

        assert update.to_update_dict() == {"name": "MVR Grand Restaurant"}

    def test_explicit_null_preserved(self):
        update = RestaurantUpdate(email=None)

        assert update.to_update_dict() == {"email": None}

    def test_empty_update_rejected(self):
        with pytest.raises(ValidationError):
            RestaurantUpdate.model_validate({})
