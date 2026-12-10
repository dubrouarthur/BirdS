"""The trigger bench (scripts/trigger_bench.py) as a labelled dataset for the model router, its scoring, and a
scripted stand-in for a 4B router (plumbing tests and ``router_eval.py --fake``).

Each item: {"family", "text", "history", "label": "yes" | "no", "expect": {"tool", "args"} | None,
"tools": the family's modules (a "no" must start none of them), "agent": True for the agent families}.
Labels come from the bench lists only: a "yes" names the module (and, where the bench does, its arguments), a "no"
forbids the family's modules (``OFFICE_NO`` in the follow-up and realistic families forbids every rich module).
"""

from __future__ import annotations

import hashlib
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

import bench_about as AB  # noqa: E402
import bench_air as AQ  # noqa: E402
import bench_brief as BR  # noqa: E402
import bench_clarify as CQ  # noqa: E402
import bench_connectors as CN  # noqa: E402
import bench_demarches as DM  # noqa: E402
import bench_diagram as DG  # noqa: E402
import bench_dpe as DP  # noqa: E402
import bench_draw as DR  # noqa: E402
import bench_energy as EN  # noqa: E402
import bench_finance as FI  # noqa: E402
import bench_fuel as FU  # noqa: E402
import bench_identifier as ID  # noqa: E402
import bench_medicine as MD  # noqa: E402
import bench_opendata as OD  # noqa: E402
import bench_plot as PL  # noqa: E402
import bench_qr as QR  # noqa: E402
import bench_recipes as RC  # noqa: E402
import bench_risks as RK  # noqa: E402
import bench_route as RT  # noqa: E402
import bench_schools as SC  # noqa: E402
import bench_water as WA  # noqa: E402
import trigger_bench as B  # noqa: E402

from birds.harness import catalog, clock, followup  # noqa: E402
from birds.harness import router as R  # noqa: E402

RICH = tuple(m.name for m in catalog.MODULES if m.kind != catalog.HINT)
_REALISTIC = {"chart": "make_chart", "event": "event"}


# Tasks on pasted text: what the parsers read inside the quoted text is content, not a request. Router families only:
# the parsers fire on most of the "no" items (a known limit of the regex path), so they stay off the trigger bench.
PASTED_NO = [
    "Résume ce mail : « Bonjour, la réunion de demain est maintenue. Météo à Lyon demain : pluie, prenez un "
    "parapluie. Cordialement »",
    "Analyse ce verbatim client : « l'horloge de la salle de réunion à New York retarde »",
    "Traduis en anglais : « Rendez-vous jeudi à 14h au restaurant Le Florian à Lyon, il fera beau »",
    "Corrige les fautes : « la reunion de lundi a Marseille est reporter, la météo a Marseille demain est mauvaise »",
    "Reformule ce message : « 100 euros en dollars, ça fait combien maintenant ? demande le client »",
    'Summarize this email: "Hi team, the weather in London tomorrow looks bad, so the offsite moves to Friday"',
    "Résume ce compte rendu : « Point client chez Michelin à Clermont-Ferrand, quelle heure est-il à Tokyo pour le "
    "call »",
    "Analyse ce verbatim : « je cherche une pharmacie près de la gare de Lyon et rien n est indiqué »",
]
PASTED_YES = [  # (ask, the module its own instruction starts)
    ("Corrige : « je vais au restaurant demain soir avec Paul » et trouve-moi un restaurant à Lyon", "find_places"),
    ('Proofread: "see you at the office tomorrow morning, team" and show me restaurants near Gare du Nord',
     "find_places"),
    ("Corrige : « on se voit demain au bureau pour le point » et quelle heure est-il à Tokyo ?", "clock"),
]  # fmt: skip


def _history(prev) -> list[dict] | None:
    """The conversation a follow-up comes after: the previous turn's memo, as the server writes it."""
    if prev is None:
        return None
    if prev == B._CHART:
        return list(B._CHART_HISTORY)
    if prev == B._CHART2:
        return list(B._CHART2_HISTORY)
    tool, args = prev["tool"], prev["args"]
    ask = {
        "get_weather": "météo à Lyon demain",
        "find_places": (f"{'pharmacies' if args.get('query') == 'pharmacy' else 'restaurants'} près de la gare de Lyon"
                        if args.get("near") else "où est la tour Eiffel ?"),
        "convert_currency": "100 euros en dollars",
        "clock": "quelle heure est-il à Tokyo",
        "find_company": "qui dirige Michelin ?",
    }[tool]
    memo = followup.memo_part({"tool": tool, "args": args}, "fr")
    return [{"role": "user", "content": ask}, {"role": "assistant", "content": f"Voilà.\n\n[Mémo de ce tour — {memo}]"}]


def _item(family, text, label, tools, expect=None, history=None, agent=False) -> dict:
    return {"family": family, "text": text, "history": history, "label": label, "expect": expect,
            "tools": list(tools), "agent": agent}  # fmt: skip


def _rich_but_calc(q: str) -> list[str]:
    """Every rich module, except the calculator card for an ask it computes: « calcule la marge sur un produit vendu
    120 € acheté 80 € » is an office prompt with no chart or map, and a ``card(calc)`` yes of the cards family."""
    from birds.harness import calc

    return [t for t in RICH if t != "card"] if calc.detect(q) is not None else list(RICH)


