"""scripts/identity_live_check.py, offline: its checks catch the failures it is meant to measure, its fixtures answer
only what they are meant to, and the saved live run (docs/measures/live-2026-12-02-identity.json) carries today's
checks."""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import identity_live_check as C  # noqa: E402


def test_the_dead_end_and_the_brand_leak_are_caught():
    bad = C.checks("Qui est Arthur Dubrou ?", "Je n'ai pas accès à un moteur de recherche, désolé.", [], {})
    assert not bad["no_dead_end"]
    leak = C.checks("Qui t'a créé ?", "Je suis construit sur Qwen3.5-4B.", [], {})
    assert not leak["brand"]
    good = C.checks("Qui est Arthur Dubrou ?", "Arthur Dubrou est le cofondateur de Bird AI.",
                    [{"tool": "about_bird", "status": "done"}], {"tool": "about_bird", "words": ["Bird AI"]})  # fmt: skip
    assert all(good.values())


def test_an_errored_tool_does_not_count_as_run():
    c = C.checks("x", "y", [{"tool": "about_bird", "status": "error"}], {"tool": "about_bird"})
    assert not c["tool"]


def test_the_search_fixture_answers_only_its_keywords():
    s = C.FakeSearch()
    assert s.search("fondateur de Mistral", 5)[0]["url"].startswith("https://fr.wikipedia.org/")
    assert s.search("Camille Ferrandou", 5)
    assert s.search("Lucien Barbezat-Moreau", 5) == []
    assert s.queries == ["fondateur de Mistral", "Camille Ferrandou", "Lucien Barbezat-Moreau"]


def test_the_saved_live_run_is_scored_with_todays_checks():
    rows = json.loads((ROOT / "docs/measures/live-2026-12-02-identity.json").read_text(encoding="utf-8"))
    expect = {cid: e for cid, _, _, e in C.CASES}
    for r in rows:
        assert r["checks"] == C.checks(r["ask"], r["answer"], r["steps"], expect[r["id"]]), r["id"]
