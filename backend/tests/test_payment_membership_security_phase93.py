import os
from decimal import Decimal
from uuid import UUID

import httpx
import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool
from test_payment_locking_phase93 import (
    create_bill,
    create_restaurant,
    fingerprint,
)
from test_payment_real_auth_phase93 import (
    add_membership,
    payment_body,
)

from app.core.config import get_settings
from app.main import app


async def authenticate_cashier():
    settings = get_settings()

    email = os.getenv("PHASE93_AUTH_CASHIER_EMAIL")
    password = os.getenv("PHASE93_AUTH_CASHIER_PASSWORD")

    assert email and password, "Disposable cashier credentials required"

    async with httpx.AsyncClient(
        timeout=30.0,
        follow_redirects=False,
    ) as client:
        response = await client.post(
            f"{settings.supabase_url}/auth/v1/token",
            params={"grant_type": "password"},
            headers={
                "apikey": settings.supabase_anon_key,
            },
            json={
                "email": email,
                "password": password,
            },
        )

        assert response.status_code == 200, (
            "Cashier authentication failed",
            response.status_code,
        )

        data = response.json()
        token = data["access_token"]
        uid = UUID(data["user"]["id"])

        verified = await client.get(
            f"{settings.supabase_url}/auth/v1/user",
            headers={
                "apikey": settings.supabase_anon_key,
                "Authorization": f"Bearer {token}",
            },
        )

        assert verified.status_code == 200
        assert verified.json()["id"] == str(uid)

        return uid, token


@pytest.mark.integration
@pytest.mark.asyncio
@pytest.mark.usefixtures("phase93_application_engine_lifecycle")
async def test_payment_membership_security():
    if (
        os.getenv("RESTAURANT_LIVE_TESTS") != "1"
        or os.getenv("PHASE71_DISPOSABLE_CONFIRMED") != "1"
        or os.getenv("PHASE93_REAL_AUTH") != "1"
    ):
        pytest.skip("Disposable real authentication required")

    assert not app.dependency_overrides

    uid, token = await authenticate_cashier()

    engine = create_async_engine(
        get_settings().database_url,
        poolclass=NullPool,
        isolation_level="READ COMMITTED",
    )

    checks = 0

    def passed(message):
        nonlocal checks
        checks += 1
        print(f"PASS [{checks:03d}]: {message}")

    try:
        async with engine.connect() as conn:
            baseline = await fingerprint(conn)

            revision = await conn.scalar(
                text("SELECT version_num FROM alembic_version")
            )

            assert revision == "94af09d1c901"

        passed("Database revision and ledger baseline")

        async with engine.begin() as conn:
            rid = await create_restaurant(conn)

            await add_membership(
                conn,
                rid,
                uid,
                "cashier",
            )

            bid = await create_bill(conn, rid, uid)

        passed("Independent authorization fixture created")

        async def change_membership(statement):
            async with engine.begin() as conn:
                result = await conn.execute(
                    text(statement),
                    {
                        "rid": rid,
                        "uid": uid,
                    },
                )

                assert result.rowcount == 1

        prefix = f"/api/v1/restaurants/{rid}/payments"

        balance_path = f"{prefix}/bills/{bid}"

        transaction_path = f"{balance_path}/transactions"

        history_path = f"{prefix}/transactions"

        allocation_path = f"{balance_path}/allocation"

        headers = {"Authorization": f"Bearer {token}"}

        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://test",
            headers=headers,
            timeout=30.0,
        ) as client:

            async def check(
                method,
                path,
                expected,
                body=None,
            ):
                response = await client.request(
                    method,
                    path,
                    json=body,
                )

                assert response.status_code == expected, (
                    method,
                    path,
                    response.status_code,
                    expected,
                )

                if expected == 200:
                    return response.json()["data"]

                return None

            data = await check(
                "GET",
                balance_path,
                200,
            )

            assert Decimal(data["paid"]) == 0

            passed("Active cashier authorized")

            await change_membership("""
                UPDATE public.staff_members
                SET is_active = false
                WHERE restaurant_id = :rid
                  AND user_id = :uid
            """)

            for path in (
                balance_path,
                transaction_path,
                allocation_path,
                history_path,
            ):
                await check("GET", path, 404)

                passed("Deactivated membership read denied")

            await check(
                "POST",
                transaction_path,
                404,
                payment_body(),
            )

            passed("Deactivated membership payment denied")

            await change_membership("""
                UPDATE public.staff_members
                SET is_active = true
                WHERE restaurant_id = :rid
                  AND user_id = :uid
            """)

            await check("GET", balance_path, 200)

            passed("Reactivated membership authorized with same JWT")

            await change_membership("""
                UPDATE public.staff_members
                SET role = 'waiter'
                WHERE restaurant_id = :rid
                  AND user_id = :uid
            """)

            for path in (
                balance_path,
                transaction_path,
                allocation_path,
                history_path,
            ):
                await check("GET", path, 403)

                passed("Role downgrade read denied")

            await check(
                "POST",
                transaction_path,
                403,
                payment_body(),
            )

            passed("Role downgrade payment denied")

            await change_membership("""
                UPDATE public.staff_members
                SET role = 'cashier'
                WHERE restaurant_id = :rid
                  AND user_id = :uid
            """)

            await check("GET", balance_path, 200)

            passed("Restored cashier role authorized with same JWT")

            await change_membership("""
                DELETE FROM public.staff_members
                WHERE restaurant_id = :rid
                  AND user_id = :uid
            """)

            for path in (
                balance_path,
                transaction_path,
                allocation_path,
                history_path,
            ):
                await check("GET", path, 404)

                passed("Removed membership read denied")

            await check(
                "POST",
                transaction_path,
                404,
                payment_body(),
            )

            passed("Removed membership payment denied")

        async with engine.connect() as conn:
            final = await fingerprint(conn)

            assert final == baseline

            payment_count = await conn.scalar(
                text("""
                    SELECT count(*)
                    FROM public.payment_transactions
                    WHERE restaurant_id = :rid
                """),
                {"rid": rid},
            )

            assert payment_count == 0

            membership_count = await conn.scalar(
                text("""
                    SELECT count(*)
                    FROM public.staff_members
                    WHERE restaurant_id = :rid
                      AND user_id = :uid
                """),
                {
                    "rid": rid,
                    "uid": uid,
                },
            )

            assert membership_count == 0

            overpaid = await conn.scalar(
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

        passed("No unauthorized financial writes")
        passed("Historical payment ledger unchanged")
        passed("Synthetic membership removed")
        passed("No overpaid invoices")

        assert not app.dependency_overrides

        passed("Production dependencies preserved")

        assert checks == 25

        print("\nMEMBERSHIP SECURITY ACCEPTANCE PASSED")
        print(f"Functional checks: {checks}")
        print("Genuine access tokens used: 1")
        print("Token refresh during role changes: 0")
        print("Membership deactivation: VERIFIED")
        print("Membership reactivation: VERIFIED")
        print("Role downgrade: VERIFIED")
        print("Role restoration: VERIFIED")
        print("Membership removal: VERIFIED")
        print("Persistent synthetic memberships: 0")
        print("Persistent synthetic restaurants: 1")
        print("Persistent synthetic bills: 1")
        print("Persistent synthetic payments: 0")
        print(f"Historical ledger records: {len(baseline)}")
        print("Historical ledger preserved: True")
        print("Authentication overrides: 0")
        print("Database overrides: 0")
        print("Overpaid invoices: 0")

    finally:
        await engine.dispose()