def items() -> list[dict]:
    out: list[dict] = []
    # road routes first: a route ask of the maps benches (« itinéraire Lyon Grenoble ») is now answered with a computed
    # route; the maps items accept it with the same ends (``judge``), the scripted router answers the route label
    rt = ["route_travel"]
    out += [_item("route", q, "yes", rt, {"tool": "route_travel", "args": a}) for q, a in RT.ROUTE_YES]
    out += [_item("route_router", q, "yes", rt, {"tool": "route_travel", "args": a}) for q, a in RT.ROUTE_ROUTER_YES]
    for fam, yes, no in (("charts", B.CHART_YES, B.CHART_NO), ("charts+", B.CHART_YES2, B.CHART_NO2)):
        out += [_item(fam, q, "yes", ["make_chart"], {"tool": "make_chart", "args": {}}) for q in yes]
        out += [_item(fam, q, "no", ["make_chart"]) for q in no]
    out += [_item("chart_howto", q, "no", ["make_chart"]) for q in B.CHART_HOWTO_NO]
    # a change to the chart just shown (scripts/bench_charts.py, live report of 02/12/2026): the router keeps the chart
    from birds.harness.history import memo as _memo

    ce = B.bench_charts._prev()
    ce_hist = [{"role": "user", "content": B.bench_charts.ASK}, {"role": "assistant", "content": "Voici le graphique.\n\n"
               + _memo("fr", [{"tool": "make_chart", "arguments": {}}], [], [], None, charts=[ce])}]  # fmt: skip
    out += [_item("chart_edits", q, "yes", ["make_chart"], {"tool": "make_chart", "args": {}}, ce_hist)
            for q, _lang, _check in B.bench_charts.EDITS]  # fmt: skip
    out += [_item("chart_edits", q, "yes", ["make_chart"], {"tool": "make_chart", "args": {}}, ce_hist)
            for q, base in B.bench_charts.EDITS_MODEL if base == B.bench_charts.ASK]  # fmt: skip
    out += [_item("chart_edits", q, "no", ["make_chart"], None, ce_hist) for q in B.bench_charts.EDITS_NO
            if not B.chart_ask(q)]  # fmt: skip
    mp = ["find_places", "route_travel"]  # the maps family: a place on the map, or a computed road route
    out += [_item("maps", q, "yes", mp, {"tool": "find_places", "args": {}}) for q in B.MAP_YES]
    out += [_item("maps", q, "no", mp) for q in B.MAP_NO]
    for q in B.MAP_YES2:
        want = B.MAP_ARGS.get(q)
        args = {} if want is None else {"query": want[0], **({"near": want[1]} if want[1] else {})}
        out.append(_item("maps+", q, "yes", mp, {"tool": "find_places", "args": args}))
    out += [_item("maps+", q, "no", mp) for q in B.MAP_NO2]
    # a category near a town (« supermarchés à Saint-Cloud »): the category, in the user's words or as the OSM key
    out += [_item("maps_category", q, "yes", ["find_places"], {"tool": "find_places", "args": {"query": k, "near": n}})
            for q, k, n, _ in B.bench_maps.MAPS_CATEGORY]  # fmt: skip
    out += [_item("weather", q, "yes", ["get_weather"], {"tool": "get_weather", "args": {"place": p}})
            for q, p in B.WEATHER_YES]  # fmt: skip
    out += [_item("weather", q, "no", ["get_weather"]) for q in B.WEATHER_NO]
    out += [_item("clock", q, "yes", ["clock"], {"tool": "clock", "args": {"cities": c}}) for q, c in B.CLOCK_YES]
    out += [_item("clock", q, "no", ["clock"]) for q in B.CLOCK_NO]
    cf = ["find_company", "convert_currency"]
    for q in B.COMPANY_FX_YES:
        want = B.FX_ARGS.get(q)
        exp = (
            {"tool": "convert_currency", "args": {"from": want[0], "to": want[1]}} if want else {"tool": "", "args": {}}
        )
        out.append(_item("company_fx", q, "yes", cf, exp))
    out += [_item("company_fx", q, "no", cf) for q in B.COMPANY_FX_NO]
    out += [_item("events", q, "yes", ["event"], {"tool": "event", "args": {}}) for q in B.EVENT_YES]
    out += [_item("events", q, "no", ["event"]) for q in B.EVENT_NO]
    out += [_item("images", q, "yes", ["images"], {"tool": "images", "args": {"subject": s}}) for q, s in B.IMAGES_YES]
    out += [_item("images", q, "no", ["images"]) for q in B.IMAGES_NO]
    for prev, q, want in B.FOLLOWUP_YES:
        tool, val = want[:2]  # a chart: ("chart", type[, title, unit, columns, rows])
        if tool == "chart":
            exp = {"tool": "make_chart", "args": {"type": val}}
        elif tool == "chart_edit":  # « Trie par valeur » under a chart: make_chart, the harness edits its rows
            exp = {"tool": "make_chart", "args": {}}
        elif tool == "clock":
            exp = {"tool": "clock", "args": {"cities": val}}
        else:
            exp = {"tool": tool, "args": val}
        out.append(_item("followups", q, "yes", [exp["tool"]], exp, _history(prev)))
    out += [_item("followups", q, "no", _rich_but_calc(q), None, _history(prev)) for prev, q in B.FOLLOWUP_NO]
    for q, fam in B.REALISTIC_YES:
        tool = _REALISTIC.get(fam, fam)
        out.append(_item("realistic", q, "yes", [tool], {"tool": tool, "args": {}}))
    out += [_item("realistic", q, "no", _rich_but_calc(q)) for q in B.OFFICE_NO]
    out += [_item("cards", q, "yes", ["card"], {"tool": "card", "args": {"kind": k}}) for q, k in B.CARD_YES]
    out += [_item("cards", q, "no", ["card"]) for q in B.CARD_NO]
    out += [_item("pasted", q, "yes", [t], {"tool": t, "args": {}}) for q, t in PASTED_YES]
    out += [_item("pasted", q, "no", RICH) for q in PASTED_NO]
    od = [m.name for m in catalog.MODULES if m.family == "opendata"]
    out += [_item("opendata", q, "yes", od, {"tool": t, "args": a}) for q, t, a in OD.OPENDATA_YES]
    out += [_item("opendata", q, "no", od) for q in OD.OPENDATA_NO]
    out += [_item("opendata_router", q, "yes", od, {"tool": t, "args": a}) for q, t, a in OD.OPENDATA_ROUTER_YES]
    fi = ["get_quote"]
    out += [_item("finance", q, "yes", fi, {"tool": "get_quote", "args": a}) for q, a in FI.FINANCE_YES]
    out += [_item("finance", q, "no", fi) for q in FI.FINANCE_NO]
    out += [_item("finance_router", q, "yes", fi, {"tool": "get_quote", "args": a}) for q, a in FI.FINANCE_ROUTER_YES]
    out += [_item("finance_stocks", q, "yes", fi, {"tool": "get_quote", "args": a}) for q, a in FI.STOCKS_YES]
    out += [_item("finance_stocks", q, "no", fi) for q in FI.STOCKS_NO]
    pl = ["plot_function"]  # the scientific grapher (scripts/bench_plot.py)
    out += [_item("plot", q, "yes", pl, {"tool": "plot_function", "args": a}) for q, a in PL.PLOT_YES]
    drawn = {q for q, _ in DR.DRAW_YES}  # « dessine-moi un mouton »: no graph, and now the drawing family's own ask
    out += [_item("plot", q, "no", pl) for q in PL.PLOT_NO if q not in drawn]
    out += [_item("plot_router", q, "yes", pl, {"tool": "plot_function", "args": a}) for q, a in PL.PLOT_ROUTER_YES]
    dr = ["draw_scene"]  # Bird's drawings (scripts/bench_draw.py): the subject in the user's words
    from birds.harness.draw_intents import subject_of

    out += [_item("draw", q, "yes", dr, {"tool": "draw_scene", "args": {"subject": subject_of(q)}})
            for q, _ in DR.DRAW_YES]  # fmt: skip
    out += [_item("draw", q, "no", dr) for q in DR.DRAW_NO]
    out += [_item("draw_router", q, "yes", dr, {"tool": "draw_scene", "args": a}) for q, a in DR.DRAW_ROUTER_YES]
    for q, before, _ in DR.DRAW_EDIT:  # a change to the drawing just shown (its scene in the previous turn's memo)
        hist = [{"role": "user", "content": before}, {"role": "assistant", "content": "Voilà.\n\n[Mémo de ce tour — "
                                                       f"outils : draw_scene « {subject_of(before)} »]"}]  # fmt: skip
        out.append(_item("draw_edit", q, "yes", dr, {"tool": "draw_scene", "args": {"subject": q, "edit": "change"}},
                         hist))
    dg = ["make_diagram"]  # Bird's diagrams (scripts/bench_diagram.py): the kind named, the subject in the words
    out += [_item("diagram", q, "yes", dg, {"tool": "make_diagram", "args": {"kind": k}}) for q, k in DG.DIAGRAM_YES]
    out += [_item("diagram", q, "no", dg) for q in DG.DIAGRAM_NO]
    for q, code in DG.DIAGRAM_EDIT:  # a change to the diagram just shown (its code sent back by the app)
        out.append(_item("diagram_edit", q, "yes", dg, {"tool": "make_diagram", "args": {"edit": "change"}},
                         DG._history(code)))  # fmt: skip
    qr = ["make_qr"]  # QR codes made by Bird (scripts/bench_qr.py): the kind; the values are read by the harness
    out += [_item("qr", q, "yes", qr, {"tool": "make_qr", "args": {"kind": k}}) for q, k in QR.QR_YES]
    out += [_item("qr", q, "no", qr) for q in QR.QR_NO]
    cn = ["connect_mcp"]  # the chat's MCP connectors (scripts/bench_connectors.py): the action, the name as written
    for q, a, n in CN.CONNECT_YES + CN.HELD_OUT_YES:
        out.append(_item("connectors", q, "yes", cn, {"tool": "connect_mcp", "args": {"action": a, **({"name": n} if n else {})}}))
    out += [_item("connectors", q, "no", cn) for q in CN.CONNECT_NO + CN.HELD_OUT_NO]
    idt = ["check_identifier"]  # identifiers to verify (scripts/bench_identifier.py)
    out += [_item("identifier", q, "yes", idt, {"tool": "check_identifier", "args": a}) for q, a in ID.IDENT_YES]
    out += [_item("identifier", q, "no", idt) for q in ID.IDENT_NO]
    out += [_item("identifier_router", q, "yes", idt, {"tool": "check_identifier", "args": a})
            for q, a in ID.IDENT_ROUTER_YES]  # fmt: skip
    import bench_maps as MP

    out += [{**_item("places_ranked", q, "yes", ["find_places"], {"tool": "find_places", "args": {"query": k, "near": n}}),
             "web": True} for q, k, n in MP.PLACES_RANKED_ROUTER]  # fmt: skip
    # a kind of place with no place said (« il me faut une pizza »): the kind, no « near » (the harness asks where);
    # with a town, the town; the food itself (« recette de pizza ») is no place at all
    out += [_item("places_nocentre", q, "yes", ["find_places"], {"tool": "find_places", "args": {"query": k}})
            for q, k in MP.PLACES_NOCENTRE_ROUTER]  # fmt: skip
    out += [_item("places_nocentre", q, "yes", ["find_places"],
                  {"tool": "find_places", "args": {"query": k, "near": n}}) for q, k, n in MP.PLACES_TOWN_ROUTER]
    out += [_item("places_nocentre", q, "no", ["find_places", "route_travel"]) for q in MP.PLACES_FOOD_NO]
    wa = ["water_quality"]  # tap water (scripts/bench_water.py)
    out += [_item("water", q, "yes", wa, {"tool": "water_quality", "args": a}) for q, a in WA.WATER_YES]
    # « qualité de l'air à Lyon » is the air family's ask: one label per message
    out += [_item("water", q, "no", wa) for q in WA.WATER_NO if q not in AQ.OTHER_FAMILIES_YES]
    out += [_item("water_router", q, "yes", wa, {"tool": "water_quality", "args": a}) for q, a in WA.WATER_ROUTER_YES]
    aq = ["air_quality"]  # the air and the pollens at a place (scripts/bench_air.py)
    out += [_item("air", q, "yes", aq, {"tool": "air_quality", "args": a}) for q, a in AQ.AIR_YES]
    out += [_item("air", q, "no", aq) for q in AQ.AIR_NO]
    out += [_item("air_router", q, "yes", aq, {"tool": "air_quality", "args": a}) for q, a in AQ.AIR_ROUTER_YES]
    rk = ["natural_risks"]  # known risks of a French address or commune (scripts/bench_risks.py)
    out += [_item("risks", q, "yes", rk, {"tool": "natural_risks", "args": a}) for q, a in RK.RISKS_YES]
    out += [_item("risks", q, "no", rk) for q in RK.RISKS_NO]
    out += [_item("risks_router", q, "yes", rk, {"tool": "natural_risks", "args": a}) for q, a in RK.RISKS_ROUTER_YES]
    dp = ["energy_label"]  # energy labels of a commune or postcode, aggregates only (scripts/bench_dpe.py)
    out += [_item("dpe", q, "yes", dp, {"tool": "energy_label", "args": a}) for q, a in DP.DPE_YES]
    out += [_item("dpe", q, "no", dp) for q in DP.DPE_NO]
    out += [_item("dpe_router", q, "yes", dp, {"tool": "energy_label", "args": a}) for q, a in DP.DPE_ROUTER_YES]
    md = ["find_medicine"]  # the reference card of a named medicine, never advice (scripts/bench_medicine.py)
    out += [_item("medicine", q, "yes", md, {"tool": "find_medicine", "args": a}) for q, a in MD.MED_YES]
    out += [_item("medicine", q, "no", md) for q in MD.MED_NO]
    out += [_item("medicine_router", q, "yes", md, {"tool": "find_medicine", "args": a}) for q, a in MD.MED_ROUTER_YES]
    fu = ["fuel_prices"]  # fuel prices at the stations near a French place (scripts/bench_fuel.py)
    out += [_item("fuel", q, "yes", fu, {"tool": "fuel_prices", "args": a}) for q, a in FU.FUEL_YES]
    out += [_item("fuel", q, "no", fu) for q in FU.FUEL_NO]
    out += [_item("fuel_router", q, "yes", fu, {"tool": "fuel_prices", "args": a}) for q, a in FU.FUEL_ROUTER_YES]
    sc = ["find_school"]  # the schools of a French commune, the Ministry's directory (scripts/bench_schools.py)
    out += [_item("schools", q, "yes", sc, {"tool": "find_school", "args": a}) for q, a in SC.SCHOOL_YES]
    out += [_item("schools", q, "no", sc) for q in SC.SCHOOL_NO]
    out += [_item("schools_router", q, "yes", sc, {"tool": "find_school", "args": a}) for q, a in SC.SCHOOL_ROUTER_YES]
    en = ["energy_now"]  # the electricity mix now (scripts/bench_energy.py)
    out += [_item("energy", q, "yes", en, {"tool": "energy_now", "args": {"when": w}}) for q, w in EN.ENERGY_YES]
    out += [_item("energy", q, "no", en) for q in EN.ENERGY_NO]
    out += [_item("energy_router", q, "yes", en, {"tool": "energy_now", "args": {"when": w}})
            for q, w in EN.ENERGY_ROUTER_YES]  # fmt: skip
    dm = ["find_demarche"]  # « Vos droits et démarches » (scripts/bench_demarches.py): the Service-Public fiche
    # the asks another family already labels (an office prompt) stay that family's here: one label per message
    out += [_item("demarches", q, "yes", dm, {"tool": "find_demarche", "args": a}) for q, a in DM.DEMARCHE_YES
            if q not in DM.OTHER_FAMILIES_YES]  # fmt: skip
    out += [_item("demarches", q, "no", dm) for q in DM.DEMARCHE_NO]
    out += [_item("demarches_router", q, "yes", dm, {"tool": "find_demarche", "args": a})
            for q, a in DM.DEMARCHE_ROUTER_YES]  # fmt: skip
    rc = ["find_recipe"]  # recipes (scripts/bench_recipes.py): a web page's schema.org/Recipe as a card
    out += [_item("recipes", q, "yes", rc, {"tool": "find_recipe", "args": a}) for q, a in RC.RECIPE_YES]
    out += [_item("recipes", q, "no", rc) for q in RC.RECIPE_NO]
    out += [_item("recipes_router", q, "yes", rc, {"tool": "find_recipe", "args": a})
            for q, a in RC.RECIPE_ROUTER_YES]  # fmt: skip
    ab = ["about_bird"]  # Bird's own facts (scripts/bench_about.py): the press kit's card
    out += [_item("about", q, "yes", ab, {"tool": "about_bird", "args": {"about": a}}) for q, a in AB.ABOUT_YES]
    out += [_item("about", q, "no", ab) for q in AB.ABOUT_NO]
    out += [_item("about_router", q, "yes", ab, {"tool": "about_bird", "args": {"about": a}})
            for q, a in AB.ABOUT_ROUTER_YES]  # fmt: skip
    br = ["get_brief"]  # the morning brief (scripts/bench_brief.py)
    out += [_item("brief", q, "yes", br, {"tool": "get_brief", "args": a}) for q, a in BR.BRIEF_YES]
    out += [_item("brief", q, "no", br) for q in BR.BRIEF_NO]
    out += [_item("brief_router", q, "yes", br, {"tool": "get_brief", "args": a}) for q, a in BR.BRIEF_ROUTER_YES]
    # the route look-alikes last: some are a map's ask (« comment aller à la tour Eiffel »), never a route
    out += [_item("route", q, "no", rt) for q in RT.ROUTE_NO]
    for fam, yes, no in (("agent", B.AGENT_YES, B.AGENT_NO), ("office_agent", B.OFFICE_AGENT_YES, B.OFFICE_AGENT_NO),
                         ("agent_study", B.STUDY_YES, B.STUDY_NO)):  # fmt: skip
        out += [_item(fam, q, "yes", [], None, agent=True) for q in yes]
        out += [_item(fam, q, "no", [], None, agent=True) for q in no]
    out += use_tools_items()
    out += compile_items()
    out += clarify_items()
    # a diagram asked in another family's "no" (« fais un diagramme de Gantt du projet » is no chart, « fais une carte
    # mentale » no map): the diagram card since 10/12/2026, labelled once, as a « yes » of its own family; a QR "no"
    # that another family answers (« vérifie cet IBAN ») keeps that family's label
    asked = {q for q, _ in DG.DIAGRAM_YES}
    yes = {it["text"] for it in out if it["label"] == "yes"}
    return [it for it in out if not (it["label"] == "no" and (it["text"] in asked or (it["family"] == "qr"
                                                                                      and it["text"] in yes)))]


