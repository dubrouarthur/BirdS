"""Live measure of multi-turn code work (owner, 11/12/2026: « en multi turn le code n'avance pas bien », « souvent
Bird code tout dans un seul html c'est bizarre »): fixed journeys of several requests on the SAME project
(``evals/multiturn_code/journeys.json``), sent turn after turn as the page sends them, through the real canvas turn.

    BIRD_BASE_URL=https://…/v1 BIRD_MODEL=bird-35b-fast BIRD_API_KEY=… \\
    BIRD_RUNNER_URL=http://127.0.0.1:9641 BIRD_RUNNER_TOKEN=… \\
      .venv/bin/python scripts/multiturn_code_eval.py --tag before1 --out out/multiturn [--only gta]

Each turn goes where the product sends it:

- the first one is a new code request (``canvas_web._run_canvas`` with a « create » plan, as
  scripts/project_create_eval.py: ``canvas_work.run_new``);
- the next ones carry the canvas as the browser holds it (the document, its version, the project reference updated
  from the « project » event) and the conversation as the browser keeps it (each answer with its turn memo, through
  ``history.window``); the turn's plan is the product's own (``canvas_web.plan_for``: the router reads edit | new |
  none on the open page), and a « patch » runs the work loop on the project (``canvas_work.run_work``);
- a segment that pauses (« continue ») is carried on at once, as the page does.

What is recorded per turn is the harness's, never the model's: the plan, tool calls, edits sent and refused, reads,
page checks and the last one's first line, tokens in and out, seconds, whether a new version was delivered, the
files (count, lines, the largest), and OUR checks of the delivered page (scripts/multiturn_probe.cjs, in the preview
frame): JavaScript errors at load and the journey's probes of this turn and of every earlier turn (a feature lost
later is seen). ``--trace`` keeps every tool call with the text the model got, and each turn's last prompt.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
ROOT = Path(__file__).resolve().parents[1]
JOURNEYS = ROOT / "evals" / "multiturn_code" / "journeys.json"
WEB_EXT = ("html", "css", "js", "mjs", "json")


def lines_of(text: str) -> int:
    return text.count("\n") + (0 if text.endswith("\n") else 1) if text else 0


def shape(files: dict[str, str]) -> dict:
    code = {k: v for k, v in files.items() if k.rsplit(".", 1)[-1].lower() in WEB_EXT}
    big = max(code.items(), key=lambda kv: lines_of(kv[1]), default=("", ""))
    return {"files": len(files), "code_files": len(code), "lines": sum(lines_of(v) for v in code.values()),
            "biggest": [big[0], lines_of(big[1])], "js_files": sum(k.endswith((".js", ".mjs")) for k in files),
            "css_files": sum(k.endswith(".css") for k in files), "names": sorted(files)[:30]}  # fmt: skip


def probe(doc: dict, probes: list[dict], shots: Path | None) -> dict:
    from birds.web import canvas_web

    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8") as f:
        json.dump({"frame": {"html": canvas_web.FRAME_HTML, "csp": canvas_web.FRAME_CSP}, "doc": doc,
                   "probes": probes, **({"shots": str(shots)} if shots else {})}, f)  # fmt: skip
        name = f.name
    try:
        out = subprocess.run(["node", str(ROOT / "scripts" / "multiturn_probe.cjs"), name], capture_output=True,
                             text=True, timeout=240, check=False)  # fmt: skip
        return json.loads(out.stdout.strip().splitlines()[-1]) if out.stdout.strip() else \
            {"ok": False, "error": out.stderr[-400:]}  # fmt: skip
    except Exception as e:  # noqa: BLE001 - a probe that fails is a result
        return {"ok": False, "error": f"{type(e).__name__}: {e}"[:400]}
    finally:
        os.unlink(name)


class Trace:
    """Every tool call (arguments, decision, error, the text the model got) and each generation's prompt size."""

    def __init__(self, folder: Path | None):
        self.folder, self.rows, self.turn, self.t0 = folder, [], 0, time.monotonic()
        if folder is None:
            return
        from birds.harness import CompletionsClient, extras

        orig, gen = extras.call, CompletionsClient.generate
        me = self

        def call(agent, tool, raw_args, g, run, ctx, forced, pre_notes=None):
            step, result = orig(agent, tool, raw_args, g, run, ctx, forced, pre_notes=pre_notes)
            me.rows.append({"turn": me.turn, "t": round(time.monotonic() - me.t0, 1), "tool": tool.name,
                            "args": raw_args, "error": step.error, "result": str(result)[:4000]})  # fmt: skip
            return step, result

        def generate(self, prompt, *a, **k):
            text = str(prompt)
            (folder / f"turn{me.turn}_last_prompt.txt").write_text(text, encoding="utf-8")
            out = gen(self, prompt, *a, **k)
            me.rows.append({"turn": me.turn, "t": round(time.monotonic() - me.t0, 1), "generation": True,
                            "prompt_chars": len(text), "completion_tokens": (out or {}).get("completion_tokens"),
                            "prompt_tokens": (out or {}).get("prompt_tokens")})  # fmt: skip
            return out

        extras.call, CompletionsClient.generate = call, generate

    def save(self):
        if self.folder is not None:
            with open(self.folder / "calls.jsonl", "w", encoding="utf-8") as f:
                for r in self.rows:
                    f.write(json.dumps(r, ensure_ascii=False, default=str) + "\n")


