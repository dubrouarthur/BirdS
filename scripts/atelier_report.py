"""Summarise one export of Bird's atelier_turn JSON lines, without copying free text.

Run offline with python -I scripts/atelier_report.py < turns.jsonl. Each line is a
turn as emitted by atelier_turn._trace, not a provider log envelope. The events
contain no stable user or turn IDs, so don't concatenate overlapping exports.
"""
import json
import sys
from collections import Counter
from statistics import median

OUTCOMES = ("completed", "partial", "failed", "fallback", "cancelled")
FAMILIES = ("file_read", "file_write", "file_search", "shell", "web", "task", "plan", "unknown")
CAUSES = ("failed", "nonzero_exit", "timeout", "missing_result", "denied", "cancelled")


def _label(value, allowed):
    return value if value in allowed else "other"


def _times(values):
    """Keep fallback latency separate and avoid high percentiles for tiny samples."""
    data = sorted(values)
    n = len(data)
    return {"n": n, "median": median(data) if n else None,
            "p95": data[(95 * n - 1) // 100] if n >= 20 else None}


def summarize(lines):
    durations = {outcome: [] for outcome in OUTCOMES}
    fallbacks, tools = Counter(), Counter()
    skipped = with_commit = 0
    for line in lines:
        try:
            row = json.loads(line)
        except (ValueError, RecursionError):
            skipped += 1
            continue
        if not isinstance(row, dict) or row.get("event") != "atelier_turn":
            skipped += 1
            continue
        outcome, ms, commits = (row.get(k) for k in ("outcome", "ms", "commits"))
        if (outcome not in OUTCOMES or type(ms) is not int or not 0 <= ms < 86_400_000
                or type(commits) is not int or commits < 0):
            skipped += 1
            continue
        durations[outcome].append(ms)
        with_commit += commits > 0
        if outcome == "fallback":
            fallbacks[_label(row.get("reason"), ("cap", "fleet", "unavailable", "confirmation", "untrusted"))] += 1
        if "tool_cause" in row:
            family = _label(row.get("tool_family"), FAMILIES)
            cause = _label(row["tool_cause"], CAUSES)
            tools[f"{family}.{cause}"] += 1
    return {"events": sum(map(len, durations.values())), "ignored_lines": skipped, "turns_with_commit": with_commit,
            "outcomes_ms": {k: _times(v) for k, v in durations.items()}, "fallback": dict(fallbacks),
            "tool_incidents": dict(tools)}


if __name__ == "__main__":
    result = summarize(sys.stdin)
    print(json.dumps(result, indent=2, sort_keys=True))
    sys.exit(0 if result["events"] else 1)
