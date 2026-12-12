"""Reopen two synthetic Office revisions. Nothing leaves the machine unless --live is set.

    .venv/bin/python scripts/bench_office_chat.py
    .venv/bin/python scripts/bench_office_chat.py --replay WORD.jsonl DECK.jsonl
    .venv/bin/python scripts/bench_office_chat.py --live --out counters.json

Offline uses the real editor, LibreOffice and Poppler on locally generated files only.
Live makes exactly one anonymous, temporary Bird 35B Fast chat per case. The first
token time comes from Bird's usage event. Headers, first answer delta, answer and
done times use the client's monotonic clock and cannot be recovered from JSONL.
No user content, provider errors, file names or raw events go into reports.
"""

from __future__ import annotations

import argparse
import base64
import io
import json
import math
import subprocess
import sys
import tempfile
import time
import zipfile
from pathlib import Path
from types import SimpleNamespace

import httpx
from docx import Document
from PIL import Image
from pptx import Presentation
from pptx.util import Inches

BASE = "https://www.askbird.io"
MODEL = "bird-35b-fast"
CASES = ("word", "slides")
EXPECTED = {"word": "rapport-v3.docx", "slides": "budget-v2.pptx"}
LIMIT = 16 * 1024 * 1024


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


def payload(case):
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
    else:
        prompt = (
            "Edit « budget.pptx ».\nSlide 3 — Change Plants to Operations.\n"
            "Preserve the rest and return a new editable version."
        )
        made = [source("budget.pptx", _slides(), 1)]
    return {
        "messages": [{"role": "user", "content": prompt}],
        "made": made,
        "model": MODEL,
        "lang": "fr" if case == "word" else "en",
        "temporary": True,
        "reflexion": "auto",
        "agent": "auto",
    }


def _preview(case, p):
    expected = 1 if case == "word" else 3
    if p.get("rendered") is not True or p.get("total") != expected:
        return False
    shots = p["pages"] if case == "word" else [s["shapes"][0] for s in p["slides"]]
    if len(shots) != expected or len({s["img"] for s in shots}) != expected:
        return False
    for shot in shots:
        raw = base64.b64decode(p["media"][shot["img"]], validate=True)
        with Image.open(io.BytesIO(raw), formats=["JPEG"]) as image:
            if image.width * image.height > 8_000_000:
                return False
            image.load()
    alt = shots[-1]["alt"]
    return ("17 %" in alt and "AZUR" in alt and "NACRE" not in alt) if case == "word" else "Operations" in alt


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
    try:
        if len(files) != 1:
            return result
        file = files[0]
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


def measure(case, lines, result, start=None):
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
            # A requested model can be replaced during maintenance. Never attribute
            # that run to the Fast endpoint or report an untrusted label verbatim.
            if event.get("model_id"):
                if event["model_id"] != MODEL:
                    return "model_mismatch"
                result["model"] = MODEL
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


def offline(case, data):
    """Run only the synthetic edit and the same page-render program as the hosted runner."""
    project = str(Path(__file__).resolve().parents[1])
    if project not in sys.path:
        sys.path.insert(0, project)
    from birds.harness import deckrender, docrender, officetools
    from birds.harness.config import Config, Context
    from birds.web.made import write

    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        write(root, data["made"])
        ctx = Context(config=Config(workspace=root, audit_file=None), http=None, request=data["messages"][0]["content"])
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


def run(case, *, live=False, replay=None, transport=None):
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
    try:
        if replay is not None:
            with Path(replay).open(encoding="utf-8") as lines:
                result["error"] = measure(case, lines, result)
        elif live:
            data = payload(case)
            # Use the same HTTPS proxy and system trust store as the public chat.
            # Each case starts with a fresh, anonymous client. Never follow redirects.
            with httpx.Client(timeout=260, follow_redirects=False, trust_env=True, transport=transport) as client:
                start = time.monotonic()
                headers = {"Origin": BASE, "X-Bird-Mode": "server"}
                with client.stream("POST", BASE + "/api/chat", json=data, headers=headers) as response:
                    result["headers_s"] = _seconds(time.monotonic() - start)
                    result["http_status"] = response.status_code
                    result["error"] = (
                        measure(case, response.iter_lines(), result, start) if response.status_code == 200 else "http"
                    )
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
    mode.add_argument("--live", action="store_true", help="Send two synthetic requests to the public Bird chat")
    mode.add_argument("--replay", type=Path, nargs=2, metavar=("WORD", "DECK"), help="Read existing JSONL locally")
    parser.add_argument("--out", type=Path, help="Save only anonymous counters and check results")
    args = parser.parse_args(argv)
    if args.replay and args.out and args.out.resolve() in (p.resolve() for p in args.replay):
        parser.error("--out must be separate from both replay inputs")
    results = {
        case: run(case, live=args.live, replay=args.replay[i] if args.replay else None) for i, case in enumerate(CASES)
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
