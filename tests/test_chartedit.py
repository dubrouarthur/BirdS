"""Charts: type from the shape of the data, follow-up edits as new versions, a chart written as text repaired
(birds/harness/chartedit.py; live report of 02/12/2026, owner)."""

import json

import httpx
import pytest

from birds.harness import Agent, Config, FakeClient, chartedit
from birds.harness.agent import chart_call, figures_in
from birds.harness.guard import ToolError
from birds.harness.history import MEMO_LABELS, chart_line, memo
from birds.harness.tools import StaticBackend
from birds.harness.tools.chart import label_shape, normalize_chart

ASK = "Fais un graphique : ventes par trimestre, T1 120, T2 150, T3 170, T4 210"
EDIT = "Change la couleur des barres en bleu pour T1, vert pour T2, orange pour T3 et rouge pour T4."
# what the live model printed instead of a chart (owner's report)
LEAK = (
    "[Chart: « Ventes par trimestre »] Type: bar Colonnes: Libellé, Valeur Lignes: T1, 120, bleu T2, 150, vert "
    "T3, 170, orange T4, 210, rouge Unité: unités"
)


class Tok:
    def apply_chat_template(self, messages, tools=None, enable_thinking=False, tokenize=False,
                            add_generation_prompt=False):  # fmt: skip
        return json.dumps({"tools": [t["function"]["name"] for t in tools or []], "messages": messages},
                          ensure_ascii=False)  # fmt: skip


def call(name, **args):
    params = "".join(
        f"<parameter={k}>\n{v if isinstance(v, str) else json.dumps(v, ensure_ascii=False)}\n</parameter>\n"
        for k, v in args.items()
    )
    return f"<tool_call>\n<function={name}>\n{params}</function>\n</tool_call>"


def make(tmp_path, outputs):
    llm = FakeClient(outputs)
    return Agent(llm, Tok(), Config(workspace=tmp_path), search=StaticBackend([]), http=httpx.Client()), llm


def first_chart(lang="fr"):
    spec, _ = normalize_chart(chart_call(ASK, figures_in(ASK), lang), lang, ASK)
    return {**spec, "id": "c1", "source": "request"}


def history_after(spec, ask=ASK, lang="fr"):
    m = memo(lang, [{"tool": "make_chart", "arguments": {}}], [], [], None, charts=[spec])
    return [{"role": "user", "content": ask}, {"role": "assistant", "content": "Voici le graphique.", "memo": m}]


# ---------------------------------------------------------------- 1. the type from the shape of the data


@pytest.mark.parametrize(
    "labels, shape",
    [
        (["T1", "T2", "T3", "T4"], "period"),
        (["Q1", "Q2", "Q3"], "period"),
        (["1er trimestre", "2e trimestre", "3e trimestre"], "period"),
        (["lundi", "mardi", "mercredi"], "period"),
        (["janvier", "juillet"], "period"),
        (["janvier", "février", "mars"], "time"),
        (["2021", "2022", "2023"], "time"),
        (["T1 2025", "T2 2025", "T3 2025"], "time"),
        (["2026-01", "2026-02", "2026-03"], "time"),
        (["Paris", "Lyon", "Marseille"], "category"),
    ],
)
def test_label_shape(labels, shape):
    assert label_shape(labels) == shape


@pytest.mark.parametrize(
    "ask, kind",
    [
        (ASK, "bar"),  # the owner's case: quarters compared, never a line
        ("graphique : CA par trimestre, Q1 40, Q2 55, Q3 61, Q4 70", "bar"),
        ("fais un graphique des visites : lundi 120, mardi 135, mercredi 160", "bar"),
        ("CA 2022 : 1,2 M€, 2023 : 1,5 M€, 2024 : 1,9 M€. Fais un graphique", "line"),
        ("fais un graphique des ventes : janvier 120, février 135, mars 160", "line"),
        ("évolution des ventes par trimestre : T1 120, T2 150, T3 170, T4 210, en graphique", "line"),
        ("graphique des ventes par trimestre en courbe : T1 120, T2 150, T3 170", "line"),
        ("répartition du budget : loyer 40 %, salaires 45 %, divers 15 %, fais un graphique", "pie"),
        ("graphique des ventes par ville : Paris 120, Lyon 80, Nice 45", "bar"),
        ("make a chart: Q1 10, Q2 12, Q3 15, Q4 18", "bar"),
    ],
)
def test_the_harness_chart_type_follows_the_data(ask, kind):
    assert chart_call(ask, figures_in(ask), "fr")["type"] == kind


