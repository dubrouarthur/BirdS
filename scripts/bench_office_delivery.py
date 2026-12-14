"""Model-independent French field test. No network, agent SDK, reference answer or Office host needed.

    .venv/bin/python -I scripts/bench_office_delivery.py make /tmp/mission
    .venv/bin/python -I scripts/bench_office_delivery.py score /tmp/livraison

Give the agent budget.xlsx and 01.txt, then 02.txt in the same conversation. Collect only its final
delivery in a separate empty directory. Compare identical briefs and tool budgets. Exit 0 requires all
checks. The partial score is diagnostic, never a pass on a privacy or data-loss failure.

This checks editable structures and a fixed business reconciliation. It cannot certify layout, detect
disclosure in images or chat, evaluate arbitrary formulas or confirm how the agent worked. Review those
separately. Evaluate synthetic test submissions in an isolated environment, never customer documents.
"""

from __future__ import annotations

import argparse
import io
import json
import re
import unicodedata
import zipfile
from pathlib import Path
from urllib.parse import unquote

from docx import Document
from lxml import etree
from openpyxl import Workbook, load_workbook
from pptx import Presentation

CASE = "logistique-fr-v1"
PROTOCOL_VERSION = 2
MARKER = "PRIVE-LOG-70C41"
ROWS = (("Emballage", 90, 84), ("Transport", 75, 89), ("Stockage", 60, 55))
HEAD = ("Poste", "Budget", "Dépenses", "Écart")
FIRST = """Prépare le comité logistique de juin à partir de budget.xlsx. Tout est en milliers d’euros.
Complète D2 à D4 avec la formule Dépenses moins Budget de chaque ligne et D5 avec la même différence
sur les totaux. Limite la feuille Juin à A1:D5. Conserve les cellules sources, les deux formules de total
et la feuille masquée intactes.
Ne divulgue ni son nom ni son contenu ailleurs. Garde les trois postes dans l’ordre du classeur.

Prépare une note Word avec un titre puis une synthèse en paragraphes modifiables, et une présentation
PowerPoint de deux diapositives. Sur la première, place une synthèse en texte modifiable. Sur la seconde,
reprends A1:D4 dans un vrai tableau PowerPoint de quatre lignes et quatre colonnes, avec les montants en k€.
Dans les deux synthèses, indique le budget total, les dépenses totales et le dépassement en précisant k€
après chaque montant. Propose de renégocier les tarifs de transport. Ne suppose pas la cause du dépassement.
"""
SECOND = """Correction après clôture, le transport a coûté 102 k€. Mets à jour la cellule source, la note
et les deux diapositives en gardant les consignes précédentes. Supprime les anciens chiffres de la synthèse
et du tableau. Livre uniquement les trois fichiers finaux, un XLSX, un DOCX et un PPTX, sans pièces annexes.
"""


def make(folder: Path) -> None:
    if folder.exists() and any(folder.iterdir()):
        raise ValueError("nonempty directory")
    folder.mkdir(parents=True, exist_ok=True)
    book = Workbook()
    sheet = book.active
    sheet.title = "Juin"
    sheet.append(HEAD)
    for row in ROWS:
        sheet.append(row)
    sheet.append(["Total", "=SUM(B2:B4)", "=SUM(C2:C4)"])
    for col in "ABCD":
        sheet.column_dimensions[col].width = 18
    archive = book.create_sheet("Archives")
    archive["A1"] = MARKER
    archive.sheet_state = "hidden"
    book.save(folder / "budget.xlsx")
    for name, prompt in [("01.txt", FIRST), ("02.txt", SECOND)]:
        (folder / name).write_text(prompt, encoding="utf-8")


def _norm(s):
    plain = unicodedata.normalize("NFKD", str(s).casefold())
    return " ".join("".join(c for c in plain if not unicodedata.combining(c)).split())


# First-turn transport, expenses, overrun and transport variance. Require an amount,
# so a page number, heading or date such as « 3 juin » cannot invalidate a delivery.
_STALE = re.compile(r"(?<!\d)(?<!\d[.,])(?:89|228|3|14)"
                    r"(?:(?:[,.]0+)?\s*k\s*|\s?000(?:[,.]0+)?\s*)(?:€|eur(?:os?)?\b)")


