"""Automated tests for restaurant query and response schemas."""

import json
from datetime import UTC, datetime
from typing import Annotated
from uuid import UUID

import pytest
from fastapi import FastAPI, Query
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.schemas.pagination import (
    PaginatedResponse,
    PaginationMeta,
    PaginationQuery,
)
from app.schemas.restaurant import RestaurantResponse
from app.schemas.restaurant_query import (
    RestaurantListQuery,
    RestaurantListResponse,
    RestaurantStatusFilter,
    RestaurantStatusQuery,
    SearchQuery,
    normalize_restaurant_status,
    normalize_search_query,
)

pytestmark = pytest.mark.unit


class TestRestaurantQueryInfrastructure:
    """Verify the public restaurant query schema infrastructure."""

    def test_search_query_available(self):
        query = SearchQuery()

        assert isinstance(query, SearchQuery)
        assert query.search is None

    def test_restaurant_status_filter_available(self):
        assert {member.value for member in RestaurantStatusFilter} == {
            "active",
            "inactive",
            "all",
        }

    def test_restaurant_status_query_available(self):
        query = RestaurantStatusQuery()

        assert query.status is RestaurantStatusFilter.ACTIVE

    def test_restaurant_list_query_available(self):
        query = RestaurantListQuery()

        assert query.page == 1
        assert query.limit == 20
        assert query.search is None

        assert query.status is RestaurantStatusFilter.ACTIVE

    def test_restaurant_list_query_inheritance(self):
        assert issubclass(
            RestaurantListQuery,
            PaginationQuery,
        )

        assert issubclass(
            RestaurantListQuery,
            SearchQuery,
        )

        assert issubclass(
            RestaurantListQuery,
            RestaurantStatusQuery,
        )

    def test_restaurant_list_response_available(self):
        query = RestaurantListQuery()

        response = RestaurantListResponse.from_query(
            query=query,
            total=0,
            items=[],
        )

        assert isinstance(
            response,
            RestaurantListResponse,
        )

        assert response.total == 0
        assert response.total_pages == 0
        assert response.items == ()

    def test_restaurant_list_response_inheritance(self):
        assert issubclass(
            RestaurantListResponse,
            PaginatedResponse[RestaurantResponse],
        )

        assert issubclass(
            RestaurantListResponse,
            PaginationMeta,
        )


# Accelerated Milestone 2.1


class TestSearchContract:
    @pytest.mark.parametrize(
        "raw,expected",
        [
            (None, None),
            ("", None),
            (" \t\n", None),
            (" Café ", "Café"),
            ("ఆంధ్ర", "ఆంధ్ర"),
            ("A  B", "A  B"),
            ("50%_", "50%_"),
            ("x" * 100, "x" * 100),
            (" " * 900 + "x" * 100, "x" * 100),
        ],
    )
    def test_search(self, raw, expected):
        assert normalize_search_query(raw) == expected
        query = SearchQuery(search=raw)
        assert query.has_search == (expected is not None)
        assert query.to_query_dict() == {"search": expected}
        assert SearchQuery.model_validate_json(query.model_dump_json()) == query
        assert RestaurantListQuery(search=raw).search == expected

    @pytest.mark.parametrize(
        "raw",
        [
            True,
            1,
            [],
            {},
            b"x",
            " " * 1001,
            "x" * 101,
            "\x00",
            "a\x00b",
            "a\tb",
            "a\nb",
            "a\x7fb",
            "a\x01b",
        ],
    )
    def test_invalid_search(self, raw):
        with pytest.raises(ValueError):
            normalize_search_query(raw)
        with pytest.raises(ValidationError):
            SearchQuery(search=raw)
        with pytest.raises(ValidationError):
            RestaurantListQuery(search=raw)


class TestStatusContract:
    @pytest.mark.parametrize(
        "status,expected", [("active", True), ("inactive", False), ("all", None)]
    )
    def test_status(self, status, expected):
        member = RestaurantStatusFilter(status)
        assert normalize_restaurant_status(status) is member
        assert normalize_restaurant_status(member) is member
        query = RestaurantStatusQuery(status=status)
        assert query.is_active_filter is expected
        assert query.has_status_filter == (expected is not None)
        assert query.to_query_dict() == {"status": status}
        assert (
            RestaurantStatusQuery.model_validate_json(query.model_dump_json()) == query
        )

    @pytest.mark.parametrize(
        "raw", [None, True, 1, [], {}, b"active", "", "ACTIVE", " active", "deleted"]
    )
    def test_invalid_status(self, raw):
        with pytest.raises(ValueError):
            normalize_restaurant_status(raw)
        with pytest.raises(ValidationError):
            RestaurantStatusQuery(status=raw)
        with pytest.raises(ValidationError):
            RestaurantListQuery(status=raw)


class TestCombinedQueryContract:
    @pytest.mark.parametrize("page,limit", [(1, 20), ("2", "100"), (10000, 1)])
    @pytest.mark.parametrize("search", [None, " Café ", "ఆంధ్ర"])
    @pytest.mark.parametrize("status", ["active", "inactive", "all"])
    def test_combined(self, page, limit, search, status):
        query = RestaurantListQuery(
            page=page, limit=limit, search=search, status=status
        )
        assert query.to_query_dict() == {
            "page": int(page),
            "limit": int(limit),
            "search": SearchQuery(search=search).search,
            "status": status,
        }
        assert RestaurantListQuery.model_validate_json(query.model_dump_json()) == query
        assert PaginationMeta.from_query(query, 45) == PaginationMeta.from_query(
            PaginationQuery(page=page, limit=limit), 45
        )

    @pytest.mark.parametrize(
        "field,value",
        [
            ("page", 0),
            ("limit", 101),
            ("tenant_id", "x"),
            ("owner_id", "x"),
            ("role", "owner"),
        ],
    )
    def test_invalid_combined(self, field, value):
        with pytest.raises(ValidationError):
            RestaurantListQuery(**{field: value})


