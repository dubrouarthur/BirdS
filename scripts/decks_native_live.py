"""Live decks through the real web stack, rendered slide by slide to PNG (docs/measures/decks-native-2026-12-11.md).

    source env.sh   # the live endpoint (BIRD_MODEL_35B_FAST_*, BIRD_MODEL_EVAL...)
    .venv/bin/python scripts/decks_native_live.py --label before --out out/decks-native --shots docs/screenshots/decks-before-2026-12-11
    .venv/bin/python scripts/decks_native_live.py --render out/decks-native/before --shots docs/screenshots/...

Each case of ``evals/decks_native/cases.json`` is ONE new-deck request posted to ``/api/chat`` of an app built from the
environment, as the page sends it (scripts/documents_journeys.py: ``Page``, ``run_turn``, a local Bird Runner). The
deck the person would hold (the answer's .pptx, else the canvas export) is saved, then rendered by LibreOffice headless
(pptx -> pdf -> one PNG per slide, 1280 px wide) so that a person LOOKS at it. ``facts`` reads it back with
python-pptx (shapes, pictures, charts, tables, notes, words per slide, text boxes that go past the slide's edge).
Nothing is judged by this script: the rubric is scored in the measures page, slide by slide, from the PNGs.
"""

from __future__ import annotations

import argparse
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))
CASES = ROOT / "evals/decks_native/cases.json"


def deck_facts(data: bytes) -> dict:
    """Per slide: shapes by kind, words, the biggest font, bullets, text past the slide's edge, notes."""
    from pptx import Presentation
    from pptx.util import Emu

    prs = Presentation(io.BytesIO(data))
    W, H = prs.slide_width, prs.slide_height
    out = []
    for s in prs.slides:
        row = {"pictures": 0, "charts": 0, "tables": 0, "autoshapes": 0, "textboxes": 0, "words": 0, "paras": 0,
               "max_pt": 0.0, "off_slide": 0, "notes_words": 0, "title": ""}
        if s.shapes.title is not None:
            row["title"] = s.shapes.title.text_frame.text.strip()[:80]
        for sh in s.shapes:
            st = sh.shape_type
            if st == 13:
                row["pictures"] += 1
            elif getattr(sh, "has_chart", False) and sh.has_chart:
                row["charts"] += 1
            elif getattr(sh, "has_table", False) and sh.has_table:
                row["tables"] += 1
                row["words"] += sum(len(c.text.split()) for r in sh.table.rows for c in r.cells)
            elif st == 1:
                row["autoshapes"] += 1
            if sh.left is not None and (sh.left < 0 or sh.top < 0 or sh.left + sh.width > W + Emu(9525)
                                        or sh.top + sh.height > H + Emu(9525)):  # fmt: skip
                row["off_slide"] += 1
            if sh.has_text_frame and sh.text_frame.text.strip():
                row["textboxes"] += 1
                for p in sh.text_frame.paragraphs:
                    if p.text.strip():
                        row["paras"] += 1
                        row["words"] += len(p.text.split())
                    for r in p.runs:
                        if r.font.size:
                            row["max_pt"] = max(row["max_pt"], r.font.size.pt)
        if s.has_notes_slide:
            row["notes_words"] = len(s.notes_slide.notes_text_frame.text.split())
        out.append(row)
    return {"slides": len(out), "per_slide": out}


def render(pptx: Path, shots: Path, tag: str) -> list[str]:
    """LibreOffice headless: pptx -> pdf -> PNG per slide (pdftoppm, 1280 px wide). Returns the PNG names."""
    shots.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        env = {**os.environ, "HOME": tmp}
        subprocess.run(["soffice", "--headless", "--convert-to", "pdf", "--outdir", tmp, str(pptx)], env=env,
                       check=True, capture_output=True, timeout=180)  # fmt: skip
        pdf = Path(tmp) / (pptx.stem + ".pdf")
        subprocess.run(["pdftoppm", "-png", "-scale-to-x", "1280", "-scale-to-y", "-1", str(pdf),
                        str(Path(tmp) / tag)], check=True, timeout=180)  # fmt: skip
        names = []
        for i, p in enumerate(sorted(Path(tmp).glob(f"{tag}-*.png")), 1):
            name = f"{tag}-{i:02d}.png"
            shutil.copy(p, shots / name)
            names.append(name)
        return names


