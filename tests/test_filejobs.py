"""File jobs on Bird Runner (birds/harness/filejobs.py): vetted programs, checked parameters, real runs."""

import json
import zipfile

import pytest

from birds.harness import filejobs
from birds.harness.config import Context
from birds.harness.guard import ToolError
from birds.harness.tools.actions import run_file_job
from tests.test_runner import cfg_for, service  # noqa: F401 - the real runner service, started once


def pdf(path, pages=2):
    from PIL import Image

    ims = [Image.new("RGB", (300, 420), (255 - 40 * i, 255, 255)) for i in range(pages)]
    ims[0].save(path, "PDF", save_all=True, append_images=ims[1:])


def ctx_for(url, tmp_path, salt):
    return Context(config=cfg_for(url, tmp_path, cache_salt=salt), http=None)


@pytest.mark.parametrize("job,files,params,why", [
    ("nope", ["a.pdf"], {}, "unknown job"),
    ("pdf_to_images", ["a.txt"], {}, "needs 1 file"),
    ("pdf_to_images", ["a.pdf"], {"format": "exe"}, "format must be one of"),
    ("pdf_to_images", ["a.pdf"], {"dpi": 5000}, "between 72 and 300"),
    ("pdf_to_images", ["a.pdf"], {"dpi": "x"}, "whole number"),
    ("merge_pdf", ["a.pdf"], {}, "needs 2 file"),
    ("split_pdf", ["a.pdf"], {}, "pages like"),
    ("split_pdf", ["a.pdf"], {"pages": "1; import os"}, "pages like"),
])  # fmt: skip
def test_nothing_unchecked_is_run(job, files, params, why):
    with pytest.raises(filejobs.JobError, match=why):
        filejobs.check(job, files, params)


def test_file_names_are_data_never_code():
    name = 'x"]); __import__("os").system("id"); ([".pdf'
    code = filejobs.program("pdf_to_images", [name], {"format": "JPEG"})
    compile(code, "job", "exec")  # still one valid program
    args = code.split("ARGS = json.loads(", 1)[1].split(")\n", 1)[0]
    assert json.loads(eval(args))["files"] == [name]  # noqa: S307 - a string literal the test itself built
    assert json.loads(eval(args))["params"] == {"format": "jpg", "dpi": 150}  # noqa: S307
    assert filejobs.results("3 pages\nOK [\"a.jpg\", \"b.jpg\"]") == ["a.jpg", "b.jpg"]
    assert filejobs.results("no line") == []


def test_pdf_to_jpeg_and_back(service, tmp_path):  # noqa: F811
    url, _ = service
    pdf(tmp_path / "scan.pdf", 2)
    ctx = ctx_for(url, tmp_path, "job-1")
    out = run_file_job(ctx, "pdf_to_images", {"format": "jpeg", "dpi": 100})
    assert "2 pages" in out and "download cards: scan-page-01.jpg, scan-page-02.jpg" in out
    assert ctx.files == ["bird_out/runner/scan-page-01.jpg", "bird_out/runner/scan-page-02.jpg"]
    from PIL import Image

    im = Image.open(tmp_path / "bird_out/runner/scan-page-01.jpg")
    assert im.format == "JPEG" and im.size[0] == 417
    card = ctx.step_info["widget"]
    assert card["type"] == "terminal" and card["job"] == "PDF en images" and card["exit_code"] == 0


def test_many_pages_come_back_as_one_archive(service, tmp_path):  # noqa: F811
    url, _ = service
    pdf(tmp_path / "long.pdf", 9)
    ctx = ctx_for(url, tmp_path, "job-2")
    run_file_job(ctx, "pdf_to_images", {"format": "png", "dpi": 72})
    assert ctx.files == ["bird_out/runner/long-pages-png.zip"]
    with zipfile.ZipFile(tmp_path / "bird_out/runner/long-pages-png.zip") as z:
        assert len(z.namelist()) == 9


