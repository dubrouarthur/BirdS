"""« tools » family of the Bird S retrain (birds/synth/tools_v2.py) and its contamination gate."""

from __future__ import annotations

import pytest

from birds.synth import contam_gate, tools_v2


@pytest.fixture(scope="module")
def small():
    gate = contam_gate.default_index()
    return tools_v2.build(seed=0, scale=0.03, gate=gate), gate


def test_every_record_validates_and_none_copies_an_eval_item(small):
    result, gate = small
    recs = result["records"]
    assert len(recs) > 300
    assert all(not tools_v2.validate(r) for r in recs)
    contam_gate.assert_clean(recs, gate)


def test_sub_families_languages_and_reasoning(small):
    recs = small[0]["records"]
    subs = {r["meta"]["sub"] for r in recs}
    assert {"call", "followup", "loop", "parallel", "nocall"} <= subs
    langs = {r["lang"] for r in recs}
    assert langs == {"fr", "en"}
    share = sum(bool(r.get("thinking")) for r in recs) / len(recs)
    assert 0.15 < share < 0.5


def test_runtime_prompt_and_calls_follow_the_offered_schemas(small):
    for r in small[0]["records"][:200]:
        assert r["messages"][0]["role"] == "system" and "Bird" in r["messages"][0]["content"]
        offered = {t["function"]["name"] for t in r.get("tools") or []}
        for m in r["messages"]:
            for c in m.get("tool_calls") or []:
                assert c["function"]["name"] in offered


def test_gate_catches_copies_paraphrase_passes():
    idx = contam_gate.build_index(extra=["Qui es-tu ?", "quelle heure est-il à Tokyo ?"])
    assert idx.hit("qui es tu") == "exact"
    assert idx.hit("Salut, qui es-tu ?") == "contains"
    assert idx.hit("Présente-moi l'équipe qui a conçu cet assistant") is None
    rec = {"messages": [{"role": "user", "content": "quelle heure est-il à Tokyo ?"},
                        {"role": "assistant", "content": "…"}, {"role": "user", "content": "merci"}]}
    assert contam_gate.record_hit(rec, idx)  # history turns are checked too
