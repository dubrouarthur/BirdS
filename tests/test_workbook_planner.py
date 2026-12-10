"""The workbook planner (birds/harness/workbook/planner.py): its per-workbook schema, the validation and repair of a
model answer, the rules as fallback, the one-call handoff to the data card, and the training examples."""

import json
from pathlib import Path

import jsonschema
import pytest

from birds.harness.analysis import hooks
from birds.harness.template import TemplateTokenizer
from birds.harness.workbook import audit as A
from birds.harness.workbook import planner as P
from birds.harness.workbook.model import open_book
from birds.harness.workbook.ops import State

DATA = Path(__file__).parent / "fixtures" / "data"
TOK = TemplateTokenizer()


class Scripted:
    def __init__(self, *answers):
        self.answers, self.calls = list(answers), []

    def generate(self, prompt, max_tokens, stop, **kw):
        self.calls.append({"prompt": prompt, **kw})
        a = self.answers.pop(0)
        if isinstance(a, Exception):
            raise a
        return {"text": a if isinstance(a, str) else json.dumps(a, ensure_ascii=False)}


def state():
    return State(open_book(DATA / "classeur_ventes.xlsx"))


def test_schema_enumerates_the_workbook():
    st = state()
    s = P.schema(st, A.run(st.book, st.map))
    jsonschema.Draft202012Validator.check_schema(s)
    jsonschema.validate({"intent": "edit", "patch": {"ops": [{"op": "fix", "finding": "F3"}]}}, s)
    for bad in ({"intent": "edit", "patch": {"ops": [{"op": "fix", "finding": "F99"}]}},
                {"intent": "launch"}, {"intent": "edit", "patch": {"ops": [{"op": "drop_database"}]}}):  # fmt: skip
        try:
            jsonschema.validate(bad, s)
        except jsonschema.ValidationError:
            continue
        raise AssertionError(bad)


def test_check_validates_for_real_and_repair_once():
    st = state()
    plan, why = P.check(st, {"intent": "edit", "patch": {"ops": [{"op": "freeze", "cell": "A4"}]}})
    assert not why and plan["patch"]["ops"][0]["op"] == "freeze"
    _, why = P.check(st, {"intent": "edit", "patch": {"ops": [{"op": "set_formula", "range": "Nope!A1", "formula": "=1"}]}})
    assert why.startswith("invalid patch")
    assert P.repair({"patch": [{"op": "freeze", "cell": "A4"}]})["intent"] == "edit"
    assert P.repair({"analysis": None})["intent"] == "none"


def test_model_edit_then_fallback_on_garbage():
    llm = Scripted({"intent": "edit", "patch": {"ops": [{"op": "number_format", "range": "Ventes!D4:D15",
                                                         "format": "currency_eur"}]}}, "pas du json")  # fmt: skip
    p = hooks.prepare(DATA, ["classeur_ventes.xlsx"], "mets les quantités en euros", llm=llm, tok=TOK, mode="hybrid")
    assert p.workbook and p.planned["source"] == "model" and p.card["patch"]["lines"][0].startswith("Format monétaire")
    p2 = hooks.prepare(DATA, ["classeur_ventes.xlsx"], "corrige les formules", llm=llm, tok=TOK, mode="hybrid")
    assert p2.planned["source"] == "fallback" and p2.card["patch"]["applied"]  # the rules' plan, never a guess


def test_one_call_hands_a_plain_computation_to_the_data_card():
    llm = Scripted({"intent": "query", "query": None, "chart": "bar",
                    "analysis": {"op": "aggregate", "measure": "CA", "agg": "sum", "by": "Région"}})  # fmt: skip
    p = hooks.prepare(DATA, ["classeur_ventes.xlsx"], "CA par région", llm=llm, tok=TOK, mode="hybrid")
    assert not getattr(p, "workbook", False) and p.result["query"]["by"] == "Région" and len(llm.calls) == 1
    none = Scripted({"intent": "none", "query": None, "patch": None, "explain": None, "chart": "none"})
    p = hooks.prepare(DATA, ["classeur_ventes.xlsx"], "Quelle est la population de Canberra ?", llm=none, tok=TOK,
                      mode="hybrid", fresh=[])  # fmt: skip
    assert p is None and len(none.calls) == 1


