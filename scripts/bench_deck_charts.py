"""Charts in decks and documents (family ``deck_chart_sense`` of scripts/trigger_bench.py; measured in
docs/measures/deck-charts-2026-12-02.md). Offline, deterministic: each case replays what the writer model or a tool
gives (a ``::: chart`` block, an official series, a chart of the chat) through the code a real turn runs, and checks
what the person would see:

- ``WRITER``: (request, kind, writer's text, expected) — a deck or document written on a data topic, through the
  progressive route (``dsl.parse``, ``progressive.check_figures``, ``turn.finish_doc``, then the final checks of
  ``canvas_web.settle_charts`` when it exists). ``chart``: a chart is shown and passes the guard
  (``birds.harness.chartsense.guard``: a type that fits the data, no pie of more than 5 slices or of years, no Total
  row, at most 4 series, bars from zero, horizontal bars for long labels, a title, a takeaway computed from the
  figures, a source line); ``table``: the figures stay as a table, no chart (mixed units); ``none``: no chart at all
  (figures no one gave, even under a source the writer typed);
- ``STATS``: an official series (get_statistics) placed by the planner: drawn, its source AND licence shown;
- ``OFFICE``: the office files (make_slides / make_document outside the canvas): a chart of the model's own figures
  never goes into the file, an open-data chart keeps « Source : … · licence » in the .pptx and the .docx.

- ``CONTINUITY``: the next turns — an official chart redrawn by the writer keeps its source and licence, the chat's
  chart placed into an English document speaks English, a table of a tool's series in an office file is charted
  and credited.

``score()`` returns (passed, total, share of data decks carrying a valid chart, share of charts passing the guard).
"""

from __future__ import annotations

import io
import tempfile
from pathlib import Path
from types import SimpleNamespace

