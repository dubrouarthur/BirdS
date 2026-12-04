"""A pilot logbook exported in UTF-16 (owner's report, 04/12/2026): « Liste-Vols-Aerogest-Logbook-04_12_2026.csv »
and « Analyse mon total d'heures de vol » gave columns « D□a□t□e », a donut of a garbled column, a plan card « 0 sur
2 faites » and « Je repars sur une base nette ». Each test replays one part of that turn on synthetic fixtures
(tests/fixtures/data/make_fixtures.py: logbook, timesheet). No network, no live model."""

from __future__ import annotations

import json
import sys
import unicodedata
from pathlib import Path
from types import SimpleNamespace

import pytest

from birds.harness.analysis import read_table, read_text_table, run_query
from birds.harness.analysis.card import explain, result_text, row_noun
from birds.harness.analysis.cells import fmt_duration, fmt_value, parse_duration
from birds.harness.analysis.hooks import finish, prepare
from birds.harness.analysis.planner import columns_text, rule_plan
from birds.harness.analysis.profile import frame_of
from birds.harness.analysis.query import QueryError
from birds.harness.analysis.suggest import suggestions
from birds.harness.analysis.verify import check_numbers, numbers_in
from birds.harness.textcodec import clean_text, decode_bytes

DATA = Path(__file__).parent / "fixtures" / "data"
sys.path.insert(0, str(DATA))
import make_fixtures as MF  # noqa: E402

NAME = "Liste-Vols-Aerogest-Logbook-04_12_2026.csv"  # the name of the owner's file (the content is synthetic)
VARIANTS = list(MF.LOGBOOK_NAMES.values())
ROWS, MINUTES = MF.logbook_rows()  # the fixture's own rows: the expected figures, computed apart from Bird
TOTAL_H = MINUTES / 60  # 177 h 05


def _minutes(hm: str) -> int:
    if not hm:
        return 0
    h, m = hm.split(":")
    return int(h) * 60 + int(m)


# ---------------------------------------------------------------- decoding (1)


@pytest.mark.parametrize("name", VARIANTS)
def test_every_encoding_of_the_logbook_reads_to_the_same_text(name):
    text, enc = decode_bytes((DATA / name).read_bytes())
    assert enc == {"utf-16le-bom": "utf-16", "utf-16le": "utf-16", "utf-8-bom": "utf-8",
                   "cp1252": "windows-1252"}[next(k for k, v in MF.LOGBOOK_NAMES.items() if v == name)]  # fmt: skip
    assert text.splitlines()[0].split(";") == MF.LOGBOOK_COLUMNS
    assert "\x00" not in text and "﻿" not in text and unicodedata.is_normalized("NFC", text)
    assert text == decode_bytes((DATA / VARIANTS[0]).read_bytes())[0]


@pytest.mark.parametrize("codec,bom", [("utf-16-le", b""), ("utf-16-be", b""), ("utf-16-be", b"\xfe\xff"),
                                       ("utf-32-le", b""), ("utf-32-le", b"\xff\xfe\x00\x00"),
                                       ("utf-32-be", b"\x00\x00\xfe\xff"), ("utf-8", b"\xef\xbb\xbf")])  # fmt: skip
def test_boms_and_bomless_wide_text(codec, bom):
    text = "Date;Lieu Départ;Temps Total\n05/03/2023;LFPN;01:25\n"
    got, _ = decode_bytes(bom + text.encode(codec))
    assert got == text


def test_text_decoded_the_wrong_way_is_repaired():
    raw = (DATA / MF.LOGBOOK_NAMES["utf-16le-bom"]).read_bytes()
    good = decode_bytes(raw)[0]
    # read as Windows-1252 / Latin-1 by another client: every byte is still there, the text comes back whole
    assert clean_text(raw.decode("latin-1")) == good
    cp = (DATA / MF.LOGBOOK_NAMES["utf-16le"]).read_bytes()
    assert clean_text(cp.decode("cp1252", errors="replace")).startswith("Date;Lieu D")
    # read as UTF-8 with replacement (the old app: file.text()): the accents are lost, the NULs and the BOM go
    lossy = clean_text(raw.decode("utf-8", errors="replace"))
    assert lossy.startswith("Date;Lieu D") and "\x00" not in lossy
    # and saved again as UTF-8 then read from disk (the server path): never taken for UTF-16
    again, enc = decode_bytes(raw.decode("utf-8", errors="replace").encode("utf-8"))
    assert enc == "utf-8" and again.startswith("Date;Lieu D") and "\x00" not in again
    # a decomposed « é » (macOS) is one character, as typed
    assert decode_bytes("Départ".encode())[0] == "Départ"


