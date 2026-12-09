"""The § 9 training records (scripts/retrain_v3_data.py) and the v3 mix builder (scripts/build_mix_v3.py): labels
the harness accepts, nothing of a bench in train, whole templates held out, the team label, the audits."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import build_mix_v3 as B  # noqa: E402
import build_tools_mix as T  # noqa: E402
import retrain_v3_data as V  # noqa: E402

from birds.harness import router as R  # noqa: E402


@pytest.fixture(scope="module")
def recs():
    return V.records(T, 0, with_teacher=False)


def _decision(rec: dict) -> dict:
    return json.loads(rec["messages"][-1]["content"])


def test_every_family_of_section_9_has_records(recs):
    for fam in V.FAMILIES:
        got = recs["stats"][fam]
        assert got["train"] >= 20, (fam, got)
    assert recs["held"] and all(r["template"] not in recs["held"] for r in recs["train"])
    assert all(r["template"] in recs["held"] for r in recs["eval"])


def test_no_bench_phrase_reaches_train(recs):
    folds = V._bench_folds()
    for bench in ("comment faire un kig ha farz ?", "il me faut une pizza", "add a rainbow",
                  "ajoute une courbe de l'évolution du chômage en France"):  # fmt: skip
        assert R.fold(bench) in folds
    for r in recs["train"] + recs["eval"]:
        if r["task"] == "router":
            text, follow = B.router_message(r)
            assert follow or R.fold(text) not in folds, text


def test_labels_are_the_ones_the_harness_accepts(recs):
    by = {}
    for r in recs["train"]:
        if r["task"] == "router":
            by.setdefault(r["family"], []).append((B.router_message(r)[0], _decision(r)))
    # a dish, a life situation, a heavy use, a bare need: the module, its argument from the person's own words
    assert all(d["modules"][0]["tool"] == "find_recipe" for t, d in by["recipe"] if d["modules"])
    assert any("recette" not in t.lower() and d["modules"] for t, d in by["recipe"])
    assert {d["modules"][0]["args"]["when"] for _, d in by["energy"] if d["modules"]} <= {"next", "today", "tonight", "tomorrow"}
    for _text, d in by["places"]:
        assert all(set(m["args"]) == {"query"} for m in d["modules"])  # no town invented
    # a deliverable with figures and sources: the team, as the crew's own rules decide
    assert by["team"] and all(d["agent"] == "on" and d["needs_web"] for _, d in by["team"])
    # a reply that changes the drawing: the reply itself is the subject, never the example of the prompt
    for text, d in by["draw_edit"]:
        if d["modules"]:
            assert d["modules"] == [{"tool": "draw_scene", "args": {"subject": text, "edit": "change"}}]
    # an addition to the open document: an edit, no module beside it
    edits = [d for _, d in by["canvas_add"] if d["canvas"] == "edit"]
    assert len(edits) >= 30 and all(d["modules"] == [] and d["agent"] == "off" for d in edits)
    # a document with an image to insert: the subject is the topic
    for _text, d in by["doc_image"]:
        subject = d["modules"][0]["args"]["subject"].lower()
        assert "image" not in subject and "photo" not in subject


def test_the_figures_template_of_the_tools_mix_is_a_team_task():
    import random

    labels = [lab for tid, _lang, _text, _hist, lab in T.office(random.Random(0)) if tid == "of3"]
    assert labels and all(lab["agent"] == "on" for lab in labels)


def test_teacher_lines_pass_the_same_checks():
    import teacher_phrasings as TP

    banned, seen = V._bench_folds(), set()
    ok, _ = TP.validate("recipe", "fr", json.dumps({"text": "comment on fait un vrai houmous maison ?", "query": "houmous"}),
                        T, banned, seen)  # fmt: skip
    assert ok and ok["label"]["modules"] == [{"tool": "find_recipe", "args": {"query": "houmous"}}]
    assert ok["template"].startswith("r3t_recipe_fr")
    for line, why in (
        (json.dumps({"text": "comment on fait un vrai houmous maison ?", "query": "houmous"}), "duplicate"),
        (json.dumps({"text": "comment faire un kig ha farz ?", "query": "kig ha farz"}), "bench phrase"),
        (json.dumps({"text": "comment on prépare un bon taboulé libanais ?", "query": "couscous royal"}), "label refused"),
        (json.dumps({"text": "how do I cook a proper risotto?", "query": "risotto"}), "language"),
        ("pas du json", "not json"),
    ):  # fmt: skip
        got, reason = TP.validate("recipe", "fr", line, T, banned, seen)
        assert got is None and reason.startswith(why), (line, reason)
    assert TP.euros({"gpt-oss-120b": {"prompt_tokens": 1_000_000, "completion_tokens": 1_000_000}}) == pytest.approx(0.48)


def test_mix_builder_drops_stale_router_records_and_refuses_a_leak():
    assert B.stale({"source": "bird_tools", "task": "router"}) and B.stale({"source": "bird_work_v2", "task": "router"})
    assert not B.stale({"source": "bird_work_v2", "task": "data_plan"})
    msgs = R.messages("il me faut une pizza", hints=None, lang="fr")
    leak = {"id": "x", "task": "router", "messages": msgs + [{"role": "assistant", "content": "{}"}]}
    folds = V._bench_folds()
    assert B.leaks(leak, set(), folds) == "phrase"
    fine = {"id": "y", "task": "router", "messages": R.messages("il me faut un cordonnier", hints=None, lang="fr")
            + [{"role": "assistant", "content": "{}"}]}  # fmt: skip
    kept, removed = B.clean([leak, fine, dict(fine)], {B.prompt_hash(leak)} - {B.prompt_hash(fine)}, folds)
    assert [r["id"] for r in kept] == ["y", "y-d2"] and removed["ids_renamed"] == 1
    assert B.audit(kept, set(), folds)["bench_phrase_leaks"] == 0 and B.audit(kept, set(), folds)["duplicate_ids"] == 0
    assert B.section9({"template": "fj_pdf_to_img"}) == "file_job" and B.section9({"template": "cs_unzip"}) == "console"
    assert B.section9({"template": "r3rc1", "family": "recipe"}) == "recipe" and B.section9({"template": "we1"}) == ""
