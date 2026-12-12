"""Local Bird sign-in, owner console, programme enrolment, quizzes and public award verification.

.venv/bin/python tests/fixtures/academy_program_server.py --port 19590
Use tests/e2e/academy_program.spec.js. No network, accounts or real credentials required.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from uuid import uuid4

import httpx
import uvicorn

sys.path[:0] = [str(Path(__file__).resolve().parents[i]) for i in (2, 1)]

from birds.web.server import create_app  # noqa: E402
from birds.web.settings import Settings  # noqa: E402
from tests.fake_supabase import PUBLISHABLE, SECRET, URL  # noqa: E402
from tests.fixtures.admin_server import CODE  # noqa: E402
from tests.test_academy_progress import AcademyDB  # noqa: E402


class ProgrammeDB(AcademyDB):
    """Only Supabase is replaced. Browser requests, cookies, grades, signatures and QR codes are real."""

    def __init__(self):
        super().__init__()
        self.programs, self.members = {}, {}

    def rpc(self, name, a):
        if name != "bird_academy_programs":
            return super().rpc(name, a)
        op, uid, data = a["p_op"], a["p_uid"], a["p_args"]

        def reply(**fields):
            return httpx.Response(200, json=fields)

        def item(pid):
            p = self.programs[pid]
            return {**p, "enrolled": list(self.members.values()).count(pid), "has_code": bool(p.get("hash"))}

        pid = data.get("id")
        if op == "list":
            offset = data["offset"]
            ids = list(reversed(self.programs))[offset : offset + 20]
            return reply(programs=[item(i) for i in ids], total=len(self.programs))
        if op in ("create", "publish"):
            pid = str(uuid4())
            self.programs[pid] = {**data, "id": pid, "active": True, "self_service": op == "publish",
                                  "created_at": "2026-01-03T10:00:00Z"}
        elif op in ("preview", "public_issue"):
            found = next((k for k, p in self.programs.items()
                          if p["self_service"] and p["active"] and p["hash"] == data["hash"]), None)
            if not found or (op == "public_issue" and pid != found):
                return reply(error="invalid_code")
            return reply(program=item(found))
        elif op == "mine":
            pid = self.members.get(uid)
            if not pid:
                return reply(program=None)
        elif op == "join":
            pid = next((k for k, p in self.programs.items() if p["hash"] == data["hash"] and p["active"]), None)
            if not pid:
                return reply(error="invalid_code")
            if self.members.setdefault(uid, pid) != pid:
                return reply(error="already_enrolled")
        elif pid not in self.programs:
            return reply(error="program_not_found")
        elif op in ("pause", "resume"):
            self.programs[pid]["active"] = op == "resume"
        elif op in ("rotate", "revoke"):
            self.programs[pid]["hash"] = data.get("hash")
        elif op in ("leave", "issue"):
            if self.members.get(uid) != pid:
                return reply(error="not_enrolled")
            if op == "leave":
                del self.members[uid]
                return reply(program=None)
            if not self.programs[pid]["active"]:
                return reply(error="program_inactive")
        else:
            assert op == "verify"
        return reply(program=item(pid))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=19590)
    parser.add_argument("--postgres", action="store_true", help="use a disposable BIRD_TEST_PG with migrations 0027–0029")
    args = parser.parse_args()
    settings = Settings(
        demo_delay=0.0, rate_limit=0, signing="configured", signing_secret=b"e2e-academy-local-key-" * 3,
        supabase_url=URL, supabase_secret_key=SECRET, supabase_publishable_key=PUBLISHABLE, admin_code=CODE,
        sso_providers=("google", "azure"), auth_email=True,
    )
    app = create_app(settings)
    if args.postgres:
        from tests.test_academy_programs import PGDB

        fake = PGDB()
    else:
        fake = ProgrammeDB()
    app.state.accounts.auth._client = fake.client()
    app.state.quota_shared = None

    async def consent(body: dict):
        return {"code": fake.consent(body["email"], body["challenge"], body["provider"])}

    app.add_api_route("/__test/consent", consent, methods=["POST"])
    uvicorn.run(app, host="127.0.0.1", port=args.port, log_level="warning")


if __name__ == "__main__":
    main()
