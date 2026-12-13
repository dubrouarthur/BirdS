"""Editable Word/Excel files and their optional PDF must survive a multi-file turn together."""
import io
import runpy
import shutil
import subprocess
import time
from pathlib import Path

import openpyxl
import pytest
from docx import Document
from PIL import Image
from pypdf import PdfReader, PdfWriter

from birds.harness import doccode, docrender, toolresult
from birds.harness.config import Config, Context


def _pdf(label):
    pdf, data = PdfWriter(), io.BytesIO()
    pdf.add_blank_page(width=320, height=440)
    pdf.add_metadata({"/Title": label})
    pdf.write(data)
    return data.getvalue()


def _save(ctx, kind, pdf, *, base=None, rendered=None, checked=True):
    source = io.BytesIO()
    manifest = {"title": "Budget"}
    if kind == "docx":
        doc = Document()
        doc.add_paragraph("Prévisions").runs[0].bold = True
        doc.save(source)
    else:
        book = openpyxl.Workbook()
        ws = book.active
        ws.append(["Libellé", "Montant"])
        ws.append(["Train", 85])
        ws.append(["Repas", 35])
        ws.append(["Total", "=SUM(B2:B3)"])
        book.save(source)
        manifest["formulas"] = {"Sheet!B4": "=SUM(B2:B3)"}
    return doccode._deliver(ctx, kind, "example", source.getvalue(), manifest, rendered or docrender.Rendered(pdf=pdf),
                            [], base, 1, [], True, checked=checked)


@pytest.mark.parametrize("failure", ["missing", "partial", "check"])
def test_word_review_failure_never_attaches_an_earlier_preview_or_claims_a_clean_result(tmp_path, failure):
    ctx = Context(config=Config(workspace=tmp_path, audit_file=None), http=None)
    ctx.step_info = {"preview": {"title": "Earlier file"}}
    ctx.vision = True
    image = io.BytesIO()
    Image.new("RGB", (72, 96), "white").save(image, "JPEG")
    pdf = _pdf("Updated")
    rendered = docrender.Rendered([] if failure == "missing" else [image.getvalue()], pdf,
                                  pages=2 if failure == "partial" else 1)
    result = _save(ctx, "docx", pdf, rendered=rendered, checked=failure != "check")
    assert ctx.step_info["document"]["checked"] is False
    assert "could not be fully verified" in result
    if failure == "missing":
        assert "preview" not in ctx.step_info
        assert "preview_keys" not in doccode.embedded((tmp_path / ctx.files[0]).read_bytes())[1]
    else:
        preview = ctx.step_info["preview"]
        keys = doccode.embedded((tmp_path / ctx.files[0]).read_bytes())[1]["preview_keys"]
        assert preview["title"] == "Budget" and keys == [preview["pages"][0]["img"]]
    if failure != "check":
        assert "page numbers in order" not in result
    assert PdfReader(tmp_path / ctx.files[1]).metadata.title == "Updated"


def test_word_review_distinguishes_an_unchanged_render_from_a_legacy_file(tmp_path):
    ctx = Context(config=Config(workspace=tmp_path, audit_file=None), http=None)
    ctx.vision = True
    image = io.BytesIO()
    Image.new("RGB", (72, 96), "navy").save(image, "JPEG")
    rendered = docrender.Rendered([image.getvalue()], _pdf("First"), pages=1)
    assert toolresult.images_of(_save(ctx, "docx", rendered.pdf, rendered=rendered))
    base = doccode._base(ctx, "budget.docx", "docx")
    repeated = _save(ctx, "docx", rendered.pdf, base=base, rendered=rendered)
    assert ctx.step_info["document"]["changed_pages"] == [] and not toolresult.images_of(repeated)
    legacy = doccode._base(ctx, "budget.docx", "docx")
    legacy[4].pop("preview_keys")
    next_result = _save(ctx, "docx", rendered.pdf, base=legacy, rendered=rendered)
    assert "changed_pages" not in ctx.step_info["document"] and toolresult.images_of(next_result)


@pytest.mark.parametrize("order", [("docx", "xlsx"), ("xlsx", "docx")])
def test_same_title_keeps_both_editable_files_and_both_paired_pdfs(tmp_path, order):
    ctx = Context(config=Config(workspace=tmp_path, audit_file=None), http=None)
    for kind in order:
        _save(ctx, kind, _pdf(kind))
    assert len(ctx.files) == len(set(ctx.files)) == 4
    for i, kind in enumerate(order):
        native, pdf = [tmp_path / rel for rel in ctx.files[2*i:2*i+2]]
        assert pdf == native.parent / "runner" / native.with_suffix(".pdf").name
        assert PdfReader(pdf).metadata.title == kind
        assert doccode.current(ctx, native)
        if kind == "docx":
            assert Document(native).paragraphs[0].runs[0].bold
        else:
            assert openpyxl.load_workbook(native).active["B4"].value == "=SUM(B2:B3)"
            assert openpyxl.load_workbook(native, data_only=True).active["B4"].value == 120


