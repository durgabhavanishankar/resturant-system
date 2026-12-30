"""Transactional kitchen integrity tests on the development database."""

import os
from uuid import uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool

from app.core.config import get_settings

pytestmark = pytest.mark.integration


async def execute(conn, sql, **params):
    return await conn.execute(text(sql), params)


async def rejected(conn, sql, code, **params):
    with pytest.raises(DBAPIError) as error:
        async with conn.begin_nested():
            await execute(conn, sql, **params)
    assert error.value.orig.sqlstate == code


async def seed(conn):
    a, b, s, t, cat, item, table, session, o, o2, line, line2 = [
        uuid4() for _ in range(12)
    ]
    for rid in (a, b):
        await execute(
            conn,
            "INSERT INTO restaurants (id,name,slug,currency) VALUES (:id,'Kitchen extended',:slug,'INR')",
            id=rid,
            slug="k71-" + rid.hex,
        )
    for rid, station in ((a, s), (b, t)):
        await execute(
            conn,
            "INSERT INTO kitchen_stations (id,restaurant_id,name) VALUES (:id,:rid,'Main')",
            id=station,
            rid=rid,
        )
    await execute(
        conn,
        "INSERT INTO menu_categories (id,restaurant_id,name) VALUES (:id,:rid,'Test')",
        id=cat,
        rid=a,
    )
    await execute(
        conn,
        "INSERT INTO menu_items (id,restaurant_id,category_id,name,price,is_available) VALUES (:id,:rid,:cat,'Rice',10,true)",
        id=item,
        rid=a,
        cat=cat,
    )
    await execute(
        conn,
        "INSERT INTO restaurant_tables (id,restaurant_id,table_number,capacity,qr_token) VALUES (:id,:rid,1,4,:token)",
        id=table,
        rid=a,
        token=uuid4().hex,
    )
    await execute(
        conn,
        "INSERT INTO table_sessions (id,restaurant_id,table_id,status) VALUES (:id,:rid,:table,'open')",
        id=session,
        rid=a,
        table=table,
    )
    for order, oid in ((o, line), (o2, line2)):
        await execute(
            conn,
            "INSERT INTO orders (id,restaurant_id,session_id,status,total_amount) VALUES (:id,:rid,:session,'pending',10)",
            id=order,
            rid=a,
            session=session,
        )
        await execute(
            conn,
            "INSERT INTO order_items (id,restaurant_id,order_id,menu_item_id,item_name,quantity,unit_price,base_price,addons_price,subtotal,line_status) VALUES (:id,:rid,:order,:item,'Rice',1,10,10,0,10,'pending')",
            id=oid,
            rid=a,
            order=order,
            item=item,
        )
    return dict(
        a=a,
        b=b,
        s=s,
        t=t,
        cat=cat,
        item=item,
        o=o,
        o2=o2,
        line=line,
        line2=line2,
        k=uuid4(),
        ki=uuid4(),
        event=uuid4(),
    )


TICKET = "INSERT INTO kitchen_tickets (id,restaurant_id,order_id,station_id) VALUES (:k,:a,:o,:s)"
LINE = "INSERT INTO kitchen_ticket_items (id,restaurant_id,order_id,ticket_id,order_item_id) VALUES (:ki,:a,:o,:k,:line)"
EVENT = "INSERT INTO kitchen_ticket_events (id,restaurant_id,order_id,ticket_id,event_type) VALUES (:event,:a,:o,:k,'created')"


