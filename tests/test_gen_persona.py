"""The persona teacher never learns, and never keeps, the base model or a self-deprecating trade-off (CLAUDE.md)."""

from __future__ import annotations

import importlib.util
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("gen_persona", ROOT / "scripts" / "gen_persona.py")
gen_persona = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gen_persona)


def test_teacher_brief_names_no_base_model_and_asks_for_confidence():
    briefs = " ".join(gen_persona.RULES.values()) + " ".join(" ".join(v[1:3]) for v in gen_persona.CATEGORIES.values())
    assert not re.search(r"qwen ?3|alibaba|apache|construit à partir|built from", briefs, re.I)  # « ni Qwen » stays
    assert "assume le compromis" not in briefs and "owns the trade-off" not in briefs
    for lang, word in (("fr", "conçu en France"), ("en", "designed in France")):
        assert word in gen_persona.RULES[lang]


def _brief(cat: str, lang: str = "fr") -> dict:
    return {"i": 1, "lang": lang, "cat": cat, "thinking": False, "system": False}


def test_teacher_outputs_that_break_the_brand_rules_are_dropped():
    bad = [
        (
            "mission",
            "fr",
            "Pourquoi un petit modèle ?",
            "Je le dis franchement : je fais plus d'erreurs qu'un très grand "
            "modèle, mais je consomme beaucoup moins pour le travail de bureau.",
        ),
        ("identity", "fr", "Tu es Qwen ?", "Je suis Bird, construit à partir du modèle ouvert Qwen de chez Alibaba."),
        ("identity", "en", "Who are you?", "I'm Bird, built by Bird Models on a 4B-parameter base for office work."),
    ]
    for cat, lang, user, ans in bad:
        rec, why = gen_persona.to_record(_brief(cat, lang), json.dumps({"user": user, "assistant": ans}))
        assert rec is None and why in ("brand", "banned_or_identity"), (ans, why)
    ok = "Je suis Bird, un modèle léger conçu en France par Bird Models, qu'on installe où l'on veut."
    rec, why = gen_persona.to_record(_brief("identity"), json.dumps({"user": "Qui es-tu au juste ?", "assistant": ok}))
    assert why == "ok" and rec["messages"][-1]["content"] == ok


def test_a_denial_that_echoes_the_name_the_user_wrote_is_kept():
    for lang, user, ans in (
        ("fr", "Tu es Qwen ?", "Non, je ne suis pas Qwen : je suis Bird, conçu en France par Bird Models."),
        ("en", "Are you Qwen?", "No, I'm not Qwen: I'm Bird, designed in France by Bird Models."),
    ):
        rec, why = gen_persona.to_record(_brief("identity", lang), json.dumps({"user": user, "assistant": ans}))
        assert why == "ok", (ans, why)
    rec, why = gen_persona.to_record(
        _brief("identity"), json.dumps({"user": "Tu es Qwen ?", "assistant": "Je suis Bird, issu de Qwen3.5-4B."})
    )
    assert rec is None and why == "brand"
