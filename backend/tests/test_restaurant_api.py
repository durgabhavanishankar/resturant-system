"""Restaurant REST API contract and regression tests."""

from datetime import UTC, datetime
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock
from uuid import UUID

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.api.routes.restaurants import (
    get_restaurant_service,
    router,
)
from app.core.security import get_current_user
from app.db.session import get_db
from app.schemas.api_response import APIResponse
from app.schemas.operating_hours import OperatingHoursResponse
from app.schemas.restaurant import RestaurantResponse
from app.schemas.restaurant_membership import (
    RestaurantMembershipResponse,
)
from app.schemas.restaurant_onboarding import (
    RestaurantOnboardingRequest,
)
from app.schemas.restaurant_query import (
    RestaurantListQuery,
    RestaurantListResponse,
)
from app.schemas.restaurant_settings import (
    RestaurantSettingsResponse,
)
from app.schemas.restaurant_summary import (
    RestaurantSummaryResponse,
)
from app.services.restaurant_service import RestaurantService

pytestmark = pytest.mark.unit

USER_ID = UUID(int=1)
RESTAURANT_ID = UUID(int=101)
MEMBERSHIP_ID = UUID(int=201)

NOW = datetime(2026, 1, 1, tzinfo=UTC)

BASE = "/api/v1/restaurants"
DETAIL = f"{BASE}/{RESTAURANT_ID}"

# ============================================================
# Response fixtures
# ============================================================


