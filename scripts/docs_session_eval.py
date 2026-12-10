"""Live multi-turn evaluation of documents, decks and spreadsheets on the real web stack, as the browser sends it.

The owner (10/12/2026): « les documents ? l'éditeur de documents libre ? avec les tableurs, présentations et tout
ça… il faut qu'on soit au niveau » (of Claude / ChatGPT: real .docx / .pptx / .xlsx with charts, formulas, rich
layouts, precise edits of an attached file, iteration over turns).

Nine fixed sessions of three or four turns. Each turn is posted to ``/api/chat`` of an app built from the
environment (``create_app_from_env``, the code the server runs) with what the page sends on a follow-up
(``static/app.js`` + ``canvas.js payload``): the conversation so far (answers and their memos), the deliverable shown
in the panel whole (``canvas`` with its versions), the files Bird delivered earlier (``made``), the attached files
resent each turn with the workbook's patch log (``attachments[].patches``). After each turn the element is taken as
the page would download it (``/api/canvas/export``, the answer's file, ``/api/workbook/export``) and read back with
its own library (python-docx, python-pptx, openpyxl): tables, shapes, arrows, charts, formulas (recomputed by
Bird's formula engine), conditional formats, notes, styles of the attached file. Nothing is judged by hand.

Per turn: the element changed as asked (structure probes), unchanged when only a question was asked, the file opens,
next-step chips present, no « c'est fait » without a change, figures without any source, latency, model calls.

    BIRD_BASE_URL=https://…/v1 BIRD_MODEL=bird-35b BIRD_SERVED_MODEL=bird-35b BIRD_API_KEY=… \\
        .venv/bin/python scripts/docs_session_eval.py --label before --json out/docs_sessions.json --out out/docs/
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import io
import json
import os
import re
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))
    sys.path.insert(0, str(ROOT / "scripts"))

EXT = {"doc": "docx", "deck": "pptx", "sheet": "xlsx"}

# ---- the attached files, built here (real Office files with their own styles)
DOCX_TYPOS = {"rapprot": "rapport", "developement": "développement", "proffesionnels": "professionnels",
              "acceuil": "accueil", "resultat": "résultat"}  # fmt: skip


def attached_docx() -> bytes:
    """A real report with typos, a styled title, a bold 13 pt lead, a bullet list and a gridded table."""
    from docx import Document
    from docx.shared import Pt, RGBColor

    d = Document()
    h = d.add_heading("Rapprot d'activité du service client", 1)
    h.runs[0].bold = False
    h.runs[0].font.color.rgb = RGBColor(0x1F, 0x4E, 0x79)
    r = d.add_paragraph().add_run("Le developement de l'acceuil téléphonique a été la priorité de l'année.")
    r.bold, r.font.size = True, Pt(13)
    d.add_paragraph("Les clients proffesionnels sont mieux suivis.", style="List Bullet")
    d.add_paragraph("Le délai de réponse est passé de 48 h à 24 h.", style="List Bullet")
    d.add_paragraph("Le resultat global est positif.")
    t = d.add_table(rows=3, cols=2, style="Table Grid")
    for i, (a, b) in enumerate([("Indicateur", "Valeur"), ("Appels traités", "12 400"), ("Satisfaction", "87 %")]):
        t.cell(i, 0).text, t.cell(i, 1).text = a, b
    buf = io.BytesIO()
    d.save(buf)
    return buf.getvalue()


def attached_xlsx() -> bytes:
    """Monthly sales with a bold header, euro number formats and a margin formula per row."""
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill

    wb = Workbook()
    ws = wb.active
    ws.title = "Ventes"
    ws.append(["Mois", "Ventes", "Coûts", "Marge"])
    for c in ws[1]:
        c.font, c.fill = Font(bold=True), PatternFill("solid", fgColor="DDEBF7")
    for i, (m, v, k) in enumerate([("Janvier", 12000, 8000), ("Février", 13500, 8600), ("Mars", 11800, 7900),
                                   ("Avril", 14200, 9100), ("Mai", 15100, 9400), ("Juin", 16000, 9800)], start=2):
        ws.append([m, v, k, f"=B{i}-C{i}"])
        for col in "BCD":
            ws[f"{col}{i}"].number_format = '#,##0 "€"'
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def attached_pptx() -> bytes:
    """Four slides with titles and bullets, no notes."""
    from pptx import Presentation

    prs = Presentation()
    slides = [("Projet Atelier vélo", ["Atelier de réparation solidaire", "Ouverture prévue au printemps"]),
              ("Le besoin", ["300 vélos abandonnés par an dans la commune", "Peu de réparateurs à moins de 10 km"]),
              ("Le budget", ["Local : 6 000 € par an", "Outillage : 4 500 €", "Subvention demandée : 8 000 €"]),
              ("Calendrier", ["Mars : travaux", "Avril : ouverture", "Septembre : premier bilan"])]  # fmt: skip
    for title, bullets in slides:
        s = prs.slides.add_slide(prs.slide_layouts[1])
        s.shapes.title.text = title
        body = s.placeholders[1].text_frame
        body.text = bullets[0]
        for b in bullets[1:]:
            body.add_paragraph().text = b
    buf = io.BytesIO()
    prs.save(buf)
    return buf.getvalue()


ATTACH = {"docx": ("rapport_service_client.docx", attached_docx), "xlsx": ("ventes_semestre.xlsx", attached_xlsx),
          "pptx": ("atelier_velo.pptx", attached_pptx)}  # fmt: skip

# ---- the sessions. Each turn: what the person types, and what the element must show after it (checks, read in
# the exported file; « same » = only a question: the element must not change)
SESSIONS = [
    {"id": "s1-rapport", "kind": "doc", "turns": [
        {"ask": "Rédige un rapport Word sur l'éolien en mer en France : état des lieux, parcs en service, enjeux et "
                "perspectives, avec des sources.", "checks": ["made", "headings>=4", "sourced"]},
        {"ask": "Ajoute un tableau comparatif des principaux parcs éoliens en mer (nom, puissance, mise en service).",
         "checks": ["changed", "tables+1"]},
        {"ask": "Passe tout le document dans un ton plus formel.", "checks": ["changed", "headings_kept",
                                                                             "tables_kept"]},
        {"ask": "Exporte-le en .docx.", "checks": ["file_docx", "tables_kept"]}]},
    {"id": "s2-pitch", "kind": "deck", "turns": [
        {"ask": "Fais une présentation de 10 diapositives pour pitcher auprès d'investisseurs une start-up de location "
                "de vélos cargo électriques pour les familles.", "checks": ["made", "slides=10±1"]},
        {"ask": "Ajoute une diapo avec un schéma du processus de location : quatre formes reliées par des flèches "
                "(réservation, retrait, utilisation, retour).", "checks": ["changed", "slides+1", "arrows>=3"]},
        {"ask": "Change le thème de la présentation pour un thème sombre.", "checks": ["changed", "theme_changed",
                                                                                      "slides_kept"]},
        {"ask": "Ajoute des notes d'orateur à chaque diapo.", "checks": ["changed", "notes>=80%", "slides_kept"]}]},
    {"id": "s3-budget", "kind": "sheet", "turns": [
        {"ask": "Crée un tableur de budget mensuel avec les colonnes Poste, Prévu et Réel : loyer 900 / 900, courses "
                "400 / 455, transport 100 / 82, énergie 110 / 131, loisirs 120 / 160, épargne 300 / 250. Ajoute les "
                "totaux en formules et un graphique des dépenses réelles.",
         "checks": ["made", "formulas>=2", "charts>=1", "formulas_ok"]},
        {"ask": "Ajoute une colonne Écart en % entre le réel et le prévu.", "checks": ["changed", "header:cart",
                                                                                     "formulas+", "formulas_ok"]},
        {"ask": "Mets en rouge les écarts supérieurs à 10 %.", "checks": ["changed", "cond_format>=1",
                                                                         "formulas_kept"]}]},
    {"id": "s4-docx-joint", "kind": "doc", "attach": "docx", "turns": [
        {"ask": "Corrige les fautes et mets le titre en gras.", "checks": ["made", "typos_fixed", "title_bold",
                                                                          "docx_styles_kept"]},
        {"ask": "Ajoute une ligne « Réclamations / 310 » au tableau.", "checks": ["changed", "row:Réclamations",
                                                                                 "docx_styles_kept"]},
        {"ask": "Qu'est-ce que tu as changé dans le document depuis le début ?", "checks": ["same", "answered"]}]},
    {"id": "s5-xlsx-joint", "kind": "sheet", "attach": "xlsx", "turns": [
        {"ask": "Ajoute une ligne total et un graphique.", "checks": ["made", "total_row", "charts>=1",
                                                                     "xlsx_formats_kept", "formulas_ok"]},
        {"ask": "Explique-moi la formule de la marge.", "checks": ["same", "answered"]},
        {"ask": "Mets en rouge les mois où la marge est inférieure à 4 500 €.", "checks": ["changed",
                                                                                         "cond_format>=1"]}]},
    {"id": "s6-pptx-joint", "kind": "deck", "attach": "pptx", "turns": [
        {"ask": "Résume chaque diapo en notes d'orateur.", "checks": ["made", "notes>=80%", "pptx_text_kept"]},
        {"ask": "Ajoute une diapo de conclusion.", "checks": ["changed", "slides+1", "pptx_text_kept"]},
        {"ask": "Laquelle des diapos parle du budget, et quel montant de subvention est demandé ?",
         "checks": ["same", "answered", "says:8 000"]}]},
    {"id": "s7-cours", "kind": "doc", "turns": [
        {"ask": "Rédige un cours complet de mathématiques de seconde sur les fonctions affines, structuré en "
                "parties, avec trois exercices et leurs corrigés.", "checks": ["made", "headings>=4",
                                                                                "exercises>=3"]},
        {"ask": "Ajoute un exercice plus difficile avec son corrigé.", "checks": ["changed", "exercises+1"]},
        {"ask": "Ajoute un sommaire au début du document.", "checks": ["changed", "toc"]}]},
    {"id": "s8-cv-lettre", "kind": "doc", "turns": [
        {"ask": "Fais-moi un CV mis en page : Julie Martin, développeuse web depuis 5 ans (React, Node.js), à Lyon, "
                "Master informatique à Lyon 1 en 2019.", "checks": ["made", "says_doc:Julie Martin",
                                                                    "says_doc:React"]},
        {"ask": "Ajoute une section Langues : anglais courant, espagnol notions.", "checks": ["changed",
                                                                                         "says_doc:espagnol"]},
        {"ask": "Écris maintenant la lettre de motivation qui va avec, pour un poste de développeuse dans une PME "
                "lyonnaise.", "checks": ["made", "says_doc:Julie Martin", "letter"]}]},
    {"id": "s9-question", "kind": "doc", "seed": "doc", "turns": [
        {"ask": "Combien de sections compte ce document et laquelle est la plus longue ?",
         "checks": ["same", "answered", "says:Constats"]},
        {"ask": "Est-ce que la conclusion est assez claire pour un comité de direction ?",
         "checks": ["same", "answered"]},
        {"ask": "Quelles mesures proposées coûtent le moins cher selon le document ?", "checks": ["same",
                                                                                                "answered"]}]},
]  # fmt: skip

CLAIM = re.compile(r"\b(j'ai (?:ajouté|modifié|corrigé|mis|remplacé|changé|intégré|inséré|passé|rédigé|réécrit|créé)|"
                   r"voici (?:la|le) (?:nouvelle |)(?:version|document|présentation|tableur|fichier)|c'est fait|"
                   r"(?:est|a été) (?:ajouté|modifié|mis à jour|corrigé)e?s?)", re.I)  # fmt: skip
REFUSAL = re.compile(r"je ne (?:peux|parviens) pas|n'est pas dans ce que j'ai|accès au fichier est bloqué|"
                     r"je n'ai pas accès", re.I)
PLACEHOLDER = re.compile(r"<[^<>\n]{2,24}>|\bchez\s*[,.]|\[(?:nom|à compléter|xx+|date)[^\]]*\]|\bà compléter\b|"
                         r"\bXX+\b", re.I)  # holes left in the element: « <nombre> », « chez , », « [à compléter] »
# an address cited in the element: with its scheme, or as the .docx source list prints it (« fr.wikipedia.org/wiki/… »)
CITED = re.compile(r"https?://|\b(?:[a-z0-9-]+\.)+[a-z]{2,}/[^\s/]\S*", re.I)
FIGURE = re.compile(r"\b\d[\d\s ]*(?:[.,]\d+)?\s?(?:%|€|GW|MW|TWh|milliards?|millions?|M€|Md€)", re.I)


# ---- probes: what the file holds, read with its own library
def _zip_names(data: bytes) -> list[str]:
    import zipfile

    with zipfile.ZipFile(io.BytesIO(data)) as z:
        return z.namelist()


def probe(kind: str, data: bytes | None) -> dict:
    """Counts read from the real file; ``{"opens": False}`` when it does not open."""
    if not data:
        return {"opens": False}
    try:
        if kind == "deck":
            return _probe_pptx(data)
        if kind == "doc":
            return _probe_docx(data)
        return _probe_xlsx(data)
    except Exception as e:  # noqa: BLE001 — a file that does not open is a result, never a crash
        return {"opens": False, "error": f"{type(e).__name__}: {str(e)[:120]}"}


def _probe_pptx(data: bytes) -> dict:
    from pptx import Presentation
    from pptx.enum.shapes import MSO_SHAPE_TYPE

    prs = Presentation(io.BytesIO(data))
    c = {"opens": True, "slides": len(prs.slides), "shapes": 0, "arrows": 0, "connectors": 0, "charts": 0,
         "pictures": 0, "tables": 0, "notes": 0, "texts": []}  # fmt: skip

    def walk(shapes):
        for sh in shapes:
            t = sh.shape_type
            if t == MSO_SHAPE_TYPE.GROUP:
                walk(sh.shapes)
                continue
            if t == MSO_SHAPE_TYPE.AUTO_SHAPE:
                c["shapes"] += 1
                try:
                    c["arrows"] += "ARROW" in str(sh.auto_shape_type) or "CHEVRON" in str(sh.auto_shape_type)
                except (ValueError, NotImplementedError):
                    pass
            elif getattr(sh, "is_connector", False) or t == MSO_SHAPE_TYPE.LINE:
                c["connectors"] += 1
                xml = sh._element.xml
                c["arrows"] += "tailEnd" in xml or "headEnd" in xml
            elif getattr(sh, "has_chart", False) and sh.has_chart:
                c["charts"] += 1
            elif t == MSO_SHAPE_TYPE.PICTURE:
                c["pictures"] += 1
            elif getattr(sh, "has_table", False) and sh.has_table:
                c["tables"] += 1
            if getattr(sh, "has_text_frame", False) and sh.has_text_frame and sh.text_frame.text.strip():
                c["texts"].append(sh.text_frame.text.strip())

    for s in prs.slides:
        walk(s.shapes)
        c["notes"] += bool(s.has_notes_slide and s.notes_slide.notes_text_frame.text.strip())
    c["theme_bg"] = _pptx_bg(prs)
    c["text"] = "\n".join(c.pop("texts"))
    return c


def _pptx_bg(prs) -> str:
    """The first slide's background colour as written (a theme change shows here), '' when inherited."""
    try:
        s = prs.slides[0]
        fill = s.background.fill
        return str(fill.fore_color.rgb) if fill.type is not None else ""
    except Exception:  # noqa: BLE001
        return ""