def test_merge_split_images_tables_zip(service, tmp_path):  # noqa: F811
    from PIL import Image
    from pypdf import PdfReader

    url, _ = service
    pdf(tmp_path / "a.pdf", 2)
    pdf(tmp_path / "b.pdf", 3)
    ctx = ctx_for(url, tmp_path, "job-3")
    assert "2 files, 5 pages" in run_file_job(ctx, "merge_pdf")
    assert len(PdfReader(tmp_path / "bird_out/runner/fusion.pdf").pages) == 5
    assert "2 of 5 pages" in run_file_job(ctx, "split_pdf", {"pages": "1, 2"})  # the merged PDF just made
    with pytest.raises(ToolError, match="outside the document"):
        run_file_job(ctx, "split_pdf", {"pages": "7-9"})

    other = tmp_path / "t"
    other.mkdir()
    Image.new("RGB", (1200, 600), "red").save(other / "photo.png")
    (other / "ventes.csv").write_text("région;ca\nNord;10\nSud;32\n", encoding="utf-8")
    ctx = ctx_for(url, other, "job-4")
    assert "photo.png: 400x200" in run_file_job(ctx, "convert_image", {"format": "webp", "max_side": 400})
    assert Image.open(other / "bird_out/runner/photo.webp").size == (400, 200)
    assert "1 pages" in run_file_job(ctx, "images_to_pdf")
    assert "2 rows, 2 columns" in run_file_job(ctx, "convert_table", {"format": "xlsx"})
    from openpyxl import load_workbook

    ws = load_workbook(other / "bird_out/runner/ventes.xlsx").active
    assert [c.value for c in ws[1]] == ["région", "ca"] and ws["A3"].value == "Sud"
    run_file_job(ctx, "zip_files")
    with zipfile.ZipFile(other / "bird_out/runner/archive.zip") as z:
        assert {"photo.png", "ventes.csv"} <= set(z.namelist())


def test_without_the_remote_computer_no_job(tmp_path):
    from birds.harness.config import Config

    pdf(tmp_path / "a.pdf")
    with pytest.raises(ToolError, match="not configured"):
        run_file_job(Context(config=Config(workspace=tmp_path, audit_file=None), http=None), "pdf_to_images")


# ---- office_to_pdf, compress_pdf, ocr_pdf_or_image: programs of the remote computer (deploy/runner/Dockerfile); each
# test runs where its program is installed and is skipped elsewhere


@pytest.mark.parametrize("job,files,params,why", [
    ("office_to_pdf", ["a.pdf"], {}, "needs 1 file"),
    ("compress_pdf", ["a.pdf"], {"quality": "prepress; rm -rf"}, "quality must be one of"),
    ("compress_pdf", ["a.docx"], {}, "needs 1 file"),
    ("ocr_pdf_or_image", ["a.docx"], {}, "needs 1 file"),
])  # fmt: skip
def test_the_new_jobs_are_checked_too(job, files, params, why):
    with pytest.raises(filejobs.JobError, match=why):
        filejobs.check(job, files, params)


def test_every_job_is_one_valid_program_with_its_arguments_as_data():
    name = 'x"; import os; os.system("id"); ".docx'
    for job, j in filejobs.JOBS.items():
        files = [name.replace(".docx", (j.inputs or (".bin",))[0])] * max(j.min_files, 1)
        code = filejobs.program(job, files, {"pages": "1"} if "pages" in j.params else {})
        compile(code, job, "exec")
        assert code.count("os.system") == len(files)  # only inside the one JSON literal
        args = code.split("ARGS = json.loads(", 1)[1].split(")\n", 1)[0]
        assert json.loads(eval(args))["files"] == files  # noqa: S307 - a string literal the test itself built


def test_pictures_sent_with_the_message_are_files_of_the_conversation(tmp_path):
    from PIL import Image

    from birds.harness.config import Config
    from birds.harness.tools.actions import job_files

    (tmp_path / ".bird_images").mkdir()
    Image.new("RGB", (40, 30), "red").save(tmp_path / ".bird_images" / "01-photo.jpg")
    (tmp_path / "photo.jpg.txt").write_text("ce que Bird a lu dans l'image", encoding="utf-8")
    (tmp_path / "note.md").write_text("# Titre", encoding="utf-8")
    ctx = Context(config=Config(workspace=tmp_path, audit_file=None), http=None)
    assert sorted(job_files(ctx)) == ["note.md", "photo.jpg"]  # the picture under its own name, never the sidecar