# (request, kind, the writer's text, expected: chart | table | none)
WRITER = [
    ("Fais une présentation sur nos ventes : Paris 120, Lyon 80, Nice 45, Lille 60, Nantes 52, Rennes 38, Metz 21, "
     "Brest 19, Tours 25, Dijon 30, Caen 18, Pau 12", "deck",
     "# Ventes par ville\n::: chart type=pie\nParis: 120\nLyon: 80\nNice: 45\nLille: 60\nNantes: 52\nRennes: 38\n"
     "Metz: 21\nBrest: 19\nTours: 25\nDijon: 30\nCaen: 18\nPau: 12\n:::", "chart"),
    ("Présentation du budget : loyer 40, salaires 45, divers 15, total 100", "deck",
     "# Le budget\n::: chart type=bar unit=\"k€\"\nLoyer: 40\nSalaires: 45\nDivers: 15\nTotal: 100\n:::", "chart"),
    ("Fais un deck sur nos ventes par trimestre : T1 120, T2 150, T3 170, T4 210", "deck",
     "# Les ventes\n::: chart type=line unit=\"k€\"\nT1: 120\nT2: 150\nT3: 170\nT4: 210\n:::", "chart"),
    ("Présentation : chiffre d'affaires 2021 1,2 M€, 2022 1,5 M€, 2023 1,9 M€", "deck",
     "# Le chiffre d'affaires\n::: chart type=pie unit=\"M€\"\n2021: 1,2\n2022: 1,5\n2023: 1,9\n:::", "chart"),
    ("Fais un document : marge 31 %, CA 1,2 M€, clients 450", "doc",
     "# Nos indicateurs\n::: chart\nMarge: 31 %\nCA: 1,2 M€\nClients: 450\n:::", "table"),
    ("Fais une présentation sur le vélo en ville", "deck",
     "# Le vélo progresse\n::: chart type=bar unit=\"%\" source=\"INSEE\"\n2019: 3\n2021: 5\n2023: 7\n:::", "none"),
    ("Fais une présentation sur le télétravail", "deck",
     "# Le télétravail\n::: chart type=bar unit=\"%\"\n2019: 22\n2021: 38\n2023: 33\n:::", "none"),
    ("Make a deck about our regions: Auvergne-Rhône-Alpes 42, Provence-Alpes-Côte d'Azur 35, Nouvelle-Aquitaine 28",
     "deck", "# Regions\n::: chart type=bar\nAuvergne-Rhône-Alpes: 42\nProvence-Alpes-Côte d'Azur: 35\n"
     "Nouvelle-Aquitaine: 28\n:::", "chart"),
    ("Rapport sur nos agences : A 12, B 15, C 9, D 22, E 17, F 8, G 11, H 19, I 14, J 10", "doc",
     "# Les agences\n::: chart type=bar\nA: 12\nB: 15\nC: 9\nD: 22\nE: 17\nF: 8\nG: 11\nH: 19\nI: 14\nJ: 10\n:::",
     "chart"),
    ("Présentation des visites : 2019 120, 2020 n/d, 2021 135, 2022 160, 2023 172", "deck",
     "# Les visites\n::: chart type=line\n2019: 120\n2020: n/d\n2021: 135\n2022: 160\n2023: 172\n:::", "chart"),
    ("Fais un deck, montre l'évolution en courbe : T1 120, T2 150, T3 170, T4 210", "deck",
     "# L'évolution\n::: chart type=line\nT1: 120\nT2: 150\nT3: 170\nT4: 210\n:::", "chart"),
    ("Présentation de la répartition du temps : réunions 30 %, code 45 %, support 25 %", "deck",
     "# Notre temps\n::: chart type=pie unit=\"%\"\nRéunions: 30\nCode: 45\nSupport: 25\n:::", "chart"),
    ("Make a deck: sales by city, Boston 40, Denver 25, Austin 52, Miami 31", "deck",
     "# Sales by city\n::: chart\nBoston: 40\nDenver: 25\nAustin: 52\nMiami: 31\n:::", "chart"),
    ("Make a report: revenue 2020 10, 2021 12, 2022 15, 2023 18, 2024 21", "doc",
     "# Revenue\n::: chart unit=\"M$\"\n2020: 10\n2021: 12\n2022: 15\n2023: 18\n2024: 21\n:::", "chart"),
    ("Présentation : ventes par produit et par an, A 10 12 14 16 18 20, B 8 9 11 12 13 15", "deck",
     "# Les produits\n::: chart type=bar\n| | 2019 | 2020 | 2021 | 2022 | 2023 | 2024 |\n"
     "| A | 10 | 12 | 14 | 16 | 18 | 20 |\n| B | 8 | 9 | 11 | 12 | 13 | 15 |\n:::", "chart"),
    ("Deck: visits per channel, web 50 40 30 20 10 5, store 10 12 14 16 18 20, phone 5 5 6 6 7 7, mail 1 2 3 4 5 6, "
     "fax 1 1 1 1 1 1, app 9 8 7 6 5 4", "deck",
     "# Channels\n::: chart\n| | Web | Store | Phone | Mail | Fax | App |\n| Mon | 50 | 10 | 5 | 1 | 1 | 9 |\n"
     "| Tue | 40 | 12 | 5 | 2 | 1 | 8 |\n| Wed | 30 | 14 | 6 | 3 | 1 | 7 |\n:::", "chart"),
    ("Rédige un rapport sur la fréquentation : 2020 4 200, 2021 5 100, 2022 6 300, 2023 7 050", "doc",
     "# La fréquentation\n::: chart type=line\n2020: 4 200\n2021: 5 100\n2022: 6 300\n2023: 7 050\n:::", "chart"),
    ("Make a deck about market shares: us 34 %, Alpha 28 %, Beta 21 %, Gamma 9 %, Delta 5 %, others 3 %", "deck",
     "# Market shares\n::: chart type=pie unit=\"%\"\nUs: 34\nAlpha: 28\nBeta: 21\nGamma: 9\nDelta: 5\nOthers: 3\n:::",
     "chart"),
    ("Fais une présentation sur l'inflation en France", "deck",
     "# L'inflation\n::: chart type=line unit=\"%\" source=\"Eurostat\"\n2021: 2,1\n2022: 5,9\n2023: 5,7\n:::", "none"),
]  # fmt: skip

EUROSTAT_LICENCE = "Eurostat, réutilisation autorisée avec mention de la source"  # sources.EUROSTAT_LICENSE
LICENCES = ("réutilisation autorisée", "CC BY")
UNEMPLOYMENT = {"type": "line", "unit": "%", "title": "Taux de chômage, France", "columns": ["Année", "France"],
                "rows": [["2015", 10.4], ["2019", 8.4], ["2024", 7.3]],
                "data_source": {"label": "Eurostat", "dataset": "une_rt_a", "license": EUROSTAT_LICENCE,
                                "url": "https://ec.europa.eu/eurostat/databrowser/view/une_rt_a"}}  # fmt: skip
