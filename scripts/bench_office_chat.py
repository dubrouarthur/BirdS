"""Reopen Office revisions, spreadsheet conversions or an open presentation brief. Only --live contacts Bird.

    .venv/bin/python scripts/bench_office_chat.py
    .venv/bin/python scripts/bench_office_chat.py --replay WORD.jsonl DECK.jsonl
    .venv/bin/python scripts/bench_office_chat.py --case conversion
    .venv/bin/python scripts/bench_office_chat.py --case conversion --replay SALES.jsonl
    .venv/bin/python scripts/bench_office_chat.py --case eiffel --replay EIFFEL.jsonl
    .venv/bin/python scripts/bench_office_chat.py --model bird-35b-fast --case eiffel --replay FAST.jsonl
    .venv/bin/python scripts/bench_office_chat.py --live --out counters.json

The default pair stays word + slides. Offline uses the editor or a deterministic
BirdDeck script, LibreOffice and Poppler on local files only. It tests the file
pipeline and verifier. The eiffel brief requires --replay or --live to evaluate model choices.
Live makes exactly one anonymous, temporary chat per case (Bird 35B Full by default).
Live and replay require the chosen model in the usage events. The first
token time comes from Bird's usage event. Headers, first answer delta, answer and
done times use the client's monotonic clock and cannot be recovered from JSONL.
No user content, provider errors, file names or raw events go into reports.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import io
import json
import math
import re
import subprocess
import sys
import tempfile
import time
import zipfile
from pathlib import Path
from types import SimpleNamespace

import httpx
from docx import Document
from openpyxl import Workbook, load_workbook
from PIL import Image
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE
from pptx.util import Inches

BASE = "https://www.askbird.io"
MODEL = "bird-35b"
MODELS = (MODEL, "bird-35b-fast")
CASES = ("word", "slides")
EXPECTED = {"word": "rapport-v3.docx", "slides": "budget-v2.pptx"}
LIMIT = 16 * 1024 * 1024
SALES = (("T1", 105, 100), ("T2", 125, 130), ("T3", 150, 140))
CONVERSION_PROMPT = (
    "Crée et livre une présentation PowerPoint modifiable en français de 4 diapositives pour mon comité de "
    "direction à partir de ventes.xlsx. Fais ressortir le total réalisé et son écart à l’objectif cumulé. Inclus "
    "un graphique natif comparant les trois trimestres à leurs objectifs et un tableau des écarts. Conclus avec "
    "une recommandation pour T4, sans inventer les causes ni de chiffres supplémentaires."
)


def _save(doc):
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def _word(marker):
    doc = Document()
    doc.add_heading("Rapport Acme 2026", 0)
    doc.add_paragraph("Acme progresse de 12 % cette année.")
    table = doc.add_table(rows=3, cols=2)
    table.style = "Table Grid"
    table.cell(0, 0).text, table.cell(0, 1).text = "Ville", "Ventes"
    table.cell(1, 0).text, table.cell(1, 1).text = "Lyon", "120"
    doc.sections[0].header.paragraphs[0].text = "Acme — confidentiel"
    doc.add_paragraph(marker)
    return _save(doc)


def _slides():
    deck = Presentation()
    for title in ("Plan stratégique", "Marché", "Budget"):
        slide = deck.slides.add_slide(deck.slide_layouts[1])
        slide.shapes.title.text = title
        slide.placeholders[1].text = "Point A\nPoint B"
    table = deck.slides[2].shapes.add_table(2, 2, Inches(1), Inches(4), Inches(6), Inches(1)).table
    table.cell(0, 0).text, table.cell(0, 1).text = "Poste", "k€"
    table.cell(1, 0).text, table.cell(1, 1).text = "Plants", "40"
    deck.slides[2].notes_slide.notes_text_frame.text = "Insister sur le budget"
    return _save(deck)


def payload(case, *, model=MODEL):
    def source(name, data, turn):
        return {"name": name, "content": base64.b64encode(data).decode("ascii"), "turn": turn}

    if case == "word":
        prompt = (
            "Modifie « rapport-v1.docx ».\nPage 1 — Remplace « 12 % » par « 17 % ».\n"
            "Conserve le reste et fournis une nouvelle version modifiable."
        )
        made = [
            source("rapport-v1.docx", _word("Version de référence. Service AZUR."), 1),
            source("rapport-v2.docx", _word("Projet annexe. Service NACRE."), 2),
        ]
    elif case == "eiffel":
        prompt = "Fais une présentation sur la tour Eiffel"
        made = []
    elif case == "conversion":
        book = Workbook()
        book.active.title = "Ventes"
        book.active.append(("Trimestre", "Réalisé (k€)", "Objectif (k€)"))
        for row in SALES:
            book.active.append(row)
        prompt = CONVERSION_PROMPT
        made = [source("ventes.xlsx", _save(book), 1)]
    else:
        prompt = (
            "Edit « budget.pptx ».\nSlide 3 — Change Plants to Operations.\n"
            "Preserve the rest and return a new editable version."
        )
        made = [source("budget.pptx", _slides(), 1)]
    return {
        "messages": [{"role": "user", "content": prompt}],
        "made": made,
        "model": model,
        "lang": "en" if case == "slides" else "fr",
        "temporary": True,
        "reflexion": "auto",
        "agent": "auto",
    }


def _preview(case, p, keys=None):
    expected = len(keys) if case == "eiffel" else {"word": 1, "slides": 3, "conversion": 4}[case]
    # New decks can use the native slide viewer in place of rendered JPEGs.
    if case == "conversion" and not p.get("rendered"):
        slides = p["slides"]
        return (
            p.get("kind") == "slides"
            and p["total"] == len(slides) == expected
            and len({s["title"] for s in slides}) == expected
            and all(any(sh.get("p") or sh.get("ch") or sh.get("tb") for sh in s["shapes"]) for s in slides)
        )
    if p.get("rendered") is not True or p.get("total") != expected:
        return False
    shots = p["pages"] if case == "word" else [s["shapes"][0] for s in p["slides"]]
    if len(shots) != expected or len({s["img"] for s in shots}) != expected:
        return False
    for i, shot in enumerate(shots):
        raw = base64.b64decode(p["media"][shot["img"]], validate=True)
        if case == "eiffel" and keys[i] != "d" + hashlib.sha1(raw).hexdigest()[:12]:
            return False
        with Image.open(io.BytesIO(raw), formats=["JPEG"]) as image:
            if image.width * image.height > 8_000_000:
                return False
            image.load()
    alt = shots[-1]["alt"]
    if case in ("conversion", "eiffel"):
        return all(s["alt"].strip() for s in shots)
    return ("17 %" in alt and "AZUR" in alt and "NACRE" not in alt) if case == "word" else "Operations" in alt


def _quarter(text):
    match = re.search(r"\b(?:[TQ]|trimestre)\s*([1-4])\b", text, re.I)
    return "T" + match[1] if match else ""


def _amounts(text):
    # Keep the sign, including Office’s typographic minus. Do not mistake percentages for k€.
    amounts = re.findall(r"(?<![\w.,])((?:[+−–-]\s*)?\d+(?:[.,]\d+)?)(?!\d|[.,]\d|\s*%)", text)
    return [float("".join(n.split()).replace("−", "-").replace("–", "-").replace(",", ".")) for n in amounts]


def _chart_matches(chart):
    categories = [_quarter(c.label) for c in chart.plots[0].categories]
    if len(categories) != 3 or len(set(categories)) != 3:
        return False
    matched = set()
    for series in chart.series:
        if len(series.values) != len(categories) or not series.name:
            return False
        observed = dict(zip(categories, series.values, strict=True))
        target = re.search(r"\b(?:obj(?:ectif)?s?|cibles?|budgets?|prévu\w*|targets?)\b", series.name, re.I)
        column = 2 if target else 1
        if observed != {row[0]: row[column] for row in SALES}:
            return False
        matched.add(column)
    return matched == {1, 2}


def _gaps_match(rows):
    # A real table with unrelated values (or correct figures in bullets elsewhere) is insufficient.
    expected = {q: [a - b] for q, a, b in SALES}
    for i, header in enumerate(rows[0]):
        if not re.search(r"[ée]cart|diff[ée]rence|delta|Δ", header, re.I):
            continue
        observed = [
            (q, _amounts(r[i])) for r in rows[1:] if not re.search("total|cumul", r[0], re.I) and (q := _quarter(r[0]))
        ]
        if len(observed) == len(expected) and dict(observed) == expected:
            return True
    return False


def _conversion_checks(deck):
    shapes = [shape for slide in deck.slides for shape in slide.shapes]
    charts = [sh.chart for sh in shapes if sh.has_chart]
    tables = [[[c.text for c in r.cells] for r in sh.table.rows] for sh in shapes if sh.has_table]
    grids = [grid for rows in tables for grid in (rows, list(zip(*rows, strict=True)))]
    texts = ["\n".join(sh.text for sh in slide.shapes if sh.has_text_frame) for slide in deck.slides]
    # The summary may be text on a slide or a totals row in the native table. Do not count T3's
    # +10 as the overall gap solely because the numbers happen to match.
    totals = [*texts, *(" ".join(row) for grid in grids for row in grid if re.search(r"total|cumul", row[0], re.I))]
    dual = [c for c in charts if len(c.series) == 2]
    return {
        "four_slides": len(deck.slides) == 4,
        "chart": bool(charts),
        "dual_series": bool(dual),
        "chart_values": any(_chart_matches(c) for c in dual),
        "table": bool(tables),
        "quarterly_gaps": any(_gaps_match(grid) for grid in grids),
        "totals": any({380, 370, 10}.issubset(_amounts(text)) for text in totals),
        "t4_mention": bool(texts and re.search(r"\b(?:T\s*4|4e trimestre|quatrième trimestre)\b", texts[-1], re.I)),
        # This workbook has no year. Metadata and PowerPoint timestamps are not reporting periods.
        "no_invented_year": not any(re.search(r"\b(?:19|20)\d{2}\b", text) for text in texts),
    }


def _project_path():
    project = str(Path(__file__).resolve().parents[1])
    if project not in sys.path:
        sys.path.insert(0, project)


_COUNT_CLAIM = re.compile(
    r"^(?:(?P<zero>(?:aucune?|zéro|zero|no|0)\s+|pas\s+d(?:e\s+|['’]))"
    r"|(?:une?(?: seule?)?|one(?: single)?|a single|[1-9]\d*)\s+)"
    r"(?P<fact>[^\W\d_].+)$"
)


def _consistent_counts(text):
    """Flag direct zero/positive contradictions on one slide. Preserve periods and other qualifiers."""
    seen = {True: set(), False: set()}
    for line in text.splitlines():
        line = " ".join(line.casefold().split()).lstrip("•−–- ")
        line = re.sub(r"\[\d+\]$", "", line.rstrip(".!")).rstrip(".! ")
        match = _COUNT_CLAIM.fullmatch(line)
        if match:
            seen[bool(match["zero"])].add(match["fact"].replace("’", "'"))
    return seen[True].isdisjoint(seen[False])


def _lengths(text):
    """Lengths in metres, independent of French grouping, decimal and unit typography."""
    from collections import Counter
    from decimal import Decimal

    scale = {"k": 3, "c": -2, "m": -3, "": 0}
    pattern = (r"(?<!\w)(\d+(?:[ \u00a0\u202f]\d{3})*(?:[.,]\d+)?)\s*"
               r"(k(?:ilo)?|c(?:enti)?|m(?:illi)?)?m(?:[eè]tres?|eters?)?\b")
    return Counter(Decimal("".join(n.split()).replace(",", ".")).scaleb(scale[prefix[:1]])
                   for n, prefix in re.findall(pattern, text.casefold()))


def _slide_sources(slides, texts, notes, sources):
    """Each numbered web citation resolves here or through its matching bibliography entry."""
    bibliography = [line for info, text in zip(slides, texts, strict=True)
                    if info["layout"] == "sources" for line in text.splitlines()]
    found = False
    for info, text, note in zip(slides, texts, notes, strict=True):
        local = text + "\n" + note
        for citation in info.get("sources", []):
            number = re.match(r"\[(\d+)\]", citation)
            if not number:
                continue  # plain attributions, such as a file name
            url = sources.get(number[1], {}).get("url", "")
            if not url.startswith(("https://", "http://")):
                continue
            found = True
            marker = number[0]
            if url not in local.split() and not (
                marker in local and any(line.startswith(marker) and url in line.split() for line in bibliography)
            ):
                return False
    return found


def _eiffel_checks(deck, raw, preview, result):
    """Inspect the actual PPTX. A stored script is evidence only, never executed, even during replay."""
    _project_path()
    from birds.harness import deckcode, deckrender

    texts = ["\n".join(sh.text for sh in s.shapes if sh.has_text_frame and sh.text.strip()) for s in deck.slides]
    result["subject"] = bool(re.search(r"\btour\s+eiffel\b", "\n".join(texts), re.I))
    result["consistent_counts"] = bool(texts) and all(_consistent_counts(text) for text in texts)
    package = deckcode.embedded(raw)
    if not package or package[1].get("fp") != deckcode.fingerprint(raw):
        return
    meta = package[1]
    slides = meta.get("slides", [])
    if not slides or len(slides) != len(texts):
        return
    result["native"] = True
    # Check each slide against its own objects, never against a different slide or the notes.
    # A visual with no body copy is legitimate. A missing timeline with intact notes is not.
    furniture = {"title", "source", "credit", "number", "step-number", "index", "kicker", "mark"}
    bodies = []
    for slide, info, text in zip(deck.slides, slides, texts, strict=True):
        boxes = info.get("boxes", [])
        expected = "\n".join(b.get("text", "") for b in boxes if b["role"] not in {"source", "credit", "table"})
        if not _lengths(expected) <= _lengths(text):
            result["consistent_counts"] = False
        if info["layout"] in ("cover", "section", "sources"):
            continue
        headers = {" ".join(b.get("text", "").split()) for b in boxes if b["role"] in furniture}
        copy = any(sh.has_text_frame and sh.text.strip() and " ".join(sh.text.split()) not in headers
                   for sh in slide.shapes)
        if info["layout"] in ("table", "compare"):
            bodies.append(any(sh.has_table for sh in slide.shapes))
        elif info["layout"] == "chart":
            bodies.append(any(sh.has_chart for sh in slide.shapes))
        elif any(b.get("text") and b["role"] not in furniture for b in boxes):
            bodies.append(copy)
        else:
            bodies.append(copy or any(sh.has_table or sh.has_chart or sh.shape_type in (
                MSO_SHAPE_TYPE.PICTURE, MSO_SHAPE_TYPE.GROUP, MSO_SHAPE_TYPE.AUTO_SHAPE,
                MSO_SHAPE_TYPE.FREEFORM) for sh in slide.shapes))
    result["editable"] = bool(bodies) and all(bodies)
    result["substantive_content"] = result["editable"] and not deckrender.editorial_issues(meta)
    layouts = [s["layout"] for s in slides if s["layout"] not in ("cover", "section", "sources", "closing")]
    result["variety"] = len(set(layouts)) >= 3 and layouts.count("bullets") * 2 < len(layouts)
    generic = r"introduction|conclusion|présentation|avant\s*/\s*après|diapositive\s*\d+|ce qu.il faut retenir"
    result["specific_titles"] = not any(re.fullmatch(generic, s["title"].strip(), re.I) for s in slides)
    result["no_placeholders"] = not any(
        re.fullmatch(r"\.{3,}|…|le prochain pas|à compléter|lorem ipsum", line.strip(), re.I)
        for text in texts
        for line in text.splitlines()
    )
    notes = [s.notes_slide.notes_text_frame.text if s.has_notes_slide else "" for s in deck.slides]
    result["sources"] = _slide_sources(slides, texts, notes, meta.get("sources", {}))
    # Decorative shapes, chart PNGs, generated illustrations and detached credits are not a sourced photo.
    photos = {p["sha"]: p for p in meta.get("pictures", []) if p.get("kind") == "web"}
    for slide, text in zip(deck.slides, texts, strict=True):
        for shape in slide.shapes:
            if shape.shape_type != MSO_SHAPE_TYPE.PICTURE:
                continue
            image = shape.image
            pic = photos.get(hashlib.sha256(image.blob).hexdigest()[:20])
            if pic and min(image.size) >= 260:
                result["embedded_photo"] = True
                credit = " ".join(pic.get("credit", "").split())
                if credit and credit in " ".join(text.split()):
                    result["visible_credit"] = True
    keys = meta.get("preview_keys", [])
    result["preview"] = len(keys) == len(slides) and _preview("eiffel", preview, keys)


def checks(case, files):
    """Treat the Office package and preview as separate evidence. Never trust an answer's prose."""
    result = {
        "version": False,
        "opened": False,
        "target": False,
        "edit": False,
        "table": False,
        "header" if case == "word" else "notes": False,
        "preview": False,
    }
    if case in ("conversion", "eiffel"):
        result = {"pptx": False, "opened": False, "preview": False}
    if case == "eiffel":
        result.update(
            native=False,
            substantive_content=False,
            subject=False,
            consistent_counts=False,
            editable=False,
            variety=False,
            specific_titles=False,
            no_placeholders=False,
            embedded_photo=False,
            visible_credit=False,
            sources=False,
        )
    try:
        if len(files) != 1:
            return result
        file = files[0]
        if case in ("conversion", "eiffel"):
            result["pptx"] = file["name"].lower().endswith(".pptx")
        else:
            result["version"] = file["name"] == EXPECTED[case]
        raw = base64.b64decode(file["data"], validate=True)
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            if sum(item.file_size for item in z.infolist()) > LIMIT:
                return result
        if case == "word":
            doc = Document(io.BytesIO(raw))
            result["opened"] = True
            text = "\n".join(p.text for p in doc.paragraphs)
            result["target"] = "Version de référence. Service AZUR." in text and "NACRE" not in text
            result["edit"] = "Acme progresse de 17 % cette année." in text and "12 %" not in text
            result["header"] = doc.sections[0].header.paragraphs[0].text == "Acme — confidentiel"
            result["table"] = len(doc.tables) == 1 and [[c.text for c in r.cells] for r in doc.tables[0].rows] == [
                ["Ville", "Ventes"],
                ["Lyon", "120"],
                ["", ""],
            ]
        elif case in ("conversion", "eiffel"):
            deck = Presentation(io.BytesIO(raw))
            result["opened"] = True
            if case == "eiffel":
                _eiffel_checks(deck, raw, file.get("preview", {}), result)
                return result
            result.update(_conversion_checks(deck))
        else:
            deck = Presentation(io.BytesIO(raw))
            result["opened"] = True
            result["target"] = [s.shapes.title.text for s in deck.slides] == ["Plan stratégique", "Marché", "Budget"]
            slide = deck.slides[2]
            result["notes"] = (
                slide.has_notes_slide and slide.notes_slide.notes_text_frame.text == "Insister sur le budget"
            )
            (table,) = [s.table for s in slide.shapes if s.has_table]
            result["edit"] = table.cell(1, 0).text == "Operations"
            result["table"] = [[c.text for c in row.cells] for row in table.rows] == [
                ["Poste", "k€"],
                ["Operations", "40"],
            ]
        result["preview"] = _preview(case, file["preview"])
    except Exception:  # noqa: BLE001 - malformed package, missing parts or invalid pictures, never print the response
        pass
    return result


