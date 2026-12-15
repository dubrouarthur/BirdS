"""Public and private browser transports can fail before, during or after an action."""
from types import SimpleNamespace

import httpx
import pytest

from birds.canvas import pagecheck
from tests.test_pagecheck_recovery import CHECKS, PASS, SKIPPED, frame, run


@pytest.mark.parametrize("failure", [
    httpx.Response(503), httpx.Response(200, json=["starting"]),
    httpx.Response(200, json={"ok": False, "browser": True}),
    httpx.Response(200, json={"ready": False, "browser": True}),
    httpx.Response(200, json={"browser": False}),
])
def test_health_failure_does_not_disable_the_next_session(monkeypatch, failure):
    monkeypatch.setattr(pagecheck, "_HEALTH", {})
    monkeypatch.setattr(pagecheck, "bundler", lambda: {})
    cfg = SimpleNamespace(runner_url="https://test.invalid", runner_token="test")
    doc = {"kind": "code", "code": {"files": [{"name": "index.html", "text": "<h1>Loire</h1>"}]}}
    calls = []

    def transport(req):
        calls.append(req.url.path)
        if len(calls) == 1:
            return failure
        if req.url.path == "/healthz":
            return httpx.Response(200, json={"ready": True, "browser": True, "ok": True})
        return httpx.Response(200, json=both())

    with httpx.Client(transport=httpx.MockTransport(transport)) as client:
        first = pagecheck.check(cfg, doc, ("frame", "policy"), session="a", client=client)
        assert not first.checked and calls == ["/healthz"]
        for session in ("b", "c"):
            assert pagecheck.check(cfg, doc, ("frame", "policy"), session=session, client=client).ok
    assert calls == ["/healthz", "/healthz", "/v1/check-page", "/v1/check-page"]


def both(**extra):
    return frame(360, widths=frame(360)["widths"] | frame(1280)["widths"], **extra)


@pytest.mark.parametrize("failure", [httpx.ConnectError("refused"), httpx.ConnectTimeout("not connected")])
def test_only_connection_establishment_can_retry_a_post(monkeypatch, failure):
    report, (first, retry) = run(monkeypatch, [failure, both(accept=PASS)], checks=CHECKS)
    assert first == retry and report.ok and len(report.outcomes) == len(CHECKS)
    report, calls = run(monkeypatch, [failure, frame(360, timed=True, accept=SKIPPED)], checks=CHECKS)
    assert len(calls) == 2 and not report.ok


@pytest.mark.parametrize("stop", ["cancel", "time", "revoked"])
def test_failed_connection_cannot_override_the_budget_or_revocation(monkeypatch, stop):
    report, calls = run(monkeypatch, [httpx.ConnectError("refused")], checks=CHECKS, stop=stop)
    assert not report.checked and len(calls) == 1


@pytest.mark.parametrize("failure", [
    httpx.ReadTimeout("action may have run"), httpx.WriteError("disconnected"),
    httpx.Response(503, content=b"upstream unavailable: no_browser"),
    httpx.Response(503, json={"error": "gateway", "message": "no_browser"}),
    httpx.Response(503, json={"error": "no_browser", "accept": PASS}),
    httpx.Response(503, json={"error": "no_browser", "ok": True}),
    httpx.Response(503, json={"error": ["no_browser"]}),
])
def test_ambiguous_network_failure_never_replays_actions(monkeypatch, failure):
    report, calls = run(monkeypatch, [failure, both(accept=PASS)], checks=CHECKS)
    assert not report.checked and len(calls) == 1


def test_a_known_browser_launch_failure_can_still_recover(monkeypatch):
    refusal = httpx.Response(503, json={"ok": False, "error": "no_browser", "message": "chromium did not start"})
    report, (first, retry) = run(monkeypatch, [refusal, both(accept=PASS)], checks=CHECKS)
    assert first == retry and report.ok


@pytest.mark.parametrize("actions_only", [True, False])
def test_missing_retry_measurement_cannot_discard_script_errors_or_promote_an_action(monkeypatch, actions_only):
    first = both(accept=SKIPPED) if actions_only else frame(360, timed=True, accept=SKIPPED)
    text = "Uncaught SyntaxError: Unexpected end of input"
    failure = frame(1280, widths={}, timed=True, shots=[], accept=PASS,
                    errors=[{"text": text, "file": "script.js", "line": 212}])
    report, (_, retry) = run(monkeypatch, [first, failure], checks=CHECKS)
    assert retry["widths"] == [1280] and retry["accept"] == CHECKS
    assert report.card()["errors"] == 1 and text in report.problems(include_gaps=False)[0]
    assert report.timed_out and not report.ok and not any(x["pass"] for x in report.outcomes)
    assert report.overflow == ({360: 0, 1280: 0} if actions_only else {360: 0})


def test_lost_render_during_recovery_preserves_initial_failure_and_adds_later_evidence(monkeypatch):
    first = frame(360, timed=True, accept=[PASS[0], {**PASS[1], "pass": False}], errors=[{"text": "first"}])
    second = frame(1280, widths={"1280": {"error": "Timeout"}}, timed=True, errors=[{"text": "second"}])
    report, (_, retry) = run(monkeypatch, [first, second], checks=CHECKS)
    assert "accept" not in retry and not retry["clicks"]
    assert report.timed_out and not report.ok and report.outcomes[1]["pass"] is False
    assert [item.text for item in report.errors] == ["first", "second"]
    assert report.seconds == 28 and report.overflow == {360: 0}


@pytest.mark.parametrize("evidence", [
    {"facts": {"handlers": 1}}, {"why": "the check ran out of time before its last steps"},
    {"why": "not run: the check's time was spent", "facts": {"text_after": "Saved"}},
])
def test_conflicting_action_evidence_disables_replay(monkeypatch, evidence):
    rows = [SKIPPED[0], {**SKIPPED[1], **evidence}]
    first = frame(360, timed=True, accept=rows)
    report, (_, retry) = run(monkeypatch, [first, frame(1280, accept=PASS)], checks=CHECKS)
    assert "accept" not in retry and "after_shot" not in retry and not retry["clicks"]
    assert report.timed_out and not report.ok and not report.outcomes[1]["ran"]


def test_recovery_does_not_repeat_generic_clicks(monkeypatch):
    first = frame(360, timed=True, clicks={"tried": 2, "clicked": 1, "errors": 1})
    report, (_, retry) = run(monkeypatch, [first, frame(1280)])
    assert retry["clicks"] is False
    assert not report.ok and report.click_errors == report.clicked == 1
