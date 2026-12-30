"""Private menu image storage; credentials never returned to callers."""

import os
from urllib.parse import quote

import httpx
from fastapi import HTTPException

from app.core.config import get_settings


async def storage_request(method, path, **kwargs):
    settings = get_settings()
    key = os.getenv("SUPABASE_MENU_STORAGE_KEY")
    if not key or not settings.supabase_url:
        raise HTTPException(503, "Menu storage not configured")
    try:
        async with httpx.AsyncClient(timeout=20) as client:
            response = await client.request(
                method,
                f"{settings.supabase_url}/storage/v1/{path}",
                headers={
                    "apikey": key,
                    "Authorization": f"Bearer {key}",
                    **kwargs.pop("headers", {}),
                },
                **kwargs,
            )
    except httpx.RequestError:
        raise HTTPException(503, "Menu storage unavailable") from None
    if not response.is_success:
        raise HTTPException(503, "Menu storage operation failed")
    return response


def object_path(path):
    return "object/menu-images/" + quote(path, safe="/")
