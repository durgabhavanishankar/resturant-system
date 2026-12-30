"""Automated tests for pagination schemas."""

import json
from decimal import Decimal
from fractions import Fraction

import pytest
from pydantic import ValidationError

from app.schemas.pagination import (
    DEFAULT_LIMIT,
    DEFAULT_PAGE,
    MAX_END_OFFSET,
    MAX_LIMIT,
    MAX_OFFSET,
    MAX_PAGE,
    MIN_LIMIT,
    MIN_PAGE,
    POSITIVE_INTEGER_PATTERN,
    POSITIVE_INTEGER_REGEX,
    PaginatedResponse,
    PaginationMeta,
    PaginationQuery,
    calculate_total_pages,
    normalize_pagination_integer,
)

pytestmark = pytest.mark.unit


# ============================================================
# Step 11A: Infrastructure tests
# ============================================================


class TestPaginationInfrastructure:
    """Verify the public pagination schema infrastructure."""

    def test_pagination_constants_available(self):
        assert DEFAULT_PAGE == 1
        assert DEFAULT_LIMIT == 20

        assert MIN_PAGE == 1
        assert MAX_PAGE == 10_000

        assert MIN_LIMIT == 1
        assert MAX_LIMIT == 100

    def test_pagination_query_available(self):
        query = PaginationQuery()

        assert isinstance(query, PaginationQuery)
        assert query.page == DEFAULT_PAGE
        assert query.limit == DEFAULT_LIMIT

    def test_pagination_meta_available(self):
        query = PaginationQuery()

        meta = PaginationMeta.from_query(
            query=query,
            total=0,
        )

        assert isinstance(meta, PaginationMeta)
        assert meta.total == 0
        assert meta.total_pages == 0

    def test_generic_response_available(self):
        query = PaginationQuery(limit=3)

        response = PaginatedResponse[int].from_query(
            query=query,
            total=3,
            items=[1, 2, 3],
        )

        assert response.items == (1, 2, 3)
        assert response.total == 3
        assert response.total_pages == 1

    def test_generic_response_inheritance(self):
        assert issubclass(
            PaginatedResponse[int],
            PaginationMeta,
        )


# ============================================================
# Step 11B: Pagination constants
# ============================================================


class TestPaginationConstants:
    """Verify pagination configuration and derived constants."""

    @pytest.mark.parametrize(
        ("actual", "expected"),
        [
            (DEFAULT_PAGE, 1),
            (DEFAULT_LIMIT, 20),
            (MIN_PAGE, 1),
            (MAX_PAGE, 10_000),
            (MIN_LIMIT, 1),
            (MAX_LIMIT, 100),
            (MAX_OFFSET, 999_900),
            (MAX_END_OFFSET, 1_000_000),
        ],
    )
    def test_constant_values(self, actual, expected):
        assert type(actual) is int
        assert actual == expected

    def test_default_page_within_bounds(self):
        assert MIN_PAGE <= DEFAULT_PAGE <= MAX_PAGE

    def test_default_limit_within_bounds(self):
        assert MIN_LIMIT <= DEFAULT_LIMIT <= MAX_LIMIT

    def test_maximum_offset_formula(self):
        assert MAX_OFFSET == (MAX_PAGE - 1) * MAX_LIMIT

    def test_maximum_end_offset_formula(self):
        assert MAX_END_OFFSET == MAX_PAGE * MAX_LIMIT

    def test_offset_relationship(self):
        assert MAX_END_OFFSET - MAX_OFFSET == MAX_LIMIT

    def test_regex_pattern_consistency(self):
        assert POSITIVE_INTEGER_PATTERN == r"[1-9][0-9]*"

        assert POSITIVE_INTEGER_REGEX.pattern == POSITIVE_INTEGER_PATTERN


# ============================================================
# Canonical positive integer regular expression
# ============================================================


