"""One bounded retry for an interrupted canvas render, with no external browser or network."""
import base64
import io
import json
import threading
from types import SimpleNamespace

import httpx
import pytest
from PIL import Image

from birds.canvas import pagecheck

SCENE = "<canvas></canvas><script>new THREE.WebGLRenderer()</script>"
CHECKS = [{"name": "before", "steps": [], "expect": {"gone": "Distance"}},
          {"name": "after", "steps": [{"do": "click", "target": "Start"}], "expect": {"text": "Distance"}}]
PASS = [{"name": check["name"], "ran": True, "pass": True, "facts": {"text_changed": True}} for check in CHECKS]
SKIPPED = [{"name": c["name"], "ran": False, "pass": False, "timeout": True} for c in CHECKS]


def frame(width, *, timed=False, **extra):
    buf = io.BytesIO()
    Image.new("RGB", (4, 4), "blue" if width == 360 else "green").save(buf, "JPEG")
    return {"ok": True, "rendered": not timed, "timed_out": timed, "duration_ms": 14_000 if timed else 4200,
            "widths": {str(width): {"rendered": True, "overflow_px": 0, "painted": .4}},
            "timing_ms": {"launch": 500, "capture": 2600},
            "shots": [{"width": width, "scheme": "light", "jpeg": base64.b64encode(buf.getvalue()).decode()}],
            **extra}


def run(monkeypatch, replies, *, html=SCENE, checks=(), stop="", legacy=False, shots=True):
    cfg = SimpleNamespace(runner_url="https://test.invalid", runner_token="test")
    doc = {"kind": "code", "code": {"files": [{"name": "index.html", "text": html}]}}
    requests = []
    ctx = SimpleNamespace(cancel=threading.Event(), seconds_left=lambda: 120)
    if stop == "before":
        ctx.cancel.set()

    def transport(req):
        requests.append(json.loads(req.content))
        if stop == "cancel" or stop == "late" and len(requests) == 2:
            ctx.cancel.set()
        if stop == "time":
            ctx.seconds_left = lambda: 25
        if stop == "revoked":
            ctx.atelier_receipt = SimpleNamespace(stopped=lambda: True)
        reply = replies[len(requests) - 1]
        if isinstance(reply, Exception):
            raise reply
        return reply if isinstance(reply, httpx.Response) else httpx.Response(200, json=reply)

    monkeypatch.setattr(pagecheck, "available", lambda *a: (True, ""))
    monkeypatch.setattr(pagecheck, "bundler", lambda: {})
    with httpx.Client(transport=httpx.MockTransport(transport)) as client:
        result = pagecheck.check(cfg, doc, ("frame", "policy"), session="isolated", client=client,
                                 ctx=None if legacy else ctx, checks=checks, shots=shots)
    return result, requests


@pytest.mark.parametrize("first,second", [(360, 1280), (1280, 360)])
def test_only_missing_width_retried_on_same_document(monkeypatch, first, second):
    report, (a, b) = run(monkeypatch, [frame(first, timed=True), frame(second)])
    assert a["widths"] == a["shots"] == [360, 1280] and not a["dark"]
    assert b["widths"] == b["shots"] == [second] and not b["dark"]
    assert b["shot"] == (1280 if second == 1280 else 0)
    for key in ("doc", "session", "bundler", "frame"):
        assert a[key] == b[key]
    assert report.ok and report.card()["widths"] == [360, 1280]
    assert [s.key for s in report.shots] == ["360", "1280"]
    assert report.seconds == pytest.approx(18.2)
    assert report.timing_ms == {"launch": 1000, "capture": 5200}


@pytest.mark.parametrize("stop", ["before", "time", "cancel", "late", "revoked"])
def test_respect_budget_and_stop(monkeypatch, stop):
    report, calls = run(monkeypatch, [frame(360, timed=True), frame(1280)], stop=stop)
    assert len(calls) == {"before": 0, "late": 2}.get(stop, 1)
    assert not report.ok and 1280 not in report.overflow


