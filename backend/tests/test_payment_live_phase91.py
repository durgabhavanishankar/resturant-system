"""Phase 9 offline payment API acceptance."""

import os
from decimal import Decimal
from uuid import uuid4

import pytest
from httpx import ASGITransport, AsyncClient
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


@pytest.mark.integration
async def test_payment_live_phase91():
    assert os.getenv("RESTAURANT_LIVE_TESTS") == "1"
    assert os.getenv("PHASE71_DISPOSABLE_CONFIRMED") == "1"

    engine = create_async_engine(
        get_settings().database_url,
        poolclass=NullPool,
    )

    sessions = async_sessionmaker(
        engine,
        expire_on_commit=False,
    )

    roles = (
        "owner",
        "admin",
        "manager",
        "cashier",
        "waiter",
        "kitchen",
    )

    users = {role: uuid4() for role in roles}

    role = "owner"

    rid = uuid4()
    other = uuid4()

    old = app.dependency_overrides.copy()

    passed = []

    def check(name, condition):
        assert condition, name
        passed.append(name)
        print(f"PASS [{len(passed):02d}]: {name}")

    async def db():
        async with sessions() as session:
            yield session

    async def identity():
        return users[role]

    try:
        async with engine.begin() as conn:
            for restaurant in (rid, other):
                await conn.execute(
                    text("""
                        INSERT INTO restaurants (
                            id, name, slug, currency, is_active
                        )
                        VALUES (
                            :id, 'Phase 91 Payment Test',
                            :slug, 'INR', true
                        )
                    """),
                    {
                        "id": restaurant,
                        "slug": "p91-" + restaurant.hex,
                    },
                )

            for name, uid in users.items():
                await conn.execute(
                    text("""
                        INSERT INTO staff_members (
                            id, restaurant_id, user_id,
                            role, full_name, is_active
                        )
                        VALUES (
                            :id, :rid, :uid,
                            :role, 'Payment Test', true
                        )
                    """),
                    {
                        "id": uuid4(),
                        "rid": rid,
                        "uid": uid,
                        "role": name,
                    },
                )

            await conn.execute(
                text("""
                    INSERT INTO staff_members (
                        id, restaurant_id, user_id,
                        role, full_name, is_active
                    )
                    VALUES (
                        :id, :rid, :uid,
                        'owner', 'Second Tenant Owner', true
                    )
                """),
                {
                    "id": uuid4(),
                    "rid": other,
                    "uid": users["owner"],
                },
            )

            async def create_bill(
                restaurant,
                total=100,
                finalized=True,
            ):
                bid = uuid4()

                await conn.execute(
                    text("""
                        INSERT INTO bills (
                            id, restaurant_id, actor_user_id,
                            status, currency, snapshot, total
                        )
                        VALUES (
                            :id, :rid, :uid,
                            'draft', 'INR',
                            CAST('{}' AS jsonb), :total
                        )
                    """),
                    {
                        "id": bid,
                        "rid": restaurant,
                        "uid": users["owner"],
                        "total": total,
                    },
                )

                if finalized:
                    await conn.execute(
                        text("""
                            UPDATE bills
                            SET status = 'finalized',
                                invoice_number = :invoice
                            WHERE id = :id
                        """),
                        {
                            "id": bid,
                            "invoice": "T91-" + uuid4().hex[:24],
                        },
                    )

                return bid

            bid = await create_bill(rid)
            foreign = await create_bill(other)
            draft = await create_bill(rid, finalized=False)
            zero = await create_bill(rid, total=0)

            role_bills = {name: await create_bill(rid) for name in roles}

        app.dependency_overrides[get_db] = db
        app.dependency_overrides[get_authenticated_user_id] = identity

        def path(restaurant, bill):
            return f"/restaurants/{restaurant}/payments/bills/{bill}"

        base = path(rid, bid)
        transactions = base + "/transactions"

        async with AsyncClient(
            transport=ASGITransport(app=app),
            base_url="http://test/api/v1",
            timeout=60,
        ) as client:

            async def call(method, url, expected, body=None):
                response = await client.request(
                    method,
                    url,
                    json=body,
                )

                assert response.status_code == expected, (
                    method,
                    url,
                    response.status_code,
                    response.text,
                )

                return response.json().get("data")

            def payment(method="cash", amount="10.00", **extra):
                body = {
                    "method": method,
                    "amount": amount,
                    "idempotency_key": uuid4().hex,
                }

                if method == "cash":
                    body["cash_received"] = amount
                else:
                    body["reference"] = uuid4().hex

                body.update(extra)

                return body

            async def summary(paid, outstanding, status):
                data = await call("GET", base, 200)

                assert Decimal(data["total"]) == Decimal("100")
                assert Decimal(data["paid"]) == Decimal(paid)
                assert Decimal(data["outstanding"]) == Decimal(outstanding)
                assert data["status"] == status
                assert data["currency"] == "INR"

                return data

            await summary("0", "100", "unpaid")
            check("Initial unpaid balance", True)

            rows = await call("GET", transactions, 200)
            check("Initial transaction history empty", rows == [])

            cash = payment(
                amount="20.00",
                cash_received="50.00",
            )

            first = await call("POST", transactions, 201, cash)

            check(
                "Cash payment recorded",
                Decimal(str(first["amount"])) == Decimal("20"),
            )

            check(
                "Cash change calculated correctly",
                Decimal(first["change"]) == Decimal("30"),
            )

            check(
                "Payment marked staff recorded",
                first["verification"] == "staff_recorded",
            )

            await summary("20", "80", "partial")
            check("Partial payment balance", True)

            replay = await call("POST", transactions, 200, cash)

            check(
                "Idempotent replay returns original transaction",
                replay["id"] == first["id"],
            )

            await summary("20", "80", "partial")
            check("Replay does not duplicate payment", True)

            await call(
                "POST",
                transactions,
                409,
                cash | {"amount": "21.00"},
            )

            check("Modified idempotency request rejected", True)

            digital = payment("upi", "20.00")

            upi = await call("POST", transactions, 201, digital)

            check(
                "Manual UPI payment recorded",
                upi["method"] == "upi"
                and upi["reference"] == digital["reference"]
                and upi["verification"] == "staff_recorded",
            )

            await call(
                "POST",
                transactions,
                409,
                payment(
                    "upi",
                    "10.00",
                    reference=digital["reference"],
                ),
            )

            check("Duplicate UPI reference rejected", True)

            for method in (
                "debit_card",
                "credit_card",
                "bank_transfer",
            ):
                row = await call(
                    "POST",
                    transactions,
                    201,
                    payment(method, "10.00"),
                )

                check(
                    f"{method} payment recorded",
                    row["method"] == method and row["verification"] == "staff_recorded",
                )

            await summary("70", "30", "partial")
            check("Combined five-method payment balance", True)

            invalid = [
                ("Zero amount", payment(amount="0")),
                ("Negative amount", payment(amount="-1")),
                (
                    "Excess decimal precision",
                    payment(amount="1.001"),
                ),
                (
                    "Insufficient cash",
                    payment(
                        amount="10",
                        cash_received="5",
                    ),
                ),
                (
                    "Missing cash received",
                    payment(cash_received=None),
                ),
                (
                    "Missing digital reference",
                    payment("upi", reference=None),
                ),
                (
                    "Cash with digital reference",
                    payment(reference="INVALID"),
                ),
                (
                    "Digital with cash received",
                    payment("upi", cash_received="10"),
                ),
                (
                    "Unsupported payment method",
                    payment(method="invalid"),
                ),
                (
                    "Blank idempotency key",
                    payment(idempotency_key=" "),
                ),
                (
                    "Unexpected request field",
                    payment(currency="USD"),
                ),
            ]

            for name, body in invalid:
                await call("POST", transactions, 422, body)
                check(f"{name} rejected", True)

            await call(
                "POST",
                transactions,
                409,
                payment(amount="31"),
            )

            check("Overpayment rejected", True)

            await summary("70", "30", "partial")
            check("Rejected requests preserve balance", True)

            rows = await call("GET", transactions, 200)

            check(
                "Five valid payment transactions",
                len(rows) == 5,
            )

            check(
                "Transaction history total",
                sum(Decimal(str(row["amount"])) for row in rows) == Decimal("70"),
            )

            page1 = await call(
                "GET",
                transactions + "?offset=0&limit=2",
                200,
            )

            page2 = await call(
                "GET",
                transactions + "?offset=2&limit=2",
                200,
            )

            check(
                "History pagination",
                len(page1) == 2
                and len(page2) == 2
                and not ({r["id"] for r in page1} & {r["id"] for r in page2}),
            )

            for suffix in (
                "?offset=-1",
                "?limit=0",
                "?limit=101",
            ):
                await call(
                    "GET",
                    transactions + suffix,
                    422,
                )

                check(
                    f"Invalid pagination {suffix} rejected",
                    True,
                )

            await call(
                "POST",
                transactions,
                201,
                payment(amount="30"),
            )

            await summary("100", "0", "paid")
            check("Full invoice settlement", True)

            await call(
                "POST",
                transactions,
                409,
                payment(amount="1"),
            )

            check("Payment after settlement rejected", True)

            await call("POST", transactions, 200, cash)

            await summary("100", "0", "paid")
            check("Idempotent replay after settlement", True)

            draft_path = path(rid, draft)

            await call("GET", draft_path, 409)

            check("Draft invoice summary rejected", True)

            await call(
                "POST",
                draft_path + "/transactions",
                409,
                payment(),
            )

            check("Draft invoice payment rejected", True)

            zero_summary = await call("GET", path(rid, zero), 200)

            check(
                "Zero-total invoice is settled",
                zero_summary["status"] == "paid"
                and Decimal(zero_summary["outstanding"]) == 0,
            )

            await call(
                "POST",
                path(rid, zero) + "/transactions",
                409,
                payment(),
            )

            check("Zero-total invoice payment rejected", True)

            for restaurant, bill in (
                (rid, foreign),
                (other, bid),
                (rid, uuid4()),
            ):
                target = path(restaurant, bill)

                await call("GET", target, 404)
                await call(
                    "GET",
                    target + "/transactions",
                    404,
                )
                await call(
                    "POST",
                    target + "/transactions",
                    404,
                    payment(),
                )

                check(
                    "Foreign or missing invoice denied across all three operations",
                    True,
                )

            await call(
                "POST",
                path(rid, role_bills["owner"]) + "/transactions",
                409,
                cash,
            )

            check(
                "Idempotency key cannot be reused against another invoice",
                True,
            )

            for role in roles:
                target = path(rid, role_bills[role])

                denied = role in ("waiter", "kitchen")

                await call(
                    "GET",
                    target,
                    403 if denied else 200,
                )

                check(f"{role} summary authorization", True)

                await call(
                    "GET",
                    target + "/transactions",
                    403 if denied else 200,
                )

                check(f"{role} history authorization", True)

                await call(
                    "POST",
                    target + "/transactions",
                    403 if denied else 201,
                    payment(),
                )

                check(f"{role} payment authorization", True)

            role = "cashier"

            await call("GET", path(other, foreign), 404)

            check(
                "Restaurant without membership denied",
                True,
            )

            role = "owner"

            await summary("100", "0", "paid")

            rows = await call("GET", transactions, 200)

            check(
                "Exactly six settled invoice transactions",
                len(rows) == 6,
            )

        async with engine.connect() as conn:
            result = await conn.execute(
                text("""
                    SELECT count(*), coalesce(sum(amount), 0)
                    FROM payment_transactions
                    WHERE restaurant_id = :rid
                    AND bill_id = :bid
                """),
                {"rid": rid, "bid": bid},
            )

            count, total = result.one()

            check(
                "Persisted ledger settlement integrity",
                count == 6 and total == Decimal("100"),
            )

            result = await conn.execute(
                text("""
                    SELECT count(*)
                    FROM payment_transactions
                    WHERE restaurant_id = :rid
                    AND bill_id IN (:waiter, :kitchen)
                """),
                {
                    "rid": rid,
                    "waiter": role_bills["waiter"],
                    "kitchen": role_bills["kitchen"],
                },
            )

            check(
                "Denied roles created no payment records",
                result.scalar_one() == 0,
            )

        print(f"\nTotal checks passed: {len(passed)}")
        print("PHASE 91 AUTHENTICATED PAYMENT ACCEPTANCE PASSED")

    finally:
        app.dependency_overrides.clear()
        app.dependency_overrides.update(old)
        await engine.dispose()
