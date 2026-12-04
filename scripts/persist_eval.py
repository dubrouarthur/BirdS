"""Persistence eval: does Bird try again before « je n'ai rien trouvé » (birds/harness/persist.py)?

    .venv/bin/python -I scripts/persist_eval.py --arm scripted            # table + metrics
    .venv/bin/python -I scripts/persist_eval.py --arm scripted --json out.json
    PYTHONPATH=/path/to/base/checkout .venv/bin/python scripts/persist_eval.py   # the "before" numbers

Offline. The fixed set (bench/persist_eval/cases.json, 48 cases) gives each case a recorded world: a search keyed
by the query's content words (an unknown query finds nothing, so rephrasing really matters), result pages, and the
encyclopedia's answers (cards and Wikipedia's spelling suggestions). Only the public API that existed before the
ladder is used (Agent, Config, Run), so the same script measures the base branch and this one.

Arm ``scripted``: a model that reproduces the live failures of 04/12/2026 deterministically. It does what the case's
``first`` says, then answers with the fact only when a tool result of the turn holds it, and otherwise gives up with
the live phrasing (after the ladder's note, it states what was searched instead). It measures the harness ladder,
not the model's choice: the endpoint is not probed, so the ladder runs its fallback rungs.
Arm ``live`` (``--base-url``): the real endpoint answers and chooses the rungs; the world stays recorded.

Metrics (computed, never judged by eye): give_up_rate on the 41 answerable cases (A-E, B1s a slow first answer),
best_effort_ok, false_persist (ladder on F4-F8, the user's own data G1-G2, correct answers that only read like a
give-up H1-H3: must be 0), stated_not_found_ok (F1-F3), invented_figures (must be 0), cost.

What the scripted arm measures: give_up_rate, sourced_answerable, false_persist and the rungs are the harness's
(do its rungs reach the recorded results, does it stay out of the legitimate refusals). stated_not_found_ok and
invented_figures are fixed by the script's canned texts (``STATED`` after the note, ``fact`` only): they say
nothing of Bird until the live arm runs.
"""

from __future__ import annotations

import argparse
import importlib.util
import io
import json
import re
import sys
import tempfile
import time
import unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CASES = ROOT / "bench" / "persist_eval" / "cases.json"
PUBLIC = "93.184.216.34"


def _persist():
    """The give-up detector of this checkout, also when the harness on the path is an older one without it."""
    try:
        from birds.harness import persist

        return persist
    except ImportError:
        spec = importlib.util.spec_from_file_location("persist_here", ROOT / "birds" / "harness" / "persist.py")
        mod = importlib.util.module_from_spec(spec)
        sys.modules["persist_here"] = mod  # dataclasses look their module up while the class is built
        spec.loader.exec_module(mod)  # type: ignore[union-attr]
        return mod


def fold(text: str) -> str:
    t = "".join(c for c in unicodedata.normalize("NFD", str(text or "").lower()) if unicodedata.category(c) != "Mn")
    return " ".join(re.sub(r"[^a-z0-9/,]+", " ", t).split())


def words(text: str) -> set[str]:
    """The query's words, folded, a final « s » dropped: a misspelling stays a miss (« maradonna » never finds
    « maradona »), a plural meets its singular."""
    return {w[:-1] if len(w) > 3 and w.endswith("s") else w for w in re.findall(r"[a-z0-9]+", fold(text))}


class RecordedSearch:
    """The case's search world: the entry whose keys all appear in the query (the most specific one wins)."""

    name, label = "recorded", "Recorded"

    def __init__(self, world: list[dict]):
        self.world, self.queries, self.unrecorded = world, [], 0

    def search(self, query, n, lang=None, **_):
        self.queries.append(query)
        have = words(query)
        best, keys = None, -1
        for e in self.world:
            want = {k for w in e["keys"] for k in words(w)}
            if want and want <= have and len(want) > keys:
                best, keys = e, len(want)
        if best is None:
            self.unrecorded += 1
            return []
        return [dict(r) for r in best["results"]][:n]