@pytest.mark.parametrize("reply", [
    frame(360), frame(1280, timed=True), frame(1280, widths={"1280": {"rendered": True}}),
    frame(1280, widths={"1280": {"rendered": False, "overflow_px": 0}}),
    frame(1280, widths={"1280": {"rendered": True, "overflow_px": 4}}),
    frame(1280, rendered=False), frame(1280, errors_total=1), httpx.ReadTimeout("slow"),
    httpx.Response(200, content=b"broken"), httpx.Response(503, json={"error": "no_browser"}),
])
def test_bad_recovery_never_promotes_partial_result(monkeypatch, reply):
    report, calls = run(monkeypatch, [frame(360, timed=True), reply])
    assert len(calls) == 2 and not report.ok and report.card()["status"] == "issues"
    assert report.overflow[360] == 0 and report.shots[0].width == 360


def test_keep_first_issues_and_failed_flow(monkeypatch):
    failed = [PASS[0], {**PASS[1], "pass": False}]
    first = frame(360, timed=True, accept=failed, errors=[{"text": "fault"}], external=["script"],
                  csp_blocked=["connect-src"], vendor_missing=["three"])
    report, (a, b) = run(monkeypatch, [first, frame(1280, accept=PASS)], checks=CHECKS)
    assert not a["clicks"] and not b["clicks"] and "accept" not in b
    assert not report.ok and report.outcomes[1]["pass"] is False and report.errors_total == 1
    assert report.external == ("script",) and report.csp_blocked and report.vendor_missing == ("three",)


@pytest.mark.parametrize("rows", [[], SKIPPED])
def test_recover_an_entirely_unplayed_flow(monkeypatch, rows):
    report, (a, b) = run(monkeypatch, [frame(360, timed=True, accept=rows), frame(1280, accept=PASS)],
                         checks=CHECKS, shots=False)
    assert "shots" not in b and "dark" not in b
    assert a["accept"] == b["accept"] == CHECKS and not b["clicks"]
    assert report.ok and len(report.outcomes) == 2 and all(r["pass"] for r in report.outcomes)


@pytest.mark.parametrize("rows", [None, SKIPPED[::-1], PASS[:1], [PASS[0], SKIPPED[1]]])
def test_never_replay_partial_or_ambiguous_interactions(monkeypatch, rows):
    report, (_, retry) = run(monkeypatch, [frame(360, timed=True, accept=rows), frame(1280, accept=PASS)],
                             checks=CHECKS)
    assert "accept" not in retry and not report.ok and report.timed_out


def test_empty_list_after_final_width_may_hide_an_interrupted_action(monkeypatch):
    first = frame(360, timed=True, accept=[])
    first["widths"]["1280"] = {"error": "Timeout", "rendered": False, "overflow_px": None}
    report, (_, retry) = run(monkeypatch, [first, frame(1280, accept=PASS)], checks=CHECKS)
    assert "accept" not in retry and not report.ok and not report.outcomes


@pytest.mark.parametrize("overflow", [0, 50])
def test_renders_spent_the_whole_budget_before_any_action(monkeypatch, overflow):
    first = frame(360, accept=SKIPPED)
    first["widths"]["1280"] = {"rendered": True, "overflow_px": overflow}
    report, (_, retry) = run(monkeypatch, [first, frame(1280, accept=PASS)], checks=CHECKS, html="<h1>Tasks</h1>")
    assert retry["widths"] == [1280] and retry["accept"] == CHECKS
    assert retry["shots"] == [] and not retry["clicks"] and not retry["dark"]
    assert [s.width for s in report.shots] == [360]
    assert report.overflow[1280] == overflow and report.ok is (overflow == 0)
    assert len(report.outcomes) == 2 and all(r["pass"] for r in report.outcomes)


def test_ambiguous_partial_action_batch_after_both_widths_is_not_replayed(monkeypatch):
    first = frame(360, accept=[PASS[0], SKIPPED[1]])
    first["widths"]["1280"] = {"rendered": True, "overflow_px": 0}
    report, calls = run(monkeypatch, [first], checks=CHECKS)
    assert len(calls) == 1 and not report.outcomes[1]["ran"]


@pytest.mark.parametrize("html", ["<canvas></canvas>", "<h1>Article</h1>", SCENE])
def test_no_extra_work_for_legacy_callers(monkeypatch, html):
    report, (request,) = run(monkeypatch, [frame(360, timed=True)], html=html, legacy=True)
    assert request["dark"] and not report.ok


