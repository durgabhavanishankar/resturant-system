import os
from datetime import datetime
from decimal import Decimal
from uuid import uuid4
from zoneinfo import ZoneInfo

import httpx
import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool
from test_payment_locking_phase93 import create_bill, create_restaurant, insert_payment
from test_payment_real_auth_phase93 import add_membership, authenticate_accounts

from app.api.routes.analytics import QUERIES
from app.core.config import get_settings
from app.main import app


@pytest.mark.integration
@pytest.mark.usefixtures("phase93_application_engine_lifecycle")
async def test_analytics_live_completion():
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
    owner = accounts["owner"]["uid"]
    engine = create_async_engine(get_settings().database_url, poolclass=NullPool)
    try:
        async with engine.begin() as conn:
            a = await create_restaurant(conn)
            b = await create_restaurant(conn)
            for role, account in accounts.items():
                await add_membership(conn, a, account["uid"], role)
            await add_membership(conn, b, accounts["cashier"]["uid"], "owner")
            bill = await create_bill(conn, a, owner)
            await create_bill(conn, b, accounts["cashier"]["uid"])
            await insert_payment(conn, a, bill, owner, "60")
            payment = await conn.scalar(
                text(
                    "SELECT id FROM public.payment_transactions WHERE restaurant_id=:rid AND bill_id=:bid"
                ),
                {"rid": a, "bid": bill},
            )
            await conn.execute(
                text(
                    "INSERT INTO public.payment_refunds (id,restaurant_id,payment_id,bill_id,actor_user_id,amount,currency,method,reason,idempotency_key) VALUES (:id,:rid,:tid,:bid,:actor,10,'INR','cash','analytics fixture',:key)"
                ),
                dict(
                    id=uuid4(),
                    rid=a,
                    tid=payment,
                    bid=bill,
                    actor=owner,
                    key=uuid4().hex,
                ),
            )
        day = datetime.now(ZoneInfo("Asia/Kolkata")).date().isoformat()
        params = dict(start=day, end=day)
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test", timeout=60
        ) as client:

            async def call(report, role="owner", rid=a, expected=200, **extra):
                headers = (
                    {}
                    if role is None
                    else {"Authorization": "Bearer " + accounts[role]["token"]}
                )
                response = await client.get(
                    f"/api/v1/restaurants/{rid}/analytics/{report}",
                    params=params | extra,
                    headers=headers,
                )
                assert response.status_code == expected, (
                    report,
                    role,
                    response.status_code,
                    response.text[:300],
                )
                return response

            for report in ["overview", *QUERIES]:
                await call(report)
            for role in ("owner", "admin", "manager"):
                await call("overview", role)
            for role in ("cashier", "waiter", "kitchen"):
                await call("overview", role, expected=403)
            await call("overview", None, expected=401)
            await call("overview", rid=b, expected=404)
            await call("overview", rid=uuid4(), expected=404)
            data = (await call("overview")).json()["data"]
            assert Decimal(data["sales"][0]["billed"]) == 100
            assert Decimal(data["collections"][0]["collections"]) == 60
            assert Decimal(data["collections"][0]["refunds"]) == 10
            assert Decimal(data["collections"][0]["net_collections"]) == 50
            assert Decimal(data["outstanding"][0]["outstanding"]) == 40
            for grain in ("day", "week", "month"):
                result = (await call("sales", grain=grain)).json()["data"]["items"]
                assert len(result) == 1 and Decimal(result[0]["billed"]) == 100
            await call("orders", grain="day", expected=422)
            await call("sales", start="2026-02-02", end="2026-02-01", expected=422)
            csv = await call("sales", export="true")
            assert "text/csv" in csv.headers["content-type"] and "billed" in csv.text
            assert not (await call("sales", offset=1)).json()["data"]["items"]
        async with engine.connect() as conn:
            await conn.execute(text("SET TRANSACTION READ ONLY"))
            for name, sql in QUERIES.items():
                plan = await conn.execute(
                    text("EXPLAIN (FORMAT JSON) " + sql),
                    dict(
                        rid=a,
                        start=datetime.fromisoformat(day).replace(
                            tzinfo=ZoneInfo("Asia/Kolkata")
                        ),
                        end=datetime.now(ZoneInfo("Asia/Kolkata")),
                        zone="Asia/Kolkata",
                    ),
                )
                assert plan.scalar() is not None, name
                print(f"PASS: PostgreSQL query plan {name}")
    finally:
        await engine.dispose()
