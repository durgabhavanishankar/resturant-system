"""Opt-in PostgreSQL acceptance tests; ordinary fixtures always roll back."""

import asyncio
import os
from uuid import uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool

from app.core.config import get_settings
from app.db.order_foundation import allocate_order_number

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(
        os.getenv("RESTAURANT_PHASE61_ACCEPTANCE") != "1",
        reason="Explicit development DB opt-in required",
    ),
]


def engine():
    return create_async_engine(get_settings().database_url, poolclass=NullPool)


async def insert(conn, table, **values):
    await conn.execute(
        text(
            f"INSERT INTO {table} ({','.join(values)}) VALUES ({','.join(':' + k for k in values)})"
        ),
        values,
    )


async def reject(conn, table, values, constraint):
    with pytest.raises(IntegrityError) as error:
        async with conn.begin_nested():
            await insert(conn, table, **values)
    assert constraint in str(error.value)


async def restaurant(conn):
    rid = uuid4()
    await insert(
        conn,
        "restaurants",
        id=rid,
        name="Acceptance fixture",
        slug="fa61-" + rid.hex,
        currency="INR",
    )
    return rid


async def fixture(conn):
    from datetime import datetime, timedelta, timezone

    r, other = await restaurant(conn), await restaurant(conn)
    t, s, c, cat, m, m2, v, g, o, line, ts = [uuid4() for _ in range(11)]
    expiry = datetime.now(timezone.utc) + timedelta(hours=1)
    await insert(
        conn,
        "restaurant_tables",
        id=t,
        restaurant_id=r,
        table_number=1,
        capacity=4,
        qr_token=uuid4().hex,
    )
    session = dict(
        id=s,
        restaurant_id=r,
        table_id=t,
        session_token_hash=uuid4().hex * 2,
        status="active",
        qr_version=1,
        expires_at=expiry,
    )
    await insert(conn, "customer_sessions", **session)
    cart = dict(
        id=c,
        restaurant_id=r,
        table_id=t,
        customer_session_id=s,
        status="active",
        currency="INR",
        subtotal=220,
        expires_at=expiry,
    )
    await insert(conn, "carts", **cart)
    await insert(conn, "menu_categories", id=cat, restaurant_id=r, name="Test")
    for item in (m, m2):
        await insert(
            conn,
            "menu_items",
            id=item,
            restaurant_id=r,
            category_id=cat,
            name=item.hex,
            price=100,
            is_available=True,
        )
    await insert(
        conn,
        "menu_item_variants",
        id=v,
        restaurant_id=r,
        menu_item_id=m2,
        name="Large",
        price=120,
    )
    await insert(
        conn,
        "menu_addon_groups",
        id=g,
        restaurant_id=r,
        menu_item_id=m,
        name="Extras",
        max_selections=2,
    )
    await insert(
        conn,
        "menu_addon_options",
        id=o,
        restaurant_id=r,
        group_id=g,
        name="Extra",
        price=10,
    )
    item = dict(
        id=line,
        restaurant_id=r,
        cart_id=c,
        menu_item_id=m,
        quantity=2,
        base_price=100,
        addons_price=10,
        unit_price=110,
        subtotal=220,
    )
    await insert(conn, "cart_items", **item)
    addon = dict(
        id=uuid4(),
        restaurant_id=r,
        cart_item_id=line,
        menu_item_id=m,
        addon_group_id=g,
        addon_option_id=o,
        price=10,
    )
    await insert(conn, "cart_item_addons", **addon)
    await insert(
        conn, "table_sessions", id=ts, restaurant_id=r, table_id=t, status="open"
    )
    order = dict(
        id=uuid4(),
        restaurant_id=r,
        session_id=ts,
        table_id=t,
        customer_session_id=s,
        cart_id=c,
        status="pending",
        order_number="TEST-1",
        currency="INR",
        subtotal=220,
        tax_amount=11,
        discount_amount=5,
        service_charge=4,
        total_amount=230,
        idempotency_key="test",
        request_fingerprint="a" * 64,
        placed_at=datetime.now(timezone.utc),
    )
    return locals()