@pytest.mark.parametrize("first,missing", [(360, 1280), (1280, 360)])
@pytest.mark.parametrize("shots", [True, False])
def test_article_with_one_viewport_recovers_only_the_other_measurement(monkeypatch, first, missing, shots):
    report, (a, b) = run(monkeypatch, [frame(first, timed=True), frame(missing, shots=[])],
                         html="<h1>Châteaux de la Loire</h1><button>Visiter</button>", shots=shots)
    assert a["widths"] == [360, 1280] and b["widths"] == [missing]
    assert all(a[k] == b[k] for k in ("doc", "session", "bundler", "frame"))
    assert not any(b.get(k) for k in ("shot", "shots", "dark", "accept", "after_shot"))
    assert b["clicks"] is False
    assert report.ok and report.card()["widths"] == [360, 1280]
    assert [s.width for s in report.shots] == [first]


@pytest.mark.parametrize("stop", ["before", "time", "cancel", "late", "revoked"])
def test_static_page_recovery_respects_budget_cancel_and_revocation(monkeypatch, stop):
    report, calls = run(monkeypatch, [frame(360, timed=True), frame(1280)], html="<h1>Loire</h1>", stop=stop)
    assert len(calls) == {"before": 0, "late": 2}.get(stop, 1)
    assert not report.ok and 1280 not in report.overflow


def test_static_page_recovery_keeps_measured_js_failure(monkeypatch):
    message = "Uncaught SyntaxError: Unexpected end of input"
    first = frame(360, timed=True, errors=[{"text": message, "width": 360}])
    report, (_, retry) = run(monkeypatch, [first, frame(1280, shots=[])], html="<script>if(</script>")
    assert retry["clicks"] is False and report.complete and not report.ok
    assert report.errors_total == 1 and message in report.problems()[0]
    assert report.card()["status"] == "issues"


@pytest.mark.parametrize("first", [frame(360), frame(360, timed=True, widths=frame(360)["widths"] |
                                         frame(1280)["widths"])])
def test_no_static_retry_without_a_missing_measurement_and_a_timeout(monkeypatch, first):
    report, calls = run(monkeypatch, [first], html="<h1>Loire</h1>")
    assert len(calls) == 1 and not report.ok


def test_explicit_dark_mode_remains_covered_and_cold_start_uses_the_retry(monkeypatch):
    cold = httpx.Response(503, json={"error": "no_browser"})
    html = "<canvas></canvas><script>requestAnimationFrame(step)</script><style>@media(prefers-color-scheme:dark){}</style>"
    report, (a, b) = run(monkeypatch, [cold, frame(360, timed=True)], html=html)
    assert a["dark"] and a == b and not report.ok
    report, (a, b) = run(monkeypatch, [frame(360, timed=True), frame(1280)], html=html)
    assert a["dark"] and not b["dark"] and report.ok


@pytest.mark.parametrize("with_error", [True, False])
def test_timeout_at_both_widths_retries_measurement_once_without_replaying_clicks(monkeypatch, with_error):
    message = "Uncaught ReferenceError: white is not defined"
    first = frame(360, widths={}, timed=True, shots=[], errors=[{"text": message}] if with_error else [])
    second = frame(360, shots=[])
    second["widths"].update(frame(1280)["widths"])
    report, (a, b) = run(monkeypatch, [first, second], html="<h1>Paris</h1>")
    assert a["doc"] == b["doc"] and b["widths"] == [360, 1280]
    assert not any(b.get(k) for k in ("shot", "shots", "clicks", "dark", "accept", "after_shot"))
    assert report.complete and report.ok is not with_error
    if with_error:
        assert message in report.problems()[0]


@pytest.mark.parametrize("stop", ["time", "cancel", "revoked", ""])
def test_empty_measurement_never_mutates_a_page_or_replays_a_partial_flow(monkeypatch, stop):
    first = frame(360, widths={}, timed=True, shots=[], accept=[PASS[0], SKIPPED[1]])
    report, calls = run(monkeypatch, [first, frame(360, timed=True)], checks=CHECKS, stop=stop)
    assert len(calls) == (1 if stop else 2)
    if not stop:
        assert "accept" not in calls[-1] and "after_shot" not in calls[-1]
    assert not report.complete and not report.ok and not report.problems(include_gaps=False)