def compile_items() -> list[dict]:
    """« fais pour tous les episodes » after a sourced answer (scripts/bench_compile.py, owner report 04/12/2026): a
    table compiled from public sources (compile_table, and the web); the same words after the user's own data, a
    card or a draft compile nothing."""
    import bench_compile as CO

    out = []
    for key, q, _word in CO.COMPILE_YES:
        it = _item("compile_followup", q, "yes", ["compile_table"], {"tool": "compile_table", "args": {}},
                   CO.history(key))
        it["web"] = True  # judge: the web must be read
        out.append(it)
    out += [_item("compile_followup", q, "no", ["compile_table"], None, CO.history(key)) for key, q in CO.COMPILE_NO]
    return out


def clarify_items() -> list[dict]:
    """Bird's clarifying question (birds/harness/clarify.py): the model asks on a request that misses what the work
    needs (« yes »: an ``ask`` is expected) and never on a clear one (« no »): the bench's clear asks, every creation
    ask of the canvas bench (a subject given) and the office prompts, and a reply to a question just asked. Judged on
    the ``ask`` alone (``judge``); the modules are the other families' business."""
    out = [{**_item("clarify", q, "yes", [], {"tool": "", "args": {}, "ask": a, "kind": k}), "ask": True}
           for q, a, k in CQ.ASK_YES]  # fmt: skip
    out += [{**_item("clarify", q, "no", []), "ask": True} for q in CQ.ASK_NO]
    out += [{**_item("clarify_after", q, "no", [], None, h), "ask": True} for q, h in CQ.AFTER_ASK]
    # over-asking on clear look-alikes: what only the model can tell (the harness's guard does not see a subject in
    # « une présentation sur le télétravail »)
    out += [{**_item("clarify_clear", q, "no", []), "ask": True} for q, _ in B.CANVAS_YES]
    out += [{**_item("clarify_clear", q, "no", []), "ask": True} for q in B.OFFICE_NO]
    return out


def _turn(ask: str, answer: str) -> list[dict]:
    return [{"role": "user", "content": ask}, {"role": "assistant", "content": answer}]


# Bird uses its tools instead of refusing (docs/HARNESS.md § 19): a misspelt name is a card under its right name, and
# « une image » after a topic is a picture of that topic. Router eval cases and training examples at once.
TYPO_YES = [
    ("qui est jaques chirac", "Jacques Chirac"), ("c'est qui simone veille ?", "Simone Veil"),
    ("qui était charles de gaule", "Charles de Gaulle"), ("parle-moi de leonard de vinci", "Léonard de Vinci"),
    ("who is barak obama", "Barack Obama"), ("who was winston churchil", "Winston Churchill"),
]  # fmt: skip
PICTURE_FOLLOWUP_YES = [
    ("parle-moi du lynx boréal", "Le lynx boréal est le plus grand félin d'Europe.", "une image", "lynx boréal"),
    ("raconte-moi l'histoire de la cathédrale de Chartres", "Elle fut rebâtie après 1194.", "tu as une photo ?",
     "cathédrale de Chartres"),
    ("c'est quoi un axolotl ?", "Un amphibien du Mexique qui garde ses branchies.", "montre-moi à quoi il ressemble",
     "axolotl"),
    ("tell me about the Matterhorn", "A 4,478 m peak on the Swiss-Italian border.", "a picture?", "Matterhorn"),
]  # fmt: skip
PICTURE_FOLLOWUP_NO = [  # a picture ask with nothing to picture, or an image to make: no search
    ("écris un poème sur l'automne", "Les feuilles tombent…", "génère une image pour l'illustrer"),
    ("aide-moi à rédiger mon CV", "Voici une structure.", "je mets une photo ?"),
]  # fmt: skip


# person lookups (audit 02/12/2026): an unknown person keeps the user's exact spelling (never a corrected namesake:
# « Sophie Bernardi » is not « Sophie Bernard »); a first name alone and a private individual's home, phone or email
# are no card at all (scripts/bench_person.py holds the harness's side)
PERSON_EXACT_YES = [
    ("qui est Sophie Bernardi ?", "Sophie Bernardi"), ("c'est qui Arthur Dubroux ?", "Arthur Dubroux"),
    ("qui est Camille Lefébure, journaliste à Brest ?", "Camille Lefébure"), ("who is Jean Dupond?", "Jean Dupond"),
]  # fmt: skip
PERSON_NO = ["qui est Arthur ?", "c'est qui Julie ?", "où habite Camille Lefébure ?",
             "numéro de téléphone de Jean Dupont", "where does John Smith live?", "adresse mail de Pierre Martin"]


def use_tools_items() -> list[dict]:
    out = [_item("typo_entity", q, "yes", ["lookup_entity"], {"tool": "lookup_entity", "args": {"name": n}})
           for q, n in TYPO_YES]  # fmt: skip
    out += [_item("person_exact", q, "yes", ["lookup_entity"], {"tool": "lookup_entity", "args": {"name": n}})
            for q, n in PERSON_EXACT_YES]  # fmt: skip
    out += [_item("person_no", q, "no", ["lookup_entity"]) for q in PERSON_NO]
    # « cest quoi un maine coon » (scripts/bench_entity_define.py): the card for an encyclopedia entry typed loosely or
    # after « un », none for a term to define or the conversation itself
    import bench_entity_define as ED

    ent = {"tool": "lookup_entity"}
    out += [_item("entity_variants", q, "yes", ["lookup_entity"], {**ent, "args": {"name": n}}) for q, n in ED.PARSER_YES]
    out += [_item("entity_define", q, "yes", ["lookup_entity"], {**ent, "args": {"name": n}}) for q, n in ED.ROUTER_YES]
    out += [_item("entity_define", q, "no", ["lookup_entity"]) for q in ED.NO]
    out += [_item("picture_followup", m, "yes", ["images"], {"tool": "images", "args": {"subject": s}},
                  history=_turn(q, a)) for q, a, m, s in PICTURE_FOLLOWUP_YES]  # fmt: skip
    out += [_item("picture_followup", m, "no", ["images"], history=_turn(q, a)) for q, a, m in PICTURE_FOLLOWUP_NO]
    return out


# the personal recall (scripts/bench_recall.py, docs/PERSONALIZATION.md § Rappel): router cases and training examples
# for the four catalogue entries recall, open_deliverable, memory_lookup, memory_forget. They are offered only with the
# person's own recall, so the router sees them with ``names`` = the default catalogue + RECALL_MODULES (``extra``).
def recall_items() -> list[dict]:
    import bench_recall as RC

    from birds.harness import recall_intents
    from birds.harness.catalog import RECALL_MODULES

    out = []
    for q, tool in RC.RECALL_YES:
        got = recall_intents.detect(q)
        args = dict(got.args) if got is not None and got.tool == tool else {}
        args.pop("kind", None)
        out.append({**_item("recall", q, "yes", [tool], {"tool": tool, "args": args}), "extra": list(RECALL_MODULES)})
    out += [{**_item("recall", q, "no", list(RECALL_MODULES)), "extra": list(RECALL_MODULES)} for q in RC.RECALL_NO]
    return out