@pytest.mark.parametrize(
    "case",
    [
        "session_hash",
        "session_status",
        "session_tenant",
        "cart_duplicate",
        "cart_currency",
        "cart_negative",
        "cart_version",
        "line_quantity",
        "line_money",
        "line_variant",
        "line_tenant",
        "addon_negative",
        "addon_duplicate",
        "order_total",
        "order_fingerprint",
    ],
)
async def test_constraints(case):
    db = engine()
    try:
        async with db.connect() as conn:
            tx = await conn.begin()
            try:
                f = await fixture(conn)
                cases = {
                    "session_hash": (
                        "customer_sessions",
                        "session",
                        {"session_token_hash": "bad"},
                        "ck61_session_hash",
                    ),
                    "session_status": (
                        "customer_sessions",
                        "session",
                        {"status": "bad", "session_token_hash": "b" * 64},
                        "ck61_session_status",
                    ),
                    "session_tenant": (
                        "customer_sessions",
                        "session",
                        {"restaurant_id": f["other"], "session_token_hash": "b" * 64},
                        "fk61_session_table",
                    ),
                    "cart_duplicate": ("carts", "cart", {}, "ux61_active_cart"),
                    "cart_currency": (
                        "carts",
                        "cart",
                        {"currency": "inr", "status": "abandoned"},
                        "ck61_cart_values",
                    ),
                    "cart_negative": (
                        "carts",
                        "cart",
                        {"subtotal": -1, "status": "abandoned"},
                        "ck61_cart_values",
                    ),
                    "cart_version": (
                        "carts",
                        "cart",
                        {"version": 0, "status": "abandoned"},
                        "ck61_cart_values",
                    ),
                    "line_quantity": (
                        "cart_items",
                        "item",
                        {"quantity": 0, "subtotal": 0},
                        "ck61_cart_line_qty",
                    ),
                    "line_money": (
                        "cart_items",
                        "item",
                        {"subtotal": 221},
                        "ck61_cart_line_money",
                    ),
                    "line_variant": (
                        "cart_items",
                        "item",
                        {"variant_id": f["v"]},
                        "fk61_cart_variant",
                    ),
                    "line_tenant": (
                        "cart_items",
                        "item",
                        {"restaurant_id": f["other"]},
                        "fk61_cart_item_",
                    ),
                    "addon_negative": (
                        "cart_item_addons",
                        "addon",
                        {"price": -1},
                        "ck61_cart_item_addons_price",
                    ),
                    "addon_duplicate": (
                        "cart_item_addons",
                        "addon",
                        {},
                        "uq61_cart_item_addons_option",
                    ),
                    "order_total": (
                        "orders",
                        "order",
                        {"total_amount": 231},
                        "ck61_order_new",
                    ),
                    "order_fingerprint": (
                        "orders",
                        "order",
                        {"request_fingerprint": "bad"},
                        "ck61_order_new",
                    ),
                }
                table, key, changes, constraint = cases[case]
                await reject(
                    conn, table, dict(f[key], id=uuid4(), **changes), constraint
                )
            finally:
                await tx.rollback()
    finally:
        await db.dispose()


