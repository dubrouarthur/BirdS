"""Serve the chat with a signed-in demo account whose project space is full, to see « Espace de projets plein » in the
real page (a scripted stand-in for the model, no network): a new code request is checked before Bird codes
(birds/web/project_space.py), the harness answers by itself with the « projectspace » card, the « Relancer la
demande » chip, and the button that opens « Gérer mes dépôts Bird » on the account's real projects (this server's
store, on disk, with the quotas of Bird's Supabase store: ``--max-projects`` projects, all made, and ``--max-mb`` MB,
200 by default; ``--max-projects 20 --projects 12 --max-mb 9`` gives a space full by its storage).

    .venv/bin/python scripts/project_space_demo.py --port 9291 &
    BIRD_URL=http://127.0.0.1:9291/ SHOTS=docs/screenshots/project-space node scripts/project_space_shots.js

The account is the demo's: this server takes every request as Ada's (``app.state.account_of``), and the shot script
tells the page so (/api/health says accounts are on, /api/auth/me answers Ada). Never run it facing a network.
"""

from __future__ import annotations

import argparse
import os
import sys
import tempfile
import uuid
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

USER_ID = str(uuid.UUID(int=0xB12D))
EMAIL = "ada@exemple.fr"
MB = 1_000_000
# the account's projects, as « Gérer mes dépôts Bird » lists them (name, files, picture weight in kB)
PROJECTS = [
    ("Site de la boulangerie Lemoine", 4, 820), ("Jeu de snake", 2, 0), ("Tableau kanban de l'équipe", 5, 60),
    ("Portfolio photo de Léa", 6, 2400), ("Calculatrice de prêt immobilier", 3, 0), ("Menu du restaurant Le Quai", 3, 640),
    ("Minuteur pomodoro", 2, 0), ("Carte des randonnées en Bretagne", 4, 1500), ("Quiz de géographie", 3, 120),
    ("Page d'accueil du club de tennis", 4, 980), ("Convertisseur d'unités", 2, 0), ("Faire-part de mariage", 3, 1750),
]  # fmt: skip


class Scripted:
    """Stands in for the model. The turn's router reads the request (« {} »: the harness's own reading decides a new
    page); then the full space is said before any call of the code path: no kit, no brief, no loop, no page."""

    router_structured = "structured_outputs"
    url = "http://scripted.invalid/v1/completions"

    def __init__(self):
        self.calls = 0

    def generate(self, prompt, max_tokens, stop, **kw):
        self.calls += 1
        print(f"project space demo: model call #{self.calls}", file=sys.stderr, flush=True)
        text = "{}" if kw.get("extra", {}).get("structured_outputs") else "Bird."
        return {"text": text, "prompt_tokens": len(prompt) // 4, "completion_tokens": 2}


def demo_store(root: Path, secret: bytes, max_projects: int, max_bytes: int = 200 * MB):
    """The disk store with the per-account quotas of Bird's Supabase store (codegit_store.RemoteStore): its usage
    is what « Gérer mes dépôts Bird » counts (codegit_library._inventory), and a new project past the count is refused."""
    from birds.canvas.gitrepo import GitError
    from birds.web import codegit_library, codegit_web

    class DemoStore(codegit_web.Store):
        def __init__(self):
            super().__init__(root, secret)
            self.max_projects, self.max_owner_bytes = max_projects, max_bytes

        def usage(self, owner):
            data = codegit_library._inventory(self, owner)
            return {"projects": data["count"], "bytes": data["bytes"], "max_projects": self.max_projects,
                    "max_bytes": self.max_owner_bytes}  # fmt: skip

        def new(self, name, source, owner=""):
            if owner.startswith("user:") and self.usage(owner)["projects"] >= self.max_projects:
                raise GitError("quota")
            return super().new(name, source, owner=owner)

    return DemoStore()


def fill(store, owner: str, count: int) -> None:
    """The account's projects: a page each, some with pictures (random bytes: their weight, not their look)."""
    for name, files, kb in (PROJECTS * 2)[:count]:
        token, repo = store.new(name, {"kind": "bird"}, owner=owner)
        page = f'<!doctype html><html lang="fr"><title>{name}</title><h1>{name}</h1></html>\n'
        tree = {"index.html": page.encode(), "README.md": f"# {name}\n".encode()}
        for k in range(files - 2):
            tree[f"js/part{k}.js"] = f"export const part = {k};\n".encode()
        for j in range(0, kb, 900):  # pictures of 900 kB at most (gitrepo.MAX_FILE_BYTES: 2 MB a file)
            tree[f"img/photo-{j // 900 + 1}.jpg"] = os.urandom(min(900, kb - j) * 1000)
        with store.lock(token):
            repo.commit(tree, "Première version")


def main(argv=None) -> None:
    import uvicorn

    from birds.harness.template import TemplateTokenizer
    from birds.web import codegit_store
    from birds.web.backends import HarnessBackend
    from birds.web.server import create_app
    from birds.web.settings import Settings

    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=9291)
    ap.add_argument("--max-projects", type=int, default=len(PROJECTS))
    ap.add_argument("--projects", type=int, default=None)  # the account's projects: the limit by default (full)
    ap.add_argument("--max-mb", type=int, default=200)  # the account's storage, in MB
    a = ap.parse_args(argv)
    os.environ.setdefault("BIRD_WORK_LOOP", "1")  # a new code request is built in a new project (canvas_work)
    secret = os.urandom(32)  # this run's own key: the store and its projects live in a fresh temporary folder
    store = demo_store(Path(tempfile.mkdtemp(prefix="bird-space-")), secret, a.max_projects, a.max_mb * MB)
    fill(store, "user:" + USER_ID, a.max_projects if a.projects is None else a.projects)
    codegit_store.store_from = lambda settings, env=None: store  # read by codegit_web.register at app creation
    llm = Scripted()
    backend = HarnessBackend(llm, TemplateTokenizer(), model="bird-demo-space")
    app = create_app(Settings(rate_limit=0, signing_secret=secret, signing="configured"), server_backend=backend)
    ada = SimpleNamespace(id=USER_ID, email=EMAIL, tier="free")
    app.state.account_of = lambda request: ada  # every request is Ada's (birds/web/studio/identity.py)
    print(f"project space demo http://127.0.0.1:{a.port} ({store.usage('user:' + USER_ID)})", flush=True)
    uvicorn.run(app, host="127.0.0.1", port=a.port, log_level="warning")


if __name__ == "__main__":
    main()