class TestPositiveIntegerPattern:
    """Verify canonical ASCII integer string matching."""

    @pytest.mark.parametrize(
        "value",
        [
            "1",
            "2",
            "9",
            "10",
            "20",
            "99",
            "100",
            "999",
            "1000",
            "10000",
            "99999999999999999999",
        ],
    )
    def test_valid_canonical_strings(self, value):
        assert POSITIVE_INTEGER_REGEX.fullmatch(value) is not None

    @pytest.mark.parametrize(
        "value",
        [
            "",
            "0",
            "00",
            "01",
            "001",
            "-1",
            "+1",
            "1.0",
            "1e2",
            "1_000",
            "1,000",
            " 1",
            "1 ",
            "\t1",
            "1\n",
            "1\r",
            "1\x00",
            "1 2",
            "abc",
            "1a",
            "١",
            "１",
            "१",
            "౧",
            "1٢",
        ],
    )
    def test_invalid_canonical_strings(self, value):
        assert POSITIVE_INTEGER_REGEX.fullmatch(value) is None


# ============================================================
# Valid integer normalization
# ============================================================


class TestValidPaginationNormalization:
    """Verify valid native and canonical string inputs."""

    @pytest.mark.parametrize(
        ("value", "expected"),
        [
            (1, 1),
            (2, 2),
            (20, 20),
            (100, 100),
            (9999, 9999),
            (10000, 10000),
            ("1", 1),
            ("2", 2),
            ("20", 20),
            ("100", 100),
            ("9999", 9999),
            ("10000", 10000),
        ],
    )
    def test_valid_page_values(self, value, expected):
        result = normalize_pagination_integer(
            value,
            field_name="page",
            minimum=MIN_PAGE,
            maximum=MAX_PAGE,
        )

        assert type(result) is int
        assert result == expected

    @pytest.mark.parametrize(
        ("value", "expected"),
        [
            (1, 1),
            (2, 2),
            (20, 20),
            (50, 50),
            (99, 99),
            (100, 100),
            ("1", 1),
            ("2", 2),
            ("20", 20),
            ("50", 50),
            ("99", 99),
            ("100", 100),
        ],
    )
    def test_valid_limit_values(self, value, expected):
        result = normalize_pagination_integer(
            value,
            field_name="limit",
            minimum=MIN_LIMIT,
            maximum=MAX_LIMIT,
        )

        assert type(result) is int
        assert result == expected

    @pytest.mark.parametrize(
        "value",
        [5, "5", 10, "10", 15, "15"],
    )
    def test_custom_integer_bounds(self, value):
        result = normalize_pagination_integer(
            value,
            field_name="custom",
            minimum=5,
            maximum=15,
        )

        assert type(result) is int
        assert result == int(value)

    @pytest.mark.parametrize(
        "value",
        [7, "7"],
    )
    def test_equal_minimum_and_maximum(self, value):
        result = normalize_pagination_integer(
            value,
            field_name="custom",
            minimum=7,
            maximum=7,
        )

        assert result == 7


# ============================================================
# Invalid integer types
# ============================================================


class IntegerSubclass(int):
    """Synthetic integer subclass for strict type testing."""


class TestInvalidPaginationTypes:
    """Reject unsupported types without implicit coercion."""

    @pytest.mark.parametrize(
        "value",
        [
            True,
            False,
            None,
            1.0,
            20.0,
            1.5,
            float("nan"),
            float("inf"),
            float("-inf"),
            Decimal("1"),
            Decimal("1.0"),
            Fraction(1, 1),
            complex(1, 0),
            b"1",
            bytearray(b"1"),
            memoryview(b"1"),
            [],
            [1],
            (),
            (1,),
            {},
            {"page": 1},
            set(),
            {1},
            frozenset({1}),
            range(1),
            object(),
            IntegerSubclass(1),
        ],
    )
    @pytest.mark.parametrize(
        ("field_name", "minimum", "maximum"),
        [
            ("page", MIN_PAGE, MAX_PAGE),
            ("limit", MIN_LIMIT, MAX_LIMIT),
        ],
    )
    def test_unsupported_types(
        self,
        value,
        field_name,
        minimum,
        maximum,
    ):
        with pytest.raises(
            ValueError,
            match=(
                rf"^{field_name} must be an integer "
                r"or a canonical integer string\.$"
            ),
        ):
            normalize_pagination_integer(
                value,
                field_name=field_name,
                minimum=minimum,
                maximum=maximum,
            )


# ============================================================
# Invalid canonical strings
# ============================================================


