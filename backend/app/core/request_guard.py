"""Bound API request bodies and public-route request bursts per worker."""

import time
from collections import OrderedDict

from starlette.responses import JSONResponse


class RequestGuardMiddleware:
    def __init__(self, app, max_body=6 * 1024 * 1024, limit=600, window=60):
        self.app = app
        self.max_body = max_body
        self.limit = limit
        self.window = window
        self.buckets = OrderedDict()

    async def __call__(self, scope, receive, send):
        path = scope.get("path", "")
        if scope["type"] != "http" or not path.startswith("/api/v1/"):
            await self.app(scope, receive, send)
            return

        async def reject(code, detail, headers=None):
            await JSONResponse({"detail": detail}, code, headers=headers)(
                scope, receive, send
            )

        if path.startswith("/api/v1/public/"):
            now = time.monotonic()
            while self.buckets:
                first = next(iter(self.buckets))
                if now - self.buckets[first][0] < self.window:
                    break
                self.buckets.popitem(last=False)
            key = (scope.get("client") or ("unknown", 0))[0]
            if key not in self.buckets:
                if len(self.buckets) >= 4096:
                    await reject(
                        429, "Request limit reached", {"Retry-After": str(self.window)}
                    )
                    return
                self.buckets[key] = (now, 0)
            start, count = self.buckets[key]
            if count >= self.limit:
                await reject(
                    429, "Request limit reached", {"Retry-After": str(self.window)}
                )
                return
            self.buckets[key] = (start, count + 1)

        if scope.get("method") not in {"POST", "PUT", "PATCH", "DELETE"}:
            await self.app(scope, receive, send)
            return
        lengths = [v for k, v in scope.get("headers", []) if k == b"content-length"]
        if lengths:
            if len(lengths) != 1 or not lengths[0].isdigit() or len(lengths[0]) > 20:
                await reject(400, "Invalid content length")
                return
            if int(lengths[0]) > self.max_body:
                await reject(413, "Request body too large")
                return
        body = bytearray()
        while True:
            message = await receive()
            if message["type"] == "http.disconnect":
                return
            chunk = message.get("body", b"")
            if len(body) + len(chunk) > self.max_body:
                await reject(413, "Request body too large")
                return
            body.extend(chunk)
            if not message.get("more_body", False):
                break
        if lengths and len(body) != int(lengths[0]):
            await reject(400, "Invalid content length")
            return
        delivered = False

        async def replay():
            nonlocal delivered
            if delivered:
                return await receive()
            delivered = True
            return {"type": "http.request", "body": bytes(body), "more_body": False}

        await self.app(scope, replay, send)