def test_a_line_asked_by_the_model_on_quarters_is_drawn_as_bars_unless_the_user_asked_for_a_line():
    args = {"title": "Ventes", "type": "line", "columns": ["T", "V"], "rows": [["T1", 1], ["T2", 2], ["T3", 3]]}
    spec, notes = normalize_chart(args, "fr", ASK)
    assert spec["type"] == "bar" and any("not a time series" in n for n in notes)
    assert normalize_chart(args, "fr", "trace la courbe des ventes")[0]["type"] == "line"
    years = {**args, "rows": [["2021", 1], ["2022", 2], ["2023", 3]]}
    assert normalize_chart(years, "fr", "fais un graphique")[0]["type"] == "line"


def test_the_title_is_the_subject_the_user_named():
    assert chart_call(ASK, figures_in(ASK), "fr")["title"] == "Ventes par trimestre"


# ---------------------------------------------------------------- 2. follow-up edits, a new version each time


def test_the_previous_chart_is_read_back_from_the_memo_with_its_state():
    spec, _ = chartedit.apply_edit(first_chart(), {"colors": {"T1": "bleu"}, "horizontal": True}, "fr", EDIT)
    prev = chartedit.previous_chart(history_after(spec))
    assert prev["rows"] == [["T1", 120], ["T2", 150], ["T3", 170], ["T4", 210]]
    assert prev["colors"] == {"points": {"T1": "blue"}} and prev["horizontal"] and prev["version"] == 2
    assert prev["source"] == "request" and prev["title"] == "Ventes par trimestre"


EDITS = [
    # (request, lang, the edit the words are read as, a check of the new version)
    (EDIT, "fr", {"colors": {"T1": "blue", "T2": "green", "T3": "orange", "T4": "red"}},
     lambda s: s["colors"]["points"] == {"T1": "blue", "T2": "green", "T3": "orange", "T4": "red"}),
    ("mets toutes les barres en vert", "fr", {"colors": {"all": "green"}},
     lambda s: set(s["colors"]["points"].values()) == {"green"} and len(s["colors"]["points"]) == 4),
    ("Mets T4 en orange et les autres barres en gris.", "fr", None,
     lambda s: s["colors"]["points"] == {"T1": "grey", "T2": "grey", "T3": "grey", "T4": "orange"}),
    ("T1 et T2 en bleu, T3 en gris", "fr", None,
     lambda s: s["colors"]["points"] == {"T1": "blue", "T2": "blue", "T3": "grey"}),
    ("trie par valeur décroissante", "fr", {"sort": "desc"}, lambda s: [r[0] for r in s["rows"]] == ["T4", "T3", "T2", "T1"]),
    ("trie du plus petit au plus grand", "fr", {"sort": "asc"}, lambda s: s["rows"][0][0] == "T1"),
    ("en barres horizontales", "fr", {"horizontal": True}, lambda s: s["horizontal"] and s["type"] == "bar"),
    ("en camembert", "fr", {"type": "pie"}, lambda s: s["type"] == "pie"),
    ("refais-le en courbe", "fr", {"type": "line"}, lambda s: s["type"] == "line"),
    ("change le titre en « CA 2026 par trimestre »", "fr", {"title": "CA 2026 par trimestre"},
     lambda s: s["title"] == "CA 2026 par trimestre"),
    ("ajoute T5 230", "fr", {"add": {"T5": "230"}}, lambda s: s["rows"][-1] == ["T5", 230]),
    ("retire T2", "fr", {"remove": ["T2"]}, lambda s: [r[0] for r in s["rows"]] == ["T1", "T3", "T4"]),
    ("mets T2 à 160", "fr", {"set": {"T2": "160"}}, lambda s: s["rows"][1] == ["T2", 160]),
    ("renomme T1 en Trimestre 1", "fr", {"rename": {"T1": "Trimestre 1"}}, lambda s: s["rows"][0][0] == "Trimestre 1"),
    ("make T1 red and T4 green", "en", {"colors": {"T1": "red", "T4": "green"}},
     lambda s: s["colors"]["points"] == {"T1": "red", "T4": "green"}),
    ("colour all bars purple", "en", {"colors": {"all": "purple"}}, lambda s: set(s["colors"]["points"].values()) == {"purple"}),
    ("sort by value, highest first", "en", {"sort": "desc"}, lambda s: s["rows"][0][0] == "T4"),
    ("show it as horizontal bars", "en", {"horizontal": True}, lambda s: s["horizontal"]),
    ("as a pie chart", "en", {"type": "pie"}, lambda s: s["type"] == "pie"),
    ("remove Q2", "en", {"remove": ["Q2"]}, lambda s: [r[0] for r in s["rows"]] == ["T1", "T3", "T4"]),
]  # fmt: skip


