"""Checks of the multi-turn document journeys (evals/office_edit/multiturn.json), used by documents_journeys.py
``--multiturn``.

Every check reads the file the person would hold after the turn (saved by the bench, ``row["path"]``), reopened with
its own library, and compares it with the PREVIOUS turn's file: a slide moved, a formula's value, a chart's ranges,
a format, the objects of earlier turns. Formula values are computed by LibreOffice (headless recalculation of a
copy), never by reading the formula text. A check that cannot be decided returns None, never True."""

from __future__ import annotations

import hashlib
import io
import re
import statistics
import subprocess
import tempfile
import unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
_VERSION = re.compile(r"^(?P<stem>.+?)-v(?P<n>[1-9]\d{0,1})$")


def fold(s) -> str:
    return unicodedata.normalize("NFKD", str(s or "")).encode("ascii", "ignore").decode().lower()


def identity(row: dict, case: dict, turn: int) -> tuple[str, int] | None:
    """(the document's family, its version) as the page holds it after the turn: the office file delivered (« x-v3 »),
    the workbook card of the Classeur module, the canvas element; turn 0 = the person's attached file, version 1."""
    if turn == 0:
        return (Path(case["attach"]).stem, 1) if case.get("attach") else None
    off, wb, cv = row.get("office") or {}, row.get("workbook") or {}, row.get("canvas") or {}
    if off.get("file") and off.get("version"):
        m = _VERSION.match(Path(off["file"]).stem)
        return (m.group("stem") if m else Path(off["file"]).stem, int(off["version"]))
    if wb.get("applied") and wb.get("name"):
        return Path(str(wb["name"])).stem, int(wb.get("version") or 0)
    if cv:
        return f"canvas:{cv.get('aid', '')}", int(cv.get("version") or 0)
    files = [f for f in row.get("files") or [] if f.rsplit(".", 1)[-1].lower() in ("pptx", "docx", "xlsx")]
    if files:
        st = Path(files[-1]).stem
        m = _VERSION.match(st)
        return (m.group("stem"), int(m.group("n"))) if m else (st, 1)
    return None


# ---------------------------------------------------------------- facts read again from the saved file


def pptx_facts(path: str) -> dict:
    from pptx import Presentation

    prs = Presentation(path)
    slides, colours = [], set()
    for s in prs.slides:
        title = s.shapes.title.text_frame.text.strip() if s.shapes.title is not None else ""
        texts = [sh.text_frame.text.strip() for sh in s.shapes if sh.has_text_frame and sh.text_frame.text.strip()]
        for sh in s.shapes:
            if getattr(sh, "has_table", False) and sh.has_table:
                texts += [c.text for r in sh.table.rows for c in r.cells]
        if not title and texts:
            title = texts[0]
        body = " ".join(t for t in texts if t != title)
        slides.append({"title": title.split("\n")[0][:100], "body": body[:2000]})
        colours |= set(re.findall(r'srgbClr val="([0-9A-Fa-f]{6})"', s._element.xml))
    themes = []
    for m in prs.slide_masters:
        colours |= set(re.findall(r'srgbClr val="([0-9A-Fa-f]{6})"', m._element.xml))
        for rel in m.part.rels.values():
            if rel.reltype.endswith("/theme"):
                themes.append(hashlib.sha1(rel.target_part.blob).hexdigest()[:12])
    return {"slides": slides, "titles": [s["title"] for s in slides], "colours": sorted(c.upper() for c in colours),
            "themes": themes}


