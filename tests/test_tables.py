"""Tables in the conversation (live 04/12/2026, « il ne fait plus de tableau dans la conversation »):

turn 1 « fait un tableau des metriques d'entrainement et de leur interet » got an EMPTY spreadsheet (0 ligne) and a
« [….xlsx](//) » link; turn 2 « Ajoute des lignes d'exemple au tableau v1. » made a version 2 still empty, said
« Nouvelle version du tableau (code). » and offered a deck's chips. Both turns are replayed here with a scripted
model: an empty sheet is refused (the model answers with a filled Markdown table), a sheet's edit really applies
(version N+1 with the new rows, named), its chips are a sheet's, and no file name leaks as a dead link."""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from birds.canvas import convert, patch, turn
from birds.harness.guard import ToolError
from birds.harness.tools import files
from birds.web import canvas_web
from tests.test_canvas import _app, _canvas_body, _chat, _tool_call

ASK1 = "fait un tableau des metriques d'entrainement et de leur interet"
ASK2 = "Ajoute des lignes d'exemple au tableau v1."
TABLE = (
    "Voici les principales métriques d'entraînement :\n\n"
    "| Métrique | Intérêt |\n|---|---|\n"
    "| Loss d'entraînement | Écart entre prédictions et cibles sur les données vues |\n"
    "| Loss de validation | Révèle le surapprentissage |\n"
    "| Perplexité | Lisible pour un modèle de langage |\n"
)
EMPTY = {"title": "Métriques d'entraînement et intérêt", "columns": ["Métrique", "Intérêt"], "rows": []}


def _sheet(rows=()):
    return convert.from_tool("make_sheet", {**EMPTY, "rows": [list(r) for r in rows]})


# ------------------------------------------------------------------ turn 1: a table, never an empty sheet


def test_an_empty_sheet_is_refused_unless_a_blank_one_was_asked():
    ctx = SimpleNamespace(request=ASK1, config=SimpleNamespace(canvas_sink=None))
    with pytest.raises(ToolError, match="no rows"):
        files.make_sheet(dict(EMPTY), ctx)
    with pytest.raises(ToolError):
        files.make_sheet({**EMPTY, "rows": [["", None]]}, ctx)  # a row of blanks is no row
    # « un tableur vide à remplir »: the person's own template, the one empty sheet that is the deliverable
    captured: list[dict] = []
    blank = SimpleNamespace(request="Fais-moi un tableur vide à remplir : Métrique, Intérêt",
                            config=SimpleNamespace(canvas_sink=turn.sink_for(captured)))  # fmt: skip
    files.make_sheet(dict(EMPTY), blank)
    assert captured and captured[0]["args"]["rows"] == []
    assert not files.blank_sheet_asked("Fais un tableau des métriques d'entraînement du modèle")


def test_turn1_knowledge_table_is_answered_inline_after_the_empty_sheet_is_refused():
    from fastapi.testclient import TestClient

    app, llm = _app([_tool_call("make_sheet", **EMPTY), TABLE])
    with TestClient(app) as client:
        events = _chat(client, ASK1)
    answer = next(e for e in events if e["type"] == "answer")
    assert "| Loss de validation | Révèle le surapprentissage |" in answer["content"]
    assert not answer.get("files") and not answer.get("canvas")  # no empty card, no 0-row file
    assert "no rows" in json.dumps(json.loads(llm.prompts[1])["messages"], ensure_ascii=False)  # told why
    assert not [e for e in events if e["type"] == "canvas"]
    # the declined sheet is a neutral step, never « Le fichier n'a pas été créé » with a retry of the empty sheet
    from birds.web import backends

    assert files.EMPTY_SHEET.startswith(backends._EMPTY_SHEET)
    steps = [e for e in events if e["type"] == "step" and e.get("tool") == "make_sheet" and e.get("status") != "running"]
    assert steps and steps[-1]["status"] == "empty" and steps[-1]["summary"] == "Tableur sans aucune ligne écarté"


def test_turn1_a_filled_sheet_opens_with_its_rows_its_chips_and_no_dead_link():
    import base64
    import io

    from fastapi.testclient import TestClient
    from openpyxl import load_workbook

    rows = [["Loss", "Écart aux cibles"], ["Perplexité", "Lisible"], ["F1", "Classes rares"]]
    said = "Le tableau est prêt : [métriques-dentrainement-et-interet-20261204-162931.xlsx](//) avec deux colonnes."
    app, llm = _app([_tool_call("make_sheet", **{**EMPTY, "rows": rows}), said])
    with TestClient(app) as client:
        events = _chat(client, ASK1)
    answer = next(e for e in events if e["type"] == "answer")
    assert not answer["canvas"]
    entry, = answer["files"]
    card, = answer["widgets"]
    assert card["type"] == "workbook" and card["made"]["file"] == entry["name"]
    book = load_workbook(io.BytesIO(base64.b64decode(entry["data"])))
    assert [list(r) for r in book.active.iter_rows(min_row=2, values_only=True)] == rows
    assert "(//)" not in answer["content"] and "20261204" not in answer["content"]
    # the answer was only the file's line: the harness says what the card holds, counted
    assert "Métriques d'entraînement et intérêt" in answer["content"] and "3 lignes" in answer["content"]
    chips = [c for e in events if e["type"] == "suggestions" for c in e["items"]]
    labels = [c["label"] for c in chips]
    assert not any(x == "Ajoute trois lignes" or "section" in x.lower() or "couleur" in x.lower() for x in labels)


# ------------------------------------------------------------------ turn 2: the edit applies, version N+1