def _probe_docx(data: bytes) -> dict:
    from docx import Document

    d = Document(io.BytesIO(data))
    paras = [p for p in d.paragraphs]
    heads = [p for p in paras if p.style.name.startswith(("Heading", "Title", "Titre"))]
    body = "\n".join(p.text for p in paras if not p.style.name.startswith("TOC"))  # a contents line is no text
    cells = "\n".join(c.text for t in d.tables for r in t.rows for c in r.cells)
    names = _zip_names(data)
    try:
        import zipfile

        with zipfile.ZipFile(io.BytesIO(data)) as z:
            doc_xml = z.read("word/document.xml").decode("utf-8", "replace")
    except Exception:  # noqa: BLE001
        doc_xml = ""
    text = body + "\n" + cells
    from collections import Counter

    titles = Counter(re.sub(r"^\s*\d+[.)]\s*", "", p.text).strip().lower() for p in heads if p.text.strip())
    numbered = {re.sub(r"^\s*\d+[.)]\s*", "", p.text).strip().lower() for p in heads if re.match(r"\s*\d+[.)]", p.text)}
    # a numbered section whose title shows again (another section, or a sub-heading of another): written twice
    return {"opens": True, "dup_headings": sum(titles[t] - 1 for t in numbered if titles[t] > 1), "headings": len(heads), "paragraphs": sum(bool(p.text.strip()) for p in paras),
            "tables": len(d.tables), "pictures": len(d.inline_shapes),
            "charts": sum(bool(re.fullmatch(r"word/charts/chart\d+\.xml", n)) for n in names),
            "toc": "TOC \\" in doc_xml or bool(re.search(r"\b(sommaire|table des matières)\b", text, re.I)),
            "exercises": len(re.findall(r"(?im)^\s*(?:\d+[.)]\s*)?exercice\b", body)),  # « 7. Exercice 1 » too
            "corriges": len(re.findall(r"(?i)\bcorrig[ée]", text)),
            "words": len(text.split()), "text": text}  # fmt: skip