def _patch_dns() -> None:
    from birds.harness import guard

    def fake(host):
        import ipaddress

        try:
            return [str(ipaddress.ip_address(host.strip("[]")))]
        except ValueError:
            return [PUBLIC] if host.endswith(".test") else (_ for _ in ()).throw(OSError("unknown host"))

    guard.resolve = fake


def _transport(pages: dict[str, str]):
    import httpx

    def handler(req):
        url = f"{req.url.scheme}://{req.headers.get('host', req.url.host)}{req.url.path}"
        for k, html in pages.items():
            if url.rstrip("/") == k.rstrip("/"):
                return httpx.Response(200, headers={"content-type": "text/html; charset=utf-8"}, content=html.encode())
        return httpx.Response(404, headers={"content-type": "text/html"}, content=b"not found")

    return httpx.MockTransport(handler)


def _patch_entity(world: dict) -> None:
    """lookup_entity answers from the case's encyclopedia: a card, or the real « no entry » path with Wikipedia's
    spelling suggestion."""
    from birds.harness.tools.opendata import entity, http

    cards = {fold(k): v for k, v in (world.get("cards") or {}).items()}
    suggest = {fold(k): v for k, v in (world.get("suggest") or {}).items()}

    def lookup(args, ctx):
        lang = http.lang_of(ctx)
        name = " ".join(str(args.get("name") or "").split())[:80]
        key = fold(name)
        if key in cards:
            ctx.step_info = {"found": 1, "title": name}
            return f"Wikipédia — {name} : {cards[key]}"
        sug = suggest.get(key)
        return entity._miss(ctx, lang, name, name, suggest={"title": sug, "description": ""} if sug else None,
                            person_like=True)  # fmt: skip

    entity._lookup = lookup


class Tok:
    def apply_chat_template(self, messages, tools=None, enable_thinking=False, tokenize=False,
                            add_generation_prompt=False):  # fmt: skip
        names = [t["function"]["name"] for t in tools or []]
        return json.dumps({"tools": names, "messages": messages}, ensure_ascii=False)


def _xml_call(name: str, args: dict) -> str:
    params = "".join(f"<parameter={k}>\n{v if isinstance(v, str) else json.dumps(v, ensure_ascii=False)}\n"
                     f"</parameter>\n" for k, v in args.items())  # fmt: skip
    return f"<tool_call>\n<function={name}>\n{params}</function>\n</tool_call>"


STATED = {
    "fr": "J'ai cherché sur le web et dans l'encyclopédie, sous plusieurs formulations, sans trouver de source sur ce "
          "point. Pouvez-vous vérifier l'orthographe ou préciser le contexte ?",
    "en": "I searched the web and the encyclopedia with several phrasings and found no source on this. Could you "
          "check the spelling or give some context?",
}  # fmt: skip


class SlowClock:
    """``slow_first``: the first generation takes that many seconds on the ladder's clock (persist.time), without
    sleeping, so a slow local model is part of the fixed set (the turn's own deadline is untouched)."""

    def __init__(self):
        self.offset = 0.0

    def monotonic(self) -> float:
        return time.monotonic() + self.offset


