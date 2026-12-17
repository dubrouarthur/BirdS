"""« Publier » on a local Bird with a FAKE Vercel (docs/PUBLISH.md § Essayer en local): the real app and its real
pages, a signed-in test person, and tests/publish_fakes.py in place of api.vercel.com and *.vercel.app. Nothing
leaves the machine. For screenshots and the end-to-end browser test (tests/test_publish_e2e.py); never a proof of
the real service's behaviour.

    python scripts/publish_demo.py --port 9591 [--signed-out] [--dormant] [--github] [--data]

The page that would be Vercel's consent screen is served here at /__fake/vercel/install (the real one is on
vercel.com; « Connecter Vercel » is sent here instead). GET /__fake/seed makes a small app and returns its project id
(``?data=1``: with a data plan, ``bird.data.json``). ``--data`` adds a FAKE Supabase (« Garder les données »): its
consent screen is /__fake/supabase/authorize, /__fake/supabase prepares what the person has there.
"""

from __future__ import annotations

import argparse
import dataclasses
import os
import sys
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi import Request  # noqa: E402 - after the path above (a route's annotation must resolve)

APP = {
    "index.html": """<!doctype html>
<html lang="fr"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Invités de la fête</title><link rel="stylesheet" href="style.css"></head>
<body><main><header><h1>Fête du 20 décembre</h1><p id="count"></p></header>
<ul id="list"></ul><form id="add"><input name="name" placeholder="Ajouter un invité" aria-label="Nom de l'invité" required>
<button>Ajouter</button></form></main><script src="app.js"></script></body></html>
""",
    "style.css": """body{margin:0;font:15px/1.45 system-ui,sans-serif;color:#1f2430;background:#fff}
main{max-width:34rem;margin:0 auto;padding:24px}header{display:flex;justify-content:space-between;align-items:baseline}
h1{font-size:20px;margin:0}ul{list-style:none;margin:16px 0;padding:0}li{padding:10px 0;border-top:1px solid #eceef2}
form{display:flex;gap:8px}input{flex:1;padding:8px 12px;border:1px solid #d4d7de;border-radius:9px}
button{padding:8px 14px;border:0;border-radius:9px;background:#3b4cca;color:#fff;font-weight:600}
""",
    "app.js": """window.App = { guests: ["Camille Morel", "Théo Durand", "Léa Bernard", "Nora Roussel"] };
const list = document.getElementById("list"), count = document.getElementById("count");
function draw() { list.replaceChildren(...App.guests.map((g) => Object.assign(document.createElement("li"), { textContent: g })));
  count.textContent = App.guests.length + " invités"; }
document.getElementById("add").addEventListener("submit", (e) => { e.preventDefault();
  App.guests.push(new FormData(e.target).get("name")); e.target.reset(); draw(); });
draw();
""",
}
# the data plan of the demo app (publish_data.py): a guest list everyone reads, private notes
PLAN = """{"version": 1, "tables": [
  {"name": "guests", "access": "public-read",
   "columns": [{"name": "name", "type": "text", "required": true}, {"name": "plus_one", "type": "boolean"}]},
  {"name": "notes", "access": "owner-only", "columns": [{"name": "body", "type": "text"}]}]}
"""
PERSON = SimpleNamespace(id="00000000-0000-4000-8000-0000000000aa", email="ines@example.invalid", tier="free")