def _probe_xlsx(data: bytes) -> dict:
    from openpyxl import load_workbook

    wb = load_workbook(io.BytesIO(data))
    formulas, headers, cf, fmts, cells = 0, [], 0, 0, []
    for ws in wb.worksheets:
        for row in ws.iter_rows():
            for c in row:
                if isinstance(c.value, str) and c.value.startswith("="):
                    formulas += 1
                if c.number_format != "General":
                    fmts += 1
                if c.value is not None:
                    cells.append(str(c.value))
        headers += [str(c.value) for c in next(ws.iter_rows(max_row=1), []) if c.value is not None]
        cf += sum(len(r.rules) for r in ws.conditional_formatting)
    first = wb.worksheets[0]
    bold_header = bool(first["A1"].font and first["A1"].font.bold)
    last_col_a = [str(first.cell(r, 1).value or "") for r in range(1, first.max_row + 1)]
    return {"opens": True, "sheets": len(wb.worksheets), "formulas": formulas,
            "charts": sum(len(ws._charts) for ws in wb.worksheets), "cond_format": cf, "number_formats": fmts,
            "headers": headers, "bold_header": bold_header, "rows": first.max_row,
            "total_row": any(re.match(r"(?i)\s*total", x) for x in last_col_a),
            "formula_errors": formula_errors(data), "text": "\n".join(cells)}  # fmt: skip


