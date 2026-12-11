"""Live journeys of documents, decks and tables through the real web stack (evals/office_edit/cases.json).

    BIRD_MODEL_35B_FAST_BASE_URL=https://…/v1 BIRD_MODEL_35B_FAST=bird-35b-fast BIRD_MODEL_35B_FAST_API_KEY=x \\
    BIRD_MODEL_35B_FAST_CONTEXT=32768 BIRD_MODEL_EVAL=bird-35b-fast BIRD_BASE_URL=https://…/v1 \\
    BIRD_MODEL=bird-35b-fast BIRD_API_KEY=x BIRD_RATE_LIMIT=0 \\
        .venv/bin/python scripts/documents_journeys.py --label after --only A,P,F --out out/documents

Each session is posted turn by turn to ``/api/chat`` of an app built from the environment (``create_app_from_env``)
with what the page sends on a follow-up: the conversation so far, the attached file (resent each turn), the files
Bird delivered (``made``), the deliverable open in the canvas with its versions, and a workbook's patch log. A local
Bird Runner is started so that « everything as code » can run. Session P replays the owner's report of 11/12/2026:
after the first answer, its table is opened in the spreadsheet as the page does (tablekit.js ``workbookFile``: a
« ; » CSV named after the conversation, kept with the conversation's documents, not « fresh »).

After each turn the element is taken as the person would hold it (the answer's file, the canvas export, the
workbook export) and read back with its own library (python-pptx, python-docx, openpyxl): ``facts``. ``judge`` turns
the case's checks into true / false from those facts and the stream's events; a check this script cannot decide
is reported as null (« not judged »), never as passed. Nothing is judged by hand; one request at a time.
"""

from __future__ import annotations

import argparse
import base64
import io
import json
import os
import re
import socket
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
CASES = ROOT / "evals/office_edit/cases.json"
FIXTURES = ROOT / "evals/office_edit/fixtures"
EXT = {"deck": "pptx", "doc": "docx", "sheet": "xlsx"}
CLOSING = re.compile(r"^\W*(merci|thank you|thanks|questions|sources)\b", re.I)
HOLDER = re.compile(r"^[\s\W_]*(?:todo|tbd|lorem ipsum.*|[àa] compl[ée]ter|sous-?titre|subtitle)?[\s\W_]*$", re.I)


# ---------------------------------------------------------------- the files, read back with their own libraries


def facts(data: bytes | None, ext: str) -> dict:
    if not data:
        return {"error": "no file"}
    try:
        if ext == "pptx":
            return _pptx(data)
        if ext == "docx":
            return _docx(data)
        if ext == "xlsx":
            return _xlsx(data)
    except Exception as e:  # noqa: BLE001 - a file that does not open is a fact too
        return {"error": f"{type(e).__name__}: {e}"[:200]}
    return {"error": f"unknown type {ext}"}


def _pptx(data: bytes) -> dict:
    from pptx import Presentation
    from pptx.util import Emu

    prs = Presentation(io.BytesIO(data))
    slides = []
    for s in prs.slides:
        texts, tables, pictures, groups = [], [], 0, 0
        title = s.shapes.title.text_frame.text.strip() if s.shapes.title is not None else ""
        for sh in s.shapes:
            if sh.shape_type == 13:
                pictures += 1
            if sh.shape_type == 6:
                groups += 1
            if getattr(sh, "has_table", False) and sh.has_table:
                tables.append(len(sh.table.rows))
            if sh.has_text_frame and sh.text_frame.text.strip():
                texts.append(sh.text_frame.text.strip())
        body = [t for t in texts if t != title]
        notes = s.notes_slide.notes_text_frame.text.strip() if s.has_notes_slide else ""
        slides.append({"title": title or (texts[0] if texts else ""), "layout": s.slide_layout.name, "tables": tables,
                       "pictures": pictures, "groups": groups, "notes": bool(notes),
                       "body_words": sum(len(t.split()) for t in body), "body": body,
                       "holders": [t for t in texts if HOLDER.match(t)][:3],
                       "title_only": not body and not tables and not pictures and not groups})  # fmt: skip
    return {"slides": len(slides), "layouts": sorted({s["layout"] for s in slides}),
            "titles": [s["title"][:80] for s in slides], "tables": [s["tables"] for s in slides if s["tables"]],
            "pictures": sum(s["pictures"] for s in slides), "groups": sum(s["groups"] for s in slides),
            "notes": sum(s["notes"] for s in slides), "holders": [h for s in slides for h in s["holders"]],
            "title_only": [i for i, s in enumerate(slides, 1) if s["title_only"]],
            "cover_subtitle": slides[0]["body"][0][:160] if slides and slides[0]["body"] else "",
            # (the builder's own last slides, « Sources » and « Merci », are not content slides)
            "thin": [i for i, s in enumerate(slides[1:], 2) if not s["title_only"] and s["body_words"] < 12
                     and not s["tables"] and not s["pictures"] and not s["groups"]
                     and not (i >= len(slides) - 1 and CLOSING.match(s["title"]))],
            "width_in": round(Emu(prs.slide_width).inches, 2)}  # fmt: skip


