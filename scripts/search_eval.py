"""The fixed web-search bench: 81 queries (bench/search_eval/queries.jsonl) through Bird's real search chain and
web_search tool, against a simulated engine world (tests/support/search_sim.py) with injected outages. No network.

Run: .venv/bin/python scripts/search_eval.py [--out docs/measures/search-eval-<date>-after.json] [--only prod,...]

Per scenario: answered (≥ 1 result), useful@5 (an expected keyword in a top-5 title or snippet AND an expected
domain among the top 5), distinct domains in the top 5, engine-link leak (a search engine's own page among the top
5), dated share (top-5 results with a date), simulated latency p50 / p95, the backend that answered, fallbacks taken.
When recorded cassettes exist (scripts/search_record.py), the « recorded » scenario replays them.
"""

from __future__ import annotations

import argparse
import json
import os
import statistics
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

import httpx  # noqa: E402
from support import search_sim as sim  # noqa: E402


def _reset() -> None:
    from birds.harness import geo, wikimedia
    from birds.harness.tools import search as S

    S._DEGRADED.clear()
    for name in ("reset_state",):
        fn = getattr(S, name, None)
        if callable(fn):
            fn()
    wikimedia.reset()
    geo.POLICY.reset()


def _breakers() -> list[dict]:
    from birds.harness.tools import search_budget as B

    return B.BREAKERS.snapshot()


def _host(url: str) -> str:
    from urllib.parse import urlsplit

    h = (urlsplit(url).hostname or "").lower()
    return h[4:] if h.startswith("www.") else h


def _in(host: str, domains) -> bool:
    return any(host == d or host.endswith("." + d) for d in domains)


def _fold(text: str) -> str:
    import unicodedata

    return "".join(c for c in unicodedata.normalize("NFD", text.lower()) if unicodedata.category(c) != "Mn")


def one(row: dict, world, args_extra: dict) -> dict:
    from birds.harness import guard
    from birds.harness.tools import search as S
    from birds.harness.tools import web as W

    http = httpx.Client(transport=httpx.MockTransport(world.handler))
    search = S.make_search(sim.config(), http)
    ctx = sim.context(search, row)
    args = {"query": row["query"], "max_results": 5}
    if args_extra.get("recency") and row["recency"] != "none":
        args["recency"] = row["recency"]
    t0 = sim.vclock()
    error = None
    try:
        W.web_search(args, ctx)
    except guard.ToolError as e:
        error = str(e)[:200]
    except Exception as e:  # noqa: BLE001 - a crash is a result of the bench
        error = f"CRASH {type(e).__name__}"
    seconds = sim.vclock() - t0
    info = dict(ctx.step_info or {})
    top = info.pop("results", None) or []
    hosts = [_host(r["url"]) for r in top]
    kw = [_fold(k) for k in row["keywords"]]
    text = [_fold(r["title"] + " " + r["snippet"]) for r in top]
    has_kw = any(k in t for t in text for k in kw)
    has_dom = any(_in(h, row["good_domains"]) for h in hosts)
    return {
        "id": row["id"], "cat": row["cat"], "answered": bool(top), "useful": bool(top) and has_kw and has_dom,
        "domains": len(set(hosts)), "leak": any(_in(h, row["bad_domains"]) for h in hosts),
        "junk": any(_in(h, sim.POISON_SITES) or h.endswith(".example") for h in hosts),
        "dated": sum(1 for r in top if r.get("date")), "n": len(top), "seconds": round(seconds, 2),
        "backend": info.get("backend") or "", "fallback": bool(info.get("fallback_from")),
        "tried": [t.get("code") for t in info.get("tried") or []], "error": error,
    }  # fmt: skip


