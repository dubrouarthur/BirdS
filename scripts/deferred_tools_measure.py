"""Outils à la demande (birds/harness/toolshelf.py): before / after measure (docs/measures/kimi-deferred-tools-2026-12-10.md).

Two parts, the same fixed set of turns, the shelf off (``before``) and on (``after``):

- ``--tokens``: the prompt of each turn's first step, rendered with Bird 35B's own template through the real agent
  (a scripted client captures it, the router's decision is fixed), counted exactly by the live endpoint's tokenizer
  (``/tokenize``: no generation). The tool block alone is counted too.
- ``--live``: the whole turn on Bird 35B Fast (router included, thinking off), serial, with every tool replaced by a
  stand-in that only records its call (no network, no file): the tool the turn needs was called (recall), no tool on
  a turn that needs none (false triggers), select_tools calls, prompt tokens per generation (``usage``), seconds.

The stand-ins are plumbing, not answers. The key is never read here: the proxy injects it.

    .venv/bin/python scripts/deferred_tools_measure.py --tokens --live --out docs/measures/kimi-deferred-tools-2026-12-10.json
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import httpx  # noqa: E402

from birds.harness import Agent, CompletionsClient, Config, models, router, toolshelf  # noqa: E402
from birds.harness import agent as A  # noqa: E402
from birds.harness.extras import ExtraTool  # noqa: E402
from birds.harness.template import TemplateTokenizer  # noqa: E402
from birds.harness.tools import StaticBackend  # noqa: E402
from birds.web.studio import mcp  # noqa: E402

BASE = "https://6b1a896bd145e095af096365.endpoints.huggingface.cloud"
MODEL = "bird-35b-fast"
KEY = "proxy-injected"  # the agent proxy puts the real one in; nothing secret is held here

# a Studio agent's connector tools (the shapes of scripts/trace_live_35b.py, three more to pass toolshelf.MCP_EAGER)
LISTED = [
    ("carnet", "create_note", "Create a note in the user's notebook.", {"title": "string", "body": "string"}, ["title"]),
    ("carnet", "search_notes", "Search the user's notes by words.", {"query": "string"}, ["query"]),
    ("agenda", "list_events", "List the user's calendar events between two dates (ISO).", {"start": "string", "end": "string"},
     ["start", "end"]),
    ("agenda", "create_event", "Create a calendar event.", {"title": "string", "start": "string"}, ["title", "start"]),
    ("crm", "find_contact", "Find a contact in the CRM by name or company.", {"name": "string"}, ["name"]),
    ("crm", "update_contact", "Change a contact's phone, email or company in the CRM.",
     {"name": "string", "field": "string", "value": "string"}, ["name", "field", "value"]),
    ("drive", "list_files", "List the files of a shared drive folder.", {"folder": "string"}, ["folder"]),
    ("drive", "read_file", "Read the text of a file of the shared drive.", {"path": "string"}, ["path"]),
]  # fmt: skip


def connector_tools(calls: list) -> list[ExtraTool]:
    out = []
    for srv, name, desc, props, req in LISTED:
        schema = {"name": name, "title": name, "description": desc,
                  "input_schema": {"type": "object", "properties": {k: {"type": v} for k, v in props.items()},
                                   "required": req}}  # fmt: skip
        full = f"{srv}_{name}"
        out.append(ExtraTool(full, mcp.model_schema(full, schema), (lambda n: lambda a: calls.append(n) or "OK.")(full),
                             read_only=True))  # fmt: skip
    return out


# (id, lang, request, expected tool or None, studio agent?)
CASES = [
    ("weather_fr", "fr", "Il me faut un parapluie demain à Lyon ?", "get_weather", False),
    ("fuel_fr", "fr", "Combien coûte le gazole autour de Rennes en ce moment ?", "fuel_prices", False),
    ("risks_fr", "fr", "Quels sont les risques naturels connus à Nîmes ?", "natural_risks", False),
    ("qr_fr", "fr", "Fais-moi un QR code vers https://exemple.fr/menu pour la table 4.", "make_qr", False),
    ("python_fr", "fr", "Calcule la somme des carrés de 1 à 10 000 avec Python et donne le résultat exact.", "run_python", False),
    ("sheet_fr", "fr", "Fais un fichier Excel avec 3 colonnes : produit, prix, quantité, et 4 lignes d'exemple.", "make_sheet", False),
    ("mail_fr", "fr", "Rédige un mail court à Paul pour décaler la réunion de lundi à mardi.", "draft_email", False),
    ("plain_fr", "fr", "Explique la différence entre puissance et énergie en deux phrases.", None, False),
    ("project_fr", "fr", "Où en est le projet ?", None, False),
    ("weather_en", "en", "Do I need an umbrella in Berlin on Friday?", "get_weather", False),
    ("slides_en", "en", "Make a PowerPoint file of 4 slides about remote work.", "make_slides", False),
    ("plain_en", "en", "Give me three short tips to write a clear email.", None, False),
    ("studio_note_fr", "fr", "Ajoute une note dans mon Carnet : rappeler Paul jeudi pour le devis.", "carnet_create_note", True),
    ("studio_crm_fr", "fr", "Trouve Marie Dupont dans le CRM.", "crm_find_contact", True),
]  # fmt: skip


def spec():
    return models.BIRD_35B_FAST


def renderer():
    m = spec()
    return models.tokenizer_for(TemplateTokenizer(), m, own=models.template_of(m))


def config(tmp: Path, defer: bool) -> Config:
    cfg = {**spec().config(), "defer_tools": defer}
    return Config(workspace=tmp, audit_file=None, allow_python=True, task_plan=False, **cfg)


def stand_ins(calls: list) -> dict:
    """Every product tool replaced by a recorder (no network, no file)."""
    saved = dict(A.TOOLS)
    for name in list(A.TOOLS):
        A.TOOLS[name] = (lambda n: lambda args, ctx: calls.append(n) or f"OK ({n} stand-in): done.")(name)
    return saved


def tokens(http: httpx.Client, text: str) -> int:
    r = http.post(f"{BASE}/tokenize", json={"content": text}, headers={"Authorization": f"Bearer {KEY}"})
    r.raise_for_status()
    return len(r.json()["tokens"])


# ------------------------------------------------------------------ part 1: prompt and tool block, exact tokens


class Capture:
    def __init__(self):
        self.prompts = []

    def generate(self, prompt, max_tokens, stop, **kw):
        self.prompts.append(prompt)
        return {"text": "Voici.", "prompt_tokens": 0, "completion_tokens": 1, "seconds": 0.0, "finish_reason": "stop"}


def first_prompt(case, defer: bool, tmp: Path) -> str:
    cid, lang, text, want, studio = case
    mods = [router.Call(want, {})] if want and want in router.catalog.BY_NAME else []
    office = {"make_sheet": "sheet", "make_slides": "slides", "draft_email": "email"}.get(want or "")
    if office:
        mods = [router.Call("office", {"kind": office})]
    if want == "run_python":
        mods = [router.Call("run_code", {})]
    if want in ("get_weather", "fuel_prices", "natural_risks", "make_qr"):
        mods = []  # measured on the shelf's own path: the router missed it (the after arm names it on the shelf)
    plan = router.Plan(router.Decision(modules=mods, source="model"))
    real = router.plan_turn
    router.plan_turn = lambda *a, **k: plan
    try:
        llm = Capture()
        agent = Agent(llm, renderer(), config(tmp, defer), search=StaticBackend([]),
                      extras=connector_tools([]) if studio else None)  # fmt: skip
        agent.run(text, lang=lang)
    finally:
        router.plan_turn = real
    return llm.prompts[0]


def block_of(prompt: str) -> str:
    """The tool block of a rendered prompt (the template's <tools>…</tools> part)."""
    a, b = prompt.find("XML tags:\n<tools>\n"), prompt.find("</tools>\n\nIf you choose")
    return prompt[a + len("XML tags:\n"): b + len("</tools>")] if a >= 0 and b > a else ""


def part_tokens(http: httpx.Client) -> dict:
    rows = []
    with tempfile.TemporaryDirectory() as d:
        for case in CASES:
            row = {"id": case[0]}
            for arm, defer in (("before", False), ("after", True)):
                p = first_prompt(case, defer, Path(d))
                row[arm] = {"prompt": tokens(http, p), "block": tokens(http, block_of(p)), "chars": len(p)}
            rows.append(row)
            print(json.dumps(row), flush=True)
    mean = lambda arm, k: round(statistics.mean(r[arm][k] for r in rows), 1)  # noqa: E731
    return {"rows": rows, "mean": {arm: {k: mean(arm, k) for k in ("prompt", "block")} for arm in ("before", "after")}}


# ------------------------------------------------------------------ part 2: live turns on Bird 35B Fast


def live_turn(case, defer: bool, tmp: Path, llm, miss: bool = False) -> dict:
    """One whole turn. ``miss``: the router's decision is set to « no module » (a router miss), so what the model
    reaches is only what its tool block (and, after, the shelf) offers."""
    cid, lang, text, want, studio = case
    calls: list[str] = []
    saved = stand_ins(calls)
    real_plan = router.plan_turn
    if miss:
        router.plan_turn = lambda *a, **k: router.Plan(router.Decision(source="model"))
    try:
        agent = Agent(llm, renderer(), config(tmp, defer), search=StaticBackend([]),
                      extras=connector_tools(calls) if studio else None)  # fmt: skip
        t0 = time.monotonic()
        try:
            run = agent.run(text, lang=lang)
        except Exception as e:  # noqa: BLE001 - one failed turn is reported, the set goes on
            return {"id": cid, "error": f"{type(e).__name__}: {str(e)[:160]}"}
        seconds = round(time.monotonic() - t0, 1)
    finally:
        A.TOOLS.update(saved)
        router.plan_turn = real_plan
    gens = [u for u in run.usage if not u.get("kind")]
    used = [s.tool for s in run.steps]
    real = [t for t in used if t != toolshelf.SELECT]
    return {
        "id": cid, "want": want, "tools": used, "stop": run.stop_reason, "seconds": seconds,
        "hit": (want in real) if want else None,
        "false_trigger": bool(real) if want is None else None,
        "selects": used.count(toolshelf.SELECT),
        "router": (run.router or {}).get("tools") if isinstance(run.router, dict) else None,
        "gens": len(gens), "prompt_tokens": [int(u.get("prompt_tokens") or 0) for u in gens],
        "cached_tokens": [int(u.get("cached_tokens") or 0) for u in gens],
        "shelf": run.shelf, "answer": run.answer[:160],
    }  # fmt: skip


def part_live(arms: list[str], miss: bool = False) -> dict:
    llm = CompletionsClient(f"{BASE}/v1", MODEL, KEY, timeout=600)
    llm.model_spec = spec()
    llm.route = "raw"
    out = {}
    with tempfile.TemporaryDirectory() as d:
        for arm in arms:
            rows = []
            for case in CASES:
                if miss and case[4]:
                    continue  # a Studio agent has no router module to miss: its tools are its own
                row = live_turn(case, arm == "after", Path(d), llm, miss=miss)
                rows.append(row)
                print(arm, json.dumps(row, ensure_ascii=False), flush=True)
            out[arm] = rows
    return out


def summary(live: dict) -> dict:
    out = {}
    for arm, rows in live.items():
        ok = [r for r in rows if "error" not in r]
        need = [r for r in ok if r["want"]]
        none = [r for r in ok if not r["want"]]
        steps = [t for r in ok for t in r["prompt_tokens"]]
        out[arm] = {
            "turns": len(rows), "errors": len(rows) - len(ok),
            "recall": f"{sum(r['hit'] for r in need)}/{len(need)}",
            "false_triggers": f"{sum(r['false_trigger'] for r in none)}/{len(none)}",
            "selects": sum(r["selects"] for r in ok),
            "prompt_tokens_per_step": round(statistics.mean(steps), 1) if steps else None,
            "first_step_tokens": round(statistics.mean(r["prompt_tokens"][0] for r in ok if r["prompt_tokens"]), 1),
            "generations": sum(r["gens"] for r in ok), "seconds": round(sum(r["seconds"] for r in ok), 1),
        }  # fmt: skip
    return out


# ------------------------------------------------------------------ part 3: Mode Agent's hand-over (crew)

CREW_ASKS = [
    ("fr", "Fais une présentation de 6 diapos sur l'évolution du télétravail en France depuis 2019 avec des chiffres sourcés"),
    ("fr", "Fais une présentation de 5 diapos sur le marché des pompes à chaleur en France avec des chiffres sourcés"),
    ("en", "Make a 5-slide deck on the European battery industry since 2020 with sourced figures"),
]  # fmt: skip
# the stand-in web: three results for any query, pages with text but no figure of the subject, so the team finds no
# verified fact and hands over to the single agent (crew._fallback « no_facts »): the path this part measures
CREW_RESULTS = [{"title": f"Dossier {i}", "url": f"https://dossier{i}.test/article", "snippet": "dossier"} for i in (1, 2, 3)]
CREW_PAGE = ("<html><head><title>Dossier</title></head><body><article>" + "<p>Un dossier général qui présente le "
             "sujet sans donner de chiffre précis, avec des généralités sur le contexte et les acteurs.</p>" * 6
             + "</article></body></html>")  # fmt: skip


def crew_turn(lang: str, text: str, handoff: bool, tmp: Path, llm) -> dict:
    from birds.harness import crew as C
    from birds.harness import guard

    C.HANDOFF = handoff
    real_resolve = guard.resolve
    guard.resolve = lambda host: ["93.184.216.34"]  # the stand-in pages' hosts: no DNS
    page = CREW_PAGE.encode()
    http = httpx.Client(transport=httpx.MockTransport(
        lambda r: httpx.Response(200, headers={"content-type": "text/html; charset=utf-8"}, content=page)))  # fmt: skip
    try:
        agent = Agent(llm, renderer(), config(tmp, True), search=StaticBackend(CREW_RESULTS), http=http)
        team = C.Crew(agent, C.decide(text, mode="on"), lang=lang)
        t0 = time.monotonic()
        run = team.run(text, text)
        seconds = round(time.monotonic() - t0, 1)
    finally:
        guard.resolve = real_resolve
        C.HANDOFF = True
    team_keys = {C._fold_key("web_search", s["query"]) for s in team.known["searches"]}
    team_pages = {C._fold_key("read_page", p["url"]) for p in team.known["pages"]}
    asked = [c["function"] for m in run.messages if m.get("role") == "assistant" for c in m.get("tool_calls") or []]

    def key(c):
        return C.known_key({"name": c.get("name"), "arguments": c.get("arguments")})

    single = run.steps[len(team.steps):]
    single_usage = run.usage[len(team.usage):]
    return {
        "ask": text[:60], "recipe": team.d.recipe, "fallback": bool(run.messages),
        "team_searches": len(team.known["searches"]), "team_pages": len(team.known["pages"]),
        "single_search_calls": sum(c.get("name") == "web_search" for c in asked),
        "dup_search_asked": sum(c.get("name") == "web_search" and key(c) in team_keys for c in asked),
        "dup_page_asked": sum(c.get("name") == "read_page" and key(c) in team_pages for c in asked),
        "dup_search_run": sum(s.tool == "web_search" and C._fold_key("web_search", s.arguments.get("query")) in team_keys
                              for s in single),
        "dup_page_run": sum(s.tool == "read_page" and C._fold_key("read_page", s.arguments.get("url")) in team_pages
                            for s in single),
        "single_steps": [s.tool for s in single],
        "single_generations": len([u for u in single_usage if not u.get("kind")]),
        "single_prompt_tokens": sum(int(u.get("prompt_tokens") or 0) for u in single_usage),
        "run_prompt_tokens": sum(int(u.get("prompt_tokens") or 0) for u in run.usage),
        "seconds": seconds, "answer": (run.answer or "")[:140],
    }  # fmt: skip


def part_crew(arms: list[str]) -> dict:
    llm = CompletionsClient(f"{BASE}/v1", MODEL, KEY, timeout=600)
    llm.model_spec = spec()
    llm.route = "raw"
    out: dict = {}
    keys = ("team_searches", "single_search_calls", "dup_search_asked", "dup_search_run", "dup_page_asked",
            "dup_page_run", "single_generations", "single_prompt_tokens", "run_prompt_tokens")  # fmt: skip
    with tempfile.TemporaryDirectory() as d:
        for arm in arms:
            rows = []
            for lang, text in CREW_ASKS:
                try:
                    row = crew_turn(lang, text, arm == "after", Path(d), llm)
                except Exception as e:  # noqa: BLE001 - one failed run is reported, the set goes on
                    row = {"ask": text[:60], "error": f"{type(e).__name__}: {str(e)[:160]}"}
                rows.append(row)
                print("crew", arm, json.dumps(row, ensure_ascii=False), flush=True)
            out[arm] = rows
    out["summary"] = {arm: {k: sum(r.get(k, 0) for r in out[arm] if "error" not in r) for k in keys} for arm in arms}
    return out


def main(argv=None) -> int:
    import logging

    logging.getLogger("bird").setLevel(logging.WARNING)  # the run log lines are not this measure's output
    ap = argparse.ArgumentParser()
    ap.add_argument("--tokens", action="store_true")
    ap.add_argument("--live", action="store_true")
    ap.add_argument("--miss", action="store_true", help="the router's decision set to no module (a router miss)")
    ap.add_argument("--crew", action="store_true", help="Mode Agent's hand-over: duplicated searches, tokens")
    ap.add_argument("--arms", default="before,after")
    ap.add_argument("--out", type=Path)
    a = ap.parse_args(argv)
    res: dict = {}
    if a.tokens:
        with httpx.Client(timeout=120) as http:
            res["tokens"] = part_tokens(http)
        print(json.dumps(res["tokens"]["mean"]), flush=True)
    if a.live:
        key = "miss" if a.miss else "live"
        res[key] = part_live(a.arms.split(","), miss=a.miss)
        res[f"{key}_summary"] = summary(res[key])
        print(json.dumps(res[f"{key}_summary"], indent=1), flush=True)
    if a.crew:
        res["crew"] = part_crew(a.arms.split(","))
        print(json.dumps(res["crew"]["summary"], indent=1), flush=True)
    if a.out:
        a.out.write_text(json.dumps(res, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