@pytest.mark.parametrize("name", VARIANTS)
def test_the_table_reads_121_flights_and_23_named_columns(name):
    t = read_table(DATA / name, NAME)
    assert t.shape == (121, 23) and t.columns == MF.LOGBOOK_COLUMNS and t.meta["separator"] == ";"
    # the text path (the app sends the decoded text) and the bytes path agree
    assert read_text_table(decode_bytes((DATA / name).read_bytes())[0], NAME).columns == MF.LOGBOOK_COLUMNS


def test_a_utf16_text_garbled_by_an_old_client_still_gives_23_columns():
    raw = (DATA / MF.LOGBOOK_NAMES["utf-16le"]).read_bytes()
    t = read_text_table(raw.decode("utf-8", errors="replace"), NAME)
    assert t.shape == (121, 23) and t.columns[0] == "Date" and not any("\x00" in c for c in t.columns)


# ---------------------------------------------------------------- durations


@pytest.mark.parametrize("cell,hours", [("1:25", 85 / 60), ("01:25", 85 / 60), ("123:45", 123.75), ("1:25:30", 1 + 25.5 / 60),
                                        ("1h25", 85 / 60), ("1 h 25", 85 / 60), ("1h25min", 85 / 60), ("7h", 7.0),
                                        ("7 heures", 7.0), ("45 min", 0.75), ("1,5 h", 1.5), ("-0:30", -0.5)])  # fmt: skip
def test_parse_duration(cell, hours):
    assert parse_duration(cell) == pytest.approx(hours)


@pytest.mark.parametrize("cell", ["1,5", "12", "Nord", "25:99", "12/05"])
def test_not_a_duration(cell):
    with pytest.raises(ValueError):
        parse_duration(cell)


def test_hours_are_written_as_a_pilot_writes_them():
    assert fmt_duration(TOTAL_H) == "177 h 05" and fmt_value(123.75, "h") == "123 h 45"
    assert fmt_value(12, "h") == "12 h" and fmt_value(0.5, "h") == "0 h 30" and fmt_value(-1.5, "h") == "-1 h 30"
    assert fmt_value(1234.25, "h") == "1 234 h 15"


@pytest.fixture(scope="module")
def logbook():
    return frame_of(read_table(DATA / MF.LOGBOOK_NAMES["utf-16le-bom"], NAME))


def test_durations_are_measures_and_times_of_day_are_not(logbook):
    total = logbook.col("Temps Total")
    assert total.type == "number" and total.unit == "h" and total.duration
    assert sum(v for v in total.values if v) == pytest.approx(TOTAL_H)
    for name in ("Temps Nuit", "Temps CDB", "Temps Double Commande", "Monomoteur", "Simulateur Temps"):
        assert logbook.col(name).unit == "h", name
    j = MF.LOGBOOK_COLUMNS.index("Temps Nuit")
    assert sum(v for v in logbook.col("Temps Nuit").values if v) == pytest.approx(sum(_minutes(r[j]) for r in ROWS) / 60)
    dep = logbook.col("Heure Départ")  # « 08:15 »: a time of day, never added up nor grouped by
    assert dep.type != "number" and dep.clock
    assert "Temps Total (durée, heures)" in columns_text(logbook, "fr")


def test_a_timesheet_with_mixed_writings_adds_up():
    f = frame_of(read_table(DATA / "feuille_temps_synthetique.csv"))
    lines = (DATA / "feuille_temps_synthetique.csv").read_text(encoding="utf-8").splitlines()[1:]
    want = 0.0
    for ln in lines:
        cell = ln.split(";")[5]
        if ":" in cell:
            h, m = cell.split(":")
            want += int(h) + int(m) / 60
        elif "h" in cell:
            h, _, m = cell.partition("h")
            want += int(h) + (int(m) / 60 if m else 0)
        else:
            want += float(cell.replace(",", "."))
    assert f.col("Durée").unit == "h" and sum(f.col("Durée").values) == pytest.approx(want)
    assert f.col("Début").clock and f.col("Fin").clock and f.col("Heures sup.").unit == "h"


# ---------------------------------------------------------------- the analysis chosen by meaning (2)


