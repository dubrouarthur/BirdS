"""Tools reliability bench: fixed sets for the audit of 02/12/2026 (docs/measures/tools-audit-2026-12-02.md).

Run: .venv/bin/python -I scripts/bench_tools.py [--json out.json]   (no network, no model)

Three fixed sets, each a measure of what the harness does with what a 4B model and real providers hand it:

- ``ARGS``: arguments as a small router writes them (« 1 200 $ », « yen », « Yen japonais », « 1,5k »…), with the
  user's words; scored through the router's own validation and grounding (``router.validate``): the module must come
  out with the expected clean arguments, or be dropped when it must be (bitcoin is no currency);
- ``MULTI``: asks with two modules, and the decision a perfect router writes for them; the turn is run through the
  agent with a scripted client and the networked tools replaced by stand-ins that only record their call (no
  network): both modules must be made;
- the fault matrix of ``scripts/tools_audit.py`` (every networked tool × 10 provider failures): calm sentence, code,
  no-invent rule for the model, and the « unavailable » card built from the failed step.

The stand-ins are plumbing, not answers: nothing here pretends to be a provider's response.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from birds.harness import router as R  # noqa: E402

# (tool, the user's words, the arguments a small model writes, the clean arguments expected or None: dropped)
ARGS: list[tuple[str, str, dict, dict | None]] = [
    (
        "convert_currency",
        "combien font 1 200 $ en euros ?",
        {"amount": "1 200 $", "from": "USD", "to": "EUR"},
        {"amount": 1200, "from": "USD", "to": "EUR"},
    ),
    (
        "convert_currency",
        "convertis £50 en euros",
        {"amount": "£50", "from": "GBP", "to": "EUR"},
        {"amount": 50, "from": "GBP", "to": "EUR"},
    ),
    (
        "convert_currency",
        "1,5k USD en euros",
        {"amount": "1,5k", "from": "USD", "to": "EUR"},
        {"amount": 1500, "from": "USD", "to": "EUR"},
    ),
    (
        "convert_currency",
        "1.200,50 dollars en euros",
        {"amount": "1.200,50", "from": "dollars", "to": "euros"},
        {"amount": 1200.5, "from": "USD", "to": "EUR"},
    ),
    (
        "convert_currency",
        "500 yens ça fait combien en euros ?",
        {"amount": 500, "from": "yen", "to": "EUR"},
        {"amount": 500, "from": "JPY", "to": "EUR"},
    ),
    (
        "convert_currency",
        "100 euros en yens japonais",
        {"amount": 100, "from": "Euro", "to": "Yen japonais"},
        {"amount": 100, "from": "EUR", "to": "JPY"},
    ),
    (
        "convert_currency",
        "200 dollars américains en euros",
        {"amount": "200", "from": "dollars américains", "to": "euros"},
        {"amount": 200, "from": "USD", "to": "EUR"},
    ),
    ("convert_currency", "le taux usd eur", {"from": "usd", "to": "eur"}, {"from": "USD", "to": "EUR"}),
    (
        "convert_currency",
        "convert 300 Swiss francs to euros",
        {"amount": 300, "from": "Swiss francs", "to": "euros"},
        {"amount": 300, "from": "CHF", "to": "EUR"},
    ),
    ("convert_currency", "1 bitcoin en euros", {"amount": 1, "from": "bitcoin", "to": "EUR"}, None),
    ("convert_currency", "100 XYZ en euros", {"amount": 100, "from": "XYZ", "to": "EUR"}, None),
    ("convert_currency", "convertis 80 euros en euros", {"amount": 80, "from": "EUR", "to": "EUR"}, None),
    (
        "get_weather",
        "météo à Lyon jeudi prochain",
        {"place": "Lyon", "day": "jeudi prochain"},
        {"place": "Lyon", "day": "jeudi prochain"},
    ),
    (
        "get_weather",
        "il pleut à Brest ce week-end ?",
        {"place": "Brest", "day": "ce week-end"},
        {"place": "Brest", "day": "ce week-end"},
    ),
    (
        "get_weather",
        "weather in Berlin on Friday",
        {"place": "Berlin", "day": "Friday"},
        {"place": "Berlin", "day": "Friday"},
    ),
    ("get_weather", "météo à Lyon demain", {"place": "Paris", "day": "demain"}, None),  # made-up place: dropped
    ("work_calendar", "jours fériés de mai 2027", {"period": "2027-05"}, {"period": "2027-05"}),
    ("find_company", "qui dirige Michelin ?", {"name": "Michelin"}, {"name": "Michelin"}),
    (
        "route_travel",
        "combien de temps Paris-Lyon en voiture ?",
        {"from": "Paris", "to": "Lyon", "mode": "Car"},
        {"from": "Paris", "to": "Lyon", "mode": "car"},
    ),
    ("water_quality", "l'eau du robinet est-elle potable à Lille ?", {"commune": "Lille"}, {"commune": "Lille"}),
]

# (the ask, the two modules a perfect router decides for it)
MULTI: list[tuple[str, list[dict]]] = [
    (
        "météo à Lyon demain et les jours fériés de mai 2027",
        [
            {"tool": "get_weather", "args": {"place": "Lyon", "day": "demain"}},
            {"tool": "work_calendar", "args": {"period": "2027-05"}},
        ],
    ),
    (
        "quel temps à Nantes jeudi, et convertis 200 dollars en euros",
        [
            {"tool": "get_weather", "args": {"place": "Nantes", "day": "jeudi"}},
            {"tool": "convert_currency", "args": {"amount": 200, "from": "USD", "to": "EUR"}},
        ],
    ),
    (
        "météo à Paris demain et trajet Paris-Lyon en voiture",
        [
            {"tool": "get_weather", "args": {"place": "Paris", "day": "demain"}},
            {"tool": "route_travel", "args": {"from": "Paris", "to": "Lyon", "mode": "car"}},
        ],
    ),
    (
        "code postal de Roubaix et la météo à Roubaix demain",
        [
            {"tool": "find_commune", "args": {"name": "Roubaix"}},
            {"tool": "get_weather", "args": {"place": "Roubaix", "day": "demain"}},
        ],
    ),
    (
        "c'est quoi Airbus et qui dirige Michelin ?",
        [{"tool": "lookup_entity", "args": {"name": "Airbus"}}, {"tool": "find_company", "args": {"name": "Michelin"}}],
    ),
    (
        "il fait beau à Brest ce week-end ? et l'eau du robinet de Brest est potable ?",
        [
            {"tool": "get_weather", "args": {"place": "Brest", "day": "ce week-end"}},
            {"tool": "water_quality", "args": {"commune": "Brest"}},
        ],
    ),
    (
        "what's the weather in Lyon tomorrow and convert 50 pounds to euros",
        [
            {"tool": "get_weather", "args": {"place": "Lyon", "day": "tomorrow"}},
            {"tool": "convert_currency", "args": {"amount": 50, "from": "GBP", "to": "EUR"}},
        ],
    ),
    (
        "jours fériés de mai 2027 en Allemagne et 100 euros en francs suisses",
        [
            {"tool": "work_calendar", "args": {"period": "2027-05", "zone": "DE"}},
            {"tool": "convert_currency", "args": {"amount": 100, "from": "EUR", "to": "CHF"}},
        ],
    ),
]


def _same(got: dict, want: dict) -> bool:
    return all(str(got.get(k)).lower() == str(v).lower() for k, v in want.items()) and set(got) == set(want)


def run_args() -> dict:
    from birds.harness.agent import detect_lang

    rows = []
    for tool, text, raw, want in ARGS:
        obj = {"modules": [{"tool": tool, "args": raw}], "agent": "off", "needs_web": False}
        d, _dropped, _vetoed = R.validate(obj, text, context="", names=None, attached=False, lang=detect_lang(text))
        got = d.get(tool)
        ok = (got is None) if want is None else (got is not None and _same(got.args, want))
        rows.append({"tool": tool, "text": text, "ok": ok, "got": got.args if got else None})
    return {"n": len(rows), "ok": sum(r["ok"] for r in rows), "misses": [r for r in rows if not r["ok"]]}


def run_multi() -> dict:
    from birds.harness import Agent, Config, FakeClient
    from birds.harness import agent as A
    from birds.harness.template import TemplateTokenizer

    calls: list[str] = []
    names = {m["tool"] for _, mods in MULTI for m in mods}
    saved = {n: A.TOOLS[n] for n in names}

    def stand_in(name):
        def f(args, ctx):
            calls.append(name)
            return f"[stand-in for {name}: plumbing only, no data]"

        return f

    rows = []
    os.environ["BIRD_ROUTER"] = "model"
    try:
        for n in names:
            A.TOOLS[n] = stand_in(n)
        for text, mods in MULTI:
            calls.clear()
            R._cache.clear()
            decision = json.dumps({"modules": mods, "agent": "off", "needs_web": False}, ensure_ascii=False)
            with tempfile.TemporaryDirectory() as tmp:
                agent = Agent(FakeClient([decision, "Voici."]), TemplateTokenizer(),
                              Config(workspace=Path(tmp), search_default="none", audit_file=Path(tmp) / "a.jsonl"))  # fmt: skip
                run = agent.run(text)
            want = [m["tool"] for m in mods]
            made = [s.tool for s in run.steps if s.info.get("auto")]
            rows.append({"text": text, "want": want, "made": made, "ok": sorted(made) == sorted(want)})
    finally:
        os.environ.pop("BIRD_ROUTER", None)
        for n, f in saved.items():
            A.TOOLS[n] = f
    return {"n": len(rows), "ok": sum(r["ok"] for r in rows), "made_modules": sum(len(r["made"]) for r in rows),
            "wanted_modules": sum(len(r["want"]) for r in rows), "misses": [r for r in rows if not r["ok"]]}  # fmt: skip


def run_faults(lang: str = "fr") -> dict:
    import tools_audit as T

    from birds.harness import geo

    geo.POLICY.sleep = lambda s: None
    rows = [T.run_case(tool, f, lang) for tool in T.CASES for f in T.FAULTS]
    cards = 0
    try:
        from types import SimpleNamespace

        from birds.web.widgets import unavailable_card

        for r in rows:
            code = r.get("code") or ""
            if r["outcome"] == "text" or not code:
                continue
            step = SimpleNamespace(tool=r["tool"], error=r["message"],
                                   info={"code": "tool_" + code, "summary": r.get("shown"), "retry": True})  # fmt: skip
            cards += unavailable_card([step], "la question", set(), lang) is not None
    except ImportError:  # before the card existed
        pass
    failed = [r for r in rows if r["outcome"] != "text"]
    return {"cases": len(rows), "failures": len(failed), "crash": sum(r["outcome"] == "crash" for r in rows),
            "raw_shown": sum(bool(r["raw"]) for r in rows), "grounded": sum(bool(r["grounded"]) for r in rows),
            "coded": sum(bool(r.get("code")) for r in failed), "cards": cards}  # fmt: skip


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", default="")
    a = ap.parse_args(argv)
    out = {"args": run_args(), "multi": run_multi(), "faults_fr": run_faults("fr"), "faults_en": run_faults("en")}
    for k in ("args", "multi"):
        print(f"{k}: {out[k]['ok']}/{out[k]['n']}")
        for m in out[k]["misses"]:
            print("  miss:", json.dumps(m, ensure_ascii=False))
    print("multi modules made:", out["multi"]["made_modules"], "/", out["multi"]["wanted_modules"])
    for k in ("faults_fr", "faults_en"):
        print(k, json.dumps(out[k]))
    if a.json:
        Path(a.json).write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
