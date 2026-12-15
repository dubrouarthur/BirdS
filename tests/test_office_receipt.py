"""Reopening an edited workbook and presentation for the same committee."""

import io
import zipfile
from types import SimpleNamespace

import openpyxl

from birds.canvas import officemap
from birds.harness import officetools


def _book(cache, value=135000, formula="=1/11"):
    book = openpyxl.Workbook()
    book.active.append(["T2", value, formula])
    stream = io.BytesIO()
    book.save(stream)
    result = io.BytesIO()
    with zipfile.ZipFile(stream) as src, zipfile.ZipFile(result, "w") as out:
        for part in src.namelist():
            data = src.read(part)
            if part == "xl/worksheets/sheet1.xml":
                assert data.count(b"<v></v>") == 1
                data = data.replace(b"<v></v>", f"<v>{cache}</v>".encode())
            out.writestr(part, data)
    return result.getvalue()


def test_recalculation_noise_is_not_a_user_edit():
    a = _book("0.0909090909090909")
    b = _book("0.09090909090909091")
    assert officemap.report(a, b, "trial.xlsx")["same"]
    for different in (_book("0.0909090909091"), _book("0.0909090909090909", 145000),
                      _book("0.0909090909090909", formula="=2/22")):
        assert not officemap.report(a, different, "trial.xlsx")["same"]


def _entry(kind, edits):
    changes = [dict(what="changed", type=t, where=where, before=old, after=new)
               for t, where, old, new in edits]
    return dict(name=f"Atelier.{kind}", file=f"Atelier-v2.{kind}", delivered=True, how="script",
                version=2, report=dict(kind=kind, changes=changes, preserved=[], refused=[],
                                       counts=dict(changed=len(edits), added=0, removed=0)))


def test_multi_edit_summarises_the_actual_input_and_chart_and_keeps_the_evidence(monkeypatch):
    book = _entry("xlsx", [
        ("row", "sheet Total", "=SUM(C5:C8) (= 610000)", "=SUM(C5:C8) (= 620000)"),
        ("sheet", "sheet Ventes", "format C", "format C:D"),
        ("row", "sheet Ventes", "T2 | 135000 | 94500", "T2 | 145000 | 94500"),
        ("row", "sheet Texte", "une phrase", "un détail"),
    ])
    deck = _entry("pptx", [
        ("notes", "slide 2", "135000", "145000"),
        ("text", "slide 2", "-15 000", "-5 000"),
        ("title", "slide 3", "35,5 %", "36,5 %"),
        ("chart", "slide 2", "Ventes · T2 = 135000", "Ventes · T2 = 145000"),
    ])
    ctx = SimpleNamespace(office_reports=[book, deck])
    evidence = []
    monkeypatch.setattr(officetools, "unsupported", lambda agent, body, report, deadline: evidence.append(report))
    result, info = officetools.grounded_answer(None, "promesse", ctx, "fr")
    assert "T2 · 135 000 → 145 000" in result and "Ventes · T2 = 145000" in result
    assert "610 000 → 620 000" in result and "=SUM" not in result and "=SUM" in evidence[0]
    assert "promesse" not in result and info["removed"] == 1
    assert "135,000 → 145,000" in officetools.grounded_answer(None, "", ctx, "en")[0]
    book["report"]["refused"].append("refused edit: protected")
    deck["report"]["preserved"].append(dict(what="charts", kept=False, before=1, after=0))
    result = officetools.grounded_answer(None, "", ctx, "fr")[0]
    assert "Non fait" in result and "protected" in result and "Perdu ou modifié" in result