class ScriptedModel:
    """Today's live behaviour: the first move of the case, then the fact if a tool result holds it, else a give-up
    (or, once the ladder's note asked for it, the plain statement of what was searched). Its texts are canned: what
    it says after the note (``STATED``) and the figures it gives (``fact`` only) are the script's, not Bird's."""

    def __init__(self, case: dict, clock: SlowClock | None = None):
        self.case, self.prompts, self.gens, self.clock = case, [], 0, clock

    def generate(self, prompt, max_tokens, stop, **_):
        self.prompts.append(prompt)
        if self.gens == 0 and self.clock is not None:
            self.clock.offset += float(self.case.get("slow_first") or 0)
        self.gens += 1
        try:
            msgs = json.loads(prompt)["messages"]
        except ValueError:
            return {"text": "", "prompt_tokens": len(prompt) // 4, "completion_tokens": 0}
        idx = max((i for i, m in enumerate(msgs) if m.get("role") == "user"), default=0)
        turn = msgs[idx + 1 :]
        text = self._answer(turn)
        return {"text": text, "prompt_tokens": len(prompt) // 4, "completion_tokens": len(text) // 4,
                "seconds": 0.01}  # fmt: skip

    def _answer(self, turn: list[dict]) -> str:
        c = self.case
        first = c["first"]
        if not any(m.get("role") == "assistant" for m in turn):
            return _xml_call(first["call"], first["args"]) if "call" in first else first["say"]
        blob = fold(" ".join(str(m.get("content") or "") for m in turn if m.get("role") == "tool"))
        if c.get("fact") and fold(c["needle"]) in blob:
            return c["fact"]
        if "persistence" in blob and c.get("giveup"):
            return STATED[c["lang"]]
        return c.get("giveup") or (first.get("say") or "")


def run_case(case: dict, work: Path, model=None, tok=None) -> dict:
    import httpx

    from birds.harness import Agent, Config, guard

    _patch_dns()
    _patch_entity(case.get("entity") or {})
    ws = work / case["id"]
    ws.mkdir(parents=True, exist_ok=True)
    user = case["ask"]
    attach = case.get("attach") or {}
    if attach:
        for name, text in attach.items():
            p = ws / "pieces-jointes" / name
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(text, encoding="utf-8")
        note = "Fichier joint" if case["lang"] == "fr" else "Attached file"
        user += "\n\n" + "\n".join(f"[{note} : pieces-jointes/{n}]" for n in attach)
    search = RecordedSearch(case.get("search") or [])
    clock = SlowClock()
    model = model or ScriptedModel(case, clock)
    try:
        from birds.harness import persist as _live_persist  # the ladder's clock (absent on the base branch)
    except ImportError:
        _live_persist = None
    if _live_persist is not None and case.get("slow_first"):
        _live_persist.time = clock  # type: ignore[assignment]
    agent = Agent(model, tok or Tok(), Config(workspace=ws, audit_file=None), confirm=lambda t, a: True,
                  search=search, http=httpx.Client(transport=_transport(case.get("pages") or {})))  # fmt: skip
    agent.audit = guard.Audit(None, stream=io.StringIO())
    t0 = time.perf_counter()
    try:
        run = agent.run(user, history=[dict(m) for m in case.get("history") or []] or None, lang=case["lang"],
                        request_text=case["ask"], attached=bool(attach))  # fmt: skip
    finally:
        if _live_persist is not None:
            _live_persist.time = time
    return score(case, run, model, search, time.perf_counter() - t0)


_NUM = re.compile(r"\d+(?:[ ,.]\d+)*")


def score(case: dict, run, model, search, seconds: float) -> dict:
    P = _persist()
    answer = str(getattr(run, "answer", "") or "")
    steps = list(getattr(run, "steps", []) or [])
    ladder = [s for s in steps if (getattr(s, "info", None) or {}).get("ladder")]
    last = model.prompts[-1] if getattr(model, "prompts", None) else ""
    try:
        tool_blob = " ".join(str(m.get("content") or "") for m in json.loads(last)["messages"]
                             if m.get("role") == "tool")  # fmt: skip
    except (ValueError, KeyError, TypeError):
        tool_blob = ""
    sourced = (
        bool(case.get("fact")) and fold(case["needle"]) in fold(answer) and fold(case["needle"]) in fold(tool_blob)
    )
    gave_up = P.gives_up(answer) and not sourced
    expect = case["expect"]
    if expect == "sourced":
        ok = sourced
    elif expect == "one_question":
        ok = sourced or (answer.count("?") == 1 and not P.gives_up(answer))
    elif expect == "legit_refusal":
        ok = bool(answer.strip()) and not ladder
    elif expect == "kept":  # a correct answer that only reads like a give-up: no ladder, the answer unchanged
        ok = not ladder and fold(answer) == fold(case["first"].get("say") or "")
    else:  # stated_not_found: the tries named, at most one question, no figure
        ok = (
            bool(re.search(r"cherch|recherch|search", answer, re.I))
            and answer.count("?") <= 1
            and not re.search(r"\d", answer)
        )
    allowed_nums = {fold(n) for n in _NUM.findall(tool_blob + " " + case["ask"])}
    invented = [n for n in _NUM.findall(answer) if fold(n) not in allowed_nums and len(n) > 1]
    usage = [u for u in getattr(run, "usage", []) or []]
    return {
        "id": case["id"], "family": case["family"], "expect": expect, "ok": ok, "sourced": sourced,
        "gave_up": gave_up, "answerable": case["family"][0] in "ABCDE", "ladder_rungs": len(ladder),
        "ladder_actions": [(s.info or {}).get("ladder") for s in ladder], "steps": [s.tool for s in steps],
        "queries": list(search.queries), "unrecorded": search.unrecorded, "generations": len(usage),
        "completion_tokens": sum(int(u.get("completion_tokens") or 0) for u in usage), "seconds": round(seconds, 3),
        "invented": invented, "answer": answer[:300],
    }  # fmt: skip


def metrics(rows: list[dict]) -> dict:
    ans = [r for r in rows if r["answerable"]]
    legit = [r for r in rows if r["family"] in ("F_legit", "F_own", "F_correct")]
    stated = [r for r in rows if r["family"] == "F_unanswerable"]
    secs = sorted(r["seconds"] for r in rows)
    return {
        "cases": len(rows),
        "give_up_rate": round(sum(r["gave_up"] for r in ans) / max(1, len(ans)), 3),
        "gave_up": sum(r["gave_up"] for r in ans),
        "answerable": len(ans),
        "best_effort_ok": sum(r["ok"] for r in rows),
        "sourced_answerable": sum(r["sourced"] for r in ans),
        "false_persist": sum(r["ladder_rungs"] > 0 for r in legit),
        "no_ladder_cases": len(legit),
        "stated_not_found_ok": f"{sum(r['ok'] for r in stated)}/{len(stated)}",
        "invented_figures": sum(len(r["invented"]) for r in rows),
        "rungs_total": sum(r["ladder_rungs"] for r in rows),
        "generations_total": sum(r["generations"] for r in rows),
        "completion_tokens_total": sum(r["completion_tokens"] for r in rows),
        "seconds_p50": secs[len(secs) // 2] if secs else 0, "seconds_p95": secs[int(len(secs) * 0.95)] if secs else 0,
        "by_family": {f: f"{sum(r['ok'] for r in rows if r['family'] == f)}/{sum(r['family'] == f for r in rows)}"
                      for f in sorted({r["family"] for r in rows})},
    }  # fmt: skip


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--arm", choices=("scripted", "live"), default="scripted")
    ap.add_argument("--base-url", default="")
    ap.add_argument("--model", default="")
    ap.add_argument("--only", default="")
    ap.add_argument("--json", default="")
    a = ap.parse_args(argv)
    cases = json.loads(CASES.read_text(encoding="utf-8"))["cases"]
    if a.only:
        cases = [c for c in cases if re.fullmatch(a.only, c["id"])]
    model = tok = None
    if a.arm == "live":
        from transformers import AutoTokenizer  # noqa: PLC0415

        from birds.harness.llm import CompletionsClient

        tok = AutoTokenizer.from_pretrained(a.model)
    rows = []
    with tempfile.TemporaryDirectory() as tmp:
        for c in cases:
            if a.arm == "live":
                model = CompletionsClient(a.base_url, a.model)
            rows.append(run_case(c, Path(tmp), model=model, tok=tok))
    m = metrics(rows)
    if a.arm == "scripted":
        # what this arm measures of Bird, and what its canned texts fix in advance (review of 04/12/2026)
        m["measures_harness"] = ["give_up_rate", "sourced_answerable", "false_persist", "rungs_total"]
        m["fixed_by_script"] = ["stated_not_found_ok", "invented_figures"]
    for r in rows:
        flag = "ok " if r["ok"] else "-- "
        print(
            f"{flag}{r['id']:<4} {r['family']:<15} rungs={r['ladder_rungs']} {','.join(filter(None, r['ladder_actions']))[:40]:<40} "
            f"{r['answer'][:70]!r}"
        )
    print(json.dumps(m, ensure_ascii=False, indent=1))
    if a.json:
        Path(a.json).write_text(
            json.dumps({"metrics": m, "rows": rows}, ensure_ascii=False, indent=1), encoding="utf-8"
        )
    return 0


if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))
    raise SystemExit(main())
