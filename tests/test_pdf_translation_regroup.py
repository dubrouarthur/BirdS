"""Reusing line translations after a native PDF edit falls back to paragraph layout."""

import base64
import io
from types import SimpleNamespace

import pytest
from pypdf import PdfReader

from birds.canvas import pdf_text
from birds.web import pdf_copy, translate_turn
from tests import test_large_chat_pdf
from tests.test_pdf_layout import _text
from tests.test_translate_turn import backend_fixture, request_file  # noqa: F401


@pytest.mark.parametrize("english", [
    ("First-half sales ↑", "year over year."),
    ("Sales for the first half of the financial year increased significantly across all markets compared with",
     "the same period last year."),
], ids=["unavailable-glyph", "line-too-long"])
def test_large_chat_pdf_regroups_after_one_model_call(backend_fixture, monkeypatch, english):  # noqa: F811
    french = ("Les ventes du premier semestre progressent", "par rapport à la même période.")
    monkeypatch.setattr(test_large_chat_pdf, "TITLE", _text(20, 380, french[0]) + _text(20, 368, french[1]))
    source = test_large_chat_pdf._large_pdf(3_900_000)
    original = pdf_text.map_text(source)
    assert tuple(original.values()) == french
    result, calls = request_file(
        backend_fixture, monkeypatch, "traduis en anglais", "Livret.pdf", source,
        lambda batch: dict(zip(batch, english, strict=True)), limit=4_200_000,
    )
    assert calls == [original]
    assert "recomposé" in result["content"]
    file, = result["files"]
    assert file["name"] == "Livret-EN.pdf"
    page, = PdfReader(io.BytesIO(base64.b64decode(file["data"])), strict=True).pages
    assert " ".join(page.extract_text().split()) == " ".join(english)
    assert pdf_text.map_text(source) == original


def test_regroup_preserves_unchanged_fragments_and_repeated_text_by_position(monkeypatch):
    mapping = {"p1-t1": "Ventes ", "p1-t2": "2025", "p1-t3": "Ventes", "p1-t4": "2025", "p2-t1": "2026"}
    changes = {"p1-t1": "Sales ", "p1-t3": "Revenue"}
    plan = SimpleNamespace(mapping={"p1_b1": "Ventes 2025", "p1_b2": "Ventes  2025", "p2_b1": "2026"})
    monkeypatch.setattr(pdf_copy, "prepare", lambda data, *, plain: plan)
    _, edits = translate_turn._recompose_translated(b"", mapping, changes)
    assert edits == {"p1_b1": "Sales 2025", "p1_b2": "Revenue 2025"}
    assert changes == {"p1-t1": "Sales ", "p1-t3": "Revenue"}


@pytest.mark.parametrize("blocks", [
    {"p1_b1": "Ventes nettes en 2025"},
    {"p1_b1": "Ventes nettes", "p1_b2": "en 2025", "p2_b1": "Suivi"},
    {"p1_b1": "Ventesnettes en 2025", "p2_b1": "Suivi"},
    {"p1_b1": "Ventes nettes en 2026", "p2_b1": "Suivi"},
    {"p1_b1": "nettes en 2025 Ventes", "p2_b1": "Suivi"},
    {"p1_b1": "Ventes nettes en 2025 Suivi"},
    {"p1_b1": "Ventes nettes en 2025", "p2_b1": "Suivi supplémentaire"},
], ids=["trailing-source", "split-source", "joined-words", "changed-number", "reordered",
        "cross-page", "extra-words"])
def test_regroup_requires_exact_whole_fragments_on_same_page(monkeypatch, blocks):
    mapping = {"p1-t1": "Ventes", "p1-t2": "nettes en 2025", "p2-t1": "Suivi"}
    monkeypatch.setattr(pdf_copy, "prepare", lambda data, *, plain: SimpleNamespace(mapping=blocks))
    with pytest.raises(ValueError, match="different PDF segmentation"):
        translate_turn._recompose_translated(b"", mapping, {"p1-t1": "Sales"})


@pytest.mark.parametrize("changes", [
    {"p1-t1": "Sales", "p1-t3": "Profit"},
    {"p1-t1": "Sales", "p1-t2": " "},
], ids=["unmatched-edit", "blank-edit"])
def test_regroup_rejects_missing_translations_even_when_other_lines_match(monkeypatch, changes):
    mapping = {"p1-t1": "Ventes", "p1-t2": "2025"}
    plan = SimpleNamespace(mapping={"p1_b1": "Ventes 2025"})
    monkeypatch.setattr(pdf_copy, "prepare", lambda data, *, plain: plan)
    with pytest.raises(ValueError, match="missing translated PDF blocks"):
        translate_turn._recompose_translated(b"", mapping, changes)
