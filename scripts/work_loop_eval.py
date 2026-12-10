"""Live A/B of the code canvas on a project: the one-shot rewrite (``BIRD_WORK_LOOP=0``) against the work loop
(``BIRD_WORK_LOOP=1``, birds/canvas/work.py), on the fixed cases of ``evals/work_loop/cases.json``.

    BIRD_BASE_URL=https://…/v1 BIRD_MODEL=bird-35b-fast BIRD_API_KEY=… \\
      .venv/bin/python scripts/work_loop_eval.py --out docs/measures/work-loop-2026-12-10.json

Each case is a small Python project with failing tests and the person's ask. Both arms go through the real canvas
turn (``canvas_web._run_canvas``: the arm is chosen there, by ``canvas_work.wanted``), with the Bird 35B Fast
profile. The verdict is the harness's, never the model's: the project's files after the turn (the repository's head
for the loop; the canvas's new files over the project for the one-shot arm) are tested here with
``python -m pytest -q``. A « continue » segment is carried on as the page does. Runs stand in for Bird Runner with
this machine's Python in a temporary folder, and only ``pytest`` runs there (any other command is refused, exit
126). One case at a time: the endpoint serves one request at a time.
"""

from __future__ import annotations

import argparse
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
ROOT = Path(__file__).resolve().parents[1]
CASES = ROOT / "evals" / "work_loop" / "cases.json"
CHECK = [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider"]
_ALLOWED = re.compile(r"^(?:python3? -m pytest|pytest)(?: [\w./=:,\-]+)*$")


def pytest_in(files: dict[str, bytes], timeout: float = 60.0) -> tuple[bool, str]:
    """The harness's own check: the files in a fresh folder, ``python -m pytest -q``."""
    with tempfile.TemporaryDirectory() as d:
        for name, data in files.items():
            p = Path(d) / name
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(data)
        env = {"PATH": os.environ.get("PATH", ""), "PYTHONDONTWRITEBYTECODE": "1"}
        r = subprocess.run(CHECK, cwd=d, capture_output=True, text=True, timeout=timeout, env=env)  # noqa: S603
        return r.returncode == 0, (r.stdout + r.stderr).strip().splitlines()[-1:][0] if (r.stdout + r.stderr).strip() else ""


class LocalRunner:
    """Bird Runner as the work tools use it, on this machine, for pytest only."""

    def __init__(self, root: Path):
        self.root, self.zip, self.calls = root, b"", []

    def put_file(self, cfg, session, name, data):
        self.zip = data

    def execute(self, cfg, code, *, kind="python", timeout=10.0, session="", on_output=None, client=None):
        command = code.split(" && cd project && ", 1)[1].strip()
        self.calls.append(command)
        if not _ALLOWED.match(" ".join(command.split())):
            return {"exit_code": 126, "stdout": "", "stderr": "this evaluation's runner runs pytest only",
                    "timed_out": False}  # fmt: skip
        folder = self.root / "project"
        if folder.exists():
            import shutil

            shutil.rmtree(folder)
        folder.mkdir(parents=True)
        zipfile.ZipFile(io.BytesIO(self.zip)).extractall(folder)
        args = [sys.executable, "-m", "pytest", *command.split()[3 if command.startswith("python") else 1 :]]
        env = {"PATH": os.environ.get("PATH", ""), "PYTHONDONTWRITEBYTECODE": "1"}
        try:
            p = subprocess.run(args, cwd=folder, capture_output=True, text=True, timeout=min(timeout, 60), env=env)  # noqa: S603
        except subprocess.TimeoutExpired:
            return {"exit_code": None, "stdout": "", "stderr": "", "timed_out": True}
        return {"exit_code": p.returncode, "stdout": p.stdout, "stderr": p.stderr, "timed_out": False}


def make_agent(tmp: Path):
    from birds.harness import Agent, CompletionsClient, Config
    from birds.harness import models as M
    from birds.harness.agent import Hooks
    from birds.harness.template import TemplateTokenizer

    m = M.spec("bird-35b-fast")
    llm = CompletionsClient(os.environ["BIRD_BASE_URL"], os.environ.get("BIRD_MODEL", "bird-35b-fast"),
                            os.environ.get("BIRD_API_KEY", "proxy-injected"), timeout=240)  # fmt: skip
    tok = M.tokenizer_for(TemplateTokenizer(), m, own=M.template_of(m))
    cfg = Config(workspace=tmp, audit_file=None, runner_url="https://runner.invalid", runner_token="t" * 30,
                 **m.config(), **M.energy_config(m))  # fmt: skip
    return Agent(llm, tok, cfg, confirm=lambda tool, args: True, hooks=Hooks())


def run_case(case: dict, arm: str, tmp: Path) -> dict:
    from birds.canvas import code as codefiles
    from birds.canvas import turn
    from birds.web import canvas_web, canvas_work, codegit_web
    from birds.web.backends import ChatRequest

    os.environ["BIRD_WORK_LOOP"] = "1" if arm == "loop" else "0"
    store = codegit_web.Store(tmp / "p", b"e" * 32)
    codegit_web.STORE = store
    token, repo = store.new(case["id"], {"kind": "zip"})
    files = {k: v.encode() for k, v in case["files"].items()}
    repo.commit(files, "Importe")
    base = {"kind": "code", "title": case["id"], "code": codefiles.make_code(
        [{"name": n, "lang": codefiles.name_lang(n), "text": t} for n, t in case["files"].items()])}  # fmt: skip
    p = turn.Plan(mode="patch", kind="code", aid="a0123456789ab", base=base, version=1)
    req = ChatRequest(messages=[{"role": "user", "content": case["ask"]}], lang="fr")
    req.canvas = {"project": {"id": token, "head": repo.ref()}, "doc": base, "aid": p.aid, "version": 1, "open": True}
    events: list[dict] = []

    def ctx_now():
        from birds.web.backends import RunContext

        return RunContext(events.append, threading.Event(), lambda payload: json.dumps(payload),
                          time.monotonic() + 240.0)  # fmt: skip

    agent = make_agent(tmp)
    t0 = time.monotonic()
    segments, err = 1, ""
    try:
        run = canvas_web._run_canvas(agent, p, req, ctx_now(), user_sent=case["ask"], words=case["ask"],
                                     system=None, history=[], lang="fr", mode="server")  # fmt: skip
        while run.stop_reason == "continue" and segments < 6:  # the page carries a segment on at once
            segments += 1
            run = canvas_work.resume_work(agent, json.loads(json.dumps(run.state)), None, ctx_now())
    except Exception as e:  # noqa: BLE001 - one case that fails is a result, never the end of the measure
        run, err = None, f"{type(e).__name__}: {str(e)[:200]}"
    seconds = round(time.monotonic() - t0, 1)
    now = {k: bytes(v) for k, v in store.open(token).files_at().items()}
    if arm == "oneshot" and run is not None and run.canvas:
        for f in codefiles.files_of(run.canvas["doc"]):
            now[f["name"]] = f["text"].encode()
    ok, last = pytest_in(now)
    rep = (run.report if run is not None else None) or {}
    usage = (run.usage if run is not None else None) or []
    return {"id": case["id"], "arm": arm, "pass": ok, "pytest": last, "seconds": seconds, "segments": segments,
            "generations": len(usage), "completion_tokens": sum(int(u.get("completion_tokens") or 0) for u in usage),
            "energy_wh": rep.get("energy_wh"), "steps": [s.tool for s in (run.steps if run is not None else [])],
            "stop": getattr(run, "stop_reason", None), "error": err,
            "answer": (getattr(run, "answer", "") or "")[:300]}  # fmt: skip


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="out/work_loop_eval.json")
    ap.add_argument("--only", default="")
    ap.add_argument("--arms", default="oneshot,loop")
    a = ap.parse_args()
    if not os.environ.get("BIRD_BASE_URL"):
        print("set BIRD_BASE_URL (and BIRD_MODEL, BIRD_API_KEY): this script calls the real model")
        return 2
    from birds.harness import runner

    cases = json.loads(CASES.read_text(encoding="utf-8"))
    only = {x for x in a.only.split(",") if x}
    rows = []
    for case in cases:
        if only and case["id"] not in only:
            continue
        for arm in a.arms.split(","):
            with tempfile.TemporaryDirectory() as d:
                local = LocalRunner(Path(d) / "runner")
                runner.put_file, runner.execute = local.put_file, local.execute
                row = run_case(case, arm, Path(d))
                row["runs"] = local.calls
            rows.append(row)
            print(json.dumps({k: row[k] for k in ("id", "arm", "pass", "seconds", "generations", "segments",
                                                  "completion_tokens", "stop", "error")}, ensure_ascii=False),
                  flush=True)  # fmt: skip
            out = Path(a.out)
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
    for arm in a.arms.split(","):
        got = [r for r in rows if r["arm"] == arm]
        if got:
            print(json.dumps({"arm": arm, "pass": f"{sum(r['pass'] for r in got)}/{len(got)}",
                              "seconds": round(sum(r["seconds"] for r in got) / len(got), 1),
                              "generations": round(sum(r["generations"] for r in got) / len(got), 1),
                              "completion_tokens": round(sum(r["completion_tokens"] for r in got) / len(got))},
                             ensure_ascii=False))  # fmt: skip
    return 0


if __name__ == "__main__":
    sys.exit(main())