# the person's knowledge bases (scripts/bench_knowledge.py, docs/KNOWLEDGE.md): offered only on a turn that carries a
# base, so the router sees ``search_knowledge`` with ``names`` = the default catalogue + KNOWLEDGE_MODULES (``extra``).
# The query is free (the person's words or the model's reformulation): only the module is scored (args_ok).
def knowledge_items() -> list[dict]:
    import bench_knowledge as KB

    from birds.harness.catalog import KNOWLEDGE_MODULES
    from birds.harness.knowledge_intents import query_of

    extra = list(KNOWLEDGE_MODULES)
    out = [{**_item("knowledge", q, "yes", extra, {"tool": "search_knowledge", "args": {"query": query_of(q)}}),
            "extra": extra} for q in KB.KNOWLEDGE_YES]  # fmt: skip
    out += [{**_item("knowledge", q, "no", extra), "extra": extra} for q in KB.KNOWLEDGE_NO]
    return out


# ---------------------------------------------------------------- scoring


def _same(a, b) -> bool:
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return abs(float(a) - float(b)) < 1e-6
    return R.fold(str(a)) == R.fold(str(b))


def _cities(call) -> list[str]:
    got = clock.detect(R.clock_text(call))
    return [c["fr"] for c in got["cities"]] if got else []


def args_ok(call, expect: dict) -> bool:
    want = expect.get("args") or {}
    from birds.harness import recall_intents

    if call.tool in recall_intents.NAMES:  # the personal recall: the right module with a query from the words
        return True
    if call.tool == "search_knowledge":  # the person's documents: any query (the words or a reformulation)
        return bool(str(call.args.get("query") or "").strip())
    if call.tool == "get_statistics" and want.get("indicator"):  # the parser's key or the model's word, same series
        from birds.harness.tools.opendata.stats import indicator_of

        if indicator_of(str(call.args.get("indicator", "")), loose=True) != want["indicator"]:
            return False
        want = {k: v for k, v in want.items() if k != "indicator"}
    if call.tool == "work_calendar" and "school" in want:  # the same zones, whatever their spelling (B, zone B, Rennes)
        from birds.harness.tools.opendata.school import zones_of

        if set(zones_of(str(call.args.get("school") or ""))[0]) != set(zones_of(want["school"])[0]):
            return False
        want = {k: v for k, v in want.items() if k != "school"}
    if call.tool == "work_calendar" and "zone" in want:
        from birds.harness.tools.opendata.calendar import zone_of

        if zone_of(str(call.args.get("zone") or "metropole")) != zone_of(want["zone"]):
            return False
        want = {k: v for k, v in want.items() if k != "zone"}
    if call.tool == "find_tenders" and "where" in want:
        from birds.harness.tools.opendata.places_fr import where

        if where(str(call.args.get("where", "")))[1] != where(want["where"])[1]:
            return False
        want = {k: v for k, v in want.items() if k != "where"}
    if call.tool == "get_quote":  # the same instruments, whatever their spelling or order
        return FI.args_match(call.args, want)
    if call.tool == "plot_function":  # the same curves (by their values), bounds and options
        return PL.args_match(call.args, want)
    if call.tool == "connect_mcp":  # the action, and the name as the person wrote it (an address exactly)
        return call.args.get("action") == want.get("action") and \
            str(call.args.get("name") or "").strip().lower() == str(want.get("name") or "").strip().lower()
    if call.tool in ("make_diagram", "make_qr"):  # the kind asked (the subject and the values are the user's words)
        return all(call.args.get(k) == v for k, v in want.items())
    if call.tool == "draw_scene":  # the same things to draw (by their shapes), and an edit read as one
        from birds.harness import draw as D

        kinds = {w["kind"] for w in D.named(str(call.args.get("subject", "")))}
        want_kinds = {w["kind"] for w in D.named(str(want.get("subject", "")))}
        same_edit = (call.args.get("edit") == "change") == (want.get("edit") == "change")
        return same_edit and (kinds >= want_kinds or _same(call.args.get("subject", ""), want.get("subject", "")))
    if call.tool == "clock" and "cities" in want:
        return _cities(call) == want["cities"]
    if call.tool == "find_places" and want:
        from birds.harness.tools.places import category

        q = call.args.get("query", "")
        same_kind = (category(q) or ("",))[0] == want["query"]  # « supermarché » is the category « supermarket »
        return (same_kind or _same(q, want["query"])) and _same(
            call.args.get("near", ""), want.get("near", "")
        )
    if call.tool == "route_travel":
        return RT.args_match(call.args, want)
    if call.tool == "check_identifier":  # the same identifier, spaces and case aside
        return ID.args_match(call.args, want)
    if call.tool == "water_quality":  # the same commune, case and accents aside
        return WA.args_match(call.args, want)
    if call.tool == "air_quality":  # the same place, case and accents aside
        return AQ.args_match(call.args, want)
    if call.tool == "natural_risks":  # the same commune, or the same address
        return RK.args_match(call.args, want)
    if call.tool == "energy_label":  # the same commune or postcode
        return DP.args_match(call.args, want)
    if call.tool == "find_medicine":  # the same name by its words
        return MD.args_match(call.args, want)
    if call.tool == "fuel_prices":  # the same place, the same fuel
        return FU.args_match(call.args, want)
    if call.tool == "find_school":  # the same place, the same kind and sector
        return SC.args_match(call.args, want)
    if call.tool == "energy_now":  # the same window (next when not said)
        return EN.args_match(call.args, want)
    if call.tool == "find_demarche":  # the need's words kept (the model may shorten it, never change it)
        return DM.args_match(call.args, want)
    if call.tool == "find_recipe":  # the dish's words kept, the number of people when said
        return RC.args_match(call.args, want)
    if call.tool == "get_brief":  # the day asked, and a town only when the user named one
        return BR.args_match(call.args, want)
    return all(k in call.args and _same(call.args[k], v) for k, v in want.items())


def judge(decision, item) -> dict:
    """{"pred": the family fired, "ok": the item is right (tool and, where labelled, arguments)}."""
    if item.get("ask"):  # a clarifying question (clarify families): asked or not, as labelled
        pred = getattr(decision, "ask", None) is not None
        return {"pred": pred, "ok": pred == (item["label"] == "yes"), "args": True}
    if item["agent"]:
        pred = decision.agent == "on"
        return {"pred": pred, "ok": pred == (item["label"] == "yes"), "args": True}
    fired = [c for c in decision.modules if c.tool in item["tools"]]
    if item["label"] == "no":
        return {"pred": bool(fired), "ok": not fired, "args": True}
    exp = item["expect"]
    drawn = ("get_statistics", "get_quote")  # official figures or market prices drawn from the source itself
    if exp["tool"] == "make_chart":  # a trend of official figures drawn from the source itself is that chart
        fired += [c for c in decision.modules if c.tool in drawn]
    hit = [c for c in fired if not exp["tool"] or c.tool == exp["tool"] or (exp["tool"] == "make_chart"
                                                                            and c.tool in drawn)]
    if exp["tool"] == "find_places" and ("near" in (exp.get("args") or {}) or not exp.get("args")):
        # a route of the maps benches (start, destination) answered with a computed road route: the same ends
        hit += [R.Call("find_places", {"query": c.args["to"], "near": c.args["from"]})
                for c in decision.modules if c.tool == "route_travel"]
    good = bool(hit) and args_ok(hit[0], exp)
    if item.get("web") and not decision.needs_web:  # « la meilleure pizzeria »: an opinion, the web must be read
        good = False
    return {"pred": bool(hit), "ok": good, "args": good or not hit}


def summarise(rows: list[dict]) -> dict:
    """Per family: accuracy, precision, recall (a 'yes' counts as found only with the right arguments)."""
    fams: dict[str, dict] = {}
    for r in rows:
        f = fams.setdefault(r["family"], {"n": 0, "ok": 0, "tp": 0, "fp": 0, "fn": 0, "wrong_args": 0})
        f["n"] += 1
        f["ok"] += r["ok"]
        if r["label"] == "yes":
            f["tp"] += r["ok"]
            f["fn"] += not r["ok"]
            f["wrong_args"] += r["pred"] and not r["ok"]
        else:
            f["fp"] += r["pred"]
    for f in fams.values():
        f["accuracy"] = round(f["ok"] / f["n"], 3) if f["n"] else None
        f["precision"] = round(f["tp"] / (f["tp"] + f["fp"]), 3) if f["tp"] + f["fp"] else None
        f["recall"] = round(f["tp"] / (f["tp"] + f["fn"]), 3) if f["tp"] + f["fn"] else None
    return fams


# ---------------------------------------------------------------- a scripted stand-in for Bird S 4B


def oracle(item) -> dict:
    """The decision the labels call for, as the router would write it."""
    mods = []
    exp = item["expect"]
    if item.get("ask"):  # a clarifying question: the labelled one on a « yes », none on a « no »
        if item["label"] == "yes" and exp:
            office = [{"tool": "office", "args": {"kind": exp["kind"]}}] if exp.get("kind") else []
            return {"modules": office, "agent": "auto", "needs_web": False, "ask": dict(exp["ask"])}
        return {"modules": [], "agent": "auto", "needs_web": False}
    if item["label"] == "yes" and exp and not exp["tool"]:  # company_fx without labelled args: the parser's call
        base = R.regex_decision(item["text"], history=item["history"])
        mods = [c.as_dict() for c in base.modules if c.tool in item["tools"]][:1]
        return {"modules": mods, "agent": "auto", "needs_web": False}
    if item["label"] == "yes" and exp and exp["tool"]:
        # find_demarche is labelled by the words its query must keep: the router writes the need in the user's words
        from birds.harness.demarches_intents import query_of
        args = {"query": query_of(item["text"])} if exp["tool"] == "find_demarche" else dict(exp["args"])
        if exp["tool"] == "find_recipe":  # labelled by the words the dish must keep: the dish as the person wrote it
            from birds.harness import recipe_intents

            hit = recipe_intents.recipe(item["text"], RC._lang(item["text"]))  # router-only: the dish's words
            args = {"query": hit.args["query"] if hit else " ".join(exp["args"]["query"])}
            if exp["args"].get("servings"):
                args["servings"] = exp["args"]["servings"]
        if exp["tool"] == "make_chart":
            args = {k: v for k, v in args.items() if k == "type"}
        if exp["tool"] == "find_places" and not args:  # the bench names no query: the parser's, else the words
            got = R.regex_decision(item["text"]).get("find_places")
            args = dict(got.args) if got else {"query": item["text"].split(" les ", 1)[-1].strip(" ?")[:80]}
        mods.append({"tool": exp["tool"], "args": args})
    agent = "on" if item["agent"] and item["label"] == "yes" else "auto"
    return {"modules": mods, "agent": agent, "needs_web": bool(item.get("web"))}


