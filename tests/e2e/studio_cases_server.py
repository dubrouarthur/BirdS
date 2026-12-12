"""A local Bird (demo) with a signed-in person, for the « Cas d'usage » end to end (tests/e2e/studio_cases.spec.js,
docs/STUDIO_WORKFLOWS.md § 9-15): the use cases kept « in the account » and the trial versions shareable.

    .venv/bin/python tests/e2e/studio_cases_server.py 9498

The person is a fixed test identity (never a real account); the agents, the use cases and the trial links live in
memory (the SQL functions' behaviour: birds/web/studio/store.py, cases_store.py, poc_store.py); the sealing key is a
throwaway one. Everything else is the real app: the routes, the allowlist of the snapshot, the public page /p/<id>
and its strict CSP, the chat path of the visitor's turns (the demo model). A request with the header
``X-Test-Visitor: 1`` is a visitor without an account (the public page is tried as such).
"""

import base64
import os
import sys
from pathlib import Path

import uvicorn

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
os.environ.setdefault("BIRD_RATE_LIMIT", "0")
os.environ["BIRD_STUDIO_POC_SHARE"] = "1"
os.environ["BIRD_STUDIO_CASES"] = "1"
os.environ.setdefault("BIRD_DATA_KEY", "k1:" + base64.urlsafe_b64encode(b"\x07" * 32).decode().rstrip("="))

from birds.web.server import create_app  # noqa: E402
from birds.web.settings import Settings  # noqa: E402
from birds.web.studio import cases_store, identity  # noqa: E402
from birds.web.studio import poc_store as pstore  # noqa: E402
from birds.web.studio import store as store_mod  # noqa: E402

UID = "0b9f7f2e-3a1c-4c55-9f0e-2d7c8a1b9e10"
ME = identity.Identity(UID, "e2e@example.org", "free")


def main() -> None:
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 9498
    agents = store_mod.MemoryStore()
    cases = cases_store.MemoryCases()
    links = pstore.MemoryPocLinks()
    store_mod.from_settings = lambda s: agents
    cases_store.from_settings = lambda s: cases
    pstore.from_settings = lambda s: links
    identity.current = lambda request: identity.ANONYMOUS if request.headers.get("x-test-visitor") else ME
    app = create_app(Settings(demo_delay=0.0, rate_limit=0, signing_secret=b"e" * 48, signing="configured"))
    uvicorn.run(app, host="127.0.0.1", port=port, log_level="warning")


if __name__ == "__main__":
    main()
