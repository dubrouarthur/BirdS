"""The « work » family of the Bird S retrain: generators, validators, contamination gate, teacher launcher."""

from __future__ import annotations

import json
import random
import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from birds.synth import work_v2 as W  # noqa: E402
from birds.synth import work_v2_teacher as T  # noqa: E402
from birds.synth.work_contam import Gate  # noqa: E402


@pytest.fixture(scope="module")
def gate():
    return Gate()


def _take(sub: str, n: int, seed: int = 5) -> list[tuple[str, dict]]:
    g = W.GENERATORS[sub](random.Random(seed))
    return [next(g) for _ in range(n)]


@pytest.mark.parametrize("sub", list(W.GENERATORS))
def test_every_generator_yields_valid_records(sub):
    for ask, rec in _take(sub, 25):
        assert W.validate(rec) == [], (sub, ask)
        assert rec["family"] == "work" and rec["sub"] == sub and rec["license"] == "apache-2.0"
        assert rec["lang"] in ("fr", "en")
        assert rec["messages"][-1]["role"] == "assistant"


def test_gate_catches_bench_items_and_lets_new_words_through(gate):
    assert gate.hit("Qui es-tu ?")
    assert gate.hit("supprime la diapo 3")
    assert gate.hit("Supprime   la DIAPO 3 !")  # folded
    assert gate.hit("dessine-moi un mouton")
    assert gate.hit("Ajoute sur la diapo 4 une section « Budget » avec 3 lignes de coûts pour l'équipe") is None


def test_built_requests_never_hit_the_gate(gate):
    res = W.build(seed=3, scale=0.02, gate=gate)
    assert res["train"] and res["manifest"]["total"]["train"] == len(res["train"])
    for rec in res["train"] + res["eval"]:
        user = next(m for m in rec["messages"] if m["role"] == "user")["content"]
        words = re.split(r"\n(?:Demande|Message|Request) ?: ", user)[-1].split("\n\n")[0]
        assert gate.hit(words) is None or rec["sub"] in ("draw_edit",), (rec["sub"], words)


def test_build_is_deterministic_and_splits_by_hash():
    a = W.build(seed=1, scale=0.01, only=["edit_intent", "memory"])
    b = W.build(seed=1, scale=0.01, only=["edit_intent", "memory"])
    assert [r["id"] for r in a["train"]] == [r["id"] for r in b["train"]]
    assert {r["id"] for r in a["train"]}.isdisjoint({r["id"] for r in a["eval"]})
    man = a["manifest"]["subs"]["edit_intent"]
    assert man["kept"] == man["target"] and man["train"] + man["eval"] == man["kept"]


def test_edit_intent_counts_the_cover_as_slide_one():
    from birds.canvas import patch

    for ask, rec in _take("edit_intent", 200):
        m = re.search(r"\bdiapo(?:sitive)? (\d+)\b|\bslide (\d+)\b", ask)
        if not m or rec["template"] not in ("ei_delete_deck", "ei_other_deck", "ei_component_deck"):
            continue
        n = int(m.group(1) or m.group(2))
        user = rec["messages"][1]["content"]
        target = json.loads(rec["messages"][-1]["content"])["target"]
        assert re.search(rf"{target} · (?:diapo|slide) {n} ·", user), (ask, target)
        assert n >= patch.first_no({"kind": "deck"})


def test_canvas_patch_applies_and_reasons_on_the_shown_number():
    from birds.canvas import dsl, patch

    seen_reason = 0
    for _ask, rec in _take("canvas_patch", 120):
        text = rec["messages"][-1]["content"]
        assert text.startswith("@")
        if rec["thinking"]:
            seen_reason += 1
            assert rec["messages"][-1]["reasoning_content"]
    assert seen_reason > 10
    doc = dsl.parse("---\ntitle: T\nsubtitle: S\n---\n# A\n- x\n\n# B\n- y\n\n# C\n- z\n", "deck", "fr")
    assert patch.index_of_no(doc, 3) == 1  # slide 3 = the second block: the cover is slide 1


def test_chart_comment_numbers_come_from_the_chart():
    for _ask, rec in _take("chart_make", 60):
        assert W.comment_numbers(rec["messages"]) == []
    rec = _take("chart_make", 1)[0][1]
    bad = json.loads(json.dumps(rec))
    bad["messages"][-1]["content"] = "La hausse atteint 12345 unités."
    assert any("not the chart's" in e for e in W.validate(bad))


