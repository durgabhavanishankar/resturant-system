"""Automated unit tests for reusable schema validation utilities."""

from decimal import Decimal

import pytest

from app.schemas.validators import (
    normalize_optional_text,
    normalize_required_text,
    validate_country_code,
    validate_currency_code,
    validate_email_address,
    validate_gstin,
    validate_logo_url,
    validate_phone_number,
    validate_restaurant_name,
    validate_tax_rate,
    validate_timezone,
)

pytestmark = pytest.mark.unit


# ============================================================
# REQUIRED TEXT VALIDATION
# ============================================================


class TestRequiredText:
    @pytest.mark.parametrize(
        ("value", "expected"),
        [
            ("Restaurant", "Restaurant"),
            ("  Restaurant  ", "Restaurant"),
            ("\tRestaurant\n", "Restaurant"),
            ("A", "A"),
            ("MVR Restaurant", "MVR Restaurant"),
            ("Café Restaurant", "Café Restaurant"),
            ("A" * 255, "A" * 255),
        ],
    )
    def test_valid_required_text(self, value, expected):
        assert normalize_required_text(value) == expected

    @pytest.mark.parametrize(
        "value",
        [
            "",
            " ",
            "   ",
            "\t\n",
            None,
            123,
            True,
            [],
            {},
            "Restaurant\x00",
            "A" * 256,
        ],
    )
    def test_invalid_required_text(self, value):
        with pytest.raises(ValueError):
            normalize_required_text(value)

    def test_custom_minimum_length(self):
        with pytest.raises(ValueError):
            normalize_required_text("A", min_length=2)

    def test_custom_maximum_length(self):
        with pytest.raises(ValueError):
            normalize_required_text("ABCD", max_length=3)

    def test_custom_length_boundary(self):
        assert (
            normalize_required_text(
                "ABC",
                min_length=3,
                max_length=3,
            )
            == "ABC"
        )

    def test_custom_field_name(self):
        with pytest.raises(ValueError, match="Restaurant"):
            normalize_required_text(
                "",
                field_name="Restaurant",
            )


# ============================================================
# OPTIONAL TEXT VALIDATION
# ============================================================


class TestOptionalText:
    @pytest.mark.parametrize(
        "value",
        [
            None,
            "",
            " ",
            "   ",
            "\t\n",
        ],
    )
    def test_empty_optional_text(self, value):
        assert normalize_optional_text(value) is None

    @pytest.mark.parametrize(
        ("value", "expected"),
        [
            ("Restaurant", "Restaurant"),
            ("  Restaurant  ", "Restaurant"),
            ("A", "A"),
            ("A" * 255, "A" * 255),
        ],
    )
    def test_valid_optional_text(self, value, expected):
        assert normalize_optional_text(value) == expected

    @pytest.mark.parametrize(
        "value",
        [
            123,
            True,
            [],
            {},
            "A" * 256,
            "Restaurant\x00",
        ],
    )
    def test_invalid_optional_text(self, value):
        with pytest.raises(ValueError):
            normalize_optional_text(value)

    def test_custom_maximum_length(self):
        with pytest.raises(ValueError):
            normalize_optional_text(
                "ABCD",
                max_length=3,
            )


# ============================================================
# RESTAURANT NAME VALIDATION
# ============================================================


class TestRestaurantName:
    @pytest.mark.parametrize(
        ("value", "expected"),
        [
            ("AB", "AB"),
            ("MVR Restaurant", "MVR Restaurant"),
            ("  MVR Restaurant  ", "MVR Restaurant"),
            ("Café & Bistro", "Café & Bistro"),
            ("Restaurant 123", "Restaurant 123"),
            ("A" * 150, "A" * 150),
        ],
    )
    def test_valid_restaurant_name(self, value, expected):
        assert validate_restaurant_name(value) == expected

    @pytest.mark.parametrize(
        "value",
        [
            "",
            " ",
            "A",
            None,
            123,
            True,
            "A" * 151,
            "Restaurant\x00Name",
            "Restaurant\nName",
            "Restaurant\tName",
            "Restaurant\rName",
        ],
    )
    def test_invalid_restaurant_name(self, value):
        with pytest.raises(ValueError):
            validate_restaurant_name(value)


# ============================================================
# EMAIL ADDRESS VALIDATION
# ============================================================


class TestEmailAddress:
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
    def test_valid_email_address(self, value, expected):
        assert validate_email_address(value) == expected

    @pytest.mark.parametrize("value", [None, "", "   "])
    def test_optional_email_address(self, value):
        assert validate_email_address(value) is None

    @pytest.mark.parametrize(
        "value",
        [
            "invalid-email",
            "restaurant@",
            "@example.com",
            "restaurant@@example.com",
            "restaurant example@example.com",
            "restaurant@example",
            "restaurant@.com",
            "restaurant\x00@example.com",
            "a" * 256 + "@example.com",
            123,
            True,
        ],
    )
    def test_invalid_email_address(self, value):
        with pytest.raises(ValueError):
            validate_email_address(value)


# ============================================================
# PHONE NUMBER VALIDATION
# ============================================================