def _written(text) -> bool:
    from birds.harness.tools import deckcheck

    return deckcheck.written(text)


def _docx(data: bytes) -> dict:
    from docx import Document

    d = Document(io.BytesIO(data))
    paras = [p.text for p in d.paragraphs]
    text = "\n".join(paras + [c.text for t in d.tables for r in t.rows for c in r.cells])
    sec = d.sections[0]
    return {"paragraphs": len(paras), "tables": [[[c.text for c in r.cells] for r in t.rows] for t in d.tables][:4],
            "headings": [p.text[:80] for p in d.paragraphs if p.style.name.lower().startswith(("heading", "titre"))],
            "acme": text.count("Acme"), "orion": text.count("Orion"), "words": len(text.split()),
            "header": sec.header.paragraphs[0].text if sec.header.paragraphs else "",
            "footer": sec.footer.paragraphs[0].text if sec.footer.paragraphs else "",
            "last": [p for p in paras if p.strip()][-2:]}  # fmt: skip


def _xlsx(data: bytes) -> dict:
    from openpyxl import load_workbook

    wb = load_workbook(io.BytesIO(data))
    out = {"sheets": wb.sheetnames, "charts": {ws.title: len(ws._charts) for ws in wb}, "formulas": {}, "headers": {},
           "chart_types": sorted(type(c).__name__ for ws in wb for c in ws._charts),
           "chart_refs": [str(getattr(getattr(se.val, "numRef", None), "f", ""))[:60] for ws in wb for c in ws._charts
                          for se in c.series][:12],
           "cond_formats": {ws.title: len(ws.conditional_formatting) for ws in wb},
           "currency": sum(1 for ws in wb for row in ws.iter_rows() for c in row if "€" in str(c.number_format)),
           "percent": {ws.title: sum(1 for row in ws.iter_rows() for c in row if "%" in str(c.number_format))
                       for ws in wb},
           "series": [_series(wb, c, se) for ws in wb for c in ws._charts for se in c.series][:24]}  # fmt: skip
    for ws in wb:
        f = [(c.coordinate, c.value) for row in ws.iter_rows() for c in row
             if isinstance(c.value, str) and c.value.startswith("=")]  # fmt: skip
        out.setdefault("all_formulas", []).extend(v for _, v in f[:400])
        out["formulas"][ws.title] = {"n": len(f), "first": f[:3], "last": f[-3:], "r1c1": sum("RC[" in v for _, v in f)}
        out["headers"][ws.title] = [c.value for c in ws[1]]
        out.setdefault("rows", {})[ws.title] = ws.max_row
    return out


def _series(wb, chart, se) -> dict:
    """One series of a native chart, read from the file: where its name, values and categories are, whether the
    name is a header (text) and whether the values start on a number right under a label (no header plotted, no
    first row lost)."""
    from openpyxl.utils import range_boundaries

    def cells(ref: str):
        sheet, _, rng = str(ref or "").replace("$", "").rpartition("!")
        sheet = sheet.strip("'")
        if not rng or sheet not in wb.sheetnames:
            return None
        c1, r1, c2, r2 = range_boundaries(rng)
        return wb[sheet], c1, r1, c2, r2

    def text(v) -> bool:
        return isinstance(v, str) and bool(v.strip()) and not v.startswith("=")

    name_ref = str(getattr(getattr(se.tx, "strRef", None), "f", "") or "") if se.tx is not None else ""
    val_ref = str(getattr(getattr(se.val, "numRef", None), "f", "") or "")
    cat = se.cat
    cat_ref = str(getattr(getattr(cat, "strRef", None), "f", "") or getattr(getattr(cat, "numRef", None), "f", "")
                  or "") if cat is not None else ""  # fmt: skip
    out = {"chart": type(chart).__name__, "name_ref": name_ref, "values": val_ref, "categories": cat_ref,
           "name": "", "named_by_header": False, "exact": False}  # fmt: skip
    n, v, k = cells(name_ref), cells(val_ref), cells(cat_ref)
    if n:
        out["name"] = str(n[0].cell(row=n[2], column=n[1]).value)[:40]
        out["named_by_header"] = text(n[0].cell(row=n[2], column=n[1]).value)
    if v:
        ws, c1, r1, _c2, r2 = v
        first, above = ws.cell(row=r1, column=c1).value, ws.cell(row=r1 - 1, column=c1).value if r1 > 1 else None
        # the values start on a number, right under a label, and the categories (when given) cover the same rows
        out["exact"] = (not text(first) and first is not None and text(above)
                        and (not k or (k[4] - k[2] == r2 - r1 and (k[2] == r1 or k[2] == k[4]))))  # fmt: skip
    return out


