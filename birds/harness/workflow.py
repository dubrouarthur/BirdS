"""The harness runs a Studio agent's **déroulé** (docs/STUDIO_WORKFLOWS.md § 3): pure orchestration, no web, no model.

The model does one short typed task per step (``execute``, injected: the live model in
``birds/web/studio/workflow_web.py``, a script in the demo, a fake in the tests); the harness decides everything
else, deterministically:

- the **order** (the list), the **conditions** (``workflow.evaluate`` on a structured value an earlier step produced:
  skip, stop, or jump forward — never a loop), **for each** (≤ 10 items, 2 at a time, results concatenated in order);
- the **checks in code** after each step: the output's schema (table columns, restricted JSON Schema), an empty
  output, citations ``[n]`` that point to a passage really returned, and for a chart every figure present in its
  source step. A failed check gets **one** targeted correction (the errors are given back to the step), then the
  step fails plainly;
- the **budget**: tokens (``BIRD_STUDIO_WF_TOKENS``, 60 000), wall clock (6 min); past it the run stops cleanly and
  the steps left are « not run »;
- the **pause** at a human check: the run returns its state (``status: paused``); the web layer signs it, the person
  validates, corrects or stops, and ``run`` is called again with that state.

Events (``emit``): ``workflow`` (the list and each status), ``workflow_step`` (each change, the validated output
when done), ``workflow_done``. The pause event carries a signed token: the web layer sends it.
"""

from __future__ import annotations

import os
import re
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from typing import Any

from birds.web.studio import workflow as wf

STATUSES = ("pending", "running", "done", "skipped", "waiting", "failed", "not_run")


def _env_int(name: str, default: int) -> int:
    try:
        return max(1000, int(os.environ.get(name) or default))
    except ValueError:
        return default


@dataclass
class Limits:
    tokens: int = field(default_factory=lambda: _env_int("BIRD_STUDIO_WF_TOKENS", 60_000))
    seconds: float = 360.0
    each: int = wf.MAX_EACH
    parallel: int = 2


@dataclass
class Outcome:
    """What one step (or one item of a « for each ») gave: its value, before the harness checks it."""

    value: Any
    usage: dict = field(default_factory=dict)  # prompt_tokens, completion_tokens
    wh: float = 0.0
    flagged: bool = False  # a tool result or an input looked like orders to the assistant
    sources: int = 0  # passages returned to this step (citations [n] must stay within)
    tools: list[str] = field(default_factory=list)  # the tools called (≤ 3)


class StepError(Exception):
    def __init__(self, code: str, detail: str = ""):
        super().__init__(f"{code}: {detail}" if detail else code)
        self.code, self.detail = code, detail


@dataclass
class StepContext:
    step: dict
    index: int  # 0-based
    total: int
    inputs: dict  # the run's inputs: {id: text | [files]}
    outputs: dict  # earlier steps' validated outputs {sid: value}
    item: Any = None  # the current element of a « for each »
    item_index: tuple[int, int] | None = None  # (i, n)
    fix: list[str] | None = None  # the errors of the previous attempt (one targeted correction)
    flagged: bool = False  # an earlier step or an input was flagged: any write outside asks again


def new_state(run_id: str) -> dict:
    return {"run": run_id, "i": 0, "outputs": {}, "status": {}, "reasons": {}, "tokens": 0, "seconds": 0.0,
            "wh": 0.0, "flagged": False, "goto": None, "edited": [], "end": None, "metrics": {}}  # fmt: skip


def step_list(flow: dict, state: dict) -> list[dict]:
    return [{"id": s["id"], "title": s["title"], "kind": s["output"]["kind"], "check": s["check"]["kind"],
             "status": state["status"].get(s["id"], "pending"),
             **({"reason": state["reasons"][s["id"]]} if s["id"] in state["reasons"] else {})}
            for s in flow["steps"]]  # fmt: skip


# ---------------------------------------------------------------- checks in code

_NUM = re.compile(r"-?\d+(?:[.,]\d+)?")
_CITE = re.compile(r"\[(\d{1,3})\]")


def numbers_in(value) -> set[float]:
    """Every number a value holds (strings read too: « 12,5 % » → 12.5)."""
    out: set[float] = set()
    if isinstance(value, bool):
        return out
    if isinstance(value, (int, float)):
        out.add(round(float(value), 6))
    elif isinstance(value, str):
        for m in _NUM.findall(value.replace(" ", "").replace("\xa0", "")):
            try:
                out.add(round(float(m.replace(",", ".")), 6))
            except ValueError:
                pass
    elif isinstance(value, dict):
        for v in value.values():
            out |= numbers_in(v)
    elif isinstance(value, list):
        for v in value:
            out |= numbers_in(v)
    return out


