"""Charts family of the trigger bench (scripts/trigger_bench.py): the type chosen from the shape of the data, follow-up
edits of the chart just shown, and charts written as text in the answer (live report of 02/12/2026, owner:
« ventes par trimestre » drawn as a line, then « change la couleur des barres… » answered with the chart's syntax
as text). Measured in docs/measures/charts-2026-12-02.md.

- ``SHAPES``: (ask with the user's figures, the type the harness must draw) — quarters, days and categories are
  bars, a time series a line, parts of a whole a pie, the type the user names wins;
- ``EDITS``: (ask, lang, check of the new version) after the owner's chart — colours per bar, every bar, type,
  horizontal, sort, title, add / remove / change a value, rename, FR and EN; each must be read as an edit
  (``chartedit.edit_ask``) and give a valid new version (``parse_edit`` + ``apply_edit``);
- ``EDITS_NO``: what is said after a chart that is not a change to it (a new chart, a question, thanks);
- ``LEAKS``: answers that write a chart as text (the owner's case, the memo syntax, the tool's JSON): read back
  into the chart, the text never shown.
"""

from __future__ import annotations

ASK = "Fais un graphique : ventes par trimestre, T1 120, T2 150, T3 170, T4 210"

SHAPES = [
    (ASK, "bar"),  # the owner's live case
    ("graphique : CA par trimestre, Q1 40, Q2 55, Q3 61, Q4 70", "bar"),
    ("fais un histogramme : Q1 40, Q2 55, Q3 61, Q4 70", "bar"),
    ("fais un graphique du CA : Trimestre 1 : 80, Trimestre 2 : 95, Trimestre 3 : 90", "bar"),
    ("fais un graphique des visites : lundi 120, mardi 135, mercredi 160, jeudi 150", "bar"),
    ("graphique des ventes par ville : Paris 120, Lyon 80, Nice 45", "bar"),
    ("make a chart: Q1 10, Q2 12, Q3 15, Q4 18", "bar"),
    ("chart of sales by region: North 40, South 25, East 30", "bar"),
    ("CA 2022 : 1,2 M€, 2023 : 1,5 M€, 2024 : 1,9 M€. Fais un graphique", "line"),
    ("fais un graphique des ventes : janvier 120, février 135, mars 160", "line"),
    ("évolution des ventes par trimestre : T1 120, T2 150, T3 170, T4 210, en graphique", "line"),
    ("graphique des ventes par trimestre en courbe : T1 120, T2 150, T3 170", "line"),
    ("plot this: 2019 10, 2020 14, 2021 9, 2022 17", "line"),
    ("répartition du budget : loyer 40 %, salaires 45 %, divers 15 %, fais un graphique", "pie"),
    ("make a pie chart: rent 1200, food 400, transport 150", "pie"),
    ("graphique en barres : 2021 100, 2022 120, 2023 130", "bar"),
]

EDIT = "Change la couleur des barres en bleu pour T1, vert pour T2, orange pour T3 et rouge pour T4."


def _pts(s):
    return (s.get("colors") or {}).get("points") or {}


EDITS = [
    (EDIT, "fr", lambda s: _pts(s) == {"T1": "blue", "T2": "green", "T3": "orange", "T4": "red"}),
    ("mets toutes les barres en vert", "fr", lambda s: set(_pts(s).values()) == {"green"} and len(_pts(s)) == 4),
    ("Mets T4 en orange et les autres barres en gris.", "fr",
     lambda s: _pts(s) == {"T1": "grey", "T2": "grey", "T3": "grey", "T4": "orange"}),
    ("T1 et T2 en bleu, T3 en gris", "fr", lambda s: _pts(s) == {"T1": "blue", "T2": "blue", "T3": "grey"}),
    ("colorie le 1er trimestre en violet", "fr", lambda s: _pts(s) == {"T1": "purple"}),
    ("trie par valeur décroissante", "fr", lambda s: [r[0] for r in s["rows"]] == ["T4", "T3", "T2", "T1"]),
    ("trie du plus petit au plus grand", "fr", lambda s: [r[0] for r in s["rows"]] == ["T1", "T2", "T3", "T4"]),
    ("en barres horizontales", "fr", lambda s: s.get("horizontal") is True and s["type"] == "bar"),
    ("en camembert", "fr", lambda s: s["type"] == "pie"),
    ("refais-le en courbe", "fr", lambda s: s["type"] == "line"),
    ("change le titre en « CA 2026 par trimestre »", "fr", lambda s: s["title"] == "CA 2026 par trimestre"),
    ("ajoute T5 230", "fr", lambda s: s["rows"][-1] == ["T5", 230]),
    ("retire T2", "fr", lambda s: [r[0] for r in s["rows"]] == ["T1", "T3", "T4"]),
    ("mets T2 à 160", "fr", lambda s: s["rows"][1] == ["T2", 160]),
    ("renomme T1 en Trimestre 1", "fr", lambda s: s["rows"][0][0] == "Trimestre 1"),
    ("make T1 red and T4 green", "en", lambda s: _pts(s) == {"T1": "red", "T4": "green"}),
    ("colour all bars purple", "en", lambda s: set(_pts(s).values()) == {"purple"}),
    ("sort by value, highest first", "en", lambda s: s["rows"][0][0] == "T4"),
    ("show it as horizontal bars", "en", lambda s: s.get("horizontal") is True),
    ("as a pie chart", "en", lambda s: s["type"] == "pie"),
    ("remove Q2", "en", lambda s: [r[0] for r in s["rows"]] == ["T1", "T3", "T4"]),
    ("set Q3 to 180", "en", lambda s: s["rows"][2] == ["T3", 180]),
]  # fmt: skip