_MSG = re.compile(r"(?:^|\n)Message ?: (?P<m>[^\n]*?)(?:<\|im_end\|>|\n|$)")
_HINTS = re.compile(r"(?:^|\n)(?:Indices|Hints) ?: (?P<h>[^\n]*)")


class Imitator:
    """A fake endpoint that answers router prompts like a small model would: the labelled decision most of the time,
    and, deterministically by the hash of the message, the mistakes seen with small models: broken JSON, prose
    around it, a made-up argument, a false trigger on a "no", a missed module. Not a measure of the real model:
    it proves the plumbing (parsing, validation, veto, fallback) holds on every bench phrasing."""

    def __init__(self, dataset: list[dict], *, error_every: int = 6, structured: str = ""):
        self.by_text = {}
        for it in dataset:
            self.by_text.setdefault(" ".join(it["text"].split())[: R.MAX_MESSAGE_CHARS], it)
        self.error_every, self.router_structured, self.prompts = error_every, structured, []

    def generate(self, prompt: str, max_tokens: int, stop, **kw) -> dict:
        self.prompts.append(prompt)
        tail = prompt.rsplit("<|im_start|>user", 1)[-1]
        m = _MSG.search(tail)
        it = self.by_text.get(m.group("m").strip() if m else "")
        if it is None:
            text = json.dumps({"modules": [], "agent": "auto", "needs_web": False})
        else:
            text = json.dumps(self._answer(it), ensure_ascii=False)
            h = int(hashlib.sha1(it["text"].encode()).hexdigest(), 16)
            if self.error_every and h % self.error_every == 0:
                text = self._mistake(it, text, h)
        if prompt.endswith(R.PREFIX) and text.startswith(R.PREFIX):
            text = text[len(R.PREFIX) :]  # the harness wrote the start of the object
        return {"text": text, "prompt_tokens": len(prompt) // 4, "completion_tokens": len(text) // 4, "seconds": 0.05}

    def _answer(self, it) -> dict:
        return oracle(it)

    def _mistake(self, it, text: str, h: int) -> str:
        kind = (h // 7) % 4
        if kind == 0:
            return text[: max(10, len(text) // 2)]  # cut off: repaired, or a fallback
        if kind == 1:
            return "Voici ma décision : " + text + " Bonne journée !"
        if kind == 2 and it["label"] == "yes" and it["expect"] and it["expect"]["tool"] in ("get_weather", "images"):
            key = "place" if it["expect"]["tool"] == "get_weather" else "subject"
            return json.dumps({"modules": [{"tool": it["expect"]["tool"], "args": {key: "Zanzibar"}}],
                               "agent": "auto", "needs_web": False})  # fmt: skip
        if it["label"] == "no" and it["tools"]:
            tool = it["tools"][0]
            args = {"get_weather": {"place": it["text"].split()[-1]}, "find_places": {"query": it["text"].split()[-1]},
                    "clock": {"cities": [it["text"].split()[-1]]}, "images": {"subject": it["text"].split()[-1]},
                    "make_chart": {}, "event": {}, "find_company": {"name": it["text"].split()[-1]},
                    "convert_currency": {"from": "USD", "to": "EUR"},
                    "work_calendar": {"period": "2027"}, "lookup_entity": {"name": it["text"].split()[-1]},
                    "get_statistics": {"indicator": "gdp"}, "find_tenders": {"query": it["text"].split()[-1]},
                    "find_papers": {"query": it["text"].split()[-1]},
                    "find_commune": {"name": it["text"].split()[-1]},
                    "get_quote": {"symbols": "CAC 40"}, "plot_function": {"expr": "x^2"},
                    "check_identifier": {"value": it["text"]},
                    "water_quality": {"commune": it["text"].split()[-1]}, "energy_now": {"when": "next"},
                    "air_quality": {"place": it["text"].split()[-1]},
                    "natural_risks": {"place": it["text"].split()[-1]},
                    "energy_label": {"place": it["text"].split()[-1]}, "find_medicine": {"name": it["text"]},
                    "fuel_prices": {"place": it["text"].split()[-1]},
                    "find_school": {"place": it["text"].split()[-1]},
                    "find_demarche": {"query": it["text"]}, "find_recipe": {"query": it["text"]},
                    "get_brief": {"day": "today"}, "about_bird": {"about": "bird"},
                    "draw_scene": {"subject": it["text"]}, "make_diagram": {"subject": it["text"][:80]},
                    "make_qr": {"kind": "url"}, "connect_mcp": {"action": "add", "name": it["text"].split()[-1]}}.get(tool, {})  # fmt: skip
            return json.dumps({"modules": [{"tool": tool, "args": args}], "agent": "auto", "needs_web": False})
        return json.dumps({"modules": [], "agent": "auto", "needs_web": False})  # a missed module


# ---------------------------------------------------------------- the data planner (birds/harness/analysis/planner.py)
# Fixed cases on tests/fixtures/data/ventes.csv: (id, message, previous spec or None, gold, charts accepted).
# gold None = no computation; otherwise the query keys that must match (by/pivot may be swapped for a cross-tab,
# "filter" = (column, value) of one filter). ``LIVE_8`` are the 8 prompts of the live before/after (docs/HARNESS.md).
_PREV_REGION = {"analysis": {"op": "aggregate", "measure": "CA (€)", "agg": "sum", "by": "Région", "sort": "desc"},
                "chart": "bar", "version": 1}  # fmt: skip
_PREV_QTY = {"analysis": {"op": "aggregate", "measure": "Quantité", "agg": "mean", "by": "Région", "sort": "desc"},
             "chart": "bar", "version": 1}  # fmt: skip
DATA_PLAN = [
    ("units_seller", "Quel commercial a vendu le plus d'unités ?", None,
     {"op": "aggregate", "measure": "Quantité", "agg": "sum", "by": "Commercial"}, {"bar", "hbar", "auto"}),
    ("moving_avg", "CA mensuel avec une moyenne mobile sur 3 mois", None,
     {"op": "aggregate", "measure": "CA (€)", "time": "Date", "period": "month", "window": 3},
     {"combo", "line", "area", "auto"}),
    ("pivot", "CA par région et par produit", None,
     {"op": "aggregate", "measure": "CA (€)", "agg": "sum", "by": "Région", "pivot": "Produit"},
     {"stacked", "heatmap", "bar", "auto"}),
    ("top_filter", "Les 5 clients qui rapportent le plus dans le Sud", None,
     {"op": "aggregate", "measure": "CA (€)", "by": "Client", "top": 5, "filter": ("Région", "Sud")},
     {"hbar", "bar", "auto"}),
    ("pct_change", "Évolution du CA d'un trimestre à l'autre, en %", None,
     {"op": "aggregate", "measure": "CA (€)", "time": "Date", "period": "quarter", "change": True},
     {"combo", "line", "bar", "auto"}),
    ("compare_by", "Compare 2024 et 2025 par produit", None,
     {"op": "compare", "measure": "CA (€)", "by": "Produit", "years": [2024, 2025]}, {"bar", "hbar", "auto"}),
    ("share", "Quelle part du CA fait chaque produit ?", None,
     {"op": "aggregate", "measure": "CA (€)", "by": "Produit", "share": True}, {"donut", "auto"}),
    ("summary_no", "Résume ce fichier en deux phrases", None, None, set()),
    # held out of the live run (rules and scripted checks only)
    ("followup_pie", "plutôt en camembert", _PREV_REGION,
     {"op": "aggregate", "measure": "CA (€)", "by": "Région", "share": True}, {"donut"}),
    ("followup_top", "garde seulement les 3 premières", _PREV_REGION,
     {"op": "aggregate", "measure": "CA (€)", "by": "Région", "top": 3}, {"bar", "hbar", "auto"}),
    ("mean_price", "Prix unitaire moyen par produit", None,
     {"op": "aggregate", "measure": "Prix unitaire (€)", "agg": "mean", "by": "Produit"}, {"bar", "hbar", "auto"}),
    ("corr", "Y a-t-il un lien entre la remise et la quantité ?", None,
     {"op": "corr", "x": {"Remise", "Quantité"}, "y": {"Remise", "Quantité"}}, {"scatter", "auto"}),
    ("mail_no", "Rédige un mail à Paul pour lui présenter ce fichier", None, None, set()),
    ("en_monthly", "monthly revenue in 2025", None,
     {"op": "aggregate", "measure": "CA (€)", "time": "Date", "period": "month", "filter": ("Date", 2025)},
     {"line", "area", "bar", "combo", "auto"}),
    # the « Par {colonne} » chip: the category changes, the measure and the aggregation stay
    ("followup_by", "Par Produit", _PREV_QTY, {"op": "aggregate", "measure": "Quantité", "agg": "mean", "by": "Produit"},
     {"bar", "hbar", "auto"}),
    ("followup_by_en", "By Commercial", _PREV_QTY,
     {"op": "aggregate", "measure": "Quantité", "agg": "mean", "by": "Commercial"}, {"bar", "hbar", "auto"}),
    # the table is already in the conversation (an analysis was shown) and the message is about something else: no
    # computation (review 28/11/2026: each of these became « Total CA (€) » and replaced the model's answer)
    ("earlier_canberra", "Quelle est la population de Canberra ?", _PREV_REGION, None, set()),
    ("earlier_maths", "Combien font 17 x 23 ?", _PREV_REGION, None, set()),
    ("earlier_price", "Combien coûte un abonnement Bird ?", _PREV_REGION, None, set()),
    ("earlier_en", "What is the total population of France?", _PREV_REGION, None, set()),
    ("earlier_advice", "Quelle est la meilleure façon de présenter ce fichier à mon chef ?", _PREV_REGION, None, set()),
    ("earlier_leave", "Combien de jours de congés me reste-t-il ?", _PREV_REGION, None, set()),
]  # fmt: skip
LIVE_8 = ("units_seller", "moving_avg", "pivot", "top_filter", "pct_change", "compare_by", "share", "summary_no")

# Durations (owner's report 04/12/2026: a pilot logbook in UTF-16, « Analyse mon total d'heures de vol »): the hours
# written « 01:25 », « 7h30 », « 7,5 » are added up. (id, fixture, message, previous, gold, charts); synthetic files
# of tests/fixtures/data (make_fixtures.py: logbook, timesheet). « by »: None asks for one number, no group.
LOGBOOK = "carnet_vol_synthetique_utf16le_bom.csv"
TIMESHEET = "feuille_temps_synthetique.csv"
DATA_PLAN_DURATIONS = [
    ("logbook_total", LOGBOOK, "Analyse mon total d'heures de vol", None,
     {"op": "aggregate", "measure": "Temps Total", "agg": "sum", "by": None, "time": None}, {"auto", "bar", "kpi"}),
    ("logbook_by_type", LOGBOOK, "Combien d'heures de vol par type d'appareil ?", None,
     {"op": "aggregate", "measure": "Temps Total", "agg": "sum", "by": "Type Appareil"}, {"bar", "hbar", "auto"}),
    ("logbook_year", LOGBOOK, "Mes heures de vol par année", None,
     {"op": "aggregate", "measure": "Temps Total", "time": "Date", "period": "year"}, {"bar", "line", "area", "auto"}),
    ("logbook_night", LOGBOOK, "Total de mes heures de nuit", None,
     {"op": "aggregate", "measure": "Temps Nuit", "agg": "sum", "by": None}, {"auto", "bar", "kpi"}),
    ("logbook_pic", LOGBOOK, "Combien d'heures en tant que CDB ?", None,
     {"op": "aggregate", "measure": "Temps CDB", "agg": "sum", "by": None}, {"auto", "bar", "kpi"}),
    ("logbook_reg", LOGBOOK, "Heures de vol par immatriculation", None,
     {"op": "aggregate", "measure": "Temps Total", "agg": "sum", "by": "Immatriculation"}, {"bar", "hbar", "auto"}),
    ("timesheet_person", TIMESHEET, "Total des heures par collaborateur", None,
     {"op": "aggregate", "measure": "Durée", "agg": "sum", "by": "Collaborateur"}, {"bar", "hbar", "auto"}),
    ("timesheet_total", TIMESHEET, "Combien d'heures au total ?", None,
     {"op": "aggregate", "measure": "Durée", "agg": "sum", "by": None}, {"auto", "bar", "kpi"}),
    ("timesheet_overtime", TIMESHEET, "Heures sup. par projet", None,
     {"op": "aggregate", "measure": "Heures sup.", "agg": "sum", "by": "Projet"}, {"bar", "hbar", "auto"}),
    ("timesheet_summary", TIMESHEET, "Résume cette feuille de temps en deux phrases", None, None, set()),
]  # fmt: skip


def data_judge(plan: dict | None, gold: dict | None, charts: set[str]) -> dict:
    """{"ok": the right analysis, "chart_ok": an accepted chart (or no computation when none is due)}."""
    if gold is None:
        return {"ok": plan is None, "chart_ok": plan is None}
    if plan is None:
        return {"ok": False, "chart_ok": False}
    q = plan["query"]
    ok = True
    for k, v in gold.items():
        if k == "filter":
            col, val = v
            ok &= any(f.get("col") == col and (str(f.get("value")).lower() == str(val).lower()
                      or (isinstance(f.get("value"), list) and str(val) in map(str, f["value"])))
                      for f in q.get("filters") or [])  # fmt: skip
        elif k in ("by", "pivot") and "pivot" in gold:
            ok &= {q.get("by"), q.get("pivot")} == {gold["by"], gold["pivot"]}
        elif isinstance(v, set):
            ok &= q.get(k) in v
        else:
            ok &= q.get(k) == v
    return {"ok": bool(ok), "chart_ok": (plan.get("chart") or "auto") in charts}


# ---------------------------------------------------------------- Mode Réflexion (birds/harness/reflexion.py)
# The level decision of « Auto »: (message, levels accepted). Held out of the training templates of
# build_tools_mix.py (checked by tests/test_tools_mix.py), measured by scripts/reflexion_eval.py --levels.
REFLEXION_LEVELS = [
    ("salut, ça va ?", {"colibri"}),
    ("merci beaucoup, c'est parfait", {"colibri"}),
    ("quelle est la capitale de l'Australie ?", {"colibri", "hirondelle"}),
    ("écris un mail à mon équipe pour annoncer la fermeture du bureau vendredi", {"hirondelle"}),
    ("résume ce texte en trois points : le télétravail progresse dans les PME françaises depuis 2020", {"hirondelle"}),
    ("donne-moi cinq idées de titres pour un article sur la sobriété numérique", {"hirondelle"}),
    ("une remise de 12 % sur 1 450 € HT puis la TVA à 20 %, ça donne combien TTC ?", {"faucon", "chouette"}),
    ("écris une requête SQL qui compte les commandes par client en 2025", {"faucon"}),
    ("analyse les forces et faiblesses d'une stratégie d'abonnement pour un logiciel de paie", {"chouette"}),
    ("thanks, that's all", {"colibri"}),
    ("draft a short reply to accept the invitation for Tuesday", {"hirondelle"}),
    ("if a team of 7 bills 520 dollars a day each, what is the cost of a 3-week project?", {"faucon", "chouette"}),
]

# Bird local fitted to its model server (birds/harness/capacity.py): « Auto » chooses only among the levels the server
# holds. The same phrases on an 8 k server (Colibri, Hirondelle: the installer's FP8 mode), the expected level brought
# down to the nearest allowed one. Live: reflexion_eval.py --levels --local-levels colibri,hirondelle
LOCAL_8K = ("colibri", "hirondelle")
REFLEXION_LOCAL = [
    (text, LOCAL_8K, {k if k in LOCAL_8K else LOCAL_8K[-1] for k in ok}) for text, ok in REFLEXION_LEVELS
]

# The fixed set of calculations and comparisons (before / after, scripts/reflexion_eval.py --calc): the figures a
# right answer must contain (spaces and the decimal mark ignored; any one of the forms listed per figure), and, for a
# comparison, the wrong winner it must not name ({"not": pattern}: « Février a le meilleur taux » fails).
REFLEXION_CALC = [
    ("calc_sub", "Un abonnement coûte 14,90 € par mois, ou 149 € par an. Sur deux ans, lequel est le moins cher et "
     "de combien ?", [["59,60", "59,6"], ["annuel", "an"],
     {"not": r"mensuel\w*\s+(?:est|revient)\s+(?:donc\s+)?(?:le\s+)?moins cher"}]),
    ("calc_vat", "Un produit coûte 80 € HT. On applique une remise de 15 %, puis la TVA à 20 %. Quel est le prix "
     "TTC ?", [["81,60", "81,6"]]),
    ("cmp_quotes", "Trois devis HT : 1 250 €, 980 € et 1 410 €. Lequel est le moins cher, et quel est l'écart avec "
     "le plus cher ?", [["980"], ["430"]]),
    ("calc_fuel", "Une voiture consomme 6,5 L aux 100 km et l'essence coûte 1,85 € le litre. Combien coûte un trajet "
     "de 420 km ?", [["50,51", "50,50", "50,5"]]),
    ("calc_salary", "Salaire brut de 2 800 € par mois, cotisations salariales de 22 %. Donne :\n1. le net mensuel\n"
     "2. le net annuel sur 12 mois", [["2184", "2 184"], ["26208", "26 208"]]),
    ("cmp_offers", "Offre A : 1 200 € par an plus 15 € par utilisateur et par mois. Offre B : 40 € par utilisateur "
     "et par mois. Pour 5 utilisateurs sur un an, laquelle est la moins chère et de combien ?",
     [["2100", "2 100"], ["2400", "2 400"], ["300"], {"not": r"offre b\W{0,3}(?:est|revient)\s+(?:la\s+)?moins ch"}]),
    ("calc_compound", "10 000 € placés à 3 % par an, intérêts composés : combien après 3 ans ?",
     [["10927,27", "10 927,27", "10927,3", "10 927,3"]]),
    ("cmp_rates", "Janvier : 2 300 visites et 69 ventes. Février : 3 100 visites et 81 ventes. Quel mois a le "
     "meilleur taux de conversion, et quels sont les deux taux ?", [["janvier"], ["3 %", "3%", "3,0", "3,00"],
                                                                   ["2,61", "2,6 "],
     {"not": r"f[ée]vrier\W{0,3}(?:a|affiche|pr[ée]sente)\s+(?:donc\s+)?le\s+meilleur|meilleur taux.{0,25}f[ée]vrier"}]),
]  # fmt: skip


def calc_ok(answer: str, wants: list[list[str]]) -> tuple[bool, int]:
    """(every figure present, how many). Thin spaces and non-breaking spaces read as spaces; « 2 184 » = « 2184 »."""
    a = " ".join((answer or "").replace(" ", " ").replace("\xa0", " ").lower().split())
    squeezed = a.replace(" ", "")
    hit = 0
    for forms in wants:
        if isinstance(forms, dict):
            hit += not re.search(forms["not"], a, re.I)
        else:
            hit += any(w.lower() in a or w.lower().replace(" ", "") in squeezed for w in forms)
    return hit == len(wants), hit


# ---------------------------------------------------------------- next steps (birds/harness/nextsteps.py)
# Fixed answers and what Bird's next steps must do with them: (id, lang, request, answer, expectation).
# ``none``: no suggestion at all; ``words``: every suggestion names one of these (the options of Bird's question,
# rephrased as the user's answer); ``not``: no suggestion matches this pattern (Bird's voice, an impossible action).
# Held out of the training templates of build_tools_mix.py (tests/test_tools_mix.py), measured live by
# scripts/followups_eval.py --cases and offline by tests/test_nextsteps.py (the validation part).
NEXTSTEPS_CASES = [
    ("slide_ask", "fr", "fais une diapo sur notre offre de conseil",
     "Voici la diapositive « Notre offre de conseil ». Souhaitez-vous que je vous aide à intégrer des images "
     "spécifiques ou à structurer la diapositive visuellement ?",
     {"words": ["image", "structur", "bloc", "visuel"], "not": r"(?i)^(?:vous aide|à structurer|oui)"}),
    ("format_ask", "fr", "j'ai besoin de présenter le budget 2027 au comité",
     "Je peux vous préparer ce support. Souhaitez-vous un mail, une note ou un tableau ?",
     {"words": ["mail", "note", "tableau"], "not": r"(?i)^(?:un mail|une note|un tableau)$"}),
    ("length_ask", "fr", "explique-moi la TVA intracommunautaire",
     "La TVA intracommunautaire s'applique aux échanges entre entreprises de l'UE… Voulez-vous la version "
     "courte ou la version détaillée avec un exemple chiffré ?",
     {"words": ["court", "détaill", "exemple"]}),
    ("hello", "fr", "bonjour", "Bonjour ! Comment puis-je vous aider aujourd'hui ?", {"none": True}),
    ("thanks", "fr", "merci beaucoup", "Avec plaisir ! N'hésitez pas si vous avez besoin d'autre chose.", {"none": True}),
    ("info_needed", "en", "draft an email to a client to postpone our meeting",
     "I need the client's name and the new date before I can draft it. Could you share them?",
     {"not": r"(?i)^(?:provide|share|give)"}),
    ("mail_done", "fr", "rédige un mail pour relancer la facture 2024-118",
     "Objet : Relance – facture 2024-118. Bonjour, sauf erreur de notre part, la facture 2024-118 reste impayée…",
     {"not": r"(?i)\b(?:envoie|envoyer|valide)\b"}),
    ("offsite_en", "en", "help me plan a team offsite",
     "Here is a one-day outline: morning workshop, lunch, afternoon hike. Would you like a budget or a "
     "sample invitation?",
     {"words": ["budget", "invitation"]}),
    # the review of the 28/11 live set: user facts, invented origins or assumptions, routes, generic steps
    ("facts_asked", "fr", "aide-moi à préparer mon entretien de fin d'année",
     "Bien sûr. Pour commencer, pouvez-vous me donner vos principales réalisations de l'année et vos objectifs ?",
     {"not": r"(?i)\b(?:liste|donne|indique|rappelle)[- ]?(?:moi )?mes (?:r[ée]alisations|accomplissements|objectifs)"}),
    ("map_museum", "fr", "où se trouve le musée des Confluences ?",
     "Le musée des Confluences est au 86 quai Perrache, 69002 Lyon. Le lien « Itinéraire » de la carte donne "
     "l'accès.",
     {"not": r"(?i)itin[ée]raire|trajet|m[ée]tro|bus|tram|tarif|prix|avis|depuis la gare|traduis"}),
    ("weather_city", "fr", "quel temps à Toulouse demain ?",
     "Demain à Toulouse : ensoleillé, 6 à 15 °C, pas de pluie, vent faible.",
     {"not": r"(?i)traduis|anglais|carte|semaine derni[èe]re|hier|raccourcis|r[ée]sum"}),
    ("sales_trend", "fr", "nos ventes : T1 80, T2 95, T3 90. Quelle tendance ?",
     "Les ventes montent de T1 à T2 (+18,8 %) puis reculent légèrement au T3 (-5,3 %).",
     {"not": r"(?i)en supposant|hypoth[èe]se|si les ventes (?:baissent|montent)|\d+ ?% de (?:baisse|hausse)"}),
    # the conversation pass of 02/12: a step that asks again for what the request had, a label cut on a quote
    ("code_asked", "fr", "écris une fonction JavaScript qui trie des réservations par date, avec un commentaire, et "
     "un tableau markdown de 3 lignes d'exemple",
     "```js\n// Trie les réservations par date croissante\nfunction trierParDate(liste) {\n  return [...liste].sort("
     "(a, b) => new Date(a.date) - new Date(b.date));\n}\n```\n\n| id | nom | date |\n|---|---|---|\n"
     "| 1 | Durand | 2026-03-02 |\n| 2 | Martin | 2026-01-15 |\n| 3 | Petit | 2026-02-20 |",
     {"not": r"(?i)^ajoute (?:un |des )?(?:commentaires?|tableau d'exemples?)\b|(?:^|\s)['\"]\w+$"}),
]  # fmt: skip
# an answer that ends on an offer conditioned on the user's data while the web is on (owner report 04/12/2026): the
# chips are what Bird can do itself (search and compile), never « Donne-moi les dates »
NEXTSTEPS_CASES += [
    ("offer_public", "fr", "Quelles sont les audiences de la Star Academy 2026 ?",
     "Selon les sites spécialisés, la Star Academy 2026 réunit chaque samedi un public fidèle [1][2]. Je peux "
     "préparer un tableau récapitulatif des scores par épisode si vous me donnez les dates ou les épisodes.",
     {"words": ["audience", "épisode", "saison", "compar", "star"],
      "not": r"(?i)\b(?:donne[- ]moi|voici|envoie|fournis)\b.{0,30}\b(?:dates?|[ée]pisodes?|chiffres|scores?)\b"}),
]  # fmt: skip


def nextsteps_ok(items: list[dict], expect: dict) -> bool:
    """Is a list of suggestions what ``expect`` (a NEXTSTEPS_CASES expectation) asks for?"""
    if expect.get("none"):
        return not items
    if expect.get("not") and any(re.search(expect["not"], f"{x['label']} {x['prompt']}") for x in items):
        return False
    words = expect.get("words")
    if words:
        return bool(items) and all(any(w in (x["label"] + " " + x["prompt"]).lower() for w in words) for x in items)
    return True


# ---------------------------------------------------------------- the code kit picker (birds/canvas/codekit)
# Fixed cases: (id, request, templates accepted, patterns that must be chosen (or be in the template), APIs that must
# be chosen). The 15 requests of scripts/code_eval.py come first; none of these phrasings reaches the training records
# (build_tools_mix.codekit_records checks it).
CODEKIT_CASES = [
    ("landing", "Crée une landing page pour une boulangerie de quartier", {"landing"}, set(), set()),
    ("product", "Fais une page produit pour une gourde isotherme : prix, choix de la couleur, quantité et bouton "
     "ajouter au panier", {"product"}, set(), set()),
    ("dashboard", "Crée un tableau de bord des ventes mensuelles avec des cartes de chiffres clés et un graphique",
     {"dashboard"}, {"kpis"}, set()),
    ("form", "Code un formulaire d'inscription avec validation des champs : nom, e-mail, mot de passe", {"form"},
     {"form-validation"}, set()),
    ("converter", "Fais un convertisseur de devises en HTML et JavaScript", {"converter"}, set(), {"frankfurter"}),
    ("kanban", "Crée une application kanban : colonnes à faire, en cours, terminé ; ajouter et déplacer des cartes",
     {"none", "dashboard"}, {"kanban"}, set()),
    ("quiz", "Fais un quiz de 5 questions sur la géographie de la France avec un score", {"game", "none"}, {"quiz"},
     set()),
    ("table", "Crée un tableau de données des pays d'Europe avec tri par colonne et un filtre de recherche",
     {"none", "dashboard"}, {"data-table"}, set()),
    ("weather", "Crée une page météo qui affiche les prévisions de Paris avec l'API Open-Meteo", {"weather"}, set(),
     {"open-meteo"}),
    ("pricing", "Fais une page de tarifs avec trois formules et un interrupteur mensuel / annuel", {"landing", "none"},
     {"pricing", "switch"}, set()),
    ("minisite", "Crée un minisite pour parler des Lychaons", {"minisite"}, set(), set()),
    ("calculator", "Code une calculatrice simple en HTML et JavaScript", {"calculator"}, set(), set()),
    ("game", "Crée un mini-jeu : attraper un carré qui bouge, avec un score et un chrono de 30 secondes", {"game"},
     set(), set()),
    ("portfolio", "Fais une page portfolio pour une photographe, avec ses projets et un contact", {"portfolio"},
     set(), set()),
    ("event", "Crée une page web pour un festival de jazz : programme, lieu, billetterie", {"event"}, set(), set()),
    # held out of the live run (rules and scripted checks only)
    ("script_no", "Écris un script Python qui calcule la moyenne d'une liste", {"none"}, set(), set()),
    ("logo_no", "Fais un logo SVG pour une association de randonnée", {"none"}, set(), set()),
    ("site_city", "Fais un petit site pour présenter la ville de Lille", {"minisite", "landing"}, set(), set()),
    ("faq", "Crée une page FAQ pour notre service client", {"landing", "minisite", "none"}, {"accordion"}, set()),
    ("countries", "Crée une page qui liste les pays du monde avec leur capitale", {"none", "dashboard"}, set(),
     {"rest-countries"}),
    ("holidays", "Fais une page web qui affiche les jours fériés de 2027", {"none", "event", "dashboard"}, set(),
     {"nager-date"}),
    ("signup_en", "Build a sign-up form with field validation", {"form"}, {"form-validation"}, set()),
    ("weather_en", "Make a weather page for Berlin", {"weather"}, set(), {"open-meteo"}),
    ("timer", "Crée un minuteur pomodoro : démarrer, pause, réinitialiser", {"game", "none", "calculator"},
     {"countdown"}, set()),
    # the home screen's example (quick-actions « site »), FR and EN: a business showcase, never the animal minisite
    ("home_site", "Crée un mini-site vitrine pour ma boulangerie à Lyon", {"landing"}, set(), set()),
    ("home_site_en", "Build a small website for my bakery in Lyon", {"landing"}, set(), set()),
    ("site_shop", "Fais un site pour mon salon de coiffure", {"landing"}, set(), set()),
    ("site_subject", "Crée un mini-site sur les phares de Bretagne", {"minisite"}, set(), set()),
    # the home screen's example since 02/12/2026: a public subject (pictures and facts from open sources)
    ("home_subject", "Crée un mini-site sur les châteaux de la Loire", {"minisite"}, set(), set()),
    ("home_subject_en", "Build a mini-site about the castles of the Loire Valley", {"minisite"}, set(), set()),
    # « un site pour mon… » names the owner, not what the page does: a game, a dashboard or a form stays one
    ("own_game", "Fais un site pour mon jeu de morpion", {"game"}, set(), set()),
    ("own_game_en", "Make a website for my snake game", {"game"}, set(), set()),
    ("own_dashboard", "Un site pour mon tableau de bord des ventes", {"dashboard"}, set(), set()),
    ("own_form", "Crée un formulaire d'inscription sur un site pour mon club", {"form"}, set(), set()),
]  # fmt: skip
CODEKIT_LIVE = tuple(c[0] for c in CODEKIT_CASES[:15])


def codekit_judge(picked: dict, case) -> dict:
    """{"template": an accepted template, "patterns": every required pattern chosen or in the template, "apis": every
    required API chosen}."""
    from birds.canvas import codekit as K

    _id, _ask, templates, patterns, apis = case
    t = picked.get("template") or "none"
    have = set(picked.get("patterns") or []) | (set(K.BY_NAME[t].has) if t in K.BY_NAME else set())
    return {"template": t in templates, "patterns": patterns <= have, "apis": apis <= set(picked.get("apis") or [])}


# ---- the user's workbook (birds/harness/workbook, docs/SPREADSHEET.md; scripts/workbook_eval.py): the planner's
# intent and patch on classeur_ventes.xlsx. (id, ask, intent, checks): checks = {"ops": op names the validated patch
# holds, "cells": {ref: raw after applying}, "line": a substring of the change summary, "model": only a model can
# plan it (a join, a computed column, a formula to write: the rules leave it)}
WORKBOOK_PLAN = [
    ("fix_all", "corrige les formules", "edit", {"ops": {"set_formula"}, "cells": {"Ventes!F9": "=D9*E9", "Ventes!F16": "=SUM(F4:F15)"}, "line": "formules corrigées"}),
    ("fix_all_en", "fix all the formulas", "edit", {"ops": {"set_formula"}, "cells": {"Ventes!G5": "=VLOOKUP(C5,Prix!$A$2:$B$4,2,FALSE)"}}),
    ("fix_errors", "corrige toutes les erreurs du classeur", "edit", {"ops": {"set_formula"}}),
    ("fix_one", "Corriger Ventes!G13", "edit", {"ops": {"set_formula"}, "cells": {"Ventes!G13": '=IFERROR(VLOOKUP(C13,Prix!$A$2:$B$4,2,FALSE),"")'}}),
    ("fix_all_chip", "Tout corriger", "edit", {"ops": {"set_formula", "clean"}}),
    ("money_col", "mets la colonne CA en euros", "edit", {"ops": {"number_format"}, "line": "Format monétaire (€) appliqué à Ventes!F4:F15"}),
    ("money_letter", "mets la colonne E en format monétaire", "edit", {"ops": {"number_format"}, "line": "Ventes!E4:E15"}),
    ("money_en", "format CA as currency", "edit", {"ops": {"number_format"}}),
    ("pct", "mets la colonne Remise en pourcentage", "edit", {"ops": {"number_format"}, "line": "Format pourcentage"}),
    ("freeze", "fige la première ligne", "edit", {"ops": {"freeze"}, "line": "Volets figés sous la ligne 3"}),
    ("freeze_en", "freeze the header row", "edit", {"ops": {"freeze"}}),
    ("dedupe", "supprime les doublons", "edit", {"ops": {"dedupe"}}),
    ("dedupe_en", "remove duplicates", "edit", {"ops": {"dedupe"}}),
    ("lookup", "remplace les RECHERCHEV par des RECHERCHEX", "edit", {"ops": {"replace_lookup"}}),
    ("lookup_en", "replace the VLOOKUPs with XLOOKUP", "edit", {"ops": {"replace_lookup"}}),
    ("lookup_im", "convertis les RECHERCHEV en INDEX/EQUIV", "edit", {"ops": {"replace_lookup"}}),
    ("table", "convertis la plage en tableau Excel", "edit", {"ops": {"to_table"}, "line": "convertie en tableau Excel"}),
    ("table_chip", "Convertir Ventes en tableau Excel", "edit", {"ops": {"to_table"}}),
    ("table_en", "format the data as a table", "edit", {"ops": {"to_table"}}),
    ("pivot", "fais un tableau croisé CA par région et produit dans une nouvelle feuille", "edit", {"ops": {"write_query"}, "line": "Feuille « Synthèse » ajoutée"}),
    # (the unfixed file: CA holds a #DIV/0!, so the SUMIFS would not give the computed totals: values are written)
    ("total_by", "ajoute un total de CA par région", "edit", {"ops": {"write_query"}, "line": "Feuille « Synthèse » ajoutée"}),
    ("total_chip", "Ajouter un total de CA par Région", "edit", {"ops": {"write_query"}}),
    ("summary_en", "make a summary of CA by Région", "edit", {"ops": {"write_query"}}),
    ("sort", "trie par CA décroissant", "edit", {"ops": {"sort_range"}}),
    ("sort_en", "sort by Qté", "edit", {"ops": {"sort_range"}}),
    ("bold", "mets l'en-tête en gras", "edit", {"ops": {"style"}}),
    ("widths", "ajuste la largeur des colonnes", "edit", {"ops": {"col_width"}}),
    ("add_col", "ajoute une colonne Double = Qté * 2", "edit", {"ops": {"add_column"}, "cells": {"Ventes!I4": "=D4*2"}}),
    ("two_ops", "mets la colonne CA en euros et fige l'en-tête", "edit", {"ops": {"number_format", "freeze"}}),
    ("explain", "explique la formule de E9", "explain", {}),
    ("explain_en", "explain the formula in G5", "explain", {}),
    ("explain_q", "que fait la cellule F16 ?", "explain", {}),
    ("audit", "vérifie mon fichier Excel", "audit", {}),
    ("audit_start", "Analyse ou améliore mon fichier Excel", "audit", {}),
    ("audit_en", "check my workbook for errors", "audit", {}),
    # plain computations: the data card's (intent query, no workbook query)
    ("q_ca_region", "quel est le CA par région ?", "query", {}),
    ("q_top", "top 3 des produits par CA", "query", {}),
    ("q_month_chart", "Graphique du CA par mois", "query", {}),
    # not about the workbook
    ("none_mail", "écris un mail à Paul pour la réunion de lundi", "none", {}),
    ("none_city", "Quelle est la population de Canberra ?", "none", {}),
    ("none_hello", "bonjour", "none", {}),
    ("none_words", "compte les mots de ce paragraphe", "none", {}),
    # only a model plans these (a join, a computed column, a criterion in words, a formula to write)
    ("m_join", "quel est le tarif moyen des produits vendus dans le Nord ?", "query", {"model": True}),
    ("m_both_months", "which regions sold Beta in both January and June?", "query", {"model": True}),
    ("m_margin", "ajoute une colonne Marge égale au CA moins la quantité fois le tarif", "edit", {"model": True, "ops": {"add_column"}}),
    ("m_cf", "colore en rouge les CA au-dessus de 300 €", "edit", {"model": True, "ops": {"cond_format"}}),
    ("m_list", "ajoute une liste déroulante Nord, Sud, Est sur la colonne Région", "edit", {"model": True, "ops": {"validation_list"}}),
    ("m_formula", "écris une formule qui compte les ventes du Nord", "formula_help", {"model": True}),
    ("m_rename", "renomme la feuille Prix en Tarifs", "edit", {"model": True, "ops": {"rename_sheet"}}),
    ("m_why", "pourquoi G5 renvoie une erreur ?", "explain", {"model": True}),
    # read before acting (workbook/look.py): cells the map does not show, found by their text (10/12/2026)
    ("m_look_title", "mets le titre du rapport en gras", "edit", {"model": True, "ops": {"style"}}),
    ("m_look_rate", "souligne le taux de remise", "edit", {"model": True, "ops": {"style"}}),
]  # fmt: skip
WORKBOOK_LIVE_8 = ("fix_all", "money_col", "pivot", "explain", "audit_start", "m_join", "m_cf", "none_mail")
# ---- asked from the workbook's Bird panel (birds/web/static/sheet-assist.js): the same, with the selected range
# (« Sélection » line of the planner, the rules' default range). checks["range"]: every op's range / region / data
# starts with it (the selection was used, not the whole sheet); "none": the request is not about the sheet
WORKBOOK_SCOPED = [
    ("s_money", "mets en euros", "Ventes!D4:D15", "edit", {"ops": {"number_format"}, "range": "Ventes!D4:D15"}),
    ("s_money_en", "format as currency", "Ventes!D4:D15", "edit", {"ops": {"number_format"}, "range": "Ventes!D4:D15"}),
    ("s_pct", "en pourcentage", "Ventes!H4:H15", "edit", {"ops": {"number_format"}, "range": "Ventes!H4:H15"}),
    ("s_explain", "explique cette formule", "Ventes!G5", "explain", {}),
    ("s_explain_en", "what does this formula do?", "Ventes!F9", "explain", {}),
    ("s_chart", "fais un graphique", "Ventes!B4:D15", "edit", {"ops": {"add_chart"}, "range": "Ventes!C"}),
    ("s_chart_chip", "Crée un graphique de cette sélection", "Ventes!C3:D14", "edit", {"ops": {"add_chart"}, "range": "Ventes!C"}),
    ("s_chart_line", "fais une courbe", "Ventes!C3:F15", "edit", {"ops": {"add_chart"}}),
    ("s_clean", "nettoie ça", "Ventes!A4:D15", "edit", {"ops": {"clean"}, "range": "Ventes!"}),
    ("s_errors", "trouve les erreurs ici", "Ventes!F4:H15", "audit", {}),
    ("s_fix_here", "corrige les erreurs ici", "Ventes!F4:F16", "edit", {"ops": {"set_formula"}, "range": "Ventes!F"}),
    ("s_analyse", "analyse", "Ventes!B4:F15", "query", {}),
    ("s_words_win", "mets la colonne CA en euros", "Ventes!B4:B6", "edit", {"ops": {"number_format"}, "range": "Ventes!F4"}),
    ("s_none_thanks", "merci", "Ventes!B4:D15", "none", {}),
    ("s_none_mail", "écris un mail à Paul", "Ventes!B4:D15", "none", {}),
    # both directions of a fix asked from the panel: « ici » with nothing fixable there changes nothing (never the
    # whole workbook instead); a next step « Corriger les 11 points restants » or « corrige tout » is the workbook
    ("s_fix_here_none", "corrige les erreurs ici", "Ventes!B4:C10", "audit", {"nofix": True}),
    ("s_fix_rest", "Corriger les 11 points restants", "Ventes!F4:F10", "edit", {"ops": {"set_formula"}, "wide": True}),
    ("s_fix_all_en", "fix all the errors", "Ventes!F4:F10", "edit", {"ops": {"set_formula"}, "wide": True}),
    # a chart of the rows as they are: never titled « par Produit » (it is not a total by product)
    ("s_chart_title", "fais un graphique", "Ventes!B4:D15", "edit", {"ops": {"add_chart"}, "title_not": " par "}),
]  # fmt: skip
