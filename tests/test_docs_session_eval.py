"""The multi-turn documents evaluation (scripts/docs_session_eval.py): its fixed sessions, its probes on real Office
files and its checks, without a model."""

from __future__ import annotations

import io
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import docs_session_eval as E  # noqa: E402


def test_sessions_are_fixed_and_cover_the_owner_asks():
    assert len(E.SESSIONS) >= 9
    assert all(3 <= len(s["turns"]) <= 4 for s in E.SESSIONS)
    assert {s["kind"] for s in E.SESSIONS} == {"doc", "deck", "sheet"}
    assert {s.get("attach") for s in E.SESSIONS} >= {"docx", "xlsx", "pptx"}
    # a question about the document must leave it as it is
    assert any(all("same" in t["checks"] for t in s["turns"]) for s in E.SESSIONS)
    for s in E.SESSIONS:
        for t in s["turns"]:
            for c in t["checks"]:
                assert E.check(c, {"opens": True}, {"opens": True}, _facts()) is not None, c


def _facts(**kw):
    return {"changed": False, "new_file": False, "answer": "", "sources": 0, "file_ext": "", "theme": (None, None),
            "docx": {}, **kw}  # fmt: skip


def test_attached_files_open_and_are_read_back():
    d = E.probe("doc", E.attached_docx())
    assert d["opens"] and d["tables"] == 1 and d["headings"] == 1
    x = E.probe("sheet", E.attached_xlsx())
    assert x["opens"] and x["formulas"] == 6 and x["bold_header"] and x["formula_errors"] == 0
    p = E.probe("deck", E.attached_pptx())
    assert p["opens"] and p["slides"] == 4 and p["notes"] == 0
    assert E.probe("doc", b"not a file")["opens"] is False


def test_docx_checks_see_typos_and_styles():
    c = E.docx_edit_checks(E.attached_docx())
    assert c["typos_fixed"] is False and c["title_bold"] is False
    assert c["heading_style_kept"] and c["lead_bold_13pt_kept"] and c["bullets_kept"] and c["table_grid_kept"]
    from docx import Document

    d = Document(io.BytesIO(E.attached_docx()))
    for p in d.paragraphs:
        for r in p.runs:
            for bad, good in E.DOCX_TYPOS.items():
                r.text = r.text.replace(bad, good).replace(bad.capitalize(), good.capitalize())
    d.paragraphs[0].runs[0].bold = True
    buf = io.BytesIO()
    d.save(buf)
    c = E.docx_edit_checks(buf.getvalue())
    assert c["typos_fixed"] and c["title_bold"] and c["lead_bold_13pt_kept"]


def test_formula_errors_are_recomputed():
    from openpyxl import Workbook

    wb = Workbook()
    wb.active.append([1, 0, "=A1/B1", "=A1+1"])
    buf = io.BytesIO()
    wb.save(buf)
    assert E.formula_errors(buf.getvalue()) == 1


def test_checks_on_counts_and_questions():
    before, after = {"opens": True, "tables": 1, "slides": 10, "notes": 0}, {"opens": True, "tables": 2,
                                                                          "slides": 10, "notes": 9}  # fmt: skip
    assert E.check("tables+1", before, after, _facts())
    assert E.check("tables_kept", after, before, _facts()) is False
    assert E.check("notes>=80%", before, after, _facts())
    assert E.check("slides=10±1", before, after, _facts())
    assert E.check("same", before, before, _facts())
    assert not E.check("same", before, after, _facts(changed=True))
    assert E.check("says:8 000", {}, {}, _facts(answer="La subvention demandée est de 8 000 €."))
    assert E.CLAIM.search("J'ai ajouté le tableau.") and not E.CLAIM.search("Le document compte 5 sections.")
