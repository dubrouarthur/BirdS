"""A download card cannot inherit another file's preview even on a mixed turn."""
import base64
import io
import json
import zipfile
from types import SimpleNamespace

import pytest

from birds.harness import docrender, runner
from birds.web.delivery_previews import delivered_previews, render_revision


def step(tool, error=None, **info):
    return SimpleNamespace(tool=tool, error=error, info=info, arguments={})


def test_mixed_turn_matches_written_files_not_step_indexes():
    word, slides = {"kind": "document", "title": "B"}, {"kind": "slides", "title": "C"}
    run = SimpleNamespace(
        files=["bird_out/photo.jpg", "bird_out/runner/B.pdf", "bird_out/C.pptx", "bird_out/B.docx",
               "bird_out/C-v2.pptx", "bird_out/C-v2.script.txt", "bird_out/runner/B.docx"],
        steps=[
            step("make_word", document={"file": "A.docx"}, preview={"kind": "document", "title": "wrong"}),
            step("make_word", document={"file": "B.docx"}, preview=word),
            step("make_slides", preview_file="C.pptx", preview=slides),
            step("run_office_script", office={"file": "C-v2.pptx"}),
            step("make_deck", error="failed", deck={"file": "C.pptx"}, preview=word),
        ],
    )
    previews, revision = delivered_previews(run)
    assert previews == {"bird_out/B.docx": word, "bird_out/C.pptx": slides}
    assert revision == "bird_out/C-v2.pptx"


def test_replaced_and_ambiguous_renderings_are_not_reused():
    run = SimpleNamespace(files=["bird_out/B.docx", "bird_out/A.docx"], steps=[
        step("make_document", preview={"kind": "document"}),
        step("make_word", document={"file": "B.docx"}, preview={"kind": "document"}),
        step("make_word", document={"file": "B.docx"}),
    ])
    assert delivered_previews(run) == ({}, None)


@pytest.mark.parametrize("ext", ["docx", "pptx"])
def test_only_the_edited_bytes_are_rendered_in_a_fresh_folder(tmp_path, monkeypatch, ext):
    if ext == "docx":
        from docx import Document

        doc = Document()
        doc.add_paragraph("La CSRD")
    else:
        from pptx import Presentation

        doc = Presentation()
        doc.slides.add_slide(doc.slide_layouts[0]).shapes.title.text = "La CSRD"
    stream = io.BytesIO()
    doc.save(stream)
    data = stream.getvalue()
    entry = {"name": "CSRD-v2." + ext, "data": base64.b64encode(data).decode()}
    ctx = SimpleNamespace(cancel=SimpleNamespace(is_set=lambda: False), seconds_left=lambda: 99)
    cfg = SimpleNamespace(runner_url="test", runner_token="key", runner_ask=True)
    folders = {}
    monkeypatch.setattr(runner, "put_file", lambda cfg, key, src, data: folders.update({key: (src, data)}))

    def execute(cfg, code, session, timeout):
        assert folders[session] == ("out." + ext, data)
        assert code == docrender.program("out." + ext, "fr", keep_pdf=False)
        return {"exit_code": 0}
    monkeypatch.setattr(runner, "execute", execute)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as archive:
        archive.writestr("page-1.jpg", b"v2")
        archive.writestr("pages.json", json.dumps({"pages": 1, "text": ["La CSRD"]}))
    monkeypatch.setattr(runner, "get_file", lambda *a: buf.getvalue())
    assert render_revision(entry, cfg, ctx, "fr") is None and not folders
    cfg.runner_ask = False
    for _ in range(2):
        result = render_revision(entry, cfg, ctx, "fr")
        assert result["rendered"] and result["kind"] == ("document" if ext == "docx" else "slides")
        assert list(result["media"].values()) == [base64.b64encode(b"v2").decode()]
    assert len(folders) == 2
    monkeypatch.setattr(runner, "get_file", lambda *a: b"bad")
    assert render_revision(entry, cfg, ctx, "fr") is None
    ctx.seconds_left = lambda: 10
    assert render_revision(entry, cfg, ctx, "fr") is None and len(folders) == 3
