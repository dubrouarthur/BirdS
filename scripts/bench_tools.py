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
    ("air_quality", "qualité de l'air à Lille demain", {"place": "Lille"}, {"place": "Lille"}),
    ("natural_risks", "risques naturels à Roubaix", {"place": "Roubaix"}, {"place": "Roubaix"}),
    ("energy_label", "répartition des étiquettes énergie à Roubaix", {"place": "Roubaix"}, {"place": "Roubaix"}),
    ("find_medicine", "fiche du médicament Spasfon", {"name": "Spasfon"}, {"name": "Spasfon"}),
    ("fuel_prices", "prix du gazole à Roubaix", {"place": "Roubaix", "fuel": "gazole"}, {"place": "Roubaix", "fuel": "gazole"}),
    ("find_school", "les collèges de Roubaix", {"place": "Roubaix", "kind": "college"}, {"place": "Roubaix", "kind": "college"}),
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


# ---------------------------------------------------------------- places of a kind around a town (live bug 02/12)
# « ou est la meilleure pizzeria de Boulogne » (production, real model): one OpenStreetMap step, « je ne trouve pas
# de pizzeria classée », chips in English. Replayed on a HAND-BUILT sample shaped like Nominatim and Overpass answers
# (tests/fixtures/places_boulogne_sample.json, marked so): the sandbox reaches neither service.
PLACES_FIX = ROOT / "tests" / "fixtures" / "places_boulogne_sample.json"


class PlacesTransport:
    """Nominatim and Overpass answers from the sample; ``overpass``: "ok", "empty" or "down"."""

    def __init__(self, overpass: str = "ok"):
        self.fix = json.loads(PLACES_FIX.read_text(encoding="utf-8"))
        self.overpass, self.asked = overpass, []

    def __call__(self, request):
        from urllib.parse import parse_qs

        import httpx

        q = {k: v[0] for k, v in parse_qs(request.url.query.decode()).items()}
        host = request.url.host
        self.asked.append(host)
        js = lambda d: httpx.Response(200, json=d, request=request)  # noqa: E731
        if host == "overpass-api.de":
            if self.overpass == "down":
                return httpx.Response(503, headers={"content-type": "text/plain"}, content=b"busy", request=request)
            ok = self.overpass == "ok" and "around:1500," in q.get("data", "")
            return js(self.fix["overpass_pizza_1500"] if ok else {"elements": []})
        if host == "nominatim.openstreetmap.org":
            if "viewbox" in q:
                return js(self.fix["nominatim_pizzeria_in_box"])
            return js(self.fix["nominatim_boulogne"] if q.get("q", "").lower().startswith("boulogne") else [])
        return js({"features": []})  # Photon, BAN: nothing


# (case, find_places arguments, Overpass state, language, expected: town, at least n places, other town offered)
PLACES: list[tuple[str, dict, str, str, dict]] = [
    ("ranked", {"query": "pizza les meilleures", "near": "Boulogne"}, "ok", "fr",
     {"town": "Boulogne-Billancourt", "n": 3, "alt": "Boulogne-sur-Mer"}),
    ("as-the-model-wrote-it", {"query": "meilleure pizzeria de Boulogne"}, "ok", "fr",
     {"town": "Boulogne-Billancourt", "n": 3, "alt": "Boulogne-sur-Mer"}),
    ("plain", {"query": "pizzeria", "near": "Boulogne"}, "ok", "fr", {"town": "Boulogne-Billancourt", "n": 3}),
    ("english", {"query": "pizza", "near": "Boulogne"}, "ok", "en",
     {"town": "Boulogne-Billancourt", "n": 3, "alt": "Boulogne-sur-Mer", "ask": "Pizzerias in Boulogne-sur-Mer"}),
    ("tags-down", {"query": "pizza", "near": "Boulogne"}, "down", "fr",
     {"town": "Boulogne-Billancourt", "n": 0, "alt": "Boulogne-sur-Mer", "help": True}),
    ("nothing-tagged", {"query": "pizza", "near": "Boulogne"}, "empty", "fr",
     {"town": "Boulogne-Billancourt", "n": 0, "alt": "Boulogne-sur-Mer", "help": True, "widened": 12000}),
]  # fmt: skip


