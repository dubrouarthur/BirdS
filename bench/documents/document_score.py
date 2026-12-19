"""Score a local, matched panel of external harness trials (Python 3.11+).

Keep offline Bird regression checks in a separate report. Freeze the manifest
{family: [task, ...]} and setup ID before collecting attempts. The ID must bind
model, provider, effort, budget, evaluator, environment and task versions.
This program checks labels and coverage. Only the experimenter can verify
run independence, metering and whether the setup really stayed fixed.

Use one JSON object per line. All fields are required. Metrics may be null.
Rates are fractions. The 0–100 index is relative to the submitted candidates.
This is an independent analysis, not an official Harness Hub result.
"""
from __future__ import annotations

import argparse
import json
import math
import random
import statistics
from collections import Counter, defaultdict
from itertools import combinations
from pathlib import Path

COUNTS = ("calls", "input_tokens", "output_tokens")
METRICS = ("cost_usd", "agent_s", "model_s", *COUNTS)
LABELS = ("candidate", "setup", "family", "task")
FIELDS = frozenset((*LABELS, "attempt", "outcome", *METRICS))
WEIGHTS = range(0, 101, 10)
DRAWS = 2000
SEED = 173


def _unique(items):
    result = {}
    for key, value in items:
        if key in result:
            raise ValueError("duplicate JSON key")
        result[key] = value
    return result


def _parse(text):
    return json.loads(text, object_pairs_hook=_unique)


def _label(value):
    return (isinstance(value, str) and value.isprintable()
            and 0 < len(value) <= 512 and value == value.strip())


def _tasks(manifest):
    if not isinstance(manifest, dict) or not manifest:
        raise ValueError("manifest must map families to nonempty task lists")
    for family, tasks in manifest.items():
        if not (_label(family) and isinstance(tasks, list) and tasks
                and all(map(_label, tasks)) and len(set(tasks)) == len(tasks)):
            raise ValueError("invalid family or task list in manifest")
    return {f: tuple(sorted(manifest[f])) for f in sorted(manifest)}


def _validate(row, allowed):
    if not isinstance(row, dict) or row.keys() != FIELDS:
        raise ValueError("expected exactly " + ", ".join(sorted(FIELDS)))
    if not all(_label(row[k]) for k in LABELS):
        raise ValueError("invalid identifier")
    if (row["family"], row["task"]) not in allowed:
        raise ValueError("task outside manifest")
    if type(row["attempt"]) is not int or row["attempt"] not in (1, 2, 3):
        raise ValueError("attempt must be an integer from 1 to 3")
    if row["outcome"] not in ("pass", "fail", "infra", "cancelled"):
        raise ValueError("invalid outcome")
    for key in METRICS:
        x = row[key]
        if x is None:
            continue
        if (type(x) not in (int, float) or not 0 <= x < 2**53
                or (key in COUNTS and type(x) is not int)):
            raise ValueError(f"invalid {key}")


def _total(rows, field):
    values = [r[field] for r in rows]
    if not rows or None in values:
        return None
    return sum(values) if field in COUNTS else math.fsum(values)


def _divide(total, n):
    return total / n if n and total is not None else None


def _summary(records, manifest):
    """Report observed spend for all outcomes and means on scored trials only."""
    rows = [records[k] for k in sorted(records)]
    counts = Counter(r["outcome"] for r in rows)
    scored = [r for r in rows if r["outcome"] in ("pass", "fail")]
    n = len(scored)
    expected = 3 * sum(map(len, manifest.values()))
    totals = {key: _total(scored, key) for key in METRICS}
    totals["tokens"] = (None if None in (totals["input_tokens"], totals["output_tokens"])
                        else totals["input_tokens"] + totals["output_tokens"])
    summary = {
        "n_trials": len(rows), "n_missing": expected - len(rows),
        "n_scored": n, "n_pass": counts["pass"], "n_fail": counts["fail"],
        "n_infra": counts["infra"], "n_cancelled": counts["cancelled"],
        "n_unpriced": sum(r["cost_usd"] is None for r in rows),
        "n_zero_cost": sum(r["cost_usd"] == 0 for r in rows),
        "cost_usd": _total(rows, "cost_usd"),
        "cost_per_trial": _divide(totals["cost_usd"], n),
        "cost_per_solve": _divide(totals["cost_usd"], counts["pass"]),
        "complete": n == expected, "families": {},
        "macro": None, "pass^3": None, "pass@3": None,
        "overall": None, "overall_ci95": None, "macro_ci95": None,
    }
    for key in ("agent_s", "model_s", *COUNTS, "tokens"):
        summary[key + "_per_trial"] = _divide(totals[key], n)
    panel = {}
    for family, tasks in manifest.items():
        trials = [[records.get((family, task, a)) for a in range(1, 4)] for task in tasks]
        finished = [t for t in trials if all(r and r["outcome"] in ("pass", "fail") for r in t)]
        cell = {"tasks": len(tasks), "complete_tasks": len(finished),
                "rate": None, "pass^3": None, "pass@3": None}
        summary["families"][family] = cell
        if len(finished) != len(tasks):
            continue
        wins = [sum(r["outcome"] == "pass" for r in t) for t in trials]
        cell.update({"rate": sum(wins) / (3 * len(tasks)),
                     "pass^3": wins.count(3) / len(tasks),
                     "pass@3": 1 - wins.count(0) / len(tasks)})
        panel[family] = [(w, _total(t, "cost_usd")) for w, t in zip(wins, trials, strict=True)]
    if summary["complete"]:
        for key, field in (("macro", "rate"), ("pass^3", "pass^3"), ("pass@3", "pass@3")):
            summary[key] = statistics.fmean(cell[field] for cell in summary["families"].values())
    return summary, panel


