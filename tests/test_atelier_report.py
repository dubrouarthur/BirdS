import json

from scripts.atelier_report import summarize


def event(outcome, ms=50, commits=0, **extra):
    return json.dumps(dict(event="atelier_turn", outcome=outcome, ms=ms, commits=commits, **extra))


def test_a_commit_is_not_proof_of_completion_and_fallback_has_its_own_clock():
    report = summarize([
        event("partial", 900, 2, tool_family="shell", tool_cause="nonzero_exit"),
        event("completed", 600, 1),
        event("fallback", 10, reason="cap"),
        event("fallback", 20, reason="fleet"),
    ])
    assert report["events"] == 4 and report["turns_with_commit"] == 2
    assert report["outcomes_ms"]["completed"] == {"n": 1, "median": 600, "p95": None}
    assert report["outcomes_ms"]["fallback"]["median"] == 15
    assert report["fallback"] == {"cap": 1, "fleet": 1}
    assert report["tool_incidents"] == {"shell.nonzero_exit": 1}


def test_ignore_unusable_data_and_never_repeat_untrusted_labels():
    secret = "PRIVATE TEXT"
    report = summarize([secret, "[]", "null", event("failed", True), event(["bad"]), event(secret),
                        event("fallback", reason=secret, tool_cause=secret, tool_family=secret, prompt=secret)])
    assert report["ignored_lines"] == 6 and report["events"] == 1
    assert report["tool_incidents"] == {"other.other": 1}
    assert secret not in json.dumps(report)
    assert not summarize([])["events"]


def test_percentiles_are_only_for_the_same_outcome():
    report = summarize(event("completed", ms) for ms in range(20, 0, -1))
    assert report["outcomes_ms"]["completed"] == {"n": 20, "median": 10.5, "p95": 19}
    assert report["outcomes_ms"]["partial"] == {"n": 0, "median": None, "p95": None}


def test_office_and_project_timings_are_distinct_even_with_legacy_rows():
    report = summarize([
        event("partial", 40, reason="office_quality_warning", stage="office_collect"),
        event("partial", 90, reason="tool_error", stage="finished"),
        event("partial", 80, reason="PRIVATE TEXT", stage="PRIVATE TEXT"),
        event("fallback", reason="no_relay", stage="relay"),
        event("fallback", reason="no_store", stage="office_init"),
        event("completed"),
    ])
    assert report["fallback"] == {"no_relay": 1, "no_store": 1}
    assert report["partial"] == {"office_quality_warning": 1, "tool_error": 1, "other": 1}
    assert report["tool_incidents"] == {"unknown.unknown": 1}
    assert report["by_flow_ms"]["office"]["partial"]["median"] == 40
    assert report["by_flow_ms"]["project"]["partial"]["median"] == 90
    assert report["by_flow_ms"]["unknown"]["completed"]["n"] == 1
    assert report["outcomes_ms"]["partial"]["n"] == 3
    assert "PRIVATE TEXT" not in json.dumps(report)