def test_the_total_of_flight_hours_is_one_exact_figure(logbook):
    plan = rule_plan(logbook, "Analyse mon total d'heures de vol", None)
    assert plan["query"] == {"op": "aggregate", "measure": "Temps Total", "agg": "sum"}
    res = run_query(logbook, plan["query"])
    assert res["scalar"] == pytest.approx(TOTAL_H, abs=1e-3) and res["unit"] == "h" and res["title"] == "Temps Total"
    assert explain(res, "fr", NAME) == "**Temps Total** : 177 h 05 sur 121 vols."
    assert "177 h 05" in result_text(res, "fr")
    # « combien d'heures en CDB ? » is a sum of hours, never a count of departure times
    pic = rule_plan(logbook, "Combien d'heures en tant que CDB ?", None)["query"]
    assert pic["measure"] == "Temps CDB" and pic["agg"] == "sum"


def test_the_one_click_analyses_make_sense_for_a_logbook(logbook):
    sugg = suggestions(logbook, "fr", source_label=NAME)
    labels = [s["label"] for s in sugg]
    assert labels[:3] == ["Évolution mensuelle", "Heures par type appareil", "Heures par catégorie"], labels
    for s in sugg:
        q = s["query"]
        assert q.get("agg") != "count", s  # never « Nombre de lignes par … » when there are hours to add up
        assert q.get("by") not in ("Heure Départ", "Heure Arrivée"), s
    parts = next(s for s in sugg if s["id"] == "parts")
    got = dict((r[0], r[1]) for r in parts["result"]["rows"])
    assert "Temps Total" not in got and got["Temps Nuit"] == pytest.approx(
        sum(v for v in logbook.col("Temps Nuit").values if v), abs=1e-3)  # fmt: skip


def test_several_measures_need_one_unit_and_no_group(logbook):
    with pytest.raises(QueryError, match="one unit"):
        run_query(logbook, {"op": "aggregate", "measures": ["Temps Nuit", "Atterrissages Jour"]})
    with pytest.raises(QueryError):
        run_query(logbook, {"op": "aggregate", "measures": ["Temps Nuit", "Temps IFR"], "by": "Type Appareil"})
    with pytest.raises(QueryError):
        run_query(logbook, {"op": "aggregate", "measures": ["Temps Nuit"]})


@pytest.mark.parametrize("name,noun", [(NAME, "vols"), ("ventes.csv", "ventes"), ("export_commandes_2025.csv",
                                       "commandes"), ("feuille_temps_synthetique.csv", "lignes"),
                                       ("budget_fusion.xlsx", "lignes"), ("process.csv", "lignes")])  # fmt: skip
def test_what_a_row_is_comes_from_the_files_name(name, noun):
    assert row_noun(name) == noun


def test_an_answer_in_hours_is_checked_to_the_minute():
    assert numbers_in("177 h 05")[0][0] == pytest.approx(TOTAL_H)
    assert numbers_in("soit 177:05")[0][0] == pytest.approx(TOTAL_H)
    assert check_numbers("Vous totalisez 177 h 05 de vol sur 121 vols (177,08 h).", [TOTAL_H, 121]) == []
    assert check_numbers("Vous totalisez 177 h 15 de vol.", [TOTAL_H, 121]) == ["177 h 15"]


# ---------------------------------------------------------------- the plan card (3) and the give-up line (4)


def test_the_table_read_by_the_harness_ticks_the_reading_step(tmp_path):
    from birds.harness import plan as taskplan

    (tmp_path / NAME).write_bytes((DATA / MF.LOGBOOK_NAMES["utf-16le-bom"]).read_bytes())
    prep = prepare(tmp_path, [NAME], "Analyse mon total d'heures de vol", "fr")
    message = f"Analyse mon total d'heures de vol\n\n[Fichier joint : {NAME}]" + prep.note
    items = taskplan.extract("Analyse mon total d'heures de vol", "fr", message)
    assert [i.kind for i in items] == ["read", "totals"] and items[0].done
    st = taskplan.status(items, [], "Vous totalisez 177 h 05 de vol.", {"read_file"})
    assert [s["status"] for s in st] == ["done", "done"]
    # without the harness's note (a PDF the model must read itself), the reading step still waits for read_file
    plain = taskplan.extract("Analyse mon total d'heures de vol", "fr", f"x\n\n[Fichier joint : {NAME}]")
    assert not plain[0].done


