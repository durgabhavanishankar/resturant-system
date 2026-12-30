"""Advanced payment API integration acceptance."""

import os
from base64 import b64decode
from datetime import datetime, timedelta
from decimal import Decimal
from io import BytesIO
from uuid import uuid4

import pytest
from httpx import ASGITransport, AsyncClient
from pypdf import PdfReader
from sqlalchemy import text
from sqlalchemy.ext.asyncio import (
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.pool import NullPool

from app.api.dependencies.restaurant_access import (
    get_authenticated_user_id,
)
from app.core.config import get_settings
from app.db.session import get_db
from app.main import app
from app.services.payment_receipt import receipt_id

pytestmark = pytest.mark.integration


@pytest.mark.asyncio
async def test_advanced_payment_acceptance():
    if (
        os.getenv("RESTAURANT_LIVE_TESTS") != "1"
        or os.getenv("PHASE71_DISPOSABLE_CONFIRMED") != "1"
    ):
        pytest.skip("Disposable integration environment required")

    engine = create_async_engine(
        str(get_settings().database_url),
        poolclass=NullPool,
    )

    sessions = async_sessionmaker(
        engine,
        expire_on_commit=False,
    )

    restaurant_a = uuid4()
    restaurant_b = uuid4()

    roles = {
        role: uuid4()
        for role in (
            "owner",
            "admin",
            "manager",
            "cashier",
            "waiter",
            "kitchen",
        )
    }

    actor = roles["owner"]
    checks = 0

    def passed(message):
        nonlocal checks
        checks += 1
        print(f"PASS [{checks:03d}]: {message}")

    async def override_db():
        async with sessions() as db:
            yield db

    async def override_user():
        return actor

    old_overrides = dict(app.dependency_overrides)

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_authenticated_user_id] = override_user

    try:
        async with engine.begin() as conn:
            for rid in (restaurant_a, restaurant_b):
                await conn.execute(
                    text(
                        """
                        INSERT INTO restaurants
                            (id, name, slug, currency, is_active)
                        VALUES
                            (:id, :name, :slug, 'INR', true)
                        """
                    ),
                    {
                        "id": rid,
                        "name": f"Payment Acceptance {rid.hex[:8]}",
                        "slug": f"p92-{rid.hex}",
                    },
                )

            memberships = [(restaurant_a, role, uid) for role, uid in roles.items()]

            memberships.append((restaurant_b, "owner", roles["owner"]))

            for rid, role, uid in memberships:
                await conn.execute(
                    text(
                        """
                        INSERT INTO staff_members
                            (
                                id, restaurant_id, user_id,
                                role, full_name, is_active
                            )
                        VALUES
                            (
                                :id, :rid, :uid,
                                :role, :name, true
                            )
                        """
                    ),
                    {
                        "id": uuid4(),
                        "rid": rid,
                        "uid": uid,
                        "role": role,
                        "name": f"Acceptance {role}",
                    },
                )

            async def create_bill(rid, finalized=True):
                bid = uuid4()
                invoice = f"T92-{uuid4().hex[:24]}"

                await conn.execute(
                    text(
                        """
                        INSERT INTO bills
                            (
                                id, restaurant_id, actor_user_id,
                                status, currency, snapshot, total
                            )
                        VALUES
                            (
                                :id, :rid, :uid,
                                'draft', 'INR',
                                CAST('{}' AS jsonb), 100
                            )
                        """
                    ),
                    {
                        "id": bid,
                        "rid": rid,
                        "uid": roles["owner"],
                    },
                )

                if finalized:
                    await conn.execute(
                        text(
                            """
                            UPDATE bills
                            SET status = 'finalized',
                                invoice_number = :invoice
                            WHERE id = :id
                            """
                        ),
                        {"invoice": invoice, "id": bid},
                    )

                return bid, invoice

            bill_a, invoice_a = await create_bill(restaurant_a)
            bill_b, invoice_b = await create_bill(restaurant_a)
            empty_bill, _ = await create_bill(restaurant_a)
            draft_bill, _ = await create_bill(restaurant_a, finalized=False)
            foreign_bill, foreign_invoice = await create_bill(restaurant_b)

        passed("Disposable financial fixtures created")

        transport = ASGITransport(app=app)

        async with AsyncClient(
            transport=transport,
            base_url="http://test/api/v1",
        ) as client:

            def prefix(rid=restaurant_a):
                return f"/restaurants/{rid}/payments"

            async def call(
                method,
                path,
                expected=200,
                body=None,
                params=None,
            ):
                response = await client.request(
                    method,
                    path,
                    json=body,
                    params=params,
                )

                assert response.status_code == expected, (
                    method,
                    path,
                    expected,
                    response.status_code,
                    response.text,
                )

                if expected in (200, 201):
                    assert response.headers.get("cache-control") == "no-store"

                    result = response.json()
                    assert result["status"] == "success"
                    return result["data"]

                return None

            async def payment(
                bid,
                method,
                amount,
                rid=restaurant_a,
            ):
                body = {
                    "method": method,
                    "amount": str(amount),
                    "idempotency_key": uuid4().hex,
                }

                if method == "cash":
                    body["cash_received"] = str(amount + 10)
                else:
                    body["reference"] = f"REF-{uuid4().hex}"

                return await call(
                    "POST",
                    f"{prefix(rid)}/bills/{bid}/transactions",
                    201,
                    body=body,
                )

            history = f"{prefix()}/transactions"

            data = await call("GET", history)
            assert data["items"] == []
            assert data["has_more"] is False
            passed("Empty restaurant payment history")

            data = await call(
                "GET",
                f"{prefix()}/bills/{empty_bill}/allocation",
            )

            assert Decimal(data["paid"]) == 0
            assert Decimal(data["outstanding"]) == 100
            assert data["status"] == "unpaid"
            assert data["methods"] == []
            passed("Unpaid invoice allocation")

            await call(
                "GET",
                f"{prefix()}/bills/{draft_bill}/allocation",
                409,
            )
            passed("Draft invoice allocation rejected")

            methods = [
                "cash",
                "upi",
                "debit_card",
                "credit_card",
                "bank_transfer",
            ]

            transactions = []

            for index, method in enumerate(methods):
                actor = roles["owner"] if index < 3 else roles["cashier"]

                row = await payment(bill_a, method, 10)
                transactions.append(row)
                passed(f"Recorded {method} payment")

            actor = roles["owner"]

            extra = await payment(bill_b, "cash", 20)

            foreign = await payment(
                foreign_bill,
                "upi",
                30,
                restaurant_b,
            )

            passed("Independent invoice and tenant payments")

            data = await call("GET", history)

            assert len(data["items"]) == 6
            assert data["has_more"] is False

            expected_ids = {row["id"] for row in transactions} | {extra["id"]}

            assert {row["id"] for row in data["items"]} == expected_ids

            assert foreign["id"] not in expected_ids

            for row in data["items"]:
                assert row["receipt_id"] == receipt_id(row["id"])
                assert row["invoice_number"] in {
                    invoice_a,
                    invoice_b,
                }

            passed("History identity, invoice and tenant isolation")

            for method in methods:
                data = await call(
                    "GET",
                    history,
                    params={"method": method},
                )

                assert len(data["items"]) == (2 if method == "cash" else 1)

                assert all(row["method"] == method for row in data["items"])

                passed(f"Exact method filter: {method}")

            data = await call(
                "GET",
                history,
                params={"invoice": invoice_a},
            )

            assert len(data["items"]) == 5
            assert all(row["invoice_number"] == invoice_a for row in data["items"])
            passed("Exact invoice filter")

            upi = transactions[1]

            data = await call(
                "GET",
                history,
                params={"reference": upi["reference"]},
            )

            assert len(data["items"]) == 1
            assert data["items"][0]["id"] == upi["id"]
            passed("Exact payment reference filter")

            for role, count in (("owner", 4), ("cashier", 2)):
                data = await call(
                    "GET",
                    history,
                    params={"actor": str(roles[role])},
                )

                assert len(data["items"]) == count

                assert all(
                    row["actor_user_id"] == str(roles[role]) for row in data["items"]
                )

                passed(f"Staff attribution filter: {role}")

            data = await call(
                "GET",
                history,
                params={
                    "invoice": invoice_a,
                    "method": "upi",
                    "actor": str(roles["owner"]),
                    "reference": upi["reference"],
                },
            )

            assert len(data["items"]) == 1
            assert data["items"][0]["id"] == upi["id"]
            passed("Combined transaction filters")

            data = await call(
                "GET",
                history,
                params={"invoice": foreign_invoice},
            )

            assert data["items"] == []
            passed("Foreign invoice filter returns no records")

            timestamp = datetime.fromisoformat(upi["created_at"].replace("Z", "+00:00"))

            before = timestamp - timedelta(days=1)
            after = timestamp + timedelta(days=1)

            data = await call(
                "GET",
                history,
                params={
                    "created_from": before.isoformat(),
                    "created_before": after.isoformat(),
                },
            )

            assert len(data["items"]) == 6
            passed("Timezone-aware date range")

            data = await call(
                "GET",
                history,
                params={
                    "reference": upi["reference"],
                    "created_from": timestamp.isoformat(),
                },
            )

            assert len(data["items"]) == 1
            passed("Inclusive lower date boundary")

            data = await call(
                "GET",
                history,
                params={
                    "reference": upi["reference"],
                    "created_before": timestamp.isoformat(),
                },
            )

            assert data["items"] == []
            passed("Exclusive upper date boundary")

            seen = set()

            for offset in (0, 2, 4):
                data = await call(
                    "GET",
                    history,
                    params={"offset": offset, "limit": 2},
                )

                ids = {row["id"] for row in data["items"]}

                assert len(ids) == 2
                assert not seen.intersection(ids)

                seen.update(ids)

                assert data["has_more"] is (offset < 4)

                passed(f"History pagination offset {offset}")

            assert seen == expected_ids
            passed("Pagination complete without duplicate records")

            data = await call(
                "GET",
                history,
                params={"offset": 6, "limit": 2},
            )

            assert data["items"] == []
            assert data["has_more"] is False
            passed("Pagination beyond final record")

            invalid_filters = [
                {"offset": -1},
                {"offset": 100001},
                {"limit": 0},
                {"limit": 101},
                {"method": "unsupported"},
                {"actor": "invalid-uuid"},
                {"created_from": "2026-12-11T00:00:00"},
                {"created_before": "2026-12-11T00:00:00"},
                {
                    "created_from": after.isoformat(),
                    "created_before": before.isoformat(),
                },
                {
                    "created_from": timestamp.isoformat(),
                    "created_before": timestamp.isoformat(),
                },
                {"created_from": "invalid-date"},
            ]

            for params in invalid_filters:
                await call(
                    "GET",
                    history,
                    422,
                    params=params,
                )
                passed(f"Invalid filter rejected: {params}")

            allocation_path = f"{prefix()}/bills/{bill_a}/allocation"

            data = await call("GET", allocation_path)

            assert Decimal(data["total"]) == 100
            assert Decimal(data["paid"]) == 50
            assert Decimal(data["outstanding"]) == 50
            assert data["status"] == "partial"
            assert data["currency"] == "INR"
            assert data["invoice_number"] == invoice_a
            passed("Partial invoice allocation accuracy")

            breakdown = {row["method"]: row for row in data["methods"]}

            assert set(breakdown) == set(methods)

            for method in methods:
                assert Decimal(breakdown[method]["amount"]) == 10

                assert breakdown[method]["count"] == 1

                passed(f"Allocation breakdown: {method}")

            receipt_path = f"{prefix()}/transactions/{transactions[0]['id']}/receipt"

            for paper in ("a4", "58", "80"):
                data = await call(
                    "GET",
                    receipt_path,
                    params={"paper": paper},
                )

                assert data["filename"] == (receipt_id(transactions[0]["id"]) + ".pdf")

                pdf = b64decode(data["base64"], validate=True)
                assert pdf.startswith(b"%PDF-")

                reader = PdfReader(BytesIO(pdf))

                content = "".join(
                    "".join(page.extract_text() or "" for page in reader.pages).split()
                )

                for expected in (
                    invoice_a,
                    receipt_id(transactions[0]["id"]),
                    "Amount: INR 10.00",
                    "Cash received: 20.00",
                    "Change: 10.00",
                    str(roles["owner"]),
                ):
                    assert "".join(expected.split()) in content, expected

                passed(f"Authenticated receipt PDF: {paper}")

            for row in transactions[1:]:
                data = await call(
                    "GET",
                    f"{prefix()}/transactions/{row['id']}/receipt",
                )

                pdf = b64decode(data["base64"], validate=True)

                reader = PdfReader(BytesIO(pdf))

                content = "".join(
                    "".join(page.extract_text() or "" for page in reader.pages).split()
                )

                assert row["reference"] in content
                assert receipt_id(row["id"]) in content
                assert "Cashreceived:" not in content

                passed(f"Digital receipt: {row['method']}")

            await call(
                "GET",
                receipt_path,
                422,
                params={"paper": "invalid"},
            )
            passed("Invalid receipt paper rejected")

            await call(
                "GET",
                f"{prefix()}/transactions/{uuid4()}/receipt",
                404,
            )
            passed("Missing payment receipt rejected")

            await call(
                "GET",
                f"{prefix()}/transactions/{foreign['id']}/receipt",
                404,
            )
            passed("Cross-tenant receipt access rejected")

            await call(
                "GET",
                f"{prefix()}/bills/{foreign_bill}/allocation",
                404,
            )
            passed("Cross-tenant allocation access rejected")

            await call(
                "GET",
                f"{prefix()}/bills/{uuid4()}/allocation",
                404,
            )
            passed("Missing invoice allocation rejected")

            for role, uid in roles.items():
                actor = uid

                expected = 403 if role in {"waiter", "kitchen"} else 200

                for path in (
                    history,
                    allocation_path,
                    receipt_path,
                ):
                    await call("GET", path, expected)

                    passed(f"RBAC {role}: {path.split('/payments')[1]}")

            actor = roles["cashier"]

            for path in (
                f"{prefix(restaurant_b)}/transactions",
                f"{prefix(restaurant_b)}/bills/{foreign_bill}/allocation",
                f"{prefix(restaurant_b)}/transactions/{foreign['id']}/receipt",
            ):
                await call("GET", path, 404)
                passed("Restaurant membership isolation")

            actor = roles["owner"]

            data = await call(
                "GET",
                f"{prefix(restaurant_b)}/transactions",
            )

            assert len(data["items"]) == 1
            assert data["items"][0]["id"] == foreign["id"]
            passed("Authorized second restaurant history")

            async with engine.connect() as conn:
                count_before = await conn.scalar(
                    text(
                        """
                        SELECT count(*)
                        FROM payment_transactions
                        WHERE restaurant_id IN (:a, :b)
                        """
                    ),
                    {"a": restaurant_a, "b": restaurant_b},
                )

            assert count_before == 7

            for path in (
                history,
                allocation_path,
                receipt_path,
            ):
                await call("GET", path)

            async with engine.connect() as conn:
                count_after = await conn.scalar(
                    text(
                        """
                        SELECT count(*)
                        FROM payment_transactions
                        WHERE restaurant_id IN (:a, :b)
                        """
                    ),
                    {"a": restaurant_a, "b": restaurant_b},
                )

                total = await conn.scalar(
                    text(
                        """
                        SELECT sum(amount)
                        FROM payment_transactions
                        WHERE restaurant_id IN (:a, :b)
                        """
                    ),
                    {"a": restaurant_a, "b": restaurant_b},
                )

            assert count_after == count_before == 7
            assert total == Decimal("100.00")
            passed("Read-only operations preserve payment ledger")

            await payment(bill_a, "cash", 50)

            data = await call("GET", allocation_path)

            assert Decimal(data["paid"]) == 100
            assert Decimal(data["outstanding"]) == 0
            assert data["status"] == "paid"

            cash = next(row for row in data["methods"] if row["method"] == "cash")

            assert Decimal(cash["amount"]) == 60
            assert cash["count"] == 2
            passed("Final settlement and method aggregation")

        print("\nADVANCED PAYMENT API ACCEPTANCE PASSED")
        print(f"Functional checks passed: {checks}")
        print("Payment methods verified: 5")
        print("Receipt formats verified: 3")
        print("RBAC combinations verified: 18")
        print("Persistent synthetic payment records: 8")

    finally:
        app.dependency_overrides.clear()
        app.dependency_overrides.update(old_overrides)
        await engine.dispose()