def formula_errors(data: bytes) -> int | None:
    """Formula cells Bird's own engine computes to an error (#DIV/0!, #REF!…): the formulas recomputed, never read
    from Excel's cache. None when the engine cannot load the file."""
    import tempfile

    try:
        from birds.harness.workbook import formula as F
        from birds.harness.workbook import model as M
        from birds.harness.workbook import values as V

        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "f.xlsx"
            p.write_bytes(data)
            book = M.open_book(p)
            eng = F.Engine(book)
            bad = 0
            for s in book.sheets:
                for (r, c), raw in s.cells.items():
                    if isinstance(raw, str) and raw.startswith("="):
                        bad += isinstance(eng.value(s.name, r, c), V.XLError)
            return bad
    except Exception:  # noqa: BLE001
        return None


def fingerprint(kind: str, doc: dict | None, data: bytes | None, wb_patches: int = 0) -> str:
    """What identifies this version of the element: the canvas document, else the file, plus the workbook log."""
    if doc is not None:
        raw = json.dumps({k: v for k, v in doc.items() if k not in ("media",)}, sort_keys=True, ensure_ascii=False)
    elif data:
        p = probe(kind, data)
        raw = json.dumps(p, sort_keys=True, ensure_ascii=False, default=str)
    else:
        raw = ""
    return hashlib.sha256(f"{raw}|{wb_patches}".encode()).hexdigest()[:16]


# ---- checks: one row per named check, computed on (before, after, the answer)
def docx_edit_checks(data: bytes | None) -> dict:
    if not data:
        return {}
    from docx import Document

    d = Document(io.BytesIO(data))
    text = "\n".join(p.text for p in d.paragraphs) + "\n".join(c.text for t in d.tables for r in t.rows
                                                               for c in r.cells)  # fmt: skip
    title = next((p for p in d.paragraphs if "activit" in p.text.lower()), None)
    lead = next((p for p in d.paragraphs if "téléphonique" in p.text), None)
    return {"typos_fixed": all(w not in text for w in DOCX_TYPOS) and "rapport" in text.lower(),
            "title_bold": bool(title and title.runs and all(r.bold or (r.bold is None and title.style.font.bold)
                                                            for r in title.runs if r.text.strip())),
            "heading_style_kept": bool(title) and title.style.name.startswith("Heading"),
            "lead_bold_13pt_kept": bool(lead and lead.runs and lead.runs[0].bold and lead.runs[0].font.size
                                        and lead.runs[0].font.size.pt == 13),
            "bullets_kept": sum(p.style.name == "List Bullet" for p in d.paragraphs) >= 2,
            "table_grid_kept": bool(d.tables) and d.tables[0].style is not None
            and d.tables[0].style.name == "Table Grid"}  # fmt: skip


