from decimal import Decimal
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from app.api.routes.public_menu import _windows, public, throttle
from app.core.table_qr import valid_table_qr_token


def test_projection_excludes_private_fields():
    row = SimpleNamespace(name="Dish", price=Decimal("12.30"), storage_path="private")
    assert public(row, "name", "price") == {"name": "Dish", "price": "12.30"}


def test_rate_limit_and_reset():
    _windows.clear()
    try:
        for _ in range(120):
            throttle("test", 0)
        with pytest.raises(HTTPException) as exc:
            throttle("test", 1)
        assert exc.value.status_code == 429
        throttle("test", 60)
    finally:
        _windows.clear()


@pytest.mark.parametrize("token", ["", "../secret", "a" * 42, "a" * 44])
def test_invalid_token(token):
    assert not valid_table_qr_token(token)