def run_turn(agent, k: int, ask: str, held: dict, convo: list[dict], events: list[dict]):
    """One request as the page sends it; (run, plan mode, segments, seconds, steps, usage)."""
    from birds.canvas import turn
    from birds.harness import history as hist
    from birds.web import canvas_web, canvas_work
    from birds.web.backends import ChatRequest, RunContext

    def ctx_now():
        return RunContext(events.append, threading.Event(), lambda payload: json.dumps(payload),
                          time.monotonic() + 280.0)  # fmt: skip

    kept, _summary, _ = hist.window(convo, 6000, lang="fr")
    canvas = None
    if held.get("doc"):
        canvas = canvas_web.canvas_in({"aid": held["aid"], "version": held["version"], "doc": held["doc"],
                                       "open": True, "project": held.get("project")})  # fmt: skip
        if canvas is None:
            raise ValueError("the canvas the browser would send did not validate")
    req = ChatRequest(messages=[*convo, {"role": "user", "content": ask}], lang="fr", canvas=canvas)
    t0 = time.monotonic()
    if canvas is None:
        p = turn.Plan(mode="create", kind="code", aid=turn.new_aid())
    else:
        p = canvas_web.plan_for(req, ask, "fr", True, attached=False, agent=agent, history=kept)
        if p is None:
            return None, "none", 0, round(time.monotonic() - t0, 1), [], []
    steps, usage, segments = [], [], 1
    run = canvas_web._run_canvas(agent, p, req, ctx_now(), user_sent=ask, words=ask, system=None, history=kept,
                                 lang="fr", mode="server")  # fmt: skip
    steps += list(run.steps or [])
    usage += list(run.usage or [])
    while run.stop_reason in ("continue", "confirm") and segments < 12:
        segments += 1
        run = canvas_work.resume_work(agent, json.loads(json.dumps(run.state)), True, ctx_now())
        steps += list(run.steps or [])
        usage += list(run.usage or [])
    return run, p.mode, segments, round(time.monotonic() - t0, 1), steps, usage


def memo_of(run) -> str:
    from birds.harness import history as hist
    from birds.web import canvas_web

    m = hist.memo("fr", [{"tool": s.tool, "arguments": s.arguments} for s in run.steps or [] if not s.error], [], [],
                  None)  # fmt: skip
    return canvas_web.memo_with_canvas(m, run, "fr")