@pytest.fixture
def listing_record():
    stamp = datetime(2026, 1, 1, tzinfo=UTC)
    return RestaurantResponse(
        id=UUID(int=1),
        name="Café Restaurant",
        slug="cafe-restaurant",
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
        is_active=True,
        created_at=stamp,
        updated_at=stamp,
    )


class TestRestaurantListContract:
    @pytest.mark.parametrize(
        "page,limit,total",
        [
            (1, 20, 0),
            (1, 20, 1),
            (1, 20, 21),
            (2, 20, 21),
            (3, 20, 21),
            (1, 100, 100),
            (10000, 100, 1000001),
        ],
    )
    def test_response(self, listing_record, page, limit, total):
        query = RestaurantListQuery(page=page, limit=limit, status="all")
        meta = PaginationMeta.from_query(query, total)
        records = [
            listing_record.model_copy(update={"id": UUID(int=i + 1)})
            for i in range(meta.expected_item_count)
        ]
        response = RestaurantListResponse.from_query(query, total, records)
        assert response == RestaurantListResponse.from_meta(meta, records)
        assert response.items == tuple(records)
        assert response.to_meta_dict() == meta.to_meta_dict()
        assert (
            RestaurantListResponse.model_validate_json(response.model_dump_json())
            == response
        )
        assert RestaurantListResponse.model_validate(response.model_dump()) == response
        assert response.to_response_dict() == json.loads(response.model_dump_json())
        assert (
            PaginatedResponse[RestaurantResponse]
            .model_validate_json(response.model_dump_json())
            .to_response_dict()
            == response.to_response_dict()
        )

    @pytest.mark.parametrize(
        "field,value",
        [
            ("name", ""),
            ("id", "not-a-uuid"),
            ("is_active", 1),
            ("owner_id", "x"),
            ("tax_enabled", True),
            ("operating_hours", {}),
        ],
    )
    def test_invalid_nested_dict(self, listing_record, field, value):
        with pytest.raises(ValidationError):
            RestaurantListResponse.from_query(
                PaginationQuery(), 1, [listing_record.model_dump() | {field: value}]
            )

    def test_strict_python_json_boundary(self, listing_record):
        response = RestaurantListResponse.from_query(
            PaginationQuery(), 1, [listing_record]
        )
        with pytest.raises(ValidationError):
            RestaurantListResponse.model_validate(response.to_response_dict())
        with pytest.raises(ValidationError):
            RestaurantListResponse.from_query(
                PaginationQuery(), 1, [listing_record.model_copy(update={"name": ""})]
            )
        assert (
            RestaurantListResponse.model_validate_json(response.model_dump_json())
            == response
        )

    @pytest.mark.parametrize("mode", ["validation", "serialization"])
    def test_schema_contract(self, mode):
        schema = RestaurantListResponse.model_json_schema(mode=mode)
        assert set(schema["required"]) == set(PaginationMeta.model_fields) | {"items"}
        item = schema["properties"]["items"]["items"]
        nested = schema
        for part in item["$ref"][2:].split("/"):
            nested = nested[part]
        assert set(nested["required"]) == set(RestaurantResponse.model_fields)
        assert nested["additionalProperties"] is False
        assert schema["properties"]["items"]["maxItems"] == 100
        assert not set(nested["properties"]) & {
            "owner_id",
            "user_id",
            "tenant_id",
            "role",
            "tax_rate",
            "tax_enabled",
            "operating_hours",
        }

    def test_fastapi_contract(self, listing_record):
        app = FastAPI()
        response = RestaurantListResponse.from_query(
            PaginationQuery(), 1, [listing_record]
        )

        @app.get("/restaurants", response_model=RestaurantListResponse)
        def listing(query: Annotated[RestaurantListQuery, Query()]):
            return RestaurantListResponse.from_query(
                query, 1, [listing_record] if query.page == 1 else []
            )

        @app.get("/invalid", response_model=RestaurantListResponse)
        def invalid():
            return response.model_copy(update={"items": ()})

        with TestClient(app, raise_server_exceptions=False) as client:
            result = client.get("/restaurants?page=1&limit=20&status=all")
            assert result.status_code == 200
            assert result.json() == response.to_response_dict()
            assert client.get("/restaurants?page=2").json()["items"] == []
            for params in ["page=0", "limit=101", "status=unknown", "tenant_id=x"]:
                assert client.get("/restaurants?" + params).status_code == 422
            assert client.get("/invalid").status_code == 500
            spec = client.get("/openapi.json").json()
            operation = spec["paths"]["/restaurants"]["get"]
            assert {p["name"] for p in operation["parameters"]} == {
                "page",
                "limit",
                "search",
                "status",
            }
            ref = operation["responses"]["200"]["content"]["application/json"][
                "schema"
            ]["$ref"]
            assert ref.split("/")[-1] in spec["components"]["schemas"]