def test_validate_catches_brand_cjk_json_and_tool_errors():
    rec = _take("edit_intent", 1)[0][1]
    for content, why in [("not json", "JSON"), ('{"a":1} 我', "CJK"), ('{"note":"tourne sur un GPU"}', "brand")]:
        bad = json.loads(json.dumps(rec))
        bad["messages"][-1]["content"] = content
        assert any(why in e for e in W.validate(bad)), content
    call = _take("brief_call", 1)[0][1]
    bad = json.loads(json.dumps(call))
    bad["messages"][-1]["tool_calls"][0]["function"]["arguments"]["weather"] = "yes"
    assert any("unknown argument" in e for e in W.validate(bad))
    bad["messages"][-1]["tool_calls"][0]["function"]["name"] = "send_money"
    assert any("not declared" in e for e in W.validate(bad))


def test_brand_rule_allows_a_painter_named_claude():
    assert not W._BRAND.search("une fiche sur Claude Monet")
    assert W._BRAND.search("je suis basé sur Qwen")


def test_memory_never_keeps_sensitive_data_or_orders():
    for _ask, rec in _take("memory", 300):
        if rec["task"] != "memory_extract":
            continue
        ops = json.loads(rec["messages"][-1]["content"])["ops"]
        assert all(o["sensitive"] == "none" and not o["instruction"] for o in ops)
        texts = {o["text"] for o in ops if o["op"] == "add"}
        for _cat, fr, en in W.K.MEM_SENSITIVE:
            assert fr not in texts and en not in texts


def test_french_elisions():
    assert W.elide("parle-moi de un maine coon") == "parle-moi d'un maine coon"
    assert W.elide("le site de le club") == "le site du club"
    assert W.elide("sous forme de étapes") == "sous forme d'étapes"
    assert W.elide("de haut en bas") == "de haut en bas"


def test_teacher_validators_reject_bad_outputs():
    rng = random.Random(2)
    msgs, ctx = T.SPECS["calc_code"].make(rng)
    assert T.SPECS["calc_code"].accept(f"print(round({ctx['ref']!r}, 2))", ctx) is not None
    assert T.SPECS["calc_code"].accept("import os\nprint(os.getcwd())", ctx) is None
    assert T.SPECS["calc_code"].accept("import locale\nprint(1)", ctx) is None
    assert T.SPECS["calc_code"].accept("print(1)", ctx) is None  # wrong result
    _msgs, ctx = T.SPECS["chart_comment"].make(rng)
    assert T.SPECS["chart_comment"].accept("- un\n- deux", ctx) is None
    assert T.SPECS["chart_comment"].accept("Un record à 987654 unités.", ctx) is None
    _msgs, ctx = T.SPECS["doc_rewrite"].make(rng)
    assert T.SPECS["doc_rewrite"].accept("Voici le texte réécrit.", ctx) is None
    assert T.SPECS["doc_rewrite"].accept(f"@delete {ctx['doc']['blocks'][0]['id']}", ctx) is None
    for name, t in T.TEACHERS.items():
        assert t["licence"] == "apache-2.0", name


def test_teacher_dry_run_never_prints_secrets(tmp_path):
    env = {"PATH": "/usr/bin:/bin", "PYTHONPATH": str(ROOT), "OVH_AI_TOKEN": "tok-very-secret-1",
           "OVH_APPLICATION_KEY": "ak-very-secret-2", "OVH_APPLICATION_SECRET": "as-very-secret-3",
           "OVH_CONSUMER_KEY": "ck-very-secret-4", "OVH_PROJECT_ID": "proj"}  # fmt: skip
    for extra in ([], ["--submit-job"]):
        out = subprocess.run([sys.executable, str(ROOT / "scripts" / "teacher_gen.py"), "--family", "work",
                              "--dry-run", "--spec", "calc_code", "--out", str(tmp_path), *extra],
                             capture_output=True, text=True, env=env, timeout=120)  # fmt: skip
        assert out.returncode == 0, out.stderr
        assert "very-secret" not in out.stdout + out.stderr
        assert "«redacted»" in out.stdout