GDP = {"type": "bar", "unit": "Md$", "title": "PIB 2023", "columns": ["Pays", "PIB"],
       "rows": [["Allemagne", 4456], ["Royaume-Uni", 3340], ["France", 3031], ["Italie", 2255], ["Espagne", 1581],
                ["Pays-Bas", 1118], ["Suisse", 885], ["Pologne", 811], ["Belgique", 632], ["Suède", 593]],
       "data_source": {"label": "Banque mondiale", "dataset": "NY.GDP.MKTP.CD", "license": "CC BY 4.0",
                       "url": "https://data.worldbank.org/indicator/NY.GDP.MKTP.CD"}}  # fmt: skip
STATS = [("unemployment", UNEMPLOYMENT), ("gdp", GDP)]

OFFICE = ["model_chart_left_out", "pptx_source_licence", "docx_source_licence"]

# the planner's structured output (progressive.schema, field ``chart_type``): (lang, request, the planned chart slide,
# the type drawn). The model's choice is kept when it fits the series, a known false trigger is corrected.
PLAN = [
    ("fr", "présentation sur le chômage en France depuis 2015", {"indicator": "unemployment", "chart_type": "line"},
     "line"),
    ("fr", "présentation sur le chômage en France depuis 2015", {"indicator": "unemployment", "chart_type": "pie"},
     "line"),
    ("fr", "présentation sur le chômage en France depuis 2015", {"indicator": "unemployment", "chart_type": "bar"},
     "bar"),
    ("en", "a deck on unemployment in France since 2015", {"indicator": "unemployment", "chart_type": ""}, "line"),
    ("fr", "rapport sur le PIB des pays européens", {"indicator": "gdp", "chart_type": "line"}, "bar"),
    ("en", "a report on the GDP of European countries", {"indicator": "gdp", "chart_type": "pie"}, "bar"),
]  # fmt: skip


def _numbers(text: str) -> set[float]:
    from birds.canvas import figures

    return figures.numbers(text)


def canvas_turn(request: str, kind: str, text: str, lang: str = "fr") -> dict:
    """The progressive route on the writer's text: parse, check the figures, finish, the final checks."""
    from birds.canvas import dsl, turn
    from birds.canvas import progressive as pg

    repairs: list[str] = []
    doc = dsl.parse(text, kind, lang, repairs)
    allowed = _numbers(request)
    for b in doc.get("blocks") or []:
        pg.check_figures(b, allowed, kind)
    turn.finish_doc(doc, kind, request, lang, repairs)
    try:
        from birds.web import canvas_web

        settle = getattr(canvas_web, "settle_charts", None)
    except ImportError:
        settle = None
    if settle is not None:
        settle(doc, request, None, lang, repairs, words=request)
    return dsl.validate(doc)


def charts_of(doc: dict) -> list[dict]:
    return [p for b in doc.get("blocks") or [] for p in b.get("parts") or [] if p.get("t") == "chart"]


def _guard(part: dict, request: str) -> list[str]:
    from birds.harness import chartsense

    return chartsense.guard(part, request)


def writer_ok(case) -> bool:
    request, kind, text, want = case
    lang = "en" if request.isascii() else "fr"
    doc = canvas_turn(request, kind, text, lang)
    charts = charts_of(doc)
    if want == "none":
        return not charts
    if want == "table":
        return not charts and any(p.get("t") == "table" for b in doc["blocks"] for p in b.get("parts") or [])
    return len(charts) == 1 and not _guard(charts[0], request)


def _pipeline():
    from birds.canvas import progressive as pg

    def tool(name, args, ctx=None):
        spec = dict(STATS_BY[args.get("indicator")])
        ctx = SimpleNamespace(charts=[spec])
        step = SimpleNamespace(error=None, flags=[], info={})
        vals = "; ".join(f"{r[0]} {r[1]}" for r in spec["rows"])
        return step, f"Graphique affiché, données réelles {spec['data_source']['label']}. {vals}. Ne redessine pas", ctx

    env = pg.Env(llm=None, tok=None, lang="fr", words="présentation", kind="deck", aid="a0123456789ab",
                 emit=lambda e: None, finder=None, tool=tool, level="faucon", structured="")  # fmt: skip
    return pg, pg.Pipeline(env)