def test_office_to_pdf(service, tmp_path):  # noqa: F811
    import shutil

    if not (shutil.which("soffice") or shutil.which("libreoffice")):
        pytest.skip("LibreOffice is not installed here")
    from docx import Document
    from pypdf import PdfReader

    url, _ = service
    doc = Document()
    doc.add_heading("Compte rendu", 1)
    doc.add_paragraph("Décision : le budget est validé à l'unanimité.")
    doc.save(tmp_path / "compte rendu.docx")
    (tmp_path / "note.txt").write_text("Été à Besançon : relevé des dépenses.\n", encoding="utf-8")
    ctx = ctx_for(url, tmp_path, "job-office")
    out = run_file_job(ctx, "office_to_pdf")
    assert "download cards: compte rendu.pdf, note.pdf" in out
    assert ctx.files == ["bird_out/runner/compte rendu.pdf", "bird_out/runner/note.pdf"]
    assert "budget est validé" in PdfReader(tmp_path / "bird_out/runner/compte rendu.pdf").pages[0].extract_text()
    assert "Besançon" in PdfReader(tmp_path / "bird_out/runner/note.pdf").pages[0].extract_text()
    card = ctx.step_info["widget"]
    assert card["job"] == "Document en PDF" and ".bird-lo" not in " ".join(card["files"])


def test_compress_pdf(service, tmp_path):  # noqa: F811
    import shutil

    if not shutil.which("gs"):
        pytest.skip("Ghostscript is not installed here")
    import random

    from PIL import Image

    url, _ = service
    rnd = random.Random(7)
    im = Image.new("RGB", (1400, 1000))
    im.putdata([(rnd.randrange(256), rnd.randrange(256), rnd.randrange(256)) for _ in range(1400 * 1000)])
    im.save(tmp_path / "photo.pdf", "PDF", resolution=300)
    ctx = ctx_for(url, tmp_path, "job-gs")
    out = run_file_job(ctx, "compress_pdf", {"quality": "screen"})
    assert "% smaller" in out and ctx.files == ["bird_out/runner/photo-leger.pdf"]
    assert (tmp_path / "bird_out/runner/photo-leger.pdf").stat().st_size < (tmp_path / "photo.pdf").stat().st_size


def test_ocr(service, tmp_path):  # noqa: F811
    import shutil

    if not shutil.which("tesseract"):
        pytest.skip("Tesseract is not installed here")
    from PIL import Image, ImageDraw, ImageFont

    url, _ = service
    im = Image.new("RGB", (1200, 300), "white")
    try:
        font = ImageFont.truetype("DejaVuSans.ttf", 64)
    except OSError:
        pytest.skip("no font to draw the test page")
    ImageDraw.Draw(im).text((40, 100), "Facture 2026 Bird", fill="black", font=font)
    im.save(tmp_path / "scan.png")
    ctx = ctx_for(url, tmp_path, "job-ocr")
    run_file_job(ctx, "ocr_pdf_or_image")
    assert ctx.files == ["bird_out/runner/scan-texte.txt"]
    assert "Facture 2026" in (tmp_path / "bird_out/runner/scan-texte.txt").read_text(encoding="utf-8")


def test_a_missing_program_is_said_in_one_line(service, tmp_path):  # noqa: F811
    import shutil

    if shutil.which("gs"):
        pytest.skip("Ghostscript is installed here")
    url, _ = service
    pdf(tmp_path / "a.pdf")
    with pytest.raises(ToolError, match="compress_pdf failed: Ghostscript is not installed"):
        run_file_job(ctx_for(url, tmp_path, "job-nogs"), "compress_pdf")


def test_a_job_chains_on_what_the_previous_job_made(service, tmp_path):  # noqa: F811
    """« convertis ce PDF en images puis mets-les dans un PDF »: the second job works on the first one's results."""
    url, _ = service
    pdf(tmp_path / "scan.pdf", 2)
    ctx = ctx_for(url, tmp_path, "job-chain")
    run_file_job(ctx, "pdf_to_images", {"format": "png", "dpi": 72})
    out = run_file_job(ctx, "images_to_pdf")
    assert "2 pages" in out
    assert ctx.files[-1].startswith("bird_out/runner/") and ctx.files[-1].endswith(".pdf")
