"""Quality bench of SearXNG instances on Bird's fixed search bench (bench/search_eval/queries.jsonl): the 40 queries
of the news, facts, people and company categories (the set of docs/measures/searxng-quality-2026-12-02.md), sent as
Bird sends them (``format=json``, ``safesearch=2``, language fr-FR or en-US, no time_range).

Standard library only, so it runs in a Railway fork's sandbox, next to the instances (the dev sandbox does not
reach them):

    python3 scripts/searxng_bench.py --instance us=https://… --instance ams=https://… \\
        [--engines "google cse,seznam"] [--news] [--limit 40] [--pause 1] [--out rows.json]

Per instance and engine set: ok3 (at least 3 results), good@5 (an expected domain in the top 5), kw@5 (an expected
keyword in a top-5 title or snippet), p50 / p90 seconds, the unresponsive engines, and Bird's own verdict on the
answer (search_rank.quality, the function behind assess(): OK or LOW, crossed with relevance). ``--news``: the 15
news queries in SearXNG's news category (ok = at least 3 results; dated = share of results with a date). Bench
queries only, never a conversation; the instances' URLs are never printed (labels only).
"""

from __future__ import annotations

import argparse
import json
import statistics
import time
import urllib.parse
import urllib.request
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CATS = ("news", "facts", "people", "company")


def _host(url: str) -> str:
    h = (urllib.parse.urlsplit(url or "").hostname or "").lower()
    return h[4:] if h.startswith("www.") else h


def _good(row: dict, results: list[dict]) -> tuple[bool, bool]:
    top = results[:5]
    hosts = [_host(r.get("url") or "") for r in top]
    good = any(h == d or h.endswith("." + d) for h in hosts for d in row.get("good_domains") or [])
    text = " ".join(f"{r.get('title') or ''} {r.get('content') or ''}" for r in top).lower()
    kw = any(k.lower() in text for k in row.get("keywords") or [])
    return good, kw