async def test_snapshots():
    db = engine()
    try:
        async with db.connect() as conn:
            tx = await conn.begin()
            try:
                f = await fixture(conn)
                order = f["order"]
                oid = order["id"]
                lid = uuid4()
                aid = uuid4()
                hid = uuid4()
                await insert(conn, "orders", **order)
                await insert(
                    conn,
                    "order_items",
                    id=lid,
                    restaurant_id=f["r"],
                    order_id=oid,
                    menu_item_id=f["m"],
                    item_name="Original",
                    quantity=2,
                    unit_price=110,
                    base_price=100,
                    addons_price=10,
                    subtotal=220,
                    line_status="pending",
                )
                await insert(
                    conn,
                    "order_item_addons",
                    id=aid,
                    restaurant_id=f["r"],
                    order_item_id=lid,
                    menu_item_id=f["m"],
                    addon_group_id=f["g"],
                    addon_option_id=f["o"],
                    price=10,
                    group_name_snapshot="Extras",
                    option_name_snapshot="Extra",
                )
                await insert(
                    conn,
                    "order_status_history",
                    id=hid,
                    restaurant_id=f["r"],
                    order_id=oid,
                    new_status="pending",
                    actor_type="system",
                )
                for table, ident, assignment, message in [
                    ("orders", oid, "total_amount=231", "Order snapshot is immutable"),
                    (
                        "order_items",
                        lid,
                        "item_name='Changed'",
                        "Order line snapshot is immutable",
                    ),
                    (
                        "order_item_addons",
                        aid,
                        "price=11",
                        "Order history is append-only",
                    ),
                    (
                        "order_status_history",
                        hid,
                        "reason='Changed'",
                        "Order history is append-only",
                    ),
                ]:
                    with pytest.raises(DBAPIError, match=message):
                        async with conn.begin_nested():
                            await conn.execute(
                                text(f"UPDATE {table} SET {assignment} WHERE id=:id"),
                                {"id": ident},
                            )
                    with pytest.raises(DBAPIError):
                        async with conn.begin_nested():
                            await conn.execute(
                                text(f"DELETE FROM {table} WHERE id=:id"), {"id": ident}
                            )
                await conn.execute(
                    text("UPDATE orders SET status='accepted' WHERE id=:id"),
                    {"id": oid},
                )
                await conn.execute(
                    text("UPDATE order_items SET line_status='preparing' WHERE id=:id"),
                    {"id": lid},
                )
            finally:
                await tx.rollback()
    finally:
        await db.dispose()


async def test_concurrent_counter():
    db = engine()
    rid = None
    try:
        async with db.begin() as conn:
            rid = await restaurant(conn)

        async def worker():
            async with db.begin() as conn:
                await conn.execute(text("SET LOCAL statement_timeout = '15s'"))
                return await allocate_order_number(conn, rid)

        numbers = await asyncio.gather(*(worker() for _ in range(8)))
        assert len(set(numbers)) == 8
        assert sorted(int(n.rsplit("-", 1)[1]) for n in numbers) == list(range(1, 9))
    finally:
        if rid is not None:
            async with db.begin() as conn:
                await conn.execute(
                    text("DELETE FROM order_counters WHERE restaurant_id=:id"),
                    {"id": rid},
                )
                await conn.execute(
                    text("DELETE FROM restaurants WHERE id=:id"), {"id": rid}
                )
        await db.dispose()


async def test_schema_security():
    db = engine()
    try:
        async with db.connect() as conn:
            assert (
                await conn.execute(
                    text("SELECT version_num FROM public.alembic_version")
                )
            ).scalar_one() == "94af09d1c901"
            for table in (
                "customer_sessions",
                "carts",
                "cart_items",
                "cart_item_addons",
                "orders",
                "order_items",
                "order_item_addons",
                "order_status_history",
                "order_counters",
            ):
                assert (
                    await conn.execute(
                        text(
                            "SELECT relrowsecurity FROM pg_class WHERE oid=to_regclass(:name)"
                        ),
                        {"name": "public." + table},
                    )
                ).scalar_one()
                for role in ("anon", "authenticated"):
                    for privilege in (
                        "SELECT",
                        "INSERT",
                        "UPDATE",
                        "DELETE",
                        "TRUNCATE",
                        "REFERENCES",
                        "TRIGGER",
                    ):
                        assert not (
                            await conn.execute(
                                text(
                                    "SELECT has_table_privilege(:role,:name,:privilege)"
                                ),
                                dict(
                                    role=role,
                                    name="public." + table,
                                    privilege=privilege,
                                ),
                            )
                        ).scalar_one()
    finally:
        await db.dispose()
