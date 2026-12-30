import pytest
import pytest_asyncio
from sqlalchemy import inspect, text
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool

from app.core.config import get_settings

EXPECTED_TABLES = {
    "restaurants",
    "staff_members",
    "restaurant_tables",
    "menu_categories",
    "menu_items",
    "table_sessions",
    "orders",
    "order_items",
    "payments",
    "invoices",
    "staff_invitations",
    "staff_audit_events",
}


@pytest_asyncio.fixture
async def db_engine():
    settings = get_settings()

    assert settings.database_url, "DATABASE_URL is not configured"

    engine = create_async_engine(
        settings.database_url,
        poolclass=NullPool,
    )

    try:
        yield engine
    finally:
        await engine.dispose()


@pytest.mark.integration
@pytest.mark.asyncio
async def test_database_connection(db_engine):
    async with db_engine.connect() as connection:
        result = await connection.execute(text("SELECT 1"))

        assert result.scalar_one() == 1


@pytest.mark.integration
@pytest.mark.asyncio
async def test_required_database_tables(db_engine):
    async with db_engine.connect() as connection:
        tables = await connection.run_sync(
            lambda conn: set(inspect(conn).get_table_names(schema="public"))
        )

        missing_tables = EXPECTED_TABLES - tables

        assert not missing_tables, f"Missing tables: {sorted(missing_tables)}"


@pytest.mark.integration
@pytest.mark.asyncio
async def test_rls_enabled(db_engine):
    query = text("""
        SELECT
            c.relname AS table_name,
            c.relrowsecurity AS rls_enabled
        FROM pg_class c
        JOIN pg_namespace n
            ON n.oid = c.relnamespace
        WHERE n.nspname = 'public'
        AND c.relkind IN ('r', 'p')
    """)

    async with db_engine.connect() as connection:
        result = await connection.execute(query)

        tables = {row["table_name"]: row["rls_enabled"] for row in result.mappings()}

        for table in EXPECTED_TABLES:
            assert table in tables
            assert tables[table] is True, f"RLS is disabled on {table}"


@pytest.mark.integration
@pytest.mark.asyncio
@pytest.mark.parametrize(
    "role",
    ["anon", "authenticated"],
)
async def test_direct_table_access_denied(
    db_engine,
    role,
):
    query = text("""
        SELECT
            has_table_privilege(
                :role,
                CAST(:table_name AS regclass),
                'SELECT, INSERT, UPDATE, DELETE,
                 TRUNCATE, REFERENCES, TRIGGER'
            ) AS table_access,
            has_any_column_privilege(
                :role,
                CAST(:table_name AS regclass),
                'SELECT, INSERT, UPDATE, REFERENCES'
            ) AS column_access
    """)

    async with db_engine.connect() as connection:
        for table in EXPECTED_TABLES:
            result = await connection.execute(
                query,
                {
                    "role": role,
                    "table_name": f"public.{table}",
                },
            )

            row = result.mappings().one()

            assert not row["table_access"], f"{role} has table access to {table}"

            assert not row["column_access"], f"{role} has column access to {table}"