def test_query_across_sheets_from_the_model():
    q = {"source": {"region": "Ventes!A3:H16"}, "steps": [
        {"op": "filter", "where": [{"col": "Région", "cmp": "eq", "value": "Nord"}]},
        {"op": "lookup", "key": "Produit", "in": {"table": "TPrix"}, "match": "Produit", "return": "Tarif", "as": "T"},
        {"op": "group", "by": [], "aggs": [{"col": "T", "fn": "mean"}]}]}  # fmt: skip
    llm = Scripted({"intent": "query", "query": q, "chart": "none"})
    p = hooks.prepare(DATA, ["classeur_ventes.xlsx"], "tarif moyen des produits vendus dans le Nord ?", llm=llm, tok=TOK,
                      mode="hybrid")  # fmt: skip
    assert p.workbook and p.card["query"]["rows"] == [[28.0]] and "Ventes!A3:H15" in p.card["query"]["source"]


def test_rules_never_touch_the_false_friends_without_a_file():
    for q in ("Je cherche une formule Excel pour compter les cellules", "comment faire un TCD ?"):
        assert hooks.prepare(DATA, [], q) is None


def test_training_examples_are_valid_and_balanced():
    from birds.synth.workbook_specs import examples

    ex = examples()
    assert len(ex) == 300 and sum(e["lang"] == "fr" for e in ex) == 150
    kinds = {k: sum(e["kind"] == k for e in ex) for k in ("edit", "query", "audit", "explain", "none")}
    assert kinds["edit"] > kinds["query"] > kinds["none"] > 0 and kinds["audit"] > 0 and kinds["explain"] > 0
    st = state()
    for e in ex:
        if "classeur_ventes" in e["messages"][1]["content"] or "Ventes!" in e["target"]:
            _, why = P.check(st, json.loads(e["target"])) if "Ventes!" in e["target"] else (None, "")
            assert not why, (e["ask"], why)


# ---------------------------------------------------------------- the selection of the workbook's Bird panel


def _rules(words, rng, sheet="Ventes"):
    st = state()
    f = A.run(st.book, st.map, "fr")
    p = P.rule_plan(st, words, f, "fr", selection={"sheet": sheet, "range": rng} if rng else None)
    if p is not None:
        p, why = P.check(st, p)
        assert not why, why
    return p


def test_the_selection_is_a_real_range_or_nothing():
    st = state()
    assert P.scope_of(st, {"sheet": "Ventes", "range": "B4:D15"}).text() == "Ventes!B4:D15"
    assert P.scope_of(st, {"sheet": "Ventes", "range": "B4:D9999"}).text() == "Ventes!B4:D16"  # clipped to the data
    for bad in ({"sheet": "Nope", "range": "A1"}, {"sheet": "Ventes", "range": "A1; DROP"},
                {"sheet": "Ventes", "range": "Prix!A1:B2:C3"}, {"sheet": "Ventes", "range": "ZZ900:ZZ901"},
                {"sheet": "Ventes"}, "Ventes!A1", None):  # fmt: skip
        assert P.scope_of(st, bad) is None, bad
    line = P.selection_line(st, {"sheet": "Ventes", "range": "B4:D15"})
    # the range, its headers, then what it holds: the figures and a few values, computed by the harness (09/12/2026)
    assert line.startswith("Ventes!B4:D15 (B Région, C Produit, D Qté) ; 36 cellules, 11 nombres : somme 115")
    assert "valeurs : Nord | Alpha | 12" in line and len(line) <= 600
    line = line.split(" ; ")[0]
    msgs = P.messages("carte", "fais un graphique", selection=line)
    assert "Sélection : Ventes!B4:D15 (B Région, C Produit, D Qté)" in msgs[-1]["content"]
    assert "Selection: x" in P.messages("map", "q", lang="en", selection="x")[-1]["content"]
    assert "Sélection" not in P.messages("carte", "fais un graphique")[-1]["content"]