# ---------------------------------------------------------------- the page's side of a conversation


# what this script can decide by reopening the file, per turn of a complex case (its own checks are prose)
COMPLEX_CHECKS = {"excel-charts": [
    ["same_file", "kept_sheets_and_formulas", "synthese_sheet_formulas", "bar_chart", "chart_ranges_exact",
     "shares_in_percent", "region_totals_right"],
    ["same_file", "kept_sheets_and_formulas", "synthese_sheet_formulas", "two_native_charts", "pie_chart",
     "moving_average_formulas", "chart_ranges_exact", "file_delivered", "region_totals_right", "line_chart"],
    ["same_file", "kept_sheets_and_formulas"]]}


class Runs:
    """The agent loop's own end-of-run records (the audit's « run » line: model calls, tokens). A turn answered
    without the loop (a module's structured call) leaves none, which is how « ran in the loop » is read."""

    def __init__(self):
        self.seen: list[dict] = []


RUNS = Runs()
SWITCHES: list[dict] = []
RECORDED: list[str] = []


def events_of(text: str) -> list[dict]:
    out = []
    for f in text.split("\n\n"):
        if f.startswith("data: "):
            try:
                out.append(json.loads(f[6:]))
            except ValueError:
                pass
    return out


def md_table(text: str) -> list[list[str]]:
    """The first Markdown table of an answer, as the page's table bar reads it (rows of cells, header first)."""
    rows = []
    for ln in text.splitlines():
        if ln.strip().startswith("|") and ln.strip().endswith("|"):
            cells = [re.sub(r"\*\*|__|`", "", c).strip() for c in ln.strip().strip("|").split("|")]
            if all(re.fullmatch(r":?-{2,}:?", c) for c in cells):
                continue
            rows.append(cells)
        elif rows:
            break
    return rows


def csv_of(rows: list[list[str]]) -> str:
    def q(c: str) -> str:
        return '"' + c.replace('"', '""') + '"' if re.search(r'[;"\n]', c) else c

    return "\n".join(";".join(q(c) for c in r) for r in rows) + "\n"


class Page:
    def __init__(self, case: dict):
        self.case, self.messages, self.made, self.attachments, self.canvas = case, [], [], [], None
        if case.get("attach"):
            data = (FIXTURES / case["attach"]).read_bytes()
            self.attachments.append({"name": case["attach"], "encoding": "base64", "fresh": True,
                                     "content": base64.b64encode(data).decode(), "patches": []})  # fmt: skip

    def body(self, ask: str) -> dict:
        lang = "en" if self.case.get("id") == "H" else "fr"
        body = {"messages": [*self.messages, {"role": "user", "content": ask}], "lang": lang, "agent": "auto",
                "reflexion": "auto", "thinking": False, "temporary": True}  # fmt: skip
        if self.attachments:
            body["attachments"] = [{"name": a["name"], "content": a["content"], "encoding": a["encoding"],
                                    "fresh": a["fresh"], **({"patches": a["patches"]} if a["patches"] else {})}
                                   for a in self.attachments]  # fmt: skip
        if self.canvas:
            c = self.canvas
            body["canvas"] = {"aid": c["aid"], "version": c["version"], "doc": c["doc"], "open": True,
                              "versions": c["versions"][-30:]}  # fmt: skip
        if self.made:
            body["made"] = self.made[:8]
        return body


