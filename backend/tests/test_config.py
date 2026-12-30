import pytest

from app.core.config import Settings


@pytest.mark.unit
def test_postgresql_url_normalization():
    settings = Settings(
        _env_file=None,
        database_url=("postgresql://user:password@localhost/test"),
    )

    assert settings.database_url.startswith("postgresql+asyncpg://")


@pytest.mark.unit
def test_postgres_url_normalization():
    settings = Settings(
        _env_file=None,
        database_url=("postgres://user:password@localhost/test"),
    )

    assert settings.database_url.startswith("postgresql+asyncpg://")


@pytest.mark.unit
def test_asyncpg_url_preserved():
    url = "postgresql+asyncpg://user:password@localhost/test"

    settings = Settings(
        _env_file=None,
        database_url=url,
    )

    assert settings.database_url == url


@pytest.mark.unit
def test_supabase_url_normalization():
    settings = Settings(
        _env_file=None,
        supabase_url="https://example.supabase.co/",
    )

    assert settings.supabase_url == "https://example.supabase.co"
