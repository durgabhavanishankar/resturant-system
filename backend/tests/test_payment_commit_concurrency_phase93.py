import asyncio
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


async def configure(conn):
    await conn.execute(text("SET LOCAL statement_timeout = '45s'"))

    await conn.execute(text("SET LOCAL lock_timeout = '30s'"))

    assert await conn.scalar(text("SHOW transaction_isolation")) == "read committed"

    return await conn.scalar(text("SELECT pg_backend_pid()"))


async def balance(conn, rid, bid):
    result = await conn.execute(
        text("""
            SELECT count(*), coalesce(sum(amount), 0)
            FROM public.payment_transactions
            WHERE restaurant_id = :rid
              AND bill_id = :bid
        """),
        {
            "rid": rid,
            "bid": bid,
        },
    )

    return result.one()


async def wait_for_blocking(observer, blocked_pid, blocker_pid, task):
    for _ in range(60):
        assert not task.done(), (
            "Competing payment completed before lock contention was established"
        )

        blockers = await observer.scalar(
            text("SELECT pg_blocking_pids(:pid)"),
            {"pid": blocked_pid},
        )

        if blocker_pid in blockers:
            return

        await asyncio.sleep(0.1)

    raise AssertionError("Actual PostgreSQL lock contention not observed")


async def competing_insert(conn, rid, bid, actor, amount):
    try:
        await insert_payment(conn, rid, bid, actor, amount)

    except DBAPIError as error:
        return sqlstate(error), str(error.orig)

    return "ACCEPTED", ""


async def same_invoice(
    engine,
    rid,
    bid,
    actor,
    amount_a,
    amount_b,
    commit_a,
    expected_b,
    expected_count,
    expected_total,
):
    async with (
        engine.connect() as conn_a,
        engine.connect() as conn_b,
        engine.connect() as observer,
    ):
        tx_a = await conn_a.begin()
        tx_b = await conn_b.begin()

        task = None

        try:
            pid_a = await configure(conn_a)
            pid_b = await configure(conn_b)

            assert pid_a != pid_b

            await insert_payment(conn_a, rid, bid, actor, amount_a)

            task = asyncio.create_task(
                competing_insert(
                    conn_b,
                    rid,
                    bid,
                    actor,
                    amount_b,
                )
            )

            await wait_for_blocking(
                observer,
                pid_b,
                pid_a,
                task,
            )

            print("Actual PostgreSQL lock contention: VERIFIED")

            if commit_a:
                await tx_a.commit()
            else:
                await tx_a.rollback()

            result, message = await asyncio.wait_for(
                task,
                timeout=40,
            )

            assert result == expected_b, (
                result,
                expected_b,
                message,
            )

            if result == "ACCEPTED":
                await tx_b.commit()

            else:
                assert result == "P0001"
                assert "Overpayment" in message
                await tx_b.rollback()

        finally:
            if tx_a.is_active:
                await tx_a.rollback()

            if task is not None and not task.done():
                task.cancel()

                await asyncio.gather(
                    task,
                    return_exceptions=True,
                )

            if tx_b.is_active:
                await tx_b.rollback()

    async with engine.connect() as observer:
        count, total = await balance(observer, rid, bid)

        assert count == expected_count
        assert total == Decimal(expected_total)

    return {
        "lock_contention_verified": True,
        "transaction_a_committed": commit_a,
        "transaction_b_result": result,
        "committed_payment_count": count,
        "committed_total": str(total),
    }


async def independent_invoices(
    engine,
    rid_a,
    bid_a,
    rid_b,
    bid_b,
    actor,
):
    async with (
        engine.connect() as conn_a,
        engine.connect() as conn_b,
    ):
        tx_a = await conn_a.begin()
        tx_b = await conn_b.begin()

        try:
            pid_a = await configure(conn_a)
            pid_b = await configure(conn_b)

            assert pid_a != pid_b

            await conn_b.execute(text("SET LOCAL lock_timeout = '3s'"))

            await insert_payment(
                conn_a,
                rid_a,
                bid_a,
                actor,
                "100.00",
            )

            # B must complete while A remains uncommitted.
            await asyncio.wait_for(
                insert_payment(
                    conn_b,
                    rid_b,
                    bid_b,
                    actor,
                    "100.00",
                ),
                timeout=15,
            )

            assert tx_a.is_active

            await tx_b.commit()
            await tx_a.commit()

        finally:
            if tx_b.is_active:
                await tx_b.rollback()

            if tx_a.is_active:
                await tx_a.rollback()

    async with engine.connect() as observer:
        for rid, bid in (
            (rid_a, bid_a),
            (rid_b, bid_b),
        ):
            count, total = await balance(observer, rid, bid)

            assert count == 1
            assert total == Decimal("100.00")

    return {
        "independent_connections": True,
        "second_insert_completed_before_first_commit": True,
        "committed_payment_count": 2,
        "committed_total": "200.00",
    }