STATS_BY = dict(STATS)


def stats_ok(case) -> bool:
    indicator, _spec = case
    pg, pipe = _pipeline()
    part, _facts = pipe.statistics(pg.Item(title="x", visual="chart", data="statistics", indicator=indicator))
    if not part:
        return False
    line = str(part.get("source") or "")
    return any(w in line for w in LICENCES) and not _guard(part, "")


def plan_ok(case) -> bool:
    """The plan read and validated (parse_outline), the series fetched, the type drawn."""
    import json

    lang, request, slide, want = case
    pg, pipe = _pipeline()
    filler = [{"title": f"S{i}", "intent": "x", "layout": "bullets", "visual": "none", "data": "none"} for i in range(4)]
    plan = {"title": "T", "audience": "a", "message": "m", "slides": filler + [
        {"title": "Les chiffres", "intent": "x", "layout": "chart", "visual": "chart", "data": "statistics",
         "places": "France", **slide}]}  # fmt: skip
    o = pg.parse_outline(json.dumps(plan), "deck", request, lang, [])
    if o is None or o.items[-1].data != "statistics":
        return False
    part, _ = pipe.statistics(o.items[-1])
    return bool(part) and part["type"] == want and not _guard(part, request)


def _office_ctx(spec: dict):
    return SimpleNamespace(charts=[spec], workspace=Path(tempfile.mkdtemp()), request="", http=None, images=[],
                           places=[], config=None)  # fmt: skip


def office_ok(case) -> bool:
    from birds.harness.tools.files import file_media

    if case == "model_chart_left_out":
        spec = {"id": "c1", "title": "Ventes", "type": "bar", "unit": "", "columns": ["", "Ventes"],
                "rows": [["A", 10], ["B", 12]], "source": "model"}  # fmt: skip
        return not [m for m in file_media(_office_ctx(spec), "x", web=False) if m.kind == "chart"]
    media = [m for m in file_media(_office_ctx({"id": "c1", **UNEMPLOYMENT, "source": "data"}), "x", web=False)
             if m.kind == "chart"]  # fmt: skip
    if not media:
        return False
    out = Path(tempfile.mkdtemp())
    if case == "pptx_source_licence":
        from pptx import Presentation

        from birds.harness.office_deck import build

        build(out / "d.pptx", "Chômage", [{"title": "Le chômage recule", "chart": media[0].id}], "", "fr", {},
              media=media)  # fmt: skip
        texts = [sh.text_frame.text for s in Presentation(str(out / "d.pptx")).slides for sh in s.shapes
                 if sh.has_text_frame]  # fmt: skip
        return any("Source" in t and "Eurostat" in t and "réutilisation autorisée" in t for t in texts)
    from docx import Document

    from birds.harness.office_doc import build

    build(out / "d.docx", "Chômage", [{"heading": "Le chômage", "content": "Il recule.", "figures": [media[0].id]}],
          media=media)  # fmt: skip
    text = "\n".join(p.text for p in Document(str(out / "d.docx")).paragraphs)
    return "Eurostat" in text and "réutilisation autorisée" in text


# the next turns (review of 2026-12-02): what was true stays true and sourced when the chart moves or is redrawn —
# the official series redrawn by the writer (« passe le graphique en barres », reordered), the chat's chart placed
# into an English document, a table of a tool's series in an office file
CONTINUITY = ["redraw_as_bars", "redraw_reordered", "insert_in_english", "office_table_of_a_series"]


def _redrawn(case: str) -> dict:
    from birds.canvas import dsl
    from birds.canvas import progressive as pg
    from birds.web import canvas_web

    part, _ = _pipeline()[1].statistics(pg.Item(title="x", visual="chart", data="statistics", indicator="unemployment"))
    base = dsl.validate({"kind": "deck", "title": "T", "lang": "fr",
                         "blocks": [{"id": "b1", "title": "Le chômage", "parts": [part]}]})  # fmt: skip
    lines = dsl._part_dsl(base["blocks"][0]["parts"][0])
    if case == "redraw_as_bars":
        lines[0] = lines[0].replace("type=line", "type=bar")
    else:
        lines = [lines[0], *reversed(lines[1:-1]), lines[-1]]
    new = dsl.parse("# Le chômage\n" + "\n".join(lines), "deck")["blocks"][0]["parts"][0]
    doc = {**base, "blocks": [{"id": "b1", "title": "Le chômage", "parts": [new]}]}
    canvas_web.settle_charts(doc, "passe le graphique en barres", base, "fr", [], words="passe le graphique en barres")
    return dsl.validate(doc)["blocks"][0]["parts"][0]


