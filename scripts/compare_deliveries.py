"""Blind paired comparison of the two delivery benchmarks. No files or services are opened by the scorer.

    python -I scripts/compare_deliveries.py init --trials 3 > pairs.json
    python -I scripts/compare_deliveries.py score pairs.json

Pre-register the identical model, limits and trial count before running both sides. Paste only the
local scorers' JSON into report. Record time, total cost and claims even for interrupted attempts.
A missing human review is never a pass. These descriptive results do not rank products in general.
"""
import argparse
import json
import statistics
from pathlib import Path

OFFICE, CODE = "logistique-fr-v1", "devis-fr-v1"
SIDES = ("A", "B")
OFFICE_CHECKS = frozenset("""
    exact_delivery confidentiality xlsx docx pptx source_preserved revision formulas hidden_sheet
    editable_note note_totals note_action two_slides slide_totals slide_action editable_table
""".split())
CODE_CHECKS = frozenset("""
    empty add two_lines reject_invalid discount reload remove persist_removal responsive clean
""".split())


def template(trials):
    if type(trials) is not int or not 1 <= trials <= 1000:
        raise ValueError("trials")
    return {"protocol": {"model": None, "limits": None, "trials": trials},
            "pairs": [{"case": case, "trial": trial,
                       **{side: dict.fromkeys(("state", "ms", "cost_eur_micros", "claimed_success",
                                              "review_passed", "report")) for side in SIDES}}
                      for case in (OFFICE, CODE) for trial in range(1, trials + 1)]}


def _check(group, known):
    if (not isinstance(group, dict) or not group or group.keys() - known
            or any(type(value) is not bool for value in group.values())):
        raise ValueError("checks")
    return group.keys() == known and all(group.values())


def _result(case, row):
    if (type(row["claimed_success"]) is not bool or type(row["review_passed"]) is not bool
            or any(type(row[k]) is not int or not 0 <= row[k] < 2**53 for k in ("ms", "cost_eur_micros"))):
        raise ValueError("observations")
    report = row["report"]
    if row["state"] in ("timeout", "no_delivery"):
        if report is not None or row["review_passed"]:
            raise ValueError("missing delivery")
        return False
    if row["state"] != "scored" or report["case"] != case or report["protocol_version"] != 2:
        raise ValueError("case")
    if case == OFFICE:
        checks_passed = _check(report["checks"], OFFICE_CHECKS)
    else:
        views = report["views"]
        if set(views) != {"360", "1280"}:
            raise ValueError("viewports")
        checks_passed = all([_check(v, CODE_CHECKS) for v in views.values()])
    if report["passed"] is not checks_passed:
        raise ValueError("inconsistent result")
    return checks_passed and row["review_passed"]


def _metrics(observations):
    times = sorted(row["ms"] for row, _ in observations)
    cost = sum(row["cost_eur_micros"] for row, _ in observations)
    n = len(times)
    success = sum(ok for _, ok in observations)
    false_successes = sum(row["claimed_success"] and not ok for row, ok in observations)
    return {
        "attempts": n, "accepted": success, "success_pct": round(100 * success / n, 2),
        "false_successes": false_successes, "false_success_pct": round(100 * false_successes / n, 2),
        "timeouts": sum(row["state"] == "timeout" for row, _ in observations),
        "no_delivery": sum(row["state"] == "no_delivery" for row, _ in observations),
        "median_ms": statistics.median(times), "p95_ms": times[(95 * n - 1) // 100],
        "total_eur_micros": cost, "eur_micros_per_success": round(cost / success, 2) if success else None,
    }


def compare(data):
    protocol = data["protocol"]
    for field in ("model", "limits"):
        if not isinstance(protocol[field], str) or not protocol[field].strip():
            raise ValueError("protocol")
    slots = {(p["case"], p["trial"]) for p in template(protocol["trials"])["pairs"]}
    paired = []
    for pair in data["pairs"]:
        case = pair["case"]
        if type(pair["trial"]) is not int or set(pair) != {"case", "trial", *SIDES}:
            raise ValueError("pair")
        slots.remove((case, pair["trial"]))
        paired.append((case, {s: (pair[s], _result(case, pair[s])) for s in SIDES}))
    if slots:
        raise ValueError("missing pairs")
    summary = {}
    for case in (OFFICE, CODE, "all"):
        rows = [r for key, r in paired if case in (key, "all")]
        summary[case] = {s: _metrics([r[s] for r in rows]) for s in SIDES}
        summary[case]["paired"] = {
            label: sum((r["A"][1], r["B"][1]) == result for r in rows)
            for label, result in {"only_A": (True, False), "only_B": (False, True),
                                  "both": (True, True), "neither": (False, False)}.items()
        }
    return summary


def _unique(items):
    result = dict(items)
    if len(result) != len(items):
        raise ValueError("duplicate key")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("init").add_argument("--trials", type=int, default=3)
    commands.add_parser("score").add_argument("input", type=Path)
    args = parser.parse_args()
    try:
        if args.command == "init":
            result = template(args.trials)
        else:
            result = compare(json.loads(args.input.read_text(encoding="utf-8"), object_pairs_hook=_unique))
    except (OSError, KeyError, TypeError, ValueError, RecursionError):
        parser.error("Incomplete or inconsistent paired benchmark. Check the protocol, trials, reviews and reports.")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
