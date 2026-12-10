"""Live check of the code work loop on long tasks: background commands (Bird Runner v8) and « Envoyer maintenant à
l'agent » (a message read between two steps), on Bird 35B Fast. Small on purpose: three runs, one at a time.

    BIRD_BASE_URL=https://…/v1 BIRD_MODEL=bird-35b-fast BIRD_API_KEY=… \\
      .venv/bin/python scripts/work_bg_live.py --out docs/measures/work-bg-steer-2026-12-10.json

- ``server`` (arms ``bg0`` = ``BIRD_WORK_BG=0``, the loop as before, and ``bg1``): « start the site locally and check
  its title with curl, fix it if wrong ». The verdict is the harness's: the title in the project's head, and a run of
  the turn that really fetched the page from the server it started (exit 0, ``<title>`` in its output).
- ``steer``: « fix the failing test »; once the loop has started, the person sends « also add moyenne(a, b) with a
  test » through the turn's box (birds/canvas/work.py STEER), as the page's button does. Verdict: the project's tests
  pass in a fresh folder and ``moyenne`` is there, in the same turn.

The runner is the real service (deploy/runner/runner.py v8) started here on a local port, in its sandbox (no
network but its own loopback). Nothing is sent anywhere but the model's endpoint.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
ROOT = Path(__file__).resolve().parents[1]
TOKEN = "live-check-token-0123456789abcd"

SERVER_FILES = {
    "index.html": '<!doctype html>\n<html lang="fr">\n<head>\n<meta charset="utf-8">\n<title>Accueil</title>\n</head>\n'
    "<body>\n<h1>Mon panier</h1>\n<ul id=\"items\"></ul>\n</body>\n</html>\n",
    "README.md": "# Mon panier\n\nSite statique. En local : `python3 -m http.server 8000`.\n",
}
SERVER_ASK = ("Lance le site en local (python3 -m http.server 8000, le serveur tourne en continu), vérifie avec curl "
              "que la page d'accueil répond et que son titre est « Mon panier » ; corrige le titre s'il est faux, "
              "puis vérifie à nouveau.")  # fmt: skip
STEER_FILES = {
    "calc.py": "def total(a, b):\n    return a - b\n",
    "test_calc.py": "from calc import total\n\n\ndef test_total():\n    assert total(2, 3) == 5\n",
}
STEER_ASK = "Le test de total échoue : corrige calc.py et relance les tests."
STEER_SAID = "Ajoute aussi une fonction moyenne(a, b) dans calc.py, avec un test dans test_calc.py."


def _port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def start_runner(work: Path) -> tuple[subprocess.Popen, str]:
    port = _port()
    env = {"PATH": os.environ.get("PATH", ""), "RUNNER_TOKEN": TOKEN, "RUNNER_WORK": str(work), "PORT": str(port),
           "RUNNER_CONCURRENCY": "2", "RUNNER_BG_MAX_S": "300"}  # fmt: skip
    p = subprocess.Popen([sys.executable, "-I", str(ROOT / "deploy/runner/runner.py")], env=env,  # noqa: S603
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)  # fmt: skip
    url = f"http://127.0.0.1:{port}"
    import httpx

    for _ in range(100):
        try:
            if httpx.get(url + "/healthz", timeout=1).status_code == 200:
                return p, url
        except httpx.HTTPError:
            time.sleep(0.1)
    p.kill()
    raise SystemExit("the local runner did not start")


def make_agent(tmp: Path, runner_url: str):
    from birds.harness import Agent, CompletionsClient, Config
    from birds.harness import models as M
    from birds.harness.agent import Hooks
    from birds.harness.template import TemplateTokenizer

    m = M.spec("bird-35b-fast")
    llm = CompletionsClient(os.environ["BIRD_BASE_URL"], os.environ.get("BIRD_MODEL", "bird-35b-fast"),
                            os.environ.get("BIRD_API_KEY", "proxy-injected"), timeout=240)  # fmt: skip
    tok = M.tokenizer_for(TemplateTokenizer(), m, own=M.template_of(m))
    cfg = Config(workspace=tmp, audit_file=None, runner_url=runner_url, runner_token=TOKEN,
                 **m.config(), **M.energy_config(m))  # fmt: skip
    return Agent(llm, tok, cfg, confirm=lambda tool, args: True, hooks=Hooks())


def pytest_ok(files: dict[str, bytes]) -> tuple[bool, str]:
    with tempfile.TemporaryDirectory() as d:
        for name, data in files.items():
            (Path(d) / name).write_bytes(data)
        r = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider"], cwd=d,  # noqa: S603
                           capture_output=True, text=True, timeout=60)  # fmt: skip
        tail = (r.stdout + r.stderr).strip().splitlines()
        return r.returncode == 0, tail[-1] if tail else ""


def run_case(case: str, arm: str, tmp: Path, runner_url: str) -> dict:
    from birds.canvas import code as codefiles
    from birds.canvas import turn
    from birds.canvas import work as workmod
    from birds.web import canvas_web, canvas_work, codegit_web
    from birds.web.backends import ChatRequest, RunContext

    os.environ["BIRD_WORK_LOOP"] = "1"
    os.environ["BIRD_WORK_BG"] = "0" if arm == "bg0" else "1"
    files, ask = (SERVER_FILES, SERVER_ASK) if case == "server" else (STEER_FILES, STEER_ASK)
    store = codegit_web.Store(tmp / "p", b"e" * 32)
    codegit_web.STORE = store
    token, repo = store.new(case, {"kind": "zip"})
    repo.commit({k: v.encode() for k, v in files.items()}, "Importe")
    base = {"kind": "code", "title": case, "code": codefiles.make_code(
        [{"name": n, "lang": codefiles.name_lang(n), "text": t} for n, t in files.items()])}  # fmt: skip
    p = turn.Plan(mode="patch", kind="code", aid="a0123456789ab", base=base, version=1)
    req = ChatRequest(messages=[{"role": "user", "content": ask}], lang="fr")
    req.canvas = {"project": {"id": token, "head": repo.ref()}, "doc": base, "aid": p.aid, "version": 1, "open": True}
    events: list[dict] = []
    steer = {"sent_at": None, "delivered": None}

    def watch():  # the person writes once the loop has started working (« Envoyer maintenant à l'agent »)
        end = time.monotonic() + 600
        while time.monotonic() < end:
            run_id = next((e["run"] for e in list(events) if e.get("type") == "work_steer_open"), None)
            if run_id:
                time.sleep(1.0)  # a second after the loop started: its first generation is under way
                steer["delivered"] = workmod.STEER.deliver(run_id, {"id": "q1", "text": STEER_SAID})
                steer["sent_at"] = round(time.monotonic() - t0, 1)
                return
            time.sleep(0.5)

    def ctx_now():
        return RunContext(events.append, threading.Event(), lambda payload: json.dumps(payload),
                          time.monotonic() + 280.0)  # fmt: skip

    agent = make_agent(tmp, runner_url)
    t0 = time.monotonic()
    if case == "steer":
        threading.Thread(target=watch, daemon=True).start()
    segments, err, run = 1, "", None
    try:
        run = canvas_web._run_canvas(agent, p, req, ctx_now(), user_sent=ask, words=ask, system=None, history=[],
                                     lang="fr", mode="server")  # fmt: skip
        while run.stop_reason == "continue" and segments < 4:
            segments += 1
            run = canvas_work.resume_work(agent, json.loads(json.dumps(run.state)), None, ctx_now())
    except Exception as e:  # noqa: BLE001 - one case that fails is a result
        err = f"{type(e).__name__}: {str(e)[:200]}"
    seconds = round(time.monotonic() - t0, 1)
    now = {k: bytes(v) for k, v in store.open(token).files_at().items()}
    steps = [{"tool": s.tool, "args": {k: str(v)[:120] for k, v in (s.arguments or {}).items()},
              "out": (str(s.result or "") + "\n" + str((s.info.get("widget") or {}).get("stdout") or ""))[:1200]}
             for s in (run.steps if run is not None else [])]  # fmt: skip
    usage = (run.usage if run is not None else None) or []
    row = {"case": case, "arm": arm, "seconds": seconds, "segments": segments, "generations": len(usage),
           "completion_tokens": sum(int(u.get("completion_tokens") or 0) for u in usage),
           "stop": getattr(run, "stop_reason", None), "error": err, "steps": steps,
           "answer": (getattr(run, "answer", "") or "")[:300]}  # fmt: skip
    if case == "server":
        html = now.get("index.html", b"").decode("utf-8", "replace")
        fetched = any(s["tool"] in ("project_run", "project_output") and "<title>" in s["out"]
                      and ("127.0.0.1" in json.dumps(s["args"]) or "localhost" in json.dumps(s["args"])
                           or s["tool"] == "project_output") for s in steps)  # fmt: skip
        row.update(title_fixed="<title>Mon panier</title>" in html, served_page_read=fetched,
                   background=sum(1 for s in steps if s["tool"] == "project_run" and s["args"].get("background")))
        row["pass"] = row["title_fixed"] and fetched
    else:
        ok, last = pytest_ok(now)
        row.update(tests_pass=ok, pytest=last, moyenne="def moyenne" in now.get("calc.py", b"").decode(),
                   steer_delivered=steer["delivered"], steer_sent_at_s=steer["sent_at"],
                   steer_read=any(e.get("type") == "work_steer_seen" for e in events))  # fmt: skip
        row["pass"] = ok and row["moyenne"] and row["steer_read"]
    return row


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="out/work_bg_live.json")
    ap.add_argument("--runs", default="server:bg0,server:bg1,steer:bg1")
    a = ap.parse_args()
    if not os.environ.get("BIRD_BASE_URL"):
        print("set BIRD_BASE_URL (and BIRD_MODEL, BIRD_API_KEY): this script calls the real model")
        return 2
    work = Path(tempfile.mkdtemp(prefix="bird-live-runner-", dir="/var/tmp" if os.path.isdir("/var/tmp") else None))
    os.chmod(work, 0o711)
    proc, url = start_runner(work)
    rows = []
    try:
        for item in a.runs.split(","):
            case, arm = item.split(":")
            with tempfile.TemporaryDirectory() as d:
                row = run_case(case, arm, Path(d), url)
            rows.append(row)
            print(json.dumps({k: v for k, v in row.items() if k not in ("steps", "answer")}, ensure_ascii=False),
                  flush=True)  # fmt: skip
            out = Path(a.out)
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
    finally:
        proc.kill()
        proc.wait()
        shutil.rmtree(work, ignore_errors=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