class TestInvalidPaginationStrings:
    """Reject noncanonical string representations."""

    @pytest.mark.parametrize(
        "value",
        [
            "",
            "0",
            "00",
            "01",
            "001",
            "-1",
            "+1",
            "1.0",
            "1e2",
            "1_0",
            "1,0",
            " 1",
            "1 ",
            "\t1",
            "1\n",
            "1\r",
            "1\x00",
            "1 2",
            "abc",
            "1a",
            "١",
            "１",
            "१",
            "౧",
            "1٢",
        ],
    )
    @pytest.mark.parametrize(
        ("field_name", "minimum", "maximum"),
        [
            ("page", MIN_PAGE, MAX_PAGE),
            ("limit", MIN_LIMIT, MAX_LIMIT),
        ],
    )
    def test_noncanonical_strings(
        self,
        value,
        field_name,
        minimum,
        maximum,
    ):
        with pytest.raises(
            ValueError,
            match=(
                rf"^{field_name} must be a canonical "
                r"positive ASCII integer\.$"
            ),
        ):
            normalize_pagination_integer(
                value,
                field_name=field_name,
                minimum=minimum,
                maximum=maximum,
            )


# ============================================================
# Oversized integer strings
# ============================================================


class TestOversizedPaginationStrings:
    """Reject oversized raw strings before integer conversion."""

    @pytest.mark.parametrize(
        ("field_name", "minimum", "maximum", "value"),
        [
            ("page", 1, 10000, "100000"),
            ("page", 1, 10000, "999999"),
            ("page", 1, 10000, "1" * 100),
            ("page", 1, 10000, "9" * 1000),
            ("page", 1, 10000, "9" * 10000),
            ("page", 1, 10000, "0" * 100),
            ("page", 1, 10000, "a" * 100),
            ("limit", 1, 100, "1000"),
            ("limit", 1, 100, "9999"),
            ("limit", 1, 100, "1" * 100),
            ("limit", 1, 100, "9" * 1000),
            ("limit", 1, 100, "9" * 10000),
            ("limit", 1, 100, "0" * 100),
            ("limit", 1, 100, "a" * 100),
        ],
    )
    def test_oversized_strings(
        self,
        field_name,
        minimum,
        maximum,
        value,
    ):
        with pytest.raises(
            ValueError,
            match=(
                rf"^{field_name} exceeds the maximum "
                r"supported integer length\.$"
            ),
        ):
            normalize_pagination_integer(
                value,
                field_name=field_name,
                minimum=minimum,
                maximum=maximum,
            )


# ============================================================
# Minimum and maximum boundaries
# ============================================================


class TestPaginationNormalizationBoundaries:
    """Verify lower and upper integer boundaries."""

    @pytest.mark.parametrize(
        ("field_name", "minimum", "maximum", "value"),
        [
            ("page", 1, 10000, 0),
            ("page", 1, 10000, -1),
            ("page", 1, 10000, -10000),
            ("page", 1, 10000, -(10**100)),
            ("limit", 1, 100, 0),
            ("limit", 1, 100, -1),
            ("limit", 1, 100, -100),
            ("limit", 1, 100, -(10**100)),
            ("custom", 5, 15, 4),
            ("custom", 5, 15, "4"),
            ("custom", 7, 7, 6),
            ("custom", 7, 7, "6"),
        ],
    )
    def test_below_minimum(
        self,
        field_name,
        minimum,
        maximum,
        value,
    ):
        with pytest.raises(
            ValueError,
            match=(
                rf"^{field_name} must be at least "
                rf"{minimum}\.$"
            ),
        ):
            normalize_pagination_integer(
                value,
                field_name=field_name,
                minimum=minimum,
                maximum=maximum,
            )

    @pytest.mark.parametrize(
        ("field_name", "minimum", "maximum", "value"),
        [
            ("page", 1, 10000, 10001),
            ("page", 1, 10000, 99999),
            ("page", 1, 10000, "10001"),
            ("page", 1, 10000, "99999"),
            ("page", 1, 10000, 10**100),
            ("limit", 1, 100, 101),
            ("limit", 1, 100, 999),
            ("limit", 1, 100, "101"),
            ("limit", 1, 100, "999"),
            ("limit", 1, 100, 10**100),
            ("custom", 5, 15, 16),
            ("custom", 5, 15, "16"),
            ("custom", 7, 7, 8),
            ("custom", 7, 7, "8"),
        ],
    )
    def test_above_maximum(
        self,
        field_name,
        minimum,
        maximum,
        value,
    ):
        with pytest.raises(
            ValueError,
            match=(
                rf"^{field_name} must not exceed "
                rf"{maximum}\.$"
            ),
        ):
            normalize_pagination_integer(
                value,
                field_name=field_name,
                minimum=minimum,
                maximum=maximum,
            )


