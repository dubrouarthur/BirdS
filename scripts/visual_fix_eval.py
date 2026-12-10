"""Live measure of the screenshots the model looks at (pagecheck.look, ToolResult images), before / after, on the fixed
page set of evals/visual_fix (ten pages with one visual defect each, four clean ones).

Each page is opened in the code canvas and the same small edit is asked (evals/visual_fix ASK) through the app's real
pipeline (/api/chat with the page as the canvas): the edit, then the automatic page check on a real Bird Runner (this
machine's, started here with its Chromium) and its fix rounds. « before »: ``BIRD_PAGECHECK_LOOK=0`` (the text facts
alone, as on 10/12/2026); « after »: the model looks at the screenshots (360 px, 360 px dark, 1280 px) and the fix
round sees them. Every page, first and last, is then judged by scripts/code_check.cjs in the real preview frame of a
running Bird (``--frame``): contrast AA in light and dark, spacing, typography, design rubric. Nothing by eye.

    BIRD_BASE_URL=https://…/v1 BIRD_MODEL=bird-35b-fast BIRD_SERVED_MODEL=bird-35b-fast BIRD_API_KEY=… \\
      .venv/bin/python scripts/visual_fix_eval.py --frame http://127.0.0.1:9377/ --arm after --out out/vf-after.json
"""

from __future__ import annotations

import argparse
import json
import os
import random
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

TOKEN = "visual-fix-eval-" + f"{random.getrandbits(64):016x}"
CHROMIUM = next((p for p in (os.environ.get("BIRD_TEST_CHROMIUM", ""), "/usr/bin/chromium",
                             "/opt/pw-browsers/chromium_headless_shell-1243/chrome-headless-shell-linux64/"
                             "chrome-headless-shell") if p and os.path.exists(p)), "")  # fmt: skip
PLAYWRIGHT = next((p for p in (str(ROOT / "deploy/runner/node_modules/playwright-core"),
                               "/opt/node-tools/node_modules/playwright-core") if os.path.exists(p)), "")  # fmt: skip


def start_runner() -> tuple[subprocess.Popen, str, Path]:
    """Bird Runner on a local port, with this machine's Chromium (the same service as the deployed one)."""
    work = Path(tempfile.mkdtemp(prefix="bird-vf-runner-", dir="/var/tmp" if os.path.isdir("/var/tmp") else None))
    os.chmod(work, 0o711)
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    env = {"PATH": os.environ.get("PATH", ""), "RUNNER_TOKEN": TOKEN, "RUNNER_WORK": str(work), "PORT": str(port),
           "RUNNER_CONCURRENCY": "2", "RUNNER_UID_BASE": str(500000 + random.randrange(0, 40) * 1000),
           "RUNNER_UID_POOL": "1000", "RUNNER_CHROMIUM": CHROMIUM, "RUNNER_PLAYWRIGHT": PLAYWRIGHT,
           "RUNNER_CHECKS_PER_MIN": "30"}  # fmt: skip
    p = subprocess.Popen([sys.executable, "-I", str(ROOT / "deploy/runner/runner.py")], env=env,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)  # fmt: skip
    url = f"http://127.0.0.1:{port}"
    import httpx

    for _ in range(100):
        try:
            if httpx.get(url + "/healthz", timeout=1).json().get("browser"):
                return p, url, work
        except (httpx.HTTPError, ValueError):
            time.sleep(0.1)
    p.kill()
    raise SystemExit("the local runner did not start with a browser")


def judge(frame: str, rows: list[dict]) -> dict:
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8") as f:
        json.dump(rows, f)
        name = f.name
    try:
        out = subprocess.run(["node", str(ROOT / "scripts" / "code_check.cjs"), frame, name], capture_output=True,
                             text=True, timeout=900, check=True).stdout  # fmt: skip
    finally:
        os.unlink(name)
    return {r["id"]: r for r in json.loads(out)}


def criteria(r: dict) -> dict:
    """The four visual criteria of a judged page (code_check.cjs), and its scores."""
    c = r.get("contrast") or {}
    rub = r.get("rubric") or {}
    return {"contrast_light": (c.get("light") or 0) >= 0.9, "contrast_dark": (c.get("dark") or 0) >= 0.9,
            "spacing": bool(rub.get("spacing")), "typography": bool(rub.get("typography")),
            "responsive": bool(r.get("responsive")), "renders": bool(r.get("renders")),
            "js_errors": len(r.get("errors") or []), "design": r.get("design"), "access": r.get("a11yScore")}  # fmt: skip


def chat(client, ask: str, canvas: dict) -> dict:
    body = {"messages": [{"role": "user", "content": ask}], "lang": "fr", "canvas": canvas}
    t0 = time.monotonic()
    r = client.post("/api/chat", json=body)
    events = [json.loads(f[6:]) for f in r.text.split("\n\n") if f.startswith("data: ")]
    finals = [e for e in events if e.get("type") == "canvas" and e.get("phase") == "final"]
    answer = next((e for e in events if e.get("type") == "answer"), {})
    usage = next((e for e in events if e.get("type") == "usage"), {})
    card = next((w for w in answer.get("widgets") or [] if w.get("type") == "pagecheck"), None)
    steps = [s.get("tool") for s in events if s.get("type") == "step" and s.get("status") != "running"]
    return {"seconds": round(time.monotonic() - t0, 1), "doc": finals[-1]["doc"] if finals else None,
            "card": card, "steps": steps, "answer": str(answer.get("content") or "")[:300],
            "tokens": [usage.get("prompt_tokens"), usage.get("completion_tokens")],
            "error": next((e for e in events if e.get("type") == "error"), None)}  # fmt: skip