def check_output(step: dict, value, outcome: Outcome, outputs: dict) -> tuple[Any, list[str]]:
    """(value after small repairs, errors). Empty errors: the output is kept."""
    kind = step["output"]["kind"]
    sch = wf.output_schema(step["output"])
    if sch is not None:
        if step.get("each") and kind == "json":
            items = value.get("items") if isinstance(value, dict) else None
            if not isinstance(items, list):
                return value, ["items: list expected"]
            items = [wf.coerce(v, sch) for v in items]
            errs = [e for i, v in enumerate(items) for e in (f"items[{i}].{x}" for x in wf.validate(v, sch))]
            return {"items": items}, errs[:20]
        value = wf.coerce(value, sch)
        errs = wf.validate(value, sch)
        if not errs and kind == "table" and not value.get("rows"):
            errs = ["rows: the table is empty"]
        if not errs and kind == "json" and all(v is None or v == "" for v in value.values()):  # an empty list is an answer
            errs = ["the output is empty"]
        return value, errs
    if kind == "text":
        if not isinstance(value, str) or not value.strip():
            return value, ["the text is empty"]
        bad = sorted({int(n) for n in _CITE.findall(value) if int(n) < 1 or int(n) > outcome.sources})
        if bad:
            return value, [f"citation [{n}] points to no passage returned ({outcome.sources} returned)" for n in bad[:5]]
        return value, []
    if kind in ("document", "deck"):
        doc = value.get("doc") if isinstance(value, dict) else None
        if not isinstance(doc, dict) or not doc.get("blocks"):
            return value, ["the document is empty"]
        return value, []
    if kind == "email":
        if not isinstance(value, dict) or not str(value.get("subject") or "").strip() or not str(value.get("body") or "").strip():
            return value, ["the email needs a subject and a body"]
        return value, []
    if kind == "sheet":
        if not isinstance(value, dict) or not value.get("columns") or not isinstance(value.get("rows"), list):
            return value, ["the sheet is empty"]
        return value, []
    if kind == "chart":
        if not isinstance(value, dict) or not value.get("labels") or not value.get("series"):
            return value, ["the chart has no data"]
        src = step["output"].get("from", "").split(":", 1)[-1]
        allowed = numbers_in(outputs.get(src))
        figures = {round(float(v), 6) for s in value["series"] for v in s.get("values") or []
                   if isinstance(v, (int, float)) and not isinstance(v, bool)}  # fmt: skip
        missing = sorted(figures - allowed)
        if missing:
            return value, [f"figure {m:g} is not in step {src}" for m in missing[:5]]
        return value, []
    return value, []


# ---------------------------------------------------------------- the run


def _items(step: dict, inputs: dict, outputs: dict, limit: int) -> list:
    each = step.get("each")
    if not each:
        return []
    if each.startswith("input:"):
        got = inputs.get(each[6:])
        items = got if isinstance(got, list) else [got] if got else []
    else:
        sid, fld = each[5:].split(".", 1)
        val = outputs.get(sid)
        items = val.get(fld) if isinstance(val, dict) else None
        items = items if isinstance(items, list) else []
    return items[:limit]


def _merge(step: dict, parts: list[Outcome]) -> Outcome:
    kind = step["output"]["kind"]
    if kind == "table":
        rows = [r for p in parts for r in ((p.value or {}).get("rows") or [] if isinstance(p.value, dict) else [])]
        value: Any = {"rows": rows[: wf.MAX_TABLE_ROWS]}
    elif kind == "json":
        value = {"items": [p.value for p in parts]}
    elif kind == "text":
        value = "\n\n".join(str(p.value or "") for p in parts)
    else:
        value = parts[-1].value if parts else None
    usage = {k: sum(int((p.usage or {}).get(k) or 0) for p in parts) for k in ("prompt_tokens", "completion_tokens")}
    return Outcome(value, usage, sum(p.wh for p in parts), any(p.flagged for p in parts), sum(p.sources for p in parts),
                   [t for p in parts for t in p.tools])  # fmt: skip


def _tokens(o: Outcome) -> int:
    return int((o.usage or {}).get("prompt_tokens") or 0) + int((o.usage or {}).get("completion_tokens") or 0)