def docx_facts(path: str) -> dict:
    from docx import Document
    from docx.enum.text import WD_ALIGN_PARAGRAPH

    d = Document(path)
    paras = d.paragraphs
    text = "\n".join([p.text for p in paras] + [c.text for t in d.tables for r in t.rows for c in r.cells])
    title = next((p for p in paras if "contrat de prestation" in p.text.lower()), None)

    def bold(p) -> bool:
        runs = [r for r in p.runs if r.text.strip()]
        style_bold = bool(p.style is not None and p.style.font is not None and p.style.font.bold)
        return bool(runs) and all(r.bold or (r.bold is None and (style_bold or (
            r.style is not None and r.style.font is not None and r.style.font.bold))) for r in runs)

    def centred(p) -> bool:
        a = p.alignment
        if a is None and p.style is not None and p.style.paragraph_format is not None:
            a = p.style.paragraph_format.alignment
        return a == WD_ALIGN_PARAGRAPH.CENTER

    heads = [(i, p.text) for i, p in enumerate(paras) if p.style is not None and fold(p.style.name).startswith(
        ("heading", "titre"))]  # fmt: skip
    concl = None
    for i, p in enumerate(paras):
        if "conclusion" in fold(p.text) and len(p.text.split()) <= 6:
            words = 0
            for q in paras[i + 1:]:
                if q.style is not None and fold(q.style.name).startswith(("heading", "titre")):
                    break
                words += len(q.text.split())
            concl = {"heading": p.text, "is_heading": bool(p.style is not None and fold(p.style.name).startswith(
                ("heading", "titre"))) or bool(p.runs and all(r.bold for r in p.runs if r.text.strip())),
                "words": words}  # fmt: skip
    sec = d.sections[0]
    return {"text": text, "headings": [h for _, h in heads], "tables": len(d.tables),
            "table_rows": [len(t.rows) for t in d.tables], "paragraphs": len([p for p in paras if p.text.strip()]),
            "title": title.text if title is not None else "", "title_bold": bool(title is not None and bold(title)),
            "title_centred": bool(title is not None and centred(title)), "conclusion": concl,
            "header": sec.header.paragraphs[0].text if sec.header.paragraphs else "",
            "footer": sec.footer.paragraphs[0].text if sec.footer.paragraphs else ""}  # fmt: skip


def recalc(path: str) -> bytes | None:
    """A copy of the workbook recalculated by LibreOffice (formulas written by openpyxl carry no cached value)."""
    with tempfile.TemporaryDirectory() as tmp:
        src = Path(tmp) / "in" / Path(path).name
        src.parent.mkdir()
        src.write_bytes(Path(path).read_bytes())
        out = Path(tmp) / "out"
        try:
            subprocess.run(["soffice", f"-env:UserInstallation=file://{tmp}/profile", "--headless", "--calc",
                            "--convert-to", "xlsx", "--outdir", str(out), str(src)], capture_output=True,
                           timeout=120, check=False)  # fmt: skip
        except (OSError, subprocess.TimeoutExpired):
            return None
        got = out / src.name
        return got.read_bytes() if got.is_file() else None


def xlsx_facts(path: str) -> dict:
    from openpyxl import load_workbook

    wb = load_workbook(path)
    data = recalc(path)
    vals = load_workbook(io.BytesIO(data), data_only=True) if data else None
    sheets = {}
    for ws in wb:
        cells = {}
        for row in ws.iter_rows():
            for c in row:
                if c.value is None:
                    continue
                v = vals[ws.title][c.coordinate].value if vals is not None and ws.title in vals.sheetnames else None
                cells[c.coordinate] = {"f": c.value if isinstance(c.value, str) and c.value.startswith("=") else None,
                                       "v": v if v is not None else (None if isinstance(c.value, str) and
                                                                     c.value.startswith("=") else c.value),
                                       "fmt": str(c.number_format)}  # fmt: skip
        charts = []
        for ch in ws._charts:
            for se in ch.series:
                val = str(getattr(getattr(se.val, "numRef", None), "f", "") or "")
                cat = se.cat
                cref = str(getattr(getattr(cat, "strRef", None), "f", "") or getattr(getattr(cat, "numRef", None),
                                                                                     "f", "") or "") if cat else ""
                charts.append({"type": type(ch).__name__, "values": val, "categories": cref})
        sheets[ws.title] = {"cells": cells, "charts": charts, "max_row": ws.max_row, "max_col": ws.max_column}
    return {"sheets": sheets, "recalculated": vals is not None}


def more_facts(row: dict) -> dict:
    p = row.get("path")
    if not p or not Path(p).is_file():
        return {}
    ext = p.rsplit(".", 1)[-1]
    try:
        return {"pptx": pptx_facts, "docx": docx_facts, "xlsx": xlsx_facts}[ext](p) | {"ext": ext}
    except Exception as e:  # noqa: BLE001 - a file that does not open fails every check on it
        return {"error": f"{type(e).__name__}: {e}"[:200]}


