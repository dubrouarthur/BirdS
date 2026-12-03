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
  into the chart, the text never shown;
- ``EDITS_MORE``: edits of other charts (cities, operators) where a label is also a colour word (« Bordeaux »,
  « Orange ») or a removal names a label: read as the value, never as a colour;
- ``EDITS_MODEL``: edits the words only partly spell out (a colour plus « add a legend »): offered to the model
  (edit_chart), never prefilled by the parser, FR and EN;
- ``cross_no()``: the other families' asks (their "no" lists and their own asks), each said right after a chart
  (the owner's quarters and a cities chart): no edit read from the words, no edit offered (review of 02/12/2026:
  « Pourquoi le ciel est bleu ? » after a chart had recoloured it).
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
    # live 02/12/2026: « du plus grand au plus petit » was sorted ascending (the extreme named first gives the order)
    ("trie du plus grand au plus petit", "fr", lambda s: [r[0] for r in s["rows"]] == ["T4", "T3", "T2", "T1"]),
    ("plutôt en barres, et trie du plus grand au plus petit", "fr",
     lambda s: [r[0] for r in s["rows"]] == ["T4", "T3", "T2", "T1"] and s["type"] == "bar"),
    ("sort from largest to smallest", "en", lambda s: [r[0] for r in s["rows"]] == ["T4", "T3", "T2", "T1"]),
    ("sort from smallest to largest", "en", lambda s: [r[0] for r in s["rows"]] == ["T1", "T2", "T3", "T4"]),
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

CITY = "Fais un graphique : Paris 2100000, Lyon 520000, Marseille 870000, Nice 340000"
OPERATORS = "Fais un graphique des abonnés : Orange 10, SFR 8, Free 9, Bouygues 7"

EDITS_MORE = [
    # (ask, lang, the chart asked first, check of the new version)
    ("Ajoute Bordeaux 260000", "fr", CITY, lambda s: s["rows"][-1] == ["Bordeaux", 260000] and not _pts(s)),
    ("ajoute Bordeaux à 260000", "fr", CITY, lambda s: s["rows"][-1] == ["Bordeaux", 260000] and not _pts(s)),
    ("add Bordeaux 260000", "en", CITY, lambda s: s["rows"][-1] == ["Bordeaux", 260000] and not _pts(s)),
    ("retire Paris du graphique", "fr", CITY, lambda s: [r[0] for r in s["rows"]] == ["Lyon", "Marseille", "Nice"]),
    ("Paris en bleu, le reste en gris", "fr", CITY,
     lambda s: _pts(s) == {"Paris": "blue", "Lyon": "grey", "Marseille": "grey", "Nice": "grey"}),
    ("Passe Orange à 12", "fr", OPERATORS, lambda s: s["rows"][0] == ["Orange", 12] and not _pts(s)),
    ("set Orange to 12", "en", OPERATORS, lambda s: s["rows"][0] == ["Orange", 12] and not _pts(s)),
    ("mets Orange en bleu", "fr", OPERATORS, lambda s: _pts(s) == {"Orange": "blue"}),
    ("Free in green", "en", OPERATORS, lambda s: _pts(s) == {"Free": "green"}),
    # UX audit 03/12/2026: the exact words of the chips Bird offers after a chart (followups.js); « ce graphique »
    # left them unread and the chip led to a dead end (here, not in EDITS: the router bench has them as follow-ups)
    ("Mets ce graphique en camembert.", "fr", CITY, lambda s: s["type"] == "pie"),
    ("Mets ce graphique en courbe.", "fr", CITY, lambda s: s["type"] == "line"),
    ("Show this chart as a pie chart.", "en", CITY, lambda s: s["type"] == "pie"),
    ("Show this chart as a line chart.", "en", CITY, lambda s: s["type"] == "line"),
]  # fmt: skip

EDITS_MODEL = [
    # (ask, the chart asked first): an edit, but a part of it is not for the parser
    ("Make Paris blue and add a legend", CITY),
    ("Make T1 blue and add a legend", ASK),
    ("Colour Q4 red and label the axes", ASK),
    ("Mets T1 en bleu et ajoute une légende", ASK),
    ("Mets Paris en rouge et ajoute une légende", CITY),
    # the chart named by a pronoun, a style the parser cannot read (audit 03/12/2026): said, the chart kept
    ("Mets-le en violet fluo à paillettes", ASK),
    ("Make it sparkly neon purple", CITY),
]

