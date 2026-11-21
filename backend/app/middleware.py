from fastapi import HTTPException
from starlette.responses import JSONResponse

from app.errors import error_body


class _BodyTooLarge(HTTPException):
    def __init__(self, max_bytes: int):
        super().__init__(
            status_code=413, detail=f"request body exceeds the {max_bytes}-byte limit"
        )


class BodySizeLimitMiddleware:
    """Rejects request bodies over max_bytes with 413.

    Checks the Content-Length header first (the normal case), and also counts
    streamed bytes for requests that do not declare a length.
    """

    def __init__(self, app, max_bytes: int):
        self.app = app
        self.max_bytes = max_bytes

    async def _reject(self, scope, receive, send):
        response = JSONResponse(
            status_code=413,
            content=error_body(
                "PAYLOAD_TOO_LARGE", f"request body exceeds the {self.max_bytes}-byte limit"
            ),
        )
        await response(scope, receive, send)

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        for name, value in scope.get("headers", []):
            if name == b"content-length":
                try:
                    too_big = int(value) > self.max_bytes
                except ValueError:
                    too_big = False
                if too_big:
                    await self._reject(scope, receive, send)
                    return
                break

        received = 0
        response_started = False

        async def limited_receive():
            nonlocal received
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > self.max_bytes:
                    raise _BodyTooLarge(self.max_bytes)
            return message

        async def tracking_send(message):
            nonlocal response_started
            if message["type"] == "http.response.start":
                response_started = True
            await send(message)

        try:
            await self.app(scope, limited_receive, tracking_send)
        except _BodyTooLarge:
            if not response_started:
                await self._reject(scope, receive, send)