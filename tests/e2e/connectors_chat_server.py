"""A local Bird (demo) for the chat's MCP connectors (tests/e2e/connectors_chat.spec.js, docs/MCP.md).

    .venv/bin/python tests/e2e/connectors_chat_server.py 9498

The fixture catalogue of tests/fixtures/connectors_fixture.py: « Carnet » (open) and « Coffre » (bearer token) served
in memory by fake_mcp.py, « Agenda » by fake_oauth_mcp.py (the MCP authorization spec: resource metadata, dynamic
registration, PKCE). The MCP client, the OAuth client, the egress checks, the sealing and the page are the real ones;
only the socket is replaced, and the fixture's names resolve to a public test address.

The browser's own leg of OAuth (the service's « Autoriser » page) cannot reach agenda.example.com: the same fake
authorization server is also mounted here at /__agenda, and the spec routes the browser's requests for
https://agenda.example.com/* to it (Playwright's page.route). Test-only: nothing of this is in the product.
"""

import os
import sys
from pathlib import Path

import httpx
import uvicorn

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests" / "fixtures"))
os.environ.setdefault("BIRD_RATE_LIMIT", "0")
os.environ.setdefault("BIRD_CONNECTS_PER_MIN", "600")
os.environ.setdefault("BIRD_STUDIO_CONNECTS_PER_MIN", "600")

import connectors_fixture as fx  # noqa: E402
from fake_oauth_mcp import FakeOAuthMcp  # noqa: E402

from birds.harness import guard  # noqa: E402
from birds.web.server import create_app  # noqa: E402
from birds.web.settings import Settings  # noqa: E402
from birds.web.studio import connectors, mcp, oauth  # noqa: E402


def main() -> None:
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 9498
    checked = connectors.validate(fx.CATALOGUE)
    connectors.catalogue = lambda: checked
    real = guard.resolve
    guard.resolve = lambda host: [fx.PUBLIC_IP] if host.endswith(".example.com") else real(host)
    fakes = fx.servers()
    agenda = FakeOAuthMcp()

    def route(request: httpx.Request) -> httpx.Response:
        host = request.headers.get("host", "").split(":")[0]
        if host == "agenda.example.com":
            return agenda.handle_request(request)
        fake = fakes.get(host)
        if fake is None:
            return httpx.Response(404)
        status, headers, body = fake.handle(request.method, request.url.path, dict(request.headers), request.content)
        return httpx.Response(status, headers=headers, content=body)

    transport = httpx.MockTransport(route)
    mcp.HTTP_FACTORY = lambda: httpx.Client(transport=transport)
    oauth.HTTP_FACTORY = lambda: httpx.Client(transport=transport)
    app = create_app(Settings(demo_delay=0.0, rate_limit=0))
    app.mount("/__agenda", agenda.asgi())
    uvicorn.run(app, host="127.0.0.1", port=port, log_level="warning")


if __name__ == "__main__":
    main()
