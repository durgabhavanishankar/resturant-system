import os
from base64 import b64decode
from decimal import Decimal
from uuid import UUID, uuid4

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

from app.core.config import get_settings
from app.main import app

ROLES = (
    "owner",
    "admin",
    "manager",
    "cashier",
    "waiter",
    "kitchen",
)

AUTHORIZED = {
    "owner",
    "admin",
    "manager",
    "cashier",
}


async def authenticate_accounts():
    settings = get_settings()
    accounts = {}

    async with httpx.AsyncClient(
        timeout=30.0,
        follow_redirects=False,
    ) as client:
        for role in ROLES:
            prefix = f"PHASE93_AUTH_{role.upper()}"

            email = os.getenv(f"{prefix}_EMAIL")
            password = os.getenv(f"{prefix}_PASSWORD")

            assert email and password, f"Missing disposable credentials: {role}"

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
                role,
                response.status_code,
            )

            data = response.json()
            token = data["access_token"]
            uid = UUID(data["user"]["id"])

            assert data["user"].get("email_confirmed_at")
            assert len(token.split(".")) == 3

            verified = await client.get(
                f"{settings.supabase_url}/auth/v1/user",
                headers={
                    "apikey": settings.supabase_anon_key,
                    "Authorization": f"Bearer {token}",
                },
            )

            assert verified.status_code == 200
            assert verified.json()["id"] == str(uid)

            accounts[role] = {
                "uid": uid,
                "token": token,
            }

            print(f"PASS: Genuine Supabase identity: {role}")

    assert len({account["uid"] for account in accounts.values()}) == 6

    return accounts


async def add_membership(conn, rid, uid, role, active=True):
    await conn.execute(
        text("""
            INSERT INTO public.staff_members (
                id,
                restaurant_id,
                user_id,
                role,
                full_name,
                is_active
            )
            VALUES (
                :id,
                :rid,
                :uid,
                :role,
                :name,
                :active
            )
        """),
        {
            "id": uuid4(),
            "rid": rid,
            "uid": uid,
            "role": role,
            "name": f"Phase93 JWT {role}",
            "active": active,
        },
    )


def payment_body(amount="10.00"):
    return {
        "method": "cash",
        "amount": amount,
        "cash_received": amount,
        "idempotency_key": uuid4().hex,
    }