def run_journey(journey: dict, tag: str, out: Path, trace: Trace, shots: bool) -> dict:
    from project_create_eval import make_agent

    from birds.web import codegit_web

    tmp = Path(tempfile.mkdtemp(prefix=f"multiturn-{journey['id']}-"))
    store = codegit_web.Store(tmp / "p", b"e" * 32)
    codegit_web.STORE = store
    agent = make_agent(tmp)
    held: dict = {}
    convo: list[dict] = []
    rows, all_probes = [], []
    for k, t in enumerate(journey["turns"], 1):
        trace.turn = k
        events: list[dict] = []
        err = ""
        try:
            run, mode, segments, seconds, steps, usage = run_turn(agent, k, t["ask"], held, convo, events)
        except Exception as e:  # noqa: BLE001 - a turn that crashes is a result
            run, mode, segments, seconds, steps, usage = None, "crash", 0, 0.0, [], []
            err = f"{type(e).__name__}: {str(e)[:300]}"
        delivered = False
        if run is not None and getattr(run, "canvas", None) and run.canvas.get("doc"):
            c = run.canvas
            delivered = c.get("aid") == held.get("aid") and int(c.get("version") or 0) > int(held.get("version") or 0) \
                if held else True  # fmt: skip
            held = {"aid": c.get("aid"), "version": int(c.get("version") or 1), "doc": c["doc"],
                    "project": c.get("project") or held.get("project")}  # fmt: skip
        for ev in events:  # the browser follows the project's head from the « project » event
            if ev.get("type") == "project" and held.get("project") and ev.get("id") == held["project"].get("id"):
                held["project"] = {**held["project"], "head": ev.get("head")}
        files: dict[str, str] = {}
        if held.get("project"):
            try:
                files = {n: b.decode("utf-8", "replace") for n, b in store.open(held["project"]["id"]).files_at().items()}
            except Exception:  # noqa: BLE001
                files = {}
        names = [s.tool for s in steps]
        checks = [s for s in steps if s.tool == "check_page"]
        all_probes += [{**p, "turn": k} for p in t.get("probes") or []]
        page = probe(held["doc"], all_probes, (out / tag / journey["id"] / f"t{k}") if shots else None) \
            if held.get("doc") else {"ok": False, "error": "no page"}  # fmt: skip
        blob = "\n".join(files.values())
        row = {"turn": k, "ask": t["ask"], "plan": mode, "segments": segments, "seconds": seconds, "error": err,
               "stop": getattr(run, "stop_reason", None), "delivered": delivered, "version": held.get("version"),
               "tool_calls": len(names), "edits": names.count("project_edit"),
               "edits_failed": sum(s.tool == "project_edit" and bool(s.error) for s in steps),
               "writes": names.count("project_write"), "reads": names.count("project_read"),
               "runs": names.count("project_run"), "check_page": len(checks),
               "last_check": (checks[-1].result or checks[-1].error or "")[:200] if checks else "",
               "generations": len(usage),
               "tokens_in": sum(int(u.get("prompt_tokens") or 0) for u in usage),
               "tokens_out": sum(int(u.get("completion_tokens") or 0) for u in usage),
               "max_prompt": max((int(u.get("prompt_tokens") or 0) for u in usage), default=0),
               **shape(files),
               "code": {n: bool(re.search(rx, blob, re.I | re.S)) for n, rx in (t.get("code") or {}).items()},
               "load_errors": (page.get("load") or {}).get("errors"), "probe_error": page.get("error"),
               "probes": [{"name": p["name"], "turn": p.get("turn"), "ok": p["ok"]} for p in page.get("probes") or []],
               "probe_values": [{"name": p["name"], "v": {k2: v2 for k2, v2 in p["v"].items() if k2 != "text"}}
                                for p in page.get("probes") or []],
               "steps": [[s.tool, (str(s.error)[:100] if s.error else None)] for s in steps][:120],
               "answer": (getattr(run, "answer", "") or "")[:1200]}  # fmt: skip
        mine = [p for p in row["probes"] if p["turn"] == k]
        row["satisfied"] = bool(mine) and all(p["ok"] for p in mine)
        row["kept"] = all(p["ok"] for p in row["probes"] if p["turn"] < k)
        rows.append(row)
        print(json.dumps({k2: row[k2] for k2 in ("turn", "plan", "seconds", "stop", "delivered", "tool_calls", "edits",
                                                  "edits_failed", "check_page", "tokens_in", "files", "biggest",
                                                  "load_errors", "satisfied", "kept", "probes", "error")},
                         ensure_ascii=False), flush=True)  # fmt: skip
        keep = out / tag / journey["id"] / f"t{k}" / "files"
        if held.get("doc"):
            keep.parent.mkdir(parents=True, exist_ok=True)
            (keep.parent / "doc.json").write_text(json.dumps(held["doc"], ensure_ascii=False), encoding="utf-8")
        for name, text in files.items():
            f = keep / name
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text(text, encoding="utf-8")
        convo.append({"role": "user", "content": t["ask"]})
        if run is not None and (run.answer or "").strip():
            convo.append({"role": "assistant", "content": run.answer, "memo": memo_of(run)})
        else:
            convo.pop()  # a request that never got an answer is not history (app.js)
        trace.save()
    return {"id": journey["id"], "tag": tag, "turns": rows}