def _quality():
    """search_rank.quality, loaded from its file: the module needs the standard library only, while the ``birds``
    package's __init__ pulls Bird's dependencies (absent from a fork's sandbox)."""
    import importlib.util

    try:
        spec = importlib.util.spec_from_file_location("bird_search_rank", ROOT / "birds/harness/tools/search_rank.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
    except Exception:  # noqa: BLE001 - the verdict is optional
        return None
    return mod.quality


def ask(url: str, row: dict, engines: str, news: bool, timeout: float) -> tuple[dict, float]:
    params = {"q": row["query"], "format": "json", "safesearch": 2,
              "language": "fr-FR" if row.get("lang", "fr") == "fr" else "en-US"}  # fmt: skip
    if engines:
        params["engines"] = engines
    if news:
        params["categories"] = "news"
    req = urllib.request.Request(url.rstrip("/") + "/search?" + urllib.parse.urlencode(params),
                                 headers={"User-Agent": "bird-searxng-bench/1", "Accept": "application/json"})  # fmt: skip
    t0 = time.monotonic()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:  # noqa: S310 - operator's own instances
            data = json.loads(r.read().decode("utf-8", "replace"))
    except Exception as e:  # noqa: BLE001 - counted as an empty answer
        data = {"results": [], "error": type(e).__name__}
    return data, time.monotonic() - t0


def _simple(results: list[dict]) -> list[dict]:
    return [{"title": x.get("title") or "", "url": x.get("url") or "", "snippet": x.get("content") or ""}
            for x in results]  # fmt: skip


def run(label: str, url: str, rows: list[dict], engines: str, news: bool, pause: float, timeout: float,
        spare: tuple[str, ...] = ()) -> dict:  # fmt: skip
    """``spare``: Bird's SearxngBackend step after the default answer (FALLBACK_ENGINES): an empty answer, or a weak
    one while engines were down, asks the spare engines that are up; the row then counts both requests' time."""
    quality = _quality()
    out = {"label": label, "engines": (engines or "default") + (" +bird" if spare else ""), "news": news, "rows": []}
    for row in rows:
        data, sec = ask(url, row, engines, news, timeout)
        results = [x for x in data.get("results") or [] if isinstance(x, dict)]
        down = [str(e[0]) for e in data.get("unresponsive_engines") or [] if isinstance(e, list) and e]
        fell = False
        if spare and down and (not results or (quality and not quality(row["query"], _simple(results), down,
                                                                       down)[0])):  # fmt: skip
            alt = ",".join(e for e in spare if e not in down)
            again, more = ask(url, row, alt, news, timeout) if alt else ({}, 0.0)
            sec += more
            if again.get("results"):
                data, fell = again, True
                results = [x for x in data.get("results") or [] if isinstance(x, dict)]
                down = sorted(set(down) | {str(e[0]) for e in data.get("unresponsive_engines") or [] if e})
        reasons = [str(e[1])[:40] for e in data.get("unresponsive_engines") or [] if isinstance(e, list) and len(e) > 1]
        good, kw = _good(row, results)
        rec = {"id": row["id"], "n": len(results), "sec": round(sec, 3), "good5": good, "kw5": kw, "down": down,
               "why": reasons, "dated": sum(1 for x in results if x.get("publishedDate")),
               "engines": sorted({e for x in results for e in x.get("engines") or []}),
               "top": [_host(x.get("url") or "") for x in results[:5]], "fallback": fell}  # fmt: skip
        if quality and results and not news:
            ok, why = quality(row["query"], _simple(results), down, rec["engines"])
            rec["verdict"], rec["verdict_why"] = ("OK" if ok else "LOW"), why
        out["rows"].append(rec)
        time.sleep(pause)
    return out


def summary(run_: dict) -> str:
    rows = run_["rows"]
    secs = sorted(r["sec"] for r in rows)
    p90 = secs[min(len(secs) - 1, int(0.9 * len(secs)))] if secs else 0
    down = Counter(e for r in rows for e in r["down"])
    head = f"{run_['label']:>6} | {run_['engines'][:34]:<34} |"
    if run_["news"]:
        dated = sum(r["dated"] for r in rows)
        total = sum(r["n"] for r in rows) or 1
        return (f"{head} news ok3 {sum(r['n'] >= 3 for r in rows)}/{len(rows)} | any {sum(r['n'] > 0 for r in rows)}"
                f" | dated {dated}/{total} | p50 {statistics.median(secs):.2f} | down {dict(down)}")  # fmt: skip
    verdict = Counter((r.get("verdict") or "empty") + ("+rel" if r["good5"] or r["kw5"] else "-junk")
                      for r in rows if r["n"])  # fmt: skip
    return (f"{head} ok3 {sum(r['n'] >= 3 for r in rows)}/{len(rows)} | good@5 {sum(r['good5'] for r in rows)} | "
            f"kw@5 {sum(r['kw5'] for r in rows)} | p50 {statistics.median(secs):.2f} p90 {p90:.2f} | "
            f"empty {sum(not r['n'] for r in rows)} | 2nd ask {sum(bool(r.get('fallback')) for r in rows)} | verdict {dict(sorted(verdict.items()))} | down {dict(down)}")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--instance", action="append", required=True, help="label=base URL (repeatable)")
    ap.add_argument("--engines", action="append", default=None, help="engines= value; repeatable; '' = default")
    ap.add_argument("--news", action="store_true", help="the 15 news queries in the news category")
    ap.add_argument("--limit", type=int, default=40)
    ap.add_argument("--pause", type=float, default=1.0, help="seconds between two queries (be polite)")
    ap.add_argument("--timeout", type=float, default=8.0)
    ap.add_argument("--spare", default="", help="Bird's fallback engines, comma-separated: emulate its second request")
    ap.add_argument("--out", default="")
    a = ap.parse_args(argv)
    spare = tuple(e.strip() for e in a.spare.split(",") if e.strip())
    rows = [json.loads(x) for x in (ROOT / "bench/search_eval/queries.jsonl").read_text().splitlines() if x]
    rows = [r for r in rows if r.get("cat") in (("news",) if a.news else CATS)][: a.limit]
    runs = []
    for inst in a.instance:
        label, _, url = inst.partition("=")
        for engines in a.engines or [""]:
            r = run(label, url, rows, engines, a.news, a.pause, a.timeout, spare)
            runs.append(r)
            print(summary(r), flush=True)
    if a.out:
        Path(a.out).write_text(json.dumps(runs, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
