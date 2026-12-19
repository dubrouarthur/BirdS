"""Offline smoke tests for the same executable installed on the Workshop."""
import json
import shutil
import subprocess
import wave
from pathlib import Path

import pytest

CLI = Path(__file__).resolve().parents[1] / "deploy/atelier/toolbox/bird-convert"


def invoke(folder, src, dst, *, expect=True, wrapper=None):
    command = [str(CLI)] if not wrapper else ["/usr/bin/python3", "-I", "-c", wrapper, str(CLI)]
    result = subprocess.run([*command, src, dst], cwd=folder, capture_output=True, timeout=90 if wrapper else 30, check=False)
    assert not result.stderr and result.stdout.startswith(b"BIRD-CONVERT ")
    info = json.loads(result.stdout.split(b" ", 1)[1])
    assert info["ok"] is expect, info
    assert (result.returncode == 0) is expect
    assert not list(folder.glob(".bird-convert-*"))
    return info


@pytest.mark.skipif(not shutil.which("pandoc"), reason="no pandoc")
def test_markdown_and_atomic_replacement(tmp_path):
    (tmp_path / "rapport.md").write_text("# Rapport\n\nUn *texte* en français.\n")
    (tmp_path / "vue.html").write_text("old")
    info = invoke(tmp_path, "rapport.md", "vue.html")
    assert info["tool"] == "pandoc" and info["ms"] >= 0
    assert "<em>texte</em> en français." in (tmp_path / "vue.html").read_text()


@pytest.mark.parametrize("src", ["missing.md", "../report.md", "/tmp/file.md", "link.md", "no.xyz"])
def test_failed_conversion_keeps_previous_file(tmp_path, src):
    (tmp_path / "report.md").write_text("# Test")
    (tmp_path / "no.xyz").write_text("# Test")
    (tmp_path / "link.md").symlink_to("report.md")
    (tmp_path / "out.html").write_text("previous")
    invoke(tmp_path, src, "out.html", expect=False)
    assert (tmp_path / "out.html").read_text() == "previous"


def test_rejects_output_links_and_bad_media(tmp_path):
    (tmp_path / "test.png").write_text("not a PNG")
    (tmp_path / "original.webp").write_text("previous")
    (tmp_path / "link.webp").symlink_to("original.webp")
    invoke(tmp_path, "test.png", "link.webp", expect=False)
    invoke(tmp_path, "test.png", "original.webp", expect=False)
    assert (tmp_path / "original.webp").read_text() == "previous"


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="no ffmpeg")
def test_audio(tmp_path):
    with wave.open(str(tmp_path / "sound.wav"), "wb") as stream:
        stream.setparams((1, 2, 16000, 0, "NONE", "NONE"))
        stream.writeframes(bytes(3200))
    assert invoke(tmp_path, "sound.wav", "sound.mp3")["tool"] == "ffmpeg"


@pytest.mark.skipif(not (shutil.which("convert") or shutil.which("magick")), reason="no ImageMagick")
def test_picture(tmp_path):
    from PIL import Image

    Image.new("RGB", (4, 3), "red").save(tmp_path / "picture.png")
    assert invoke(tmp_path, "picture.png", "picture.webp")["tool"] == "imagemagick"
    with Image.open(tmp_path / "picture.webp") as image:
        assert image.size == (4, 3)


def test_office(tmp_path):
    office = shutil.which("libreoffice") or shutil.which("soffice")
    if not office:
        pytest.skip("no LibreOffice")
    # Local CI may install LibreOffice outside the Workshop's fixed system path.
    wrapper = ("import sys,runpy; f=runpy.run_path(sys.argv[1])['main']; "
               f"f.__globals__['PATH']={str(Path(office).parent)!r}+':/usr/bin:/bin'; "
               "import json; print('BIRD-CONVERT '+json.dumps(f(sys.argv[2:])))")
    from openpyxl import Workbook

    book = Workbook()
    book.active["A1"] = "Example"
    book.save(tmp_path / "data.xlsx")
    invoke(tmp_path, "data.xlsx", "data.csv", wrapper=wrapper)
    assert "Example" in (tmp_path / "data.csv").read_text()
    if shutil.which("pandoc"):
        (tmp_path / "report.md").write_text("# Rapport\n\nBonjour")
        invoke(tmp_path, "report.md", "report.pdf", wrapper=wrapper)
        assert (tmp_path / "report.pdf").read_bytes().startswith(b"%PDF-")

        (tmp_path / "page.html").write_text("<h1>Bonjour</h1>")
        invoke(tmp_path, "page.html", "page.pdf", wrapper=wrapper)
    from docx import Document

    doc = Document()
    doc.add_paragraph("Bienvenue")
    doc.save(tmp_path / "letter.docx")
    invoke(tmp_path, "letter.docx", "letter.pdf", wrapper=wrapper)
    if shutil.which("pdftotext"):
        invoke(tmp_path, "letter.pdf", "letter.txt")
        assert "Bienvenue" in (tmp_path / "letter.txt").read_text()


@pytest.mark.skipif(not shutil.which("pandoc"), reason="no pandoc")
def test_timeout_keeps_previous_result(tmp_path):
    (tmp_path / "test.md").write_text("# Bonjour")
    (tmp_path / "out.html").write_text("previous")
    script = """import sys, runpy
module = runpy.run_path(sys.argv[1])
module['main'].__globals__['TIMEOUT'] = 0
try:
    module['main'](['test.md', 'out.html'])
except module['Refused'] as exc:
    assert 'timed out' in str(exc)
else:
    raise AssertionError('timeout ignored')
"""
    subprocess.run(["/usr/bin/python3", "-I", "-c", script, str(CLI)], cwd=tmp_path, timeout=10, check=True)
    assert (tmp_path / "out.html").read_text() == "previous"
    assert not list(tmp_path.glob(".bird-convert-*"))