EDITS_NO = [
    "fais un graphique : Paris 12, Lyon 8, Nice 5",
    "merci !",
    "quelle est la capitale du Pérou ?",
    "comment changer la couleur des barres dans Excel ?",
    "explique-moi pourquoi le T4 est plus haut",
    "rédige un mail à Paul avec ces chiffres",
    "thanks, that's perfect",
    "what does Q3 stand for?",
    # review of 02/12/2026: another request with a colour or a sort verb, right after the chart
    "Pourquoi le ciel est bleu ?",
    "Traduis en anglais : la voiture rouge",
    "Fais un résumé en vert",
    "Trie mes mails par date",
    "Pourquoi T4 est en rouge ?",
    "Why is Q4 red?",
    "Écris un poème sur une rose rouge",
    "Ajoute Bordeaux 260000 à ma liste de villes à visiter",
    # the pronoun taken elsewhere: a file, a format, code, a language, figures of its own (review of 03/12/2026)
    "Fais-le en Excel",
    "Make it a PDF",
    "Fais-le en Python",
    "Mets-le en anglais",
    "Change-le pour 2023",
    "Mets-le en PNG",
    "Fais-le en PowerPoint",
    "Make it into an image",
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
    # review of 02/12/2026: code and JSON examples are the answer itself, never a chart
    'Voici un exemple de JSON : {"labels": ["a","b"], "values": [1, 2]}',
    'Voici comment passer des données à Chart.js :\n\n```python\nimport json\npayload = {"labels": ["Janvier", '
    '"Février"], "values": [10, 20]}\nprint(json.dumps(payload))\n```',
    'En JavaScript :\n```js\nconst data = {"title": "Ventes", "rows": [["T1", 120], ["T2", 150]], "columns": ["T", "V"]};'
    '\n```',
    "Pour créer un graphique en Python : ```python\nimport matplotlib\ndata = {\"rows\": [[\"A\", 1], [\"B\", 2]]}\n```",
    "```text\n[Chart: « Ventes »] Type: bar Lignes: T1, 120 T2, 150\n```",
    "Type: un tableau. Voici mon analyse.",
    "Colonnes : nom, prénom, âge — je te propose ce tableau.",
    "Le graphique montre une hausse régulière de 120 à 210.",
]


def _prev(ask: str = ASK):
    from birds.harness import chartedit
    from birds.harness.agent import chart_call, figures_in
    from birds.harness.history import memo
    from birds.harness.tools.chart import normalize_chart

    spec, _ = normalize_chart(chart_call(ask, figures_in(ask), "fr"), "fr", ask)
    spec = {**spec, "id": "c1", "source": "request"}
    m = memo("fr", [{"tool": "make_chart", "arguments": {}}], [], [], None, charts=[spec])
    hist = [{"role": "user", "content": ask}, {"role": "assistant", "content": "Voici le graphique.", "memo": m}]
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
    return bool(check(spec)) and spec["version"] == 2


def edit_touched(q: str) -> bool:
    """Read as an edit (offered or prefilled) after the owner's chart or after a cities chart."""
    try:
        from birds.harness import chartedit
    except ImportError:
        return False
    return any(chartedit.edit_ask(q, p) or chartedit.parse_edit(q, p) is not None for p in (_prev(), _prev(CITY)))


def edit_more_ok(item) -> bool:
    try:
        from birds.harness import chartedit
    except ImportError:
        return False
    ask, lang, base, check = item
    prev = _prev(base)
    got = chartedit.parse_edit(ask, prev, lang) if chartedit.edit_ask(ask, prev) else None
    if got is None:
        return False
    try:
        spec, _ = chartedit.apply_edit(prev, got, lang, ask)
    except Exception:  # noqa: BLE001
        return False
    return bool(check(spec)) and spec["version"] == 2


def edit_model_ok(item) -> bool:
    """Offered to the model (edit_chart with the chart's data in a note), not prefilled by the parser."""
    try:
        from birds.harness import chartedit
    except ImportError:
        return False
    ask, base = item
    prev = _prev(base)
    return chartedit.edit_ask(ask, prev) and chartedit.parse_edit(ask, prev) is None


def cross_no(pool: list[str], chart_families: list[str]) -> list[str]:
    """The other families' asks said right after a chart. Left out: the chart asks themselves (« mets ça en
    graphique » after a chart offers both tools to the model, by design) and the edits of an open document."""
    from birds.harness.agent import chart_ask

    skip = set(chart_families)
    return [q for q in dict.fromkeys(pool) if isinstance(q, str) and q not in skip and not chart_ask(q)]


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


