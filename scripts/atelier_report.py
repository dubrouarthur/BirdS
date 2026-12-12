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
FALLBACKS = ("cap", "fleet", "unavailable", "confirmation", "untrusted", "no_relay", "no_store", "no_manager",
             "not_ready", "unverified", "isolation", "relay_version", "background", "backoff", "time_left",
             "timeout", "provider", "store", "sync", "runner", "upload")
PARTIALS = ("tool_error", "page_issue", "partial_save", "open_plan", "office_incomplete", "office_quality_warning")


def _flow(stage):
    if stage in ("office_init", "office_machine", "office_session", "office_cli", "office_collect"):
        return "office"
    if stage in ("policy", "owner", "budget", "relay", "configuration", "machine", "health", "isolation",
                 "runner", "engine", "session", "prepare", "upload", "launch", "poll", "finish", "recover",
                 "page", "finished"):
        return "project"
    return "unknown"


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
    by_flow = {}
    fallbacks, partials, tools = Counter(), Counter(), Counter()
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
        by_flow.setdefault(_flow(row.get("stage")), {}).setdefault(outcome, []).append(ms)
        with_commit += commits > 0
        reason = row.get("reason")
        if outcome == "fallback":
            fallbacks[_label(reason, FALLBACKS)] += 1
        elif outcome == "partial":
            partials[_label(reason, PARTIALS)] += 1
        if "tool_cause" in row:
            family = _label(row.get("tool_family"), FAMILIES)
            cause = _label(row["tool_cause"], CAUSES)
            tools[f"{family}.{cause}"] += 1
        elif reason == "tool_error":
            tools["unknown.unknown"] += 1  # Older exports have no tool breakdown.
    return {"events": sum(map(len, durations.values())), "ignored_lines": skipped, "turns_with_commit": with_commit,
            "outcomes_ms": {k: _times(v) for k, v in durations.items()},
            "by_flow_ms": {flow: {k: _times(v) for k, v in groups.items()} for flow, groups in by_flow.items()},
            "fallback": dict(fallbacks), "partial": dict(partials), "tool_incidents": dict(tools)}


if __name__ == "__main__":
    result = summarize(sys.stdin)
    print(json.dumps(result, indent=2, sort_keys=True))
    sys.exit(0 if result["events"] else 1)
