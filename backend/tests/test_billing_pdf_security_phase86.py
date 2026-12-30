"""Disposable database HTTP acceptance for kitchen checkout and preparation."""

import asyncio
import os
from base64 import b64decode
from uuid import uuid4

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool
from test_kitchen_extended_phase71 import seed

from app.api.dependencies.restaurant_access import get_authenticated_user_id
from app.core.config import get_settings
from app.db.session import get_db
from app.main import app


@pytest.mark.integration
async def test_billing_pdf_security_phase86(monkeypatch):
    assert os.getenv("RESTAURANT_LIVE_TESTS") == "1"
    assert os.getenv("PHASE71_DISPOSABLE_CONFIRMED") == "1"
    engine = create_async_engine(get_settings().database_url, poolclass=NullPool)
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    users = {
        r: uuid4()
        for r in ("owner", "admin", "manager", "kitchen", "waiter", "cashier")
    }
    role = "owner"
    old = app.dependency_overrides.copy()

    async def db():
        async with sessions() as session:
            yield session

    async def identity():
        return users[role]

    try:
        async with engine.begin() as conn:
            d = await seed(conn)
            e = await seed(conn)
            # Phase 7.2B QR fixture correction
            from app.core.table_qr import generate_table_qr_token, valid_table_qr_token

            valid_qr = generate_table_qr_token()
            assert valid_table_qr_token(valid_qr)
            await conn.execute(
                text(
                    "UPDATE restaurant_tables "
                    "SET qr_token=:qr, is_active=true "
                    "WHERE restaurant_id=:rid"
                ),
                {"qr": valid_qr, "rid": d["a"]},
            )
            qr = (
                await conn.execute(
                    text(
                        "SELECT qr_token FROM restaurant_tables WHERE restaurant_id=:a"
                    ),
                    d,
                )
            ).scalar_one()
            for name, uid in users.items():
                await conn.execute(
                    text(
                        "INSERT INTO staff_members (id,restaurant_id,user_id,role,full_name,is_active) VALUES (:id,:rid,:uid,:role,'Kitchen test',true)"
                    ),
                    dict(id=uuid4(), rid=d["a"], uid=uid, role=name),
                )
            await conn.execute(
                text(
                    "UPDATE restaurants SET is_active=true, tax_enabled=true, tax_rate=5 WHERE id=:a"
                ),
                d,
            )

            # Initialize the independent second restaurant.
            qr2 = generate_table_qr_token()
            assert valid_table_qr_token(qr2)
            assert qr2 != qr

            await conn.execute(
                text(
                    "UPDATE restaurant_tables "
                    "SET qr_token=:qr, is_active=true "
                    "WHERE restaurant_id=:rid"
                ),
                {"qr": qr2, "rid": e["a"]},
            )

            await conn.execute(
                text(
                    "UPDATE restaurants "
                    "SET is_active=true, "
                    "tax_enabled=true, tax_rate=5 "
                    "WHERE id=:rid"
                ),
                {"rid": e["a"]},
            )

            await conn.execute(
                text(
                    "INSERT INTO staff_members "
                    "(id, restaurant_id, user_id, role, "
                    "full_name, is_active) "
                    "VALUES "
                    "(:id, :rid, :uid, 'owner', "
                    "'Second restaurant owner', true)"
                ),
                {
                    "id": uuid4(),
                    "rid": e["a"],
                    "uid": users["owner"],
                },
            )

        app.dependency_overrides[get_db] = db
        app.dependency_overrides[get_authenticated_user_id] = identity
        base = f"/restaurants/{d['a']}"
        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://test/api/v1", timeout=60
        ) as client:

            async def call(method, path, status, body=None, headers=None):
                r = await client.request(method, path, json=body, headers=headers)
                assert r.status_code == status, (method, path, r.status_code, r.text)
                return r.json().get("data")

            async def cart():
                session = await call(
                    "POST", f"/public/tables/{qr}/customer-sessions", 201
                )
                headers = {"Authorization": "Bearer " + session["session_token"]}
                c = await call(
                    "POST",
                    "/public/cart/items",
                    201,
                    {
                        "version": session["cart"]["version"],
                        "menu_item_id": str(d["item"]),
                        "quantity": 1,
                        "variant_id": None,
                        "option_ids": [],
                    },
                    headers,
                )
                return headers, {
                    "version": c["version"],
                    "idempotency_key": uuid4().hex,
                }

            await call(
                "PATCH",
                base + "/kitchen/settings",
                200,
                {"default_station_id": str(d["s"])},
            )
            billing = base + "/billing"

            async def served():
                h, body = await cart()
                order = await call("POST", "/public/orders", 201, body, h)
                oid = order["id"]
                queue = await call("GET", base + "/kitchen/tickets", 200)
                ticket = next(t for t in queue if t["order_id"] == oid)
                path = base + "/kitchen/tickets/" + ticket["id"]
                op = base + "/orders/" + oid + "/status"
                await call(
                    "PATCH", op, 200, {"expected": "pending", "status": "accepted"}
                )
                await call(
                    "PATCH",
                    path + "/status",
                    200,
                    {"expected": "pending", "status": "preparing"},
                )
                rows = await call("GET", path + "/items", 200)
                for item in rows:
                    await call(
                        "PATCH",
                        path + "/items/" + item["id"] + "/status",
                        200,
                        {"expected": "preparing", "status": "ready"},
                    )
                await call("PATCH", op, 200, {"expected": "ready", "status": "served"})
                return oid

            settings = {"inclusive": False, "classification": "intra"}
            await call("PUT", billing + "/settings", 200, settings)
            first = await served()
            second = await served()
            a_billing = billing
            a_order = first
            base = f"/restaurants/{e['a']}"
            billing = base + "/billing"
            qr = qr2
            d, e = e, d
            await call(
                "PATCH",
                base + "/kitchen/settings",
                200,
                {"default_station_id": str(d["s"])},
            )
            await call("PUT", billing + "/settings", 200, settings)
            foreign = await served()
            b_billing = billing
            await call("POST", b_billing + "/quote", 404, {"order_ids": [a_order]})
            await call("POST", a_billing + "/quote", 404, {"order_ids": [foreign]})
            a = await call("POST", a_billing + "/bills", 201, {"order_ids": [first]})
            b = await call("POST", b_billing + "/bills", 201, {"order_ids": [foreign]})
            ap = a_billing + "/bills/" + a["id"]
            bp = b_billing + "/bills/" + b["id"]
            await call("GET", b_billing + "/bills/" + a["id"], 404)
            await call("GET", a_billing + "/bills/" + b["id"], 404)
            from datetime import datetime

            from app.api.routes import billing as billing_module

            class Fixed(datetime):
                @classmethod
                def now(cls, tz=None):
                    return cls(2027, 5, 1, 12, tzinfo=tz)

            with monkeypatch.context() as patch:
                patch.setattr(billing_module, "datetime", Fixed)
                x, y = await asyncio.gather(
                    call("POST", ap + "/finalize", 200),
                    call("POST", bp + "/finalize", 200),
                )
                assert x["invoice_number"] == y["invoice_number"] == "B2728-000000001"
            for paper in ("a4", "58", "80"):
                pdf = await call("GET", ap + "/pdf?paper=" + paper, 200)
                assert pdf["filename"].endswith(".pdf")
                assert b64decode(pdf["base64"], validate=True).startswith(b"%PDF-")
            await call("GET", ap + "/pdf?paper=bad", 422)
            await call("GET", b_billing + "/bills/" + a["id"] + "/pdf", 404)
            draft = await call(
                "POST", a_billing + "/bills", 201, {"order_ids": [second]}
            )
            dp = a_billing + "/bills/" + draft["id"]
            await call("GET", dp + "/pdf", 409)
            await call("POST", dp + "/cancel", 200)
            await call("GET", dp + "/pdf", 409)
            # All ten operations for each role; allowed writes use isolated orders or idempotent finalization.
            for role in users:
                denied = role in ("waiter", "kitchen")
                await call("GET", ap + "/pdf", 403 if denied else 200)
                manager = role in ("owner", "admin", "manager")
                for path in (
                    "/settings",
                    "/eligible-orders",
                    "/bills",
                    "/bills/" + a["id"],
                ):
                    await call("GET", a_billing + path, 403 if denied else 200)
                await call(
                    "PUT", a_billing + "/settings", 200 if manager else 403, settings
                )
                await call(
                    "POST",
                    a_billing + "/quote",
                    403 if denied else 200,
                    {"order_ids": [second]},
                )
                # Reserved order deliberately produces conflict for authorized creators.
                await call(
                    "POST",
                    a_billing + "/bills",
                    403 if denied else 409,
                    {"order_ids": [first]},
                )
                await call("POST", ap + "/finalize", 403 if denied else 200)
                await call("POST", ap + "/cancel", 409 if manager else 403)
                await call("GET", ap + "/events", 200 if manager else 403)
                if role != "owner":
                    await call("GET", b_billing + "/settings", 404)
            role = "owner"
            async with engine.connect() as conn:
                rows = (
                    await conn.execute(
                        text(
                            "SELECT restaurant_id,last_number FROM billing_year_sequences WHERE restaurant_id IN (:a,:b) AND financial_year=2027"
                        ),
                        {"a": d["a"], "b": e["a"]},
                    )
                ).all()
                assert dict(rows) == {d["a"]: 1, e["a"]: 1}
    finally:
        app.dependency_overrides.clear()
        app.dependency_overrides.update(old)
        await engine.dispose()
