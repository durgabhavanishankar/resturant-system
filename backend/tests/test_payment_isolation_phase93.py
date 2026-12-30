import json
import os
from decimal import Decimal
from pathlib import Path
from uuid import uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool
from test_payment_locking_phase93 import (
    create_bill,
    create_restaurant,
    fingerprint,
    insert_payment,
    sqlstate,
)

from app.core.config import get_settings


async def invoice_balance(conn, rid, bid):
    result = await conn.execute(
        text("""
            SELECT count(*), coalesce(sum(amount), 0)
            FROM public.payment_transactions
            WHERE restaurant_id = :rid
              AND bill_id = :bid
        """),
        {"rid": rid, "bid": bid},
    )

    return result.one()


async def configure_transaction(conn, isolation):
    allowed = {
        "READ UNCOMMITTED",
        "READ COMMITTED",
        "REPEATABLE READ",
        "SERIALIZABLE",
    }

    assert isolation in allowed

    await conn.execute(text(f"SET TRANSACTION ISOLATION LEVEL {isolation}"))

    await conn.execute(text("SET LOCAL statement_timeout = '30s'"))

    await conn.execute(text("SET LOCAL lock_timeout = '10s'"))

    actual = await conn.scalar(text("SHOW transaction_isolation"))

    assert actual.upper() == isolation


async def counts(conn):
    restaurants = await conn.scalar(text("SELECT count(*) FROM public.restaurants"))

    bills = await conn.scalar(text("SELECT count(*) FROM public.bills"))

    return restaurants, bills


@pytest.mark.integration
@pytest.mark.asyncio
async def test_payment_transaction_isolation_regression():
    if (
        os.getenv("RESTAURANT_LIVE_TESTS") != "1"
        or os.getenv("PHASE71_DISPOSABLE_CONFIRMED") != "1"
    ):
        pytest.skip("Disposable database confirmation required")

    engine = create_async_engine(
        get_settings().database_url,
        poolclass=NullPool,
        isolation_level="READ COMMITTED",
    )

    isolation_levels = (
        "READ UNCOMMITTED",
        "READ COMMITTED",
        "REPEATABLE READ",
        "SERIALIZABLE",
    )

    fixtures = []
    results = []

    try:
        async with engine.connect() as observer:
            baseline = await fingerprint(observer)
            initial_counts = await counts(observer)

            revision = await observer.scalar(
                text("SELECT version_num FROM alembic_version")
            )

            assert revision == "94af09d1c901"

        actor = uuid4()

        async with engine.begin() as conn:
            for isolation in isolation_levels:
                rid = await create_restaurant(conn)
                bid = await create_bill(conn, rid, actor)

                fixtures.append((isolation, rid, bid))

        for isolation, rid, bid in fixtures:
            print(f"\nISOLATION REGRESSION: {isolation}")

            async with (
                engine.connect() as first,
                engine.connect() as second,
            ):
                tx_a = await first.begin()
                tx_b = await second.begin()

                try:
                    await configure_transaction(first, "READ COMMITTED")

                    await configure_transaction(second, isolation)

                    pid_a = await first.scalar(text("SELECT pg_backend_pid()"))

                    pid_b = await second.scalar(text("SELECT pg_backend_pid()"))

                    assert pid_a != pid_b

                    count, total = await invoice_balance(second, rid, bid)

                    assert count == 0
                    assert total == Decimal("0.00")

                    await insert_payment(first, rid, bid, actor, "70.00")

                    await tx_a.commit()

                    count, visible = await invoice_balance(second, rid, bid)

                    fresh_snapshot = isolation in {
                        "READ UNCOMMITTED",
                        "READ COMMITTED",
                    }

                    expected_visible = Decimal("70.00" if fresh_snapshot else "0.00")

                    assert visible == expected_visible

                    assert count == (1 if fresh_snapshot else 0)

                    expected_code = (
                        "P0001" if isolation == "READ COMMITTED" else "0A000"
                    )

                    expected_message = (
                        "Overpayment"
                        if isolation == "READ COMMITTED"
                        else ("Payment insertion requires READ COMMITTED isolation")
                    )

                    try:
                        await insert_payment(
                            second,
                            rid,
                            bid,
                            actor,
                            "70.00",
                        )

                    except DBAPIError as error:
                        assert sqlstate(error) == expected_code, (
                            isolation,
                            sqlstate(error),
                            expected_code,
                            str(error.orig),
                        )

                        assert expected_message in str(error.orig)

                    else:
                        raise AssertionError(f"Unsafe second insert: {isolation}")

                finally:
                    if tx_a.is_active:
                        await tx_a.rollback()

                    if tx_b.is_active:
                        await tx_b.rollback()

            async with engine.connect() as observer:
                count, committed = await invoice_balance(observer, rid, bid)

                assert count == 1
                assert committed == Decimal("70.00")

            results.append(
                {
                    "isolation": isolation,
                    "visible_paid": str(visible),
                    "rejection_sqlstate": expected_code,
                    "committed_count": count,
                    "committed_total": str(committed),
                    "second_insert_rejected": True,
                }
            )

            print(f"PASS: {isolation}; visible={visible}; rejected={expected_code}")

        async with engine.connect() as observer:
            final = await fingerprint(observer)
            final_counts = await counts(observer)

            overpaid = await observer.scalar(
                text("""
                    SELECT count(*)
                    FROM (
                        SELECT b.id, b.restaurant_id
                        FROM public.bills b
                        JOIN public.payment_transactions p
                          ON p.bill_id = b.id
                         AND p.restaurant_id = b.restaurant_id
                        GROUP BY
                            b.id, b.restaurant_id, b.total
                        HAVING sum(p.amount) > b.total
                    ) violations
                """)
            )

            assert overpaid == 0

        baseline_map = {row[0]: row for row in baseline}

        final_map = {row[0]: row for row in final}

        for key, row in baseline_map.items():
            assert final_map.get(key) == row

        new_records = [row for key, row in final_map.items() if key not in baseline_map]

        assert len(new_records) == 4

        assert {row[2] for row in new_records} == {str(bid) for _, _, bid in fixtures}

        assert all(Decimal(row[6]) == Decimal("70.00") for row in new_records)

        assert final_counts == (
            initial_counts[0] + 4,
            initial_counts[1] + 4,
        )

        assert len(results) == 4

        summary = {
            "step": "07C.4F",
            "database_revision": revision,
            "isolation_levels_passed": len(results),
            "initial_ledger_records": len(baseline),
            "final_ledger_records": len(final),
            "historical_records_preserved": True,
            "persistent_synthetic_payments": 4,
            "persistent_synthetic_restaurants": 4,
            "persistent_synthetic_bills": 4,
            "synthetic_payment_total": "280.00",
            "overpaid_invoices": overpaid,
            "results": results,
        }

        report = os.getenv("PHASE93_ISOLATION_REGRESSION_REPORT")

        if report:
            destination = Path(report)
            destination.mkdir(parents=True, exist_ok=True)

            (destination / "isolation-regression.json").write_text(
                json.dumps(summary, indent=2),
                encoding="utf-8",
            )

        print("\nPERMANENT ISOLATION REGRESSION PASSED")

        for key, value in summary.items():
            if key != "results":
                print(f"{key}: {value}")

    finally:
        await engine.dispose()
