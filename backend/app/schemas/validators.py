"""Reusable field validation and normalization utilities."""

import re
from decimal import Decimal, InvalidOperation
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import phonenumbers
import pycountry
from email_validator import EmailNotValidError, validate_email
from pydantic import HttpUrl, TypeAdapter, ValidationError

GSTIN_PATTERN = re.compile(r"[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][1-9A-Z]Z[0-9A-Z]")

COUNTRY_PATTERN = re.compile(r"[A-Z]{2}")
CURRENCY_PATTERN = re.compile(r"[A-Z]{3}")

HTTP_URL_ADAPTER = TypeAdapter(HttpUrl)

MIN_TAX_RATE = Decimal("0.00")
MAX_TAX_RATE = Decimal("100.00")
TAX_RATE_PRECISION = Decimal("0.01")


def normalize_required_text(
    value: str,
    *,
    field_name: str = "Value",
    min_length: int = 1,
    max_length: int = 255,
) -> str:
    """Normalize and validate a required text field."""

    if not isinstance(value, str):
        raise ValueError(f"{field_name} must be a string.")

    normalized = value.strip()

    if len(normalized) < min_length:
        raise ValueError(f"{field_name} must contain at least {min_length} characters.")

    if len(normalized) > max_length:
        raise ValueError(f"{field_name} must not exceed {max_length} characters.")

    if "\x00" in normalized:
        raise ValueError(f"{field_name} must not contain null characters.")

    return normalized


def normalize_optional_text(
    value: str | None,
    *,
    field_name: str = "Value",
    max_length: int = 255,
) -> str | None:
    """Normalize an optional text field."""

    if value is None:
        return None

    if not isinstance(value, str):
        raise ValueError(f"{field_name} must be a string.")

    normalized = value.strip()

    if not normalized:
        return None

    return normalize_required_text(
        normalized,
        field_name=field_name,
        max_length=max_length,
    )


def validate_restaurant_name(value: str) -> str:
    """Validate a restaurant name."""

    normalized = normalize_required_text(
        value,
        field_name="Restaurant name",
        min_length=2,
        max_length=150,
    )

    if any(ord(character) < 32 for character in normalized):
        raise ValueError("Restaurant name must not contain control characters.")

    return normalized


def validate_email_address(
    value: str | None,
) -> str | None:
    """Validate and normalize an optional email address."""

    normalized = normalize_optional_text(
        value,
        field_name="Email address",
        max_length=255,
    )

    if normalized is None:
        return None

    try:
        result = validate_email(
            normalized,
            check_deliverability=False,
        )
    except EmailNotValidError as exc:
        raise ValueError("Invalid email address.") from exc

    return normalize_required_text(
        result.normalized,
        field_name="Email address",
        max_length=255,
    )


def validate_phone_number(
    value: str | None,
    *,
    region: str | None = None,
) -> str | None:
    """Validate a phone number and normalize it to E.164."""

    normalized = normalize_optional_text(
        value,
        field_name="Phone number",
        max_length=30,
    )

    if normalized is None:
        return None

    if region is not None:
        region = validate_country_code(region)

        if region not in phonenumbers.SUPPORTED_REGIONS:
            raise ValueError("Unsupported phone number region.")

    if not normalized.startswith("+") and region is None:
        raise ValueError(
            "Phone number must include an international "
            "dialing code when no region is supplied."
        )

    try:
        phone = phonenumbers.parse(normalized, region)
    except phonenumbers.NumberParseException as exc:
        raise ValueError("Invalid phone number.") from exc

    if phone.extension:
        raise ValueError("Phone number extensions are not supported.")

    if not phonenumbers.is_valid_number(phone):
        raise ValueError("Invalid phone number.")

    return phonenumbers.format_number(
        phone,
        phonenumbers.PhoneNumberFormat.E164,
    )


def validate_country_code(value: str) -> str:
    """Validate an ISO 3166-1 alpha-2 country code."""

    normalized = normalize_required_text(
        value,
        field_name="Country code",
        min_length=2,
        max_length=2,
    ).upper()

    if COUNTRY_PATTERN.fullmatch(normalized) is None:
        raise ValueError("Invalid country code format.")

    if pycountry.countries.get(alpha_2=normalized) is None:
        raise ValueError("Invalid ISO country code.")

    return normalized


def validate_currency_code(value: str) -> str:
    """Validate an ISO 4217 currency code."""

    normalized = normalize_required_text(
        value,
        field_name="Currency code",
        min_length=3,
        max_length=3,
    ).upper()

    if CURRENCY_PATTERN.fullmatch(normalized) is None:
        raise ValueError("Invalid currency code format.")

    if pycountry.currencies.get(alpha_3=normalized) is None:
        raise ValueError("Invalid ISO currency code.")

    return normalized


def validate_timezone(value: str) -> str:
    """Validate an IANA timezone identifier."""

    normalized = normalize_required_text(
        value,
        field_name="Timezone",
        max_length=100,
    )

    try:
        ZoneInfo(normalized)
    except (ZoneInfoNotFoundError, ValueError) as exc:
        raise ValueError("Invalid or unavailable IANA timezone.") from exc

    return normalized


def validate_gstin(value: str | None) -> str | None:
    """Validate the structural format of an Indian GSTIN."""

    normalized = normalize_optional_text(
        value,
        field_name="GSTIN",
        max_length=15,
    )

    if normalized is None:
        return None

    normalized = normalized.upper()

    if GSTIN_PATTERN.fullmatch(normalized) is None:
        raise ValueError("Invalid GSTIN format.")

    return normalized


def validate_tax_rate(
    value: Decimal | int | float | str,
) -> Decimal:
    """Validate a percentage using decimal arithmetic."""

    if isinstance(value, bool):
        raise ValueError("Tax rate must be numeric.")

    if not isinstance(value, (Decimal, int, float, str)):
        raise ValueError("Tax rate must be numeric.")

    try:
        tax_rate = Decimal(str(value).strip())
    except (InvalidOperation, ValueError) as exc:
        raise ValueError("Invalid tax rate.") from exc

    if not tax_rate.is_finite():
        raise ValueError("Tax rate must be finite.")

    if not MIN_TAX_RATE <= tax_rate <= MAX_TAX_RATE:
        raise ValueError("Tax rate must be between 0 and 100.")

    try:
        normalized = tax_rate.quantize(TAX_RATE_PRECISION)
    except InvalidOperation as exc:
        raise ValueError("Invalid tax rate precision.") from exc

    if normalized != tax_rate:
        raise ValueError("Tax rate must have at most two decimal places.")

    if normalized == 0:
        return MIN_TAX_RATE

    return normalized


def validate_logo_url(
    value: str | None,
) -> str | None:
    """Validate and normalize an HTTP or HTTPS logo URL."""

    normalized = normalize_optional_text(
        value,
        field_name="Logo URL",
        max_length=2083,
    )

    if normalized is None:
        return None

    try:
        url = HTTP_URL_ADAPTER.validate_python(normalized)
    except ValidationError as exc:
        raise ValueError("Logo URL must be a valid HTTP or HTTPS URL.") from exc

    if url.username is not None or url.password is not None:
        raise ValueError("Logo URL must not contain credentials.")

    return str(url)
