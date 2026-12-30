from uuid import UUID

import httpx
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import (
    HTTPAuthorizationCredentials,
    HTTPBearer,
)

from app.core.config import get_settings

bearer_scheme = HTTPBearer(auto_error=False)


async def get_verified_auth_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    request: Request = None,
):
    if credentials is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication token is required",
            headers={"WWW-Authenticate": "Bearer"},
        )

    if len(credentials.credentials) > 8192:
        raise HTTPException(
            401, "Invalid authentication token", headers={"WWW-Authenticate": "Bearer"}
        )

    settings = get_settings()

    if not settings.supabase_url or not settings.supabase_anon_key:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Authentication service is not configured",
        )

    try:
        url = f"{settings.supabase_url}/auth/v1/user"
        headers = {
            "apikey": settings.supabase_anon_key,
            "Authorization": f"Bearer {credentials.credentials}",
        }
        shared = getattr(request.state, "auth_http_client", None) if request else None
        if shared is None:
            async with httpx.AsyncClient(timeout=10.0) as client:
                response = await client.get(url, headers=headers)
        else:
            # Explicit request avoids inheriting cookies from another identity.
            try:
                response = await shared.send(httpx.Request("GET", url, headers=headers))
            finally:
                shared.cookies.clear()

    except httpx.RequestError:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Authentication service is unavailable",
        )

    if response.status_code in (400, 401, 403):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired authentication token",
            headers={"WWW-Authenticate": "Bearer"},
        )

    if response.status_code != 200:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Authentication verification failed",
        )

    try:
        user = response.json()
    except ValueError:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Invalid authentication service response",
        )

    if not isinstance(user, dict) or not user.get("id"):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid authenticated user",
        )

    try:
        UUID(user["id"])
    except (ValueError, TypeError, AttributeError):
        raise HTTPException(
            401, "Invalid authenticated user", headers={"WWW-Authenticate": "Bearer"}
        ) from None

    return user


async def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    request: Request = None,
):
    user = await get_verified_auth_user(credentials, request)
    return {"id": user["id"], "email": user.get("email"), "role": user.get("role")}


async def get_confirmed_email_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    request: Request = None,
):
    from datetime import datetime

    from email_validator import EmailNotValidError, validate_email

    user = await get_verified_auth_user(credentials, request)
    try:
        confirmed = datetime.fromisoformat(user.get("email_confirmed_at") or "")
        if confirmed.tzinfo is None:
            raise ValueError("Missing timezone")
        email = validate_email(
            user.get("email") or "", check_deliverability=False
        ).normalized
    except (ValueError, TypeError, EmailNotValidError):
        raise HTTPException(403, "Confirmed email required") from None
    return {"id": user["id"], "email": email}