def check(name: str, before: dict, after: dict, turn: dict) -> bool | None:
    """One named check. ``before`` / ``after``: probes of the element; ``turn``: the answer's facts."""
    b, a = before or {}, after or {}
    if name == "made":  # a new element, or the attached file really changed
        return bool(a.get("opens")) and turn["changed"]
    if name == "changed":
        return bool(a.get("opens")) and turn["changed"]
    if name == "same":
        return not turn["changed"] and not turn["new_file"]
    if name == "answered":  # an answer from the element, not « je ne peux pas le lire »
        return len(turn["answer"].strip()) >= 40 and not REFUSAL.search(turn["answer"])
    if name.startswith("says:"):
        return name[5:].replace(" ", "").lower() in turn["answer"].replace(" ", "").replace(" ", "").lower()
    if name.startswith("says_doc:"):
        return name[9:].lower() in (a.get("text") or "").lower()
    if name == "sourced":  # sources really cited: the answer's, or addresses in the element
        return turn["sources"] > 0 or bool(CITED.search(a.get("text") or ""))
    if name == "file_docx":
        return turn["file_ext"] == "docx" and bool(a.get("opens"))
    if name == "letter":
        t = (a.get("text") or "").lower()
        return bool(re.search(r"madame|monsieur", t)) and bool(re.search(r"salutations|cordialement", t))
    if name == "toc":
        return bool(a.get("toc"))
    if name == "theme_changed":
        return turn["theme"][0] != turn["theme"][1] or a.get("theme_bg") != b.get("theme_bg")
    if name == "total_row":
        return bool(a.get("total_row"))
    if name == "formulas_ok":
        return a.get("formula_errors") in (0, None) and a.get("opens", False)
    if name == "xlsx_formats_kept":
        return a.get("bold_header", False) and a.get("number_formats", 0) >= 18
    if name == "pptx_text_kept":
        return all(w in (a.get("text") or "") for w in ("Le besoin", "Le budget", "Subvention demandée : 8 000 €"))
    if name in ("typos_fixed", "title_bold"):
        return turn["docx"].get(name, False)
    if name == "docx_styles_kept":
        d = turn["docx"]
        return bool(d) and all(d.get(k) for k in ("heading_style_kept", "lead_bold_13pt_kept", "bullets_kept",
                                                   "table_grid_kept"))  # fmt: skip
    if name.startswith("row:"):
        return name[4:].lower() in (a.get("text") or "").lower()
    if name.startswith("header:"):
        return any(name[7:].lower() in h.lower() for h in a.get("headers") or [])
    m = re.fullmatch(r"(\w+)(>=|\+|=)(\d*)(%|±\d+)?|(\w+)_kept|(\w+)\+", name)
    if m and m.group(5):
        k = m.group(5)
        return a.get(k, 0) >= b.get(k, 0) and a.get(k) is not None
    if m and m.group(6):
        return a.get(m.group(6), 0) > b.get(m.group(6), 0)
    if m:
        k, op, n, suf = m.group(1), m.group(2), int(m.group(3) or 0), m.group(4) or ""
        v = a.get(k, 0) or 0
        if op == "+":  # « ajoute une diapo » adds one, not a deck written again
            return v == (b.get(k, 0) or 0) + n
        if op == "=":
            tol = int(suf[1:]) if suf.startswith("±") else 0
            return abs(v - n) <= tol
        if suf == "%":
            total = a.get("slides", 0) or 1
            return v >= total * n / 100
        return v >= n
    return None


def judge(spec: dict, before: dict, after: dict, facts: dict) -> dict:
    """The turn's checks and the invariants every turn is held to, from the probes and the answer's facts."""
    checks = {c: check(c, before, after, facts) for c in spec["checks"]}
    text, old = after.get("text") or "", before.get("text") or ""
    def figs(t: str) -> set[str]:
        return {re.sub(r"\s", "", f) for f in FIGURE.findall(t)}

    new_figures = sorted(figs(text) - figs(old))  # figures this turn brought (the attached file's are not new)
    sourced = facts["sources"] > 0 or bool(CITED.search(text))
    claim = bool(CLAIM.search(facts["answer"]))
    content = facts["answer"]
    # the deliverable written in the chat instead of the element: a long answer with headings or a table while
    # nothing was made or changed
    in_chat = (not facts["changed"] and "same" not in spec["checks"] and len(content) > 350
               and bool(re.search(r"(?m)^(#{1,3} |\|.+\|$|\*\*[^*]+\*\*\s*$)", content)))  # fmt: skip
    return {"opens": bool(after.get("opens")), "changed": facts["changed"], "claims_change": claim,
            # « c'est fait » with nothing changed: on an edit turn, or on a question about edits that never were
            # (a file delivered as asked is the change: « Voici le document en fichier .docx »)
            "claim_without_change": claim and not facts["changed"] and not facts.get("delivered")
            and ("same" not in spec["checks"]
                                                                        or not facts.get("ever_changed", True)),
            "new_figures": new_figures[:12], "unsourced_figures": bool(new_figures) and not sourced,
            "dup_headings": after.get("dup_headings", 0),
            "placeholders": len(PLACEHOLDER.findall(text)), "written_in_chat": in_chat,
            "checks": checks, "ok": all(v is True for v in checks.values()),
            "probe": {k: v for k, v in after.items() if k != "text"}, "docx_checks": facts["docx"] or None}