async def counts(conn):
    restaurants = await conn.scalar(text("SELECT count(*) FROM public.restaurants"))

    bills = await conn.scalar(text("SELECT count(*) FROM public.bills"))

    return restaurants, bills


@pytest.mark.integration
@pytest.mark.asyncio
async def test_payment_commit_concurrency():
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

    results = {}

    try:
        async with engine.connect() as observer:
            baseline = await fingerprint(observer)
            initial_counts = await counts(observer)

            revision = await observer.scalar(
                text("SELECT version_num FROM alembic_version")
            )

            assert revision == "94af09d1c901"

        print("Initial ledger records:", len(baseline))
        print("Initial restaurants:", initial_counts[0])
        print("Initial bills:", initial_counts[1])

        actor = uuid4()

        # Commit isolated synthetic invoice fixtures.
        async with engine.begin() as conn:
            rid_a = await create_restaurant(conn)
            rid_b = await create_restaurant(conn)

            bills_a = [await create_bill(conn, rid_a, actor) for _ in range(6)]

            bill_b = await create_bill(conn, rid_b, actor)

        print("\nSCENARIO 1: CONCURRENT OVERPAYMENT")

        results["concurrent_overpayment"] = await same_invoice(
            engine,
            rid_a,
            bills_a[0],
            actor,
            "70.00",
            "70.00",
            True,
            "P0001",
            1,
            "70.00",
        )

        print("PASS: Concurrent overpayment rejected")

        print("\nSCENARIO 2: CONCURRENT EXACT SETTLEMENT")

        results["exact_settlement"] = await same_invoice(
            engine,
            rid_a,
            bills_a[1],
            actor,
            "50.00",
            "50.00",
            True,
            "ACCEPTED",
            2,
            "100.00",
        )

        print("PASS: Both valid payments committed")

        print("\nSCENARIO 3: FIRST TRANSACTION ROLLBACK")

        results["first_transaction_rollback"] = await same_invoice(
            engine,
            rid_a,
            bills_a[2],
            actor,
            "70.00",
            "70.00",
            False,
            "ACCEPTED",
            1,
            "70.00",
        )

        print("PASS: Rolled-back payment did not consume invoice balance")

        print("\nSCENARIO 4: INDEPENDENT INVOICES")

        results["independent_invoices"] = await independent_invoices(
            engine,
            rid_a,
            bills_a[3],
            rid_a,
            bills_a[4],
            actor,
        )

        print("PASS: Independent invoice payments committed")

        print("\nSCENARIO 5: INDEPENDENT TENANTS")

        results["independent_tenants"] = await independent_invoices(
            engine,
            rid_a,
            bills_a[5],
            rid_b,
            bill_b,
            actor,
        )

        print("PASS: Independent tenant payments committed")

        async with engine.connect() as observer:
            final = await fingerprint(observer)
            final_counts = await counts(observer)

            old_ids = {row[0] for row in baseline}

            preserved = tuple(row for row in final if row[0] in old_ids)

            assert preserved == baseline

            new_records = [row for row in final if row[0] not in old_ids]

            assert len(new_records) == 8

            assert final_counts == (
                initial_counts[0] + 2,
                initial_counts[1] + 7,
            )

            expected_bills = {str(value) for value in [*bills_a, bill_b]}

            assert {str(row[2]) for row in new_records} == expected_bills

            assert {str(row[1]) for row in new_records} == {
                str(rid_a),
                str(rid_b),
            }

            committed_total = sum(
                (Decimal(row[6]) for row in new_records),
                Decimal("0.00"),
            )

            assert committed_total == Decimal("640.00")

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
                            b.id,
                            b.restaurant_id,
                            b.total
                        HAVING sum(p.amount) > b.total
                    ) violations
                """)
            )

            assert overpaid == 0

        assert len(results) == 5

        summary = {
            "project": "RestaurantOS",
            "step": "07C.4E",
            "database_revision": revision,
            "scenarios_passed": len(results),
            "actual_lock_contention_scenarios": sum(
                result.get(
                    "lock_contention_verified",
                    False,
                )
                for result in results.values()
            ),
            "initial_ledger_records": len(baseline),
            "final_ledger_records": len(final),
            "historical_records_preserved": True,
            "persistent_synthetic_payments": len(new_records),
            "persistent_synthetic_restaurants": final_counts[0] - initial_counts[0],
            "persistent_synthetic_bills": final_counts[1] - initial_counts[1],
            "synthetic_payment_total": str(committed_total),
            "overpaid_invoices": overpaid,
            "results": results,
        }

        report_path = os.getenv("PHASE93_CONCURRENCY_REPORT")

        if report_path:
            (Path(report_path) / "concurrency-acceptance.json").write_text(
                json.dumps(summary, indent=2),
                encoding="utf-8",
            )

        print("\n" + "=" * 55)
        print("COMMIT-LEVEL CONCURRENCY ACCEPTANCE PASSED")
        print("=" * 55)

        for key, value in summary.items():
            if key != "results":
                print(f"{key}: {value}")

    finally:
        await engine.dispose()
