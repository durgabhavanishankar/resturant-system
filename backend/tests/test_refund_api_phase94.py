import os
from decimal import Decimal
from uuid import uuid4

import httpx
import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool
from test_payment_locking_phase93 import create_bill, create_restaurant, fingerprint
from test_payment_real_auth_phase93 import add_membership, authenticate_accounts

from app.core.config import get_settings
from app.main import app


@pytest.mark.integration
@pytest.mark.asyncio
@pytest.mark.usefixtures("phase93_application_engine_lifecycle")
async def test_refund_api():
    if any(
        os.getenv(k) != "1"
        for k in (
            "RESTAURANT_LIVE_TESTS",
            "PHASE71_DISPOSABLE_CONFIRMED",
            "PHASE93_REAL_AUTH",
        )
    ):
        pytest.skip("Disposable real authentication required")
    assert not app.dependency_overrides
    accounts = await authenticate_accounts()
    engine = create_async_engine(get_settings().database_url, poolclass=NullPool)
    checks = 0
    expected_refunds = set()

    async def snapshot(conn, table):
        # Only fixed internal table names are supplied.
        rows = await conn.execute(
            text(
                f"SELECT id::text, to_jsonb(t)::text FROM public.{table} t ORDER BY id"
            )
        )
        return {key: value for key, value in rows}

    try:
        async with engine.begin() as conn:
            assert (
                await conn.scalar(text("SELECT version_num FROM alembic_version"))
                == "94af09d1c901"
            )
            old_payments = await fingerprint(conn)
            old_bills = await snapshot(conn, "bills")
            old_refunds = await snapshot(conn, "payment_refunds")
            old_restaurants = await snapshot(conn, "restaurants")
            rid = await create_restaurant(conn)
            foreign = await create_restaurant(conn)
            owner = accounts["owner"]["uid"]
            for role, account in accounts.items():
                await add_membership(conn, rid, account["uid"], role)
            await add_membership(conn, foreign, owner, "owner")
            bills = {
                method: await create_bill(conn, rid, owner)
                for method in (
                    "cash",
                    "upi",
                    "debit_card",
                    "credit_card",
                    "bank_transfer",
                )
            }
        base = f"/api/v1/restaurants/{rid}/payments"
        other = f"/api/v1/restaurants/{foreign}/payments"
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test", timeout=30
        ) as client:

            async def call(
                method, path, status=200, role="owner", body=None, headers=None
            ):
                nonlocal checks
                if headers is None:
                    headers = {"Authorization": "Bearer " + accounts[role]["token"]}
                response = await client.request(
                    method, path, json=body, headers=headers
                )
                assert response.status_code == status, (
                    method,
                    path,
                    role,
                    response.status_code,
                    status,
                )
                checks += 1
                print(f"PASS [{checks:03d}]: {role} {method} {path} -> {status}")
                if status in (200, 201):
                    assert response.headers.get("cache-control") == "no-store"
                    return response.json()["data"]
                return None

            def body(amount="10.00", **kwargs):
                return dict(
                    amount=amount,
                    reason="Synthetic acceptance",
                    idempotency_key=uuid4().hex,
                    **kwargs,
                )

            payments = {}
            for method, bid in bills.items():
                data = dict(method=method, amount="100.00", idempotency_key=uuid4().hex)
                if method == "cash":
                    data["cash_received"] = "100.00"
                else:
                    data["reference"] = uuid4().hex
                payments[method] = (
                    await call(
                        "POST", f"{base}/bills/{bid}/transactions", 201, body=data
                    )
                )["id"]
            cash = f"{base}/transactions/{payments['cash']}"
            path = cash + "/refunds"
            await call("GET", cash + "/refundable", 401, headers={})
            await call(
                "GET",
                cash + "/refundable",
                401,
                headers={"Authorization": "Bearer invalid"},
            )
            await call("POST", path, 401, body=body(), headers={})
            initial = body("10.00")
            first = await call("POST", path, 201, body=initial)
            expected_refunds.add(first["id"])
            assert first["verification"] == "staff_recorded"
            assert first["actor_user_id"] == str(owner)
            assert (await call("POST", path, body=initial))["id"] == first["id"]
            await call("POST", path, 409, body=dict(initial, reason="Changed"))
            for amount in ("0", "-1", "0.001"):
                await call("POST", path, 422, body=body(amount))
            await call("POST", path, 409, body=body("90.01"))
            await call("POST", path, 422, body=body(reference="invalid-cash-reference"))
            for role in accounts:
                allowed = role in {"owner", "admin", "manager", "cashier"}
                for endpoint in (
                    cash + "/refundable",
                    path,
                    base + "/refunds",
                    base + "/refunds/" + first["id"],
                ):
                    await call("GET", endpoint, 200 if allowed else 403, role=role)
                write = role in {"owner", "admin", "manager"}
                row = await call(
                    "POST", path, 201 if write else 403, role=role, body=body()
                )
                if write:
                    expected_refunds.add(row["id"])
                    assert row["actor_user_id"] == str(accounts[role]["uid"])
            assert (
                Decimal((await call("GET", cash + "/refundable"))["refundable"]) == 60
            )
            final = await call("POST", path, 201, body=body("60.00"))
            expected_refunds.add(final["id"])
            assert Decimal((await call("GET", cash + "/refundable"))["refundable"]) == 0
            await call("POST", path, 409, body=body("0.01"))
            for method in ("upi", "debit_card", "credit_card", "bank_transfer"):
                endpoint = f"{base}/transactions/{payments[method]}/refunds"
                await call("POST", endpoint, 422, body=body())
                reference = uuid4().hex
                row = await call("POST", endpoint, 201, body=body(reference=reference))
                expected_refunds.add(row["id"])
                assert row["method"] == method
                await call("POST", endpoint, 409, body=body(reference=reference))
            history = await call("GET", base + "/refunds")
            assert {r["id"] for r in history["items"]} == expected_refunds
            page = await call("GET", base + "/refunds?limit=2")
            assert page["has_more"] and len(page["items"]) == 2
            rest = await call("GET", base + "/refunds?offset=2&limit=100")
            assert not rest["has_more"]
            assert [r["id"] for r in page["items"] + rest["items"]] == [
                r["id"] for r in history["items"]
            ]
            for query in ("limit=0", "limit=101", "offset=-1", "offset=100001"):
                await call("GET", base + "/refunds?" + query, 422)
            assert len((await call("GET", path))["items"]) == 5
            await call("GET", other + "/refunds/" + first["id"], 404)
            await call(
                "GET", f"{other}/transactions/{payments['cash']}/refundable", 404
            )
            await call(
                "POST",
                f"{other}/transactions/{payments['cash']}/refunds",
                404,
                body=body(),
            )
            assert not (await call("GET", other + "/refunds"))["items"]
            balance = await call("GET", f"{base}/bills/{bills['cash']}")
            assert (
                Decimal(balance["paid"]) == 100 and Decimal(balance["outstanding"]) == 0
            )
        async with engine.connect() as conn:
            new_payments = await fingerprint(conn)
            assert set(old_payments) <= set(new_payments)
            assert len(new_payments) == len(old_payments) + 5
            for table, old, added in (
                ("bills", old_bills, 5),
                ("restaurants", old_restaurants, 2),
                ("payment_refunds", old_refunds, 9),
            ):
                current = await snapshot(conn, table)
                assert all(current.get(k) == v for k, v in old.items())
                assert len(current) == len(old) + added
                if table == "payment_refunds":
                    assert set(current) - set(old) == expected_refunds
        print(f"HTTP checks passed: {checks}")
        print(
            "Historical financial records unchanged; synthetic additions: 5 payments, 5 bills, 2 restaurants, 9 refunds"
        )
    finally:
        await engine.dispose()
