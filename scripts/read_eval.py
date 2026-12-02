"""The fixed read_page bench (bench/read_eval/pages.py): 25 pages through the real read_page and egress guard, served
by httpx.MockTransport (no network). Prints, per kind, what a person would notice: text read or not, mojibake
(« Ã© », U+FFFD), the expected phrase present, the date and the title found; and for JavaScript shells, cookie walls
and scanned PDFs, whether the model gets an explicit « unreadable » message instead of noise.

Run: .venv/bin/python scripts/read_eval.py [--out docs/measures/read-eval-<date>-after.json]
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "bench" / "read_eval"))

import httpx  # noqa: E402
import pages as P  # noqa: E402

MOJIBAKE = ("Ã©", "Ã¨", "Ã ", "Ãª", "Ã§", "â€™", "�")


def run_one(page: dict, tmp: Path) -> dict:
    from birds.harness import guard
    from birds.harness.config import Config, Context
    from birds.harness.tools import web

    def handler(req: httpx.Request) -> httpx.Response:
        return httpx.Response(200, headers=page["headers"], content=page["body"])

    guard.resolve = lambda host: ["93.184.216.34"]
    ctx = Context(config=Config(workspace=tmp), http=httpx.Client(transport=httpx.MockTransport(handler)))
    ctx.request = "lis cette page"
    ctx.last_query = page.get("query", "")  # a long page read after a search: the passages about it
    try:
        out, error = web.read_page({"url": page["url"]}, ctx), None
    except Exception as e:  # noqa: BLE001 - an error is a result of the bench
        out, error = "", f"{type(e).__name__}: {e}"[:200]
    body = out.split("\n\n", 1)[-1] if out else ""
    head = out.split("\n\n", 1)[0] if out else ""
    moj = sum(out.count(m) for m in MOJIBAKE)
    explicit = bool(error) and any(w in error.lower() for w in ("javascript", "browser", "navigateur", "cookie",
                                                                 "consent", "no text", "sans texte", "scanned"))  # fmt: skip
    kind = page["kind"]
    if kind in ("article", "pdf"):
        ok = bool(body.strip()) and len(body) >= 80 and not error
    else:  # js / consent / pdf_scan: an explicit refusal, never page noise given as content
        ok = explicit
    return {
        "id": page["id"], "kind": kind, "ok": ok, "chars": len(body), "mojibake": moj,
        "must": all(m in out for m in page["must"]) if page["must"] else None,
        "date_expected": page["date"], "date_found": bool(page["date"]) and page["date"] in head,
        "title_ok": (page["title"] in head) if page["title"] else None, "error": error,
    }  # fmt: skip


def main(argv=None) -> int:
    import tempfile

    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path)
    a = ap.parse_args(argv)
    rows = []
    with tempfile.TemporaryDirectory() as tmp:
        for page in P.pages():
            rows.append(run_one(page, Path(tmp)))
    texty = [r for r in rows if r["kind"] in ("article", "pdf")]
    dated = [r for r in rows if r["date_expected"]]
    titled = [r for r in rows if r["title_ok"] is not None]
    summary = {
        "pages": len(rows),
        "text_ok": f"{sum(r['ok'] for r in texty)}/{len(texty)}",
        "mojibake_pages": f"{sum(1 for r in rows if r['mojibake'])}/{len(rows)}",
        "expected_phrase": f"{sum(1 for r in rows if r['must'])}/{sum(1 for r in rows if r['must'] is not None)}",
        "pdf_ok": f"{sum(r['ok'] for r in rows if r['kind'] == 'pdf')}/{sum(1 for r in rows if r['kind'] == 'pdf')}",
        "unreadable_explicit": f"{sum(r['ok'] for r in rows if r['kind'] in ('js', 'consent', 'pdf_scan'))}/"
                               f"{sum(1 for r in rows if r['kind'] in ('js', 'consent', 'pdf_scan'))}",
        "date_found": f"{sum(r['date_found'] for r in dated)}/{len(dated)}",
        "title_found": f"{sum(1 for r in titled if r['title_ok'])}/{len(titled)}",
    }  # fmt: skip
    for r in rows:
        flag = "ok " if r["ok"] else "BAD"
        print(f"{flag} {r['id']:18} {r['kind']:8} chars={r['chars']:5} moj={r['mojibake']} must={r['must']} "
              f"date={r['date_found']} title={r['title_ok']} {r['error'] or ''}")  # fmt: skip
    print(json.dumps(summary, ensure_ascii=False))
    if a.out:
        a.out.parent.mkdir(parents=True, exist_ok=True)
        a.out.write_text(json.dumps({"date": time.strftime("%Y-%m-%d"), "summary": summary, "rows": rows},
                                    ensure_ascii=False, indent=1) + "\n", encoding="utf-8")  # fmt: skip
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
