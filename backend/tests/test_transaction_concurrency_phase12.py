"""Disposable live concurrency checks; committed fixtures must be discarded."""

import os
from uuid import uuid4

import httpx
import pytest
from test_phase06_live_acceptance import data, parallel, populated, selection, start


@pytest.mark.integration
@pytest.mark.parametrize("workers", [4, 8])
def test_cart_and_checkout_contention(workers):
    assert os.getenv("PHASE71_DISPOSABLE_CONFIRMED") == "1"
    assert os.getenv("RESTAURANT_PHASE06_LIVE") == "1"
    with httpx.Client(base_url=os.environ["PHASE06_API"], timeout=60) as api:
        headers, cart = start(api)
        responses = parallel(
            api, "/public/cart/items", headers, [selection(cart)] * workers
        )
        assert sorted(r.status_code for r in responses) == [201] + [409] * (workers - 1)
        cart = data(api.get("/public/cart", headers=headers), 200)
        assert len(cart["items"]) == 1
        body = {"version": cart["version"], "idempotency_key": uuid4().hex}
        orders = [
            data(r, 201)
            for r in parallel(api, "/public/orders", headers, [body] * workers)
        ]
        assert len({r["id"] for r in orders}) == 1
        assert all(r["total"] == cart["subtotal"] for r in orders)
        other, _ = start(api)
        path = "/public/orders/" + orders[0]["id"]
        assert api.get(path, headers=other).status_code == 404
        assert data(api.get(path, headers=headers), 200)["id"] == orders[0]["id"]


@pytest.mark.integration
def test_distinct_checkout_keys_four_way():
    assert os.getenv("PHASE71_DISPOSABLE_CONFIRMED") == "1"
    with httpx.Client(base_url=os.environ["PHASE06_API"], timeout=60) as api:
        headers, cart = start(api)
        cart = populated(api, headers, cart)
        bodies = [
            {"version": cart["version"], "idempotency_key": uuid4().hex}
            for _ in range(4)
        ]
        responses = parallel(api, "/public/orders", headers, bodies)
        assert sum(r.status_code == 201 for r in responses) == 1
        assert all(r.status_code in (201, 404, 409) for r in responses)