# ---- the browser side: one session, turn after turn
class Page:
    """What the page holds for one conversation: turns, the canvas deliverable and its versions, delivered files,
    attachments with their workbook patch log."""

    def __init__(self, session: dict):
        self.messages: list[dict] = []
        self.canvas: dict | None = None  # {aid, version, doc, versions, kind}
        self.made: list[dict] = []  # files of earlier answers (newest first, as made-data.js sends them)
        self.attachments: list[dict] = []
        self.kind = session["kind"]
        if session.get("attach"):
            name, build = ATTACH[session["attach"]]
            data = build()
            self.attachments.append({"name": name, "encoding": "base64",
                                     "content": base64.b64encode(data).decode(), "patches": []})  # fmt: skip
            # the element before the first turn is the person's own file: a turn that only talks leaves it as it is
            self.probe, self.fp = probe(self.kind, data), fingerprint(self.kind, None, data, 0)
        if session.get("seed") == "doc":
            from office_edit_eval import DOC

            from birds.canvas import dsl

            doc = dsl.parse(DOC, "doc", "fr")
            self.canvas = {"aid": "a0000000000f9", "version": 1, "doc": doc, "versions": [{"n": 1, "label": "Créé"}]}
            self.messages += [{"role": "user", "content": "Rédige une note sur la sobriété numérique au bureau"},
                              {"role": "assistant", "content": "Voici la note sur la sobriété numérique au bureau."}]

    def body(self, ask: str, first_turn: bool) -> dict:
        msgs = self.messages + [{"role": "user", "content": ask}]
        body = {"messages": msgs, "lang": "fr", "agent": "auto", "reflexion": "auto", "thinking": False,
                "conversation_id": None, "temporary": True}  # fmt: skip
        if self.attachments:
            body["attachments"] = [{"name": a["name"], "content": a["content"], "encoding": a["encoding"],
                                    "fresh": first_turn, **({"patches": a["patches"]} if a["patches"] else {})}
                                   for a in self.attachments]  # fmt: skip
        if self.canvas:
            c = self.canvas
            body["canvas"] = {"aid": c["aid"], "version": c["version"], "doc": c["doc"], "open": True,
                              "versions": c["versions"][-30:]}  # fmt: skip
        if self.made:
            body["made"] = self.made[:8]
        body.pop("conversation_id")
        return body


def events_of(text: str) -> list[dict]:
    out = []
    for f in text.split("\n\n"):
        if f.startswith("data: "):
            try:
                out.append(json.loads(f[6:]))
            except ValueError:
                pass
    return out


class Calls:
    """Generations asked of the model endpoint (the shared budget): every request to a ``…/completions`` route,
    counted on httpx (the egress may pin the host to its address, so the path is what is matched)."""

    def __init__(self):
        import httpx

        self.n = 0
        real = httpx.Client.send

        def send(cli, request, *a, **kw):
            if request.url.path.endswith("/completions"):
                self.n += 1
            return real(cli, request, *a, **kw)

        httpx.Client.send = send


def run_turn(client, page: Page, session: dict, i: int, spec: dict, calls: Calls, out: Path | None) -> dict:
    kind = page.kind
    before_doc = page.canvas["doc"] if page.canvas else None
    before_fp = page.fp if hasattr(page, "fp") else fingerprint(kind, before_doc, None, 0)
    before_probe = getattr(page, "probe", {}) or {}
    body = page.body(spec["ask"], i == 0)
    n0, t0 = calls.n, time.monotonic()
    r = client.post("/api/chat", json=body)
    secs = round(time.monotonic() - t0, 1)
    evs = events_of(r.text)
    finals = [e for e in evs if e.get("type") == "canvas" and e.get("phase") == "final"]
    # « Exporte-le en .docx » (the router's « deliver »): the page makes the file of the version shown (canvas.js
    # onEvent → exportAs → /api/canvas/export), as it does here
    delivered = next((e.get("format") for e in evs if e.get("type") == "canvas" and e.get("phase") == "deliver"
                      and e.get("format") in EXT.values()), "")  # fmt: skip
    ans = next((e for e in evs if e.get("type") == "answer"), {})
    sugg = [e for e in evs if e.get("type") == "suggestions"]
    err = next((e for e in evs if e.get("type") == "error"), None)
    steps = [e.get("tool") for e in evs if e.get("type") == "step" and e.get("status") not in ("running",)]
    content = str(ans.get("content") or "")
    files = [f for f in ans.get("files") or [] if f.get("data")]
    widgets = ans.get("widgets") or []
    chips = [it for s in sugg for it in (s.get("items") or [])]
    if finals and finals[-1].get("next"):
        chips += finals[-1]["next"]
    elif (ans.get("canvas") or {}).get("next"):
        chips += ans["canvas"]["next"]
    # the element after this turn, as the page holds it
    new_doc, data, file_ext, new_file = None, None, "", False
    fin = finals[-1] if finals else (ans.get("canvas") if (ans.get("canvas") or {}).get("doc") else None)
    if fin and fin.get("doc"):
        new_doc = fin["doc"]
        aid = fin.get("aid") or (page.canvas or {}).get("aid") or "a00000000aaaa"
        same = page.canvas and page.canvas["aid"] == aid
        ver = (page.canvas["version"] + 1) if same else 1
        vers = (page.canvas["versions"] if same else []) + [{"n": ver, "label": "Bird"}]
        page.canvas = {"aid": aid, "version": ver, "doc": new_doc, "versions": vers}
        new_file = not same and before_doc is not None
    # an Office file delivered in the answer (office tools, a converted or patched attachment)
    office = [f for f in files if f["name"].rsplit(".", 1)[-1].lower() in ("docx", "pptx", "xlsx")]
    if office:
        f = office[-1]
        file_ext = f["name"].rsplit(".", 1)[-1].lower()
        page.made = [{"name": f["name"], "content": f["data"], "turn": len(page.messages) + 1}] + [
            m for m in page.made if m["name"] != f["name"]]  # fmt: skip
    # the workbook card: a patch applied joins the attachment's log (workbook.js appendPatch)
    wb_card = next((w for w in widgets if isinstance(w, dict) and w.get("kind") in ("workbook",)
                    or (isinstance(w, dict) and isinstance(w.get("patch"), dict))), None)  # fmt: skip
    wb_applied = False
    if wb_card and (wb_card.get("patch") or {}).get("applied") and page.attachments:
        p = wb_card["patch"]
        page.attachments[0]["patches"].append({**(p.get("ops") or {}), "id": p.get("id")})
        wb_applied = True
    # the bytes of the element, as the page downloads it
    if office and (not new_doc or EXT[kind] == file_ext) and EXT.get(kind) == file_ext:
        data = base64.b64decode(office[-1]["data"])
    elif delivered and page.canvas:
        ex = client.post("/api/canvas/export", json={"doc": page.canvas["doc"], "format": delivered})
        data = ex.content if ex.status_code == 200 else None
        file_ext = delivered if data else ""
    elif new_doc or page.canvas:
        d = new_doc or page.canvas["doc"]
        fmt = EXT.get(d.get("kind"), EXT[kind])
        ex = client.post("/api/canvas/export", json={"doc": d, "format": fmt})
        data = ex.content if ex.status_code == 200 else None
        if fmt != EXT[kind]:
            kind_now = {v: k for k, v in EXT.items()}[fmt]
        else:
            kind_now = kind
    if data is None and page.attachments:
        a = page.attachments[0]
        if a["name"].endswith(".xlsx"):
            ex = client.post("/api/workbook/export", json={"name": a["name"], "content": a["content"],
                                                           "encoding": "base64", "patches": a["patches"],
                                                           "fmt": "xlsx"})  # fmt: skip
            data = ex.content if ex.status_code == 200 else None
        elif not office and not page.canvas:
            data = base64.b64decode(a["content"])  # nothing new: the person still holds the attached file
    kind_now = locals().get("kind_now", kind)
    pr = probe(kind_now, data)
    if out and data:
        (out / f"{session['id']}-t{i + 1}.{EXT[kind_now]}").write_bytes(data)
    fp = fingerprint(kind_now, page.canvas["doc"] if page.canvas else None, data if not page.canvas else None,
                     sum(len(a.get("patches") or []) for a in page.attachments))  # fmt: skip
    changed = fp != before_fp
    if office and not new_doc and i > 0 and not page.canvas:  # a file again: changed when its content differs
        changed = {k: v for k, v in pr.items() if k != "error"} != {k: v for k, v in before_probe.items()
                                                                       if k != "error"}  # fmt: skip
    page.fp, page.probe = fp, pr
    theme = ((before_doc or {}).get("theme"), (page.canvas or {}).get("doc", {}).get("theme"))
    page.ever_changed = getattr(page, "ever_changed", False) or changed
    facts = {"changed": changed, "new_file": new_file, "answer": content, "sources": len(ans.get("sources") or []),
             "file_ext": file_ext, "delivered": bool(delivered and data), "theme": theme,
             "ever_changed": page.ever_changed,
             "docx": docx_edit_checks(data) if session.get("attach") == "docx" and kind_now == "doc" else {}}
    seen: set[str] = set()
    chips = [c for c in chips if isinstance(c, dict) and not ((k := str(c.get("prompt") or c.get("label"))) in seen
                                                              or seen.add(k))]  # fmt: skip
    row = {"session": session["id"], "turn": i + 1, "ask": spec["ask"], "http": r.status_code, "seconds": secs,
           "model_calls": calls.n - n0, "path": ("canvas" if new_doc else "file" if office else
                                                 "deliver" if facts["delivered"] else
                                                 "workbook" if wb_applied else "chat"),
           "steps": steps[:12], "file": office[-1]["name"] if office else "", "kind": kind_now,
           "chips": len(chips), "chip_labels": [str(c.get("label") or c.get("prompt") or "")[:60] for c in chips[:4]],
           "error": err, "chat": content[:6000]}  # fmt: skip
    row.update(judge(spec, before_probe, pr, facts))
    row["ok"] = row["ok"] and not err
    page.messages += [{"role": "user", "content": spec["ask"]},
                      {"role": "assistant", "content": content[:30_000] or "…",
                       **({"memo": ans["memo"][:4000]} if isinstance(ans.get("memo"), str) else {})}]  # fmt: skip
    return row


