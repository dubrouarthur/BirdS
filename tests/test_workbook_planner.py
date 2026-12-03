"""The workbook planner (birds/harness/workbook/planner.py): its per-workbook schema, the validation and repair of a
model answer, the rules as fallback, the one-call handoff to the data card, and the training examples."""

import json
from pathlib import Path

import jsonschema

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
    llm = Scripted({"intent": "edit", "patch": {"ops": [{"op": "number_format", "range": "Ventes!F4:F15",
                                                         "format": "currency_eur"}]}}, "pas du json")  # fmt: skip
    p = hooks.prepare(DATA, ["classeur_ventes.xlsx"], "mets le CA en euros", llm=llm, tok=TOK, mode="hybrid")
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
