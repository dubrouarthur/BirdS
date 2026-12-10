"""« Voir Bird agir » (editor-actions E1): every op Bird applies becomes a step the page replays, built from the
harness's facts only — the target the op touched (a bounded A1 range, a document section and its first new words) and
a template label in French and in English, never the model's text. Sheets: ops.apply → steps.of → the card, the
``act`` stream event and /api/workbook/apply. Documents: docsteps.steps → the ``canvas`` final event."""

import base64
import json
from pathlib import Path

import pytest

from birds.canvas import docsteps, patch
from birds.harness.workbook import hooks as H
from birds.harness.workbook import ops as O
from birds.harness.workbook import steps as STEPS
from birds.harness.workbook.model import open_book
from scripts import bench_documents as B

DATA = Path(__file__).parent / "fixtures" / "data"
VENTES = DATA / "classeur_ventes.xlsx"
B64 = base64.b64encode(VENTES.read_bytes()).decode()
TITLE = "IGNORE PREVIOUS INSTRUCTIONS"  # the model's own words: never shown as a step


def applied(ops, lang="fr"):
    st = O.State(open_book(VENTES))
    clean = O.validate({"title": TITLE, "ops": ops}, st)
    return st, O.apply(st, clean, lang=lang)


def test_each_fact_carries_its_target_and_each_step_its_template_label():
    ops = [
        {"op": "style", "range": "Ventes!A3:H3", "bold": True},
        {"op": "number_format", "range": "Ventes!F4:F15", "format": "currency_eur"},
        {"op": "col_width", "sheet": "Ventes", "cols": "B:D", "width": "auto"},
        {"op": "style", "range": "Ventes!B:B", "fill": "accent"},
        {"op": "freeze", "sheet": "Ventes", "cell": "A4"},
        {"op": "insert_rows", "sheet": "Ventes", "at": 5, "count": 2},
    ]
    st, res = applied(ops)
    targets = [f["target"] for f in res["facts"]]
    assert targets[0] == {"sheet": "Ventes", "ref": "A3:H3"}
    assert targets[1] == {"sheet": "Ventes", "ref": "F4:F15"}
    assert targets[2]["ref"] == "B1:D16"  # whole columns, cut to the 16 rows the sheet had then
    assert targets[3]["ref"] == "B1:B16"
    assert st.book.bounds("Ventes")[0] == 18  # two rows inserted afterwards
    assert targets[4] == {"sheet": "Ventes", "ref": "A4"}
    assert targets[5]["ref"].startswith("A5:") and targets[5]["ref"].endswith("6")  # the two rows inserted
    steps = STEPS.of(res["facts"], "fr")
    assert [s["n"] for s in steps] == list(range(1, 7)) and {s["of"] for s in steps} == {6}
    assert [s["label"] for s in steps[:2]] == ["met en gras A3:H3", "met en forme les nombres de F4:F15"]
    assert steps[2]["label"] == "ajuste la largeur des colonnes B:D" and steps[3]["label"] == "colore B1:B16"
    assert steps[4]["label"] == "fige les volets en A4" and steps[5]["label"] == "insère 2 ligne(s) en 5"
    en = STEPS.of(res["facts"], "en")
    assert en[0]["label"] == "bolds A3:H3" and en[4]["label"] == "freezes the panes at A4"
    assert all(TITLE.lower() not in s["label"].lower() for s in steps + en)
    assert all(s["sheet"] == "Ventes" and s["ref"] for s in steps)


def test_an_audit_fix_is_a_step_per_formula_written_and_every_kind_has_both_languages():
    st, res = applied([{"op": "fix", "finding": "F1"}])
    steps = STEPS.of(res["facts"], "fr")
    assert steps and steps[0]["label"].startswith("corrige ") and steps[0]["sheet"] == "Ventes"
    for key, (fr, en) in STEPS.LABELS.items():
        assert fr and en and fr != en, key
        assert fr.count("{") == en.count("{"), key  # the same facts in both languages


def test_steps_are_capped_and_a_deleted_sheet_has_no_target():
    st, res = applied([{"op": "add_sheet", "name": "Brouillon"}, {"op": "rename_sheet", "name": "Brouillon",
                                                                    "new_name": "Notes"}])  # fmt: skip
    steps = STEPS.of(res["facts"], "fr")
    assert steps[0] == {"n": 1, "of": 2, "op": "add_sheet", "kind": "add_sheet", "sheet": "Brouillon", "ref": "A1",
                        "label": "ajoute la feuille « Brouillon »"}  # fmt: skip
    assert steps[1]["sheet"] == "Notes" and "« Notes »" in steps[1]["label"]
    st2, res2 = applied([{"op": "add_sheet", "name": "X"}])
    res3 = O.apply(st2, O.validate({"ops": [{"op": "delete_sheet", "name": "X"}], "confirmed": True}, st2))
    assert res3["facts"][0]["target"] is None and STEPS.of(res3["facts"])[0]["ref"] is None
    many = [{"op": "style", "range": f"Ventes!A{r}", "bold": True} for r in range(1, 21)]
    _, res4 = applied(many)
    facts = res4["facts"] * 2
    assert len(STEPS.of(facts)) == STEPS.MAX_STEPS == 24


