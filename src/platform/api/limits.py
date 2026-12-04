"""
Request-body size limit (pure ASGI middleware).

Rejects bodies larger than `max_bytes` with 413 before the application can
buffer them: immediately when Content-Length is declared too large, and
mid-stream when a chunked body grows past the limit. In the streaming case
the middleware sends the 413 itself, then tells the application the client
disconnected and drops anything the application tries to send afterwards
(raising inside `receive` would be swallowed by the framework's body parser
and turned into a 400). This bounds the memory one request can consume.
"""

import json
import re

from starlette.types import ASGIApp, Message, Receive, Scope, Send


class MaxBodySizeMiddleware:
    def __init__(self, app: ASGIApp, *, max_bytes: int, overrides: list[tuple[str, int]] | None = None):
        if max_bytes <= 0 or any(limit <= 0 for _, limit in overrides or []):
            raise ValueError("limits must be positive")
        self.app = app
        self.max_bytes = max_bytes
        # (exact-match path regex, limit): e.g. a repository archive upload route. Everything else keeps max_bytes.
        self.overrides = [(re.compile(pattern), limit) for pattern, limit in overrides or []]

    def _limit_for(self, path: str) -> int:
        return next((limit for pattern, limit in self.overrides if pattern.fullmatch(path)), self.max_bytes)

    async def _reject(self, send: Send, limit: int) -> None:
        body = json.dumps({"detail": f"Request body exceeds {limit} bytes.", "code": "payload_too_large"})
        await send({"type": "http.response.start", "status": 413, "headers": [(b"content-type", b"application/json")]})
        await send({"type": "http.response.body", "body": body.encode()})

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        limit = self._limit_for(scope.get("path", ""))
        for name, value in scope.get("headers", []):
            if name == b"content-length":
                try:
                    declared = int(value)
                except ValueError:
                    declared = limit + 1
                if declared > limit:
                    await self._reject(send, limit)
                    return

        received = 0
        response_started = False
        rejected = False

        async def limited_receive() -> Message:
            nonlocal received, rejected
            if rejected:
                return {"type": "http.disconnect"}
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > limit:
                    rejected = True
                    if not response_started:
                        await self._reject(send, limit)
                    return {"type": "http.disconnect"}
            return message

        async def guarded_send(message: Message) -> None:
            nonlocal response_started
            if rejected:
                return  # the 413 was already sent
            if message["type"] == "http.response.start":
                response_started = True
            await send(message)

        await self.app(scope, limited_receive, guarded_send)