def build(args):
    import httpx
    from fastapi.responses import HTMLResponse, JSONResponse

    from birds.harness import guard
    from birds.web import codegit_web
    from birds.web.server import create_app
    from birds.web.settings import Settings
    from birds.web.studio import chat_store
    from tests import publish_fakes as fk

    if not args.dormant:
        os.environ["BIRD_VERCEL_CLIENT_ID"] = fk.CLIENT_ID
        os.environ["BIRD_VERCEL_CLIENT_SECRET"] = fk.CLIENT_SECRET
        os.environ["BIRD_VERCEL_INTEGRATION_SLUG"] = "bird-demo"
    if args.data and not args.dormant:
        os.environ["BIRD_SUPABASE_OAUTH_CLIENT_ID"] = fk.SB_CLIENT_ID
        os.environ["BIRD_SUPABASE_OAUTH_CLIENT_SECRET"] = fk.SB_CLIENT_SECRET
    if args.github:
        os.environ.setdefault("BIRD_GITHUB_CLIENT_ID", "Iv1.0000000000000000")
        os.environ.setdefault("BIRD_GITHUB_CLIENT_SECRET", "demo")
    os.environ.setdefault("BIRD_RATE_LIMIT", "0")
    guard.resolve = lambda host: ["76.76.21.21"]  # no DNS: every name « resolves » to a public address, then the fake
    from urllib.parse import quote

    from birds.web import publish_vercel

    # the consent screen is this server's own page (the real one is https://vercel.com/integrations/<slug>/new)
    publish_vercel.install_url = lambda cfg, state: "/__fake/vercel/install?state=" + quote(state)
    from birds.web import publish_supabase

    # the same for Supabase: its consent screen is this server's own page (the real one is on api.supabase.com)
    real_authorize = publish_supabase.authorize_url
    publish_supabase.authorize_url = lambda *a: "/__fake/supabase/authorize?" + real_authorize(*a).split("?", 1)[1]
    publish_supabase._pause = lambda s: __import__("time").sleep(0.4)  # a new project « starts » in a moment here
    settings = dataclasses.replace(Settings.from_env(), pin_dns=False)
    settings.base_url = None
    app = create_app(settings)
    fake = fk.FakeVercel()
    fake.polls_before_ready = 2
    app.state.publish_fake = fake
    supabase = fk.FakeSupabase()
    supabase.ready_after = 2

    def serve(request):
        return (supabase if request.url.host == fk.SB_HOST else fake)(request)

    app.state.publish_http = lambda: httpx.Client(transport=httpx.MockTransport(serve))
    # a fake GitHub (its MCP server) too: the route through the person's repository (/__fake/link)
    from birds.web import codegit_account
    from birds.web import codegit_github as gh
    from birds.web.studio import mcp

    github = fk.FakeGithub()
    fake.github = github
    codegit_web._policy = lambda: mcp.Policy(pin_dns=False)
    real_init = gh.Github.__init__

    def fake_init(self, token, *, policy=None, http=None, lang="fr"):
        real_init(self, token, policy=policy, http=http or httpx.Client(transport=httpx.MockTransport(github)), lang=lang)

    gh.Github.__init__ = fake_init
    app.state.connectors.store = chat_store.MemoryStore()
    signed = {"on": not args.signed_out}
    app.state.account_of = lambda request: PERSON if signed["on"] else None

    @app.get("/__fake/seed")
    def seed(request: Request, name: str = "Invités de la fête", key: str = "", data: int = 0):
        store = codegit_web.STORE
        token, repo = store.new(name, {"kind": "canvas"}, owner=codegit_web.WHO(request))
        files = dict(APP)
        if data:
            files["bird.data.json"] = PLAN
        if key:
            files["config.js"] = 'const key = "sk_live_' + "a" * 24 + '";\n'
        with store.lock(token):
            head, _ = repo.commit({p: t.encode() for p, t in files.items()}, "Première version de la liste d'invités",
                               author=("Bird", "bird@askbird.io"))
        return JSONResponse({"project": token, "head": head, "name": name, "files": files})

    @app.get("/__fake/reset")
    def reset():
        """A clean slate between two walks: nobody connected, nothing published on the fake."""
        with app.state.connectors.store._lock:
            app.state.connectors.store.data.clear()
        fake.__init__()
        fake.polls_before_ready = 2
        github.__init__()
        fake.github = github
        supabase.__init__()
        supabase.ready_after = 2
        signed["on"] = not args.signed_out
        return JSONResponse({"ok": True})

    @app.get("/__fake/supabase")
    def supabase_state(project: str = "", foreign: str = "", fail: str = "-", empty: int = 0):
        """What the person has at the fake Supabase: ``project=Name`` adds one (ACTIVE_HEALTHY), ``foreign=t`` a table
        of theirs (not Bird's) in the first project, ``empty=1`` none at all, ``fail=sql:guests,...`` failures.
        Answers the projects and their tables."""
        if empty:
            supabase.projects.clear()
        if project:
            supabase.add_project(project)
        if foreign and supabase.projects:
            supabase.foreign_table(next(iter(supabase.projects)), foreign)
        if fail != "-":
            supabase.fail = {w for w in fail.split(",") if w}
        return JSONResponse({"projects": {ref: {"name": p["name"], "status": p["status"], "tables": sorted(p["tables"])}
                                          for ref, p in supabase.projects.items()},
                             "sql": len(supabase.sql), "created": sum(1 for c in supabase.calls if c == ("POST", "/v1/projects"))})

    @app.get("/__fake/supabase/authorize")
    def supabase_authorize(request: Request):
        from urllib.parse import parse_qs, urlencode

        q = parse_qs(request.url.query)
        if os.environ.get("PUBLISH_DEMO_DECLINE"):
            to = {"error": "access_denied", "state": q.get("state", [""])[0]}
        else:
            to = {"code": supabase.authorize(q), "state": q["state"][0]}
        href = "/api/publish/supabase/oauth/callback?" + urlencode(to)
        return HTMLResponse(f'<!doctype html><meta charset="utf-8"><title>Faux Supabase</title>'
                            f'<p>Faux écran d\'accord Supabase (démo locale).</p><a id="allow" href="{href}">Autoriser</a>')

    @app.get("/__fake/commit")
    def commit(project: str, text: str = "<p>Plat préféré</p>"):
        store = codegit_web.STORE
        repo = store.open(project)
        with store.lock(project):
            files = dict(repo.files_at())
            files["index.html"] = files["index.html"] + text.encode()
            head, _ = repo.commit(files, "Ajoute le plat préféré", author=("Bird", "bird@askbird.io"))
        return JSONResponse({"head": head})

    @app.get("/__fake/link")
    def link(request: Request, project: str, repo: str = "ines/invites", vercel: int = 1):
        """As « Connecter un dépôt » leaves things: a GitHub connection on the account, the project linked to
        ``repo`` whose branch is at the project's head. ``vercel=0``: Vercel's GitHub app cannot read it."""
        me, cfg = codegit_account.current(request)
        codegit_account.save(me, cfg, gh.seal_token(fk.GH_TOKEN, me.owner, cfg.key))
        store = codegit_web.STORE
        r = store.open(project)
        head = r.ref()
        github.seed(repo, "main", r.files_at(head), sha=head)
        with store.lock(project):
            meta = store.meta(project)
            meta["github"] = {"full_name": repo, "branch": "main", "head": head, "sha": head, "at": 1,
                              "url": f"https://github.com/{repo}/tree/main"}
            store.write_meta(project, meta)
        fake.git_access = {repo.lower()} if vercel else set()
        return JSONResponse({"repo": repo, "head": head})

    @app.get("/__fake/github")
    def github_state(repo: str = "ines/invites", outside: int = 0, vercel: int = -1):
        """``outside=1``: someone commits on the branch outside Bird. ``vercel=0|1``: whether Vercel reads the
        repository. Answers what the fakes hold (pushes, deployments from the repository)."""
        if outside:
            github.seed(repo, "main", {"index.html": b"<p>changed on GitHub</p>"})
        if vercel >= 0:
            fake.git_access = {repo.lower()} if vercel else set()
        return JSONResponse({"tip": github.branches.get((repo, "main")), "pushes": len(github.pushes()),
                             "git_deploys": fake.git_deploys, "uploads": sum(1 for c in fake.calls if c[1].endswith("/v2/files"))})

    @app.get("/__fake/sign")
    def sign(on: int = 1):
        signed["on"] = bool(on)
        return JSONResponse({"signed": signed["on"]})

    @app.get("/__fake/fail")
    def fail(what: str = ""):
        fake.fail = {w for w in what.split(",") if w}
        return JSONResponse({"fail": sorted(fake.fail)})

    @app.get("/__fake/vercel/install")
    def install(state: str = ""):
        from urllib.parse import urlencode

        q = {"error": "access_denied"} if os.environ.get("PUBLISH_DEMO_DECLINE") else {"code": fk.CODE, "state": state, "configurationId": fk.INSTALL}
        to = "/api/publish/vercel/oauth/callback?" + urlencode(q)
        return HTMLResponse(f'<!doctype html><meta charset="utf-8"><title>Faux Vercel</title>'
                            f'<p>Faux écran d\'accord (démo locale).</p><a id="allow" href="{to}">Autoriser</a>')

    return app


def main(argv=None) -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--port", type=int, default=9591)
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--signed-out", action="store_true")
    p.add_argument("--dormant", action="store_true", help="without the Vercel settings: nothing must show")
    p.add_argument("--github", action="store_true", help="offer « Connecter GitHub » (a placeholder OAuth app)")
    p.add_argument("--data", action="store_true", help="offer « Garder les données » with a fake Supabase")
    args = p.parse_args(argv)
    import uvicorn

    app = build(args)
    print(f"Bird + fake Vercel  http://{args.host}:{args.port}", flush=True)
    uvicorn.run(app, host=args.host, port=args.port, log_level="warning")


if __name__ == "__main__":
    main()
