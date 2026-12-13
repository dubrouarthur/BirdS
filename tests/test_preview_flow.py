"""Interaction receipts for a local preview and its replay on the saved tree."""

import json
import os
import sys
from pathlib import Path

import pytest

from birds.canvas import pagecheck
from birds.workshop import preview_stdio as preview
from tests.test_pagecheck import FRAME, GOOD, PAGE, cfg, fake_runner
from tests.test_preview_stdio import CHECKER, NODE, PW, SOURCE, _call, _replace, _run

START = {"steps": [{"do": "click", "target": "Jouer"}], "expect": {"gone": "Jouer"}}
MOVE = {"steps": [{"do": "press", "key": "ArrowRight"}], "expect": {"changed": True}}
REST = {"animated": False, "text_changed": False, "pixels_changed": False, "handlers": 0}
MOVED = {**REST, "pixels_changed": True, "handlers": 1}


def receipt(before=REST, after=MOVED):
    return [{"name": "before", "ran": True, "pass": True, "facts": before},
            {"name": "after", "ran": True, "pass": True, "facts": after}]


def test_gone_requires_both_presence_on_a_fresh_load_and_a_real_transition():
    checks = preview.flow_checks(START)
    assert checks == [{"name": "before", "steps": [], "expect": {"text": "Jouer"}},
                      {"name": "after", "steps": START["steps"], "expect": {"gone": "Jouer", "changed": True}}]
    rows = receipt(after={**MOVED, "text_changed": True})
    assert preview.flow_status(rows, checks) == "passed"
    assert preview.flow_status(receipt(), checks) == "inconclusive"
    rows[0]["pass"] = False
    assert preview.flow_status(rows, checks) == "inconclusive"
    rows[0]["pass"], rows[1]["pass"] = True, False
    assert preview.flow_status(rows, checks) == "failed"


def test_form_result_alias_is_equivalent_to_legacy_appears_and_steps_are_frozen():
    steps = [{"do": "type", "target": "Name", "text": "Sample"}, {"do": "press", "key": "Enter"}]
    checks = preview.flow_checks({"steps": steps, "expect": {"text": "Saved"}})
    assert checks == preview.flow_checks({"steps": steps, "appears": "Saved"})
    steps[0]["text"] = "modified"
    assert checks[1]["steps"][0]["text"] == "Sample"


@pytest.mark.skipif(sys.platform != "linux", reason="the production runner imports Linux modules")
def test_all_flow_keys_and_expectations_survive_the_runner_validator():
    from deploy.runner import runner

    for key in preview.FLOW_KEYS:
        checks = preview.flow_checks({"steps": [{"do": "press", "key": key}], "expect": {"gone": "Menu"}})
        validated = runner.accept_request(checks)
        assert validated[1]["steps"] == [{"do": "press", "key": key, "times": 1}]
        assert [c["expect"] for c in validated] == [c["expect"] for c in checks]
    assert runner.accept_request(preview.flow_checks(MOVE))[1]["expect"] == {"changed": True}


@pytest.mark.parametrize("flow", [
    {**START, "appears": "Victory"}, {**START, "expect": {"gone": "Play", "changed": True}},
    {**START, "expect": {"gone": "https://private.invalid"}}, {**START, "expect": {"gone": ""}},
    {**START, "expect": {"gone": "password='private'"}}, {**START, "expect": None},
    {**START, "expect": {"changed": 1}}, {**START, "expect": {"changed": False}},
    {**MOVE, "steps": [{"do": "press", "key": "Tab"}]},
    {**MOVE, "steps": [{"do": "press", "key": "ArrowRight", "times": 999}]},
    {**MOVE, "steps": [{"do": "type", "target": "Login", "text": "Sample"}]},
])
def test_only_one_bounded_expectation_and_no_focus_or_typing_as_pixel_evidence(flow):
    with pytest.raises(ValueError):
        preview.flow_checks(flow)


@pytest.mark.parametrize(("before", "after"), [
    ({}, MOVED), ({**REST, "pixels_changed": True}, MOVED), ({**REST, "animated": True}, MOVED),
    (REST, {**MOVED, "animated": True}), (REST, {**MOVED, "handlers": 0}), (REST, REST),
    (REST, {**MOVED, "pixels_changed": 1}), (REST, {**MOVED, "handlers": True}),
])
def test_automatic_movement_missing_evidence_and_unhandled_keys_do_not_confirm_play(before, after):
    assert preview.flow_status(receipt(before, after), preview.flow_checks(MOVE)) != "passed"


def test_saved_page_replay_keeps_only_the_typed_facts_needed_for_pixel_evidence():
    checks = preview.flow_checks(MOVE)
    raw = receipt(after={**MOVED, "text_after": "private text", "controls": ["private control"]})
    raw[1]["why"] = "private detail"
    with fake_runner({**GOOD, "accept": raw}) as client:
        result = pagecheck.check(cfg(), PAGE, FRAME, session="test", checks=checks, client=client)
    assert "private" not in repr(result.outcomes)
    assert preview.flow_status(result.outcomes, checks) == "passed"
    assert pagecheck._flow_facts({"handlers": True, "animated": 0, "pixels_changed": 1}) == {}
    for timed_out, rendered in ((True, True), (False, False)):
        payload = {**GOOD, "accept": raw, "timed_out": timed_out,
                   "widths": {**GOOD["widths"], "1280": {"rendered": rendered}}}
        block, = preview._observations(payload, False, 0, 1, flow=checks)
        decoded = json.loads(block["text"])
        assert decoded["flow"] == "unverified" and decoded["flow_width"] == 1280
        assert "private" not in block["text"]


CHROME = os.getenv("BIRD_TEST_CHROMIUM", "/usr/bin/chromium")


@pytest.mark.skipif(not NODE or not PW or not Path(CHROME).is_file(),
                    reason="requested with BIRD_PLAYWRIGHT and local Chromium")
@pytest.mark.parametrize(("flow", "html"), [
    (START, '<button onclick="this.hidden=true">Jouer</button><main>Course</main>'),
    (MOVE, '<canvas id="board"></canvas><script>window.addEventListener("keydown", e => {'
           'if (e.key==="ArrowRight") document.querySelector("canvas").getContext("2d").fillRect(5,5,50,50);'
           '});</script>'),
])
def test_real_chromium_checks_start_and_a_visible_keyboard_action(tmp_path, flow, html):
    source = _replace(SOURCE, NODE, CHECKER).replace(
        'env = {"PATH":', 'env = {"BIRD_CHROMIUM": ' + repr(CHROME) + ', "BIRD_PLAYWRIGHT": ' + repr(PW) + ', "PATH":')
    (tmp_path / "index.html").write_text("<!doctype html><h1>Test</h1>" + html)
    reply, = _run(tmp_path, [_call(flow=flow)], source=source)
    result = json.loads(reply["result"]["content"][0]["text"])
    assert result["flow"] == "passed", result
    assert result["flow_width"] == 1280 and "Jouer" not in str(reply)
