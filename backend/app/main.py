from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.routes.auth import router as auth_router
from app.api.routes.health import dispose_health_engine
from app.api.routes.health import router as health_router
from app.api.routes.menu import router as menu_router
from app.api.routes.public_menu import router as public_menu_router
from app.api.routes.restaurants import router as restaurants_router
from app.api.routes.staff import accept_router
from app.api.routes.staff import router as staff_router
from app.api.routes.tables import public_router as public_tables_router
from app.api.routes.tables import router as tables_router
from app.core.config import get_settings
from app.core.request_guard import RequestGuardMiddleware
from app.core.response_security import ResponseSecurityMiddleware


@asynccontextmanager
async def lifespan(app: FastAPI):
    async with httpx.AsyncClient(
        timeout=10.0,
        limits=httpx.Limits(max_connections=50, max_keepalive_connections=20),
    ) as client:
        try:
            yield {"auth_http_client": client}
        finally:
            await dispose_health_engine()


# 1. Create the FastAPI application first
app = FastAPI(
    lifespan=lifespan,
    title="Restaurant Management API",
    description="Restaurant QR Ordering and Management System",
    version="1.0.0",
    docs_url="/docs",
    redoc_url="/redoc",
)


# 2. Configure CORS for the Next.js frontend
app.add_middleware(RequestGuardMiddleware)
app.add_middleware(
    CORSMiddleware,
    allow_origins=list(
        dict.fromkeys(
            [
                "http://localhost:3000",
                "http://127.0.0.1:3000",
                get_settings().frontend_url.rstrip("/"),
            ]
        )
    ),
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS", "HEAD"],
    allow_headers=["Authorization", "Content-Type"],
)


# 3. Register API routers
app.include_router(
    health_router,
    prefix="/api/v1",
)

app.include_router(
    auth_router,
    prefix="/api/v1",
)

app.include_router(restaurants_router)
app.include_router(staff_router)
app.include_router(accept_router)

app.include_router(menu_router)
app.include_router(tables_router)
app.include_router(public_tables_router)
app.include_router(public_menu_router)


# 4. Root endpoint
@app.get("/", tags=["System"])
async def root():
    return {
        "status": "healthy",
        "service": "restaurant-api",
        "version": "1.0.0",
    }


app.add_middleware(ResponseSecurityMiddleware)


from app.api.routes.customer_cart import router as customer_cart_router  # noqa: E402

app.include_router(customer_cart_router)

from app.api.routes.ordering import router as ordering_router  # noqa: E402

app.include_router(ordering_router)

from app.api.routes.kitchen import router as kitchen_router  # noqa: E402

app.include_router(kitchen_router)

from app.api.routes.kitchen_tickets import router as kitchen_tickets_router  # noqa: E402

app.include_router(kitchen_tickets_router)

from app.api.routes import billing_extension as _billing_extension  # noqa: E402, F401
from app.api.routes.billing import router as billing_router  # noqa: E402

app.include_router(billing_router)

from app.api.routes.payments import router as payments_router  # noqa: E402

app.include_router(payments_router)

from app.api.routes.refunds import router as refunds_router  # noqa: E402

app.include_router(refunds_router)

from app.api.routes.reconciliation import router as reconciliation_router  # noqa: E402

app.include_router(reconciliation_router)

from app.api.routes.analytics import router as analytics_router  # noqa: E402

app.include_router(analytics_router)