def test_rules_act_on_the_selection():
    p = _rules("explique cette formule", "G5")
    assert p["intent"] == "explain" and "G5" in json.dumps(p)
    p = _rules("mets en euros", "D4:D15")
    assert p["patch"]["ops"] == [{"op": "number_format", "range": "Ventes!D4:D15", "format": "currency_eur"}]
    p = _rules("fais un graphique", "B4:D15")
    op = p["patch"]["ops"][0]
    assert op["op"] == "add_chart" and op["data"] == "Ventes!C3:D15"  # labels then numbers, the header row in
    p = _rules("nettoie ça", "A4:D15")
    assert {"text_to_date", "text_to_number", "trim"} <= {d for o in p["patch"]["ops"] for d in o["do"]}
    assert _rules("trouve les erreurs ici", "F4:H15")["intent"] == "audit"
    fixed = _rules("corrige les erreurs ici", "F4:F16")["patch"]["ops"]
    assert fixed and all(o["range"].startswith("Ventes!F") for o in fixed)  # only the errors of the selection
    assert _rules("analyse", "B4:F15")["intent"] == "query"
    # the person's words win over the selection; a request that is not about the sheet stays out
    assert _rules("mets la colonne CA en euros", "B4:B6")["patch"]["ops"][0]["range"].startswith("Ventes!F")
    assert _rules("merci", "B4:D15") is None
    assert _rules("écris un mail à Paul", "B4:D15") is None


def test_decide_reads_the_selection_and_says_it_to_the_model():
    llm = Scripted({"intent": "edit", "patch": {"ops": [{"op": "number_format", "range": "Ventes!D4:D15",
                                                         "format": "currency_eur"}]}})  # fmt: skip
    st = state()
    got = P.decide(llm, TOK, st, "mets en euros", A.run(st.book, st.map), selection={"sheet": "Ventes", "range": "D4:D15"})
    assert got.source == "model" and got.meta["scoped"] and "Sélection : Ventes!D4:D15 (D Qté)" in llm.calls[0]["prompt"]
    llm = Scripted("pas du json")
    got = P.decide(llm, TOK, st, "mets en euros", A.run(st.book, st.map), selection={"sheet": "Ventes", "range": "x"})
    assert "scoped" not in got.meta and "Sélection : " not in llm.calls[0]["prompt"]


def test_a_scoped_request_with_nothing_to_do_makes_no_version():
    sel = {"classeur_ventes.xlsx": {"sheet": "Ventes", "range": "E4:E15"}}
    p = hooks.prepare(DATA, ["classeur_ventes.xlsx"], "mets en euros", mode="rules", selection=sel)
    assert p.card["unchanged"] == "Ventes!E4:E15" and "patch" not in p.card and p.card["version"] == 1
    assert p.text.startswith("Rien à changer dans **classeur_ventes.xlsx**")
    # a scoped audit is answered, even when the file was already checked this conversation
    sel = {"classeur_ventes.xlsx": {"sheet": "Ventes", "range": "F4:H15"}}
    p = hooks.prepare(DATA, ["classeur_ventes.xlsx"], "trouve les erreurs ici", mode="rules", selection=sel)
    assert p.workbook and p.card["intent"] == "audit"


def test_panel_training_examples_carry_the_selection_and_valid_targets():
    from birds.synth.workbook_specs import scoped_examples

    ex = scoped_examples()
    assert len(ex) == 80 and sum(e["lang"] == "fr" for e in ex) == 40
    kinds = {e["kind"] for e in ex}
    assert {"edit", "explain", "audit", "query", "none"} <= kinds, kinds
    for e in ex:
        last = e["messages"][-1]["content"]
        assert ("Sélection : " if e["lang"] == "fr" else "Selection: ") in last, e["ask"]
        t = json.loads(e["target"])
        if t["intent"] == "edit" and "Ventes!" in e["target"]:
            _, why = P.check(state(), t)
            assert not why, (e["ask"], why)
    assert all(json.loads(e["target"])["intent"] == "none" for e in ex if e["ask"] in ("merci", "thanks"))