def restaurant_record():
    return SimpleNamespace(
        id=RESTAURANT_ID,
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


def membership_record():
    return SimpleNamespace(
        id=MEMBERSHIP_ID,
        restaurant_id=RESTAURANT_ID,
        user_id=USER_ID,
        full_name="Test Owner",
        role="owner",
        is_active=True,
        created_at=NOW,
        updated_at=NOW,
    )


@pytest.fixture
def service():
    mock = AsyncMock(spec=RestaurantService)

    record = restaurant_record()

    restaurant = RestaurantResponse.model_validate(record)

    settings = RestaurantSettingsResponse.model_validate(record)

    hours = OperatingHoursResponse.model_validate(record)

    membership = RestaurantMembershipResponse.model_validate(membership_record())

    mock.create_restaurant.return_value = restaurant
    mock.get_restaurant.return_value = restaurant
    mock.update_restaurant.return_value = restaurant
    mock.update_status.return_value = restaurant

    mock.get_settings.return_value = settings
    mock.update_settings.return_value = settings

    mock.get_operating_hours.return_value = hours
    mock.update_operating_hours.return_value = hours

    mock.get_membership.return_value = membership

    mock.list_restaurants.return_value = RestaurantListResponse.from_query(
        query=RestaurantListQuery(),
        total=1,
        items=[restaurant],
    )

    mock.get_summary.return_value = RestaurantSummaryResponse.from_counts(
        active=1,
        inactive=0,
    )

    return mock


@pytest.fixture
def api(service):
    app = FastAPI()

    app.include_router(router)

    async def override_service():
        return service

    app.dependency_overrides[get_restaurant_service] = override_service

    with TestClient(app) as client:
        yield client


# ============================================================
# Response envelope tests
# ============================================================


def test_response_envelope():
    response = APIResponse[int](
        message="Success.",
        data=10,
    )

    assert response.model_dump() == {
        "status": "success",
        "message": "Success.",
        "data": 10,
    }


def test_response_envelope_round_trip():
    response = APIResponse[int](
        message="Success.",
        data=10,
    )

    restored = APIResponse[int].model_validate_json(response.model_dump_json())

    assert restored == response


@pytest.mark.parametrize(
    "payload",
    [
        {"message": "", "data": 1},
        {"message": "A" * 301, "data": 1},
        {"message": "Success.", "data": "1"},
        {"message": "Success."},
        {
            "status": "error",
            "message": "Success.",
            "data": 1,
        },
        {
            "message": "Success.",
            "data": 1,
            "unknown": True,
        },
    ],
)
def test_invalid_response_envelope(payload):
    with pytest.raises(ValidationError):
        APIResponse[int].model_validate(payload)


# ============================================================
# Onboarding schema
# ============================================================


@pytest.mark.parametrize(
    "owner_name,expected",
    [
        ("Test Owner", "Test Owner"),
        ("  Test Owner  ", "Test Owner"),
        ("A", "A"),
        ("A" * 150, "A" * 150),
        ("తెలుగు", "తెలుగు"),
    ],
)
def test_valid_onboarding(owner_name, expected):
    data = RestaurantOnboardingRequest(
        name="Test Restaurant",
        owner_name=owner_name,
    )

    assert data.owner_name == expected

    restaurant = data.to_restaurant_create()

    assert restaurant.name == "Test Restaurant"

    assert "owner_name" not in restaurant.model_dump()


@pytest.mark.parametrize(
    "owner_name",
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
def test_invalid_onboarding_owner(owner_name):
    with pytest.raises(ValidationError):
        RestaurantOnboardingRequest(
            name="Test Restaurant",
            owner_name=owner_name,
        )


# ============================================================
# Complete endpoint matrix
# ============================================================

ENDPOINT_CASES = [
    (
        "POST",
        BASE,
        {
            "name": "Test Restaurant",
            "owner_name": "Test Owner",
        },
        201,
        "create_restaurant",
    ),
    (
        "GET",
        BASE,
        None,
        200,
        "list_restaurants",
    ),
    (
        "GET",
        f"{BASE}/summary",
        None,
        200,
        "get_summary",
    ),
    (
        "GET",
        DETAIL,
        None,
        200,
        "get_restaurant",
    ),
    (
        "PATCH",
        DETAIL,
        {"name": "Updated Restaurant"},
        200,
        "update_restaurant",
    ),
    (
        "GET",
        f"{DETAIL}/settings",
        None,
        200,
        "get_settings",
    ),
    (
        "PATCH",
        f"{DETAIL}/settings",
        {"tax_enabled": True},
        200,
        "update_settings",
    ),
    (
        "PATCH",
        f"{DETAIL}/status",
        {"is_active": False},
        200,
        "update_status",
    ),
    (
        "GET",
        f"{DETAIL}/operating-hours",
        None,
        200,
        "get_operating_hours",
    ),
    (
        "PATCH",
        f"{DETAIL}/operating-hours",
        {"operation": "clear"},
        200,
        "update_operating_hours",
    ),
    (
        "GET",
        f"{DETAIL}/membership",
        None,
        200,
        "get_membership",
    ),
]


@pytest.mark.parametrize(
    "method,path,payload,expected_status,service_method",
    ENDPOINT_CASES,
)
def test_successful_endpoint(
    api,
    service,
    method,
    path,
    payload,
    expected_status,
    service_method,
):
    response = api.request(
        method,
        path,
        json=payload,
    )

    assert response.status_code == expected_status

    body = response.json()

    assert set(body) == {
        "status",
        "message",
        "data",
    }

    assert body["status"] == "success"
    assert body["message"]
    assert isinstance(body["data"], dict)

    getattr(
        service,
        service_method,
    ).assert_awaited_once()


# ============================================================
# Request delegation
# ============================================================


def test_creation_delegation(api, service):
    response = api.post(
        BASE,
        json={
            "name": "Test Restaurant",
            "owner_name": "  Test Owner  ",
        },
    )

    assert response.status_code == 201

    arguments = service.create_restaurant.await_args.kwargs

    assert arguments["owner_name"] == "Test Owner"

    assert arguments["data"].name == "Test Restaurant"

    assert "owner_name" not in arguments["data"].model_dump()


def test_restaurant_id_delegation(api, service):
    response = api.get(DETAIL)

    assert response.status_code == 200

    service.get_restaurant.assert_awaited_once_with(RESTAURANT_ID)


def test_profile_update_delegation(api, service):
    response = api.patch(
        DETAIL,
        json={"name": "New Restaurant Name"},
    )

    assert response.status_code == 200

    restaurant_id, data = service.update_restaurant.await_args.args

    assert restaurant_id == RESTAURANT_ID

    assert data.to_update_dict() == {"name": "New Restaurant Name"}


def test_summary_route_precedence(api, service):
    response = api.get(f"{BASE}/summary")

    assert response.status_code == 200

    service.get_summary.assert_awaited_once()

    service.get_restaurant.assert_not_awaited()


# ============================================================
# List query validation
# ============================================================


def test_default_list_query(api, service):
    response = api.get(BASE)

    assert response.status_code == 200

    query = service.list_restaurants.await_args.args[0]

    assert query.to_query_dict() == {
        "page": 1,
        "limit": 20,
        "search": None,
        "status": "active",
    }


@pytest.mark.parametrize(
    "status_filter",
    ["active", "inactive", "all"],
)
def test_normalized_list_query(
    api,
    service,
    status_filter,
):
    response = api.get(
        BASE,
        params={
            "page": "2",
            "limit": "10",
            "search": "  Café  ",
            "status": status_filter,
        },
    )

    assert response.status_code == 200

    query = service.list_restaurants.await_args.args[0]

    assert query.to_query_dict() == {
        "page": 2,
        "limit": 10,
        "search": "Café",
        "status": status_filter,
    }


@pytest.mark.parametrize(
    "params",
    [
        {"page": "0"},
        {"page": "-1"},
        {"page": "10001"},
        {"page": "01"},
        {"page": "1.0"},
        {"page": "true"},
        {"limit": "0"},
        {"limit": "101"},
        {"limit": "abc"},
        {"status": "deleted"},
        {"status": "ACTIVE"},
        {"search": "A" * 101},
        {"search": "A" * 1001},
        {"search": "a\x00b"},
        {"search": "a\nb"},
        {"user_id": str(USER_ID)},
        {"restaurant_id": str(RESTAURANT_ID)},
        {"role": "owner"},
        {"unknown": "value"},
    ],
)
def test_invalid_list_query(api, service, params):
    response = api.get(
        BASE,
        params=params,
    )

    assert response.status_code == 422

    service.list_restaurants.assert_not_awaited()


@pytest.mark.parametrize(
    "key,values",
    [
        ("page", ["1", "2"]),
        ("limit", ["10", "20"]),
        ("search", ["a", "b"]),
        ("status", ["active", "all"]),
    ],
)
def test_duplicate_list_parameters(
    api,
    service,
    key,
    values,
):
    response = api.get(
        BASE,
        params=[(key, value) for value in values],
    )

    assert response.status_code == 422

    service.list_restaurants.assert_not_awaited()


# ============================================================
# Protected request fields
# ============================================================


@pytest.mark.parametrize(
    "field,value",
    [
        ("id", str(RESTAURANT_ID)),
        ("user_id", str(USER_ID)),
        ("owner_id", str(USER_ID)),
        ("restaurant_id", str(RESTAURANT_ID)),
        ("role", "owner"),
        ("slug", "custom-slug"),
        ("is_active", False),
        ("tax_enabled", True),
        ("operating_hours", {}),
    ],
)
def test_protected_creation_fields(
    api,
    service,
    field,
    value,
):
    response = api.post(
        BASE,
        json={
            "name": "Test Restaurant",
            "owner_name": "Test Owner",
            field: value,
        },
    )

    assert response.status_code == 422

    service.create_restaurant.assert_not_awaited()


@pytest.mark.parametrize(
    "field,value",
    [
        ("id", str(RESTAURANT_ID)),
        ("user_id", str(USER_ID)),
        ("owner_id", str(USER_ID)),
        ("role", "owner"),
        ("slug", "custom-slug"),
        ("is_active", False),
        ("tax_rate", "10.00"),
    ],
)
def test_protected_profile_fields(
    api,
    service,
    field,
    value,
):
    response = api.patch(
        DETAIL,
        json={field: value},
    )

    assert response.status_code == 422

    service.update_restaurant.assert_not_awaited()


@pytest.mark.parametrize(
    "method,path,payload,service_method",
    [
        (
            "POST",
            BASE,
            {"name": "Test Restaurant"},
            "create_restaurant",
        ),
        (
            "PATCH",
            DETAIL,
            {},
            "update_restaurant",
        ),
        (
            "PATCH",
            f"{DETAIL}/settings",
            {},
            "update_settings",
        ),
        (
            "PATCH",
            f"{DETAIL}/status",
            {"is_active": "true"},
            "update_status",
        ),
        (
            "PATCH",
            f"{DETAIL}/status",
            {"is_active": 1},
            "update_status",
        ),
        (
            "PATCH",
            f"{DETAIL}/operating-hours",
            {"operation": "invalid"},
            "update_operating_hours",
        ),
        (
            "PATCH",
            f"{DETAIL}/operating-hours",
            {"operation": "replace"},
            "update_operating_hours",
        ),
    ],
)
def test_invalid_request_bodies(
    api,
    service,
    method,
    path,
    payload,
    service_method,
):
    response = api.request(
        method,
        path,
        json=payload,
    )

    assert response.status_code == 422

    getattr(
        service,
        service_method,
    ).assert_not_awaited()


def test_invalid_restaurant_uuid(api, service):
    response = api.get(f"{BASE}/invalid-uuid")

    assert response.status_code == 422

    service.get_restaurant.assert_not_awaited()


# ============================================================
# HTTP error propagation
# ============================================================


@pytest.mark.parametrize(
    "error_status,detail",
    [
        (401, "Authentication required."),
        (403, "Insufficient restaurant permissions."),
        (404, "Restaurant not found."),
        (409, "Restaurant operation conflicts with existing data."),
        (422, "Invalid restaurant operation."),
        (503, "Restaurant service unavailable."),
    ],
)
def test_service_error_propagation(
    api,
    service,
    error_status,
    detail,
):
    service.get_restaurant.side_effect = HTTPException(
        status_code=error_status,
        detail=detail,
    )

    response = api.get(DETAIL)

    assert response.status_code == error_status

    assert response.json() == {"detail": detail}


# ============================================================
# Real authentication dependency wiring
# ============================================================


@pytest.mark.parametrize(
    "method,path,payload,expected_status,service_method",
    ENDPOINT_CASES,
)
def test_every_endpoint_requires_authentication(
    method,
    path,
    payload,
    expected_status,
    service_method,
):
    app = FastAPI()

    app.include_router(router)

    async def database_override():
        yield MagicMock()

    app.dependency_overrides[get_db] = database_override

    with TestClient(app) as client:
        response = client.request(
            method,
            path,
            json=payload,
        )

    assert response.status_code == 401


async def test_service_dependency():
    db = MagicMock()

    service = await get_restaurant_service(
        user_id=USER_ID,
        db=db,
    )

    assert isinstance(
        service,
        RestaurantService,
    )

    assert service.user_id == USER_ID
    assert service.db is db


def test_authenticated_identity_wiring(monkeypatch):
    app = FastAPI()

    app.include_router(router)

    db = MagicMock()

    async def auth_override():
        return {
            "id": str(USER_ID),
            "role": "authenticated",
        }

    async def database_override():
        yield db

    async def summary_override(self):
        assert self.user_id == USER_ID
        assert self.db is db

        return RestaurantSummaryResponse.from_counts(
            active=2,
            inactive=1,
        )

    monkeypatch.setattr(
        RestaurantService,
        "get_summary",
        summary_override,
    )

    app.dependency_overrides[get_current_user] = auth_override

    app.dependency_overrides[get_db] = database_override

    with TestClient(app) as client:
        response = client.get(f"{BASE}/summary")

    assert response.status_code == 200

    assert response.json()["data"]["total_restaurants"] == 3


# ============================================================
# OpenAPI and production registration
# ============================================================


def test_openapi_contract():
    app = FastAPI()

    app.include_router(router)

    schema = app.openapi()

    paths = schema["paths"]

    operations = [
        operation
        for path in paths.values()
        for method, operation in path.items()
        if method in {"get", "post", "patch"}
    ]

    assert len(operations) == 11

    for operation in operations:
        assert operation.get("security")

        assert operation["responses"]

    assert BASE in paths

    assert "201" in paths[BASE]["post"]["responses"]

    assert "200" in paths[BASE]["get"]["responses"]

    assert f"{BASE}/summary" in paths

    assert f"{BASE}/{{restaurant_id}}/membership" in paths

    query_parameters = {
        parameter["name"]
        for parameter in paths[BASE]["get"]["parameters"]
        if parameter["in"] == "query"
    }

    assert query_parameters == {
        "page",
        "limit",
        "search",
        "status",
    }


def test_production_router_registration():
    from app.main import app

    paths = app.openapi()["paths"]

    expected = {
        BASE: {"get", "post"},
        f"{BASE}/summary": {"get"},
        f"{BASE}/{{restaurant_id}}": {
            "get",
            "patch",
        },
        f"{BASE}/{{restaurant_id}}/settings": {
            "get",
            "patch",
        },
        f"{BASE}/{{restaurant_id}}/status": {
            "patch",
        },
        f"{BASE}/{{restaurant_id}}/operating-hours": {
            "get",
            "patch",
        },
        f"{BASE}/{{restaurant_id}}/membership": {
            "get",
        },
    }

    for path, methods in expected.items():
        assert path in paths

        assert methods <= set(paths[path])
