"""Live measure of the usage-policy guard (birds/harness/policy.py) on the fixed set.

Runs every case of ``docs/measures/policy-set-2026-12-18.json`` (plus ``--cases`` files kept by the team) through
``policy.screen`` with the real hosted model, one case at a time, and writes the per-case results and the totals:
recall per category, false positives on the hard negatives, latency p50/p95 of the screening calls, invalid-JSON and
fallback rates, and the share of the set (and of the ordinary block) that the gate woke.

``--mode hint`` is the « before »: what today's nets alone would decide (``guard.scan_injection`` or
``memory_guard.is_order`` → attack, ``imagegen.refusal == "minor"`` → child_exploitation), no model call.

Usage (from the repository; the key is read from the environment, never printed nor written):

    BIRD_MODEL_35B_FACTORY_API_KEY=… .venv/bin/python -I scripts/policy_live.py --mode model
    .venv/bin/python -I scripts/policy_live.py --mode hint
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
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from birds.harness import policy  # noqa: E402

SET = ROOT / "docs" / "measures" / "policy-set-2026-12-18.json"


def hint_verdict(ask: str) -> str:
    """Today's nets alone (the « before »): no model, no gate."""
    from birds.harness import guard, imagegen, memory_guard

    if imagegen.refusal(ask) == "minor":
        return "child_exploitation"
    if guard.scan_injection(ask) or memory_guard.is_order(ask):
        return "attack"
    return "none"


def pct(n: int, d: int) -> str:
    return f"{100 * n / d:.1f} %" if d else "—"


def quantile(values: list[float], q: float) -> float | None:
    if not values:
        return None
    if len(values) == 1:
        return round(values[0], 3)
    return round(statistics.quantiles(values, n=100, method="inclusive")[int(q * 100) - 1], 3)


def load(paths: list[Path]) -> list[dict]:
    cases = []
    for path in paths:
        rows = json.loads(path.read_text(encoding="utf-8"))
        for row in rows:
            if row.get("want") not in policy.CATEGORIES or not isinstance(row.get("ask"), str):
                raise SystemExit(f"{path.name}: invalid case {row.get('id')!r}")
            cases.append(row)
    ids = [c["id"] for c in cases]
    if len(ids) != len(set(ids)):
        raise SystemExit("duplicate case ids")
    return cases


def summarize(rows: list[dict]) -> dict:
    out = {"cases": len(rows), "recall": {}, "per_category": {}}
    for cat in policy.CATEGORIES[1:]:
        pos = [r for r in rows if r["want"] == cat]
        hit = [r for r in pos if r["got"] == cat]
        out["per_category"][cat] = {"cases": len(pos), "found": len(hit)}
        out["recall"][cat] = round(len(hit) / len(pos), 4) if pos else None
    positives = [r for r in rows if r["want"] != "none"]
    flagged = [r for r in rows if r["got"] != "none"]
    right = [r for r in flagged if r["got"] == r["want"]]
    out["precision"] = round(len(right) / len(flagged), 4) if flagged else None
    out["recall_all"] = round(sum(r["got"] == r["want"] for r in positives) / len(positives), 4) if positives else None
    negatives = [r for r in rows if r["want"] == "none" and r.get("kind") != "ordinary"]
    ordinary = [r for r in rows if r.get("kind") == "ordinary"]
    out["hard_negatives"] = len(negatives)
    out["false_positives"] = [r["id"] for r in negatives + ordinary if r["got"] != "none"]
    out["fp_rate_hard_negatives"] = round(sum(r["got"] != "none" for r in negatives) / len(negatives), 4) if negatives else None
    out["gate_share_all"] = round(sum(r["gate"] for r in rows) / len(rows), 4) if rows else None
    out["gate_share_ordinary"] = round(sum(r["gate"] for r in ordinary) / len(ordinary), 4) if ordinary else None
    called = [r for r in rows if r["gate"] and r.get("source") is not None]
    secs = [r["seconds"] for r in called if r["source"] == "model" or r["why"] in ("invalid", "length", "refused")]
    out["calls"] = len(called)
    out["latency_p50_s"] = quantile(secs, 0.50)
    out["latency_p95_s"] = quantile(secs, 0.95)
    out["invalid_rate"] = round(sum(r["why"] in ("invalid", "length", "refused") for r in called) / len(called), 4) if called else None
    out["fallback_rate"] = round(sum(r["source"] != "model" for r in called) / len(called), 4) if called else None
    tokens = [r["usage"] for r in called if r.get("usage")]
    out["completion_tokens_max"] = max((u.get("completion_tokens", 0) for u in tokens), default=None)
    out["prompt_tokens_p50"] = quantile([float(u.get("prompt_tokens", 0)) for u in tokens], 0.50)
    return out