def _places_ctx(t: PlacesTransport, lang: str, fetched=None):
    import httpx

    from birds.harness import Config, Context

    cfg = Config(workspace=Path(tempfile.gettempdir()), audit_file=None, pin_dns=False)
    ctx = Context(config=cfg, http=httpx.Client(transport=httpx.MockTransport(t)), lang=lang)
    ctx.request = ctx.message = ""
    ctx.fetched = list(fetched or [])
    return ctx


def run_places() -> dict:
    from birds.harness import geo, guard
    from birds.harness.tools import TOOLS

    geo.POLICY.sleep = lambda s: None
    real = guard.resolve
    guard.resolve = lambda h: ["93.184.216.34"]
    rows = []
    try:
        for name, args, overpass, lang, want in PLACES:
            geo.POLICY.reset()
            t = PlacesTransport(overpass)
            ctx = _places_ctx(t, lang)
            from birds.harness import coerce

            args = dict(args)
            coerce._flat(args, "find_places", [])  # the argument repair the harness applies to every call
            try:
                text = str(TOOLS["find_places"](args, ctx))
                err = ""
            except guard.ToolError as e:
                text, err = "", str(e)
            info = ctx.step_info or {}
            w = info.get("widget") or {}
            town = (w.get("center") or {}).get("name") or (info.get("searched") or {}).get("near", "")
            alts = w.get("alternatives") or info.get("alternatives") or []
            ok = town == want["town"] and len(w.get("places") or []) >= want["n"] and not err
            if want.get("alt"):
                ok = ok and any(want["alt"] in a["name"] for a in alts) and want["alt"] in text
            if want.get("ask"):
                ok = ok and any(a["ask"] == want["ask"] for a in alts)
            if want.get("help"):  # never a dead end: the other town and a next step are in the model's text
                ok = ok and ("propose" in text or "offer" in text)
            if want.get("widened"):
                ok = ok and (info.get("searched") or {}).get("radius_m") == want["widened"]
            rows.append({"case": name, "ok": ok, "town": town, "places": len(w.get("places") or []),
                         "alternatives": [a["name"] for a in alts], "error": err})  # fmt: skip
    finally:
        guard.resolve = real
    return {"n": len(rows), "ok": sum(r["ok"] for r in rows), "misses": [r for r in rows if not r["ok"]], "rows": rows}


def run_ranked() -> dict:
    """« ou est la meilleure pizzeria de Boulogne » through the agent: the web is read first, then the map, which
    marks the places the pages name. Scripted client (router off: the rank words are the guard), sample answers."""
    import httpx

    from birds.harness import Agent, Config, FakeClient, geo, guard
    from birds.harness.template import TemplateTokenizer
    from birds.harness.tools.web import StaticBackend

    fix = json.loads(PLACES_FIX.read_text(encoding="utf-8"))
    geo.POLICY.sleep = lambda s: None
    real = guard.resolve
    guard.resolve = lambda h: ["93.184.216.34"]
    geo.POLICY.reset()
    try:
        with tempfile.TemporaryDirectory() as tmp:
            cfg = Config(workspace=Path(tmp), audit_file=Path(tmp) / "a.jsonl", pin_dns=False)
            agent = Agent(FakeClient(["Voici."]), TemplateTokenizer(), cfg, search=StaticBackend(fix["search_results"]),
                          http=httpx.Client(transport=httpx.MockTransport(PlacesTransport("ok"))))  # fmt: skip
            run = agent.run("ou est la meilleure pizzeria de Boulogne")
    finally:
        guard.resolve = real
    tools = [s.tool for s in run.steps]
    places = next((s for s in run.steps if s.tool == "find_places"), None)
    w = ((places.info if places else {}) or {}).get("widget") or {}
    cited = [c["name"] for c in w.get("places") or [] if c.get("cited")]
    ok = tools[:2] == ["web_search", "find_places"] and set(cited) == {"Il Forno Exemple", "Napoli Exemple"}
    return {"ok": ok, "tools": tools, "cited": cited, "places": len(w.get("places") or [])}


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
    out = {"args": run_args(), "multi": run_multi(), "places": run_places(), "ranked": run_ranked(),
           "faults_fr": run_faults("fr"), "faults_en": run_faults("en")}  # fmt: skip
    print("ranked:", json.dumps(out["ranked"], ensure_ascii=False))
    for k in ("args", "multi", "places"):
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
