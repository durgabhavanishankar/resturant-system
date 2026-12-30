from datetime import date

import pytest
from sqlalchemy import text

from app.api.routes.analytics import QUERIES
from app.main import app
from app.services.reconciliation import bounds


@pytest.mark.parametrize("report", sorted(QUERIES))
def test_query_scope(report):
    query = text(QUERIES[report])
    assert {"rid", "start", "end"} <= set(query.compile().params)
    assert "restaurant_id" in QUERIES[report]


def test_route_registered():
    assert "/api/v1/restaurants/{rid}/analytics/{report}" in app.openapi()["paths"]


def test_invalid_range():
    with pytest.raises(ValueError):
        bounds(date(2026, 2, 1), date(2026, 1, 1), "Asia/Kolkata")
