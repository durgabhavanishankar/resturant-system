import httpx
from fastapi import Request
from fastapi.security import HTTPAuthorizationCredentials

from app.core.config import get_settings
from app.core.security import get_verified_auth_user


async def test_shared_auth_client_checks_each_token(monkeypatch):
    settings = get_settings()
    monkeypatch.setattr(settings, "supabase_url", "https://example.test")
    monkeypatch.setattr(settings, "supabase_anon_key", "test-key")
    seen = []

    def handler(request):
        seen.append((request.headers["authorization"], request.headers.get("cookie")))
        return httpx.Response(
            200,
            json={"id": "11111111-1111-4111-8111-111111111111"},
            headers={"Set-Cookie": "session=private; Path=/"},
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        request = Request({"type": "http", "state": {"auth_http_client": client}})
        for token in ("first", "second"):
            credentials = HTTPAuthorizationCredentials(
                scheme="Bearer", credentials=token
            )
            await get_verified_auth_user(credentials, request)
        assert not client.is_closed
    assert seen == [("Bearer first", None), ("Bearer second", None)]