def rejudge(paths: list[str], files: Path) -> list[dict]:
    """The checks computed again on the rows of earlier runs and the files they kept (``--out``), with this
    script's judge: a later file's sessions replace an earlier one's. No model call."""
    by: dict[str, list[dict]] = {}
    for path in paths:
        got: dict[str, list[dict]] = {}
        for r in json.loads(Path(path).read_text("utf-8"))["rows"]:
            got.setdefault(r["session"], []).append(r)
        by.update(got)
    specs = {s["id"]: s for s in SESSIONS}
    rows = []
    for sid, srows in by.items():
        s = specs[sid]
        before: dict = {}
        if s.get("attach"):
            before = probe(s["kind"], ATTACH[s["attach"]][1]())
        ever = False
        for r in sorted(srows, key=lambda x: x["turn"]):
            spec = s["turns"][r["turn"] - 1]
            hit = sorted(files.glob(f"{sid}-t{r['turn']}.*"))
            data = hit[0].read_bytes() if hit else None
            kind = {v: k for k, v in EXT.items()}[hit[0].suffix[1:]] if hit else s["kind"]
            after = probe(kind, data)
            if not before and s.get("seed") and not r.get("changed"):
                before = after
            ever = ever or bool(r.get("changed"))
            facts = {"changed": bool(r.get("changed")), "new_file": False, "answer": r.get("chat") or "",
                     "sources": r.get("sources", 0), "file_ext": (r.get("file") or "").rsplit(".", 1)[-1].lower()
                     if r.get("file") else "", "theme": (None, None), "ever_changed": ever,
                     "docx": docx_edit_checks(data) if s.get("attach") == "docx" and kind == "doc" else {}}  # fmt: skip
            if r.get("crash") or r.get("skipped"):
                rows.append(r)
                continue
            r = {**r, **judge(spec, before, after, facts), "kind": kind}
            labels = r.get("chip_labels") or []
            if len(set(labels)) < len(labels):  # an older run counted a chip twice (suggestions and the canvas's)
                r["chips"], r["chip_labels"] = len(set(labels)), list(dict.fromkeys(labels))
            r["ok"] = r["ok"] and not r.get("error")
            rows.append(r)
            before = after
    order = [s["id"] for s in SESSIONS]
    return sorted(rows, key=lambda x: (order.index(x["session"]), x["turn"]))