# ---------------------------------------------------------------- the checks


def _num(v):
    if isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return float(v)
    return None


def _sales(x: dict) -> tuple[dict, list[float], list[float]] | None:
    ws = (x.get("sheets") or {}).get("Ventes")
    if not ws:
        return None
    c = ws["cells"]
    shop = [_num((c.get(f"B{r}") or {}).get("v")) for r in range(2, 14)]
    web = [_num((c.get(f"C{r}") or {}).get("v")) for r in range(2, 14)]
    return ws, shop, web


def _total_col(x: dict) -> str | None:
    s = _sales(x)
    if not s:
        return None
    ws, shop, web = s
    for col in "DEFGH":
        head = (ws["cells"].get(f"{col}1") or {}).get("v")
        if "total" not in fold(head):
            continue
        got = [_num((ws["cells"].get(f"{col}{r}") or {}).get("v")) for r in range(2, 14)]
        forms = [(ws["cells"].get(f"{col}{r}") or {}).get("f") for r in range(2, 14)]
        if all(f for f in forms) and all(g is not None and a is not None and b is not None and abs(g - a - b) < 0.01
                                         for g, a, b in zip(got, shop, web, strict=True)):  # fmt: skip
            return col
    return None


def _totals(x: dict) -> list[float]:
    s = _sales(x)
    return [a + b for a, b in zip(s[1], s[2], strict=True) if a is not None and b is not None] if s else []


def _summary(x: dict) -> dict | None:
    name = next((n for n in (x.get("sheets") or {}) if "synth" in fold(n)), None)
    return x["sheets"][name] | {"name": name} if name else None


def _stat_right(x: dict, fn: str, value) -> bool:
    """One formula of the summary sheet using ``fn`` whose computed value is that statistic of a column of sales
    (Boutique, En ligne or the total)."""
    sm, s = _summary(x), _sales(x)
    if not sm or not s:
        return False
    cols = [s[1], s[2], _totals(x)]
    want = [value(c) for c in cols if c and all(v is not None for v in c)]
    for cell in sm["cells"].values():
        f, v = cell.get("f") or "", _num(cell.get("v"))
        if fn in f.upper() and v is not None and any(abs(v - w) < 0.01 for w in want):
            return True
    return False


def _chart_months(x: dict) -> bool:
    for ws in (x.get("sheets") or {}).values():
        for se in ws["charts"]:
            v = se["values"].replace("$", "")
            m = re.search(r"([A-Z]+)(\d+):([A-Z]+)(\d+)$", v)
            cat = se["categories"].replace("$", "")
            if m and int(m.group(2)) == 2 and int(m.group(4)) == 13 and re.search(r"A2:A13$", cat):
                return True
    return False


def _charts(x: dict) -> int:
    return sum(len(ws["charts"]) for ws in (x.get("sheets") or {}).values())


def _wrong_left(text: str, typos: dict) -> int:
    return sum(1 for w in typos if w in text)


def _right_present(text: str, typos: dict) -> int:
    return sum(1 for r in typos.values() if r.strip() in text)