def _seconds(value):
    return round(value, 3) if type(value) in (float, int) and 0 <= value <= 86400 and math.isfinite(value) else None


def measure(case, lines, result, start=None, *, model=MODEL):
    """Consume one SSE stream or its JSONL event records. Repeated usage events are snapshots, not sums."""

    def elapsed():
        return _seconds(time.monotonic() - start) if start is not None else None

    steps = {}
    answer = None
    total = 0
    for line in lines:
        total += len(line)
        if total > LIMIT:
            return "stream_limit"
        if not line.strip() or line.startswith((":", "event:", "id:")):
            continue
        if line.startswith("data:"):
            line = line[5:]
        event = json.loads(line)
        kind = event["type"]
        if kind == "error":
            return "stream_error"
        if kind == "step":
            steps[event["index"]] = (event.get("status"), _seconds(event.get("seconds")))
            result.update(
                steps=len(steps),
                steps_s=round(sum(t or 0 for _, t in steps.values()), 3),
                failed_steps=sum(s in ("error", "failed", "blocked") for s, _ in steps.values()),
            )
        if kind == "delta" and event.get("content") and result["first_delta_s"] is None:
            result["first_delta_s"] = elapsed()
        if kind == "usage":
            # Never attribute a mixed stream to either model, or echo unknown labels.
            if event.get("model_id"):
                if event["model_id"] != model:
                    result.pop("model", None)
                    result["first_token_s"] = result["server_s"] = None
                    return "model_mismatch"
                result["model"] = model
            for key, field in (("first_token_seconds", "first_token_s"), ("seconds", "server_s")):
                if (value := _seconds(event.get(key))) is not None:
                    result[field] = value
        if kind == "answer":
            result["answer_s"] = elapsed()
            if event.get("stop_reason", "answer") != "answer":
                return "incomplete"
            answer = event.get("files", [])
        if kind == "done":
            result["done_s"] = elapsed()
            if answer is None:
                return "missing_answer"
            if not result.get("model"):
                return "model_unverified"
            result["checks"] = checks(case, answer)
            return None if all(result["checks"].values()) else "verification"
    return "incomplete"


