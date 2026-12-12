"""One-off release check. Run as a separate process with the server environment and --live.
Uses a disposable Supabase user, a private Railway machine and two real generations of code.
No public route or change to the deployed admin list. Never execute model output on the build host.
"""
import json
import secrets
import sys
import time
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def report(**data):
    print("bird-smoke", json.dumps(data), flush=True)


def exercise(app, token, cookie):
    from fastapi.testclient import TestClient

    from birds.web import accounts, atelier_turn, codegit_web

    results = []
    original = atelier_turn.drive

    def trace(**kw):
        result = original(**kw)
        if result is None:
            report(engine="not_started")
        else:
            run, changes = result
            report(engine=run.report.get("engine_failure") or "ok", commits=len(changes),
                   steps=len(run.steps), usage=bool(run.usage))
        results.append(result)
        return result

    # Only the test process runs this client. No customer data or project input.
    with patch.object(atelier_turn, "drive", trace), TestClient(app, base_url="https://www.askbird.io") as client:
        client.cookies.set(accounts.COOKIE, cookie)
        head = None
        for n, value in enumerate(("bleu", "vert"), 1):
            task = ("Crée un mini site web dans le dépôt joint : index.html avec un titre h1 « bleu » et un "
                    "fichier couleur.txt contenant exactement bleu. Vérifie les deux avec une commande." if n == 1 else
                    "Modifie le site web du dépôt joint : remplace bleu par vert dans index.html et couleur.txt. "
                    "Vérifie les deux fichiers avec une commande.")
            response = client.post("/api/chat", headers={"Origin": "https://www.askbird.io", "X-Bird-Mode": "server"},
                                   json={"messages": [{"role": "user", "content": task}], "lang": "fr",
                                         "repo": {"id": token, "head": head}, "runner_ask": False})
            events = [json.loads(line[6:]) for line in response.text.splitlines() if line.startswith("data: ")]
            repo = codegit_web.STORE.open(token)
            changed = bool(repo.ref() and repo.ref() != head)
            files = repo.files_at() if repo.ref() else {}
            ok = (files.get("couleur.txt", b"").strip() == value.encode()
                  and value.encode() in files.get("index.html", b"").lower())
            kinds = {e["type"] for e in events}
            report(turn=n, http=response.status_code, changed=changed, files_ok=ok, answer="answer" in kinds,
                   complete="done" in kinds, error="error" in kinds)
            if not (len(results) == n and results[-1] and not results[-1][0].report.get("engine_failure")
                    and ok and changed and {"answer", "done"} <= kinds and "error" not in kinds):
                return False
            head = repo.ref()
        return True


def main():
    from birds import workshop
    from birds.engine import session
    from birds.web import codegit_web
    from birds.web.entry import create_app_from_env

    app = create_app_from_env()
    s = app.state.settings
    acc = app.state.accounts
    auth = acc.auth
    manager = workshop.build(s)
    if not (manager and acc.enabled and app.state.engine["store"] and app.state.engine_relay()):
        report(configured=False)
        return False
    email = "bird-smoke-" + secrets.token_hex(14) + "@example.invalid"
    login = {"email": email, "password": secrets.token_urlsafe(36)}
    created = auth._call("POST", "/auth/v1/admin/users", body={**login, "email_confirm": True}, admin=True)
    report(create=created.status_code)
    if created.status_code not in (200, 201) or created.json().get("email") != email:
        return False
    uid = created.json()["id"]
    owner = "user:" + uid
    token = None
    try:
        signed = auth._call("POST", "/auth/v1/token?grant_type=password", body=login)
        report(login=signed.status_code)
        if signed.status_code != 200 or signed.json()["user"]["id"] != uid:
            return False
        member, cookie = acc.sign_in(signed.json(), time.time())
        if member.id != uid or member.email != email:
            return False
        s.admin_emails = (email,)  # isolated process only, no admin permission in the deployed service
        token, _ = codegit_web.STORE.new("Atelier smoke", {"kind": "bird"}, owner=owner)
        passed = exercise(app, token, cookie)
    finally:
        try:
            machines = manager.destroy_account(owner)
            if token:
                codegit_web.STORE.drop(token)
            app.state.engine["store"].wipe_owner(session.owner_key(s.signing_secret, uid))
            report(retired=machines)
        finally:
            deleted = auth.delete_user(uid)
            report(deleted=deleted)
    return passed and deleted


if __name__ == "__main__":
    if sys.argv[1:] != ["--live"]:
        raise SystemExit("Pass --live to run against the configured deployment.")
    try:
        success = main()
    except Exception as exc:
        report(failure=type(exc).__name__)
        success = False
    report(passed=success)
    raise SystemExit(0 if success else 1)
