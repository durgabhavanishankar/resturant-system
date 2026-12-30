import pytest
from fastapi import HTTPException
from pydantic import ValidationError

from app.api.routes.kitchen_tickets import Change, Priority
from app.services.kitchen_tickets import aggregate, route_station


@pytest.mark.parametrize(
    "states,expected",
    [
        (["pending"], "pending"),
        (["ready", "pending"], "preparing"),
        (["preparing"], "preparing"),
        (["ready", "ready"], "ready"),
        (["cancelled"], "cancelled"),
        (["ready", "cancelled"], "ready"),
    ],
)
def test_aggregate(states, expected):
    assert aggregate(states) == expected


@pytest.mark.parametrize(
    "items,categories,default,expected",
    [({1: 3}, {2: 4}, 5, 3), ({}, {2: 4}, 5, 4), ({}, {}, 5, 5)],
)
def test_routing(items, categories, default, expected):
    assert route_station(1, 2, items, categories, default, {3, 4, 5}) == expected


def test_inactive_route():
    with pytest.raises(HTTPException) as exc:
        route_station(1, 2, {1: 3}, {}, 5, {5})
    assert exc.value.status_code == 409


@pytest.mark.parametrize("value", [-1, 101, True])
def test_priority_validation(value):
    with pytest.raises(ValidationError):
        Priority(priority=value)


def test_no_independent_cancel():
    with pytest.raises(ValidationError):
        Change(expected="pending", status="cancelled")