# ============================================================
# Normalization consistency
# ============================================================


class TestPaginationNormalizationConsistency:
    """Verify equivalent inputs produce equivalent results."""

    @pytest.mark.parametrize(
        "value",
        [1, 2, 10, 20, 99, 100, 9999, 10000],
    )
    def test_native_and_string_equivalence(self, value):
        native = normalize_pagination_integer(
            value,
            field_name="page",
            minimum=MIN_PAGE,
            maximum=MAX_PAGE,
        )

        string = normalize_pagination_integer(
            str(value),
            field_name="page",
            minimum=MIN_PAGE,
            maximum=MAX_PAGE,
        )

        assert native == string
        assert type(native) is int
        assert type(string) is int

    @pytest.mark.parametrize(
        "value",
        [1, 20, 100, "1", "20", "100"],
    )
    def test_normalization_idempotency(self, value):
        first = normalize_pagination_integer(
            value,
            field_name="limit",
            minimum=MIN_LIMIT,
            maximum=MAX_LIMIT,
        )

        second = normalize_pagination_integer(
            first,
            field_name="limit",
            minimum=MIN_LIMIT,
            maximum=MAX_LIMIT,
        )

        assert first == second
        assert type(second) is int


# Accelerated Milestone 2.1


class TestPaginationQueryContract:
    @pytest.mark.parametrize("page", [1, 2, 10000, "1", "2", "10000"])
    @pytest.mark.parametrize("limit", [1, 20, 100, "1", "20", "100"])
    def test_query(self, page, limit):
        query = PaginationQuery(page=page, limit=limit)
        assert query.to_query_dict() == {"page": int(page), "limit": int(limit)}
        assert query.offset == (int(page) - 1) * int(limit)
        assert query.end_offset == int(page) * int(limit)
        assert PaginationQuery.model_validate_json(query.model_dump_json()) == query

    @pytest.mark.parametrize("field", ["page", "limit"])
    @pytest.mark.parametrize("value", [None, True, 0, -1, 1.0, "01", " 1", "١", 10001])
    def test_invalid_query(self, field, value):
        with pytest.raises(ValidationError):
            PaginationQuery(**{field: value})

    def test_frozen_and_extra(self):
        with pytest.raises(ValidationError):
            PaginationQuery(owner_id="x")
        with pytest.raises(ValidationError):
            PaginationQuery().page = 2
        with pytest.raises(ValidationError):
            PaginationQuery.model_validate(PaginationQuery.model_construct(page=0))


class TestTotalPages:
    @pytest.mark.parametrize(
        "total,limit,expected",
        [
            (0, 1, 0),
            (1, 20, 1),
            (20, 20, 1),
            (21, 20, 2),
            (10**30 + 1, 100, 10**28 + 1),
        ],
    )
    def test_calculation(self, total, limit, expected):
        assert calculate_total_pages(total, limit) == expected

    @pytest.mark.parametrize(
        "total,limit",
        [(True, 1), ("1", 1), (-1, 1), (1, True), (1, "1"), (1, 0), (1, 101)],
    )
    def test_invalid_calculation(self, total, limit):
        with pytest.raises(ValueError):
            calculate_total_pages(total, limit)