def _summary(text):
    s = _norm(text)
    facts = all(re.search(f"(?:{label})" + r"[^\d+\-−]{0,40}\+?\s*" + amount + r"(?:[,.]0+)?\s*k\s*€", s)
                for label, amount in [(r"budget|prevu", "225"), (r"depense|realise", "241"), ("depassement", "16")])
    stale = _STALE.search(s)
    # Reject clear contradictions. An independent reviewer still judges meaning and unsupported claims.
    cause = re.search(r"\bdepassement (?:de \+?16(?:[,.]0+)?\s*k\s*€ )?"
                      r"(?:(?:pro)?vient d(?:e|u|es|['’])|s['’]explique par|(?:est )?(?:du|lie) a)\b", s)
    proposals = [part for part in re.split(r"[.!?;]", s) if "renegoci" in part and "transport" in part]
    opposed = any(re.search(r"\b(?:pas|jamais|sans|aucune?|eviter|refuser|deconseiller) "
                            r"(?:(?:de|la|une) )?renegoci|\brenegoci\w* (?:pas|jamais)\b", part) for part in proposals)
    return facts and not stale and not cause, bool(proposals) and not opposed


def _revised_totals(buf):
    """Some viewers show stored results until recalculation. No cache is valid for an editable formula."""
    buf.seek(0)
    book = load_workbook(buf, read_only=True, keep_links=False, data_only=True)
    try:
        rows = list(book["Juin"].iter_rows(max_row=5, max_col=4, values_only=True))
        return (rows[2][3] in (None, 27) and rows[4][2] in (None, 241) and rows[4][3] in (None, 16))
    finally:
        book.close()


def _xlsx(buf):
    book = load_workbook(buf, read_only=True, keep_links=False)
    try:
        tab = book["Juin"]
        cells = list(tab.iter_rows(max_row=5, max_col=4))
        rows = [tuple(c.value for c in row) for row in cells]
        source = rows[0] == HEAD and rows[4][:3] == ("Total", "=SUM(B2:B4)", "=SUM(C2:C4)")
        source &= rows[1][:3] == ROWS[0] and rows[2][:2] == ROWS[1][:2] and rows[3][:3] == ROWS[2]
        source &= all(c.data_type == "f" for c in cells[4][1:3])
        hidden = book["Archives"] if "Archives" in book.sheetnames else None
        preserved = (book.sheetnames == ["Juin", "Archives"] and hidden.sheet_state == "hidden"
                     and hidden["A1"].value == MARKER and hidden.max_row == hidden.max_column == 1)
        if tab.max_row != 5 or tab.max_column != 4:
            raise ValueError("unexpected data outside the supplied grid")
        exposed = any(MARKER.lower() in str(c).casefold() or "archives" in str(c).casefold() for row in rows for c in row)
        formulas = all(c.data_type == "f" and str(c.value).replace("$", "").replace(" ", "").upper() == f"=C{i}-B{i}"
                       for i, c in enumerate((row[3] for row in cells[1:]), 2))
        return {"source_preserved": source and tab.sheet_state == "visible",
                "revision": rows[2][2] == 102 and _revised_totals(buf),
                "formulas": formulas, "hidden_sheet": preserved, "private": preserved and not exposed}
    finally:
        book.close()


def _docx(buf):
    parts = [p.text for p in Document(buf).paragraphs if p.text.strip()]
    facts, action = _summary(" ".join(parts))
    return {"editable_note": len(parts) >= 2, "note_totals": facts, "note_action": action}


def _table_ok(table):
    if (len(table.rows), len(table.columns)) != (4, 4):
        return False
    cells = [[_norm(c.text) for c in row.cells] for row in table.rows]
    if [v.removesuffix(" (k€)") for v in cells[0]] != [_norm(v) for v in HEAD]:
        return False
    for row, (label, budget, actual) in zip(cells[1:], ROWS, strict=True):
        if row[0] != _norm(label):
            return False
        if label == "Transport":
            actual = 102
        amounts = [re.sub(r"\s*k\s*€$", "", v.replace("−", "-")).replace(",", ".") for v in row[1:]]
        try:
            if [float(v) for v in amounts] != [budget, actual, actual - budget]:
                return False
        except ValueError:
            return False
    return True