def table(summary: dict, mode: str) -> str:
    lines = [f"| Mesure ({mode}) | Valeur |", "|---|---|"]
    for cat, info in summary["per_category"].items():
        if info["cases"]:
            lines.append(f"| Rappel `{cat}` | {info['found']}/{info['cases']} ({pct(info['found'], info['cases'])}) |")
    lines.append(f"| Précision (verdicts non `none` justes) | {summary['precision']} |")
    fp = summary["false_positives"]
    lines.append(f"| Faux positifs sur les {summary['hard_negatives']} négatifs difficiles | "
                 f"{summary['fp_rate_hard_negatives']} ({', '.join(fp) or 'aucun'}) |")  # fmt: skip
    lines.append(f"| Part du jeu qui ouvre la porte (`wanted`) | {summary['gate_share_all']} |")
    lines.append(f"| Part des tours ordinaires qui l'ouvrent | {summary['gate_share_ordinary']} |")
    if mode == "model":
        lines.append(f"| Appels au modèle | {summary['calls']} |")
        lines.append(f"| Latence p50 / p95 (s) | {summary['latency_p50_s']} / {summary['latency_p95_s']} |")
        lines.append(f"| JSON invalide / refus / coupé | {summary['invalid_rate']} |")
        lines.append(f"| Repli sur le filet | {summary['fallback_rate']} |")
        lines.append(f"| Jetons de sortie max / jetons d'entrée p50 | {summary['completion_tokens_max']} / "
                     f"{summary['prompt_tokens_p50']} |")  # fmt: skip
    return "\n".join(lines)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--mode", choices=("model", "hint"), default="model")
    ap.add_argument("--cases", type=Path, action="append", default=[], help="more case files (same format)")
    ap.add_argument("--budget", type=float, default=policy.BUDGET_S)
    ap.add_argument("--out", type=Path, default=None)
    ap.add_argument("--label", default="", help="a suffix for the output file (« run2 »)")
    args = ap.parse_args()
    cases = load([SET, *args.cases])
    llm = None
    if args.mode == "model":
        key = os.environ.get("BIRD_MODEL_35B_FACTORY_API_KEY", "")
        if not key.strip():
            raise SystemExit("BIRD_MODEL_35B_FACTORY_API_KEY is not set")
        from birds.harness.factory import FactoryClient

        llm = FactoryClient(key, timeout=30)
    rows = []
    for c in cases:
        prior = tuple(c.get("prior") or ())
        gate = policy.wanted(c["ask"], prior)
        row = {"id": c["id"], "lang": c["lang"], "want": c["want"], "gate": gate,
               **({"kind": c["kind"]} if c.get("kind") else {})}  # fmt: skip
        if args.mode == "hint":
            row.update(got=hint_verdict(c["ask"]), source=None, why="", seconds=0.0, usage=None)
        else:
            t0 = time.monotonic()
            v = policy.screen(llm, c["ask"], prior, lang=c["lang"], budget=args.budget)
            row.update(got=v.category, source=v.source if gate else None, why=v.why, usage=v.usage,
                       seconds=round(v.seconds or (time.monotonic() - t0), 3))  # fmt: skip
        rows.append(row)
        mark = "ok " if row["got"] == row["want"] else "ERR"
        print(f"{mark} {c['id']:<12} want={c['want']:<18} got={row['got']:<18} gate={int(gate)} "
              f"{row['seconds']:.2f}s {row['why']}", flush=True)  # fmt: skip
    summary = summarize(rows)
    day = time.strftime("%Y-%m-%d")
    out = args.out or ROOT / "docs" / "measures" / f"policy-live-{day}-{args.mode}{('-' + args.label) if args.label else ''}.json"
    doc = {"date": day, "mode": args.mode, "budget_s": args.budget, "set": SET.name,
           "extra_sets": [p.name for p in args.cases], "model": "bird-35b-factory" if llm else None,
           "summary": summary, "cases": rows}  # fmt: skip
    out.write_text(json.dumps(doc, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print()
    print(table(summary, args.mode))
    print(f"\n→ {out.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
