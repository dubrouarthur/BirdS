"""Live measure of the page's look (birds/canvas/pagecheck.py ``look``): does the model, shown the screenshots of the
page check, fix visual defects the browser's text facts do not catch? Fixed set: evals/pagecheck_visual/cases.json
(8 code pages with one planted visual defect each, 4 clean pages to count false defects).

Each case is ONE chat request to an app built from the environment (the server's own pipeline, nothing simulated):
the page is open in the canvas and the person asks for a small, unrelated edit. The model writes the edit; the
harness checks the page on a local Bird Runner (deploy/runner/runner.py, its real browser), and, in the « after »
arm, the model looks at the screenshots and declares the visual defects it sees, which join the fix round.

    before: BIRD_PAGE_LOOK=off (the browser's text facts only, the code as it was)
    after:  BIRD_PAGE_LOOK=on  (facts + the look at the screenshots)

Every check's screenshots are saved under ``--shots`` (``<arm>/<case>-<n>-<width>.png``): a fix is judged on the LAST
check's screenshots, looked at by a person and noted in the measure, never on what the model says. Requests are made
one at a time (the endpoint is shared, --parallel 1).

    BIRD_MODEL_35B_FAST_BASE_URL=https://…/v1 BIRD_MODEL_35B_FAST=bird-35b-fast BIRD_MODEL_35B_FAST_API_KEY=… \\
        .venv/bin/python scripts/pagecheck_visual_eval.py --arm after --json docs/measures/x.json --shots out/pv
"""

from __future__ import annotations

import argparse
import base64
import json
import logging
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))
CASES = ROOT / "evals" / "pagecheck_visual" / "cases.json"
TOKEN = "pagecheck-visual-eval-0123456789"
CHROMIUM = ("/usr/bin/chromium",
            "/opt/pw-browsers/chromium_headless_shell-1243/chrome-headless-shell-linux64/chrome-headless-shell")  # fmt: skip
PLAYWRIGHT = (str(ROOT / "deploy/runner/node_modules/playwright-core"), "/opt/node-tools/node_modules/playwright-core",
              "/usr/lib/node_modules/playwright-core")  # fmt: skip


def load() -> list[dict]:
    return json.loads(CASES.read_text(encoding="utf-8"))["cases"]


def _first(paths) -> str:
    return next((p for p in paths if p and os.path.exists(p)), "")


def start_runner() -> tuple[subprocess.Popen, str, Path]:
    """A Bird Runner on this machine, with its browser (the one tests/test_runner_check.py starts)."""
    import httpx

    work = Path(tempfile.mkdtemp(prefix="bird-pv-", dir="/var/tmp" if os.path.isdir("/var/tmp") else None))
    os.chmod(work, 0o711)
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    env = {"PATH": os.environ.get("PATH", ""), "RUNNER_TOKEN": TOKEN, "RUNNER_WORK": str(work), "PORT": str(port),
           "RUNNER_CONCURRENCY": "2", "RUNNER_CHECKS_PER_MIN": "30", "RUNNER_UID_BASE": "371000", "RUNNER_UID_POOL": "500",
           "RUNNER_CHROMIUM": _first(CHROMIUM) or "/nonexistent",
           "RUNNER_PLAYWRIGHT": _first(PLAYWRIGHT) or "/nonexistent"}  # fmt: skip
    p = subprocess.Popen([sys.executable, "-I", str(ROOT / "deploy/runner/runner.py")], env=env,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)  # fmt: skip
    url = f"http://127.0.0.1:{port}"
    for _ in range(100):
        try:
            if httpx.get(url + "/healthz", timeout=1).json().get("browser"):
                return p, url, work
        except (httpx.HTTPError, ValueError):
            time.sleep(0.1)
    p.kill()
    raise SystemExit("the local runner did not start with a browser")


def stop_runner(p, work) -> None:
    p.kill()
    p.wait()
    shutil.rmtree(work, ignore_errors=True)


