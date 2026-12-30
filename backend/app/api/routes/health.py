from fastapi import APIRouter, HTTPException
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from app.core.config import get_settings

settings = get_settings()
engine = (
    create_async_engine(
        settings.database_url,
        isolation_level="AUTOCOMMIT",
        pool_pre_ping=True,
        pool_size=1,
        max_overflow=0,
        pool_timeout=15,
        connect_args={"timeout": 15},
    )
    if settings.database_url
    else None
)


async def dispose_health_engine():
    if engine is not None:
        await engine.dispose()


router = APIRouter(tags=["Health"])


@router.get("/health")
async def health_check():
    return {
        "status": "healthy",
        "service": "restaurant-api",
        "message": "Restaurant backend is running successfully",
    }


@router.get("/health/database")
async def database_health():
    if engine is None:
        raise HTTPException(status_code=503, detail="Database is not configured")

    try:
        async with engine.connect() as connection:
            await connection.execute(text("SELECT 1"))

        return {
            "status": "connected",
            "database": "PostgreSQL",
            "message": "Database connection successful",
        }

    except Exception:
        raise HTTPException(status_code=503, detail="Database unavailable")
