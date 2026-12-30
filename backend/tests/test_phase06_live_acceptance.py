"""Opt-in HTTP acceptance against a disposable running RestaurantOS instance."""

import os
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import uuid4

import httpx
import pytest

pytestmark = pytest.mark.skipif(
    os.getenv("RESTAURANT_PHASE06_LIVE") != "1",
    reason="Disposable live instance required",
)


@pytest.fixture
def api():
    with httpx.Client(
        base_url=os.getenv("PHASE06_API", "http://127.0.0.1:8000/api/v1"), timeout=30
    ) as client:
        yield client


def required(name):
    value = os.getenv(name)
    assert value, f"Missing {name}"
    return value


def data(response, status):
    assert response.status_code == status, (
        f"Expected {status}, got {response.status_code}"
    )
    return response.json()["data"]


def start(api):
    result = data(
        api.post("/public/tables/" + required("PHASE06_QR") + "/customer-sessions"), 201
    )
    return {"Authorization": "Bearer " + result["session_token"]}, result["cart"]


def selection(cart):
    return {
        "version": cart["version"],
        "menu_item_id": required("PHASE06_ITEM"),
        "quantity": 1,
        "variant_id": None,
        "option_ids": [],
    }


def populated(api, headers, cart):
    return data(
        api.post("/public/cart/items", headers=headers, json=selection(cart)), 201
    )


def parallel(api, path, headers, bodies):
    barrier = Barrier(len(bodies))

    def send(body):
        barrier.wait(timeout=10)
        return api.post(path, headers=headers, json=body)

    with ThreadPoolExecutor(max_workers=len(bodies)) as pool:
        return list(pool.map(send, bodies))


def test_missing_invalid_credentials(api):
    for headers in ({}, {"Authorization": "Bearer invalid"}):
        assert api.get("/public/cart", headers=headers).status_code == 401


def test_invalid_qr(api):
    assert api.post("/public/tables/invalid/customer-sessions").status_code == 404


def test_empty_checkout_and_price_injection(api):
    headers, cart = start(api)
    body = {"version": cart["version"], "idempotency_key": uuid4().hex}
    assert api.post("/public/orders", headers=headers, json=body).status_code == 422
    assert (
        api.post(
            "/public/orders", headers=headers, json={**body, "total": 0}
        ).status_code
        == 422
    )
    assert (
        api.post(
            "/public/cart/items", headers=headers, json={**selection(cart), "price": 0}
        ).status_code
        == 422
    )


def test_concurrent_cart_version(api):
    headers, cart = start(api)
    responses = parallel(api, "/public/cart/items", headers, [selection(cart)] * 2)
    assert sorted(r.status_code for r in responses) == [201, 409]
    current = data(api.get("/public/cart", headers=headers), 200)
    assert len(current["items"]) == 1


def test_concurrent_checkout_and_isolation(api):
    headers, cart = start(api)
    cart = populated(api, headers, cart)
    body = {"version": cart["version"], "idempotency_key": uuid4().hex}
    responses = parallel(api, "/public/orders", headers, [body, body])
    first, second = [data(r, 201) for r in responses]
    assert first["id"] == second["id"]
    assert first["number"] == second["number"]
    assert first["status"] == "pending"
    assert first["total"] == cart["subtotal"]
    assert (
        data(api.post("/public/orders", headers=headers, json=body), 201)["id"]
        == first["id"]
    )
    assert (
        api.post(
            "/public/orders",
            headers=headers,
            json={**body, "version": body["version"] + 1},
        ).status_code
        == 409
    )
    other, _ = start(api)
    path = "/public/orders/" + first["id"]
    assert api.get(path, headers=other).status_code == 404
    assert data(api.get(path, headers=headers), 200)["id"] == first["id"]
    assert api.get(
        "/restaurants/" + required("PHASE06_RESTAURANT") + "/orders", headers=headers
    ).status_code in (401, 403)


def test_different_keys_same_cart(api):
    headers, cart = start(api)
    cart = populated(api, headers, cart)
    responses = parallel(
        api,
        "/public/orders",
        headers,
        [
            {"version": cart["version"], "idempotency_key": uuid4().hex}
            for _ in range(2)
        ],
    )
    assert sum(r.status_code == 201 for r in responses) == 1
    assert all(r.status_code in (201, 404, 409) for r in responses)


def test_closed_session(api):
    headers, _ = start(api)
    data(api.post("/public/customer-session/close", headers=headers), 200)
    assert api.get("/public/cart", headers=headers).status_code == 401
