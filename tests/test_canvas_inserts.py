"""A chart or a table the conversation holds goes into the open document as it is (birds/canvas/inserts.py); an
edit that names a section is aimed at it (patch.named_target). Fixed set: scripts/bench_doc_followups.py."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import bench_doc_followups as B  # noqa: E402

from birds.canvas import dsl, inserts, patch, turn  # noqa: E402
from birds.web import canvas_web  # noqa: E402


@pytest.mark.parametrize("case", B.CASES, ids=[c[0][:40] for c in B.CASES])
def test_fixed_follow_ups(case):
    assert B.outcome(*case[:4]) == case[4]


def test_only_a_plain_insertion_of_the_chart_is_the_harnesss():
    yes = ["insère cette courbe dans le document", "Ok, ajoute le graphique au rapport stp", "mets le graphique à la fin",
           "insert this chart into the document please", "put that table in the report", "ajoute ce tableau"]  # fmt: skip
    no = ["ajoute un graphique de l'évolution des ventes", "insère ce graphique et commente-le",
          "ajoute le graphique des ventes 2025", "pourquoi ce graphique ?", "ajoute ce graphique à mon mail",
          "explique ce tableau", "ajoute une courbe", "supprime ce graphique", "insère cette image dans le document"]  # fmt: skip
    for w in yes:
        assert inserts.ask(w), w
    for w in no:
        assert inserts.ask(w) is None, w


def _canvas(charts=True):
    raw = {"aid": "a0123456789ab", "version": 3, "doc": B.DOC, "open": True}
    if charts:
        raw["charts"] = [{**B.CHART, "source": "data", "data_source": {"label": "Banque mondiale · SL.UEM.TOTL.ZS",
                                                                       "url": "https://data.worldbank.org"}}]  # fmt: skip
    return canvas_web.canvas_in(raw)


def test_the_chart_is_placed_row_for_row_with_its_unit_and_source():
    c = _canvas()
    p = turn.plan("insère cette courbe dans le document", c, "fr")
    assert p.mode == "direct" and "Taux de chômage en France" in p.said and "à l'identique" in p.said
    doc, done, failed = patch.apply_all(p.base, p.ops)
    assert not failed and [b["title"] for b in doc["blocks"]] == ["Introduction", "Le marché", "Les prix",
                                                                  "Taux de chômage en France", "Conclusion"]  # fmt: skip
    part = doc["blocks"][3]["parts"][0]
    assert part["t"] == "chart" and part["type"] == "line" and part["unit"] == "%" and part["rows"] == B.CHART["rows"]
    assert part["source"] == "Banque mondiale · SL.UEM.TOTL.ZS"  # never the chat's keyword « data »
    dsl.validate(doc)
    # where the words say
    for words, titles in (
        ("insère ce graphique après la section 2", ["Introduction", "Le marché", "Taux de chômage en France"]),
        ("mets le graphique au début du document", ["Taux de chômage en France", "Introduction"]),
    ):
        got, _, _ = patch.apply_all(B.DOC, turn.plan(words, _canvas(), "fr").ops)
        assert [b["title"] for b in got["blocks"]][: len(titles)] == titles, words
    inside = turn.plan("insère ce graphique dans la section 3", _canvas(), "fr")
    got, _, _ = patch.apply_all(B.DOC, inside.ops)
    assert len(got["blocks"]) == 4 and got["blocks"][2]["parts"][-1]["t"] == "chart" and "dans « Les prix »" in inside.said
    en = turn.plan("insert this chart into the document", _canvas(), "en")
    assert en.mode == "direct" and en.said.startswith("I put the chart")


def test_a_chart_from_the_browser_is_validated_like_any_chart():
    bad = [{"type": "line", "columns": ["a"], "rows": [["x", 1]]}, {"type": "evil", "columns": ["a", "b"], "rows": []},
           {"type": "bar", "columns": ["a", "b"], "rows": [["x", "<script>"]]}, "nope", None]  # fmt: skip
    c = canvas_web.canvas_in({"aid": "a0123456789ab", "version": 1, "doc": B.DOC, "open": True, "charts": bad})
    assert c["charts"] == []
    many = canvas_web.canvas_in({"aid": "a0123456789ab", "version": 1, "doc": B.DOC, "open": True,
                                 "charts": [{**B.CHART, "title": f"c{i}"} for i in range(5)]})  # fmt: skip
    assert [x["title"] for x in many["charts"]] == ["c3", "c4"]
    # nothing in the conversation: the request is the model's (never an invented chart)
    p = turn.plan("insère cette courbe dans le document", _canvas(charts=False), "fr")
    assert p.mode == "patch"


def test_the_last_table_of_the_answers_is_read_as_written():
    assert inserts.tables_in(B.TABLE_MD)[0]["rows"] == B.TABLE_ROWS
    text = "## Comparatif des prix\n\n| A | B |\n|:--|--:|\n| **x** | 1 |\n\nPuis :\n| C | D |\n|---|---|\n| y | 2 |\n| z |\n"
    got = inserts.tables_in(text)
    assert got[0] == {"title": "Comparatif des prix", "rows": [["A", "B"], ["x", "1"]]}
    assert got[1]["rows"] == [["C", "D"], ["y", "2"], ["z", ""]]
    assert inserts.tables_in("pas de tableau | ici") == []
    msgs = [{"role": "assistant", "content": B.TABLE_MD}, {"role": "user", "content": "ok"},
            {"role": "assistant", "content": "D'accord."}, {"role": "user", "content": "et ?"},
            {"role": "assistant", "content": "Voilà."}]  # fmt: skip
    assert inserts.last_table(msgs) is None  # two answers ago at most
    assert inserts.last_table(msgs[:3])["rows"] == B.TABLE_ROWS


def test_a_named_section_is_the_target_of_the_edit():
    d = B.DOC
    for words, want in (
        ("améliore la section 2", "b2"), ("réécris la dernière section", "b4"), ("développe la partie sur le marché", "b2"),
        ("raccourcis l'introduction", "b1"), ("simplify the conclusion", "b4"), ("étoffe la section prix", "b3"),
        ("ajoute un tableau dans la section 3", "b3"),
        # not one block, or a new block, or a place relative to a block
        ("améliore les sections 2 et 3", None), ("ajoute une section sur les risques", None),
        ("ajoute une section après la section 2", None), ("ajoute un tableau comparatif des prix", None),
        ("rends le document plus court", None), ("améliore le marché du travail", None),
    ):  # fmt: skip
        assert patch.named_target(words, d) == want, words
    p = turn.plan("améliore la section 2", _canvas(False), "fr")
    msg = turn.turn_message(p, "améliore la section 2", "fr")
    assert p.target == "b2" and "Le bloc à modifier" in msg and "Le marché" in msg and "Introduction" not in msg


def test_a_patch_about_the_chart_is_given_its_exact_block():
    p = turn.plan("insère ce graphique dans la section 2 et commente-le", _canvas(), "fr")
    assert p.mode == "patch" and p.offer
    msg = turn.turn_message(p, "…", "fr")
    assert "::: chart type=line" in msg and "2005: 8,5" in msg and "2024: 7,4" in msg  # the document's own format
    assert p.target == "b2"  # « dans la section 2 »: the model is shown that section and the chart's block
    assert turn.plan("raccourcis l'introduction", _canvas(), "fr").offer == ""  # nothing about a chart: nothing added
    assert "dernier graphique de la conversation : « Taux de chômage en France »" in turn.describe(_canvas(), "fr")


def test_through_the_web_stack_no_generation_and_a_new_version(monkeypatch):
    from fastapi.testclient import TestClient

    from tests.test_canvas import _app
    from tests.test_web import post_chat

    app, llm = _app([])
    with TestClient(app) as client:
        events = post_chat(client, {
            "messages": [{"role": "user", "content": "trace la courbe du chômage"},
                         {"role": "assistant", "content": "Voici la courbe."},
                         {"role": "user", "content": "insère cette courbe dans le document"}],
            "lang": "fr", "canvas": {"aid": "a0123456789ab", "version": 3, "doc": B.DOC, "open": True,
                                     "charts": [B.CHART]}})  # fmt: skip
    final = [e for e in events if e["type"] == "canvas" and e["phase"] == "final"]
    assert len(final) == 1 and final[0]["base"] == 3
    charts = [p for b in final[0]["doc"]["blocks"] for p in b["parts"] if p["t"] == "chart"]
    assert len(charts) == 1 and charts[0]["rows"] == B.CHART["rows"]
    answer = next(e for e in events if e["type"] == "answer")
    assert "J'ai inséré le graphique" in answer["content"] and answer["canvas"]["version"] == 4
    assert not llm.prompts  # the harness placed it: no figure went through the model
    assert not [e for e in events if e["type"] == "step" and str(e.get("tool", "")).startswith("make_")]
