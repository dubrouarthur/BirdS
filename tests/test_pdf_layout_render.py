"""Offline smoke tests of the exact Runner program. Only synthetic PDF operators."""
import io
import os
import shutil
import subprocess
from dataclasses import replace

import pytest
from pypdf import PdfReader

from birds.harness import runner
from birds.web import pdf_layout_render as layout
from birds.web.pdf_layout import extract
from tests.test_pdf_layout import PROSE, TITLE, _pdf, _text
from tests.test_pdf_text import sample


@pytest.fixture
def offline(monkeypatch, tmp_path):
    """The web venv need not carry PyMuPDF. Run the fixed script in an isolated interpreter."""
    exe = os.environ.get("BIRD_TEST_PYMUPDF_PYTHON") or shutil.which("python3")
    if not exe or subprocess.run([exe, "-IB", "-c", "import pymupdf, PIL"], capture_output=True).returncode:
        pytest.skip("set BIRD_TEST_PYMUPDF_PYTHON to a Python with PyMuPDF and Pillow")
    sessions = set()

    def put(cfg, session, name, data):
        assert name in ("source.pdf", "layout.json")
        sessions.add(session)
        (tmp_path / name).write_bytes(data)

    def execute(cfg, code, *, timeout, session):
        assert code in (layout._PROGRAM, layout._CLEAN)
        assert session in sessions and 0 < timeout <= 120
        proc = subprocess.run([exe, "-IB", "-c", code], cwd=tmp_path, timeout=timeout, text=True, capture_output=True)
        return dict(exit_code=proc.returncode, stdout=proc.stdout, stderr=proc.stderr)

    def get(cfg, session, name):
        assert session in sessions and name == "translated.pdf"
        return (tmp_path / name).read_bytes()

    monkeypatch.setattr(runner, "put_file", put)
    monkeypatch.setattr(runner, "execute", execute)
    monkeypatch.setattr(runner, "get_file", get)
    yield sessions
    assert not list(tmp_path.iterdir())


def test_same_face_baseline_and_artwork_no_surviving_original_or_shared_session(offline):
    data = sample(b"BT /F1 14 Tf 25 58 Td (Des informations importantes et utiles) Tj ET\n")
    pages = extract(data)
    for title in ("Renewables", "Solar"):
        output = layout.render(None, data, pages, {"p1_b1": title, "p1_b2": "Local"}, "en")
        assert data != output and extract(data) == pages
        out, = extract(output)
        assert sorted(b.text for b in out.blocks) == sorted([title, "Local", "2025", pages[0].blocks[3].text])
        edited = [next(b for b in out.blocks if b.text == t) for t in (title, "Local")]
        for before, after in zip(pages[0].blocks[:2], edited, strict=True):
            assert (after.font, after.size, after.baseline) == (before.font, before.size, before.baseline)
            assert abs(after.x0 - before.x0) < .5
            assert after.color == pytest.approx(before.color, abs=1)
        reader = PdfReader(io.BytesIO(output), strict=True)
        assert reader.pages[0].images[0].data == PdfReader(io.BytesIO(data)).pages[0].images[0].data
        assert title in reader.pages[0].extract_text() and "lectricité" not in reader.pages[0].extract_text()
    assert len(offline) == 2


def test_multiple_pages_and_lines_never_overwrite_an_unedited_page(offline):
    source = _pdf(TITLE + PROSE, _text(20, 430, "Untouched original second page"))
    pages = extract(source)
    raw = layout.render(None, source, pages, {"p1_b2": "Le même travail\nau même taux."}, "fr")
    first, last = extract(raw)
    assert last == pages[1]
    assert first.blocks[0] == pages[0].blocks[0]
    assert " ".join(b.text for b in first.blocks[1:]) == "Le même travail au même taux."
    assert first.blocks[1].baseline == pages[0].blocks[1].baseline


@pytest.mark.parametrize(("language", "label"), [("en", "Unsigned translation"), ("fr", "Traduction non signée")])
def test_signature_never_carried_over_to_the_copy(offline, language, label):
    data = _pdf(TITLE, mode="signature")
    raw = layout.render(None, data, extract(data), {"p1_b1": "Salaire"}, language)
    reader = PdfReader(io.BytesIO(raw))
    assert not reader.get_fields() and "/AcroForm" not in reader.root_object
    assert not reader.pages[0].get("/Annots") and b"/ByteRange" not in raw
    assert label in reader.pages[0].extract_text() and label == reader.metadata.title
    assert "Law on equal pay" not in reader.pages[0].extract_text()
    assert extract(data)[0].signatures and not extract(raw)[0].signatures