class TestPhoneNumber:
    @pytest.mark.parametrize(
        ("value", "region", "expected"),
        [
            (
                "+919876543210",
                None,
                "+919876543210",
            ),
            (
                "+91 98765 43210",
                None,
                "+919876543210",
            ),
            (
                "9876543210",
                "IN",
                "+919876543210",
            ),
            (
                "9876543210",
                "in",
                "+919876543210",
            ),
            (
                "+1 202 555 0123",
                None,
                "+12025550123",
            ),
            (
                "2025550123",
                "US",
                "+12025550123",
            ),
            (
                "+44 20 7946 0958",
                None,
                "+442079460958",
            ),
        ],
    )
    def test_valid_phone_number(self, value, region, expected):
        assert (
            validate_phone_number(
                value,
                region=region,
            )
            == expected
        )

    @pytest.mark.parametrize("value", [None, "", "   "])
    def test_optional_phone_number(self, value):
        assert validate_phone_number(value) is None

    @pytest.mark.parametrize(
        ("value", "region"),
        [
            ("9876543210", None),
            ("12345", "IN"),
            ("invalid-phone", "IN"),
            ("+999123456789", None),
            ("+910000000000", None),
            ("+91", None),
            ("+919876543210 ext 123", None),
            ("9876543210", "ZZ"),
            ("9876543210", "IND"),
            ("9876543210", "AQ"),
            ("+" + "1" * 31, None),
            (1234567890, None),
            (True, None),
        ],
    )
    def test_invalid_phone_number(self, value, region):
        with pytest.raises(ValueError):
            validate_phone_number(value, region=region)


# ============================================================
# ISO COUNTRY CODE VALIDATION
# ============================================================


class TestCountryCode:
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
            ("CA", "CA"),
            ("JP", "JP"),
        ],
    )
    def test_valid_country_code(self, value, expected):
        assert validate_country_code(value) == expected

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
            "I!",
            "भारत",
            None,
            123,
            True,
        ],
    )
    def test_invalid_country_code(self, value):
        with pytest.raises(ValueError):
            validate_country_code(value)


# ============================================================
# ISO CURRENCY CODE VALIDATION
# ============================================================


class TestCurrencyCode:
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
            ("AUD", "AUD"),
            ("JPY", "JPY"),
        ],
    )
    def test_valid_currency_code(self, value, expected):
        assert validate_currency_code(value) == expected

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
            "IN!",
            "₹",
            "$",
            None,
            123,
            True,
        ],
    )
    def test_invalid_currency_code(self, value):
        with pytest.raises(ValueError):
            validate_currency_code(value)


# ============================================================
# IANA TIMEZONE VALIDATION
# ============================================================


class TestTimezone:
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
        assert validate_timezone(value) == expected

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
        with pytest.raises(ValueError):
            validate_timezone(value)


# ============================================================
# GSTIN STRUCTURAL VALIDATION
# ============================================================


class TestGSTIN:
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
            (
                "29ABCDE1234FAZA",
                "29ABCDE1234FAZA",
            ),
        ],
    )
    def test_valid_gstin_format(self, value, expected):
        assert validate_gstin(value) == expected

    @pytest.mark.parametrize("value", [None, "", "   "])
    def test_optional_gstin(self, value):
        assert validate_gstin(value) is None

    @pytest.mark.parametrize(
        "value",
        [
            "INVALID",
            "37ABCDE1234F1Z",
            "37ABCDE1234F1Z55",
            "AAABCDE1234F1Z5",
            "37AB1DE1234F1Z5",
            "37ABCDEABCDF1Z5",
            "37ABCDE123451Z5",
            "37ABCDE1234F0Z5",
            "37ABCDE1234F1A5",
            "37ABCDE1234F1Z!",
            123,
            True,
        ],
    )
    def test_invalid_gstin_format(self, value):
        with pytest.raises(ValueError):
            validate_gstin(value)


# ============================================================
# DECIMAL TAX RATE VALIDATION
# ============================================================


class TestTaxRate:
    @pytest.mark.parametrize(
        ("value", "expected"),
        [
            (0, Decimal("0.00")),
            (5, Decimal("5.00")),
            (18, Decimal("18.00")),
            (18.5, Decimal("18.50")),
            ("18.50", Decimal("18.50")),
            ("0.01", Decimal("0.01")),
            ("99.99", Decimal("99.99")),
            ("100", Decimal("100.00")),
            (100, Decimal("100.00")),
            (Decimal("28.50"), Decimal("28.50")),
            (" 18.50 ", Decimal("18.50")),
            ("18.500", Decimal("18.50")),
            ("1e1", Decimal("10.00")),
            ("-0.00", Decimal("0.00")),
        ],
    )
    def test_valid_tax_rate(self, value, expected):
        result = validate_tax_rate(value)

        assert isinstance(result, Decimal)
        assert result == expected
        assert result.as_tuple().exponent == -2

    @pytest.mark.parametrize(
        "value",
        [
            -1,
            "-0.01",
            "100.01",
            101,
            "18.555",
            "0.001",
            "99.999",
            "",
            " ",
            "invalid",
            "18%",
            "NaN",
            "sNaN",
            "Infinity",
            "-Infinity",
            float("nan"),
            float("inf"),
            Decimal("NaN"),
            Decimal("Infinity"),
            True,
            False,
            None,
            [],
            {},
        ],
    )
    def test_invalid_tax_rate(self, value):
        with pytest.raises(ValueError):
            validate_tax_rate(value)

    def test_negative_zero_normalization(self):
        result = validate_tax_rate("-0.00")

        assert result == Decimal("0.00")
        assert result.as_tuple().sign == 0


# ============================================================
# LOGO URL VALIDATION
# ============================================================


class TestLogoURL:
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
                "https://example.com/logo.png?v=1",
                "https://example.com/logo.png?v=1",
            ),
            (
                "https://EXAMPLE.COM/logo.png",
                "https://example.com/logo.png",
            ),
        ],
    )
    def test_valid_logo_url(self, value, expected):
        assert validate_logo_url(value) == expected

    @pytest.mark.parametrize("value", [None, "", "   "])
    def test_optional_logo_url(self, value):
        assert validate_logo_url(value) is None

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
            123,
            True,
        ],
    )
    def test_invalid_logo_url(self, value):
        with pytest.raises(ValueError):
            validate_logo_url(value)