def reprobe(a) -> int:
    """Our probes again on the pages a run kept (after a probe was corrected): no model call."""
    data = json.loads(JOURNEYS.read_text(encoding="utf-8"))
    for journey in data["journeys"]:
        saved = a.out / f"{a.tag}-{journey['id']}.json"
        if not saved.exists():
            continue
        result = json.loads(saved.read_text(encoding="utf-8"))
        probes: list[dict] = []
        for k, t in enumerate(journey["turns"], 1):
            probes += [{**p, "turn": k} for p in t.get("probes") or []]
            doc_file = a.out / a.tag / journey["id"] / f"t{k}" / "doc.json"
            row = next((r for r in result["turns"] if r["turn"] == k), None)
            if row is None or not doc_file.exists():
                continue
            page = probe(json.loads(doc_file.read_text(encoding="utf-8")), probes, None)
            row["load_errors"] = (page.get("load") or {}).get("errors")
            row["probes"] = [{"name": p["name"], "turn": p.get("turn"), "ok": p["ok"]} for p in page.get("probes") or []]
            row["probe_values"] = [{"name": p["name"], "v": {k2: v2 for k2, v2 in p["v"].items() if k2 != "text"}}
                                   for p in page.get("probes") or []]  # fmt: skip
            mine = [p for p in row["probes"] if p["turn"] == k]
            row["satisfied"] = bool(mine) and all(p["ok"] for p in mine)
            row["kept"] = all(p["ok"] for p in row["probes"] if p["turn"] < k)
            print(json.dumps({"journey": journey["id"], "turn": k, "satisfied": row["satisfied"], "kept": row["kept"],
                              "probes": row["probes"]}, ensure_ascii=False), flush=True)  # fmt: skip
        saved.write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--tag", required=True)
    ap.add_argument("--out", type=Path, default=ROOT / "out" / "multiturn")
    ap.add_argument("--only", default="")
    ap.add_argument("--trace", action="store_true", help="keep every tool call and each turn's last prompt")
    ap.add_argument("--shots", action="store_true", help="screenshots of each probe")
    ap.add_argument("--reprobe", action="store_true", help="replay our probes on the pages kept under --tag")
    a = ap.parse_args()
    if a.reprobe:
        return reprobe(a)
    for key in ("BIRD_BASE_URL", "BIRD_RUNNER_URL", "BIRD_RUNNER_TOKEN"):
        if not os.environ.get(key):
            print(f"{key} is not set")
            return 2
    data = json.loads(JOURNEYS.read_text(encoding="utf-8"))
    only = {x for x in a.only.split(",") if x}
    for journey in data["journeys"]:
        if only and journey["id"] not in only:
            continue
        folder = a.out / a.tag / journey["id"]
        folder.mkdir(parents=True, exist_ok=True)
        trace = Trace(folder if a.trace else None)
        result = run_journey(journey, a.tag, a.out, trace, a.shots)
        (a.out / f"{a.tag}-{journey['id']}.json").write_text(json.dumps(result, ensure_ascii=False, indent=1),
                                                              encoding="utf-8")  # fmt: skip
    return 0


if __name__ == "__main__":
    sys.exit(main())
