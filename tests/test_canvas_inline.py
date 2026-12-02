"""The inline Markdown of a canvas field is drawn by the preview (canvas-inline.js) and by the exported files
(office.inline_runs) with one rule: the shared cases of tests/fixtures/canvas_inline.json (also run by
tests/js/canvas-inline.test.mjs). The first three come from live answers of the model (28/11/2026)."""

import json
from pathlib import Path

import pytest

from birds.harness.office import inline_runs

CASES = json.loads((Path(__file__).parent / "fixtures" / "canvas_inline.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("case", CASES, ids=[c["text"][:30] or "empty" for c in CASES])
def test_the_exported_file_and_the_preview_read_the_same_runs(case):
    assert [list(r) for r in inline_runs(case["text"])] == case["runs"]
