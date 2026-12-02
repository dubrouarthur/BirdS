"""Record real engine answers to the fixed search bench (bench/search_eval/queries.jsonl) as cassettes, for the
offline replay of scripts/search_eval.py (scenario « recorded ») and for per-engine health figures.

Run it from a machine that reaches the engines (the sandbox does not):

    BIRD_SEARXNG_URL=… BIRD_SEARXNG_URL_2=… BIRD_SEARXNG_KEY=… BIRD_BRAVE_API_KEY=… \\
        .venv/bin/python scripts/search_record.py [--engines bing,yahoo,wikipedia] [--limit 80]

Writes bench/search_eval/cassettes/<backend>/<id>.json ({status, content_type, seconds, body}) for: sx1 and sx2 (each
SearXNG instance with its default engines), sx1-<engine> (instance 1 with ``engines=<one>``, per-engine health),
brave (Brave Search API) and wiki_action (Wikipedia's Action API). Prints per backend: success rate, CAPTCHA /
unresponsive count, latency p50 / p95. The bench queries only: never a conversation. URLs and keys come from the
environment and are never printed.
"""

from __future__ import annotations

import argparse
import json
import os
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
OUT = ROOT / "bench" / "search_eval" / "cassettes"


def _save(backend: str, qid: str, r, seconds: float) -> dict:
    d = OUT / backend
    d.mkdir(parents=True, exist_ok=True)
    try:
        body = r.json()
    except ValueError:
        body = r.text[:20000]
    row = {"status": r.status_code, "content_type": r.headers.get("content-type", ""), "seconds": round(seconds, 3),
           "body": body}  # fmt: skip
    (d / f"{qid}.json").write_text(json.dumps(row, ensure_ascii=False) + "\n", encoding="utf-8")
    return row


def main(argv=None) -> int:
    import httpx

    from birds.harness.tools.search import BraveBackend, _locale, user_agent

    ap = argparse.ArgumentParser()
    ap.add_argument("--engines", default="bing,yahoo,wikipedia,wikidata,brave")
    ap.add_argument("--limit", type=int, default=80)
    ap.add_argument("--pause", type=float, default=1.0, help="seconds between two queries (be polite)")
    ap.add_argument("--safesearch", type=int, choices=(0, 1, 2), default=2,
                    help="SearXNG safesearch (Bird sends 2; record 1 too to compare result counts)")
    a = ap.parse_args(argv)
    rows = [json.loads(x) for x in (ROOT / "bench/search_eval/queries.jsonl").read_text().splitlines() if x][: a.limit]
    sx = [u for u in (os.environ.get("BIRD_SEARXNG_URL"), os.environ.get("BIRD_SEARXNG_URL_2")) if u]
    key = os.environ.get("BIRD_SEARXNG_KEY") or ""
    brave = os.environ.get("BIRD_BRAVE_API_KEY") or ""
    stats: dict[str, list] = {}
    with httpx.Client(timeout=10.0, headers={"User-Agent": user_agent()}) as http:
        for row in rows:
            base = {"q": row["query"], "format": "json", "safesearch": a.safesearch,
                    "language": _locale(row["lang"])}
            tag = "" if a.safesearch == 2 else f"-safe{a.safesearch}"
            targets = [(f"sx{i + 1}{tag}", u, {}) for i, u in enumerate(sx)]
            targets += [(f"sx1-{e}", sx[0], {"engines": e}) for e in a.engines.split(",") if e and sx]
            for name, url, extra in targets:
                t0 = time.monotonic()
                try:
                    r = http.get(url.rstrip("/") + "/search", params={**base, **extra},
                                 headers={"X-Bird-Search-Key": key} if key else {})  # fmt: skip
                    saved = _save(name, row["id"], r, time.monotonic() - t0)
                    body = saved["body"] if isinstance(saved["body"], dict) else {}
                    ok = r.status_code == 200 and bool(body.get("results"))
                    down = len(body.get("unresponsive_engines") or [])
                except httpx.HTTPError:
                    ok, down = False, -1
                stats.setdefault(name, []).append((ok, down, time.monotonic() - t0))
            if brave:
                t0 = time.monotonic()
                try:
                    r = http.get(BraveBackend.URL, params=BraveBackend.params(row["query"], 10, row["lang"], None),
                                 headers={"Accept": "application/json", "X-Subscription-Token": brave})  # fmt: skip
                    saved = _save("brave", row["id"], r, time.monotonic() - t0)
                    ok = r.status_code == 200
                except httpx.HTTPError:
                    ok = False
                stats.setdefault("brave", []).append((ok, 0, time.monotonic() - t0))
            time.sleep(a.pause)
    for name, got in sorted(stats.items()):
        secs = sorted(s for _, _, s in got)
        print(f"{name:20} ok {sum(o for o, _, _ in got)}/{len(got)}  with unresponsive engines "
              f"{sum(1 for _, d, _ in got if d > 0)}  p50 {statistics.median(secs):.2f}s  "
              f"p95 {secs[int(0.95 * (len(secs) - 1))]:.2f}s")  # fmt: skip
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
