import json

from scripts.atelier_report import summarize


def event(outcome, ms=50, commits=0, **extra):
    return json.dumps(dict(event="atelier_turn", outcome=outcome, ms=ms, commits=commits, **extra))


def test_draft_rechecks_and_publications_are_separate_and_only_use_known_labels():
    report = summarize([
        event("partial", stage="finished", commits=1, preview_repair="pending"),
        event("partial", stage="finished", commits=1, preview_repair="rechecked"),
        event("completed", stage="finished", commits=0, preview_repair="rechecked"),
        event("completed", stage="finished", commits=1, preview_repair="rechecked"),
        event("completed", stage="finished", commits=1, preview_repair="private text"),
        event("completed", stage="office_cli", commits=1, preview_repair="rechecked")])
    assert report["draft_repairs"] == {"pending": 1, "rechecked": 3, "rechecked_and_published": 1}
    assert "private text" not in str(report)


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


def relay(**fields):
    row = dict(event="engine_relay", k="atelier", status=200, ms=1200, stream=True)
    return json.dumps({**row, **fields})


def test_relay_uses_paired_durations_and_never_credits_a_generation_as_a_completed_turn():
    report = summarize([
        event("partial", 5300, reason="unverified", tool_family="browser", tool_cause="timeout"),
        relay(admit_ms=50, waited_ms=100, ttft_ms=200, first_content_ms=240, first_tool_ms=300,
              tool_ready_ms=1140, n_tool_calls=2, read_cycle=3),
        relay(admit_ms=10, waited_ms=700, ttft_ms=900, first_tool_ms=950, tool_ready_ms=1000,
              n_tool_calls=1, slot_retries=2),
        relay(k="work-docs", ms=40, ttft_ms=0, first_content_ms=0, upstream_retries=1),
    ])
    assert report["events"] == 1 and report["ignored_lines"] == 0
    assert report["partial"] == {"unverified": 1}
    assert report["tool_incidents"] == {"browser.timeout": 1}
    assert report["relay"]["events"] == 3
    project = report["relay"]["by_mode"]["atelier"]
    assert project["requests"] == project["ok"] == 2
    assert project["signals"] == {"slot_retries": 1, "read_cycle": 1}
    times = project["success_ms"]
    assert times["admit"]["median"] == 30 and times["waited"]["median"] == 400
    assert times["ttft"]["median"] == 550 and times["first_content"]["median"] == 240
    assert times["first_tool"]["median"] == 625 and times["tool_ready"]["median"] == 1070
    assert times["tool_assembly"] == {"n": 2, "median": 445, "p95": None}
    office = report["relay"]["by_mode"]["work-docs"]
    assert office["signals"] == {"upstream_retries": 1}
    assert office["success_ms"]["first_content"]["median"] == 0


def test_relay_errors_remain_distinct_missing_timings_are_never_inferred_and_labels_are_private():
    secret = "PRIVATE TEXT"
    report = summarize([
        relay(status=429, refused="busy", ms=None, waited_ms=90000),
        relay(status=429, refused="busy", upstream_status=429),
        relay(status=429, refused="tokens_per_day"),
        relay(status=502, refused="upstream_incomplete", first_tool_ms=10, tool_ready_ms=300, n_tool_calls=1),
        relay(status=499, refused=secret),
        relay(status=504, refused="timeout"),
        relay(k=secret, status=403, refused=secret, m=secret, t=secret, roles=secret),
        relay(stream=False, ttft_ms=100, tool_ready_ms=200, n_tool_calls=1, read_cycle=True),
        relay(ttft_ms=True, first_content_ms=-1, first_tool_ms=800, tool_ready_ms=500, n_tool_calls=1),
        relay(first_content_ms=1300, first_tool_ms=30, n_tool_calls=1),
        relay(status=True), relay(status=999), relay(status=secret),
    ])
    assert report["ignored_lines"] == 3 and not report["events"]
    group = report["relay"]["by_mode"]["atelier"]
    assert group["requests"] == 9 and group["ok"] == 3
    assert group["errors"] == {"slot_busy": 1, "upstream_busy": 1, "quota": 1, "upstream_incomplete": 1,
                               "client_closed": 1, "timeout": 1}
    assert group["error_waited_ms"] == {"slot_busy": {"n": 1, "median": 90000, "p95": None}}
    assert not group["signals"]
    assert group["success_ms"]["first_tool"]["n"] == 2
    for metric in ("ttft", "first_content", "tool_ready", "tool_assembly"):
        assert group["success_ms"][metric] == {"n": 0, "median": None, "p95": None}
    assert secret not in json.dumps(report)


def test_relay_p95_is_per_generation_and_per_signal_not_a_difference_between_percentiles():
    rows = (relay(n_tool_calls=2, first_tool_ms=i, tool_ready_ms=50-i) for i in range(1, 21))
    times = summarize(rows)["relay"]["by_mode"]["atelier"]["success_ms"]
    assert times["tool_assembly"] == {"n": 20, "median": 29, "p95": 46}


def test_after_slot_time_requires_both_observations_in_the_same_request():
    rows = [relay(waited_ms=50, ttft_ms=350), relay(waited_ms=200, ttft_ms=220),
            relay(waited_ms=0, ttft_ms=0), relay(waited_ms=60, ttft_ms=30),
            relay(ttft_ms=50), relay(waited_ms=100), relay(status=502, waited_ms=0, ttft_ms=100)]
    times = summarize(rows)["relay"]["by_mode"]["atelier"]["success_ms"]
    assert times["after_slot"] == {"n": 3, "median": 20, "p95": None}


def test_only_partial_and_failed_turns_have_a_last_stage_and_no_private_labels():
    result = summarize([event("partial", stage="page"), event("failed", stage="page"),
                        event("completed", stage="page"), event("failed", stage="PRIVATE TEXT"),
                        event("partial", stage=["office_collect"]), event("cancelled", stage="poll")])
    assert result["partial_or_failed_by_stage"] == {"page": 2, "unknown": 2}
    assert "PRIVATE TEXT" not in json.dumps(result)


def test_real_relay_events_with_fake_model_only_count_validated_tools():
    from tests.test_engine_relay import BODY, STREAM, FakeUpstream, M, make, tok

    logs = []
    for lines in (STREAM, STREAM[:2]):  # second stream stops before the tool call is validated
        server, clock = make(FakeUpstream(lines=lines), logs=logs)
        reply = server.complete("Bearer " + tok(now=clock()), json.dumps({**json.loads(BODY), "stream": True}).encode())
        clock.sleep(0.125)
        b"".join(reply.stream)
    report = summarize(logs)
    assert report["relay"]["events"] == 2
    group = report["relay"]["by_mode"]["atelier"]
    assert group["ok"] == 1 and group["errors"] == {"upstream_incomplete": 1}
    assert group["success_ms"]["tool_ready"] == {"n": 1, "median": 125, "p95": None}
    assert not any(token in json.dumps(report) for token in (M, "turn-0001", "secret words", "write_file"))