def contact(shots: Path, tag: str, names: list[str]) -> str:
    """All the slides of a deck on one sheet (ImageMagick montage), to look at the whole deck at once."""
    if not names or not shutil.which("montage"):
        return ""
    sheet = f"{tag}-all.png"
    subprocess.run(["montage", *[str(shots / n) for n in names], "-tile", "4x", "-geometry", "640x360+8+8",
                    "-background", "#888888", str(shots / sheet)], check=True, timeout=120)  # fmt: skip
    return sheet


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--label", default="before")
    ap.add_argument("--out", default="out/decks-native")
    ap.add_argument("--shots", default="docs/screenshots/decks-before-2026-12-11")
    ap.add_argument("--only", default="")
    ap.add_argument("--render", default="", help="a folder of an earlier run: render its .pptx only (no model call)")
    a = ap.parse_args()
    shots = Path(a.shots)
    if a.render:
        for p in sorted(Path(a.render).glob("*.pptx")):
            tag = p.stem.split("-t")[0]
            names = render(p, shots, tag)
            print(p.name, len(names), "slides", contact(shots, tag, names))
        return 0
    import documents_journeys as dj

    out = Path(a.out) / a.label
    out.mkdir(parents=True, exist_ok=True)
    # the runner's sandbox user must reach its folder and LibreOffice must store there: a world-readable temporary
    # folder, as tests/test_deckcode.py (under the repository, the render's PDF could not be stored: after 1)
    work = Path(tempfile.mkdtemp(prefix="bird-deck-runner-"))
    work.chmod(0o755)
    proc, url, token = dj.start_runner(work)
    os.environ.update({"BIRD_RUNNER_URL": url, "BIRD_RUNNER_TOKEN": token})
    # one shared slot (as documents_journeys --shared-slot): a queued side call does not hand the turn to the fallback
    from birds.harness import guard as _guard
    from birds.harness import models as _models
    from birds.harness import reflexion as _reflexion
    from birds.harness import selfcheck as _selfcheck

    _models.FALLBACK_KINDS = _models.FALLBACK_KINDS - {"timeout"}
    _reflexion.decide.__kwdefaults__["budget"] = 30.0
    _selfcheck.BUDGET_S = 40.0
    _log = _guard.Audit.log

    def log(self, event, _orig=_log, **kw):
        if event == "run":
            dj.RUNS.seen.append(dict(kw))
        return _orig(self, event, **kw)

    _guard.Audit.log = log
    # this machine has no web: the Eiffel encyclopedia summary is served from its recording when the real call fails
    # (the same recorded lead as scripts/documents_journeys.py, never used when the real call answers)
    from birds.harness.tools.opendata import http as _od

    _get = _od.get
    rec = json.loads((ROOT / "evals/office_edit/fixtures/encyclopedia_tour_eiffel.json").read_text("utf-8"))

    def get(ctx, u, _orig=_get, **kw):
        try:
            return _orig(ctx, u, **kw)
        except Exception:
            if rec["match"] in u.lower().replace("%20", "_"):
                dj.RECORDED.append(u)
                return dict(rec["answer"])
            raise

    _od.get = get
    from fastapi.testclient import TestClient

    from birds.web.entry import create_app_from_env

    only = {x for x in a.only.split(",") if x}
    cases = json.loads(CASES.read_text("utf-8"))["cases"]
    report = {"label": a.label, "model": os.environ.get("BIRD_MODEL_EVAL"), "decks": []}
    try:
        with TestClient(create_app_from_env()) as client:
            for case in cases:
                if only and case["id"] not in only:
                    continue
                page = dj.Page({"id": case["id"]})
                try:
                    row = dj.run_turn(client, page, {"ask": case["ask"]}, out, f"{case['id']}-t1")
                except Exception as e:  # noqa: BLE001 - a crash is a result
                    row = {"ask": case["ask"], "crash": repr(e)[:400]}
                p = out / f"{case['id']}-t1.pptx"
                if p.exists():
                    row["deck"] = deck_facts(p.read_bytes())
                    names = render(p, shots, case["id"])
                    row["shots"], row["sheet"] = names, contact(shots, case["id"], names)
                row.pop("facts", None)
                report["decks"].append({"id": case["id"], **row})
                print(case["id"], row.get("seconds"), "s steps", [s for s, _ in row.get("steps") or []],
                      "slides", (row.get("deck") or {}).get("slides"), row.get("error") or row.get("crash") or "",
                      flush=True)  # fmt: skip
    finally:
        proc.kill()
    (out / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    print("->", out / "report.json")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
