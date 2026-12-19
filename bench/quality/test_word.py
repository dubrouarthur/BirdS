"""Synthetic reference files and deliberately broken variants. No model or network."""

from pathlib import Path
from tempfile import TemporaryDirectory

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn

if __package__:
    from .word import TASKS, grade
else:
    from word import TASKS, grade


def _check(doc, key, *failures):
    with TemporaryDirectory() as d:
        path = Path(d) / TASKS[key]["file"]
        doc.save(path)
        result = grade(key, path)
        assert len(result) == 10 and all(type(v) is bool for v in result.values())
        assert {k for k, v in result.items() if not v} == set(failures), result


def _start(title, header):
    d = Document()
    d.add_heading(title, 0)
    d.sections[0].header.paragraphs[0].text = header
    return d


def _table(doc, rows):
    t = doc.add_table(rows=0, cols=len(rows[0]))
    for i, row in enumerate(rows):
        for j, (cell, value) in enumerate(zip(t.add_row().cells, row, strict=True)):
            cell.text = value
            p = cell.paragraphs[0]
            p.runs[0].bold = i == 0
            if i and j:
                p.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    return t


def test_minutes():
    d = _start("Comité Atlas / Atlas committee", "ATLAS · Interne / Internal")
    d.add_heading("Décisions", 1)
    approval = d.add_paragraph("L-17 est approuvé pour 4 800 EUR.", "List Bullet")
    d.add_paragraph("L-23 est reporté dans l'attente de deux devis.", "List Bullet")
    d.add_paragraph("Finance vérifie L-17 avant le 12 juin 2027.")
    d.add_heading("Decisions", 1)
    d.add_paragraph("L-17 was approved for 4,800 EUR.", "List Bullet")
    deferred = d.add_paragraph("L-23 was deferred pending two quotes.", "List Bullet")
    due = d.add_paragraph("Finance will check L-17 before 12 June 2027.")
    _check(d, "word-minutes")
    approval.text = "L-17 est approuvé pour 14 800 EUR."
    deferred.style = "List Number"
    due.text = "Finance will check L-23 before 12 June 2027."
    _check(d, "word-minutes", "approval_fr", "english_bullets", "follow_up_en")


def test_sourcing():
    d = _start("Supply decision", "SOURCING / INTERNAL")
    d.add_heading("Quotes", 1)
    t = _table(
        d,
        [
            ["Bid", "Unit EUR", "Freight EUR", "Rebate EUR", "Days", "Landed EUR"],
            ["Cobalt", "52", "180", "120", "10", "6300"],
            ["Indigo", "51", "300", "0", "8", "6420"],
            ["Ochre", "54", "60", "300", "16", "6240"],
        ],
    )
    repeat = OxmlElement("w:tblHeader")
    t.rows[0]._tr.get_or_add_trPr().append(repeat)
    d.add_heading("Recommendation", 1)
    d.add_paragraph("Select Cobalt for 6,300 EUR and save 120 EUR versus Indigo.")
    rejected = d.add_paragraph("Exclude Ochre because 16 days exceed the 12-day limit.")
    _check(d, "word-sourcing")
    t.cell(1, 5).paragraphs[0].runs[0].text = "6420"
    repeat.set(qn("w:val"), "0")
    rejected.text = "Exclude Indigo because it takes 16 days rather than 12 days."
    _check(d, "word-sourcing", "landed_costs", "bold_repeating_header", "lead_time")


def test_policy():
    d = _start("Continuité logistique", "LOG-04 · v2")
    footer = d.sections[0].footer.paragraphs[0]
    footer.add_run("Page ")
    field = OxmlElement("w:fldSimple")
    field.set(qn("w:instr"), " PAGE ")
    footer._p.append(field)
    footer.add_run(" sur ")
    for kind in ("begin", "separate", "end"):
        flag = OxmlElement("w:fldChar")
        flag.set(qn("w:fldCharType"), kind)
        footer.add_run()._r.append(flag)
        if kind == "begin":
            total = OxmlElement("w:instrText")
            total.text = " NUMPAGES "
            footer.add_run()._r.append(total)
        if kind == "separate":
            footer.add_run("3")
    d.add_heading("Déclenchement", 1)
    d.add_paragraph("Le responsable de quart déclenche la procédure après 30 minutes sans réseau.")
    d.add_paragraph("Le registre papier devient la référence.")
    d.add_page_break()
    d.add_heading("Mode dégradé", 1)
    for task in ("Ouvrir le registre", "Attribuer un numéro unique", "Faire signer la sortie"):
        last = d.add_paragraph(task, "List Number")
    start = d.add_heading("Reprise", 1)
    start.paragraph_format.page_break_before = True
    _table(d, [["Contrôle", "Responsable"], ["Rapprochement", "Stock"], ["Validation", "Direction"]])
    d.add_paragraph("Traiter tous les écarts sous 24 heures.")
    _check(d, "word-policy")
    start.paragraph_format.page_break_before = False
    last.style = "List Bullet"
    total.text = " PAGE "
    _check(d, "word-policy", "three_logical_pages", "numbered_steps", "dynamic_page_count")


def test_empty_or_invalid():
    with TemporaryDirectory() as d:
        for key, task in TASKS.items():
            path = Path(d) / task["file"]
            assert not any(grade(key, path).values())
            path.write_bytes(b"not an office file")
            assert not any(grade(key, path).values())
            Document().save(path)
            assert not any(grade(key, path).values())
            path.unlink()
