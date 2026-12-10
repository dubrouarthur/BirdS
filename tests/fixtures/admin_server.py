"""A hosted Bird with the owner's console against a Supabase in memory, for tests/e2e/admin.spec.js (loopback only).

  .venv/bin/python tests/fixtures/admin_server.py --port 9481

Accounts are OFF (BIRD_ACCOUNTS=0, as in production today): the console opens with the admin code
``e2e-owner-console-code``. The fake (tests/fake_supabase.py) holds a few people, requests, a key and a webinar
sign-up. Test-only route: POST /__test/reset puts the data back.
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from birds.web.server import create_app  # noqa: E402
from birds.web.settings import Settings  # noqa: E402
from tests.fake_supabase import PUBLISHABLE, SECRET, URL, FakeSupabase  # noqa: E402

CODE = "e2e-owner-console-code"


def seed(fake: FakeSupabase) -> None:
    people = [
        ("camille.martin@example.org", "2026-11-28T09:00:00+00:00"),
        ("dominique@exemple.fr", "2026-11-30T10:00:00+00:00"),
        ("eve.lefebvre@entreprise-avec-un-nom-long.example", "2026-12-01T11:00:00+00:00"),
        ("farid@example.org", "2026-12-02T08:30:00+00:00"),
    ]
    ids = [fake.add_user(e, at) for e, at in people]
    fake.profiles[ids[0]] = {"tier": "pro", "created_at": people[0][1], "display_name": None}
    fake.usage[(ids[0], "2026-12-02")] = [12, 2]
    fake.usage[(ids[1], "2026-12-01")] = [3, 0]
    fake.grant("camille.martin@example.org")
    fake.requests[ids[1]] = "J'aimerais tester Bird local sur mon portable pour mes notes de terrain."
    fake.request_at[ids[1]] = "2026-12-01T15:00:00+00:00"
    fake.api_requests[ids[2]] = {"use_case": "Résumer nos appels d'offres chaque matin.", "lang": "fr",
                                 "created_at": "2026-12-02T07:00:00+00:00"}  # fmt: skip
    fake.api_beta["camille.martin@example.org"] = True
    fake.api_keys["11111111-2222-4333-8444-555555555555"] = {
        "owner": ids[0], "prefix": "bird_live_7Hq2", "label": "Intranet", "mode": "live", "revoked_at": None,
        "created_at": "2026-12-01T09:00:00+00:00", "last_used_on": "2026-12-02", "expires_at": None}  # fmt: skip
    fake.webinar += [
        {"webinar": "lancement", "email": "ana@ville.example", "name": "Ana Moreau", "organisation": "Ville de Lyon",
         "lang": "fr", "consent_at": "2026-12-01T08:00:00+00:00", "created_at": "2026-12-01T08:00:00+00:00"},
        {"webinar": "lancement", "email": "ben@lab.example", "name": "Ben Carter", "organisation": None,
         "lang": "en", "consent_at": "2026-12-02T09:00:00+00:00", "created_at": "2026-12-02T09:00:00+00:00"},
    ]  # fmt: skip


def main() -> None:
    import uvicorn

    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=9481)
    args = ap.parse_args()
    s = Settings(demo_delay=0.0, rate_limit=0, signing="configured", signing_secret=b"e2e-admin-key-" * 3,
                 supabase_url=URL, supabase_secret_key=SECRET, supabase_publishable_key=PUBLISHABLE,
                 accounts=False, admin_code=CODE)  # fmt: skip
    # « Réglages sécurisés »: a throwaway data key for the spec (tests/e2e/admin_vault.spec.js), never a real one
    os.environ.setdefault("BIRD_DATA_KEY", "k1:" + "A" * 43)
    for name in ("BIRD_GITHUB_CLIENT_ID", "BIRD_GITHUB_CLIENT_SECRET"):
        os.environ.pop(name, None)
    app = create_app(s)
    from birds.web import vault

    box = {"fake": FakeSupabase(fixed_code="123456")}
    seed(box["fake"])
    app.state.accounts.auth._client = box["fake"].client()
    app.state.admin.windows["ip"].n = 1000  # every browser of the spec comes from 127.0.0.1
    app.state.admin.fails_max = 1000
    for w in app.state.admin.vault_limits:
        w.n = 1000

    async def reset(body: dict) -> dict:
        box["fake"] = FakeSupabase(fixed_code="123456")
        seed(box["fake"])
        app.state.accounts.auth._client = box["fake"].client()
        vault.STEP_UP_S = 300.0
        return {"ok": True}

    async def step_up(body: dict) -> dict:
        """The step-up window of the sealed settings' writes, shortened so the spec sees the code asked again."""
        vault.STEP_UP_S = float(body.get("s", 300.0))
        return {"ok": True}

    app.add_api_route("/__test/reset", reset, methods=["POST"])
    app.add_api_route("/__test/step_up", step_up, methods=["POST"])
    uvicorn.run(app, host="127.0.0.1", port=args.port, log_level="warning")


if __name__ == "__main__":
    main()