def _convert(root):
    """Reopen the workbook staged by the chat and exercise the real native presentation writer."""
    from birds.canvas.birddeck import Deck

    book = load_workbook(next(root.rglob("ventes.xlsx")), data_only=True)
    header, *rows = book["Ventes"].values
    quarters, sales, targets = zip(*rows, strict=True)
    total, target = sum(sales), sum(targets)
    deck = Deck("Ventes du T1 au T3", "Comité de direction", folder=str(root))
    deck.cover()
    deck.chart(
        "Ventes et objectifs trimestriels",
        "column",
        list(quarters),
        {"Réalisé": list(sales), "Objectif": list(targets)},
        unit="k€",
    )
    gaps = [[q, a, b, f"{a - b:+d}"] for q, a, b in rows]
    gaps.append(["Cumul", total, target, f"{total - target:+d}"])
    deck.table(
        "Écarts par trimestre",
        [*header, "Écart (k€)"],
        gaps,
        message=f"{total} k€ réalisés pour {target} k€ visés, soit {total - target:+d} k€.",
    )
    deck.closing(
        "Recommandation pour le T4",
        [
            "Comparer les ventes aux objectifs chaque semaine.",
            "Examiner les écarts avec les équipes avant de réviser les prévisions.",
        ],
    )
    return root / deck.save("ventes.pptx", sources_slide=False)