def _parts(rates, prices, weight):
    best, cheapest = max(rates), min(prices)
    for rate, price in zip(rates, prices, strict=True):
        performance = rate / best if best else 0.0
        economy = cheapest / price
        yield performance * 100, economy * 100, weight * performance + (100 - weight) * economy


def _interval(values):
    bounds = statistics.quantiles([round(x, 12) for x in values], n=40, method="inclusive")
    return [bounds[0], bounds[-1]]


def _compare(candidates, panels, manifest, weight):
    """Draw the same task indices for every candidate, keeping all three trials together."""
    rng = random.Random(SEED)
    names = list(candidates)
    entries = list(candidates.values())
    parts = _parts([c["macro"] for c in entries], [c["cost_per_trial"] for c in entries], weight)
    samples = [{key: [] for key in ("macro", "overall")} for _ in names]
    for c, (performance, economy, overall) in zip(entries, parts, strict=True):
        c.update(performance=performance, economy=economy, overall=overall)
    for _ in range(DRAWS):
        selected = {f: rng.choices(range(len(tasks)), k=len(tasks)) for f, tasks in manifest.items()}
        rates, costs = [], []
        for name in names:
            scores, spent = [], []
            for family, indices in selected.items():
                observations = panels[name][family]
                scores.append(sum(observations[i][0] for i in indices) / (3 * len(indices)))
                spent.append(math.fsum(observations[i][1] for i in indices))
            rates.append(statistics.fmean(scores))
            costs.append(math.fsum(spent))  # equal denominators cancel in the ratio
        for i, (_, _, overall) in enumerate(_parts(rates, costs, weight)):
            samples[i]["macro"].append(rates[i])
            samples[i]["overall"].append(overall)
    for result, sample in zip(entries, samples, strict=True):
        for key, draws in sample.items():
            result[key + "_ci95"] = _interval(draws)
    pairs = []
    for i, j in combinations(range(len(names)), 2):
        pair = {"left": names[i], "right": names[j]}
        for key in ("macro", "overall"):
            pair[key + "_delta"] = entries[i][key] - entries[j][key]
            lo, hi = _interval(a - b for a, b in zip(samples[i][key], samples[j][key], strict=True))
            pair[key + "_delta_ci95"] = [lo, hi]
            pair[key + "_includes_zero"] = lo <= 0 <= hi
        pairs.append(pair)
    return pairs


def score(rows, manifest, weight=70):
    """Return descriptive diagnostics even when a panel cannot be compared."""
    if type(weight) is not int or weight not in WEIGHTS:
        raise ValueError("weight must be 0 to 100 in steps of 10")
    tasks = _tasks(manifest)
    allowed = {(f, t) for f in tasks for t in tasks[f]}
    records = defaultdict(dict)
    setup = None
    for line, row in enumerate(rows, 1):
        try:
            _validate(row, allowed)
            if setup is not None and row["setup"] != setup:
                raise ValueError("multiple setups")
            setup = row["setup"]
            attempts = records[row["candidate"]]
            key = row["family"], row["task"], row["attempt"]
            if key in attempts:
                raise ValueError("duplicate attempt")
            attempts[key] = row
        except ValueError as exc:
            raise ValueError(f"row {line}: {exc}") from exc
    if not records:
        raise ValueError("no trials")
    candidates, panels = {}, {}
    reasons = ["need_two_candidates"] if len(records) < 2 else []
    for name in sorted(records):
        c, panels[name] = _summary(records[name], tasks)
        candidates[name] = c
        for issue in ("missing", "infra", "cancelled", "unpriced", "zero_cost"):
            if c["n_" + issue] and issue not in reasons:
                reasons.append(issue)
    pairs = [] if reasons else _compare(candidates, panels, tasks, weight)
    return {"scope": "external_harness_trials", "setup": setup, "weight": weight,
            "eligible": not reasons, "reasons": reasons, "candidates": candidates,
            "bootstrap": {"seed": SEED, "draws": DRAWS if pairs else 0,
                          "unit": "paired_tasks_within_family"},
            "comparisons": pairs}


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--input", type=Path, required=True, help="UTF-8 trial JSONL")
    cli.add_argument("--manifest", type=Path, required=True, help="frozen JSON family → task lists")
    cli.add_argument("--weight", type=int, choices=WEIGHTS, default=70, help="performance %% (default 70)")
    args = cli.parse_args(argv)
    try:
        manifest = _parse(args.manifest.read_text(encoding="utf-8"))
        with args.input.open(encoding="utf-8") as file:
            report = score((_parse(line) for line in file), manifest, args.weight)
        print(json.dumps(report, allow_nan=False, sort_keys=True, indent=2))
    except (OSError, ValueError, RecursionError, OverflowError) as exc:
        cli.error(str(exc))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
