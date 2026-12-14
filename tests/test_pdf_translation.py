"""Verify the chat route for imported PDFs with a simulated translation model."""

import base64
import io
import threading
import time

import pytest
from pypdf import PdfReader

from birds.canvas import pdf_text
from birds.harness.llm import CompletionsClient
from birds.web import pdf_layout
from birds.web.backends import ChatRequest, RunContext
from tests.test_pdf_layout import _pdf, _text
from tests.test_pdf_text import rotated, sample
from tests.test_translate_turn import backend_fixture, request_file  # noqa: F401


@pytest.mark.parametrize("mask", [False, True])
def test_translated_attachment_keeps_page_orientation_or_withholds_the_copy(backend_fixture, monkeypatch, mask):  # noqa: F811
    overlay = b"1 1 1 rg 0 70 5 64 re 70 70 300 64 re f" if mask else b""
    source = rotated(sample(overlay), 270)
    result, calls = request_file(
        backend_fixture, monkeypatch, "Traduis ce PDF en anglais sans changer la mise en page.",
        "Energie.pdf", source, lambda batch: dict(zip(batch, ["Green energy", "Local power"], strict=True)),
    )
    assert len(calls) == 1
    assert list(pdf_text.map_text(source).values()) == ["Électricité verte", "Énergie locale", "2025"]
    if mask:
        assert not result.get("files") and "original est intact" in result["content"]
        return
    (file,) = result["files"]
    assert file["name"] == "Energie-EN.pdf"
    output = base64.b64decode(file["data"])
    assert PdfReader(io.BytesIO(output)).pages[0].rotation == 270
    assert list(pdf_text.map_text(output).values()) == ["Green energy", "Local power", "2025"]


@pytest.mark.parametrize(("lang", "pages", "mode"), [
    ("fr", 34, "signature"), ("en", 2, "signature"), ("fr", 1, "unsigned"), ("en", 1, "field"),
])
def test_signature_diagnosis_is_local_and_never_translates_the_original(backend_fixture, monkeypatch, lang, pages, mode):  # noqa: F811
    # A widget overlapping the source would make a faithful reconstruction ambiguous.
    source = _pdf(*[_text(30, 460, "PRIVATE_SIGNED_TEXT")] * pages, mode=mode)
    prompt = "Traduis ce PDF en anglais" if lang == "fr" else "Translate this PDF into French"
    events = []

    def forbidden(*args, **kwargs):
        pytest.fail("No model call or in-place edits on an unsupported PDF")

    monkeypatch.setattr(CompletionsClient, "chat", forbidden)
    monkeypatch.setattr(pdf_text, "replace_text", forbidden)
    request = ChatRequest(
        messages=[{"role": "user", "content": prompt}],
        attachments=[{"name": "Bilan.pdf", "encoding": "base64", "content": base64.b64encode(source).decode()}],
        lang=lang, runner_ask=False, reflexion="auto", agent_flow="run",
    )
    backend_fixture.run(request, RunContext(events.append, threading.Event(), lambda _: "signed", time.monotonic() + 180))
    (answer,) = [e for e in events if e["type"] == "answer"]
    assert not answer.get("files") and "PRIVATE_SIGNED_TEXT" not in str(events)
    assert any(e.get("tool") == "edit_office_file" and e.get("status") == "error" for e in events)
    message = answer["content"]
    if mode == "signature":
        expected = (("34 pages", "une signature électronique", "préserver la signature", "copie non signée",
                     "reconstituée", "Aucune traduction") if lang == "fr" else
                    ("2-page PDF", "1 electronic signature", "original unchanged", "unsigned copy",
                     "reconstructed", "did not create a translation"))
        assert all(term in message for term in expected)
    else:
        assert "signature électronique" not in message and "electronic signature" not in message


@pytest.mark.parametrize("language", ["anglais", "français"])
def test_signed_pdf_separate_copy_through_chat(backend_fixture, monkeypatch, language):  # noqa: F811
    english = language == "anglais"
    original, translation = "La loi sur les salaires", "The law on wages"
    if not english:
        original, translation = translation, original
    source = _pdf(*[_text(30, 200, f"{original} {i}") for i in range(1, 35)], mode="signature")
    monkeypatch.setattr(pdf_text, "replace_text", lambda *_: pytest.fail("Never rewrite the signed file"))
    result, calls = request_file(
        backend_fixture, monkeypatch, f"Traduis ce PDF en {language} sans changer la mise en page.",
        "Loi.pdf", source, lambda batch: {k: v.replace(original, translation) for k, v in batch.items()},
    )
    assert len(calls) == 2
    assert sum(map(len, calls)) == 34 and "non officielle" in result["content"]
    (file,) = result["files"]
    assert file["name"] == ("Loi-EN-unsigned.pdf" if english else "Loi-FR-non-signe.pdf")
    translated = base64.b64decode(file["data"])
    assert b"/ByteRange" in source and b"/ByteRange" not in translated
    reader = PdfReader(io.BytesIO(translated))
    assert len(reader.pages) == 34 and "/AcroForm" not in reader.root_object
    for i, page in enumerate(reader.pages, 1):
        assert (page.mediabox.width, page.mediabox.height) == (400, 500)
        assert "/Annots" not in page
        text = page.extract_text()
        assert f"{translation} {i}" in text and original not in text
    assert ("Unsigned translation" if english else "Traduction non signée") in " ".join(text.split())


def test_signed_copy_with_overflow_is_withheld(backend_fixture, monkeypatch):  # noqa: F811
    source = _pdf(_text(30, 200, "La loi sur les salaires"), mode="signature")
    result, calls = request_file(
        backend_fixture, monkeypatch, "Traduis le PDF en anglais", "Loi.pdf", source,
        lambda batch: dict.fromkeys(batch, "Translation" * 50),
    )
    assert calls and not result.get("files") and "intact" in result["content"]


def test_other_pdf_errors_do_not_start_a_second_extraction(backend_fixture, monkeypatch):  # noqa: F811
    monkeypatch.setattr(pdf_layout, "extract", lambda *_: pytest.fail("Not a signature error"))
    result, calls = request_file(
        backend_fixture, monkeypatch, "Traduis ce PDF en anglais", "Bilan.pdf", sample(encrypted=True),
        lambda _: pytest.fail("No model call on an encrypted PDF"),
    )
    assert not calls and not result.get("files") and "original est intact" in result["content"]