def continuity_ok(case: str) -> bool:
    if case.startswith("redraw"):
        p = _redrawn(case)
        return p.get("t") == "chart" and any(w in str(p.get("source")) for w in LICENCES) and not _guard(p, "")
    if case == "insert_in_english":
        from birds.canvas import inserts

        part = inserts.chart_part({**UNEMPLOYMENT, "title": "Unemployment"})
        doc = {"kind": "doc", "lang": "en", "title": "T",
               "blocks": [{"id": "b1", "title": "Intro", "parts": [{"t": "text", "text": "x"}]}]}  # fmt: skip
        put = inserts.plan("insert this chart into the document", doc, [part], None, "en")
        got = put[0][0]["block"]["parts"][0] if put else {}
        return str(got.get("alt", "")).startswith("Line chart") and "Source:" in got.get("alt", "") and \
            " depuis " not in str(got.get("headline"))  # fmt: skip
    from birds.harness import chartsense
    from birds.harness.tools.files import _options

    ctx = SimpleNamespace(request="un document sur le chômage", said="", message="", fetched=[],
                          charts=[{**UNEMPLOYMENT, "source": "data"}], grounding=None)  # fmt: skip
    opts = _options({}, ctx)
    spec = {"type": "line", "unit": "%", "title": "Chômage", "columns": ["", "France"],
            "rows": [list(r) for r in UNEMPLOYMENT["rows"]]}  # fmt: skip
    out = chartsense.grounded(spec, opts.get("known"), opts.get("user") or "", "fr", *([opts["series"]] if
                              "series" in opts else []))  # fmt: skip
    return out is not None and any(w in chartsense.source_line(out.get("src")) for w in LICENCES)


def score() -> dict:
    """Every case once: passed / total per family, and the two shares of docs/measures/deck-charts-2026-12-02.md."""
    w = [writer_ok(c) for c in WRITER]
    s = [stats_ok(c) for c in STATS]
    o = [office_ok(c) for c in OFFICE]
    pl = [plan_ok(c) for c in PLAN]
    co = [continuity_ok(c) for c in CONTINUITY]
    data = [ok for c, ok in zip(WRITER, w, strict=True) if c[3] == "chart"] + s
    shown = []
    for c in WRITER:
        lang = "en" if c[0].isascii() else "fr"
        shown += [(c, p) for p in charts_of(canvas_turn(c[0], c[1], c[2], lang))]
    reasons: dict[str, int] = {}
    for c, p in shown:
        for r in _guard(p, c[0]):
            reasons[r] = reasons.get(r, 0) + 1
    shape_rules = {"no_headline", "no_source", "no_title"}  # what the reader is told, apart from the chart's shape
    return {
        "writer": (sum(w), len(w)),
        "stats": (sum(s), len(s)),
        "office": (sum(o), len(o)),
        "plan": (sum(pl), len(pl)),
        "continuity": (sum(co), len(co)),
        "data_docs_with_valid_chart": (sum(data), len(data)),
        "charts_passing_guard": (sum(not _guard(p, c[0]) for c, p in shown), len(shown)),
        "charts_right_shape": (sum(not set(_guard(p, c[0])) - shape_rules for c, p in shown), len(shown)),
        "guard_reasons": dict(sorted(reasons.items())),
        "invented_charts_shown": sum(1 for c, _ in shown if c[3] == "none"),
        "mixed_units_charted": sum(1 for c, _ in shown if c[3] == "table"),
        "failures": [c[2].split("\n", 1)[0] for c, ok in zip(WRITER, w, strict=True) if not ok]
        + [c[0] for c, ok in zip(STATS, s, strict=True) if not ok] + [c for c, ok in zip(OFFICE, o, strict=True) if not ok]
        + [f"plan {c[2]}" for c, ok in zip(PLAN, pl, strict=True) if not ok]
        + [c for c, ok in zip(CONTINUITY, co, strict=True) if not ok],
    }


if __name__ == "__main__":
    import json
    import sys

    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
    print(json.dumps(score(), ensure_ascii=False, indent=1))
