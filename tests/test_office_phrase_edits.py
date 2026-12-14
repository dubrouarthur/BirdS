"""Replay two chat edits on real native files, with no network or persistent conversation."""

import hashlib
import io
from types import SimpleNamespace
from zipfile import ZipFile

from docx import Document
from pptx import Presentation
from pptx.util import Inches

from birds.canvas import officemap
from birds.harness import officetools
from birds.harness.config import Config, Context
from birds.harness.office_doc import link

URL = "https://example.invalid/budget"


def _turns(path, target, part, lang):
    old = "Budget 2024 · Source · 120 €"
    title = "Bilan" if lang == "fr" else "Review"
    for version, new in enumerate(("Budget 2025 · Source · 140 €", f"{title} 2025 · Source · 165 €"), 1):
        ctx = Context(config=Config(workspace=path.parent, audit_file=None), http=None, lang=lang)
        ctx.agent_first = True
        source, current, _ = officetools.resolve(path.parent, path.name)
        assert current == version
        before = source.read_bytes()
        args = {
            "path": path.name,
            "base_revision": f"v{version}-" + hashlib.sha256(before).hexdigest(),
            "operations": [{"op": "replace_text", "id": target, "find": old, "replace": new}],
        }
        result = officetools.edit(None, args, SimpleNamespace(lang=lang, flagged=False), ctx)
        assert len(ctx.files) == 1, result
        saved = path.parent / ctx.files[0]
        assert saved.name == f"Budget-v{version + 1}{path.suffix}"
        assert source.read_bytes() == before
        with ZipFile(io.BytesIO(before)) as a, ZipFile(saved) as b:
            assert sorted(a.namelist()) == sorted(b.namelist())
            assert [name for name in a.namelist() if a.read(name) != b.read(name)] == [part]
        yield saved, new
        old = new


def test_word_phrase_edits(tmp_path):
    path = tmp_path / "Budget.docx"
    doc = Document()
    doc.sections[0].header.paragraphs[0].text = "Annexe 2024"
    p = doc.add_paragraph()
    p.add_run("Budget ")
    p.add_run("2024").bold = True
    p.add_run(" · ")
    link(p, URL, "Source")
    p.add_run(" · 120 €").italic = True
    doc.save(path)
    for saved, expected in _turns(path, "p1", "word/document.xml", "fr"):
        reopened = Document(saved)
        assert reopened.sections[0].header.paragraphs[0].text == "Annexe 2024"
        p, = reopened.paragraphs
        assert p.text == expected
        assert [(h.text, h.url) for h in p.hyperlinks] == [("Source", URL)]
        assert [r.text for r in p.runs if r.bold] == ["2025"]
        assert [r.text for r in p.runs if r.italic] == [expected[expected.rindex(" · "):]]


def test_pptx_phrase_edits(tmp_path):
    path = tmp_path / "Budget.pptx"
    deck = Presentation()
    slide = deck.slides.add_slide(deck.slide_layouts[6])
    slide.notes_slide.notes_text_frame.text = "Appendix 2024"
    box = slide.shapes.add_textbox(Inches(1), Inches(1), Inches(8), Inches(2))
    for text in ("Budget ", "2024", " · ", "Source", " · 120 €"):
        run = box.text_frame.paragraphs[0].add_run()
        run.text = text
        if text == "2024":
            run.font.bold = True
        if text == "Source":
            run.hyperlink.address = URL
        if "€" in text:
            run.font.italic = True
    deck.save(path)
    for saved, expected in _turns(path, f"s1.{box.shape_id}", "ppt/slides/slide1.xml", "en"):
        page, = Presentation(saved).slides
        assert page.notes_slide.notes_text_frame.text == "Appendix 2024"
        shape, = page.shapes
        assert shape.shape_id == box.shape_id and shape.text == expected
        runs = shape.text_frame.paragraphs[0].runs
        assert [(r.text, r.hyperlink.address) for r in runs if r.hyperlink.address] == [("Source", URL)]
        assert [r.text for r in runs if r.font.bold] == ["2025"]
        assert [r.text for r in runs if r.font.italic] == [expected[expected.rindex(" · "):]]


def test_repeated_labels_keep_their_distinct_targets_and_exclude_inserted_words():
    doc = Document()
    p = doc.add_paragraph()
    for suffix in ("a", "b"):
        p.add_run("Budget 2024 · ")
        link(p, f"{URL}/{suffix}", "Source")
        p.add_run(" / ")
    buf = io.BytesIO()
    doc.save(buf)
    ops = [
        {"op": "replace_text", "find": "Budget 2024 · Source", "replace": "Budget 2025 · notre Source"},
        {"op": "replace_text", "find": "notre", "replace": "notre référence"},
    ]
    updated, log = officemap.apply(buf.getvalue(), "budget.docx", ops)
    assert len(log) == 2 and all("2 replacement(s)" in line for line in log)
    p = Document(io.BytesIO(updated)).paragraphs[0]
    assert p.text == "Budget 2025 · notre référence Source / " * 2
    assert [(h.text, h.url) for h in p.hyperlinks] == [("Source", f"{URL}/{s}") for s in ("a", "b")]
