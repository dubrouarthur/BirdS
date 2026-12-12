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