def runner_cfg(url: str):
    from birds.harness.config import Config

    return Config(workspace=Path("."), runner_url=url, runner_token=TOKEN)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--arm", choices=("before", "after"), required=True)
    ap.add_argument("--json", default="")
    ap.add_argument("--only", default="", help="case ids, comma separated")
    ap.add_argument("--shots", default="", help="where the screenshots of every check go")
    args = ap.parse_args()
    if not os.environ.get("BIRD_MODEL_35B_FAST_BASE_URL"):
        print("set BIRD_MODEL_35B_FAST_BASE_URL (and BIRD_MODEL_35B_FAST): this script measures the real model")
        return 2
    os.environ["BIRD_PAGE_LOOK"] = "on" if args.arm == "after" else "off"
    os.environ.setdefault("BIRD_RATE_LIMIT", "0")
    proc, url, work = start_runner()
    os.environ["BIRD_RUNNER_URL"], os.environ["BIRD_RUNNER_TOKEN"] = url, TOKEN
    shots = Path(args.shots or tempfile.mkdtemp(prefix="pv-shots-")) / args.arm
    shots.mkdir(parents=True, exist_ok=True)

    from birds.canvas import pagecheck
    from birds.harness import llm as llm_mod
    from birds.web.canvas_web import FRAME_CSP, FRAME_HTML
    from scripts.progressive_eval import app_post

    live: dict = {}
    real_check, real_look, real_post = pagecheck.check, pagecheck.look, llm_mod.CompletionsClient._post

    def check(cfg, doc, frame, **kw):
        c = real_check(cfg, doc, frame, **kw)
        n = len(live["checks"])
        live["checks"].append({"widths": list(kw.get("widths") or pagecheck.WIDTHS), "status": c.status,
                               "reason": c.reason, "problems": c.problems(99), "shot_width": c.shot_width})  # fmt: skip
        if c.shot:
            (shots / f"{live['id']}-{n}-{kw.get('shot') or 1280}.png").write_bytes(base64.b64decode(c.shot))
        return c

    def look(llm, pics, **kw):
        got = real_look(llm, pics, **kw)
        live["looks"].append({"status": got.status, "defects": [[d.what, d.where] for d in got.defects],
                              "seconds": round(got.seconds, 1), "prompt_tokens": got.prompt_tokens})  # fmt: skip
        return got

    def post_(self, body, *a, **kw):
        tin, tout = real_post(self, body, *a, **kw)
        live["requests"] += 1
        live["prompt_tokens"] += int(tin or 0)
        live["completion_tokens"] += int(tout or 0)
        return tin, tout

    class Events(logging.Handler):  # the harness's own « pagecheck » event of the turn (canvas_web.verify_page)
        def emit(self, record):
            msg = record.getMessage()
            if msg.startswith('{"event": "pagecheck"'):
                live["event"] = json.loads(msg)

    logging.getLogger("birds.canvas").addHandler(Events())
    logging.getLogger("birds.canvas").setLevel(logging.INFO)
    pagecheck.check, pagecheck.look, llm_mod.CompletionsClient._post = check, look, post_
    rows = []
    try:
        post = app_post()
        for case in load():
            if args.only and case["id"] not in args.only.split(","):
                continue
            live.clear()
            live.update(id=case["id"], checks=[], looks=[], requests=0, prompt_tokens=0, completion_tokens=0)
            doc = {"kind": "code", "title": case["id"], "code": {"files": case["files"]}}
            body = {"messages": [{"role": "user", "content": case["ask"]}], "lang": "fr",
                    "canvas": {"aid": "a" + f"{len(rows):012d}", "version": 1, "doc": doc, "open": True}}  # fmt: skip
            t0, events = time.monotonic(), []
            try:
                for e, _ in post(body):
                    events.append(e)
            except Exception as exc:  # noqa: BLE001 - a failed request is a measured failure, never a crash
                events.append({"type": "error", "code": type(exc).__name__, "message": str(exc)[:200]})
            answer = next((e for e in events if e.get("type") == "answer"), {})
            card = next((w for w in answer.get("widgets") or [] if w.get("type") == "pagecheck"), None)
            finals = [e for e in events if e.get("type") == "canvas" and e.get("phase") == "final" and e.get("doc")]
            seconds = round(time.monotonic() - t0, 1)
            final = finals[-1]["doc"] if finals else doc
            files = (final.get("code") or {}).get("files") or []
            (shots / f"{case['id']}-final.html").write_text(next((f.get("text", "") for f in files), ""), "utf-8")
            # the judge's screenshots: the version the person gets, run once more on the same runner at both widths
            # (outside the turn, the same for both arms), looked at by a person, never by the model
            judge = []
            for w in (360, 1280):
                for _ in range(3):  # a runner busy for a moment: asked again
                    j = real_check(runner_cfg(url), final, (FRAME_HTML, FRAME_CSP), session=f"judge-{case['id']}",
                                   widths=(w,), shot=w, clicks=False)  # fmt: skip
                    if j.shot:
                        break
                    time.sleep(3)
                if j.shot:
                    (shots / f"{case['id']}-judge-{w}.png").write_bytes(base64.b64decode(j.shot))
                    judge.append(f"{case['id']}-judge-{w}.png")
            row = {"id": case["id"], "planted": case["defect"], "arm": args.arm,
                   "seconds": seconds,
                   "error": next((e.get("code") for e in events if e.get("type") == "error"), None),
                   "card": card, "rounds": (card or {}).get("rounds", 0), "checks": live["checks"],
                   "looks": live["looks"], "requests": live["requests"], "prompt_tokens": live["prompt_tokens"],
                   "completion_tokens": live["completion_tokens"], "event": live.get("event"),
                   "changed": next((f.get("text") for f in files), None) != case["files"][0]["text"],
                   "answer": str(answer.get("content") or "")[:300], "stop_reason": answer.get("stop_reason"),
                   "judge_shots": judge}  # fmt: skip
            rows.append(row)
            print(f"{args.arm} {case['id']}: {row['seconds']}s rounds={row['rounds']} requests={row['requests']} "
                  f"prompt_tokens={row['prompt_tokens']} looks={[x['defects'] for x in row['looks']]} "
                  f"status={(card or {}).get('status')} event={row['event']} error={row['error']}", flush=True)  # fmt: skip
            if args.json:
                Path(args.json).write_text(json.dumps({"arm": args.arm, "rows": rows}, ensure_ascii=False, indent=1),
                                           "utf-8")  # fmt: skip
    finally:
        pagecheck.check, pagecheck.look, llm_mod.CompletionsClient._post = real_check, real_look, real_post
        stop_runner(proc, work)
    return 0


if __name__ == "__main__":
    sys.exit(main())
