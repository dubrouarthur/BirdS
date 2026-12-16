"""The person's own Office file stays readable next to the versions Bird made from it (audit MT-2, 16/12/2026).

Real-model runs: « traduis en anglais », « traduis-le en espagnol » (delivered as -v2), then « relis le document que
j'ai joint »: the Spanish copy was served under the French file's name. The browser now sends the original again
(made-data.js withOriginals); here the model is told how to reach it, and the bare name still means the newest."""

import io

from docx import Document

from birds.harness import officetools
from birds.harness.config import Config, Context
from birds.harness.tools import files
from birds.harness.tools.actions import MADE_DIR


def _docx(text):
    body = io.BytesIO()
    doc = Document()
    doc.add_paragraph(text)
    doc.save(body)
    return body.getvalue()


def _conversation(tmp_path):
    original = tmp_path / "pieces-jointes" / "rapport_ventes.docx"
    spanish = tmp_path / MADE_DIR / "0003" / "rapport_ventes-v2.docx"
    english = tmp_path / MADE_DIR / "0001" / "rapport_ventes-EN.docx"
    for path, text in ((original, "Rapport trimestriel"), (spanish, "Informe trimestral"), (english, "Quarterly")):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(_docx(text))
    ctx = Context(config=Config(workspace=tmp_path, audit_file=None), http=None, request="relis le document joint")
    ctx.agent_first = True
    return ctx, original, spanish


def test_the_original_is_named_to_the_model_and_read_under_its_version(tmp_path):
    ctx, original, spanish = _conversation(tmp_path)
    for lang, said in (("fr", "le fichier d'origine"), ("en", "the original file")):
        line = officetools.context_line(ctx, lang)
        assert "rapport_ventes.docx (version 2, 2 versions" in line and said in line
        assert "rapport_ventes-v1.docx" in line
        assert "rapport_ventes-EN.docx" in line and "rapport_ventes-EN-v1.docx" not in line  # a single version: bare

    newest = files.read_file({"path": "rapport_ventes.docx"}, ctx)
    assert newest.startswith("rapport_ventes-v2.docx — version 2, the newest (2 version(s) kept)")
    assert 'path="rapport_ventes-v1.docx"' in newest.split("\n")[0] and "Informe trimestral" in newest

    first = files.read_file({"path": "rapport_ventes-v1.docx"}, ctx)
    assert first.startswith("rapport_ventes.docx — version 1 of 2 (the newest is rapport_ventes-v2.docx)")
    assert "Rapport trimestriel" in first and "Informe" not in first and "-v1.docx" not in first.split("\n")[0]


def test_without_the_original_nothing_points_to_a_file_that_is_not_there(tmp_path):
    ctx, original, spanish = _conversation(tmp_path)
    original.unlink()
    assert "-v1" not in officetools.context_line(ctx, "fr")
    assert "-v1" not in files.read_file({"path": "rapport_ventes.docx"}, ctx).split("\n")[0]