def test_rewrite_keeps_the_new_rows_of_a_sheet():
    base = _sheet()
    new = patch.rewrite(base, _sheet([["Loss", "x"]]))
    assert new["sheet"]["rows"] == [["Loss", "x"]] and "blocks" not in new
    assert turn.settle_patch(turn.Plan("patch", "sheet", "a1", base, 1), new, ASK2, "fr") == (
        "1 ligne ajoutée.", "1 ligne ajoutée")  # fmt: skip


def test_turn2_add_rows_applies_as_version_2_with_the_rows_named():
    from fastapi.testclient import TestClient

    app, llm = _app([TABLE])
    with TestClient(app) as client:
        events = _chat(client, ASK2, canvas=_canvas_body(_sheet(), version=1))
    prompt = json.loads(llm.prompts[0])["messages"][-1]["content"]
    assert "| Métrique | Intérêt |" in prompt and "Écris le tableau complet" in prompt
    final = [e for e in events if e["type"] == "canvas"][-1]
    assert final["phase"] == "final" and final["base"] == 1
    assert [r[0] for r in final["doc"]["sheet"]["rows"]] == ["Loss d'entraînement", "Loss de validation", "Perplexité"]
    answer = next(e for e in events if e["type"] == "answer")
    assert answer["canvas"]["version"] == 2
    assert "3 lignes ajoutées (3 lignes, 2 colonnes)." in answer["content"]
    assert "(code)" not in answer["content"]
    labels = [c["label"] for e in events if e["type"] == "suggestions" for c in e["items"]]
    assert labels and not any(x in " ".join(labels) for x in ("section", "couleur", "Section"))


def test_turn2_through_a_captured_make_sheet_keeps_the_rows():
    from fastapi.testclient import TestClient

    rows = [["Loss", "Écart aux cibles"], ["Perplexité", "Lisible"]]
    app, llm = _app([_tool_call("make_sheet", **{**EMPTY, "rows": rows}), "Deux lignes ajoutées."])
    with TestClient(app) as client:
        events = _chat(client, ASK2, canvas=_canvas_body(_sheet(), version=1))
    final = [e for e in events if e["type"] == "canvas"][-1]
    assert final["doc"]["sheet"]["rows"] == rows
    assert "2 lignes ajoutées" in next(e for e in events if e["type"] == "answer")["content"]


def test_turn2_an_unchanged_sheet_is_no_new_version():
    from fastapi.testclient import TestClient

    base = _sheet([["Loss", "x"]])
    app, llm = _app(["C'est fait.\n\n| Métrique | Intérêt |\n|---|---|\n| Loss | x |"])
    with TestClient(app) as client:
        events = _chat(client, "Ajoute une ligne au tableau", canvas=_canvas_body(base, version=1))
    answer = next(e for e in events if e["type"] == "answer")
    assert "aucune nouvelle version" in answer["content"]
    assert not answer.get("canvas") or answer["canvas"].get("version") != 2


# ------------------------------------------------------------------ the words around it


def test_chat_text_describe_and_memo_count_a_sheet_in_rows_and_columns():
    doc = _sheet([["Loss", "x"], ["F1", "y"]])
    said = turn.chat_text("sheet", doc, "fr", verb="patch", version=2)
    assert "(code)" not in said and "2 lignes, 2 colonnes" in said
    assert "2 rows, 2 columns" in turn.chat_text("sheet", doc, "en", verb="patch", version=2)
    d = turn.describe({"doc": doc, "version": 2}, "fr")
    assert d.startswith("tableau « Métriques d'entraînement et intérêt » v2 (2 lignes, 2 colonnes : Métrique, Intérêt")
    assert "sections" not in d and "Loss" in d
    assert "vide, à remplir" in turn.describe({"doc": _sheet(), "version": 1}, "fr")
    assert "2 rows" in turn.memo_line({"doc": doc, "version": 2})


def test_sheet_chips_follow_the_sheet():
    empty = [c["label"] for c in turn.sheet_chips(_sheet(), "fr")]
    assert empty[0] == "Remplis le tableau"
    budget = convert.from_tool("make_sheet", {"title": "Budget", "columns": ["Poste", "Montant"],
                                               "rows": [["Loyer", 1200], ["Énergie", 300], ["Assurance", 90]]})  # fmt: skip
    labels = [c["label"] for c in turn.sheet_chips(budget, "fr")]
    assert labels[:2] == ["Ajoute une ligne Total", "Fais-en un graphique"] and len(labels) == 3
    assert [c["label"] for c in turn.sheet_chips(budget, "en")][:2] == ["Add a Total row", "Make it a chart"]


def test_strip_file_lines_folds_accents_and_drops_dead_links():
    text = ("Le tableau est prêt : [métriques-dentrainement-20261204.xlsx](//) avec deux colonnes.\n\n"
            "Ajoutez vos lignes.")  # fmt: skip
    assert canvas_web.strip_file_lines(text, ["metriques-dentrainement-20261204.xlsx"]) == "Ajoutez vos lignes."
    # a dead link to another file keeps only its name, inline
    assert canvas_web.strip_file_lines("Voir [plan.docx](//).", []) == "Voir plan.docx."
    assert canvas_web.strip_file_lines("Fichier : budget.xlsx\nLe reste.", []) == "Le reste."


def test_adopt_never_opens_an_empty_sheet():
    run = SimpleNamespace(steps=[SimpleNamespace(tool="make_sheet", error=None, arguments=dict(EMPTY))], canvas=None,
                          answer="ok", files=[])  # fmt: skip
    canvas_web.adopt_files(run, None, "fr")
    assert run.canvas is None
