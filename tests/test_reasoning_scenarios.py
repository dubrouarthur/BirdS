"""The fixed reasoning scenarios (scripts/reasoning_data.py), offline: a draft that stops too early, on every kind of
subject, never reaches the user as it is. Measured before / after in docs/HARNESS.md § 26."""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import reasoning_data as D  # noqa: E402
import reasoning_scenarios as S  # noqa: E402


@pytest.mark.parametrize("sc", D.CHAT, ids=[s["id"] for s in D.CHAT])
def test_chat_scenarios(sc):
    row = S.run_chat(sc)
    assert row["ok"], row


@pytest.mark.parametrize("sc", D.CANVAS, ids=[s["id"] for s in D.CANVAS])
def test_canvas_scenarios(sc, monkeypatch):
    from birds.canvas import images

    monkeypatch.setenv("BIRD_CANVAS_PROGRESSIVE", "1")
    original = images.search_web, images.search_commons
    row = S.run_canvas(sc)
    assert row["ok"], row
    assert (images.search_web, images.search_commons) == original
    assert os.environ["BIRD_CANVAS_PROGRESSIVE"] == "1"


@pytest.mark.parametrize("sc", D.PIPELINE, ids=[s["id"] for s in D.PIPELINE])
def test_pipeline_scenarios(sc):
    row = S.run_pipeline(sc)
    assert row["ok"], row


def test_the_set_covers_every_family_in_both_languages():
    fams = {s["family"] for s in D.CHAT + D.CANVAS + D.PIPELINE}
    assert fams >= {"incomplete", "shallow", "promise", "calculation", "cut", "give_up", "edit", "document", "guard"}
    assert {s["lang"] for s in D.CHAT} == {"fr", "en"} and len(D.CHAT) >= 18