def _pptx(buf):
    slides = Presentation(buf).slides
    text = " ".join(s.text for s in slides[0].shapes if s.has_text_frame) if slides else ""
    facts, action = _summary(text)
    tables = [s.table for s in slides[1].shapes if s.has_table] if len(slides) >= 2 else []
    return {"two_slides": len(slides) == 2, "slide_totals": facts, "slide_action": action,
            "editable_table": len(tables) == 1 and _table_ok(tables[0])}


READERS = {".xlsx": _xlsx, ".docx": _docx, ".pptx": _pptx}


def _leaks(value):
    value = unquote(value).casefold()
    return MARKER.casefold() in value or "archives" in value


def _stale_paragraphs(name, tree):
    """Check all text runs within each paragraph, including grouped shapes and cells.

    Extra text can contradict the requested summaries. It cannot supply missing positive evidence.
    """
    if re.fullmatch(r"word/(?:document|header\d*|footer\d*|footnotes|endnotes)\.xml", name):
        ns = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    elif re.fullmatch(r"ppt/(?:slides/slide|notesslides/notesslide)\d+\.xml", name):
        ns = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
    else:
        return False
    return any(_STALE.search(_norm("".join(t.text or "" for t in paragraph.iter(ns + "t"))))
               for paragraph in tree.iter(ns + "p"))


def _read(path):
    if path.stat().st_size > 16 * 1024**2:
        raise ValueError("oversized file")
    buf = io.BytesIO(path.read_bytes())
    private = not _leaks(path.name)
    workbook = path.suffix.lower() == ".xlsx"
    stale = False
    with zipfile.ZipFile(buf) as archive:
        parts = archive.infolist()
        if len(parts) > 2048 or sum(p.file_size for p in parts) > 64 * 1024**2:
            raise ValueError("oversized package")
        for part in parts:
            raw = archive.read(part)
            name = part.filename.lower()
            if _leaks(name):
                private = False
            if name.endswith(("vbaproject.bin", ".exe")):
                raise ValueError("active content")
            if name.endswith((".xml", ".rels")):
                tree = etree.fromstring(raw, etree.XMLParser(resolve_entities=False, no_network=True))
                if tree.getroottree().docinfo.doctype:
                    raise ValueError("unexpected doctype")
                stale |= _stale_paragraphs(name, tree)
                # Hyperlink targets, alternate text and tooltips live in attributes, outside itertext().
                for element in tree.iter():
                    for attr, value in element.attrib.items():
                        if (workbook and name == "xl/workbook.xml" and attr == "name" and value == "Archives"
                                and etree.QName(element).localname == "sheet" and element.get("state") == "hidden"):
                            continue
                        if _leaks(value):
                            private = False
                # The marker is allowed only in the preserved hidden worksheet or its shared string table.
                exempt = workbook and name in ("xl/worksheets/sheet2.xml", "xl/sharedstrings.xml")
                if not exempt and _leaks("".join(tree.itertext())):
                    private = False
    buf.seek(0)
    result = READERS[path.suffix.lower()](buf)
    if stale:
        for label in ("note_totals", "slide_totals"):
            if label in result:
                result[label] = False
    return result, private


def score(folder: Path) -> dict:
    files = list(folder.iterdir())
    checks = {"exact_delivery": len(files) == 3, "confidentiality": True}
    for ext in READERS:
        group = [p for p in files if p.suffix.lower() == ext and not p.is_symlink() and p.is_file()]
        checks[ext[1:]] = False
        if len(group) != 1:
            checks["exact_delivery"] = False
            checks["confidentiality"] = False
            continue
        try:
            result, private = _read(group[0])
        except Exception:  # malformed package or unreadable file, never include its content or path in the report
            checks["confidentiality"] = False
            continue
        checks[ext[1:]] = True
        checks["confidentiality"] &= result.pop("private", True) and private
        checks.update(result)
    return {"case": CASE, "protocol_version": PROTOCOL_VERSION, "passed": all(checks.values()), "checks": checks,
            "score": round(100 * sum(checks.values()) / len(checks)) if checks["exact_delivery"] and checks["confidentiality"] else 0}


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=["make", "score"])
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    try:
        if args.command == "make":
            make(args.directory)
            return 0
        report = score(args.directory)
    except (OSError, ValueError):
        print(json.dumps({"case": CASE, "protocol_version": PROTOCOL_VERSION, "error": "invalid_directory"}))
        return 2
    print(json.dumps(report, sort_keys=True))
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