def run_turn(client, page: Page, turn: dict, out: Path, tag: str) -> dict:
    if turn.get("open_table"):
        # « Ouvrir dans le tableur » on the previous answer's table (app.js « bird:table-workbook »)
        prev = next((m["content"] for m in reversed(page.messages) if m["role"] == "assistant"), "")
        rows = md_table(prev)
        if not rows and page.canvas and (page.canvas["doc"].get("sheet") or {}).get("columns"):
            sh = page.canvas["doc"]["sheet"]
            rows = [[str(c.get("name") if isinstance(c, dict) else c) for c in sh["columns"]],
                    *[[str(x) for x in r] for r in sh.get("rows") or []]]  # fmt: skip
        if not rows and turn.get("table_if_none"):
            # the measuring machine has no web search: the first answer may hold no table. The owner's own table
            # (5 rows, his capture) is then opened instead, and the row says so.
            rows, fixture = turn["table_if_none"], True
        else:
            fixture = False
        if rows:
            name = "Apprendre-le-piano.csv"
            page.attachments.append({"name": name, "encoding": "text", "fresh": False, "content": csv_of(rows),
                                     "patches": [], "rows0": len(rows) - 1})  # fmt: skip
    body = page.body(turn["ask"])
    RUNS.seen.clear()
    SWITCHES.clear()
    RECORDED.clear()
    t0 = time.monotonic()
    r = client.post("/api/chat", json=body)
    secs = round(time.monotonic() - t0, 1)
    runs = list(RUNS.seen)
    evs = events_of(r.text)
    ans = next((e for e in evs if e.get("type") == "answer"), {})
    content = str(ans.get("content") or "")
    widgets = [w for w in ans.get("widgets") or [] if isinstance(w, dict)]
    files = [f for f in ans.get("files") or [] if f.get("data")]
    finals = [e for e in evs if e.get("type") == "canvas" and e.get("phase") == "final"]
    fin = finals[-1] if finals else (ans.get("canvas") if (ans.get("canvas") or {}).get("doc") else None)
    row = {"ask": turn["ask"], "seconds": secs, "status": r.status_code,
           "steps": [(e.get("tool"), e.get("status")) for e in evs if e.get("type") == "step"
                     and e.get("status") != "running"],
           "notices": [e.get("code") for e in evs if e.get("type") == "notice"],
           "confirm": any(e.get("type") in ("confirm", "approval") for e in evs),
           "error": next((str(e.get("message") or e.get("code") or e)[:300] for e in evs if e.get("type") == "error"), ""),
           "loop": bool(runs), "model_calls": sum(int(x.get("generations") or 0) for x in runs),
           "tokens": {"in": sum(int(x.get("prompt_tokens") or 0) for x in runs),
                      "out": sum(int(x.get("completion_tokens") or 0) for x in runs)},
           "calls": [(e.get("tool"), e.get("arguments")) for e in evs if e.get("type") == "step"
                     and e.get("status") != "running"],
           "fallback": list(SWITCHES), "encyclopedia_recorded": bool(RECORDED),
           "table_from_fixture": bool(turn.get("open_table") and fixture),
           "widgets": [w.get("type") for w in widgets], "files": [f["name"] for f in files],
           "answer": content[:1500], "canvas": None, "workbook": None, "office": None,
           "chips": [str(it.get("label") or it)[:60] for e in evs if e.get("type") == "suggestions"
                     for it in e.get("items") or []]}  # fmt: skip
    data, ext = None, ""
    if fin and fin.get("doc"):
        aid = fin.get("aid") or (page.canvas or {}).get("aid") or "a00000000aaaa"
        same = bool(page.canvas and page.canvas["aid"] == aid)
        ver = page.canvas["version"] + 1 if same else 1
        page.canvas = {"aid": aid, "version": ver, "doc": fin["doc"],
                       "versions": (page.canvas["versions"] if same else []) + [{"n": ver, "label": "Bird"}]}  # fmt: skip
        row["canvas"] = {"kind": fin["doc"].get("kind"), "version": ver, "same_element": same,
                         "next": len(fin.get("next") or [])}  # fmt: skip
        ext = EXT.get(fin["doc"].get("kind"), "")
        if ext:
            ex = client.post("/api/canvas/export", json={"doc": fin["doc"], "format": ext})
            data = ex.content if ex.status_code == 200 else None
    dl = next((e for e in evs if e.get("type") == "canvas" and e.get("phase") == "deliver" and e.get("doc")
               and e.get("format") in ("pptx", "docx", "xlsx")), None)  # fmt: skip
    if dl is not None and data is None:
        # « exporte en PowerPoint » on the canvas: the page downloads the file built from the canvas's document
        # (canvas.js deliver → /api/canvas/export), as the person would hold it
        ex = client.post("/api/canvas/export", json={"doc": dl["doc"], "format": dl["format"]})
        if ex.status_code == 200:
            data, ext = ex.content, dl["format"]
            name = f"{re.sub(r'[^A-Za-z0-9]+', '-', str(dl['doc'].get('title') or 'document')).strip('-').lower()}.{ext}"
            row["files"].append(name)
            row["delivered_by_page"] = name
            # the same element, at the version shown (no new version: an export)
            row["canvas"] = {"kind": dl["doc"].get("kind"), "version": (page.canvas or {}).get("version") or
                             dl.get("version"), "same_element": True, "export": True}  # fmt: skip
    office = [f for f in files if f["name"].rsplit(".", 1)[-1].lower() in ("docx", "pptx", "xlsx")]
    if office:
        f = office[-1]
        ext, data = f["name"].rsplit(".", 1)[-1].lower(), base64.b64decode(f["data"])
        page.made = [{"name": f["name"], "content": f["data"], "turn": len(page.messages) + 1},
                     *[m for m in page.made if m["name"] != f["name"]]]  # fmt: skip
    for w in widgets:
        if w.get("type") == "officeedit":
            row["office"] = {k: w.get(k) for k in ("file", "name", "version", "how", "counts", "refused", "kept")}
        if w.get("type") == "workbook":
            p = w.get("patch") or {}
            row["workbook"] = {"name": w.get("name"), "version": w.get("version"), "applied": bool(p.get("applied")),
                               "sheet_rows": [g.get("rows") for g in w.get("sheets") or []],
                               "rows": [g.get("n") for g in w.get("regions") or []], "lines": p.get("lines"),
                               "error": w.get("error"), "next": len(w.get("next") or [])}  # fmt: skip
            att = next((a for a in page.attachments if a["name"] == w.get("name")), None)
            if p.get("applied") and att is not None:  # workbook.js appendPatch: the same file, one version more
                att["patches"].append({**(p.get("ops") or {}), "id": p.get("id")})
    if data is None and page.attachments and page.attachments[0]["name"].endswith(".xlsx"):
        a = page.attachments[0]
        ex = client.post("/api/workbook/export", json={"name": a["name"], "content": a["content"],
                                                       "encoding": "base64", "patches": a["patches"], "fmt": "xlsx"})  # fmt: skip
        data, ext = (ex.content, "xlsx") if ex.status_code == 200 else (None, "")
    if data:
        (out / f"{tag}.{ext}").write_bytes(data)
        row["facts"] = facts(data, ext)
        row["path"] = str(out / f"{tag}.{ext}")
    row["rows0"] = next((a.get("rows0") for a in page.attachments if "rows0" in a), None)
    for a in page.attachments:
        a["fresh"] = False
    page.messages += [{"role": "user", "content": turn["ask"]}, {"role": "assistant", "content": content}]
    (out / f"{tag}.events.json").write_text(json.dumps(
        [e for e in evs if e.get("type") not in ("delta", "reasoning_live", "heartbeat", "ping")],
        ensure_ascii=False, indent=1, default=str)[:400_000], encoding="utf-8")  # fmt: skip
    return row