@pytest.mark.parametrize("ask, lang, want, check", EDITS, ids=[e[0][:40] for e in EDITS])
def test_follow_up_edits_make_a_new_version(ask, lang, want, check):
    prev = chartedit.previous_chart(history_after(first_chart()))
    got = chartedit.parse_edit(ask, prev, lang)
    assert got is not None and chartedit.edit_ask(ask, prev)
    if want is not None:
        assert got == want
    spec, changes = chartedit.apply_edit(prev, got, lang, ask)
    assert check(spec) and spec["version"] == 2 and changes and spec["source"] == "request"


def test_an_edit_never_invents_a_number_and_names_the_labels_when_wrong():
    prev = chartedit.previous_chart(history_after(first_chart()))
    with pytest.raises(ToolError, match="not in the user's message"):
        chartedit.apply_edit(prev, {"add": {"T5": 999}}, "fr", "ajoute un cinquième trimestre")
    with pytest.raises(ToolError, match="labels are: T1, T2, T3, T4"):
        chartedit.apply_edit(prev, {"colors": {"T9": "bleu"}}, "fr", "T9 en bleu")
    with pytest.raises(ToolError, match="not a colour"):
        chartedit.apply_edit(prev, {"colors": {"T1": "plaid"}}, "fr", "")
    with pytest.raises(ToolError, match="changes nothing"):
        chartedit.apply_edit(prev, {"type": "bar"}, "fr", "")


@pytest.mark.parametrize(
    "ask",
    ["fais un graphique : Paris 12, Lyon 8, Nice 5", "merci !", "quelle est la capitale du Pérou ?",
     "comment changer la couleur des barres dans Excel ?"],
)  # fmt: skip
def test_what_is_not_an_edit_of_the_chart_shown(ask):
    prev = chartedit.previous_chart(history_after(first_chart()))
    assert not chartedit.edit_ask(ask, prev)


def test_owner_scenario_turn_two_through_the_agent_makes_a_new_version(tmp_path):
    agent, llm = make(tmp_path, ["Les quatre barres ont maintenant chacune leur couleur."])
    run = agent.run(EDIT, history=history_after(first_chart()))
    step = run.steps[0]
    assert step.tool == "edit_chart" and not step.error
    chart = run.charts[0]
    assert chart["version"] == 2 and chart["type"] == "bar" and chart["source"] == "request"
    assert chart["colors"]["points"] == {"T1": "blue", "T2": "green", "T3": "orange", "T4": "red"}
    assert "make_chart" not in json.loads(llm.prompts[0])["tools"]


def test_an_edit_the_words_do_not_spell_out_is_left_to_the_model(tmp_path):
    out = call("edit_chart", colors={"T4": "rouge"})
    agent, llm = make(tmp_path, [out, "T4 est en rouge."])
    run = agent.run("mets en valeur le meilleur trimestre avec une couleur vive", history=history_after(first_chart()))
    prompt = json.loads(llm.prompts[0])
    assert "edit_chart" in prompt["tools"] and "La réponse précédente montrait ce graphique" in prompt["messages"][-1][
        "content"]
    assert run.charts[0]["colors"]["points"] == {"T4": "red"}


