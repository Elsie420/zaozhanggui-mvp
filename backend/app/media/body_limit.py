from starlette.exceptions import HTTPException
from starlette.responses import JSONResponse


class BodyLimit:
    """Count actual ASGI bytes, including requests without Content-Length."""
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        upload = scope.get("path") == "/api/v1/media/assets" and scope.get("method") == "POST"
        limit = 200 * 1024 * 1024 if upload else 131072
        headers = dict(scope.get("headers", []))
        length = headers.get(b"content-length", b"")
        too_large = length.isdigit() and int(length) > limit
        response = JSONResponse(status_code=413, content={"detail": {"code": "BODY_TOO_LARGE", "message": "请求内容过大"}})
        if too_large:
            return await response(scope, receive, send)
        total, exceeded, replaced = 0, False, False
        async def bounded_receive():
            nonlocal total, exceeded
            message = await receive()
            if message["type"] == "http.request":
                total += len(message.get("body", b""))
                if total > limit:
                    exceeded = True
                    raise HTTPException(status_code=413, detail="请求内容过大")
            return message
        async def bounded_send(message):
            nonlocal replaced
            if exceeded:
                if not replaced:
                    replaced = True
                    await response(scope, receive, send)
                return
            await send(message)
        await self.app(scope, bounded_receive, bounded_send)
