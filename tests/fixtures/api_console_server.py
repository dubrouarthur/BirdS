"""The « Bird API » console end to end (tests/e2e/api_console.spec.js), loopback only.

  .venv/bin/python tests/fixtures/api_console_server.py --port 9487

The real app (create_app) with free accounts against tests/fake_supabase.py (the code is always 123456) and the API
on, its stores in memory (keys, wallet, call log). Test-only routes:
  POST /__test/setup {"email", "state": "none"|"requested"|"enabled", "credits": 0, "seed": true}
    puts the signed-up address in that beta state, grants credits, and with « seed » adds two keys (one with a daily
    cap) and 30 days of calls (metadata only, like the real log) with their ledger lines;
  POST /__test/reset  forgets everything.
"""

from __future__ import annotations

import argparse
import json
import random
import sys
import time
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from birds.web import accounts  # noqa: E402
from birds.web.api_calls import Call, MemoryCallLog  # noqa: E402
from birds.web.api_keys import KeyChecker, MemoryKeyStore, key_hash, new_key, prefix_of  # noqa: E402
from birds.web.backends import usage_event  # noqa: E402
from birds.web.server import create_app  # noqa: E402
from birds.web.settings import Settings  # noqa: E402
from birds.web.studio.chat_store import MemoryStore as MemoryConnectors  # noqa: E402
from birds.web.studio.store import MemoryStore as MemoryStudio  # noqa: E402
from birds.web.wallet import MemoryWallet  # noqa: E402
from tests.fake_supabase import PUBLISHABLE, SECRET, URL, FakeSupabase  # noqa: E402

PEPPER = "e2e-api-console-pepper"


class Model:
    """Answers each « Tester » sample with its real shape (a chat answer, an extraction, an answer with a quote)."""

    kind, model, tools, images = "completions", "scripted", ["read_file"], True

    def run(self, request, ctx) -> None:
        task = (request.api or {}).get("task")
        docs = [{"name": "facture-exemple.txt", "kind": "text", "pages_total": 1, "pages_read": [1], "pages_ocr": [],
                 "pages_unread": [], "coverage": "complete"}]  # fmt: skip
        pages = {"facture-exemple.txt": {1: "FACTURE N° F-2026-0142 ... Total TTC : 144,00 € Échéance : 2 janvier 2027"}}
        extra = {}
        if task == "extract":
            content = json.dumps({"data": {"numero": "F-2026-0142", "date": "2026-12-02", "total_ttc": 144.0},
                                  "citations": {"/numero": [{"file": "facture-exemple.txt", "page": 1,
                                                             "quote": "FACTURE N° F-2026-0142"}],
                                                "/total_ttc": [{"file": "facture-exemple.txt", "page": 1,
                                                                "quote": "Total TTC : 144,00 €"}]}})  # fmt: skip
            extra = {"documents": docs, "api_pages": pages}
        elif task == "ask":
            content = json.dumps({"answer": "Le paiement est dû le 2 janvier 2027.", "found": True,
                                  "citations": [{"n": 1, "file": "facture-exemple.txt", "page": 1,
                                                 "quote": "Échéance : 2 janvier 2027"}]})  # fmt: skip
            extra = {"documents": docs, "api_pages": pages}
        else:
            content = "Bird est un petit modèle conçu en France, léger et installable où vous voulez."
        ctx.emit({"type": "answer", "content": content, "sources": [], "widgets": [], "files": [], "images": [],
                  "stop_reason": "answer", "reflexion": {"level": "colibri"}, **extra})  # fmt: skip
        ctx.emit(usage_event(model=self.model, thinking=False, prompt_tokens=420, completion_tokens=60))