# ---------------------------------------------------------------- 3. a chart written as text


def test_the_owners_leaked_syntax_is_read_back():
    args, rest = chartedit.leaked_chart("Voici le graphique mis à jour :\n\n" + LEAK + "\n\nLes couleurs sont appliquées.")
    assert args["rows"] == [["T1", 120], ["T2", 150], ["T3", 170], ["T4", 210]] and args["type"] == "bar"
    assert args["colors"]["points"] == {"T1": "blue", "T2": "green", "T3": "orange", "T4": "red"}
    assert "Type:" not in rest and "Les couleurs sont appliquées." in rest


@pytest.mark.parametrize(
    "text",
    [
        LEAK,
        '```json\n{"title": "Ventes par trimestre", "type": "bar", "columns": ["T", "V"], "rows": [["T1", 120], '
        '["T2", 150], ["T3", 170], ["T4", 210]]}\n```',
        '{"name": "make_chart", "arguments": {"title": "Ventes", "labels": ["T1", "T2", "T3", "T4"], '
        '"values": [120, 150, 170, 210]}}',
        "graphique affiché : « Ventes par trimestre » (bar) colonnes Libellé / Valeur — T1 120 ; T2 150 ; T3 170 ; T4 210",
        "[Graphique : « Ventes »]\nType : barres\nLignes : T1 : 120 ; T2 : 150 ; T3 : 170 ; T4 : 210",
        "[Chart: « Sales »] Type: line Columns: Quarter, Sales Rows: Q1, 120 Q2, 150 Q3, 170 Q4, 210",
    ],
)
def test_leaked_chart_shapes(text):
    got = chartedit.leaked_chart(text)
    assert got is not None and len(got[0]["rows"]) == 4
    assert "rows" not in got[1] and "Lignes" not in got[1] and "Type" not in got[1]


def test_owner_scenario_leak_becomes_the_chart_and_is_never_shown(tmp_path):
    # the model wrote the chart as text instead of calling a tool: the harness makes it the new version
    agent, llm = make(tmp_path, [LEAK + "\n\nJ'ai appliqué les couleurs demandées."])
    hist = history_after(first_chart())
    run = agent.run("Fais ressortir chaque trimestre avec sa propre couleur, comme je te l'ai décrit.", history=hist)
    assert "Type:" not in run.answer and "Lignes" not in run.answer and "[Chart" not in run.answer
    assert run.charts and run.charts[-1]["colors"]["points"]["T4"] == "red" and run.charts[-1]["version"] == 2


def test_no_leak_in_plain_text():
    assert chartedit.leaked_chart("Les ventes progressent : le T4 (210) est le meilleur trimestre.") is None
    assert chartedit.leaked_chart("Type: un tableau. Voici mon analyse.") is None


# ---------------------------------------------------------------- review of 02/12/2026: the model decides

CITY = "Fais un graphique : Paris 2100000, Lyon 520000, Marseille 870000, Nice 340000"


def city_chart():
    spec, _ = normalize_chart(chart_call(CITY, figures_in(CITY), "fr"), "fr", CITY)
    return {**spec, "id": "c1", "source": "request"}


@pytest.mark.parametrize(
    "ask, base",
    [("Pourquoi le ciel est bleu ?", ASK), ("Traduis en anglais : la voiture rouge", ASK),
     ("Supprime Paris de mes favoris", CITY), ("Trie mes mails par date", CITY),
     ("Range les villes par population décroissante dans un tableau", CITY), ("Fais un résumé en vert", CITY),
     ("durée du trajet Paris Bordeaux", CITY), ("Pourquoi T4 est en rouge ?", ASK)],
)  # fmt: skip
def test_another_request_after_a_chart_never_edits_it(tmp_path, ask, base):
    # the parser read a colour or a sort verb in any request said after a chart and ran edit_chart itself
    agent, _ = make(tmp_path, ["Voici ma réponse."])
    run = agent.run(ask, history=history_after(first_chart() if base == ASK else city_chart(), ask=base))
    assert not any(s.tool == "edit_chart" for s in run.steps) and not run.charts
    assert run.answer == "Voici ma réponse."


