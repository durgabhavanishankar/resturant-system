from fastapi import FastAPI, Request
from fastapi.testclient import TestClient

from app.core.request_guard import RequestGuardMiddleware


def client():
    app = FastAPI()

    @app.post("/api/v1/echo")
    async def echo(request: Request):
        return {"size": len(await request.body())}

    @app.get("/api/v1/public/test")
    async def public():
        return {"ok": True}

    app.add_middleware(RequestGuardMiddleware, max_body=8, limit=2)
    return TestClient(app)


def test_body_replayed():
    assert client().post("/api/v1/echo", content=b"12345678").json() == {"size": 8}


def test_large_body_rejected():
    assert client().post("/api/v1/echo", content=b"123456789").status_code == 413


def test_stream_limit():
    response = client().post("/api/v1/echo", content=iter([b"12345", b"67890"]))
    assert response.status_code == 413


def test_public_rate_limit():
    c = client()
    for _ in range(2):
        assert c.get("/api/v1/public/test").status_code == 200
    response = c.get("/api/v1/public/test")
    assert response.status_code == 429
    assert response.headers["retry-after"] == "60"