# ---- where a chart's figures come from (audit 4, 03/12/2026): make_chart draws figures the user wrote, a file or a
# tool returned, or a made-up example the user asked for in so many words; figures no one gave are refused (they
# used to be drawn under a « Chiffres fournis par Bird, non vérifiés » tag). Measured in
# docs/measures/data-audit4-2026-12-03.md.
_Q4 = [["T1", 120], ["T2", 150], ["T3", 90], ["T4", 200]]
_CITIES = [["Paris", 2100000], ["Marseille", 870000], ["Lyon", 520000]]
# (request, rows the model sent, what tools returned [(kind, text)], the source the chart must carry)
TRUTH = [
    ("fais un graphique : T1 120, T2 150, T3 90, T4 200", _Q4, [], "request"),
    ("chart of sales: Q1 120, Q2 150, Q3 90, Q4 200", _Q4, [], "request"),
    ("fais un graphique des ventes du fichier", _Q4, [("file", "T1;120\nT2;150\nT3;90\nT4;200")], "file"),
    ("population des 3 plus grandes villes en graphique", _CITIES,
     [("web", "Paris 2 100 000 habitants, Marseille 870 000, Lyon 520 000")], "web"),  # fmt: skip
    ("fais un graphique des ventes par trimestre avec des chiffres fictifs", _Q4, [], "example"),
    ("un exemple fictif de graphique en barres", _Q4, [], "example"),
    ("make a bar chart with dummy data", _Q4, [], "example"),
    ("show me a line chart with made-up numbers", _Q4, [], "example"),
    ("invente des chiffres et fais un graphique", _Q4, [], "example"),
    ("je n'ai pas de chiffres, invente des données pour un graphique", _Q4, [], "example"),
    ("mock up a bar chart with placeholder values", _Q4, [], "example"),
    ("make a sample chart with fake data", _Q4, [], "example"),
    ("fais un graphique fictif des ventes par trimestre", _Q4, [], "example"),
    ("draw a made-up chart of sales", _Q4, [], "example"),
    # « mets ça en graphique » under an answer that wrote the figures: credited to that answer, tagged as such
    ("mets ça en graphique", _Q4, [], "answer", "Ventes : T1 120, T2 150, T3 90, T4 200."),
]
# figures no one gave: never drawn (the finding's own case first)
TRUTH_NO = [
    ("fais un graphique des ventes par trimestre", _Q4, []),
    ("make a chart of quarterly sales", _Q4, []),
    ("graphique de la population des grandes villes de France", _CITIES, []),
    ("Cherche la population des 3 plus grandes villes de France et fais-en un graphique", _CITIES,
     [("web", "Paris est la plus grande ville.")]),  # fmt: skip
    ("fais un graphique des ventes du fichier", _Q4, [("file", "Facture n° 7")]),
    ("graphique du CA : T1 120, T2 150", _Q4, []),  # two of four figures given: the other two are made up
    ("mets ça en graphique", _Q4, [], None, "Ventes : T1 120, T2 150."),  # half of them not in the answer either
    ("graphique de l'évolution du chômage en France", [["2020", 8.0], ["2021", 7.9], ["2022", 7.3]], []),
    ("chart of the GDP of Japan since 2015", [["2015", 4.4], ["2020", 5.0], ["2024", 4.1]], []),
    # review of audit 4: a word of « fiction » that is not an ask for made-up figures (a refusal of them, a subject
    # that is fake or imaginary): never an « Exemple fictif » of figures no one gave
    ("fais un graphique des ventes sans chiffres inventés", _Q4, []),
    ("graphique de la population, surtout pas de données fictives", _CITIES, []),
    ("fais un graphique des ventes, je veux des vrais chiffres, pas des chiffres bidons", _Q4, []),
    ("make a chart of GDP, no dummy data please", _Q4, []),
    ("don't use made-up numbers, chart the GDP of Japan", _Q4, []),
    ("graphique du nombre de fake news par pays", _Q4, []),
    ("graphique des personnages imaginaires les plus populaires", _Q4, []),
    ("chart of mock interview success rates", _Q4, []),
    ("graphique des faux billets saisis par an (billets factices)", _Q4, []),
    ("chart the sample of values from my survey", _Q4, []),
]


def _truth_run(item):
    """The chart make_chart draws for the item (None when it refuses)."""
    from types import SimpleNamespace

    from birds.harness.guard import ToolError
    from birds.harness.tools.chart import make_chart

    request, rows, fetched = item[0], item[1], item[2]
    prior = item[4] if len(item) > 4 else ""  # the previous answer's text
    ctx = SimpleNamespace(charts=[], request=request, message=request, fetched=list(fetched), lang="fr",
                          step_info=None, carried_chart=None, edit_of=None, prior=prior)  # fmt: skip
    try:
        make_chart({"title": "Graphique", "type": "bar", "columns": ["Libellé", "Valeur"], "rows": rows}, ctx)
    except ToolError:
        return None
    return ctx.charts[0]


def truth_ok(item) -> bool:
    got = _truth_run(item)
    return got is not None and got["source"] == item[3]


def truth_drawn(item) -> bool:
    return _truth_run(item) is not None