def test_with_the_router_on_an_edit_is_prefilled_only_when_it_chose_a_chart(tmp_path):
    from types import SimpleNamespace

    from birds.harness.router import Call, Decision

    agent, _ = make(tmp_path, ["ok"])
    hist = history_after(first_chart())
    other = SimpleNamespace(active=True, decision=Decision(modules=[], source="model"))
    chart = SimpleNamespace(active=True, decision=Decision(modules=[Call("make_chart", {})], source="model"))
    assert agent._chart_edit("mets T1 en bleu", hist, other, False) is None  # the router answered in words
    prev, hint = agent._chart_edit("mets T1 en bleu", hist, chart, False)
    assert hint == {"colors": {"T1": "blue"}} and prev["rows"][0][0] == "T1"


@pytest.mark.parametrize(
    "ask, base, check",
    [("Ajoute Bordeaux 260000", CITY, lambda s: s["rows"][-1] == ["Bordeaux", 260000]),
     ("retire Paris du graphique", CITY, lambda s: [r[0] for r in s["rows"]] == ["Lyon", "Marseille", "Nice"]),
     ("Paris en bleu, le reste en gris", CITY, lambda s: s["colors"]["points"]["Paris"] == "blue")],
)  # fmt: skip
def test_a_colour_word_that_names_a_label_is_the_label(ask, base, check):
    # « Bordeaux » (the city) is also a red: followed by a number it is a value to add, never a colour
    prev = chartedit.previous_chart(history_after(city_chart(), ask=CITY))
    edit = chartedit.parse_edit(ask, prev)
    assert edit is not None and (ask != "Ajoute Bordeaux 260000" or "colors" not in edit)
    spec, _ = chartedit.apply_edit(prev, edit, "fr", ask)
    assert check(spec)


def test_a_label_that_is_a_colour_is_set_not_painted():
    ask = "Fais un graphique des abonnés : Orange 10, SFR 8, Free 9, Bouygues 7"
    spec, _ = normalize_chart(chart_call(ask, figures_in(ask), "fr"), "fr", ask)
    prev = chartedit.previous_chart(history_after({**spec, "id": "c1", "source": "request"}, ask=ask))
    assert chartedit.parse_edit("Passe Orange à 12", prev) == {"set": {"Orange": "12"}}
    assert chartedit.parse_edit("mets Orange en bleu", prev) == {"colors": {"Orange": "blue"}}


@pytest.mark.parametrize("ask", ["Make Paris blue and add a legend", "Mets Paris en rouge et ajoute une légende"])
def test_a_mixed_edit_is_offered_to_the_model_fr_and_en(ask):
    prev = chartedit.previous_chart(history_after(city_chart(), ask=CITY))
    assert chartedit.edit_ask(ask, prev) and chartedit.parse_edit(ask, prev) is None


def test_a_code_answer_is_never_read_as_a_chart(tmp_path):
    ans = ('Voici comment passer des données à Chart.js en Python :\n\n```python\nimport json\npayload = {"labels": '
           '["Janvier", "Février"], "values": [10, 20]}\nprint(json.dumps(payload))\n```\n\nEnsuite, envoie ce JSON.')
    agent, _ = make(tmp_path, [ans])
    run = agent.run("Comment je sérialise mes données en JSON pour Chart.js en Python ?")
    assert run.answer == ans and not run.steps and not run.charts
    assert chartedit.leaked_chart('Voici un exemple de JSON : {"labels": ["a","b"], "values": [1, 2]}') is None
    assert chartedit.leaked_chart('```js\nconst c = {"title": "V", "rows": [["T1", 1]], "columns": ["a", "b"]};\n```') is None
    assert chartedit.leaked_chart("```text\n[Chart: « Ventes »] Type: bar Lignes: T1, 120 T2, 150\n```") is None
    assert not chartedit.chart_turn("Comment je sérialise mes données en JSON ?", ans)
    assert chartedit.chart_turn("Fais un graphique des ventes", ans) and chartedit.chart_turn("merci", LEAK)


# ---------------------------------------------------------------- 4. colours: palette, contrast