def run(flow: dict, *, execute: Callable[[StepContext], Outcome], emit: Callable[[dict], None], inputs: dict,
        state: dict, limits: Limits | None = None, clock: Callable[[], float] = time.monotonic,
        cancel=None, lang: str = "fr") -> dict:  # fmt: skip
    """Run (or go on with) ``flow`` from ``state["i"]``. Returns the state, ``state["end"]`` one of: ``paused``
    (a human check: ``state["paused"]`` names the step), ``done``, ``stopped`` (a condition's « stop » or the
    person), ``failed`` (a step), ``budget`` (tokens or time). Never raises for a step's failure."""
    limits = limits or Limits()
    t0 = clock() - float(state.get("seconds") or 0.0)  # the run's working time, all turns together (the receipt)
    # the budget is this turn's (one request, one deadline): « Continuer » after a budget stop gets a fresh one and
    # goes on, instead of stopping again before its first step
    turn_t0, turn_tokens = clock(), int(state.get("tokens") or 0)
    steps = flow["steps"]
    total = len(steps)
    state["end"] = None
    state.pop("paused", None)
    emit({"type": "workflow", "run": state["run"], "steps": step_list(flow, state), "deliverable": list(flow["deliverable"])})

    def finish(end: str, from_index: int) -> dict:
        for s in steps[from_index:]:
            if state["status"].get(s["id"]) in (None, "pending", "running"):
                state["status"][s["id"]] = "not_run"
                emit({"type": "workflow_step", "run": state["run"], "id": s["id"], "status": "not_run"})
        state["end"] = end
        state["seconds"] = round(clock() - t0, 2)
        if end in ("done", "stopped", "failed", "budget"):
            emit({"type": "workflow_done", "run": state["run"], "end": end,
                  "deliverable": [d for d in flow["deliverable"] if state["status"].get(d) == "done"],
                  "ms": round(state["seconds"] * 1000), "wh": round(state["wh"], 4), "tokens": state["tokens"]})  # fmt: skip
        return state

    i = int(state.get("i") or 0)
    if state.pop("stop", False):  # « Arrêter le déroulé » at a pause
        return finish("stopped", i)
    while i < total:
        step = steps[i]
        sid = step["id"]
        if cancel is not None and cancel.is_set():
            return finish("stopped", i)
        goto = state.get("goto")
        if goto and goto != sid:
            state["status"][sid] = "skipped"
            state["reasons"][sid] = ("Sautée : la condition d'une étape précédente mène plus loin" if lang != "en"
                                     else "Skipped: an earlier condition jumps further")  # fmt: skip
            emit({"type": "workflow_step", "run": state["run"], "id": sid, "status": "skipped", "reason": state["reasons"][sid]})
            i += 1
            continue
        state["goto"] = None
        if not wf.evaluate(step.get("when"), state["outputs"]):
            other = step["when"].get("else", "skip")
            words = wf.when_words(step["when"], lang)
            state["status"][sid] = "skipped"
            state["reasons"][sid] = (f"Ignorée : la condition « {words} » n'est pas remplie" if lang != "en"
                                     else f"Skipped: the condition « {words} » is not met")  # fmt: skip
            emit({"type": "workflow_step", "run": state["run"], "id": sid, "status": "skipped", "reason": state["reasons"][sid]})
            if other == "stop":
                return finish("stopped", i + 1)
            if other.startswith("goto:"):
                state["goto"] = other[5:]
            i += 1
            continue
        if state["tokens"] - turn_tokens >= limits.tokens or clock() - turn_t0 >= limits.seconds:
            return finish("budget", i)
        state["status"][sid] = "running"
        emit({"type": "workflow_step", "run": state["run"], "id": sid, "status": "running"})
        started = clock()
        try:
            value, outcome = _do(step, i, total, flow, state, inputs, execute, emit, limits)
        except StepError as e:
            state["status"][sid] = "failed"
            state["reasons"][sid] = e.detail or e.code
            emit({"type": "workflow_step", "run": state["run"], "id": sid, "status": "failed", "code": e.code,
                  "reason": (e.detail or e.code)[:300], "ms": round((clock() - started) * 1000)})  # fmt: skip
            state["i"] = i
            return finish("failed", i + 1)
        ms = round((clock() - started) * 1000)
        state["outputs"][sid] = value
        state["status"][sid] = "done"
        state["flagged"] = state["flagged"] or outcome.flagged
        state["metrics"][sid] = {"ms": ms, "wh": round(outcome.wh, 4), "tokens": _tokens(outcome)}
        waits = step["check"]["kind"] == "human" or (state["flagged"] and step["check"].get("forced"))
        emit({"type": "workflow_step", "run": state["run"], "id": sid, "status": "waiting" if waits else "done", "ms": ms,
              "wh": round(outcome.wh, 4), "tokens": _tokens(outcome), "flagged": outcome.flagged,
              "output": {"kind": step["output"]["kind"], "value": value}})  # fmt: skip
        i += 1
        state["i"] = i
        if waits:
            state["status"][sid] = "waiting"
            state["paused"] = sid
            state["end"] = "paused"
            state["seconds"] = round(clock() - t0, 2)
            return state
    return finish("done", total)