def test_a_fix_from_the_panel_never_reaches_past_what_was_asked():
    # « ici » with nothing fixable in the selection: nothing changes (never the whole workbook in its place)
    st = state()
    got = P.decide(None, None, st, "corrige les erreurs ici", A.run(st.book, st.map), mode="rules",
                   selection={"sheet": "Ventes", "range": "B4:C10"})  # fmt: skip
    assert got.plan["intent"] == "audit" and got.plan["patch"] is None and got.plan["nofix"] == "Ventes!B4:C10"
    sel = {"classeur_ventes.xlsx": {"sheet": "Ventes", "range": "B4:C10"}}
    got = hooks.prepare(DATA, ["classeur_ventes.xlsx"], "corrige les erreurs ici", mode="rules", selection=sel)
    assert got.card["nofix"] == "Ventes!B4:C10" and "patch" not in got.card and got.card["version"] == 1
    assert got.text.startswith("Aucun point corrigeable dans Ventes!B4:C10")
    # a next step « Corriger les 11 points restants », « fix all »: the workbook, never cut down to the selection
    for ask in ("Corriger les 11 points restants", "fix all the errors", "corrige tout"):
        ops = _rules(ask, "F4:F10")["patch"]["ops"]
        assert any(not o["range"].startswith("Ventes!F") for o in ops), ask
    # « ici » with points inside: only those
    assert all(o["range"].startswith("Ventes!F") for o in _rules("corrige les erreurs ici", "F4:F16")["patch"]["ops"])


def test_a_chart_of_the_selected_rows_is_not_titled_as_a_total_by_label():
    op = _rules("fais un graphique", "B4:D15")["patch"]["ops"][0]
    assert op["title"] == "Qté (lignes 4-15)" and " par " not in op["title"]
    st = state()
    p = P.rule_plan(st, "make a chart", A.run(st.book, st.map, "en"), "en", selection={"sheet": "Ventes", "range": "B4:D15"})
    assert p["patch"]["ops"][0]["title"] == "Qté (rows 4-15)"


def test_selection_line_caps_each_header():
    st = state()
    g = st.map.main_region()
    g.columns[1].header = "x" * 300  # a cell's text: never more than 40 characters in the planner's line
    line = P.selection_line(st, {"sheet": "Ventes", "range": "B4:D15"})
    assert "x" * 40 in line and "x" * 41 not in line


# ---------------------------------------------------------------- 10/12/2026: each operation with its arguments, calc


def test_the_schema_gives_each_operation_its_own_arguments():
    from birds.harness.workbook import ops as O

    st = state()
    sch = P.schema(st, A.run(st.book, st.map))
    variants = sch["properties"]["patch"]["anyOf"][1]["properties"]["ops"]["items"]["anyOf"]
    by_name = {v["properties"]["op"]["enum"][0]: v for v in variants}
    assert set(by_name) == set(O.OPS)
    for name, v in by_name.items():  # exactly the keys ops.validate accepts, nothing else can be written
        assert set(v["properties"]) - {"op"} == O._KEYS[name], name
        assert v["additionalProperties"] is False
    assert by_name["sort_range"]["required"] == ["op", "region", "by"]
    assert by_name["style"]["required"] == ["op", "range"]
    assert sch["properties"]["calc"]["anyOf"][1]["properties"]["fn"]["enum"] == list(P.C.FNS)


def test_a_model_plan_with_arguments_is_applied_as_written():
    st = state()
    f = A.run(st.book, st.map)
    llm = Scripted({"intent": "edit", "patch": {"title": "Tri", "ops": [
        {"op": "sort_range", "region": "Ventes!A3:H16", "by": [{"col": "Qté", "dir": "desc"}]}]}})  # fmt: skip
    got = P.decide(llm, TOK, st, "trie par quantité décroissante", f)
    assert got.source == "model" and got.plan["patch"]["ops"][0]["by"] == [{"col": "Qté", "dir": "desc"}]
    # an operation without its arguments (what the old schema produced) is refused, the rules stand in
    llm = Scripted({"intent": "edit", "patch": {"ops": [{"op": "style", "region": "Ventes!A3:H16"}]}})
    got = P.decide(llm, TOK, st, "mets en gras", f, selection={"sheet": "Ventes", "range": "A3:H3"})
    assert got.source == "fallback" and "unknown keys in style" in got.meta["fallback"]
    assert got.plan["patch"]["ops"] == [{"op": "style", "range": "Ventes!A3:H3", "bold": True}]