def _lum(hex_):
    r, g, b = (int(hex_[i : i + 2], 16) / 255 for i in (1, 3, 5))
    f = lambda c: c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4  # noqa: E731
    return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b)


def _ratio(a, b):
    x, y = sorted((_lum(a), _lum(b)), reverse=True)
    return (x + 0.05) / (y + 0.05)


@pytest.mark.parametrize("theme, surface", [("light", "#ffffff"), ("light", "#fafafc"), ("dark", "#141418"),
                                            ("dark", "#2a2b2f")])  # fmt: skip
def test_every_named_colour_stands_out_on_the_card(theme, surface):
    # WCAG 1.4.11: graphical objects at least 3:1 against what is next to them (the card, light and dark)
    for key, hex_ in chartedit.HEX[theme].items():
        assert _ratio(hex_, surface) >= 3.0, (theme, key, round(_ratio(hex_, surface), 2))
    css = open("birds/web/static/app.css", encoding="utf-8").read()
    for key, hex_ in chartedit.HEX[theme].items():
        assert f"--paint-{key}: {hex_};" in css  # the browser draws the same colours as the export


def test_colour_words_fr_and_en():
    for word, key in (("bleu", "blue"), ("Verte", "green"), ("rouge", "red"), ("gris", "grey"), ("gray", "grey"),
                      ("bleu-vert", "teal"), ("violet", "purple"), ("orange", "orange"), ("noir", "black")):  # fmt: skip
        assert chartedit.color_key(word) == key
    assert chartedit.color_key("plaid") is None


def test_the_css_defines_every_paint_class():
    css = open("birds/web/static/app.css", encoding="utf-8").read()
    for key in chartedit.COLORS:
        assert f".paint-{key}" in css and f"--paint-{key}:" in css


# ---------------------------------------------------------------- 5. the memo keeps the state of the chart


def test_memo_state_is_compact_and_only_when_needed():
    line = chart_line(first_chart(), MEMO_LABELS["fr"])
    assert "{" not in line
    spec, _ = chartedit.apply_edit(first_chart(), {"colors": {"T1": "bleu"}}, "fr", "T1 en bleu")
    assert "{couleurs T1=blue ; v2 ; src=request}" in chart_line(spec, MEMO_LABELS["fr"])


# ---------------------------------------------------------------- 6. the web app: demo scenario, .xlsx export


def _sse(r):
    return [json.loads(line[5:]) for line in r.text.splitlines() if line.startswith("data:")]


@pytest.fixture(scope="module")
def client():
    from fastapi.testclient import TestClient

    from birds.web.server import create_app
    from birds.web.settings import Settings

    with TestClient(create_app(Settings(rate_limit=0, demo_delay=0))) as c:
        yield c


def test_demo_owner_scenario_two_turns(client):
    first = _sse(client.post("/api/chat", json={"messages": [{"role": "user", "content": ASK}], "lang": "fr"}))
    ans = next(e for e in first if e["type"] == "answer")
    (spec,) = ans["charts"]
    assert spec["type"] == "bar" and spec["title"] == "Ventes par trimestre" and spec["source"] == "request"
    assert "graphique affiché" in ans["memo"] and "next" not in spec  # its chips: followups.js, as live
    msgs = [{"role": "user", "content": ASK}, {"role": "assistant", "content": ans["content"], "memo": ans["memo"]},
            {"role": "user", "content": EDIT}]  # fmt: skip
    second = _sse(client.post("/api/chat", json={"messages": msgs, "lang": "fr"}))
    ans2 = next(e for e in second if e["type"] == "answer")
    (v2,) = ans2["charts"]
    assert v2["version"] == 2 and v2["colors"]["points"] == {"T1": "blue", "T2": "green", "T3": "orange", "T4": "red"}
    assert "[Chart" not in ans2["content"] and "Lignes" not in ans2["content"] and "T1 en bleu" in ans2["content"]
    steps = [e for e in second if e["type"] == "step" and e.get("status") == "done"]
    assert steps and steps[-1]["tool"] == "edit_chart" and "version 2" in steps[-1]["summary"]


