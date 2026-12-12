"""HTTP guards and response headers that never read or buffer the body."""

from collections.abc import Callable

from starlette.datastructures import MutableHeaders
from starlette.requests import Request
from starlette.responses import Response
from starlette.types import ASGIApp, Message, Receive, Scope, Send


class HTTPHeaders:
    """Intercept the start frame only. Leave request bodies, disconnects and SSE chunks to the endpoint."""

    def __init__(
        self, app: ASGIApp, *,
        update: Callable[[Request, int, MutableHeaders], None] | None = None,
        guard: Callable[[Request], Response | None] | None = None,
        prefix: str = "",
    ) -> None:
        self.app, self.update, self.guard, self.prefix = app, update, guard, prefix

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or not scope["path"].startswith(self.prefix):
            await self.app(scope, receive, send)
            return
        request = Request(scope)
        early = self.guard(request) if self.guard else None
        update = self.update

        async def send_with_headers(message: Message) -> None:
            if message["type"] == "http.response.start" and update:
                # Never mutate a route's reusable response or merge multiple Set-Cookie headers.
                message = {**message, "headers": list(message.get("headers", ()))}
                update(request, message["status"], MutableHeaders(raw=message["headers"]))
            await send(message)

        target = early if early is not None else self.app
        await target(scope, receive, send_with_headers if update else send)