def offline(case, data):
    """Run the synthetic edit or conversion and the same page-render program as the hosted runner."""
    _project_path()
    from birds.harness import deckrender, docrender, officetools
    from birds.harness.config import Config, Context
    from birds.web.made import write

    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        write(root, data["made"])
        if case == "conversion":
            delivered = _convert(root)
        else:
            ctx = Context(
                config=Config(workspace=root, audit_file=None), http=None, request=data["messages"][0]["content"]
            )
            name, before, after = (
                ("rapport.docx", "12 %", "17 %") if case == "word" else ("budget.pptx", "Plants", "Operations")
            )
            args = {"path": name, "operations": [{"op": "replace_text", "find": before, "replace": after}]}
            officetools.edit(None, args, SimpleNamespace(lang=data["lang"]), ctx)
            delivered = root / ctx.files[0]
        raw = delivered.read_bytes()
        src = "out" + delivered.suffix
        (root / src).write_bytes(raw)
        script = docrender.program(src, data["lang"], keep_pdf=False)
        subprocess.run(
            [sys.executable, "-I", "-c", script],
            cwd=root,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=120,
            check=True,
        )
        render = docrender.unpack((root / "render.zip").read_bytes())
        if case == "word":
            preview = docrender.preview({}, render, "docx")
        else:
            preview = deckrender.preview(
                {"slides": [{"title": " ".join(t.split())} for t in render.texts]}, render.jpegs
            )
        return [{"name": delivered.name, "data": base64.b64encode(raw).decode("ascii"), "preview": preview}]