@pytest.mark.parametrize("stop", ["repetition", "max_steps", "loop", "empty_output"])
def test_a_model_that_gives_up_never_replaces_the_computed_total(tmp_path, stop):
    from birds.harness import giveup

    (tmp_path / NAME).write_bytes((DATA / MF.LOGBOOK_NAMES["utf-16le"]).read_bytes())
    prep = prepare(tmp_path, [NAME], "Analyse mon total d'heures de vol", "fr")
    plan = {"items": [{"kind": "read", "label": f"lecture de {NAME}", "status": "todo"},
                      {"kind": "totals", "label": "totaux", "status": "todo"}],
            "done": 0, "total": 2, "final": True, "missing": [f"lecture de {NAME}", "totaux"], "partial": True}  # fmt: skip
    run = SimpleNamespace(answer=giveup.answer(stop, [], "fr"), stop_reason=stop, partial=0, charts=[], report={},
                          plan=plan)  # fmt: skip
    finish(run, prep, "Analyse mon total d'heures de vol")
    assert run.answer.startswith("**Temps Total** : 177 h 05 sur 121 vols.") and "base nette" not in run.answer
    assert run.stop_reason == "answer" and run.report["data_check"] == {"rescued": stop}
    assert run.plan["done"] == 2 and "missing" not in run.plan and "partial" not in run.plan


# ---------------------------------------------------------------- the whole turn, with a scripted model


def _turn(content: str, outputs: list[str], monkeypatch) -> list[dict]:
    from fastapi.testclient import TestClient

    from birds.harness import FakeClient
    from birds.web.backends import HarnessBackend
    from birds.web.server import create_app
    from tests.test_web import _Tok, post_chat, settings

    monkeypatch.setenv("BIRD_NEXTSTEPS", "off")
    monkeypatch.setenv("BIRD_ROUTER", "regex")
    llm = FakeClient(outputs)
    app = create_app(settings(), server_backend=HarnessBackend(llm, _Tok(), kind="completions", model="bird-test"))
    body = {"messages": [{"role": "user", "content": "Analyse mon total d'heures de vol"}], "lang": "fr",
            "attachments": [{"name": NAME, "content": content, "fresh": True}]}  # fmt: skip
    with TestClient(app) as client:
        events = post_chat(client, body)
    assert all("\x00" not in p for p in llm.prompts)  # the model never reads « D\x00a\x00t\x00e »
    return events


def test_the_whole_turn_answers_the_total_with_the_card(monkeypatch):
    raw = (DATA / MF.LOGBOOK_NAMES["utf-16le-bom"]).read_bytes()
    said = "Vous totalisez 177 h 05 de vol sur 121 vols."
    events = _turn(decode_bytes(raw)[0], [said] * 4, monkeypatch)  # the app decodes the file (attach.js)
    ans = next(e for e in events if e["type"] == "answer")
    assert ans["content"].startswith(said) and ans["stop_reason"] == "answer"
    assert ans["plan"]["done"] == ans["plan"]["total"] == 2 and not ans["plan"].get("partial")
    card = next(w for w in ans["widgets"] if w["type"] == "datacard")
    assert (card["rows"], card["cols"]) == (121, 23) and [c["name"] for c in card["columns"]] == MF.LOGBOOK_COLUMNS
    assert card["answer"]["label"] == "Temps Total"
    assert card["answer"]["result"]["scalar"] == pytest.approx(TOTAL_H, abs=1e-3)
    assert next(c for c in card["columns"] if c["name"] == "Temps Total")["duration"]
    assert not [e for e in events if e["type"] == "suggestions" and e.get("items", [{}])[0].get("label") == "Relancer"]


def test_an_old_client_and_a_looping_model_still_get_the_total(monkeypatch):
    raw = (DATA / MF.LOGBOOK_NAMES["utf-16le-bom"]).read_bytes()
    loop = "Le total est de D a t e ; L i e u. " * 80
    events = _turn(raw.decode("utf-8", errors="replace"), [loop] * 4, monkeypatch)  # file.text() of the old app
    ans = next(e for e in events if e["type"] == "answer")
    assert "177 h 05 sur 121 vols" in ans["content"] and "base nette" not in ans["content"]
    assert ans["stop_reason"] == "answer" and ans["plan"]["done"] == 2
    card = next(w for w in ans["widgets"] if w["type"] == "datacard")
    assert (card["rows"], card["cols"]) == (121, 23) and not any("\x00" in c["name"] for c in card["columns"])
    assert json.dumps(card).count("\\u0000") == 0


# ---------------------------------------------------------------- the eval cases (scripts/data_eval.py --cases durations)


def test_duration_eval_cases_are_sound_and_the_rules_hold():
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
    import router_data as D

    frames = {}
    ok = 0
    for _cid, fx, text, _prev, gold, charts in D.DATA_PLAN_DURATIONS:
        f = frames.setdefault(fx, frame_of(read_table(DATA / fx)))
        ok += D.data_judge(rule_plan(f, text, None), gold, charts)["ok"]
        for k in ("measure", "by"):
            if gold and gold.get(k):
                f.col(gold[k])  # every column named by a case exists
    assert ok >= 10  # measured 04/12/2026: 1/10 before (hours read as text), 10/10 after