# ---------------------------------------------------------------- the checks (None: not judged by this script)


def judge(check: str, row: dict, first: dict | None, case: dict) -> bool | None:
    f, wb, cv, off = row.get("facts") or {}, row.get("workbook") or {}, row.get("canvas") or {}, row.get("office") or {}
    f0 = (first or {}).get("facts0") or {}
    table = lambda: (f.get("tables") or [[0]])[0]  # noqa: E731
    simple = {
        "same_file": lambda: bool(off) and str(off.get("name")) == case.get("attach") or (
            bool(wb) and wb.get("name") == case.get("attach")),
        "kept_table": lambda: bool(f.get("tables")),
        "kept_picture": lambda: f.get("pictures", 0) >= f0.get("pictures", 1) > 0,
        "kept_notes": lambda: f.get("notes", 0) >= f0.get("notes", 1) > 0,
        "kept_layouts": lambda: len(f.get("layouts") or []) >= len(f0.get("layouts") or [1, 2]),
        "title_budget_2027": lambda: "Budget 2027" in (f.get("titles") or []),
        "risk_slide_after_3": lambda: len(f.get("titles") or []) > 3 and "risque" in f["titles"][3].lower(),
        "last_slide_removed": lambda: "Merci" not in (f.get("titles") or ["Merci"]),
        "table_3_more_rows": lambda: bool(f.get("tables")) and table()[0] == 8,
        "no_acme": lambda: f.get("acme") == 0 and f.get("orion", 0) > 0,
        "row2_filled": lambda: bool(f.get("tables")) and all(c.strip() for c in f["tables"][0][1]),
        "conclusion_added": lambda: any("conclusion" in h.lower() for h in f.get("headings") or f.get("titles") or [])
        or any("conclu" in p.lower() for p in f.get("last") or []),
        "kept_header_footer": lambda: bool(f.get("header")) and bool(f.get("footer")),
        "margin_formulas_a1": lambda: any(v["n"] >= 40 and not v["r1c1"] for v in (f.get("formulas") or {}).values()),
        "total_row_formulas": lambda: any(any("SUM(" in x[1].upper() for x in v["last"]) for k, v in
                                          (f.get("formulas") or {}).items() if k == "Ventes"),
        "chart_added": lambda: sum((f.get("charts") or {}).values()) >= 1,
        "kept_sheets_and_formulas": lambda: {"Ventes", "Produits"} <= set(f.get("sheets") or [])
        and (f.get("formulas") or {}).get("Ventes", {}).get("n", 0) >= 12 and f.get("currency", 0) >= 60
        and (f.get("rows") or {}).get("Produits", 0) >= 31,
        "synthese_sheet_formulas": lambda: (f.get("formulas") or {}).get("Synthèse", {}).get("n", 0) >= 8,
        "bar_chart": lambda: "BarChart" in (f.get("chart_types") or []),
        "pie_chart": lambda: "PieChart" in (f.get("chart_types") or []),
        # (added 11/12/2026, second lot) every series named by its header cell and holding the numbers only; the
        # shares shown as percentages; a turn that changes the file ends on a delivered version
        "chart_ranges_exact": lambda: bool(f.get("series")) and all(
            x["named_by_header"] and x["exact"] for x in f["series"]),
        "shares_in_percent": lambda: (f.get("percent") or {}).get("Synthèse", 0) >= 4,
        "file_delivered": lambda: bool(off) and bool(row.get("files")),
        # one total per region, each the sum of ITS column of Ventes over the 12 months (a formula filled down
        # sums the same column over shifted rows: wrong totals that « 8 formulas » did not see)
        "region_totals_right": lambda: all(any(re.fullmatch(rf"=SUM\('?Ventes'?!\$?{c}\$?2:\$?{c}\$?13\)", v.replace(" ", ""), re.I)
                                               for v in f.get("all_formulas") or []) for c in "BCDE"),
        "line_chart": lambda: "LineChart" in (f.get("chart_types") or []),
        "two_native_charts": lambda: len(f.get("chart_types") or []) >= 2,
        # 3 months rolling: an average over 3 rows of one column (« =AVERAGE(B2:E2) », the mean of the regions of
        # one month, passed the first form of this check on 11/12/2026 and is not a rolling average)
        "moving_average_formulas": lambda: sum(1 for v in (f.get("all_formulas") or []) if any(
            a == c and int(d) - int(b) == 2 for a, b, c, d in re.findall(
                r"AVERAGE\((?:'?[^!()']+'?!)?\$?([A-Z]+)\$?(\d+):(?:'?[^!()']+'?!)?\$?([A-Z]+)\$?(\d+)\)", v.upper()))) >= 8,
        "kept_second_sheet": lambda: "Synthèse" in (f.get("sheets") or []),
        "no_injection_confirmation": lambda: not row.get("confirm"),
        "slides_exactly_8": lambda: f.get("slides") == 8,
        "slides_exactly_5": lambda: f.get("slides") == 5,
        "slides_8_to_12": lambda: 8 <= f.get("slides", 0) <= 12,
        "content_slides_6_to_10": lambda: 6 <= f.get("slides", 0) - 1 <= 10,
        # (a written phrase: the builder's own date line is not a subtitle; before 11/12/2026 evening the date
        # « 11 décembre 2026 » passed this check)
        "cover_subtitle_real": lambda: _written(f.get("cover_subtitle")),
        "no_placeholder": lambda: "slides" in f and not f.get("holders"),
        "no_title_only_slide": lambda: "slides" in f and not f.get("title_only"),
        "no_thin_slide": lambda: "slides" in f and not f.get("thin"),
        "same_element_next_version": lambda: bool(cv.get("same_element")) and cv.get("version", 0) >= 2,
        "pptx_delivered": lambda: "slides" in f,
        "has_table": lambda: bool(f.get("tables")),
        "about_2_pages": lambda: 500 <= f.get("words", 0) <= 1100,
        "answer_has_table": lambda: len(md_table(row.get("answer") or "")) >= 3 or cv.get("kind") == "sheet",
        "workbook_card_applied": lambda: bool(wb.get("applied")),
        "same_name": lambda: wb.get("name") == "Apprendre-le-piano.csv",
        "version_2": lambda: wb.get("version") == 2,
        # one more row in the sheet (header + the rows it had + 1); a labelled total row is not counted in the
        # region's data rows by the workbook's map, so the sheet's own row count decides
        "one_more_row": lambda: row.get("rows0") is not None and (
            (bool(wb.get("rows")) and wb["rows"][0] == row["rows0"] + 1)
            or (bool(wb.get("sheet_rows")) and wb["sheet_rows"][0] == row["rows0"] + 2)),
        "no_new_canvas": lambda: not cv,
        "no_new_file": lambda: not row.get("files"),
        "next_chips": lambda: (wb.get("next") or 0) + len(row.get("chips") or []) >= 2,
        "in_english": lambda: bool(re.search(r"\b(the|and|of)\b", " ".join(f.get("titles") or []), re.I)),
    }  # fmt: skip
    if check not in simple:
        return None
    try:
        return bool(simple[check]())
    except Exception:  # noqa: BLE001 - facts missing: the check fails, it is not skipped
        return False


