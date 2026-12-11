"""Session panel rig: the real web app (recorded backend, no model), a real code project in a throw-away store and,
unless ``--no-runner``, a stand-in runner that only answers ``/healthz`` as Bird Runner v10 does — so the panel can
be looked at and measured on the states it reads (docs/measures/session-panel-2026-12-11.md).

    BIRD_RATE_LIMIT=0 .venv/bin/python -I scripts/session_panel_rig.py --port 9741 --seed /tmp/seed.json
    node scripts/session_panel_shots.cjs http://127.0.0.1:9741/ /tmp/seed.json /tmp/shots

``--seed`` receives the conversation the shots script puts in the browser's storage: a code artefact bound to the
project, an exchange with reads, a background command, a file and a drafted mail. Nothing here touches a real
service; the store is a temporary folder.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

HEALTH = {"ok": True, "version": 10, "network": "isolated", "user": "sandbox", "sessions": "separated", "ready": True,
          "stream": True, "browser": True, "look": True, "background": {"max_s": 7200, "per_session": 3, "join": True}}  # fmt: skip


class _Runner(BaseHTTPRequestHandler):
    def do_GET(self):  # noqa: N802
        body = json.dumps(HEALTH if self.path == "/healthz" else {"ok": False}).encode()
        self.send_response(200 if self.path == "/healthz" else 404)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *a):
        pass


def seed_project(store, *, published: bool) -> tuple[str, str]:
    token, repo = store.new("Mon café", {"kind": "canvas"}, owner="")
    files = {"index.html": b"<!doctype html>\n<title>Mon caf\xc3\xa9</title>\n<h1>Mon caf\xc3\xa9</h1>\n",
             "style.css": b"body { font-family: system-ui; }\n"}  # fmt: skip
    first, _ = repo.commit(files, "Première version du projet")
    for i, (name, lines) in enumerate([("menu.html", 18), ("src/components/navigation/MenuDuJour.js", 42),
                                       ("tests/menu.test.js", 26)]):  # fmt: skip
        files = {**files, name: "".join(f"ligne {n}\n" for n in range(lines)).encode()}
        files["style.css"] = files["style.css"] + f".bloc-{i} {{ margin: {i}rem; }}\n".encode()
        repo.commit(files, ["Ajoute la page Menu", "Menu du jour : composant de navigation",
                            "Tests du menu du jour"][i])  # fmt: skip
    if published:
        meta = store.meta(token)
        meta["github"] = {"full_name": "ada-lovelace/mon-cafe", "branch": "bird/menu-du-jour", "at": int(time.time()) - 5400,
                          "url": "https://github.com/ada-lovelace/mon-cafe/tree/bird/menu-du-jour",
                          "head": repo.log(limit=3)[2].sha}  # fmt: skip
        store.write_meta(token, meta)
    return token, repo.ref()


# the page shown in the canvas preview (wide enough to see what a panel would cover)
PAGE = ("<!doctype html>\n<html lang=\"fr\"><head><meta charset=\"utf-8\"><title>Mon café</title><style>"
        "body{font-family:system-ui;margin:0;background:#f4efe6;color:#2b1d12}header{background:#6b3f1d;color:#fff;"
        "padding:24px 32px}main{padding:32px;display:grid;grid-template-columns:repeat(3,1fr);gap:16px}"
        ".c{background:#fff;border-radius:12px;padding:20px;min-height:120px}</style></head>\n<body><header>"
        "<h1>Mon café</h1><p>Menu du jour</p></header>\n<main><div class=\"c\">Espresso 2 €</div>"
        "<div class=\"c\">Croissant 1,50 €</div><div class=\"c\">Tarte 4 €</div></main></body></html>\n")


def conversation(token: str, head: str, *, lang: str = "fr") -> dict:
    now = int(time.time() * 1000)
    doc = {"kind": "code", "title": "Mon café", "code": {"lang": "html", "entry": "index.html", "text": PAGE,
                                                          "files": [{"name": "index.html", "text": PAGE}]},
           "media": {}}  # fmt: skip
    card = {"type": "terminal", "v": 2, "lang": "sh", "code": "npm run dev", "stdout": "ready on :5173\n",
            "bg": {"id": "b3fa91c2e", "status": "running"}, "step": 4}  # fmt: skip
    read = lambda i, p: {"type": "step", "index": i, "tool": "project_read", "status": "done", "arguments": {"path": p},  # noqa: E731
                         "summary": "", "seconds": 0.2, "info": {"server": "Projet", "project": True}}  # fmt: skip
    return {
        "id": "c-session-rig", "title": "Site du café" if lang == "fr" else "Café website", "created": now - 900_000,
        "updated": now, "attachments": [],
        "canvas": {"active": "a1", "list": {"a1": {
            "aid": "a1", "kind": "code", "cur": 1, "draft": None,
            "project": {"id": token, "head": head, "branch": "main", "name": "Mon café"},
            "versions": [{"n": 1, "at": now - 840_000, "doc": doc, "label": "v1"},
                         {"n": 2, "at": now - 130_000, "doc": doc, "label": "v2"}]}}},
        "turns": [
            {"role": "user", "id": "u1", "content": "Ajoute une page Menu du jour au site du café, avec ses tests."
             if lang == "fr" else "Add a « menu of the day » page to the café's site, with its tests.",
             "attachments": [{"name": "cahier-des-charges-menu.pdf"}, {"name": "carte-hiver-2026.xlsx"}]},
            {"role": "assistant", "id": "t1", "status": "done", "ts": now - 120_000, "started": now - 300_000,
             "text": "", "reasoning": "", "error": None, "confirm": None, "mode": "server", "model": "bird-35b-fast",
             "steps": [read(0, "index.html"), read(1, "src/components/navigation/MenuDuJour.js"), read(2, "style.css"),
                       read(3, "src/components/navigation/MenuDuJour.js"),
                       {"type": "step", "index": 4, "tool": "project_run", "status": "done", "at": now - 95_000,
                        "arguments": {"command": "npm run dev"}, "summary": "", "seconds": 1.0,
                        "info": {"server": "Projet", "project": True, "runner": True, "widget": card}}],
             "bg": {}, "files": [{"name": "rapport-menu.docx", "size": 48211}],
             "answer": {"content": "La page **Menu du jour** est en place, avec ses tests." if lang == "fr"
                        else "The **menu of the day** page is in place, with its tests.",
                        "sources": [], "files": [], "widgets": [], "canvas": {"aid": "a1", "version": 2},
                        "draft_email": {"subject": "Nouvelle page Menu du jour" if lang == "fr" else "New menu page",
                                        "to": ["equipe@moncafe.example"], "body": "Bonjour,\n\nLa page est prête."}},
             "usage": {"type": "usage", "prompt_tokens": 61240, "completion_tokens": 1830, "tool_calls": 4,
                       "tokens_kind": "counted", "seconds": 41.2, "model": "bird", "model_id": "bird-35b-fast",
                       "history": {"turns": 1, "dropped_turns": 0}, "thinking": False, "bytes_fetched": 0,
                       "energy_wh": None, "energy_kind": None}},
        ],
    }  # fmt: skip


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--port", type=int, default=9741)
    p.add_argument("--seed", default="")
    p.add_argument("--no-runner", action="store_true", help="no runner configured: the panel says so")
    p.add_argument("--local", action="store_true", help="the project is not linked to GitHub")
    args = p.parse_args()
    root = Path(tempfile.mkdtemp(prefix="bird-session-rig-"))
    os.environ["BIRD_CODE_DIR"] = str(root / "code")
    os.environ.setdefault("BIRD_MODEL_35B_FAST_CONTEXT", "32768")
    if not args.no_runner:
        fake = HTTPServer(("127.0.0.1", 0), _Runner)
        threading.Thread(target=fake.serve_forever, daemon=True).start()
        os.environ["BIRD_RUNNER_URL"] = f"http://127.0.0.1:{fake.server_address[1]}"
        os.environ["BIRD_RUNNER_TOKEN"] = "rig-token"
    else:
        os.environ.pop("BIRD_RUNNER_URL", None)
    import uvicorn

    from birds.web.server import create_app
    from birds.web.settings import Settings

    s = Settings.from_env()
    s.base_url = None
    app = create_app(s)
    token, head = seed_project(app.state.code_projects, published=not args.local)
    if args.seed:
        Path(args.seed).write_text(json.dumps({lang: conversation(token, head, lang=lang) for lang in ("fr", "en")},
                                              ensure_ascii=False))  # fmt: skip
    uvicorn.run(app, host="127.0.0.1", port=args.port, log_level="warning")


if __name__ == "__main__":
    main()