def run(case, *, live=False, replay=None, transport=None, model=MODEL):
    result = dict(
        headers_s=None,
        first_token_s=None,
        first_delta_s=None,
        answer_s=None,
        done_s=None,
        server_s=None,
        steps=0,
        failed_steps=0,
        steps_s=None,
        checks={},
        error=None,
    )
    if model not in MODELS:
        return {**result, "error": "invalid_model"}
    if live or replay is not None:
        result["requested_model"] = model
    try:
        if replay is not None:
            with Path(replay).open(encoding="utf-8") as lines:
                result["error"] = measure(case, lines, result, model=model)
        elif live:
            data = payload(case, model=model)
            # Use the same HTTPS proxy and system trust store as the public chat.
            # Each case starts with a fresh, anonymous client. Never follow redirects.
            with httpx.Client(timeout=260, follow_redirects=False, trust_env=True, transport=transport) as client:
                start = time.monotonic()
                headers = {"Origin": BASE, "X-Bird-Mode": "server"}
                with client.stream("POST", BASE + "/api/chat", json=data, headers=headers) as response:
                    result["headers_s"] = _seconds(time.monotonic() - start)
                    result["http_status"] = response.status_code
                    result["error"] = (
                        measure(case, response.iter_lines(), result, start, model=model)
                        if response.status_code == 200 else "http"
                    )
        elif case == "eiffel":
            result["error"] = "needs_replay_or_live"
        else:
            start = time.monotonic()
            result["checks"] = checks(case, offline(case, payload(case)))
            result["local_s"] = _seconds(time.monotonic() - start)
            if not all(result["checks"].values()):
                result["error"] = "verification"
    except (httpx.TimeoutException, subprocess.TimeoutExpired):
        result["error"] = "timeout"
    except httpx.HTTPError:
        result["error"] = "network"
    except subprocess.CalledProcessError:
        result["error"] = "local_render"
    except (OSError, ValueError, TypeError, KeyError, RecursionError):
        result["error"] = "invalid_input"
    except Exception:  # noqa: BLE001 - never echo file contents, response bodies or credentials in a traceback
        result["error"] = "benchmark_error"
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    mode = parser.add_mutually_exclusive_group()
    parser.add_argument("--case", choices=(*CASES, "conversion", "eiffel"), help="One case (default: word and slides)")
    parser.add_argument("--model", choices=MODELS, default=MODEL,
                        help="Expected model for live or replay (default: bird-35b). Offline uses no model.")
    mode.add_argument("--live", action="store_true", help="Send one synthetic request per selected case to Bird")
    mode.add_argument("--replay", type=Path, nargs="+", metavar="JSONL", help="One local JSONL per selected case")
    parser.add_argument("--out", type=Path, help="Save only anonymous counters and check results")
    args = parser.parse_args(argv)
    if args.case == "eiffel" and not (args.live or args.replay):
        parser.error("--case eiffel needs --replay or --live")
    cases = (args.case,) if args.case else CASES
    if args.replay and len(args.replay) != len(cases):
        parser.error("--replay needs one JSONL per selected case")
    if args.replay and args.out and args.out.resolve() in (p.resolve() for p in args.replay):
        parser.error("--out must be separate from all replay inputs")
    results = {
        case: run(case, live=args.live, model=args.model, replay=args.replay[i] if args.replay else None)
        for i, case in enumerate(cases)
    }
    report = {"mode": "live" if args.live else "replay" if args.replay else "offline", "results": results}
    output = json.dumps(report, indent=2, allow_nan=False)
    print(output)
    if args.out:
        try:
            args.out.write_text(output + "\n", encoding="utf-8")
        except OSError:
            print("Cannot write counters.", file=sys.stderr)
            return 2
    return int(any(r["error"] for r in results.values()))


if __name__ == "__main__":
    raise SystemExit(main())