@pytest.mark.parametrize(("words", "rng", "fn", "want"), [
    ("fais la somme de la sélection", "E4:E7", "sum", 14.5 + 31 + 44 + 29.5),
    ("moyenne de ces cellules", "E4:E5", "mean", (14.5 + 31) / 2),
    ("quel est le maximum ici ?", "E4:E15", "max", 55),
    ("sum of the selection", "E4:E5", "sum", 45.5),
    ("combien de cellules remplies dans la sélection ?", "B4:B9", "count", 6),
])  # fmt: skip
def test_a_figure_of_the_selection_is_computed_by_the_harness(words, rng, fn, want):
    sel = {"classeur_ventes.xlsx": {"sheet": "Ventes", "range": rng}}
    p = hooks.prepare(DATA, ["classeur_ventes.xlsx"], words, mode="rules", selection=sel)
    c = p.card["calc"]
    assert (c["fn"], c["range"]) == (fn, f"Ventes!{rng}") and c["value"] == pytest.approx(want)
    assert p.card["version"] == 1 and "patch" not in p.card  # a figure, never a new version
    assert float(c["value"]) in p.allowed and c["range"] in p.text and c["range"] in p.note


def test_a_selection_in_several_parts_is_one_selection():
    sel = {"classeur_ventes.xlsx": {"sheet": "Ventes", "range": "E4:E5", "ranges": ["E4:E5", "E12:E13", "x;y"]}}
    p = hooks.prepare(DATA, ["classeur_ventes.xlsx"], "somme de la sélection", mode="rules", selection=sel)
    assert p.card["calc"]["range"] == "Ventes!E12:E13, Ventes!E4:E5"
    assert p.card["calc"]["value"] == pytest.approx(14.5 + 31 + 41 + 55) and p.card["calc"]["cells"] == 4
    assert p.planned["selection"] == "Ventes!E12:E13, Ventes!E4:E5"
    bold = hooks.prepare(DATA, ["classeur_ventes.xlsx"], "mets en gras", mode="rules", selection=sel)
    assert [o["range"] for o in bold.card["patch"]["ops"]["ops"]] == ["Ventes!E12:E13", "Ventes!E4:E5"]


def test_calc_refuses_what_it_cannot_read():
    st = state()
    for bad in ({"fn": "sum", "range": "Nope!A1:A3"}, {"fn": "product", "range": "Ventes!E4:E5"},
                {"fn": "sum", "range": "Ventes!B4:B9"}, {"fn": "sum", "range": "=A1"}):  # fmt: skip
        plan, why = P.check(st, {"intent": "query", "query": None, "calc": bad})
        assert plan is None and why.startswith("invalid calc"), bad
    plan, why = P.check(st, {"intent": "query", "query": None, "calc": {"fn": "sum", "range": "Ventes!E4:E5"}})
    assert not why and plan["calc"] == {"fn": "sum", "range": "Ventes!E4:E5"}


@pytest.mark.parametrize(("words", "rng", "op", "has"), [
    ("trie cette colonne", "E4:E15", "sort_range", {"by": [{"col": "Prix", "dir": "asc"}]}),
    ("sort this column descending", "D4:D15", "sort_range", {"by": [{"col": "Qté", "dir": "desc"}]}),
    ("centre le texte", "B4:B15", "style", {"align": "center", "range": "Ventes!B4:B15"}),
    ("highlight these cells in yellow", "C4:C6", "style", {"fill": "#FFFF00", "range": "Ventes!C4:C6"}),
    ("efface ces cellules", "H4:H5", "clear", {"range": "Ventes!H4:H5"}),
])  # fmt: skip
def test_rules_act_on_the_selected_cells(words, rng, op, has):
    st = state()
    p = P.rule_plan(st, words, A.run(st.book, st.map), "fr", selection={"sheet": "Ventes", "range": rng})
    first = p["patch"]["ops"][0]
    assert first["op"] == op and all(first[k] == v for k, v in has.items())
    assert not P.check(st, p)[1]


