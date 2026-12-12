"""The demo spreadsheet and its chips (UX audit 03/12/2026): every next step it offers is a change the demo makes
(a Total row, the sort by cost, the chart of its line totals), never a dead end on the generic introduction."""

from __future__ import annotations

import base64
import io
import json

import pytest

from birds.web.backends import sheet_edit_ask, sheet_next, sheet_state

ASK = {"fr": "Fais un tableur Excel du budget d'un séminaire", "en": "Make an Excel spreadsheet of a seminar budget"}


@pytest.fixture(scope="module")
def client():
    from fastapi.testclient import TestClient

    from birds.web.server import create_app
    from birds.web.settings import Settings

    with TestClient(create_app(Settings(rate_limit=0, demo_delay=0))) as c:
        yield c


def _turn(client, msgs, lang):
    events = [json.loads(line[5:]) for line in client.post(
        "/api/chat", json={"messages": msgs, "lang": lang}).text.splitlines() if line.startswith("data:")]  # fmt: skip
    answer = next(e for e in events if e["type"] == "answer")
    chips = next((e["items"] for e in events if e["type"] == "suggestions"), [])
    return answer, chips


def _rows(entry):
    from openpyxl import load_workbook

    ws = load_workbook(io.BytesIO(base64.b64decode(entry["data"]))).active
    return [[c.value for c in r] for r in ws.iter_rows(min_row=2)]


@pytest.mark.parametrize("lang", ["fr", "en"])
def test_every_chip_of_the_demo_sheet_is_a_change_it_makes(client, lang):
    msgs = [{"role": "user", "content": ASK[lang]}]
    answer, chips = _turn(client, msgs, lang)
    assert answer["files"] and len(chips) == 3
    seen = set()
    for _ in range(4):  # follow the chips: each one answered by its own change, the next ones fit the new version
        chip = next(c for c in chips if c["prompt"] not in seen)
        seen.add(chip["prompt"])
        msgs += [{"role": "assistant", "content": answer["content"]}, {"role": "user", "content": chip["prompt"]}]
        answer, chips = _turn(client, msgs, lang)
        assert "mode démo" not in answer["content"] and "demo mode" not in answer["content"], chip
        if sheet_edit_ask(chip["prompt"]) == "chart":
            (spec,) = answer["charts"]
            assert [r[1] for r in spec["rows"]] and spec["unit"] == "€"
            return
        assert answer["files"], chip
        assert 2 <= len(chips) <= 3


def test_the_total_row_is_a_sum_and_the_sort_keeps_the_formulas(client):
    msgs = [{"role": "user", "content": ASK["fr"]}]
    answer, _ = _turn(client, msgs, "fr")
    for ask in ("Ajoute une ligne Total au tableau.", "Trie le tableau par coût décroissant."):
        msgs += [{"role": "assistant", "content": answer["content"]}, {"role": "user", "content": ask}]
        answer, chips = _turn(client, msgs, "fr")
    rows = _rows(answer["files"][0])
    # one spreadsheet system, as live: the table is the Classeur card of its file (sample values said), never the
    # canvas mini-sheet; the demo's scripted chips stay the next steps
    (card,) = [w for w in answer["widgets"] if w.get("type") == "workbook"]
    assert card["made"]["file"] == answer["files"][0]["name"] and card["chips"] == [] and "canvas" not in answer
    assert [r[0] for r in rows] == ["Atelier de prise en main", "Suivi et bilan", "Hébergement du modèle (mois)", "Total"]
    assert [r[3] for r in rows] == ["=B2*C2", "=B3*C3", "=B4*C4", "=SUM(D2:D4)"]
    # the Total is there: no chip asks for it again; sorted highest first: the other way is offered
    assert [c["label"] for c in chips] == ["Fais-en un graphique", "Trie par coût croissant"]


def test_the_state_is_read_from_the_asks_after_the_last_sheet():
    made = {"role": "assistant", "content": "Le tableur est prêt. Les montants sont fictifs."}
    edited = {"role": "assistant", "content": "Le tableur est à jour : une ligne Total."}
    total = {"role": "user", "content": "Ajoute une ligne Total au tableau."}
    assert sheet_state([made]) == {"total": False, "order": ""}
    assert sheet_state([made, total, edited]) == {"total": True, "order": ""}
    assert sheet_state([made, total, {"role": "assistant", "content": "Autre chose."}]) is None
    assert sheet_state([made, total, edited, made]) == {"total": False, "order": ""}  # a new sheet starts over
    assert len(sheet_next({"total": True, "order": "desc"}, "en")) == 2
    assert sheet_edit_ask("Quelle heure est-il ?") == ""
    # figures of its own: a new chart of them, never the spreadsheet's (a false trigger of the demo)
    assert sheet_edit_ask("Fais un graphique en barres des ventes : janvier 10, février 20, mars 15") == ""
    assert sheet_edit_ask("Fais un graphique de ce tableau.") == "chart"