def test_french_punctuation_never_silently_becomes_a_replacement_character(offline):
    source = _pdf(_text(25, 370, "Original price, taxes included"))
    value = "C’est 10 €"
    result = layout.render(None, source, extract(source), {"p1_b1": value}, "fr")
    assert extract(result)[0].blocks[0].text == value
    assert PdfReader(io.BytesIO(result)).pages[0].extract_text().strip() == value


def test_reject_signature_overlapping_art_instead_of_covering_it(offline):
    source = _pdf("0.4 g 10 450 90 25 re f 0 g " + TITLE, mode="signature")
    with pytest.raises(ValueError, match="signature"):
        layout.render(None, source, extract(source), {"p1_b1": "Salaire"}, "fr")


def test_vertical_ink_overflow_rejected_even_when_the_advance_width_fits(offline):
    source = _pdf(_text(25, 300, "UPPERCASE", 1, 24))
    with pytest.raises(ValueError, match="fit"):
        layout.render(None, source, extract(source), {"p1_b1": "gap"}, "en")


@pytest.mark.parametrize(("value", "error"), [
    ("This is much too long to fit in the source line", "fit"),
    ("Extra\nline", "fit"),
    ("東京", "font"),
])
def test_expansion_and_missing_glyphs_are_refused_instead_of_substituted(offline, value, error):
    data = _pdf(TITLE)
    with pytest.raises(ValueError, match=error):
        layout.render(None, data, extract(data), {"p1_b1": value}, "en")


def test_unknown_face_refused_even_when_library_would_substitute(monkeypatch):
    monkeypatch.setattr(runner, "put_file", lambda *a: pytest.fail("no upload expected"))
    data = _pdf(TITLE).replace(b"/Helvetica-Bold", b"/MadeUpFontBold")
    with pytest.raises(ValueError, match="font"):
        layout.render(None, data, extract(data), {"p1_b1": "Equal"}, "en")


def test_reject_stale_geometry_unknown_ids_and_untrusted_inputs_before_transfer(monkeypatch):
    data = _pdf(TITLE)
    source = extract(data)
    monkeypatch.setattr(runner, "put_file", lambda *a: pytest.fail("no upload expected"))
    for changes in ({"p1_b0": "Title"}, {"p1_b1": " "}, {"p1_b1": "a\x00b"}, {"p1_b1": "Law on equal pay"}):
        with pytest.raises(ValueError):
            layout.render(None, data, source, changes, "en")
    with pytest.raises(ValueError, match="source"):
        layout.render(None, data, [replace(source[0], width=1)], {"p1_b1": "Title"}, "en")


def test_wrong_or_partial_bytes_cannot_be_delivered(monkeypatch):
    data = _pdf(TITLE)
    monkeypatch.setattr(runner, "put_file", lambda *a: None)
    monkeypatch.setattr(runner, "execute", lambda *a, **k: dict(exit_code=0, stdout="ok"))
    monkeypatch.setattr(runner, "get_file", lambda *a: b"%PDF-1.6 ...")
    with pytest.raises(ValueError, match="verify"):
        layout.render(None, data, extract(data), {"p1_b1": "Title"}, "en")


def test_timeout_discards_output_runs_cleanup_and_never_exposes_text(monkeypatch):
    data = _pdf(TITLE)
    calls = []

    def execute(cfg, code, **kwargs):
        calls.append((code, kwargs["session"]))
        return dict(exit_code=0, timed_out=True, stdout="confidential", stderr="confidential")

    monkeypatch.setattr(runner, "put_file", lambda *a: None)
    monkeypatch.setattr(runner, "execute", execute)
    monkeypatch.setattr(runner, "get_file", lambda *a: pytest.fail("no download expected"))
    with pytest.raises(ValueError, match="verify") as failure:
        layout.render(None, data, extract(data), {"p1_b1": "confidential"}, "en")
    assert "confidential" not in str(failure.value)
    assert [code for code, _ in calls] == [layout._PROGRAM, layout._CLEAN]
    assert calls[0][1] == calls[1][1] and "confidential" not in calls[0][0]
