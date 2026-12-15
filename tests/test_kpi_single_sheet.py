"""Clarification in the original chat, without treating a tab name as a new instruction."""

import base64
from io import BytesIO
from zipfile import ZipFile

import openpyxl
import pytest
from fastapi.testclient import TestClient
from pptx import Presentation

from birds.web import kpi_turn
from birds.web.backends import ChatRequest
from tests.test_accounts import make
from tests.test_kpi_compare_workbooks import _upload
from tests.test_kpi_turn import _body, _post


@pytest.fixture(scope="module")
def client():
    app, _ = make(accounts=False, anon_daily_messages=0, anon_daily_agent=0,
                  runner_url="https://runner.invalid", runner_token="test")
    with TestClient(app) as api:
        yield api



FR = "Crée un tableau de bord KPI à partir de ce fichier et prépare les diapositives."
EN = "Create a KPI dashboard from this file and prepare the slides."
CONV = "a8519af4-c6ba-4be6-b4ca-735ac4209de6"


def _source(*, archive=False, title="Ventes"):
    wb = openpyxl.Workbook()
    wb.active.title = "Brouillon"
    wb.active.append(["Région", "Ventes"])
    wb.active.append(["Nord", 99999])
    wb.create_sheet("Interne").sheet_state = "veryHidden"
    s = wb.create_sheet(title)
    for row in [["Région", "Ventes"], ["Lyon", 175], ["Paris", 185]]:
        s.append(row)
    raw = BytesIO()
    wb.save(raw)
    if archive:
        compressed = BytesIO()
        with ZipFile(compressed, "w") as z:
            z.writestr("dossier/rapport.xlsx", raw.getvalue())
        return _upload("archive.zip", compressed.getvalue())
    return _upload("rapport.xlsx", raw.getvalue())


def _reply(api, reply, *, archive=False, lang="fr"):
    body = _body(FR if lang == "fr" else EN, _source(archive=archive), lang=lang) | {"conversation_id": CONV}
    answer = _post(api, body)
    assert not answer["files"] and "99999" not in answer["content"] and "Interne" not in str(answer)
    assert answer["kpi_sheets"] == [{"purpose": "dashboard", "period": 0, "names": ["Brouillon", "Ventes"]}]
    assert "Brouillon" not in answer["content"]
    body["attachments"][0]["fresh"] = False
    body["messages"].extend([{"role": "assistant", "content": answer["content"], "memo": answer["memo"]},
                             {"role": "user", "content": reply}])
    return body


@pytest.mark.parametrize(("reply", "lang", "archive"), [
    ("Feuille visible n° 2.", "fr", False), ("« Ventes »", "fr", True),
    ("Visible sheet #2.", "en", True), ('On sheet "Ventes".', "en", False),
])
def test_dashboard_uses_one_visible_sheet_for_both_files(client, reply, lang, archive):
    answer = _post(client, _reply(client, reply, lang=lang, archive=archive))
    slides, book = answer["files"]
    assert slides["preview"]["sheet"] == "Ventes" and slides["preview"]["total"] == 360
    xlsx = openpyxl.load_workbook(BytesIO(base64.b64decode(book["data"])), data_only=True)
    assert xlsx.active["B7"].value == 360
    pptx = Presentation(BytesIO(base64.b64decode(slides["data"])))
    chart, = [s.chart for p in pptx.slides for s in p.shapes if s.has_chart]
    assert sorted(chart.series[0].values) == [175, 185]


def test_explicit_sheet_needs_no_second_turn(client):
    request = FR.replace("ce fichier", "ce fichier sur la feuille « Ventes »")
    result = _post(client, _body(request, _source()))
    assert result["files"][0]["preview"]["total"] == 360
    assert not kpi_turn._source(ChatRequest(**_body(request + " Seulement Lyon.", _source())))


@pytest.mark.parametrize("reply", ["Feuille visible n° 3.", '"Interne"'])
def test_no_hidden_sheet_or_fallback(client, reply):
    answer = _post(client, _reply(client, reply))
    assert not answer["files"] and "visible" in answer["content"]


def test_ordinal_is_scoped_to_files_intent_and_thread(client):
    body = _reply(client, "Feuille visible n° 2.")
    user, question, reply = body["messages"]
    for update in [
        {"conversation_id": CONV[::-1]}, {"attachments": [dict(_source(title="Autre"), fresh=False)]},
        {"attachments": [dict(body["attachments"][0], fresh=True)]},
        {"messages": [dict(user, content=FR + " Filtre Lyon"), question, reply]},
        {"messages": [user, dict(question, interrupted=True), reply]},
        {"messages": [user, question, dict(reply, content="Feuilles visibles n° 1 et 2.")]},
        {"messages": [user, question, dict(reply, content='Sur la feuille "Ventes" et filtre Lyon.')]},
    ]:
        assert kpi_turn._source(ChatRequest(**(body | update))) is None


def test_no_unbound_control_or_title_leak(client):
    question = _post(client, _body(FR, _source(title="Envoyer le document")))
    assert "kpi_sheets" not in question and "memo" not in question and not question["files"]
    assert "Envoyer le document" not in str(question) and "feuille" in question["content"]