EDITS_NO = [
    "fais un graphique : Paris 12, Lyon 8, Nice 5",
    "merci !",
    "quelle est la capitale du Pérou ?",
    "comment changer la couleur des barres dans Excel ?",
    "explique-moi pourquoi le T4 est plus haut",
    "rédige un mail à Paul avec ces chiffres",
    "thanks, that's perfect",
    "what does Q3 stand for?",
]

LEAKS = [
    # the owner's live answer
    "[Chart: « Ventes par trimestre »] Type: bar Colonnes: Libellé, Valeur Lignes: T1, 120, bleu T2, 150, vert T3, 170, "
    "orange T4, 210, rouge Unité: unités",
    "Voici le graphique mis à jour :\n\n[Chart: « Ventes par trimestre »]\nType: bar\nColonnes: Libellé, Valeur\n"
    "Lignes: T1, 120, bleu ; T2, 150, vert ; T3, 170, orange ; T4, 210, rouge\n\nLes couleurs sont appliquées.",
    "graphique affiché : « Ventes par trimestre » (bar) colonnes Libellé / Valeur — T1 120 ; T2 150 ; T3 170 ; T4 210",
    '```json\n{"title": "Ventes par trimestre", "type": "bar", "columns": ["T", "V"], "rows": [["T1", 120], '
    '["T2", 150], ["T3", 170], ["T4", 210]]}\n```',
    '{"name": "make_chart", "arguments": {"title": "Ventes", "labels": ["T1", "T2", "T3", "T4"], '
    '"values": [120, 150, 170, 210]}}',
    "[Graphique : « Ventes »]\nType : barres\nLignes : T1 : 120 ; T2 : 150 ; T3 : 170 ; T4 : 210",
    "[Chart: « Sales »] Type: line Columns: Quarter, Sales Rows: Q1, 120 Q2, 150 Q3, 170 Q4, 210",
    "Here it is: [Chart: « Sales by quarter »] Type: bar Rows: Q1, 120, blue Q2, 150, green Q3, 170, orange Q4, 210, red",
]
LEAKS_NO = [
    "Les ventes progressent : le T4 (210) est le meilleur trimestre.",
    "Type: un tableau. Voici mon analyse.",
    "Colonnes : nom, prénom, âge — je te propose ce tableau.",
    "Le graphique montre une hausse régulière de 120 à 210.",
]


def _prev():
    from birds.harness import chartedit
    from birds.harness.agent import chart_call, figures_in
    from birds.harness.history import memo
    from birds.harness.tools.chart import normalize_chart

    spec, _ = normalize_chart(chart_call(ASK, figures_in(ASK), "fr"), "fr", ASK)
    spec = {**spec, "id": "c1", "source": "request"}
    m = memo("fr", [{"tool": "make_chart", "arguments": {}}], [], [], None, charts=[spec])
    hist = [{"role": "user", "content": ASK}, {"role": "assistant", "content": "Voici le graphique.", "memo": m}]
    return chartedit.previous_chart(hist)


def shape_ok(item) -> bool:
    from birds.harness.agent import chart_call, figures_in

    ask, kind = item
    got = figures_in(ask)
    return bool(got) and chart_call(ask, got, "en" if ask.isascii() else "fr")["type"] == kind


def edit_ok(item) -> bool:
    """Read as a change of the chart, and the new version is the one asked (validated by apply_edit)."""
    try:
        from birds.harness import chartedit
    except ImportError:  # before 02/12/2026: no follow-up edit of a chart
        return False
    ask, lang, check = item
    prev = _prev()
    if not chartedit.edit_ask(ask, prev):
        return False
    got = chartedit.parse_edit(ask, prev, lang)
    if got is None:
        return False
    try:
        spec, _ = chartedit.apply_edit(prev, got, lang, ask)
    except Exception:  # noqa: BLE001
        return False
    return bool(check(spec)) and spec["version"] == 2 and 2 <= len(spec.get("next") or []) <= 3


def edit_touched(q: str) -> bool:
    try:
        from birds.harness import chartedit
    except ImportError:
        return False
    return chartedit.edit_ask(q, _prev())


def leak_ok(text: str) -> bool:
    """The chart written as text is read back (4 rows) and none of its syntax stays in what is shown."""
    try:
        from birds.harness import chartedit
    except ImportError:
        from birds.web.backends import strip_memo, strip_tool_echo  # what was applied before: the text stays

        shown = strip_tool_echo(strip_memo(text))
        return not any(w in shown for w in ("Type", "Lignes", "rows", "Rows", "colonnes", "{", "graphique affiché"))
    got = chartedit.leaked_chart(text)
    if got is None:
        return False
    args, rest = got
    return len(args["rows"]) == 4 and not any(w in rest for w in ("Type", "Lignes", "rows", "Rows", "colonnes", "{"))


def leak_touched(text: str) -> bool:
    try:
        from birds.harness import chartedit
    except ImportError:
        return False
    return chartedit.leaked_chart(text) is not None