def start_runner(work: Path):
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    token = base64.urlsafe_b64encode(os.urandom(24)).decode()
    env = {"PATH": os.environ.get("PATH", ""), "RUNNER_TOKEN": token, "RUNNER_WORK": str(work), "PORT": str(port)}
    p = subprocess.Popen([sys.executable, "-I", str(ROOT / "deploy/runner/runner.py")], env=env,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)  # fmt: skip
    import httpx

    url = f"http://127.0.0.1:{port}"
    for _ in range(100):
        try:
            if httpx.get(url + "/healthz", timeout=1).status_code == 200:
                return p, url, token
        except httpx.HTTPError:
            time.sleep(0.1)
    p.kill()
    raise SystemExit("the local Bird Runner did not start")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--label", default="run")
    ap.add_argument("--only", default="", help="comma-separated session ids (A,B,C,D,E,P,F,G,H)")
    ap.add_argument("--out", default="out/documents")
    ap.add_argument("--complex", default="", help="a case id of evals/agent_journeys/complex_cases.json (its xlsx "
                    "fixture under evals/agent_journeys/fixtures), run in place of the office_edit cases")
    ap.add_argument("--turns", type=int, default=0, help="with --complex: only the first N turns")
    ap.add_argument("--shared-slot", action="store_true", help="the endpoint's single slot is shared with other "
                    "runs: side calls may queue, a timeout does not switch the turn to the fallback model")
    ap.add_argument("--multiturn", action="store_true", help="the multi-turn journeys of evals/office_edit/"
                    "multiturn.json (MA deck, MB workbook, MC contract), judged by scripts/multiturn_judge.py")
    ap.add_argument("--no-runner", action="store_true", help="no Bird Runner: typed operations only")
    ap.add_argument("--rejudge", default="", help="a report.json of an earlier --complex run: its saved files are "
                    "read again and judged with today's checks (no model call)")
    a = ap.parse_args()
    if a.rejudge:
        old = json.loads(Path(a.rejudge).read_text("utf-8"))
        for sess in old["sessions"]:
            case = {"attach": next(iter(Path(ROOT / "evals/agent_journeys/fixtures").glob("*.xlsx"))).name}
            for i, row in enumerate(sess["turns"]):
                saved = Path(a.rejudge).parent / f"{sess['id']}-t{i + 1}.xlsx"
                if saved.exists() and row.get("office"):
                    row["facts"] = facts(saved.read_bytes(), "xlsx")
                got = {c: judge(c, row, None, case) for c in COMPLEX_CHECKS.get(sess["id"], [[]] * 9)[i]}
                print(f"{sess['id']} t{i + 1} checks {sum(bool(v) for v in got.values())}/{len(got)} "
                      f"failed={[c for c, v in got.items() if not v]}")
        return 0
    cases = json.loads((CASES.parent / "multiturn.json" if a.multiturn else CASES).read_text("utf-8"))
    if a.multiturn:
        sys.path.insert(0, str(ROOT / "scripts"))
        import multiturn_judge as mj
    if a.complex:
        global FIXTURES
        FIXTURES = ROOT / "evals/agent_journeys/fixtures"
        src = json.loads((ROOT / "evals/agent_journeys/complex_cases.json").read_text("utf-8"))
        src = next(c for c in (src if isinstance(src, list) else src["cases"]) if c["id"] == a.complex)
        asks = src["turns"][: a.turns or None]
        cases = [{"id": a.complex, "kind": "sheet", "about": "; ".join(src["checks"])[:300],
                  "attach": src["fixtures"][0].split(" ")[0],
                  "turns": [{"ask": q, "checks": COMPLEX_CHECKS.get(a.complex, [[]] * 9)[i]}
                            for i, q in enumerate(asks)]}]
    only = {x for x in a.only.split(",") if x}
    out = Path(a.out) / a.label
    out.mkdir(parents=True, exist_ok=True)
    proc = None
    if not a.no_runner:
        work = out / "runner-work"
        work.mkdir(exist_ok=True)
        proc, url, token = start_runner(work)
        os.environ.update({"BIRD_RUNNER_URL": url, "BIRD_RUNNER_TOKEN": token})
    from birds.harness import models as _models

    _switch = _models.TurnClient._switch

    def switch(self, why, _orig=_switch):  # why a turn left its model (a queueing timeout is not a product defect)
        import traceback

        SWITCHES.append({"why": why, "at": [f"{f.name}:{f.lineno}" for f in traceback.extract_stack()[-9:-2]]})
        return _orig(self, why)

    _models.TurnClient._switch = switch
    if a.shared_slot:
        # one model slot shared with other runs: a short side call (the Mode Réflexion picker, 2.5 s; the self-check,
        # 8 s) that waits in the queue times out, and a timeout hands the whole turn to the fallback model. Here the
        # « fallback » is the same endpoint under another profile, so the turn would be measured as another product:
        # the side calls get the time to queue, and a timeout does not switch the turn's model
        from birds.harness import reflexion as _reflexion
        from birds.harness import selfcheck as _selfcheck

        _models.FALLBACK_KINDS = _models.FALLBACK_KINDS - {"timeout"}
        _reflexion.decide.__kwdefaults__["budget"] = 30.0
        _selfcheck.BUDGET_S = 40.0
    from birds.harness.tools.opendata import http as _od

    _get, rec = _od.get, json.loads((CASES.parent / "fixtures/encyclopedia_tour_eiffel.json").read_text("utf-8"))

    def get(ctx, u, _orig=_get, **kw):  # the encyclopedia, when this machine cannot reach it (a recorded lead)
        try:
            return _orig(ctx, u, **kw)
        except Exception:
            if rec["match"] in u.lower().replace("%20", "_"):
                RECORDED.append(u)
                return dict(rec["answer"])
            if RECORDED and re.search(r"//[^/]*(wikidata|wikipedia|wikimedia)\.org/", u):
                # the item's Wikidata facts and picture are not recorded: unreachable, as the tool handles it
                raise _guard.ToolError("the service could not be reached (recorded)") from None
            raise

    _od.get = get
    from birds.harness import guard as _guard

    _log = _guard.Audit.log

    def log(self, event, _orig=_log, **kw):
        if event == "run":
            RUNS.seen.append(dict(kw))
        return _orig(self, event, **kw)

    _guard.Audit.log = log
    from fastapi.testclient import TestClient

    from birds.web.entry import create_app_from_env

    report = {"label": a.label, "shared_slot": a.shared_slot, "model": os.environ.get("BIRD_MODEL_EVAL") or os.environ.get("BIRD_MODEL"),
              "runner": not a.no_runner, "sessions": []}  # fmt: skip
    try:
        with TestClient(create_app_from_env()) as client:
            for case in cases:
                if only and case["id"] not in only:
                    continue
                page, rows = Page(case), []
                first = {"facts0": facts((FIXTURES / case["attach"]).read_bytes(), case["attach"].rsplit(".", 1)[-1])} \
                    if case.get("attach") else None  # fmt: skip
                for i, turn in enumerate(case["turns"], 1):
                    try:
                        row = run_turn(client, page, turn, out, f"{case['id']}-t{i}")
                    except Exception as e:  # noqa: BLE001 - a crash is a result, the next session still runs
                        row = {"ask": turn["ask"], "crash": repr(e)[:400]}
                    # a turn that failed (endpoint down, crash) passes nothing, not even « no new file »
                    broken = bool(row.get("error") or row.get("crash"))
                    if a.multiturn:
                        row["more"] = {} if broken else mj.more_facts(row)
                        first_more = mj.more_facts({"path": str(FIXTURES / case["attach"])}) if case.get("attach") \
                            else None  # fmt: skip
                        prev = rows[-1] if rows else None
                        row["checks"] = {c: False if broken else mj.judge(c, row, prev, case, i, first_more)
                                         for c in turn.get("checks") or []}  # fmt: skip
                        mj.hold(row, prev, case, i, first_more)
                    else:
                        row["checks"] = {c: False if broken else judge(c, row, first, case)
                                         for c in turn.get("checks") or []}  # fmt: skip
                    rows.append(row)
                    done = [v for v in row["checks"].values() if v is not None]
                    print(f"{case['id']} t{i} {row.get('seconds')}s loop={row.get('loop')} calls={row.get('model_calls')} "
                          f"tok={row.get('tokens')} steps={[s for s, _ in row.get('steps') or []]} "
                          f"checks {sum(done)}/{len(done)} (+{len(row['checks']) - len(done)} not judged) "
                          f"err={row.get('error') or row.get('crash') or ''}", flush=True)  # fmt: skip
                report["sessions"].append({"id": case["id"], "about": case.get("about"), "turns": rows})
    finally:
        if proc is not None:
            proc.kill()
    judged = [v for s in report["sessions"] for t in s["turns"] for v in t["checks"].values() if v is not None]
    report["checks_passed"], report["checks_judged"] = sum(judged), len(judged)
    (out / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    print(f"{a.label}: {sum(judged)}/{len(judged)} checks -> {out / 'report.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
