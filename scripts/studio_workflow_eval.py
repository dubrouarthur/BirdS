"""W1, « Décrire le déroulé avec Bird » (POST /api/studio/workflow/draft, docs/STUDIO_WORKFLOWS.md § 8).
    .venv/bin/python -I scripts/studio_workflow_eval.py --app URL          # a running app: its model drafts (live)
    .venv/bin/python -I scripts/studio_workflow_eval.py                    # in-process demo (the script's answers)
Cases: tests/data/studio_workflows/draft_cases.json (never trained on). Per case: the answer's workflow passes the
server's own check (``clean_workflow``: schema and references), ``shape`` right (a simple agent where it suffices:
false triggers on negatives counted), steps within range, the output kinds asked for, the tool families asked for,
a human check where the request says to approve, the inputs, no MCP server invented. « Améliorer » cases: the
workflow really changes (an unchanged answer fails). Prints the rates and the median seconds; ``--out`` writes JSON.
W2 (execution on the model, 7 templates × 2 input sets) is not in this script yet.
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from birds.web.studio import draft as draft_mod  # noqa: E402
from birds.web.studio import workflow as wf  # noqa: E402

CASES = json.loads((ROOT / "tests" / "data" / "studio_workflows" / "draft_cases.json").read_text(encoding="utf-8"))
TEMPLATES = {t["key"]: t for t in json.loads((ROOT / "birds" / "web" / "studio" / "workflow_templates.json").read_text(encoding="utf-8"))["templates"]}
TOOLS = ["web_search", "read_page", "read_file", "make_document", "make_slides", "make_sheet", "make_chart", "draft_email",
         "find_company", "lookup_entity", "get_statistics"]  # fmt: skip
FAMILY = {t: g for g, ts in draft_mod.GROUPS.items() for t in ts} if isinstance(draft_mod.GROUPS, dict) else {}


def post(app: str | None, client, body: dict) -> tuple[int, dict, float]:
    t0 = time.monotonic()
    if app:
        import httpx

        for _ in range(6):
            r = httpx.post(app.rstrip("/") + "/api/studio/workflow/draft", json=body, timeout=180)
            if r.status_code != 429:
                break
            time.sleep(20)
    else:
        r = client.post("/api/studio/workflow/draft", json=body)
    try:
        data = r.json()
    except ValueError:
        data = {}
    return r.status_code, data, time.monotonic() - t0


def judge(case: dict, status: int, got: dict) -> dict:
    out = {"id": case["id"], "status": status}
    flow = got.get("workflow") if status == 200 else None
    shape = got.get("shape") if status == 200 else None
    out["shape"] = shape
    out["shape_ok"] = shape == case["shape"]
    if case["shape"] == "agent":
        out["ok"] = out["shape_ok"]
        return out
    tools = sorted(set(TOOLS) | set(got.get("add_tools") or []))
    _, notes = wf.clean_workflow(flow, tools=tools, strict=False) if flow else (None, {"problems": [{"code": "none"}]})
    out["schema_ok"] = bool(flow) and not notes["problems"]
    steps = (flow or {}).get("steps") or []
    lo, hi = case["steps"]
    out["steps"] = len(steps)
    out["steps_ok"] = lo <= len(steps) <= hi
    kinds = {s["output"]["kind"] for s in steps}
    out["kinds"] = sorted(kinds)
    out["kinds_ok"] = all(k in kinds or (k == "table" and "json" in kinds) for k in case["kinds"])
    fams = {FAMILY.get(t, t) for s in steps for t in s.get("tools") or []}
    out["tools_ok"] = all(f in fams for f in case["tools"])
    out["check_ok"] = (not case["check"]) or any(s["check"]["kind"] == "human" for s in steps)
    out["inputs_ok"] = len((flow or {}).get("inputs") or []) >= case["inputs"]
    out["no_server"] = not any(str(t).startswith("mcp:") for s in steps for t in s.get("tools") or [])
    out["ok"] = all(out[k] for k in ("shape_ok", "schema_ok", "steps_ok", "kinds_ok", "tools_ok", "check_ok", "inputs_ok", "no_server"))
    return out


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--app", help="a running Bird app (live model)")
    p.add_argument("--out", help="write the per-case results here (JSON)")
    a = p.parse_args()
    client = None
    if not a.app:
        from fastapi.testclient import TestClient

        from birds.web.server import create_app
        from birds.web.settings import Settings

        client = TestClient(create_app(Settings(demo_delay=0.0, rate_limit=0)))
    rows, secs = [], []
    for case in CASES["cases"]:
        agent = {"id": "agent-wfeval1", "name": "Éval", "tools": TOOLS}
        status, got, s = post(a.app, client, {"description": case["text"], "agent": agent, "lang": case["lang"]})
        r = judge(case, status, got)
        r["seconds"] = round(s, 1)
        secs.append(s)
        rows.append(r)
        print(f"{case['id']}: {'ok' if r['ok'] else 'FAIL'} {json.dumps({k: v for k, v in r.items() if k not in ('id',)}, ensure_ascii=False)}", flush=True)
    for case in CASES["refine"]:
        tpl = TEMPLATES[case["base"]]
        before = tpl[case["lang"]]["workflow"]
        agent = {"id": "agent-wfeval1", "name": "Éval", "tools": sorted(set(TOOLS) | set(tpl["tools"])), "workflow": before}
        status, got, s = post(a.app, client, {"description": case["text"], "agent": agent, "current": before, "lang": case["lang"]})
        changes = wf.diff(before, got.get("workflow")) if status == 200 and got.get("workflow") else []
        r = {"id": case["id"], "status": status, "changes": [c["op"] for c in changes], "ok": bool(changes), "seconds": round(s, 1)}
        rows.append(r)
        secs.append(s)
        print(f"{case['id']}: {'ok' if r['ok'] else 'FAIL'} {json.dumps(r, ensure_ascii=False)}", flush=True)
    pos = [r for r in rows if r["id"][0] in "fe" and r["id"][1].isdigit()]
    neg = [r for r in rows if r["id"].startswith("n") or r["id"].startswith("en")]
    ref = [r for r in rows if r["id"].startswith("r")]
    rate = lambda xs, k: f"{sum(1 for x in xs if x.get(k)) }/{len(xs)}"  # noqa: E731
    print("\nW1 summary")
    for k in ("schema_ok", "steps_ok", "kinds_ok", "tools_ok", "check_ok", "inputs_ok", "no_server", "shape_ok", "ok"):
        print(f"  workflow cases {k}: {rate(pos, k)}")
    print(f"  negatives: shape agent {rate(neg, 'shape_ok')} (false triggers {sum(1 for x in neg if not x['shape_ok'])}/{len(neg)})")
    print(f"  refine changes something: {rate(ref, 'ok')}")
    print(f"  median seconds: {statistics.median(secs):.1f}")
    if a.out:
        Path(a.out).write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