@pytest.mark.parametrize(
    "case",
    [
        "station_duplicate",
        "station_tenants",
        "routing_cross",
        "routing_empty",
        "routing_both",
        "routing_valid",
        "settings_cross",
        "settings_target",
        "ticket_duplicate",
        "ticket_cross",
        "line_duplicate",
        "line_cross_order",
        "priority",
        "lifecycle",
        "transition",
        "initial_status",
        "timestamps",
        "identity",
        "ticket_delete",
        "line_delete",
        "event_create",
        "event_update",
        "event_delete",
    ],
)
async def test_kitchen_integrity(case):
    assert os.getenv("RESTAURANT_LIVE_TESTS") == "1", (
        "Development database opt-in required"
    )
    engine = create_async_engine(get_settings().database_url, poolclass=NullPool)
    try:
        async with engine.connect() as conn:
            tx = await conn.begin()
            try:
                d = await seed(conn)
                await execute(conn, TICKET, **d)
                await execute(conn, LINE, **d)
                await execute(conn, EVENT, **d)
                d["new"] = uuid4()
                if case == "station_duplicate":
                    await rejected(
                        conn,
                        "INSERT INTO kitchen_stations (id,restaurant_id,name) VALUES (:new,:a,'Main')",
                        "23505",
                        **d,
                    )
                elif case == "station_tenants":
                    assert (
                        await execute(
                            conn,
                            "SELECT count(*) FROM kitchen_stations WHERE restaurant_id IN (:a,:b) AND name='Main'",
                            **d,
                        )
                    ).scalar_one() == 2
                elif case.startswith("routing_"):
                    sql = "INSERT INTO kitchen_station_assignments (id,restaurant_id,station_id,menu_item_id,category_id) VALUES (:new,:a,:s,:item,:cat)"
                    if case == "routing_cross":
                        await rejected(
                            conn, sql, "23503", **(d | {"s": d["t"], "cat": None})
                        )
                    elif case == "routing_empty":
                        await rejected(
                            conn, sql, "23514", **(d | {"item": None, "cat": None})
                        )
                    elif case == "routing_both":
                        await rejected(conn, sql, "23514", **d)
                    else:
                        await execute(conn, sql, **(d | {"cat": None}))
                        await execute(conn, sql, **(d | {"new": uuid4(), "item": None}))
                elif case.startswith("settings_"):
                    sql = "INSERT INTO kitchen_settings (restaurant_id,default_station_id,target_minutes) VALUES (:a,:s,:minutes)"
                    await rejected(
                        conn,
                        sql,
                        "23503" if case == "settings_cross" else "23514",
                        **(
                            d
                            | {
                                "s": d["t"] if case == "settings_cross" else d["s"],
                                "minutes": 20 if case == "settings_cross" else 0,
                            }
                        ),
                    )
                elif case == "ticket_duplicate":
                    await rejected(conn, TICKET, "23505", **(d | {"k": d["new"]}))
                elif case == "ticket_cross":
                    await rejected(
                        conn, TICKET, "23503", **(d | {"k": d["new"], "s": d["t"]})
                    )
                elif case == "line_duplicate":
                    await rejected(conn, LINE, "23505", **(d | {"ki": d["new"]}))
                elif case == "line_cross_order":
                    await rejected(
                        conn,
                        LINE,
                        "23503",
                        **(d | {"ki": d["new"], "line": d["line2"]}),
                    )
                elif case == "priority":
                    await rejected(
                        conn,
                        "UPDATE kitchen_tickets SET priority=101 WHERE id=:k",
                        "23514",
                        **d,
                    )
                elif case == "lifecycle":
                    for status in ("preparing", "ready", "cancelled"):
                        await execute(
                            conn,
                            "UPDATE kitchen_tickets SET status=:status WHERE id=:k",
                            **d,
                            status=status,
                        )
                        await execute(
                            conn,
                            "UPDATE kitchen_ticket_items SET status=CAST(:status AS VARCHAR),started_at=created_at,ready_at=CASE WHEN CAST(:status AS VARCHAR)='preparing' THEN NULL ELSE created_at END WHERE id=:ki",
                            **d,
                            status=status,
                        )
                    assert (
                        await execute(
                            conn,
                            "SELECT status FROM kitchen_ticket_items WHERE id=:ki",
                            **d,
                        )
                    ).scalar_one() == "cancelled"
                elif case == "transition":
                    await rejected(
                        conn,
                        "UPDATE kitchen_tickets SET status='ready' WHERE id=:k",
                        "P0001",
                        **d,
                    )
                    await rejected(
                        conn,
                        "UPDATE kitchen_ticket_items SET status='ready',started_at=created_at,ready_at=created_at WHERE id=:ki",
                        "P0001",
                        **d,
                    )
                elif case == "initial_status":
                    await rejected(
                        conn,
                        "INSERT INTO kitchen_tickets (id,restaurant_id,order_id,station_id,status) VALUES (:new,:a,:o2,:s,'ready')",
                        "P0001",
                        **d,
                    )
                elif case == "timestamps":
                    await rejected(
                        conn,
                        "UPDATE kitchen_ticket_items SET status='preparing' WHERE id=:ki",
                        "23514",
                        **d,
                    )
                    await rejected(
                        conn,
                        "UPDATE kitchen_ticket_items SET started_at=created_at-interval '1 second' WHERE id=:ki",
                        "23514",
                        **d,
                    )
                elif case == "identity":
                    await rejected(
                        conn,
                        "UPDATE kitchen_tickets SET order_id=:o2 WHERE id=:k",
                        "P0001",
                        **d,
                    )
                elif case == "ticket_delete":
                    await rejected(
                        conn, "DELETE FROM kitchen_tickets WHERE id=:k", "P0001", **d
                    )
                elif case == "line_delete":
                    await rejected(
                        conn,
                        "DELETE FROM kitchen_ticket_items WHERE id=:ki",
                        "P0001",
                        **d,
                    )
                elif case == "event_create":
                    assert (
                        await execute(
                            conn,
                            "SELECT event_type FROM kitchen_ticket_events WHERE id=:event",
                            **d,
                        )
                    ).scalar_one() == "created"
                elif case == "event_update":
                    await rejected(
                        conn,
                        "UPDATE kitchen_ticket_events SET event_type='changed' WHERE id=:event",
                        "P0001",
                        **d,
                    )
                elif case == "event_delete":
                    await rejected(
                        conn,
                        "DELETE FROM kitchen_ticket_events WHERE id=:event",
                        "P0001",
                        **d,
                    )
            finally:
                await tx.rollback()
    finally:
        await engine.dispose()
