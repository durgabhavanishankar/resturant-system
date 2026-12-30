import os
from uuid import uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool

from app.core.config import get_settings


@pytest.mark.integration
@pytest.mark.skipif(
    os.getenv("RESTAURANT_LIVE_TESTS") != "1", reason="Live database opt-in required"
)
async def test_menu_database():
    engine = create_async_engine(get_settings().database_url, poolclass=NullPool)
    try:
        async with engine.connect() as conn:
            tx = await conn.begin()
            try:
                for table in (
                    "menu_categories",
                    "menu_items",
                    "menu_item_variants",
                    "menu_addon_groups",
                    "menu_addon_options",
                    "menu_item_images",
                ):
                    result = await conn.execute(
                        text(
                            "SELECT relrowsecurity FROM pg_class WHERE oid = to_regclass(:name)"
                        ),
                        {"name": "public." + table},
                    )
                    assert result.scalar_one() is True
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
                            result = await conn.execute(
                                text(
                                    "SELECT has_table_privilege(:role, :name, :privilege)"
                                ),
                                {
                                    "role": role,
                                    "name": "public." + table,
                                    "privilege": privilege,
                                },
                            )
                            assert result.scalar_one() is False
                a, b, category, item = [uuid4() for _ in range(4)]
                for rid in (a, b):
                    await conn.execute(
                        text(
                            "INSERT INTO restaurants (id,name,slug,currency) VALUES (:id,'Menu test',:slug,'INR')"
                        ),
                        {"id": rid, "slug": "menu-test-" + rid.hex},
                    )
                await conn.execute(
                    text(
                        "INSERT INTO menu_categories (id,restaurant_id,name) VALUES (:id,:rid,'Test')"
                    ),
                    {"id": category, "rid": a},
                )
                query = text(
                    "INSERT INTO menu_items (id,restaurant_id,category_id,name,price,is_available) VALUES (:id,:rid,:cat,'Rice',:price,true)"
                )
                for rid, price in ((b, 10), (a, -1)):
                    with pytest.raises(IntegrityError):
                        async with conn.begin_nested():
                            await conn.execute(
                                query,
                                {
                                    "id": uuid4(),
                                    "rid": rid,
                                    "cat": category,
                                    "price": price,
                                },
                            )
                await conn.execute(
                    query, {"id": item, "rid": a, "cat": category, "price": 10}
                )
                with pytest.raises(IntegrityError):
                    async with conn.begin_nested():
                        await conn.execute(
                            text(
                                "INSERT INTO menu_item_variants (id,restaurant_id,menu_item_id,name,price) VALUES (:id,:rid,:item,'Large',20)"
                            ),
                            {"id": uuid4(), "rid": b, "item": item},
                        )
            finally:
                await tx.rollback()
    finally:
        await engine.dispose()
