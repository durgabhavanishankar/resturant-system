from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.schemas.menu_api import QuoteRequest


def test_duplicate_options():
    oid = uuid4()
    with pytest.raises(ValidationError):
        QuoteRequest(option_ids=[oid, oid])


@pytest.mark.parametrize("quantity", [0, 101, True])
def test_invalid_quantity(quantity):
    with pytest.raises(ValidationError):
        QuoteRequest(quantity=quantity)


def test_default_quote():
    assert QuoteRequest().quantity == 1
    assert QuoteRequest().option_ids == []


def test_json_uuid_inputs():
    from app.schemas.menu_api import MenuItemCreate

    oid = uuid4()
    assert (
        MenuItemCreate(category_id=str(oid), name="Tea", price="12.50").category_id
        == oid
    )
    assert QuoteRequest(variant_id=str(oid), option_ids=[str(oid)]).variant_id == oid
