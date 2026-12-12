"""Live measure of a follow-up code turn on a fixed broken game (docs/measures/edit-failures-2026-12-11.md).

The page is ``evals/edit_failures/mini_gta_collision.html``: the owner's « Mini GTA 3D » as reported on 11/12/2026,
rebuilt: a three.js driving game whose car starts inside a parked car (« COLLISION » at load, speed 0) and whose
car-placing ``for`` loop is written four times alike. The turn asks to fix the start and keep 6 parked cars, through
the real work loop (``canvas_work.run_work``, segments carried on as the page does) with the Bird 35B Fast profile
and a Bird Runner of your own (deploy/runner/runner.py with a random token):

    BIRD_BASE_URL=https://…/v1 BIRD_MODEL=bird-35b-fast BIRD_API_KEY=… \\
    BIRD_RUNNER_URL=http://127.0.0.1:9641 BIRD_RUNNER_TOKEN=… \\
      .venv/bin/python scripts/edit_failures_eval.py --tag after1 --out out/edit_failures

What is counted is the harness's, never the model's: edits sent and refused, reads, page checks, seconds, and the
delivered page played once more in the runner's browser by checks of this script (no input: « COLLISION » must be
gone; ArrowUp: the page must change).
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
ROOT = Path(__file__).resolve().parents[1]
PAGE = ROOT / "evals" / "edit_failures" / "mini_gta_collision.html"
FIRST = "crée un mini jeu en 3d un mini gta ou on dois conduire une voiture dans une ville"
ASK = ("Le jeu affiche COLLISION dès le départ, vitesse 0, sans que je touche à rien : je ne peux pas jouer. "
       "Il y a aussi trop de voitures garées : n'en garde que 6. Corrige.")  # fmt: skip
OURS = [
    {"name": "au repos", "steps": [{"do": "wait", "ms": 1500}, {"do": "wait", "ms": 1500}], "expect": {"gone": "COLLISION"}},
    {"name": "avancer", "steps": [{"do": "press", "key": "ArrowUp", "times": 6}, {"do": "wait", "ms": 600}],
     "expect": {"gone": "COLLISION", "changed": True}},
]  # fmt: skip


def run_once(tag: str, out: Path) -> dict:
    from project_create_eval import make_agent

    from birds.canvas import acceptance, turn
    from birds.web import canvas_web, canvas_work, codegit_web
    from birds.web.backends import ChatRequest, RunContext

    tmp = Path(tempfile.mkdtemp(prefix="edit-failures-"))
    store = codegit_web.Store(tmp / "p", b"e" * 32)
    codegit_web.STORE = store
    agent = make_agent(tmp)
    events: list[dict] = []

    def ctx_now():
        return RunContext(events.append, threading.Event(), lambda payload: json.dumps(payload),
                          time.monotonic() + 280.0)  # fmt: skip

    doc = canvas_work.page_doc({"index.html": PAGE.read_text(encoding="utf-8")}, "Mini GTA 3D", "fr")
    p = turn.Plan(mode="patch", kind="code", aid=turn.new_aid(), version=1, base=doc)
    req = ChatRequest(messages=[{"role": "user", "content": FIRST}, {"role": "assistant", "content": "C'est fait."},
                                {"role": "user", "content": ASK}], lang="fr", canvas={"aid": p.aid})  # fmt: skip
    t0 = time.monotonic()
    run = canvas_work.run_work(agent, p, req, ctx_now(), user_sent=ASK, words=ASK, system=None, history=[], lang="fr")
    segments = 1
    while run is not None and run.stop_reason in ("continue", "confirm") and segments < 8:
        segments += 1
        run = canvas_work.resume_work(agent, json.loads(json.dumps(run.state)), True, ctx_now())
    seconds = round(time.monotonic() - t0, 1)
    from birds.canvas import gitrepo

    files: dict[str, str] = {}
    for repo in (tmp / "p").iterdir():  # the one project of this run, read from its repository
        files = {k: v.decode("utf-8", "replace") for k, v in gitrepo.Repo(repo).files_at().items()}
    ours = None
    if files:
        res = acceptance.run(agent.cfg, canvas_work.page_doc(files, "Mini GTA 3D", "fr"),
                             (canvas_web.FRAME_HTML, canvas_web.FRAME_CSP), OURS, session=f"edit-failures-{tag}")  # fmt: skip
        ours = {"ran": res.ran, "rows": [[o.name, o.passed, o.timed, o.why[:160]] for o in res.outcomes],
                "at_load": next((o.facts.get("text_before") for o in res.outcomes if o.facts.get("text_before")), "")}
    steps = [[s.tool, str(s.error)[:120] if s.error else None] for s in (run.steps if run else [])]
    row = {"tag": tag, "seconds": seconds, "segments": segments, "stop": getattr(run, "stop_reason", None),
           "edits": sum(s[0] == "project_edit" for s in steps),
           "edits_failed": sum(s[0] == "project_edit" and bool(s[1]) for s in steps),
           "reads": sum(s[0] == "project_read" for s in steps), "check_page": sum(s[0] == "check_page" for s in steps),
           "steps": steps, "ours": ours, "answer": (getattr(run, "answer", "") or "")[:700]}  # fmt: skip
    out.mkdir(parents=True, exist_ok=True)
    (out / f"{tag}.json").write_text(json.dumps(row, ensure_ascii=False, indent=1), encoding="utf-8")
    for name, text in files.items():
        f = out / tag / name
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(text, encoding="utf-8")
    return row


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--tag", required=True)
    ap.add_argument("--out", type=Path, default=ROOT / "out" / "edit_failures")
    args = ap.parse_args()
    for key in ("BIRD_BASE_URL", "BIRD_RUNNER_URL", "BIRD_RUNNER_TOKEN"):
        if not os.environ.get(key):
            sys.exit(f"{key} is not set")
    sys.path.insert(0, str(ROOT / "scripts"))
    row = run_once(args.tag, args.out)
    print(json.dumps({k: row[k] for k in ("tag", "seconds", "stop", "edits", "edits_failed", "reads", "check_page",
                                          "ours")}, ensure_ascii=False))  # fmt: skip


if __name__ == "__main__":
    main()