@pytest.mark.integration
@pytest.mark.asyncio
@pytest.mark.usefixtures("phase93_application_engine_lifecycle")
async def test_real_supabase_payment_authorization():
    if (
        os.getenv("RESTAURANT_LIVE_TESTS") != "1"
        or os.getenv("PHASE71_DISPOSABLE_CONFIRMED") != "1"
        or os.getenv("PHASE93_REAL_AUTH") != "1"
    ):
        pytest.skip("Disposable real authentication required")

    assert not app.dependency_overrides, "Dependency overrides are not permitted"

    accounts = await authenticate_accounts()

    engine = create_async_engine(
        get_settings().database_url,
        poolclass=NullPool,
        isolation_level="READ COMMITTED",
    )

    checks = 0
    matrix_checks = 0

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

        owner = accounts["owner"]["uid"]

        async with engine.begin() as conn:
            restaurant_a = await create_restaurant(conn)
            restaurant_b = await create_restaurant(conn)
            restaurant_c = await create_restaurant(conn)

            for role, account in accounts.items():
                await add_membership(
                    conn,
                    restaurant_a,
                    account["uid"],
                    role,
                )

            await add_membership(
                conn,
                restaurant_b,
                owner,
                "owner",
            )

            await add_membership(
                conn,
                restaurant_c,
                accounts["cashier"]["uid"],
                "cashier",
                active=False,
            )

            bill_a = await create_bill(conn, restaurant_a, owner)

            bill_b = await create_bill(conn, restaurant_b, owner)

            bill_c = await create_bill(conn, restaurant_c, owner)

        passed("Independent restaurant membership fixtures")

        def prefix(rid=restaurant_a):
            return f"/api/v1/restaurants/{rid}/payments"

        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://test",
            timeout=30.0,
        ) as client:

            async def call(
                method,
                path,
                expected=200,
                role="owner",
                body=None,
                headers=None,
            ):
                if headers is None:
                    headers = {"Authorization": ("Bearer " + accounts[role]["token"])}

                response = await client.request(
                    method,
                    path,
                    headers=headers,
                    json=body,
                )

                assert response.status_code == expected, (
                    method,
                    path,
                    role,
                    response.status_code,
                    expected,
                )

                if expected in (200, 201):
                    return response.json()["data"]

                return None

            balance_path = f"{prefix()}/bills/{bill_a}"

            transaction_path = f"{balance_path}/transactions"

            allocation_path = f"{balance_path}/allocation"

            history_path = f"{prefix()}/transactions"

            valid_token = accounts["owner"]["token"]

            parts = valid_token.split(".")

            signature = parts[2]

            replacement = "A" if signature[0] != "A" else "B"

            tampered = ".".join(
                (
                    parts[0],
                    parts[1],
                    replacement + signature[1:],
                )
            )

            invalid_headers = (
                {},
                {"Authorization": "Basic invalid"},
                {"Authorization": "Bearer invalid"},
                {"Authorization": f"Bearer {tampered}"},
            )

            for index, headers in enumerate(invalid_headers, start=1):
                await call(
                    "GET",
                    balance_path,
                    401,
                    headers=headers,
                )

                passed(f"Invalid authentication case {index}")

            await call(
                "POST",
                transaction_path,
                401,
                body=payment_body(),
                headers={},
            )

            passed("Unauthenticated payment creation denied")

            data = await call("GET", balance_path)

            assert Decimal(data["paid"]) == 0
            assert Decimal(data["outstanding"]) == 100

            passed("Authenticated unpaid invoice balance")

            initial_body = payment_body()

            initial = await call(
                "POST",
                transaction_path,
                201,
                body=initial_body,
            )

            assert initial["actor_user_id"] == str(owner)

            passed("Real authenticated payment and actor")

            replay = await call(
                "POST",
                transaction_path,
                200,
                body=initial_body,
            )

            assert replay["id"] == initial["id"]

            passed("Authenticated idempotent replay")

            receipt_path = f"{prefix()}/transactions/{initial['id']}/receipt"

            expected_records = {initial["id"]: str(owner)}

            for role in ROLES:
                allowed = role in AUTHORIZED
                expected_read = 200 if allowed else 403

                for path in (
                    balance_path,
                    transaction_path,
                    history_path,
                    allocation_path,
                    receipt_path,
                ):
                    result = await call(
                        "GET",
                        path,
                        expected_read,
                        role=role,
                    )

                    if allowed and path == receipt_path:
                        pdf = b64decode(
                            result["base64"],
                            validate=True,
                        )

                        assert pdf.startswith(b"%PDF-")

                    matrix_checks += 1

                    passed(f"RBAC {role}: GET {path.split('/payments')[1]}")

                result = await call(
                    "POST",
                    transaction_path,
                    201 if allowed else 403,
                    role=role,
                    body=payment_body(),
                )

                if allowed:
                    uid = str(accounts[role]["uid"])

                    assert result["actor_user_id"] == uid

                    expected_records[result["id"]] = uid

                matrix_checks += 1

                passed(f"RBAC {role}: POST payment")

            assert matrix_checks == 36

            data = await call("GET", allocation_path)

            assert Decimal(data["paid"]) == 50
            assert Decimal(data["outstanding"]) == 50
            assert data["status"] == "partial"

            passed("Authorized payments aggregate correctly")

            foreign = await call(
                "POST",
                f"{prefix(restaurant_b)}/bills/{bill_b}/transactions",
                201,
                body=payment_body(),
            )

            expected_records[foreign["id"]] = str(owner)

            passed("Authorized second restaurant payment")

            await call(
                "GET",
                f"{prefix()}/bills/{bill_b}",
                404,
            )

            passed("Cross-tenant invoice balance denied")

            await call(
                "GET",
                f"{prefix()}/bills/{bill_b}/transactions",
                404,
            )

            passed("Cross-tenant invoice transactions denied")

            await call(
                "POST",
                f"{prefix()}/bills/{bill_b}/transactions",
                404,
                body=payment_body(),
            )

            passed("Cross-tenant payment creation denied")

            await call(
                "GET",
                f"{prefix()}/bills/{bill_b}/allocation",
                404,
            )

            passed("Cross-tenant allocation denied")

            await call(
                "GET",
                f"{prefix()}/transactions/{foreign['id']}/receipt",
                404,
            )

            passed("Cross-tenant receipt denied")

            await call(
                "GET",
                f"{prefix(restaurant_b)}/transactions",
                404,
                role="cashier",
            )

            passed("Missing restaurant membership denied")

            await call(
                "GET",
                f"{prefix(restaurant_c)}/bills/{bill_c}",
                404,
                role="cashier",
            )

            passed("Inactive membership read denied")

            await call(
                "POST",
                f"{prefix(restaurant_c)}/bills/{bill_c}/transactions",
                404,
                role="cashier",
                body=payment_body(),
            )

            passed("Inactive membership payment denied")

            await call(
                "POST",
                transaction_path,
                409,
                body=payment_body("50.01"),
            )

            passed("Authenticated overpayment rejected")

            data = await call(
                "POST",
                transaction_path,
                201,
                role="cashier",
                body=payment_body("50.00"),
            )

            expected_records[data["id"]] = str(accounts["cashier"]["uid"])

            passed("Authenticated exact settlement")

            data = await call("GET", allocation_path)

            assert Decimal(data["paid"]) == 100
            assert Decimal(data["outstanding"]) == 0
            assert data["status"] == "paid"

            passed("Final authenticated invoice allocation")

            await call(
                "POST",
                transaction_path,
                409,
                body=payment_body("0.01"),
            )

            passed("Payment after settlement rejected")

            history = await call("GET", history_path)

            assert len(history["items"]) == 6

            assert {row["id"] for row in history["items"]} == set(expected_records) - {
                foreign["id"]
            }

            passed("Tenant-scoped authenticated history")

        async with engine.connect() as conn:
            final = await fingerprint(conn)

            rows = (
                await conn.execute(
                    text("""
                        SELECT id, actor_user_id, amount
                        FROM public.payment_transactions
                        WHERE restaurant_id IN (:a, :b, :c)
                    """),
                    {
                        "a": restaurant_a,
                        "b": restaurant_b,
                        "c": restaurant_c,
                    },
                )
            ).all()

            assert len(rows) == 7

            assert {
                str(row.id): str(row.actor_user_id) for row in rows
            } == expected_records

            assert sum(row.amount for row in rows) == Decimal("110.00")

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

        before = {row[0]: row for row in baseline}

        after = {row[0]: row for row in final}

        assert all(after.get(key) == row for key, row in before.items())

        assert set(after) - set(before) == set(expected_records)

        passed("Historical ledger and actor attribution preserved")

        assert not app.dependency_overrides

        passed("No authentication or database overrides")

        print("\nREAL JWT PAYMENT ACCEPTANCE PASSED")
        print(f"Functional checks: {checks}")
        print(f"Role-operation combinations: {matrix_checks}")
        print("Genuine authenticated identities: 6")
        print(f"Initial ledger records: {len(baseline)}")
        print(f"Final ledger records: {len(final)}")
        print("Persistent synthetic payments: 7")
        print("Persistent synthetic restaurants: 3")
        print("Persistent synthetic bills: 3")
        print("Synthetic payment total: 110.00")
        print("Historical ledger preserved: True")
        print("Overpaid invoices: 0")
        print("Authentication overrides: 0")
        print("Database overrides: 0")

    finally:
        await engine.dispose()
