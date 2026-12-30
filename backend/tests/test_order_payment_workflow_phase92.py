"""Complete disposable ordering-to-payment acceptance."""

import os
from base64 import b64decode
from decimal import Decimal
from io import BytesIO
from uuid import uuid4

import pytest
from httpx import ASGITransport, AsyncClient
from pypdf import PdfReader
from sqlalchemy import text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool
from test_kitchen_extended_phase71 import seed

from app.api.dependencies.restaurant_access import get_authenticated_user_id
from app.core.config import get_settings
from app.db.session import get_db
from app.main import app


@pytest.mark.integration
async def test_order_payment_workflow_phase92():
    assert os.getenv("RESTAURANT_LIVE_TESTS") == "1"
    assert os.getenv("PHASE71_DISPOSABLE_CONFIRMED") == "1"
    engine = create_async_engine(get_settings().database_url, poolclass=NullPool)
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    users = {
        r: uuid4()
        for r in ("owner", "admin", "manager", "kitchen", "waiter", "cashier")
    }
    role = "owner"
    checks = []

    def passed(message):
        checks.append(message)
        print(f"PASS [{len(checks):03d}]: {message}")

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
                passed(
                    f"{method} {path.split(chr(63))[0].split(chr(47))[1]} HTTP {status}"
                )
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

            passed("Restaurant, kitchen and billing configured")

            first = await served()

            passed("Customer order completed through waiter service")

            quote = await call(
                "POST",
                billing + "/quote",
                200,
                {"order_ids": [first]},
            )

            assert quote is not None

            passed("Served order billing quote generated")

            draft = await call(
                "POST",
                billing + "/bills",
                201,
                {"order_ids": [first]},
            )

            bid = draft["id"]

            invoice_path = billing + "/bills/" + bid

            payments = base + "/payments"

            payment_path = payments + "/bills/" + bid

            transaction_path = payment_path + "/transactions"

            await call(
                "GET",
                payment_path,
                409,
            )

            finalized = await call(
                "POST",
                invoice_path + "/finalize",
                200,
            )

            invoice = finalized["invoice_number"]

            assert invoice

            total = Decimal(str(finalized["total"]))

            assert total > Decimal("0.04")

            passed("Finalized invoice has positive payable total")

            await call(
                "POST",
                billing + "/bills",
                409,
                {"order_ids": [first]},
            )

            for paper in ("a4", "58", "80"):
                document = await call(
                    "GET",
                    invoice_path + "/pdf?paper=" + paper,
                    200,
                )

                content = b64decode(
                    document["base64"],
                    validate=True,
                )

                assert content.startswith(b"%PDF-")

                reader = PdfReader(BytesIO(content))

                extracted = "".join(page.extract_text() or "" for page in reader.pages)

                assert invoice in "".join(extracted.split())

                passed(f"Final invoice PDF verified: {paper}")

            role = "cashier"

            unpaid = await call(
                "GET",
                payment_path,
                200,
            )

            assert unpaid["status"] == "unpaid"
            assert Decimal(str(unpaid["paid"])) == 0
            assert Decimal(str(unpaid["outstanding"])) == total

            passed("Initial invoice payment balance verified")

            amount = (total / 3).quantize(Decimal("0.01"))

            remainder = total - amount - amount

            assert amount > 0
            assert remainder > 0

            cash_request = {
                "method": "cash",
                "amount": str(amount),
                "cash_received": str(amount + Decimal("5.00")),
                "idempotency_key": uuid4().hex,
            }

            cash = await call(
                "POST",
                transaction_path,
                201,
                cash_request,
            )

            assert Decimal(str(cash["amount"])) == amount
            assert Decimal(str(cash["change"])) == Decimal("5.00")
            assert cash["verification"] == "staff_recorded"

            passed("Cash payment and change calculation verified")

            partial = await call(
                "GET",
                payment_path,
                200,
            )

            assert partial["status"] == "partial"
            assert Decimal(str(partial["paid"])) == amount
            assert Decimal(str(partial["outstanding"])) == total - amount

            passed("Partial payment balance verified")

            replay = await call(
                "POST",
                transaction_path,
                200,
                cash_request,
            )

            assert replay["id"] == cash["id"]

            passed("Cash payment replay is idempotent")

            upi_request = {
                "method": "upi",
                "amount": str(amount),
                "reference": "UPI-" + uuid4().hex,
                "idempotency_key": uuid4().hex,
            }

            upi = await call(
                "POST",
                transaction_path,
                201,
                upi_request,
            )

            assert upi["verification"] == "staff_recorded"

            second_balance = await call(
                "GET",
                payment_path,
                200,
            )

            assert second_balance["status"] == "partial"

            assert Decimal(str(second_balance["outstanding"])) == remainder

            passed("Cash and UPI split allocation verified")

            await call(
                "POST",
                transaction_path,
                409,
                {
                    "method": "cash",
                    "amount": str(remainder + Decimal("0.01")),
                    "cash_received": str(remainder + Decimal("0.01")),
                    "idempotency_key": uuid4().hex,
                },
            )

            card_request = {
                "method": "debit_card",
                "amount": str(remainder),
                "reference": "CARD-" + uuid4().hex,
                "idempotency_key": uuid4().hex,
            }

            card = await call(
                "POST",
                transaction_path,
                201,
                card_request,
            )

            settled = await call(
                "GET",
                payment_path,
                200,
            )

            assert settled["status"] == "paid"
            assert Decimal(str(settled["paid"])) == total
            assert Decimal(str(settled["outstanding"])) == 0

            passed("Invoice fully settled across three methods")

            allocation = await call(
                "GET",
                payment_path + "/allocation",
                200,
            )

            assert allocation["status"] == "paid"
            assert allocation["invoice_number"] == invoice

            assert Decimal(str(allocation["total"])) == total

            assert Decimal(str(allocation["outstanding"])) == 0

            actual_methods = {
                row["method"]: (
                    Decimal(str(row["amount"])),
                    row["count"],
                )
                for row in allocation["methods"]
            }

            assert actual_methods == {
                "cash": (amount, 1),
                "upi": (amount, 1),
                "debit_card": (remainder, 1),
            }

            passed("Method-wise financial reconciliation verified")

            history = await call(
                "GET",
                transaction_path,
                200,
            )

            assert len(history) == 3

            expected_ids = {
                cash["id"],
                upi["id"],
                card["id"],
            }

            assert {row["id"] for row in history} == expected_ids

            passed("Exactly three invoice payment records verified")

            restaurant_history = await call(
                "GET",
                payments + "/transactions?invoice=" + invoice,
                200,
            )

            assert {row["id"] for row in restaurant_history["items"]} == expected_ids

            assert restaurant_history["has_more"] is False

            passed("Restaurant financial history reconciled")

            for record in (cash, upi, card):
                for paper in ("a4", "58", "80"):
                    receipt = await call(
                        "GET",
                        payments
                        + "/transactions/"
                        + record["id"]
                        + "/receipt?paper="
                        + paper,
                        200,
                    )

                    content = b64decode(
                        receipt["base64"],
                        validate=True,
                    )

                    assert content.startswith(b"%PDF-")

                    reader = PdfReader(BytesIO(content))

                    extracted = "".join(
                        page.extract_text() or "" for page in reader.pages
                    )

                    compact = "".join(extracted.split())

                    receipt_id = "R-" + record["id"].replace("-", "").upper()

                    assert receipt_id in compact
                    assert invoice in compact
                    assert "staff_recorded" not in compact.lower()

                    assert "notgatewayverified" in compact.lower()

                    passed(f"{record['method']} receipt verified: {paper}")

            await call(
                "POST",
                transaction_path,
                409,
                {
                    "method": "cash",
                    "amount": "0.01",
                    "cash_received": "0.01",
                    "idempotency_key": uuid4().hex,
                },
            )

            replay = await call(
                "POST",
                transaction_path,
                200,
                card_request,
            )

            assert replay["id"] == card["id"]

            passed("Settled invoice replay remains idempotent")

            for denied_role in ("waiter", "kitchen"):
                role = denied_role

                await call(
                    "GET",
                    payment_path,
                    403,
                )

                await call(
                    "GET",
                    payment_path + "/allocation",
                    403,
                )

                await call(
                    "POST",
                    transaction_path,
                    403,
                    cash_request,
                )

            role = "owner"

            foreign_payments = f"/restaurants/{e['a']}/payments"

            await call(
                "GET",
                foreign_payments + "/bills/" + bid,
                404,
            )

            await call(
                "GET",
                foreign_payments + "/transactions/" + cash["id"] + "/receipt",
                404,
            )

            async with engine.connect() as conn:
                row = (
                    (
                        await conn.execute(
                            text("""
                            SELECT
                                count(*) AS count,
                                sum(amount) AS paid
                            FROM public.payment_transactions
                            WHERE restaurant_id = :rid
                              AND bill_id = :bid
                        """),
                            {
                                "rid": d["a"],
                                "bid": bid,
                            },
                        )
                    )
                    .mappings()
                    .one()
                )

                assert row["count"] == 3
                assert row["paid"] == total

                passed("Persisted payment ledger matches invoice total")

                order_status = await conn.scalar(
                    text("""
                        SELECT status
                        FROM public.orders
                        WHERE id = :oid
                          AND restaurant_id = :rid
                    """),
                    {
                        "oid": first,
                        "rid": d["a"],
                    },
                )

                assert order_status == "served"

                passed("Original order remains served")

                bill_total = await conn.scalar(
                    text("""
                        SELECT total
                        FROM public.bills
                        WHERE id = :bid
                          AND restaurant_id = :rid
                          AND status = 'finalized'
                    """),
                    {
                        "bid": bid,
                        "rid": d["a"],
                    },
                )

                assert bill_total == total

                passed("Finalized invoice total remains unchanged")

            print("\nORDERING-TO-PAYMENT ACCEPTANCE PASSED")
            print("Functional checks passed:", len(checks))
            print("Payment methods used: 3")
            print("Invoice PDF formats verified: 3")
            print("Payment receipts verified: 9")
            print("Persistent synthetic payment records: 3")
            print("Invoice settlement: PAID")
            print("Outstanding balance: 0.00")
    finally:
        app.dependency_overrides.clear()
        app.dependency_overrides.update(old)
        await engine.dispose()