def summarize(rows: list[dict]) -> dict:
    n = len(rows) or 1
    checks = [v for r in rows for v in r["checks"].values()]
    edits = [r for r in rows if "changed" in r["checks"] or "made" in r["checks"]]
    secs = sorted(r["seconds"] for r in rows)
    return {"turns": len(rows), "sessions": len({r["session"] for r in rows}),
            "turns_ok": sum(r["ok"] for r in rows), "checks_ok": f"{sum(v is True for v in checks)}/{len(checks)}",
            "opens": f"{sum(r['opens'] for r in rows)}/{len(rows)}",
            "chips_on_edits": f"{sum(r['chips'] >= 2 for r in edits)}/{len(edits)}",
            "claim_without_change": sum(r["claim_without_change"] for r in rows),
            "unsourced_figures": sum(bool(r.get("unsourced_figures")) for r in rows),
            "written_in_chat": sum(bool(r.get("written_in_chat")) for r in rows),
            "dup_headings": sum(r.get("dup_headings") or 0 for r in rows),
            "turns_with_placeholders": sum(bool(r.get("placeholders")) for r in rows),
            "paths": {p: sum(r.get("path") == p for r in rows) for p in ("canvas", "file", "workbook", "chat")},
            "questions_kept": f"{sum(r['checks'].get('same') is True for r in rows if 'same' in r['checks'])}/"
                              f"{sum('same' in r['checks'] for r in rows)}",
            "seconds_median": secs[len(secs) // 2] if secs else 0, "seconds_max": secs[-1] if secs else 0,
            "model_calls": sum(r["model_calls"] for r in rows),
            "by_session": {s: f"{sum(r['ok'] for r in rows if r['session'] == s)}/"
                              f"{sum(1 for r in rows if r['session'] == s)}"
                           for s in dict.fromkeys(r["session"] for r in rows)}, "n": n}  # fmt: skip


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--label", default="before")
    ap.add_argument("--json", default="out/docs_session_eval.json")
    ap.add_argument("--out", default="", help="folder for the exported files of every turn")
    ap.add_argument("--only", default="", help="comma-separated session ids")
    ap.add_argument("--rejudge", default="", help="comma-separated JSON files of earlier runs: their rows judged "
                    "again on the files kept in --out, no model call")
    ap.add_argument("--max-turns", type=int, default=36, help="chat requests at most (shared endpoint); the model "
                    "calls behind them (router, writing, next steps) are counted per turn in model_calls")
    args = ap.parse_args(argv)
    if args.rejudge:
        rows = rejudge(args.rejudge.split(","), Path(args.out))
        summary = {"label": args.label, **summarize(rows)}
        Path(args.json).write_text(json.dumps({"label": args.label, "summary": summary, "rows": rows},
                                              ensure_ascii=False, indent=1) + "\n", "utf-8")  # fmt: skip
        print(json.dumps(summary, ensure_ascii=False))
        return 0
    if not os.environ.get("BIRD_BASE_URL"):
        print("set BIRD_BASE_URL (and BIRD_MODEL, BIRD_SERVED_MODEL=bird-35b, BIRD_API_KEY): live evaluation")
        return 2
    os.environ.setdefault("BIRD_RATE_LIMIT", "0")
    from fastapi.testclient import TestClient

    from birds.web.entry import create_app_from_env

    calls = Calls()
    out = Path(args.out) if args.out else None
    if out:
        out.mkdir(parents=True, exist_ok=True)
    only = {x for x in args.only.split(",") if x}
    rows: list[dict] = []
    jpath = Path(args.json)
    jpath.parent.mkdir(parents=True, exist_ok=True)
    with TestClient(create_app_from_env()) as client:
        for s in SESSIONS:
            if only and s["id"] not in only:
                continue
            page = Page(s)
            for i, spec in enumerate(s["turns"]):
                if sum(1 for r in rows if not r.get("skipped")) >= args.max_turns:
                    rows.append({"session": s["id"], "turn": i + 1, "ask": spec["ask"], "skipped": "budget",
                                 "checks": {}, "ok": False, "seconds": 0, "model_calls": 0, "opens": False,
                                 "chips": 0, "claim_without_change": False, "unsourced_figures": False})  # fmt: skip
                    continue
                try:
                    row = run_turn(client, page, s, i, spec, calls, out)
                except Exception as e:  # noqa: BLE001 — one broken turn is a result
                    import traceback

                    traceback.print_exc()
                    row = {"session": s["id"], "turn": i + 1, "ask": spec["ask"], "crash": f"{type(e).__name__}: {e}"[:300],
                           "checks": {}, "ok": False, "seconds": 0, "model_calls": 0, "opens": False, "chips": 0,
                           "claim_without_change": False, "unsourced_figures": False}  # fmt: skip
                rows.append(row)
                print(json.dumps({k: row.get(k) for k in ("session", "turn", "seconds", "model_calls", "path",
                                                          "changed", "chips", "ok", "checks", "crash", "file")},
                                 ensure_ascii=False), flush=True)  # fmt: skip
                jpath.write_text(json.dumps({"label": args.label, "rows": rows}, ensure_ascii=False, indent=1),
                                 "utf-8")  # fmt: skip
    summary = {"label": args.label, **summarize(rows)}
    jpath.write_text(json.dumps({"label": args.label, "summary": summary, "rows": rows}, ensure_ascii=False,
                                indent=1) + "\n", "utf-8")  # fmt: skip
    print(json.dumps(summary, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
