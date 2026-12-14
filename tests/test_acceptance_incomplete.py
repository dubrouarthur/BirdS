"""A check with no verdict cannot prove a defect or authorize a replay."""

import httpx
import pytest

from birds.canvas import acceptance
from tests.test_edit_failures import play, runner_cfg  # noqa: F401

CHECKS = [{"name": name, "steps": [{"do": "click", "target": name}], "expect": {"changed": True}}
          for name in ("open", "save", "close")]
OPEN = {"name": "open", "pass": True, "ran": True}
SAVE = {"name": "save", "pass": False, "ran": True, "timeout": True, "why": "time spent during check"}
CLOSE = {"name": "close", "pass": False, "ran": False, "timeout": True,
         "why": "not run: the check's time was spent", "facts": {}}


class Browser:
    def __init__(self, *responses):
        self.responses = iter(responses)
        self.calls = []

    def post(self, url, json, **kwargs):
        self.calls.append([c["name"] for c in json["accept"]])
        response = next(self.responses)
        if isinstance(response, Exception):
            raise response
        return httpx.Response(200, json={"ok": True, **response})


@pytest.mark.parametrize(("response", "reason"), [
    ({"accept": []}, "no_results"),
    ({"accept": [], "timed_out": True}, "timeout"),
    ({"timed_out": True}, "timeout"),  # process killed before printing a result
    (httpx.ReadTimeout("stream dropped"), "timeout"),
])
def test_no_measurement_has_no_score_and_no_retry(runner_cfg, response, reason):  # noqa: F811
    browser = Browser(response)
    result = play(runner_cfg, browser, CHECKS)
    assert not result.ran and not result.ok and result.reason == reason
    assert result.failures() == [] and len(browser.calls) == 1
    assert "unverified" in result.lines() and "0/0" not in result.lines()
    assert "0/0" not in acceptance.Result("ran").lines()


def test_all_timed_out_keeps_the_names_and_does_not_spend_another_call(runner_cfg):  # noqa: F811
    browser = Browser({"accept": [SAVE, CLOSE]})
    result = play(runner_cfg, browser, CHECKS[1:])
    assert result.skipped == 2 and not result.played and not result.ok and not result.failures()
    assert "0/0" not in result.lines() and "unverified" in result.lines()
    assert "action state uncertain: « save »" in result.lines()
    assert "before starting: « close »" in result.lines()
    assert browser.calls == [["save", "close"]]


def test_only_confirmed_unstarted_checks_can_be_retried(runner_cfg):  # noqa: F811
    browser = Browser({"accept": [OPEN, SAVE, CLOSE]}, {"accept": [{"name": "close", "ran": True, "pass": True}]})
    result = play(runner_cfg, browser, CHECKS)
    assert browser.calls == [["open", "save", "close"], ["close"]]
    assert [o.name for o in result.played] == ["open", "close"]
    assert result.passed == 2 and result.skipped == 1 and not result.failures()


@pytest.mark.parametrize("tail", [[], [{**CLOSE, "facts": {"handlers": 1}}],
                                  [{**CLOSE, "facts": {"text_after": "Saved"}}],
                                  [{**CLOSE, "ran": True}], [{**CLOSE, "why": ""}]])
def test_missing_or_ambiguous_receipt_is_not_replayed(runner_cfg, tail):  # noqa: F811
    browser = Browser({"accept": [OPEN, *tail]})
    result = play(runner_cfg, browser, CHECKS[::2])
    assert browser.calls == [["open", "close"]]
    assert result.passed == 1 and result.skipped == 1 and "« close »" in result.lines()
    assert "before starting" not in result.lines()


def test_retried_check_is_unknown_if_the_second_response_is_lost(runner_cfg):  # noqa: F811
    browser = Browser({"accept": [OPEN, CLOSE]}, httpx.ReadTimeout("lost"))
    result = play(runner_cfg, browser, CHECKS[::2])
    assert browser.calls == [["open", "close"], ["close"]]
    assert result.passed == 1 and result.skipped == 1
    assert "no result returned: « close »" in result.lines()


def test_load_timeout_does_not_hide_an_actual_click_failure():
    rows = [{"name": "load", "ran": False, "pass": False,
             "why": "the check could not run: page.goto: Timeout 1500ms exceeded."},
            {"name": "click", "ran": True, "pass": False,
             "why": "the check could not run: page.click: Timeout 800ms exceeded."}]
    result = acceptance.parse({"ok": True, "accept": rows})
    assert result.skipped == 1 and not result.ok
    assert len(result.failures()) == 1 and "page.click" in result.failures()[0]


def _animated(runner_cfg, browser, ctx=None):  # noqa: F811
    from birds.web import canvas_work

    doc = canvas_work.page_doc({"index.html": "<canvas></canvas><script>new THREE.WebGLRenderer()</script>"})
    return acceptance.run(runner_cfg, doc, ("<html></html>", "default-src 'none'"), CHECKS, session="s",
                          client=browser, ctx=ctx)


def test_webgl_has_one_budget_per_gesture_without_replaying_a_timeout(runner_cfg):  # noqa: F811
    browser = Browser({"accept": [OPEN]}, httpx.ReadTimeout("cut"), {"accept": [{"name": "close", "ran": True,
                                                                                  "pass": True}]})
    result = _animated(runner_cfg, browser)
    assert browser.calls == [["open"], ["save"], ["close"]]
    assert [o.name for o in result.played] == ["open", "close"]
    assert result.passed == 2 and result.skipped == 1 and result.reason == "timeout"
    assert "ok: open" in result.lines() and "ok: close" in result.lines()
    assert result.outcomes[1].timed and not result.outcomes[1].not_started


def test_webgl_checks_stop_at_cancellation_or_budget(runner_cfg):  # noqa: F811
    import threading
    from types import SimpleNamespace

    for cancelled in (True, False):
        browser = Browser({"accept": [OPEN]})
        ctx = SimpleNamespace(cancel=threading.Event(), seconds_left=lambda browser=browser: 120 if not browser.calls else 3)
        if cancelled:
            ctx.cancel.set()
        result = _animated(runner_cfg, browser, ctx)
        assert browser.calls == ([] if cancelled else [["open"]])
        assert all(o.not_started for o in result.outcomes if o.timed)
        assert result.skipped == (3 if cancelled else 2)


def test_animation_probe_skips_attached_binary_assets():
    from birds.canvas.pagecheck import _animated

    images = [{"name": "texture.png", "data": "..."}, None, {"name": "sprite.svg", "text": None}]
    assert not _animated(images)
    assert _animated([*images, {"name": "index.html", "text": "<script src='three.min.js'></script>"}])
