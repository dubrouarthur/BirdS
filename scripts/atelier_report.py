"""Summarise a single export of Bird's atelier_turn and engine_relay JSON lines.

Run offline with python -I scripts/atelier_report.py < turns.jsonl. Use raw events,
not provider log envelopes. Never combine overlapping exports. Relay requests are
generations, not completed tasks. Never retain or join machine or turn identifiers.

success_ms uses the relay's clock, not the UI's. waited includes admission, request
preparation and slot acquisition. ttft may be reasoning. first_content is text from
the upstream. tool_ready is when the entire batch can be released to the CLI.
tool_assembly measures the interval from its first fragment through validation,
not tool execution. Signals count requests with a retry or a read-cycle advisory,
not attempts or successful repairs. work-docs includes chat documents and MS365.
"""
import json
import sys
from collections import Counter
from statistics import median

OUTCOMES = ("completed", "partial", "failed", "fallback", "cancelled")
FAMILIES = ("file_read", "file_write", "file_search", "shell", "web", "browser", "task", "plan", "unknown")
CAUSES = ("failed", "nonzero_exit", "timeout", "missing_result", "denied", "cancelled")
FALLBACKS = ("cap", "fleet", "unavailable", "confirmation", "untrusted", "no_relay", "no_store", "no_manager",
             "not_ready", "unverified", "isolation", "relay_version", "background", "backoff", "time_left",
             "timeout", "provider", "store", "sync", "runner", "upload")
PARTIALS = ("tool_error", "page_issue", "partial_save", "open_plan", "unverified", "recovered", "office_incomplete",
            "office_quality_warning")
MODES = ("agent", "work-code", "work-docs", "studio", "atelier", "chat")
RELAY_TIMES = ("total", "admit", "waited", "ttft", "after_slot", "first_content", "first_tool", "tool_ready", "tool_assembly")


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


def _failure(row):
    status, reason = row["status"], row.get("refused")
    if status == 429:
        if row.get("upstream_status") == 429:
            return "upstream_busy"
        if reason in ("tokens_per_hour", "tokens_per_day", "requests_per_minute"):
            return "quota"
        return "slot_busy" if reason == "busy" else "other"
    if status == 499:
        return "client_closed"
    return _label(reason, ("timeout", "upstream_incomplete", "upstream_error", "upstream_auth",
                           "upstream_unreachable", "revoked", "expired"))


def _relay(row, groups):
    status, total = row.get("status"), row.get("ms")
    if type(status) is not int or (status != 200 and not 400 <= status < 600):
        return False
    # A refused slot can be logged without a total. A completed call always has one.
    if status == 200 and (type(total) is not int or not 0 <= total < 86_400_000):
        return False
    mode = _label(row.get("k"), MODES)
    if mode not in groups:
        groups[mode] = {"requests": 0, "ok": 0, "errors": Counter(), "error_waited_ms": {}, "signals": Counter(),
                        "success_ms": {name: [] for name in RELAY_TIMES}}
    group = groups[mode]
    group["requests"] += 1
    for key in ("slot_retries", "upstream_retries", "read_cycle"):
        if type(row.get(key)) is int and row[key] > 0:
            group["signals"][key] += 1
    if status != 200:
        failure = _failure(row)
        group["errors"][failure] += 1
        waited = row.get("waited_ms")
        if type(waited) is int and 0 <= waited < 86_400_000:
            group["error_waited_ms"].setdefault(failure, []).append(waited)
        return True
    group["ok"] += 1
    times = group["success_ms"]
    times["total"].append(total)

    def observe(name, earliest=0):
        value = row.get(name + "_ms")
        if type(value) is int and earliest <= value <= total:
            times[name].append(value)
            return value

    observe("admit")
    waited = observe("waited")
    if row.get("stream") is True:
        first = observe("ttft", waited or 0)
        if first is not None and waited is not None:
            # Includes transport and possible upstream retries. Not a GPU compute time.
            times["after_slot"].append(first - waited)
        floor = first or waited or 0
        observe("first_content", floor)
        fragment = observe("first_tool", floor)
        if type(row.get("n_tool_calls")) is int and row["n_tool_calls"] > 0:
            ready = observe("tool_ready", fragment if fragment is not None else floor)
            if fragment is not None and ready is not None:
                # Subtract within this request, never across rate-limited or legacy rows.
                times["tool_assembly"].append(ready - fragment)
    return True


def summarize(lines):
    durations = {outcome: [] for outcome in OUTCOMES}
    by_flow, relay = {}, {}
    fallbacks, partials, tools = Counter(), Counter(), Counter()
    repairs, interruptions = Counter(), Counter()
    skipped = with_commit = 0
    for line in lines:
        try:
            row = json.loads(line)
        except (ValueError, RecursionError):
            skipped += 1
            continue
        if isinstance(row, dict) and row.get("event") == "engine_relay":
            if not _relay(row, relay):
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
        if outcome in ("partial", "failed"):
            stage = row.get("stage")
            interruptions[stage if _flow(stage) != "unknown" else "unknown"] += 1
        with_commit += commits > 0
        # A draft recheck and a completed publication are distinct measures.
        repair = row.get("preview_repair")
        if _flow(row.get("stage")) == "project" and repair in ("pending", "rechecked"):
            repairs[repair] += 1
            if repair == "rechecked" and outcome == "completed" and commits:
                repairs["rechecked_and_published"] += 1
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
    for group in relay.values():
        for key in ("success_ms", "error_waited_ms"):
            group[key] = {name: _times(values) for name, values in group[key].items()}
    return {"events": sum(map(len, durations.values())), "ignored_lines": skipped, "turns_with_commit": with_commit,
            "relay": {"events": sum(group["requests"] for group in relay.values()), "by_mode": relay},
            "draft_repairs": dict(repairs), "partial_or_failed_by_stage": dict(interruptions),
            "outcomes_ms": {k: _times(v) for k, v in durations.items()},
            "by_flow_ms": {flow: {k: _times(v) for k, v in groups.items()} for flow, groups in by_flow.items()},
            "fallback": dict(fallbacks), "partial": dict(partials), "tool_incidents": dict(tools)}


if __name__ == "__main__":
    result = summarize(sys.stdin)
    print(json.dumps(result, indent=2, sort_keys=True))
    sys.exit(0 if result["events"] or result["relay"]["events"] else 1)