def main() -> int:
    from fastapi.testclient import TestClient

    from evals.visual_fix.cases import ASK, CASES

    ap = argparse.ArgumentParser()
    ap.add_argument("--frame", required=True, help="a running Bird server whose /canvas/frame runs the pages")
    ap.add_argument("--arm", choices=("before", "after"), required=True)
    ap.add_argument("--out", default="")
    ap.add_argument("--only", default="")
    a = ap.parse_args()
    if not os.environ.get("BIRD_BASE_URL"):
        print("set BIRD_BASE_URL, BIRD_MODEL, BIRD_SERVED_MODEL: this script measures the real model")
        return 2
    os.environ["BIRD_PAGECHECK_LOOK"] = "1" if a.arm == "after" else "0"
    os.environ.setdefault("BIRD_RATE_LIMIT", "0")
    only = {x for x in a.only.split(",") if x}
    cases = [c for c in CASES if not only or c["id"] in only]
    proc, url, work = start_runner()
    os.environ["BIRD_RUNNER_URL"], os.environ["BIRD_RUNNER_TOKEN"] = url, TOKEN
    from birds.web.entry import create_app_from_env

    docs = {c["id"]: {"kind": "code", "title": c["id"], "code": {"files": [
        {"name": "index.html", "lang": "html", "text": c["html"]}]}} for c in cases}  # fmt: skip
    first = judge(a.frame, [{"id": k, "doc": d} for k, d in docs.items()])
    rows = []
    try:
        with TestClient(create_app_from_env()) as client:
            for c in cases:
                got = chat(client, ASK, {"aid": "vf-" + c["id"], "version": 1, "doc": docs[c["id"]], "open": True})
                row = {"id": c["id"], "defect": c["defect"], "arm": a.arm, "first": criteria(first[c["id"]]),
                       **{k: got[k] for k in got if k != "doc"}, "edited": bool(got["doc"])}  # fmt: skip
                if got["doc"]:
                    last = judge(a.frame, [{"id": c["id"], "doc": got["doc"]}])[c["id"]]
                    row["last"] = criteria(last)
                    row["files"] = (got["doc"].get("code") or {}).get("files")
                    row["contact"] = "contact@exemple.fr" in json.dumps(got["doc"], ensure_ascii=False)
                rows.append(row)
                print(json.dumps({k: row.get(k) for k in ("id", "defect", "seconds", "steps", "edited", "contact")}
                                 | {"rounds": (row.get("card") or {}).get("rounds"),
                                    "looked": (row.get("card") or {}).get("looked"),
                                    "fixed": fixed(row), "design": [row["first"]["design"],
                                                                    (row.get("last") or {}).get("design")]},
                                 ensure_ascii=False), flush=True)  # fmt: skip
                if a.out:
                    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
                    Path(a.out).write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
    finally:
        proc.kill()
        proc.wait()
        shutil.rmtree(work, ignore_errors=True)
    print(json.dumps(summary(rows), ensure_ascii=False, indent=1))
    return 0


def fixed(row: dict) -> bool | None:
    """The page's one defect is gone at the end (its criterion passes) and nothing else broke; None: a clean page."""
    if row.get("defect") is None:
        return None
    last = row.get("last")
    if not last:
        return False
    before = row["first"]
    kept = all(last[k] or not before[k] for k in ("contrast_light", "contrast_dark", "spacing", "typography"))
    return bool(last[row["defect"]]) and kept and last["renders"] and last["js_errors"] <= before["js_errors"]


def summary(rows: list[dict]) -> dict:
    bad = [r for r in rows if r.get("defect")]
    clean = [r for r in rows if not r.get("defect")]
    last = [r.get("last") or r["first"] for r in rows]

    def mean(xs):
        xs = [x for x in xs if x is not None]
        return round(sum(xs) / len(xs), 2) if xs else None

    return {
        "pages": len(rows),
        "visual_defect_fixed_within_2_rounds": f"{sum(bool(fixed(r)) for r in bad)}/{len(bad)}",
        "clean_pages_kept_clean": f"{sum(all((r.get('last') or r['first'])[k] for k in ('contrast_light', 'contrast_dark', 'spacing', 'typography')) for r in clean)}/{len(clean)}",
        "design_first_mean": mean(r["first"]["design"] for r in rows),
        "design_last_mean": mean(x["design"] for x in last),
        "access_first_mean": mean(r["first"]["access"] for r in rows),
        "access_last_mean": mean(x["access"] for x in last),
        "visual_criteria_passed_last": f"{sum(sum(x[k] for k in ('contrast_light', 'contrast_dark', 'spacing', 'typography')) for x in last)}/{4 * len(rows)}",
        "edit_applied": f"{sum(bool(r.get('contact')) for r in rows)}/{len(rows)}",
        "fix_rounds": sum(int((r.get("card") or {}).get("rounds") or 0) for r in rows),
        "looks": sum(r.get("steps", []).count("look_page") for r in rows),
        "seconds_mean": mean(r.get("seconds") for r in rows),
        "seconds_max": max((r.get("seconds") or 0 for r in rows), default=None),
    }  # fmt: skip


if __name__ == "__main__":
    raise SystemExit(main())