def test_xlsx_export_carries_the_chart_and_its_colours(client):
    import base64
    import io

    from openpyxl import load_workbook

    body = {"tool": "make_sheet", "arguments": {"title": "Ventes", "columns": ["T", "Ventes"],
            "rows": [["T1", 120], ["T2", 150], ["T3", 170], ["T4", 210]]},
            "chart": {"type": "bar", "title": "Ventes", "horizontal": True,
                      "colors": {"points": {"T1": "blue", "T4": "red", "T2": "javascript:"}}}}  # fmt: skip
    got = client.post("/api/tool", json=body).json()
    assert got["ok"]
    wb = load_workbook(io.BytesIO(base64.b64decode(got["files"][0]["data"])))
    (chart,) = wb.active._charts
    assert chart.type == "bar"  # horizontal
    rgb = lambda f: getattr(f.srgbClr, "val", f.srgbClr)  # noqa: E731 - read back as an object or as text
    fills = {p.idx: rgb(p.graphicalProperties.solidFill) for p in chart.series[0].dPt}
    assert fills == {0: chartedit.HEX["light"]["blue"][1:].upper(), 3: chartedit.HEX["light"]["red"][1:].upper()}
    plain = client.post("/api/tool", json={k: v for k, v in body.items() if k != "chart"}).json()
    assert not load_workbook(io.BytesIO(base64.b64decode(plain["files"][0]["data"]))).active._charts


# ---------------------------------------------------------------- 7. one mechanism with the chips' row edits (followup)


def _sent(spec, ask=ASK):
    """The history as the app sends it: the memo, and the chart the answer showed as data (app.js m.chart)."""
    hist = history_after(spec, ask)
    hist[-1]["chart"] = {k: spec[k] for k in ("title", "type", "columns", "rows", "unit", "source", "colors",
                                              "horizontal", "version") if spec.get(k) is not None}  # fmt: skip
    return hist


def test_the_previous_chart_is_the_structured_one_the_app_sends_back_with_its_state():
    rows = [[f"Ville {i}", 100 + i] for i in range(40)]  # past the memo's cap: the memo line alone would be partial
    spec, _ = normalize_chart({"title": "Villes", "type": "bar", "columns": ["Ville", "Hab."], "rows": rows}, "fr")
    spec = {**spec, "source": "request", "colors": {"points": {"Ville 3": "red"}}, "version": 3}
    prev = chartedit.previous_chart(_sent(spec))
    assert prev["rows"] == rows and prev["colors"] == {"points": {"Ville 3": "red"}} and prev["version"] == 3
    assert prev["source"] == "request"


def test_a_sort_under_a_coloured_chart_is_the_chips_row_edit_and_a_new_version(tmp_path):
    # « Trie par valeur » is the chips' own edit (followup.apply_chart_edit): made by the harness, never edit_chart;
    # the chart redrawn is version 3 and keeps the colours the user named
    v2, _ = chartedit.apply_edit(first_chart(), {"colors": {"T1": "blue"}}, "fr", "T1 en bleu")
    agent, llm = make(tmp_path, ["Voici le graphique trié."])
    run = agent.run("Trie le graphique par valeur décroissante.", history=_sent(v2))
    assert [s.tool for s in run.steps] == ["make_chart"] and run.steps[0].info.get("auto")
    (c,) = run.charts
    assert [r[0] for r in c["rows"]] == ["T4", "T3", "T2", "T1"] and c["version"] == 3
    assert c["colors"] == {"points": {"T1": "blue"}}


def test_a_retype_keeps_its_version_line(tmp_path):
    agent, llm = make(tmp_path, ["Voici le camembert."])
    run = agent.run("en camembert plutôt", history=_sent(first_chart()))
    assert [s.tool for s in run.steps] == ["make_chart"] and run.charts[0]["type"] == "pie"
    assert run.charts[0]["version"] == 2