def main() -> None:
    import uvicorn

    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=9487)
    args = ap.parse_args()
    s = Settings(demo_delay=0.0, rate_limit=0, signing="configured", signing_secret=b"e2e-api-console-key" * 3,
                 supabase_url=URL, supabase_secret_key=SECRET, supabase_publishable_key=PUBLISHABLE,
                 user_daily_messages=100, user_daily_agent=10, api_enabled=True, api_key_pepper=PEPPER)  # fmt: skip
    fake = FakeSupabase(fixed_code="123456")
    # Startup itself can read the deployment's image preferences via the auth client.
    # Bind the in-memory service before create_app, not after its first RPC.
    with patch.object(accounts, "from_settings", return_value=accounts.from_settings(s, client=fake.client())):
        app = create_app(s, server_backend=Model())
    for window in [*app.state.accounts.windows.values(), *app.state.sso.windows.values()]:
        window.n = 1000
    app.state.quota_shared = None
    api = app.state.api
    api.minute_store = None

    def fresh() -> None:
        # A signed-in session also loads its Studio library and the connectors
        # in Settings. Neither should try to contact the placeholder Supabase.
        app.state.studio.store = MemoryStudio()
        app.state.connectors.store = MemoryConnectors()
        api.key_store = MemoryKeyStore()
        api.wallet = MemoryWallet()
        api.calls = MemoryCallLog()
        api.checker = KeyChecker(api.key_store, PEPPER)

    fresh()

    async def reset(body: dict) -> dict:
        fresh()
        return {"ok": True}

    async def setup(body: dict) -> dict:
        uid = fake.user_id(str(body.get("email") or "").lower())
        if uid is None:
            return {"ok": False, "why": "sign up first"}
        st = body.get("state") or "enabled"
        if st in ("requested", "enabled"):
            api.key_store.request_access(uid, "Lire nos factures fournisseurs", "fr")
        if st == "enabled":
            api.key_store.beta.add(uid)
            if body.get("credits"):
                api.wallet.grant(uid, int(body["credits"]), "crédits bêta pilote")
        if body.get("seed") and st == "enabled":
            seed(uid)
        return {"ok": True, "uid": uid}

    def seed(uid: str) -> None:
        rnd = random.Random(7)
        keys = []
        for label, cap in (("serveur de facturation", 400), ("tests d'intégration", None)):
            key = new_key("live")
            got = api.key_store.issue(uid, key_hash(PEPPER, key), prefix_of(key), label, "live", None)
            api.key_store.keys[got["id"]]["daily_cap"] = cap
            api.key_store.keys[got["id"]]["last_used_on"] = time.strftime("%Y-%m-%d")
            keys.append((got["id"], prefix_of(key)))
        now = time.time()
        routes = ["documents.extract"] * 5 + ["documents.ask"] * 3 + ["chat.completions"] * 3 + ["documents.ocr"]
        n = 0
        for day in range(29, -1, -1):
            for _ in range(rnd.choice((0, 1, 2, 3, 4, 6)) if day else 3):
                n += 1
                route = rnd.choice(routes)
                status = rnd.choice([200] * 14 + [402, 422, 429, 503])
                kid, prefix = keys[0] if rnd.random() < 0.7 else keys[1]
                credits = 0 if status >= 400 and status != 422 else rnd.randint(2, 14)
                at = now - day * 86400 - rnd.randint(0, 6 * 3600)
                api.calls.rows.append({"id": n, "owner": uid, "at_s": at, **{k: v for k, v in Call(
                    owner=uid, ref=f"req_seed{n:04d}", route=route, status=status, credits=credits,
                    ms=rnd.randint(600, 9000), level=rnd.choice(["colibri", "hirondelle", "faucon"]), key_id=kid,
                    key_prefix=prefix, pages=rnd.randint(1, 12) if route.startswith("documents") else 0,
                    ocr_pages=rnd.randint(0, 2) if route == "documents.ocr" else 0).args().items() if k != "uid"}})  # fmt: skip
                if credits and day < 3:  # the latest calls also in the ledger: hold, then settle at the real cost
                    api.wallet.hold(uid, credits + 6, f"req_seed{n:04d}", prefix, kid, None)
                    api.wallet.settle(uid, f"req_seed{n:04d}", credits)
        api.calls._ids = iter(range(n + 1, 10**6))

    app.add_api_route("/__test/reset", reset, methods=["POST"])
    app.add_api_route("/__test/setup", setup, methods=["POST"])
    uvicorn.run(app, host="127.0.0.1", port=args.port, log_level="warning")


if __name__ == "__main__":
    main()