def _do(step, i, total, flow, state, inputs, execute, emit, limits) -> tuple[Any, Outcome]:
    """One step: its items (for each), one targeted correction when a check fails, the budget counted."""

    def once(item=None, at=None) -> Outcome:
        ctx = StepContext(step, i, total, inputs, dict(state["outputs"]), item, at, None, state["flagged"])
        out = execute(ctx)
        _count(state, out)
        if step.get("each"):
            return out
        value, errs = check_output(step, out.value, out, state["outputs"])
        if not errs:
            out.value = value
            return out
        ctx.fix = errs
        again = execute(ctx)
        _count(state, again)
        value, errs = check_output(step, again.value, again, state["outputs"])
        if errs:
            raise StepError("check_failed", "; ".join(errs)[:300])
        again.value = value
        again.wh += out.wh
        again.usage = {k: int(out.usage.get(k) or 0) + int(again.usage.get(k) or 0) for k in ("prompt_tokens", "completion_tokens")}
        return again

    if not step.get("each"):
        out = once()
        return out.value, out
    items = _items(step, inputs, state["outputs"], limits.each)
    if not items:
        raise StepError("nothing_to_do", "aucun élément à traiter (no item to go through)")
    n = len(items)

    def one(k: int) -> Outcome:
        emit({"type": "workflow_step", "run": state["run"], "id": step["id"], "status": "running", "item": {"i": k + 1, "n": n}})
        got = once(items[k], (k + 1, n))
        sub = dict(step, each=None)  # each item checked as one output of the step's kind
        value, errs = check_output(sub, got.value, got, state["outputs"])
        if errs:
            ctx = StepContext(step, i, total, inputs, dict(state["outputs"]), items[k], (k + 1, n), errs, state["flagged"])
            got2 = execute(ctx)
            _count(state, got2)
            value, errs = check_output(sub, got2.value, got2, state["outputs"])
            if errs:
                raise StepError("check_failed", f"élément {k + 1} : " + "; ".join(errs)[:280])
            got = got2
        got.value = value
        return got

    with ThreadPoolExecutor(max_workers=max(1, limits.parallel)) as pool:
        parts = list(pool.map(one, range(n)))
    merged = _merge(step, parts)
    value, errs = check_output(step, merged.value, merged, state["outputs"])
    if errs:
        raise StepError("check_failed", "; ".join(errs)[:300])
    merged.value = value
    return value, merged


def _count(state: dict, out: Outcome) -> None:
    state["tokens"] += _tokens(out)
    state["wh"] = round(state["wh"] + float(out.wh or 0.0), 6)


def apply_decision(flow: dict, state: dict, decision: str, edited=None) -> list[str]:
    """The person's answer at a pause: ``ok`` (goes on), ``edit`` (the corrected output replaces the step's, checked
    by its schema; returns the errors if it does not hold), ``stop``. The state is then given back to ``run``."""
    sid = state.get("paused") or next((k for k, v in state["status"].items() if v == "waiting"), None)
    step = next((s for s in flow["steps"] if s["id"] == sid), None)
    if step is None and state.get("end") == "budget" and decision in ("ok", "stop"):
        # « Continuer » after the turn's budget: the steps left run again from where it stopped (or it stops)
        for s in flow["steps"][int(state.get("i") or 0) :]:
            if state["status"].get(s["id"]) == "not_run":
                state["status"][s["id"]] = "pending"
        if decision == "stop":
            state["stop"] = True
        return []
    if step is None:
        return ["no step is waiting"]
    if decision == "edit":
        value, errs = check_output(step, edited, Outcome(edited, sources=10**6), state["outputs"])
        if errs:
            return errs
        state["outputs"][sid] = value
        state["edited"] = list(dict.fromkeys([*state.get("edited", []), sid]))
    state["status"][sid] = "done"
    state.pop("paused", None)
    if decision == "stop":
        state["stop"] = True
    return []