class TestPaginationMetaContract:
    @pytest.mark.parametrize("page", [1, 2, 3, 10000])
    @pytest.mark.parametrize("limit", [1, 20, 100])
    @pytest.mark.parametrize("total", [0, 1, 20, 21, 45, 1000001])
    def test_metadata(self, page, limit, total):
        query = PaginationQuery(page=page, limit=limit)
        meta = PaginationMeta.from_query(query, total)
        pages = (total + limit - 1) // limit
        assert meta.to_meta_dict() == dict(
            page=page,
            limit=limit,
            total=total,
            total_pages=pages,
            has_next=page < pages and page < MAX_PAGE,
            has_previous=total > 0 and page > 1,
        )
        assert meta.offset == query.offset
        assert meta.end_offset == query.end_offset
        assert meta.expected_item_count == max(0, min(limit, total - query.offset))
        assert meta.is_empty == (total == 0)
        assert meta.is_out_of_range == (page > max(1, pages))
        assert PaginationMeta.model_validate_json(meta.model_dump_json()) == meta

    @pytest.mark.parametrize(
        "override",
        [
            {"total_pages": 9},
            {"has_next": True},
            {"has_previous": True},
            {"total": -1},
            {"page": "1"},
            {"limit": True},
            {"total": "2"},
            {"has_next": 0},
            {"extra": 1},
        ],
    )
    def test_invalid_metadata(self, override):
        data = PaginationMeta.from_query(PaginationQuery(), 2).to_meta_dict()
        with pytest.raises(ValidationError):
            PaginationMeta.model_validate(data | override)

    def test_invalid_factory(self):
        with pytest.raises(ValueError):
            PaginationMeta.from_query({}, 1)
        with pytest.raises(ValidationError):
            PaginationMeta.from_query(PaginationQuery.model_construct(page=0), 1)

    @pytest.mark.parametrize("field", list(PaginationMeta.model_fields))
    def test_required_metadata(self, field):
        data = PaginationMeta.from_query(PaginationQuery(), 0).to_meta_dict()
        del data[field]
        with pytest.raises(ValidationError):
            PaginationMeta.model_validate(data)


class TestGenericPaginationContract:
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
    @pytest.mark.parametrize("item_type", [int, str])
    def test_factories_and_serialization(self, page, limit, total, item_type):
        query = PaginationQuery(page=page, limit=limit)
        meta = PaginationMeta.from_query(query, total)
        items = [item_type(i) for i in range(meta.expected_item_count)]
        model = PaginatedResponse[item_type]
        response = model.from_query(query, total, items)
        assert response == model.from_meta(meta, tuple(items))
        assert response.items == tuple(items)
        assert response.item_count == len(items)
        assert response.has_items == bool(items)
        assert response.to_meta_dict() == meta.to_meta_dict()
        assert response.to_response_dict() == meta.to_meta_dict() | {"items": items}
        assert model.model_validate_json(response.model_dump_json()) == response
        assert model.model_validate(response.model_dump()) == response
        items.append(item_type(999))
        assert response.item_count == meta.expected_item_count

    @pytest.mark.parametrize(
        "items",
        [
            None,
            True,
            1,
            "1",
            {},
            {1},
            frozenset({1}),
            range(1),
            [1] * 101,
            [],
            [1, 2],
            ["1"],
            [True],
        ],
    )
    def test_invalid_items(self, items):
        with pytest.raises(ValidationError):
            PaginatedResponse[int].from_query(PaginationQuery(), 1, items)

    def test_invalid_iterator(self):
        with pytest.raises(ValidationError):
            PaginatedResponse[int].from_query(PaginationQuery(), 1, iter([1]))

    def test_invalid_meta(self):
        with pytest.raises(ValueError):
            PaginatedResponse[int].from_meta({}, [])
        meta = PaginationMeta.from_query(PaginationQuery(), 0)
        with pytest.raises(ValidationError):
            PaginatedResponse[int].from_meta(
                meta.model_copy(update={"total_pages": 1}), []
            )

    def test_revalidation(self):
        model = PaginatedResponse[int]
        response = model.from_query(PaginationQuery(), 1, [1])
        with pytest.raises(ValidationError):
            model.model_validate(response.model_copy(update={"items": ()}))
        with pytest.raises(ValidationError):
            response.items = ()
        with pytest.raises(ValidationError):
            model.model_validate_json(
                json.dumps(response.to_response_dict() | {"items": ["1"]})
            )

    @pytest.mark.parametrize("mode", ["validation", "serialization"])
    def test_schema(self, mode):
        schema = PaginatedResponse[int].model_json_schema(mode=mode)
        assert schema["additionalProperties"] is False
        assert set(schema["required"]) == set(PaginationMeta.model_fields) | {"items"}
        assert schema["properties"]["items"]["type"] == "array"
        assert schema["properties"]["items"]["maxItems"] == MAX_LIMIT
        assert schema["properties"]["items"]["items"]["type"] == "integer"
