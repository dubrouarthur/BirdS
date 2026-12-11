"""The inline marks of a document (birds/canvas/marks.py) read the same runs as the page and the editor
(birds/web/static/canvas-marks.js): one fixture for both (tests/js/canvas-marks.test.mjs)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from birds.canvas import marks

CASES = json.loads((Path(__file__).parent / "fixtures" / "canvas_marks.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("case", CASES, ids=[c["text"][:30] or "empty" for c in CASES])
def test_the_same_runs_as_the_page(case):
    assert marks.mark_runs(case["text"]) == case["runs"]
    assert marks.to_markdown(case["runs"]) == case["md"]


def test_written_back_it_reads_the_same():
    for case in CASES:
        assert marks.mark_runs(case["md"]) == case["runs"]