def test_rules_write_what_excel_users_ask_for():
    st = state()
    f = A.run(st.book, st.map)
    p = P.rule_plan(st, "mets en rouge les quantités supérieures à 10", f)
    assert p["patch"]["ops"] == [{"op": "cond_format", "range": "Ventes!D4:D15", "rule": "gt", "value": 10, "fill": "bad"}]
    p = P.rule_plan(st, "écris en J1 la formule qui additionne les quantités", f)
    assert p["patch"]["ops"][0] == {"op": "set_formula", "range": "Ventes!J1", "formula": "=SUM(D4:D15)", "fill": "none"}
    p = P.rule_plan(st, "ajoute une colonne TVA égale à 20 % du CA", f)
    assert p["patch"]["ops"][0]["formula"] == "=F4*0.2" and p["patch"]["ops"][0]["header"] == "TVA"
    assert P._arith_words("Qté fois Prix") == "Qté*Prix" and P._arith_words("Montant times 0,9") == "Montant*0.9"
    for q in ("mets en rouge les quantités supérieures à 10", "écris en J1 la formule qui additionne les quantités"):
        assert not P.check(st, P.rule_plan(st, q, f))[1]


# ---------------------------------------------------------------- 10/12/2026: read -> plan -> check (look.py)
# The idea of Spreadsheet-RL's spreadsheet-native tools (arXiv:2605.22642), on our engine: the model may search a
# text and read ranges before it plans, and a plan the harness cannot run goes back to it once with the reason.


def test_find_survives_case_accents_and_near_spellings_and_read_gives_formulas():
    from birds.harness.workbook import look as LK

    st = state()
    assert LK.find(st, "REGION")[0] == {"ref": "Ventes!B3", "text": "Région", "match": "exact"}
    assert LK.find(st, "rapport ventes")[0]["match"] == "contains"  # « Rapport ventes 2025 » in A1
    assert LK.find(st, "Prodiut")[0] == {"ref": "Ventes!C3", "text": "Produit", "match": "close"}  # a typo
    assert LK.find(st, "zzz introuvable") == []
    rd = LK.read(st, "Ventes!D3:F5")
    by = {c["ref"]: c for c in rd["cells"]}
    assert by["D3"]["text"] == "Qté" and by["F4"]["formula"].startswith("=") and rd["formulas"] >= 2
    small = LK.read(st, "Ventes!A3:H16", limit=10)
    assert len(small["cells"]) == 10 and small["omitted_from"] and small["filled"] > 10  # says where it stopped
    text = LK.report(LK.run(st, {"find": ["Total", "zzz"], "read": ["Ventes!D3:F4", "Nope!A1"]}), "fr")
    assert "Trouvé « Total » : Ventes!A16" in text and "Rien trouvé pour « zzz »" in text
    assert "[=" in text and "refusée" in text and len(text) <= LK.MAX_REPORT
    assert LK.valid({"find": [], "read": []}) is None and LK.valid({"find": ["x"] * 9})["find"] == ["x"] * LK.MAX_FIND


