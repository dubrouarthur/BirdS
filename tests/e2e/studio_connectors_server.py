"""A local Bird (demo) for the connector library (tests/e2e/studio_connectors.spec.js, docs/STUDIO.md).

    .venv/bin/python tests/e2e/studio_connectors_server.py 9499            # a fixture catalogue, nothing fetched
    BIRD_PIN_DNS=0 .venv/bin/python tests/e2e/studio_connectors_server.py 9499 --live

Default: the **fixture catalogue** of tests/fixtures/connectors_fixture.py, three connectors served in memory by
fake_mcp.py (« Carnet », open; « Coffre », which asks for a bearer token; « Agenda », OAuth only, so « bientôt »).
The MCP client, the egress checks, the sealing and the page are the real ones; only the socket is replaced.

``--live``: the **real catalogue** against the real servers, for a reviewer's look. Behind a filtering egress proxy
with no local DNS set BIRD_PIN_DNS=0 (the proxy then resolves the names, as in scripts/studio_connectors_check.py);
otherwise the product's own rules apply unchanged.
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
os.environ.setdefault("BIRD_STUDIO_CONNECTS_PER_MIN", "600")

import connectors_fixture as fx  # noqa: E402

from birds.harness import guard  # noqa: E402
from birds.web.server import create_app  # noqa: E402
from birds.web.settings import Settings  # noqa: E402
from birds.web.studio import connectors, mcp  # noqa: E402


def fixture() -> None:
    """The fixture catalogue, its servers in memory, their names resolved to a public test address."""
    checked = connectors.validate(fx.CATALOGUE)
    connectors.catalogue = lambda: checked
    real = guard.resolve
    guard.resolve = lambda host: [fx.PUBLIC_IP] if host.endswith(".example.com") else real(host)
    route = fx.transport(fx.servers(sse=True))
    mcp.HTTP_FACTORY = lambda: httpx.Client(transport=route)


def main() -> None:
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 9499
    live = "--live" in sys.argv
    pin = os.environ.get("BIRD_PIN_DNS", "1") not in ("0", "false", "")
    if not live:
        fixture()
    elif not pin:  # a proxy resolves the names: the address check gets a public placeholder, never used to connect
        guard.resolve = lambda host: ["1.1.1.1"]
        mcp.HTTP_FACTORY = lambda: httpx.Client(trust_env=True, follow_redirects=False)
    app = create_app(Settings(demo_delay=0.0, rate_limit=0))
    if live and not pin:
        app.state.studio.policy = mcp.Policy(pin_dns=False)
    uvicorn.run(app, host="127.0.0.1", port=port, log_level="warning")


if __name__ == "__main__":
    main()