def test_a_colour_with_a_sort_is_one_edit_chart_call(tmp_path):
    # what the chips' path does not make (colours) takes the whole request, its sort included
    agent, llm = make(tmp_path, ["Voici la version 2."])
    run = agent.run("trie par valeur décroissante et mets T4 en rouge", history=_sent(first_chart()))
    assert [s.tool for s in run.steps] == ["edit_chart"]
    (c,) = run.charts
    assert [r[0] for r in c["rows"]] == ["T4", "T3", "T2", "T1"] and c["colors"]["points"] == {"T4": "red"}


# ---------------------------------------------------------------- 7. the chips Bird offers itself (UX audit 03/12/2026)
CHIP_ASKS = [  # every edit text followups.js sends after a chart, FR and EN, with the type it applies to
    ("bar", "Mets ce graphique en camembert.", {"type": "pie"}),
    ("pie", "Mets ce graphique en courbe.", {"type": "line"}),
    ("line", "Mets ce graphique en barres.", {"type": "bar"}),
    ("bar", "Mets ce graphique en courbe.", {"type": "line"}),
    ("bar", "Trie le graphique par valeur décroissante.", {"sort": "desc"}),
    ("bar", "Show this chart as a pie chart.", {"type": "pie"}),
    ("pie", "Show this chart as a line chart.", {"type": "line"}),
    ("line", "Show this chart as bars.", {"type": "bar"}),
    ("bar", "Show this chart as a line chart.", {"type": "line"}),
    ("bar", "Sort the chart by value, highest first.", {"sort": "desc"}),
]
REGIONS = {"title": "Ventes", "columns": ["Région", "Ventes"],
           "rows": [["Nord", 120], ["Sud", 135], ["Est", 160], ["Ouest", 150]]}  # fmt: skip


@pytest.mark.parametrize("kind,ask,want", CHIP_ASKS)
def test_every_chart_chip_is_an_edit_the_parser_reads(kind, ask, want):
    edit = chartedit.parse_edit(ask, {**REGIONS, "type": kind}, "en" if ask.isascii() else "fr")
    assert edit == want, (ask, edit)


def test_demo_refusal_keeps_the_chart_and_names_its_own_rows(client):
    from birds.web.backends import chart_edit_examples

    first_ask = "Fais un graphique des ventes : Nord 120, Sud 135, Est 160, Ouest 150"
    first = _sse(client.post("/api/chat", json={"messages": [{"role": "user", "content": first_ask}], "lang": "fr"}))
    ans = next(e for e in first if e["type"] == "answer")
    (spec,) = ans["charts"]
    msgs = [{"role": "user", "content": first_ask},
            {"role": "assistant", "content": ans["content"], "memo": ans["memo"], "chart": spec},
            {"role": "user", "content": "Change ce graphique, il est moche."}]  # fmt: skip
    second = _sse(client.post("/api/chat", json={"messages": msgs, "lang": "fr"}))
    ans2 = next(e for e in second if e["type"] == "answer")
    assert "je lis les changements simples" in ans2["content"], ans2["content"][:200]
    # a change the demo cannot read: the chart stays on screen, so the next change still finds it
    (again,) = ans2["charts"]
    assert [r[0] for r in again["rows"]] == ["Nord", "Sud", "Est", "Ouest"]
    tips = chart_edit_examples({**REGIONS, "type": "bar"})
    assert tips[0] == ("Nord en bleu", "Mets Nord en bleu.") and all("T1" not in a for a, _ in tips)
    assert 2 <= len(tips) <= 3
    for _, ask in tips:
        assert chartedit.parse_edit(ask, {**REGIONS, "type": "bar"}) is not None, ask
    assert all("Q1" not in a for a, _ in chart_edit_examples({**REGIONS, "type": "pie"}, "en"))
    # then the sort, right after the refusal: the user's chart, sorted (never an unrelated demo chart)
    msgs += [{"role": "assistant", "content": ans2["content"], "memo": ans2.get("memo", ""), "chart": again},
             {"role": "user", "content": "Trie le graphique par valeur décroissante."}]  # fmt: skip
    third = _sse(client.post("/api/chat", json={"messages": msgs, "lang": "fr"}))
    ans3 = next(e for e in third if e["type"] == "answer")
    (v2,) = ans3["charts"]
    assert [r[0] for r in v2["rows"]] == ["Est", "Ouest", "Sud", "Nord"], v2["rows"]
