"""Live A/B of a NEW code request: the page written at once (``BIRD_WORK_LOOP=0``, the one-shot free page of
birds/canvas/free.py) against the project built by the work loop (``BIRD_WORK_LOOP=1``: Bird's own « page » or
« project » decision in the kit call, then birds/web/canvas_work.py ``run_new``), on the fixed requests of
``evals/project_create/cases.json``.

    BIRD_BASE_URL=https://…/v1 BIRD_MODEL=bird-35b-fast BIRD_API_KEY=… \\
    BIRD_RUNNER_URL=http://127.0.0.1:8977 BIRD_RUNNER_TOKEN=… \\
      .venv/bin/python scripts/project_create_eval.py --out docs/measures/project-create-2026-12-10.json

Both arms go through the real canvas turn (``canvas_web._run_canvas``) with the Bird 35B Fast profile and a Bird
Runner (start your own: deploy/runner/runner.py with a random token). The verdict is the harness's, never the
model's: the final files (the repository's head for a project, the canvas's document for a page) are counted (files,
lines), searched for the features the request names (``features``: patterns over the code, an indication, not a
judgement), and the page the canvas shows is run once more in the runner's browser (``pagecheck.check``, the same
instrument for both arms): renders, JavaScript errors, sideways scrolling at 360 px. A « continue » segment is
carried on as the page does. One request at a time: the endpoint serves one request at a time.
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import re
import sys
import tempfile
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
ROOT = Path(__file__).resolve().parents[1]
CASES = ROOT / "evals" / "project_create" / "cases.json"


def make_agent(tmp: Path):
    from birds.harness import Agent, CompletionsClient, Config
    from birds.harness import models as M
    from birds.harness.agent import Hooks
    from birds.harness.template import TemplateTokenizer

    m = M.spec("bird-35b-fast")
    llm = CompletionsClient(os.environ["BIRD_BASE_URL"], os.environ.get("BIRD_MODEL", "bird-35b-fast"),
                            os.environ.get("BIRD_API_KEY", "proxy-injected"), timeout=240)  # fmt: skip
    tok = M.tokenizer_for(TemplateTokenizer(), m, own=M.template_of(m))
    cfg = Config(workspace=tmp, audit_file=None, runner_url=os.environ["BIRD_RUNNER_URL"],
                 runner_token=os.environ["BIRD_RUNNER_TOKEN"], **m.config(), **M.energy_config(m))  # fmt: skip
    return Agent(llm, tok, cfg, confirm=lambda tool, args: True, hooks=Hooks())


def count(files: dict[str, str]) -> dict:
    code = {k: v for k, v in files.items() if k.rsplit(".", 1)[-1].lower() in ("html", "css", "js", "mjs", "json")}
    return {"files": len(files), "code_files": len(code),
            "lines": sum(v.count("\n") + (0 if v.endswith("\n") else 1) for v in code.values() if v),
            "html_files": sum(k.lower().endswith(".html") for k in files),
            "has_readme": any(k.lower().startswith("readme") for k in files),
            "has_tests": any("test" in k.lower() for k in files),
            "biggest_file_lines": max((v.count("\n") + 1 for v in code.values()), default=0)}  # fmt: skip


def features(files: dict[str, str], wanted: dict[str, str]) -> dict[str, bool]:
    blob = "\n".join(files.values())
    return {name: bool(re.search(rx, blob, re.I | re.S)) for name, rx in wanted.items()}


def run_case(case: dict, arm: str, tmp: Path) -> dict:
    from birds.canvas import code as codefiles
    from birds.canvas import pagecheck, turn
    from birds.harness import runner as rn
    from birds.web import canvas_web, canvas_work, codegit_web
    from birds.web.backends import ChatRequest, RunContext

    os.environ["BIRD_WORK_LOOP"] = "1" if arm == "project" else "0"
    store = codegit_web.Store(tmp / "p", b"e" * 32)
    codegit_web.STORE = store
    events: list[dict] = []
    p = turn.Plan(mode="create", kind="code", aid=turn.new_aid())
    req = ChatRequest(messages=[{"role": "user", "content": case["ask"]}], lang="fr")

    def ctx_now():
        return RunContext(events.append, threading.Event(), lambda payload: json.dumps(payload),
                          time.monotonic() + 280.0)  # fmt: skip

    agent = make_agent(tmp)
    kits: list[dict] = []

    class Kit(logging.Handler):  # the kit call's decision (template, scope), as canvas_web logs it
        def emit(self, record):
            try:
                ev = json.loads(record.getMessage())
            except ValueError:
                return
            if isinstance(ev, dict) and ev.get("event") == "codekit":
                kits.append(ev)

    handler = Kit()
    logging.getLogger("birds.canvas").addHandler(handler)
    logging.getLogger("birds.canvas").setLevel(logging.INFO)
    t0 = time.monotonic()
    segments, err, run = 1, "", None
    try:
        run = canvas_web._run_canvas(agent, p, req, ctx_now(), user_sent=case["ask"], words=case["ask"], system=None,
                                     history=[], lang="fr", mode="server")  # fmt: skip
        while run.stop_reason in ("continue", "confirm") and segments < 12:  # the page carries a segment on at once
            segments += 1
            run = canvas_work.resume_work(agent, json.loads(json.dumps(run.state)), True, ctx_now())
    except Exception as e:  # noqa: BLE001 - one case that fails is a result, never the end of the measure
        err = f"{type(e).__name__}: {str(e)[:300]}"
    seconds = round(time.monotonic() - t0, 1)
    logging.getLogger("birds.canvas").removeHandler(handler)
    doc = (run.canvas or {}).get("doc") if run is not None and run.canvas else None
    project = (run.canvas or {}).get("project") if run is not None and run.canvas else None
    if project:
        files = {k: v.decode("utf-8", "replace") for k, v in store.open(project["id"]).files_at().items()}
    else:
        files = {f["name"]: f["text"] for f in codefiles.files_of(doc)} if doc else {}
    check = pagecheck.check(agent.cfg, doc, (canvas_web.FRAME_HTML, canvas_web.FRAME_CSP),
                            session=rn.session_of(agent.cfg) + "eval") if doc else pagecheck.unavailable("no_doc")  # fmt: skip
    usage = (run.usage if run is not None else None) or []
    steps = [s.tool for s in (run.steps if run is not None else [])]
    got = features(files, case["features"])
    out_dir = tmp.parent / "out_files"
    return {"id": case["id"], "arm": arm, "path": "project" if project else "page", "seconds": seconds,
            "kit": {k: (kits[-1] if kits else {}).get(k) for k in ("template", "scope", "images", "subject", "source")},
            "segments": segments, "generations": len(usage),
            "completion_tokens": sum(int(u.get("completion_tokens") or 0) for u in usage),
            **count(files), "file_names": sorted(files)[:40],
            "features": got, "features_found": f"{sum(got.values())}/{len(got)}",
            "check": {"status": check.status, "reason": check.reason, "rendered": check.rendered,
                      "js_errors": check.errors_total, "fits_360": check.fits_360, "ok": check.ok,
                      "problems": check.problems(5)},
            "check_page_calls": steps.count("check_page"), "runs": steps.count("project_run"),
            "steps": steps[:80], "stop": getattr(run, "stop_reason", None), "error": err,
            "answer": (getattr(run, "answer", "") or "")[:600], "_files": files, "_doc": doc,
            "_out": str(out_dir)}  # fmt: skip


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="out/project_create_eval.json")
    ap.add_argument("--only", default="")
    ap.add_argument("--arms", default="page,project")
    ap.add_argument("--files", default="", help="folder where each run's files and page document are kept")
    a = ap.parse_args()
    if not os.environ.get("BIRD_BASE_URL") or not os.environ.get("BIRD_RUNNER_URL"):
        print("set BIRD_BASE_URL (BIRD_MODEL, BIRD_API_KEY) and BIRD_RUNNER_URL, BIRD_RUNNER_TOKEN")
        return 2
    cases = json.loads(CASES.read_text(encoding="utf-8"))
    only = {x for x in a.only.split(",") if x}
    out = Path(a.out)
    rows = json.loads(out.read_text(encoding="utf-8")) if out.exists() else []
    done = {(r["id"], r["arm"]) for r in rows}
    for case in cases:
        if only and case["id"] not in only:
            continue
        for arm in a.arms.split(","):
            if (case["id"], arm) in done:
                continue
            with tempfile.TemporaryDirectory() as d:
                row = run_case(case, arm, Path(d))
            files, doc = row.pop("_files"), row.pop("_doc")
            row.pop("_out")
            if a.files:
                keep = Path(a.files) / f"{case['id']}-{arm}"
                for name, text in files.items():
                    f = keep / "files" / name
                    f.parent.mkdir(parents=True, exist_ok=True)
                    f.write_text(text, encoding="utf-8")
                if doc:
                    (keep / "doc.json").write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
            rows.append(row)
            print(json.dumps({k: row[k] for k in ("id", "arm", "path", "seconds", "files", "lines", "html_files",
                                                  "features_found", "check", "check_page_calls", "stop", "error")},
                             ensure_ascii=False), flush=True)  # fmt: skip
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