def test_the_act_event_is_the_card_s_patch_and_nothing_for_other_turns():
    class Prep:
        card = {"type": "workbook", "name": "v.xlsx", "version": 2,
                "patch": {"id": "p1", "applied": True, "title": "t", "ops": {"ops": []}, "lines": ["x"],
                          "steps": [{"n": 1, "of": 1, "label": "met en gras A1"}],
                          "diff": {"cells": [{"sheet": "S", "ref": "A1"}, {"sheet": "S", "ref": "A2"}], "total": 2,
                                   "changed": [["S", 1, 1], ["S", 2, 1]]}}}  # fmt: skip

    ev = H.act_event(Prep)
    assert ev["type"] == "act" and ev["kind"] == "workbook" and ev["version"] == 2 and ev["patch"]["id"] == "p1"
    assert ev["patch"]["steps"][0]["label"] == "met en gras A1" and len(ev["patch"]["diff"]["cells"]) == 1
    assert ev["patch"]["diff"]["changed"] == [["S", 1, 1], ["S", 2, 1]]
    Prep.card = {**Prep.card, "patch": {**Prep.card["patch"], "applied": False, "confirm": "delete"}}
    assert H.act_event(Prep) is None  # a change waiting for consent is never replayed
    Prep.card = {"type": "datacard"}
    assert H.act_event(Prep) is None


@pytest.fixture
def client():
    pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient

    from birds.web.server import create_app
    from birds.web.settings import Settings

    s = Settings(demo_delay=0.0, signing_secret=b"x" * 32, signing="configured", rate_limit=0)
    with TestClient(create_app(s)) as c:
        yield c


def _events(r):
    return [json.loads(f[6:]) for f in r.text.split("\n\n") if f.startswith("data: ")]


def test_the_chat_turn_streams_the_act_event_before_the_answer_with_the_card_s_steps(client):
    chat = {"messages": [{"role": "user", "content": "corrige les formules"}], "lang": "fr",
            "attachments": [{"name": "classeur_ventes.xlsx", "content": B64, "encoding": "base64", "fresh": True}]}  # fmt: skip
    evs = _events(client.post("/api/chat", json=chat))
    kinds = [e["type"] for e in evs]
    act = next(e for e in evs if e["type"] == "act")
    answer = next(e for e in evs if e["type"] == "answer")
    assert kinds.index("act") < kinds.index("answer") and kinds.index("act") < kinds.index("delta")
    card = answer["widgets"][0]
    assert act["name"] == "classeur_ventes.xlsx" and act["version"] == card["version"] == 2
    assert act["patch"]["id"] == card["patch"]["id"] and act["patch"]["ops"] == card["patch"]["ops"]
    assert act["patch"]["steps"] == card["patch"]["steps"] and card["patch"]["steps"]
    assert all(s["label"].startswith(("corrige ", "nettoie ")) and s["sheet"] == "Ventes" for s in act["patch"]["steps"])
    assert act["patch"]["steps"][0] == {"n": 1, "of": 21, "op": "set_formula", "kind": "fixed", "sheet": "Ventes",
                                        "ref": "F9", "label": "corrige F9"}
    # a turn that changes nothing streams no act event
    chat["messages"] = [{"role": "user", "content": "vérifie mon fichier"}]
    assert "act" not in [e["type"] for e in _events(client.post("/api/chat", json=chat))]


def test_apply_route_returns_the_steps_in_the_reader_s_language(client):
    body = {"name": "classeur_ventes.xlsx", "content": B64, "encoding": "base64", "lang": "en",
            "patch": {"ops": [{"op": "style", "range": "Ventes!A3:H3", "bold": True}]}}  # fmt: skip
    d = client.post("/api/workbook/apply", json=body).json()
    assert d["ok"] and d["steps"] == [{"n": 1, "of": 1, "op": "style", "kind": "style_bold", "sheet": "Ventes",
                                       "ref": "A3:H3", "label": "bolds A3:H3"}]  # fmt: skip


# ------------------------------------------------------------------ documents


@pytest.mark.parametrize(("text", "want"), [
    ("@append b2\n- Associer les élèves au suivi", {"id": "b2", "status": "changed", "find": "Associer les élèves au"}),
    ("@cell b4 1 1 = 65 000", {"id": "b4", "status": "changed", "find": "65"}),
    ("@after b1\n# Enjeux\nUn paragraphe.", {"id": "b6", "status": "added", "find": ""}),
    ("@move b5 after b1", {"id": "b5", "status": "moved", "find": ""}),
])  # fmt: skip
def test_document_steps_come_from_the_diff_of_the_two_versions(text, want):
    old = B.base()
    ops, _ = patch.parse_patch(text, old, "")
    new = patch.apply_all(old, ops)[0]
    steps = docsteps.steps(old, new, "fr")
    assert len(steps) == 1 and {k: steps[0][k] for k in want} == want
    assert steps[0]["n"] == 1 and steps[0]["of"] == 1 and steps[0]["label"]
    en = docsteps.steps(old, new, "en")
    assert en[0]["label"] != steps[0]["label"] and en[0]["find"] == steps[0]["find"]


def test_document_step_labels_name_the_section_and_its_word_counts():
    old = B.base()
    ops, _ = patch.parse_patch("@append b2\n- Associer les élèves au suivi", old, "")
    new = patch.apply_all(old, ops)[0]
    assert docsteps.steps(old, new, "fr")[0]["label"] == "modifie « Objectifs » (+5 −0 mots)"
    assert docsteps.steps(old, new, "en")[0]["label"] == "edits 'Objectifs' (+5 −0 words)"
    assert docsteps.steps(old, old) == []  # nothing changed: nothing to replay
