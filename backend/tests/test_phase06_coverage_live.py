"""Additional live customer lifecycle checks; disposable database only."""

import os
from decimal import Decimal
from uuid import uuid4

import httpx
import pytest

pytestmark = pytest.mark.skipif(
    os.getenv("RESTAURANT_PHASE06_LIVE") != "1",
    reason="Disposable live instance required",
)


def test_cart_full_lifecycle():
    with httpx.Client(base_url=os.environ["PHASE06_API"], timeout=30) as api:

        def data(response, status=200):
            assert response.status_code == status
            return response.json()["data"]

        session = data(
            api.post(
                "/public/tables/" + os.environ["PHASE06_QR"] + "/customer-sessions"
            ),
            201,
        )
        headers = {"Authorization": "Bearer " + session["session_token"]}

        def post(path, body=None, status=200):
            return data(api.post(path, headers=headers, json=body), status)

        try:
            assert (
                data(api.get("/public/customer-session", headers=headers))["status"]
                == "active"
            )
            cart = post("/public/cart")
            selection = {
                "version": cart["version"],
                "menu_item_id": os.environ["PHASE06_ITEM"],
                "quantity": 1,
                "option_ids": [],
            }
            cart = post("/public/cart/items", selection, 201)
            line = cart["items"][0]
            cart = data(
                api.patch(
                    "/public/cart/items/" + line["id"],
                    headers=headers,
                    json={"version": cart["version"], "quantity": 2},
                )
            )
            assert cart["items"][0]["quantity"] == 2
            assert Decimal(cart["subtotal"]) == 2 * Decimal(line["unit_price"])
            assert (
                api.post(
                    "/public/cart/items/" + str(uuid4()) + "/remove",
                    headers=headers,
                    json={"version": cart["version"]},
                ).status_code
                == 404
            )
            cart = post(
                "/public/cart/items/" + line["id"] + "/remove",
                {"version": cart["version"]},
            )
            assert cart["items"] == [] and Decimal(cart["subtotal"]) == 0
            cart = post(
                "/public/cart/items", {**selection, "version": cart["version"]}, 201
            )
            cart = post("/public/cart/clear", {"version": cart["version"]})
            assert cart["items"] == []
            cart = post("/public/cart/abandon", {"version": cart["version"]})
            assert cart["status"] == "abandoned"
            assert api.get("/public/cart", headers=headers).status_code == 404
            assert post("/public/cart")["status"] == "active"
        finally:
            post("/public/customer-session/close")


def test_public_menu_read():
    with httpx.Client(base_url=os.environ["PHASE06_API"], timeout=30) as api:
        path = "/public/tables/" + os.environ["PHASE06_QR"] + "/menu"
        for suffix in (
            "",
            "/categories",
            "/items",
            "/items/" + os.environ["PHASE06_ITEM"],
        ):
            response = api.get(path + suffix)
            assert response.status_code == 200
            assert response.headers["Cache-Control"] == "no-store"
            assert response.json()["status"] == "success"
        response = api.post(
            path + "/items/" + os.environ["PHASE06_ITEM"] + "/quote",
            json={"quantity": 2, "option_ids": []},
        )
        assert response.status_code == 200
        quote = response.json()["data"]
        assert Decimal(quote["subtotal"]) == 2 * Decimal(quote["unit_price"])
        assert api.get("/public/tables/invalid/menu").status_code == 404
