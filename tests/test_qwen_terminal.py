"""Qwen Code stream-json, launcher and Runner have independent completion signals."""

import json
from types import SimpleNamespace

import pytest

from birds.workshop import engine

INIT = {"type": "system", "subtype": "init", "session_id": "s1", "qwen_code_version": "0.29.9"}
SUCCESS = {"type": "result", "subtype": "success", "session_id": "s1", "result": "Everything passed.", "is_error": False}
EXIT = {"type": "bird_exit", "code": 0}
TEXT = {"type": "assistant", "message": {"content": [{"type": "text", "text": "Draft."}]}}


def finish(*events, status="done", code=0, lang="en"):
    log = "\n".join(ev if isinstance(ev, str) else json.dumps(ev) for ev in events)
    saves = []

    def read(_task, *, offset, **kwargs):
        # A finished process can have several pages left to read, including
        # a partial last line and a result read well before the exit marker.
        end = min(offset + 31, len(log))
        return dict(text=log[offset:end], status=status, next=end, size=len(log), exit_code=code)

    ws = SimpleNamespace(read=read, harvest=saves.append, _exec=lambda *_: {}, target=lambda: None)
    state = {"run": {"tid": "t1"}}
    for _ in range(len(log) // 31 + 2):
        turn = engine.EngineTurn(ws, relay_url="", token="", turn_id="test", state=state, lang=lang, win=32768, env={})
        turn.poll()
        if turn.done:
            result = turn.finish(label="snapshot")
            assert saves == ["snapshot"]  # a failed process can still have changed files
            return result
        state = json.loads(json.dumps(state))
    pytest.fail("the terminal page was not consumed")


def test_root_result_wins_over_drafts_deltas_and_subagents():
    delta = {"type": "stream_event", "event": {"type": "content_block_delta",
                                              "delta": {"type": "text_delta", "text": "Partial"}}}
    child = {**SUCCESS, "parent_tool_use_id": "nested", "result": "Child answer"}
    result = finish(INIT, "CLI warning", TEXT, delta, child, SUCCESS, child, EXIT)
    assert result.ok and result.answer == SUCCESS["result"]


def test_empty_result_only_uses_the_last_complete_assistant_message():
    empty = {**SUCCESS, "result": ""}
    blocks = [{"type": "text", "text": t} for t in ("First", "Second")]
    final = {"type": "assistant", "message": {"content": blocks}}
    result = finish(INIT, TEXT, final, empty, EXIT)
    assert result.ok and result.answer == "First\nSecond"
    use = {"type": "tool_use", "name": "read_file", "id": "c1", "input": {}}
    reply = {"type": "tool_result", "tool_use_id": "c1", "content": "data"}
    result = finish(INIT, TEXT, {"type": "assistant", "message": {"content": [use]}},
                    {"type": "user", "message": {"content": [reply]}}, empty, EXIT)
    assert result.reason == "incomplete" and "Draft" not in result.answer


@pytest.mark.parametrize("events", [
    [SUCCESS], [EXIT, SUCCESS], [SUCCESS, EXIT, EXIT], [SUCCESS, SUCCESS, EXIT],
    [SUCCESS, TEXT, EXIT], [SUCCESS, {**EXIT, "code": False}], [SUCCESS, {**EXIT, "error": "diagnostic"}],
    [{**SUCCESS, "session_id": "other"}, EXIT], [{**SUCCESS, "result": {"text": "invalid"}}, EXIT],
    ['{"type":"user","message":', SUCCESS, EXIT], [{"type": "assistant", "message": []}, SUCCESS, EXIT],
])
def test_incomplete_stream_never_confirms_success(events):
    result = finish(INIT, *events)
    assert not result.ok and result.reason == "incomplete"
    assert result.answer == engine.failure("incomplete", "en")


@pytest.mark.parametrize(("status", "code", "marker", "reason"), [
    ("timed_out", 0, 0, "timeout"), ("stopped", None, 0, "stopped"),
    ("unknown", 0, 0, "incomplete"), ("done", None, 0, "incomplete"),
    ("done", False, 0, "incomplete"), ("done", 0, 55, "budget"),
    ("done", 137, 0, "crash"), ("done", 0, 1, "crash"),
])
def test_process_and_launcher_must_both_finish_cleanly(status, code, marker, reason):
    result = finish(INIT, SUCCESS, {**EXIT, "code": marker}, status=status, code=code)
    assert not result.ok and result.reason == reason
    assert result.answer == engine.failure(reason, "en")


def test_an_error_never_publishes_preliminary_text_or_a_later_verdict():
    error = {**SUCCESS, "subtype": "error_during_execution", "is_error": True,
             "error": {"message": "relay: busy"}}
    result = finish(INIT, TEXT, error, SUCCESS, EXIT)
    assert not result.ok and result.reason == "busy"
    assert result.answer == engine.failure("busy", "en")


@pytest.mark.parametrize("error", [
    {"message": "HTTP 429 private provider diagnostic"},
    {"status": 429, "message": "private provider diagnostic"},
    {"type": "rate_limit_error", "message": "private provider diagnostic"},
    {"code": "429"},
    {"code": "busy"},
    "Too many requests",
    "rate_limit_error",
])
def test_model_saturation_is_not_a_personal_quota(error):
    event = {**SUCCESS, "subtype": "error_during_execution", "is_error": True, "error": error}
    result = finish(INIT, TEXT, event, EXIT, lang="fr")
    assert not result.ok and result.reason == "busy"
    assert result.answer == engine.failure("busy", "fr")
    assert "private" not in result.answer and "limite" not in result.answer


@pytest.mark.parametrize(("code", "fr", "en"), [
    ("requests_per_minute", "dans une minute", "in a minute"),
    ("tokens_per_hour", "prochaine heure", "next hour"),
    ("tokens_per_day", "minuit UTC", "midnight UTC"),
])
def test_only_explicit_limits_name_a_quota_and_its_reset_window(code, fr, en):
    for lang, error, expected in (("fr", {"message": f"HTTP 429 relay: {code}"}, fr),
                                  ("en", {"code": code, "message": "private"}, en)):
        event = {**SUCCESS, "subtype": "error_during_execution", "is_error": True, "error": error}
        result = finish(INIT, TEXT, event, EXIT, lang=lang)
        assert not result.ok and result.reason == "quota"
        assert expected in result.answer and "private" not in result.answer
    assert engine.classify(1, None, f"HTTP 429 relay: {code}") == "quota"


def test_status_only_and_priority_of_explicit_terminal_failures():
    assert engine.classify(1, None, "HTTP 429") == "busy"
    assert engine.classify(1, {"error": "relay: busy"}, "old relay: tokens_per_day") == "busy"
    assert engine.classify(1, {"error": "relay: tokens_per_day"}, "old relay: busy") == "quota"
    assert engine.classify(0, {"ok": True}, "old HTTP 429") == ""
    assert engine.classify(1, None, "HTTP 429", stopped=True) == "stopped"
    assert engine.classify(55, None, "HTTP 429") == "budget"