def test_revision_does_not_replace_an_existing_pdf_or_its_original(tmp_path):
    ctx = Context(config=Config(workspace=tmp_path, audit_file=None), http=None)
    _save(ctx, "docx", _pdf("Original"))
    base = doccode._base(ctx, "budget.docx", "docx")
    existing = tmp_path / "bird_out/runner/budget-v2.pdf"
    existing.write_bytes(_pdf("Other"))
    _save(ctx, "docx", _pdf("Revised"), base=base)
    assert PdfReader(existing).metadata.title == "Other"
    assert base[0].read_bytes() == base[5]
    assert ctx.files[-2:] == ["bird_out/budget-v3.docx", "bird_out/runner/budget-v3.pdf"]
    assert doccode._base(ctx, "budget.docx", "docx")[1] == 3
    assert PdfReader(tmp_path / ctx.files[-1]).metadata.title == "Revised"


@pytest.mark.parametrize("kind", ["docx", "xlsx"])
@pytest.mark.parametrize("problem", ["empty", "truncated", "blocked", "symlink"])
def test_missing_or_unwritable_pdf_never_hides_or_invalidates_the_native_file(tmp_path, kind, problem):
    ctx = Context(config=Config(workspace=tmp_path, audit_file=None), http=None)
    folder = tmp_path / "bird_out/runner"
    folder.parent.mkdir()
    if problem == "blocked":
        folder.write_bytes(b"keep")
    elif problem == "symlink":
        folder.symlink_to(tmp_path, target_is_directory=True)
    pdf = _pdf(kind)
    result = _save(ctx, kind, {"empty": b"", "truncated": pdf[:64]}.get(problem, pdf))
    assert len(ctx.files) == 1 and Path(ctx.files[0]).suffix == f".{kind}"
    assert doccode.current(ctx, tmp_path / ctx.files[0])
    assert not (tmp_path / "budget.pdf").exists()
    info = ctx.step_info[doccode.KINDS[kind]["what"]]
    assert info["pdf"] is False and info["pdf_missing"] is True
    assert "PDF" in result and "not attached" in result
    if problem == "blocked":
        assert folder.read_bytes() == b"keep"


@pytest.mark.parametrize("failure", ["pdftoppm", "pdfinfo", "pdftotext", "deadline"])
@pytest.mark.parametrize("keep_pdf", [True, False])
def test_optional_preview_failure_keeps_completed_calculation_and_requested_pdf(
        tmp_path, monkeypatch, failure, keep_pdf):
    pdf, recalc = _pdf("Budget"), io.BytesIO()
    book = openpyxl.Workbook()
    book.active["B4"] = 120
    book.save(recalc)
    clock = [0]

    def command(cmd, **kwargs):
        if failure == "deadline" and cmd[0] != "soffice":
            pytest.fail("No preview operation can start once the budget is spent")
        if cmd[0] == failure:
            if failure == "pdftoppm":
                Path("page-1.jpg").write_bytes(b"partial")
                return subprocess.CompletedProcess(cmd, 1, "", "broken preview")
            if failure == "pdfinfo":
                raise FileNotFoundError
            raise subprocess.TimeoutExpired(cmd, 30)
        if cmd[0] == "soffice":
            if "pdf" in cmd:
                Path("out.pdf").write_bytes(pdf)
                if failure == "deadline":
                    clock[0] = 88
            else:
                Path("recalc/out.xlsx").write_bytes(recalc.getvalue())
                if failure == "deadline":
                    assert 0 < kwargs["timeout"] < docrender.RENDER_SECONDS - clock[0]
                    clock[0] += kwargs["timeout"]
        if cmd[0] == "pdftoppm":
            Path("page-1.jpg").write_bytes(b"preview")
        return subprocess.CompletedProcess(cmd, 0, "Pages: 1" if cmd[0] == "pdfinfo" else "Amount", "")

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(shutil, "which", lambda binary: binary)
    monkeypatch.setattr(subprocess, "run", command)
    Path("render.py").write_text(docrender.program("out.xlsx", keep_pdf=keep_pdf))
    with monkeypatch.context() as local:
        local.setattr(time, "monotonic", lambda: clock[0])
        runpy.run_path("render.py")
    rendered = docrender.unpack(Path("render.zip").read_bytes())
    assert rendered.pdf == (pdf if keep_pdf else b"")
    assert rendered.jpegs == ([] if failure in ("pdftoppm", "deadline") else [b"preview"])
    assert docrender.check_book({"formulas": {"Sheet!B4": "=SUM(B2:B3)"}}, rendered) == []
    assert rendered.calc_complete and rendered.calculated == {("Sheet", 4, 2): 120}