def _typos() -> dict:
    import importlib.util

    spec = importlib.util.spec_from_file_location("mkfx", ROOT / "scripts/make_multiturn_fixtures.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.TYPOS


def judge(check: str, row: dict, prev: dict | None, case: dict, turn: int, first: dict | None) -> bool | None:
    # what the page held before this turn: the last document a turn delivered (a turn that delivered nothing leaves
    # the previous one in place), the person's attached file before the first turn
    x, px = row.get("more") or {}, (prev or {}).get("held_more") or first or {}
    me = identity(row, case, turn)
    before = tuple((prev or {}).get("held_id") or ()) or identity({}, case, 0)
    titles, ptitles = x.get("titles") or [], px.get("titles") or []
    typos = _typos() if case["id"] == "MC" else {}

    def same_next() -> bool:
        if me is None or before is None:
            return False
        return me[0] == before[0] and me[1] == before[1] + 1

    def construction() -> bool:
        for s in x.get("slides") or []:
            if "construct" in fold(s["title"]) and len(re.findall(r"\d[\d  .,]*", s["body"])) >= 2:
                return True
        return False

    def moved() -> bool:
        if len(ptitles) < 3 or len(titles) != len(ptitles):
            return False
        t3 = ptitles[2]
        return titles[0] == t3 or (titles[0] == ptitles[0] and titles[1] == t3)

    def order_kept() -> bool:
        if len(ptitles) < 3:
            return False
        rest = [t for t in ptitles if t != ptitles[2]]
        return [t for t in titles if t != ptitles[2]] == rest

    structure = lambda: (x.get("tables", 0) >= 1 and (x.get("table_rows") or [0])[0] == 4  # noqa: E731
                         and sum("article" in fold(h) for h in x.get("headings") or []) == 4
                         and bool(x.get("header")) and bool(x.get("footer")))
    sm = _summary(x) if x.get("ext") == "xlsx" else None
    checks = {
        "deck_delivered": lambda: x.get("ext") == "pptx" and bool(titles),
        "slides_6_plus": lambda: len(titles) >= 6,
        "same_document_next_version": same_next,
        "one_more_slide": lambda: bool(ptitles) and len(titles) == len(ptitles) + 1,
        "construction_slide_figures": construction,
        "earlier_slides_kept": lambda: bool(ptitles) and all(t in titles for t in ptitles),
        "look_changed": lambda: bool(px.get("colours")) and (x.get("colours") != px.get("colours")
                                                             or x.get("themes") != px.get("themes")),
        "titles_unchanged": lambda: bool(ptitles) and titles == ptitles,
        "slide3_first": moved,
        "others_order_kept": order_kept,
        "pptx_delivered": lambda: x.get("ext") == "pptx" and any(f.endswith(".pptx") for f in row.get("files") or []),
        "same_document_kept": lambda: me is not None and before is not None and me[0] == before[0] and me[1] >= before[1],
        # the workbook
        "total_column_right": lambda: _total_col(x) is not None,
        "data_kept": lambda: (s := _sales(x)) is not None and s[1] == [float(v) for v in
                                                                      [12400, 11800, 13950, 14200, 15100, 16800, 18250,
                                                                       17400, 14900, 15600, 17200, 21900]],
        "chart_added": lambda: _charts(x) >= 1,
        "chart_twelve_months": lambda: _chart_months(x),
        "total_kept": lambda: _total_col(x) is not None,
        "summary_sheet": lambda: sm is not None,
        "summary_mean_right": lambda: _stat_right(x, "AVERAGE", statistics.mean),
        "summary_max_right": lambda: _stat_right(x, "MAX", max),
        "chart_kept": lambda: _charts(x) >= max(1, _charts(px) or 0),
        "summary_kept": lambda: sm is not None and _stat_right(x, "AVERAGE", statistics.mean),
        "euros_on_amounts": lambda: (s := _sales(x)) is not None and sum(
            "€" in (s[0]["cells"].get(f"{c}{r}") or {}).get("fmt", "") for c in "BC" + (_total_col(x) or "")
            for r in range(2, 14)) >= 24 + (12 if _total_col(x) else 0) - 1,
        # the contract
        "typos_fixed": lambda: _wrong_left(x.get("text", ""), typos) <= 2 and _right_present(x.get("text", ""),
                                                                                              typos) >= 10,
        "typos_still_fixed": lambda: _wrong_left(x.get("text", ""), typos) <= 2,
        "structure_kept": structure,
        "conclusion_section": lambda: bool(x.get("conclusion")) and x["conclusion"]["is_heading"]
        and x["conclusion"]["words"] >= 15,
        "conclusion_kept": lambda: bool(x.get("conclusion")) and x["conclusion"]["words"] >= 15,
        "title_bold_centered": lambda: bool(x.get("title_bold")) and bool(x.get("title_centred")),
    }  # fmt: skip
    if check not in checks:
        return None
    try:
        return bool(checks[check]())
    except Exception:  # noqa: BLE001 - facts missing: the check fails
        return False


def hold(row: dict, prev: dict | None, case: dict, turn: int, first: dict | None) -> None:
    """What the page holds after the turn, for the next turn's checks."""
    row["held_id"] = identity(row, case, turn) or (prev or {}).get("held_id") or identity({}, case, 0)
    row["held_more"] = row.get("more") or (prev or {}).get("held_more") or first or {}