def test_the_model_reads_first_then_plans_with_what_bird_read():
    st = state()
    f = A.run(st.book, st.map)
    llm = Scripted({"intent": "none", "look": {"find": ["Total"], "read": ["Ventes!E14:F16"]}},
                   {"intent": "edit", "patch": {"title": "Gras", "ops": [{"op": "style", "range": "Ventes!A16:H16", "bold": True}]}})  # fmt: skip
    got = P.decide(llm, TOK, st, "mets la ligne du total en gras", f)
    assert got.source == "model" and got.meta["rounds"] == 2 and got.meta["look"]["find"] == ["Total"]
    assert got.plan["patch"]["ops"] == [{"op": "style", "range": "Ventes!A16:H16", "bold": True}]
    second = llm.calls[1]["prompt"]
    assert "Lu par Bird :" in second and "Trouvé « Total » : Ventes!A16" in second and "Ventes!E14:F16" in second
    # one reading per turn: a second look is not read again, the answer is taken as the plan it is
    llm = Scripted({"intent": "none", "look": {"find": ["Total"]}}, {"intent": "none", "look": {"find": ["Prix"]}})
    got = P.decide(llm, TOK, st, "bonjour", f)
    assert got.source == "model" and got.plan["intent"] == "none" and len(llm.calls) == 2


def test_a_plan_the_workbook_refuses_goes_back_once_with_the_reason():
    st = state()
    f = A.run(st.book, st.map)
    bad = {"intent": "edit", "patch": {"ops": [{"op": "set_formula", "range": "Nope!J1", "formula": "=SUM(D4:D15)"}]}}
    good = {"intent": "edit", "patch": {"ops": [{"op": "set_formula", "range": "Ventes!J1", "formula": "=SUM(D4:D15)"}]}}
    llm = Scripted(bad, good)
    got = P.decide(llm, TOK, st, "écris en J1 la somme des quantités", f)
    assert got.source == "model" and got.meta["refused"].startswith("invalid patch") and got.meta["rounds"] == 2
    assert "Bird n'a pas pu exécuter ce plan : invalid patch" in llm.calls[1]["prompt"]
    assert got.plan["patch"]["ops"][0]["range"] == "Ventes!J1"
    # refused twice: the rules stand in, nothing is half-applied
    got = P.decide(Scripted(bad, bad), TOK, st, "mets en gras", f, selection={"sheet": "Ventes", "range": "A3:H3"})
    assert got.source == "fallback" and got.plan["patch"]["ops"][0]["op"] == "style"


# The plans the model in training writes today (claude/hopeful-cray-drzc5i, 10/12/2026) stay valid: new keys only.
TODAY = [
    {"intent": "edit", "query": None, "patch": {"title": "Correction", "ops": [{"op": "fix", "finding": "F1"}]},
     "explain": None, "chart": "auto"},
    {"intent": "edit", "patch": {"ops": [{"op": "freeze", "cell": "A4"}]}},
    {"intent": "edit", "patch": {"ops": [{"op": "number_format", "range": "Ventes!E4:E15", "format": "currency_eur"}]}},
    {"intent": "edit", "patch": {"ops": [{"op": "dedupe", "region": "Ventes!A3:H16"}]}},
    {"intent": "explain", "query": None, "patch": None, "explain": {"range": "Ventes!F4"}, "chart": "none"},
    {"intent": "audit", "query": None, "patch": None, "explain": None, "chart": "none"},
    {"intent": "none", "query": None, "patch": None, "explain": None, "chart": "none"},
    {"intent": "query", "query": {"source": {"region": "Ventes!A3:H16"}, "steps": [{"op": "group", "by": ["Région"],
                                                                          "aggs": [{"col": "Qté", "fn": "sum"}]}]},
     "patch": None, "explain": None, "chart": "bar"},
]  # fmt: skip


@pytest.mark.parametrize("plan", TODAY, ids=[f"{i}-{p['intent']}" for i, p in enumerate(TODAY)])
def test_a_plan_in_todays_format_still_validates(plan):
    st = state()
    f = A.run(st.book, st.map)
    got, why = P.check(st, plan)
    assert not why and got["intent"] == plan["intent"], why
    for with_look in (True, False):
        jsonschema.validate(plan, P.schema(st, f, with_look=with_look))
    # and through the whole turn: one call, the plan applied as written (no reading asked, no correction)
    llm = Scripted(plan)
    res = P.decide(llm, TOK, st, "demande", f)
    assert res.source == "model" and res.meta["rounds"] == 1 and len(llm.calls) == 1