def scenario(name: str, rows: list[dict], workers: int, args_extra: dict) -> dict:
    faults, desc = sim.SCENARIOS[name] if name in sim.SCENARIOS else ({"sx1": "recorded", "sx2": "recorded",
                                                                          "brave": "recorded"}, "recorded cassettes")
    _reset()
    world = sim.World(rows, faults, sim.CASSETTES)
    env = sim.env_for(faults)
    saved = {k: os.environ.get(k) for k in env}
    os.environ.update(env)
    try:
        with ThreadPoolExecutor(workers) as pool:
            res = list(pool.map(lambda r: one(r, world, args_extra), rows))
    finally:
        for k, v in saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
    secs = sorted(r["seconds"] for r in res)
    news = [r for r in res if r["cat"] == "news" and r["n"]]
    backends: dict[str, int] = {}
    for r in res:
        backends[r["backend"] or "none"] = backends.get(r["backend"] or "none", 0) + 1
    pct = lambda k: round(100 * sum(1 for r in res if r[k]) / len(res), 1)  # noqa: E731
    return {
        "scenario": name, "description": desc, "queries": len(res), "answered_pct": pct("answered"),
        "useful5_pct": pct("useful"), "leak_pct": pct("leak"), "junk5_pct": pct("junk"),
        "distinct_domains_avg": round(statistics.mean(r["domains"] for r in res), 2),
        "dated_news_pct": round(100 * sum(r["dated"] for r in news) / max(1, sum(r["n"] for r in news)), 1),
        "p50_s": round(statistics.median(secs), 2), "p95_s": round(secs[int(0.95 * (len(secs) - 1))], 2),
        "max_s": round(secs[-1], 2), "fallback_pct": pct("fallback"), "backends": backends,
        "errors": sum(1 for r in res if r["error"]), "calls": dict(sorted(world.calls.items())),
        "breakers_open": sorted(b["backend"] for b in _breakers() if b["open"]),
        "rows": res,
    }  # fmt: skip


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path)
    ap.add_argument("--only", default="")
    ap.add_argument("--workers", type=int, default=3)
    ap.add_argument("--recency", action="store_true", help="pass the expected recency as the model would")
    ap.add_argument("--set", action="append", default=[], metavar="NAME=VALUE",
                    help="override a constant of birds.harness.tools.search_rank (threshold sweeps)")
    a = ap.parse_args(argv)
    if a.set:
        from birds.harness.tools import search_rank

        for item in a.set:
            name, _, value = item.partition("=")
            setattr(search_rank, name, type(getattr(search_rank, name))(float(value)))
    time.sleep = sim.vsleep  # Brave's polite retry and Wikipedia's Retry-After wait, in simulated time
    try:
        from birds.harness.tools import search_budget

        search_budget.CLOCK = sim.vclock
        search_budget.REAL_PER_SECOND = sim.SCALE
    except ImportError:  # the code before the budget existed
        pass
    rows = sim.load_queries()
    names = [n for n in (a.only.split(",") if a.only else sim.SCENARIOS) if n]
    if not a.only and sim.CASSETTES.is_dir() and any(sim.CASSETTES.iterdir()):
        names.append("recorded")
    out = {"date": time.strftime("%Y-%m-%d"), "scale": sim.SCALE, "recency_from_model": a.recency, "scenarios": []}
    print(f"{'scenario':16} {'ans%':>6} {'use@5':>6} {'leak%':>6} {'junk%':>6} {'dom':>5} {'dated':>6} {'p50':>6} "
          f"{'p95':>6} {'max':>6} {'fb%':>5}  calls")  # fmt: skip
    for name in names:
        s = scenario(name, rows, a.workers, {"recency": a.recency})
        out["scenarios"].append(s)
        print(f"{name:16} {s['answered_pct']:6} {s['useful5_pct']:6} {s['leak_pct']:6} {s['junk5_pct']:6} "
              f"{s['distinct_domains_avg']:5} "
              f"{s['dated_news_pct']:6} {s['p50_s']:6} {s['p95_s']:6} {s['max_s']:6} {s['fallback_pct']:5}  "
              f"{s['calls']} open={s['breakers_open']}")  # fmt: skip
    if a.out:
        a.out.parent.mkdir(parents=True, exist_ok=True)
        a.out.write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        print(f"→ {a.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
