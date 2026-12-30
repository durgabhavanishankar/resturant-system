"""Phase 91 concurrent offline payment acceptance."""

import asyncio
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
async def test_payment_concurrency_phase91():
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

    rid = uuid4()
    other = uuid4()
    actor = uuid4()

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
        return actor

    try:
        async with engine.begin() as conn:
            for restaurant in (rid, other):
                await conn.execute(
                    text("""
                        INSERT INTO restaurants (
                            id, name, slug, currency, is_active
                        )
                        VALUES (
                            :id, 'Phase 91 Concurrency Test',
                            :slug, 'INR', true
                        )
                    """),
                    {
                        "id": restaurant,
                        "slug": "p91c-" + restaurant.hex,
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
                            'owner', 'Concurrency Test', true
                        )
                    """),
                    {
                        "id": uuid4(),
                        "rid": restaurant,
                        "uid": actor,
                    },
                )

            async def create_bill(restaurant):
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
                            CAST('{}' AS jsonb), 100
                        )
                    """),
                    {
                        "id": bid,
                        "rid": restaurant,
                        "uid": actor,
                    },
                )

                await conn.execute(
                    text("""
                        UPDATE bills
                        SET status = 'finalized',
                            invoice_number = :invoice
                        WHERE id = :id
                    """),
                    {
                        "id": bid,
                        "invoice": "C91-" + uuid4().hex[:24],
                    },
                )

                return bid

            bills = {
                name: await create_bill(rid)
                for name in (
                    "overpayment",
                    "exact",
                    "replay",
                    "conflict",
                    "reference",
                    "independent1",
                    "independent2",
                    "tenant",
                )
            }

            foreign = await create_bill(other)

        app.dependency_overrides[get_db] = db
        app.dependency_overrides[get_authenticated_user_id] = identity

        def path(restaurant, bill):
            return f"/api/v1/restaurants/{restaurant}/payments/bills/{bill}"

        def cash(amount, **extra):
            return {
                "method": "cash",
                "amount": str(amount),
                "cash_received": str(amount),
                "idempotency_key": uuid4().hex,
                **extra,
            }

        def upi(amount, reference):
            return {
                "method": "upi",
                "amount": str(amount),
                "reference": reference,
                "idempotency_key": uuid4().hex,
            }

        async with AsyncClient(
            transport=ASGITransport(app=app),
            base_url="http://test",
            timeout=60,
        ) as client:

            async def race(*requests):
                gate = asyncio.Event()
                ready = asyncio.Queue()

                async def submit(url, body):
                    await ready.put(True)
                    await gate.wait()

                    return await client.post(
                        url + "/transactions",
                        json=body,
                    )

                tasks = [
                    asyncio.create_task(submit(url, body)) for url, body in requests
                ]

                try:
                    for _ in tasks:
                        await ready.get()

                    gate.set()

                    responses = await asyncio.wait_for(
                        asyncio.gather(*tasks),
                        timeout=120,
                    )

                    print(
                        "Concurrent responses:",
                        [r.status_code for r in responses],
                    )

                    return responses

                finally:
                    for task in tasks:
                        if not task.done():
                            task.cancel()

                    await asyncio.gather(
                        *tasks,
                        return_exceptions=True,
                    )

            def statuses(responses):
                return sorted(response.status_code for response in responses)

            async def verify(
                restaurant,
                bill,
                count,
                total,
            ):
                async with engine.connect() as conn:
                    result = await conn.execute(
                        text("""
                            SELECT count(*),
                                   coalesce(sum(amount), 0)
                            FROM payment_transactions
                            WHERE restaurant_id = :rid
                            AND bill_id = :bid
                        """),
                        {
                            "rid": restaurant,
                            "bid": bill,
                        },
                    )

                    actual_count, actual_total = result.one()

                    assert actual_count == count
                    assert actual_total == Decimal(str(total))

                response = await client.get(path(restaurant, bill))

                assert response.status_code == 200

                data = response.json()["data"]

                assert Decimal(data["paid"]) == Decimal(str(total))

                assert Decimal(data["outstanding"]) == Decimal("100") - Decimal(
                    str(total)
                )

                assert data["status"] == ("paid" if total == 100 else "partial")

            print("\nCONCURRENT OVERPAYMENT")

            target = path(rid, bills["overpayment"])

            responses = await race(
                (target, cash(70)),
                (target, cash(70)),
            )

            check(
                "Concurrent overpayment rejected",
                statuses(responses) == [201, 409],
            )

            await verify(rid, bills["overpayment"], 1, 70)

            check(
                "Overpayment race preserved ledger",
                True,
            )

            print("\nCONCURRENT EXACT SETTLEMENT")

            target = path(rid, bills["exact"])

            responses = await race(
                (target, cash(50)),
                (target, cash(50)),
            )

            check(
                "Both valid partial payments accepted",
                statuses(responses) == [201, 201],
            )

            await verify(rid, bills["exact"], 2, 100)

            check(
                "Concurrent exact settlement integrity",
                True,
            )

            print("\nCONCURRENT IDEMPOTENCY REPLAY")

            target = path(rid, bills["replay"])
            body = cash(40)

            responses = await race(
                (target, body),
                (target, body),
            )

            check(
                "Concurrent identical requests handled",
                statuses(responses) == [200, 201],
            )

            check(
                "Both responses identify same transaction",
                responses[0].json()["data"]["id"] == responses[1].json()["data"]["id"],
            )

            await verify(rid, bills["replay"], 1, 40)

            check(
                "Concurrent replay creates one record",
                True,
            )

            print("\nCONCURRENT IDEMPOTENCY CONFLICT")

            target = path(rid, bills["conflict"])
            key = uuid4().hex

            responses = await race(
                (
                    target,
                    cash(30, idempotency_key=key),
                ),
                (
                    target,
                    cash(40, idempotency_key=key),
                ),
            )

            check(
                "Conflicting idempotency request rejected",
                statuses(responses) == [201, 409],
            )

            accepted = next(r for r in responses if r.status_code == 201)

            amount = Decimal(str(accepted.json()["data"]["amount"]))

            check(
                "Accepted amount matches valid request",
                amount in (Decimal("30"), Decimal("40")),
            )

            await verify(rid, bills["conflict"], 1, amount)

            check(
                "Idempotency conflict preserves ledger",
                True,
            )

            print("\nCONCURRENT DIGITAL REFERENCE")

            target = path(rid, bills["reference"])
            reference = uuid4().hex

            responses = await race(
                (target, upi(25, reference)),
                (target, upi(25, reference)),
            )

            check(
                "Concurrent duplicate reference rejected",
                statuses(responses) == [201, 409],
            )

            await verify(rid, bills["reference"], 1, 25)

            check(
                "Duplicate reference creates one record",
                True,
            )

            print("\nINDEPENDENT INVOICE PAYMENTS")

            responses = await race(
                (
                    path(rid, bills["independent1"]),
                    cash(100),
                ),
                (
                    path(rid, bills["independent2"]),
                    cash(100),
                ),
            )

            check(
                "Different invoices both settle",
                statuses(responses) == [201, 201],
            )

            await verify(rid, bills["independent1"], 1, 100)

            await verify(rid, bills["independent2"], 1, 100)

            check(
                "Independent invoice balances correct",
                True,
            )

            print("\nINDEPENDENT TENANT PAYMENTS")

            shared_key = uuid4().hex

            responses = await race(
                (
                    path(rid, bills["tenant"]),
                    cash(100, idempotency_key=shared_key),
                ),
                (
                    path(other, foreign),
                    cash(100, idempotency_key=shared_key),
                ),
            )

            check(
                "Same key permitted in separate tenants",
                statuses(responses) == [201, 201],
            )

            await verify(rid, bills["tenant"], 1, 100)

            await verify(other, foreign, 1, 100)

            check(
                "Independent tenant balances correct",
                True,
            )

        print("\nFINAL DATABASE INTEGRITY")

        async with engine.connect() as conn:
            result = await conn.execute(
                text("""
                    SELECT b.id
                    FROM bills b
                    JOIN payment_transactions p
                        ON p.restaurant_id = b.restaurant_id
                        AND p.bill_id = b.id
                    WHERE b.restaurant_id IN (:rid, :other)
                    GROUP BY b.id, b.total
                    HAVING sum(p.amount) > b.total
                """),
                {"rid": rid, "other": other},
            )

            check(
                "No concurrent invoice overpaid",
                result.first() is None,
            )

            result = await conn.execute(
                text("""
                    SELECT count(*)
                    FROM payment_transactions
                    WHERE restaurant_id IN (:rid, :other)
                """),
                {"rid": rid, "other": other},
            )

            check(
                "Exactly ten valid transactions persisted",
                result.scalar_one() == 10,
            )

        assert len(passed) == 18

        print(f"\nTotal checks passed: {len(passed)}")
        print("PHASE 91 PAYMENT CONCURRENCY ACCEPTANCE PASSED")

    finally:
        app.dependency_overrides.clear()
        app.dependency_overrides.update(old)
        await engine.dispose()
