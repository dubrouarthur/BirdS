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


@pytest.mark.parametrize("target", ["Jouer", "Commencer le vol", "Démarrer la partie", "Start flight", "Play"])
def test_generic_change_after_launch_uses_the_dedicated_key_probe(target):
    steps = [{"do": "click", "target": target}, *MOVE["steps"]]
    checks = preview.flow_checks({"steps": steps, "expect": {"changed": True}})
    assert checks == preview.flow_checks({"steps": steps, "expect": {"gone": target}})
    assert preview.flow_status(receipt(after={**MOVED, "text_changed": True}), checks) == "inconclusive"
    # Do not replace an explicit assertion about a specific outcome with mere movement.
    concrete = preview.flow_checks({"steps": steps, "appears": "Level 2"})
    assert concrete[1]["expect"] == {"text": "Level 2"}
    assert preview.flow_status(receipt(after={**MOVED, "text_changed": True}), concrete) == "inconclusive"
    assert preview.flow_status(receipt(after={**MOVED, "text_changed": True, "last_step": True}), concrete) == "passed"


@pytest.mark.parametrize(("target", "expect", "count"), [
    ("#play", {"changed": True}, 1), ("Canvas", {"changed": True}, 1),
    ("Play", {"changed": True}, 2), ("Play", {"gone": "Play"}, 2),
])
def test_unprobed_combinations_never_get_credit_for_just_a_click(target, expect, count):
    steps = [{"do": "click", "target": target}, *(MOVE["steps"] * count)]
    checks = preview.flow_checks({"steps": steps, "expect": expect})
    assert checks[0]["expect"] == ({"text": target} if "gone" in expect else {})
    payload = {**GOOD, "accept": receipt(after={**MOVED, "text_changed": True})}
    item, = preview._observations(payload, False, 0, 1, flow=checks)
    info = json.loads(item["text"])
    assert info["flow"] == "inconclusive" and info["control_note"]


@pytest.mark.parametrize(("start", "expect", "action"), [
    ("Jouer", {"changed": True}, {"do": "click", "target": "Gauche"}),
    ("#start", {"gone": "Start game"}, {"do": "click", "target": "#left"}),
    ("Play", {"gone": "Play"}, {"do": "press", "key": "Space"}),
])
def test_menu_change_is_not_evidence_for_a_second_game_control(start, expect, action):
    steps = [{"do": "click", "target": start}, action]
    checks = preview.flow_checks({"steps": steps, "expect": expect})
    # Both buttons handled the click. Only the first made a visible change.
    rows = receipt(after={**MOVED, "text_changed": True, "handlers": 2})
    payload = {**GOOD, "accept": rows}
    block, = preview._observations(payload, False, 0, 1, flow=checks)
    info = json.loads(block["text"])
    assert info["flow"] == "inconclusive" and "appears" in info["control_note"]
    assert not preview.verified_after(payload, checks)
    assert "control" not in info and "Gauche" not in block["text"]
    concrete = preview.flow_checks({"steps": steps, "appears": "Checkpoint 2"})
    assert preview.flow_status(rows, concrete) == "inconclusive"
    rows[1]["facts"].update(last_step=True, mobile=True)
    assert preview.flow_status(rows, concrete) == "passed"
    assert preview.flow_status(receipt(), concrete) == "inconclusive"
    rows[1]["pass"] = False
    assert preview.flow_status(rows, checks) == "failed"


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


@pytest.mark.parametrize(("last", "mobile", "expected"), [
    (None, None, "inconclusive"), (False, None, "failed"), (1, True, "inconclusive"),
    (True, 1, "unverified"), (True, False, "failed"), (True, None, "unverified"), (True, True, "passed"),
])
def test_submission_proof_survives_only_with_typed_receipts_on_both_devices(last, mobile, expected):
    steps = [{"do": "click", "target": "Open"}, {"do": "click", "target": "Save"}]
    checks = preview.flow_checks({"steps": steps, "appears": "Saved"})
    facts = {**MOVED, "text_changed": True, "last_step": last, "mobile": mobile}
    payload = {**GOOD, "accept": receipt(after=facts)}
    for raw in (facts, pagecheck._flow_facts(facts)):
        payload["accept"][1]["facts"] = raw
        block, = preview._observations(payload, False, 0, 1, flow=checks)
        info = json.loads(block["text"])
        assert info["flow"] == expected
        assert (info["touch_360"] == "passed") is (expected == "passed")
        assert preview.verified_after(payload, checks) is (expected == "passed")
    for fault in ({"timed_out": True}, {"widths": {**GOOD["widths"], "360": {"rendered": False}}},
                  {"accept": list(reversed(payload["accept"]))}):
        broken = {**payload, **fault}
        block, = preview._observations(broken, False, 0, 1, flow=checks)
        assert json.loads(block["text"])["touch_360"] != "passed"
        assert not preview.verified_after(broken, checks)


@pytest.mark.skipif(not NODE or not PW or not Path(CHROME).is_file(),
                    reason="requested with BIRD_PLAYWRIGHT and local Chromium")
def test_real_draft_early_echo_cannot_clear_submission_until_same_flow_is_fixed(tmp_path):
    source = _replace(SOURCE, NODE, CHECKER).replace(
        'env = {"PATH":', 'env = {"BIRD_CHROMIUM": ' + repr(CHROME) + ', "BIRD_PLAYWRIGHT": ' + repr(PW) + ', "PATH":')
    flow = {"steps": [{"do": "type", "target": "Tâche", "text": "Bird 4826"},
                      {"do": "click", "target": "Ajouter"}], "appears": "Bird 4826"}
    repairs = preview.Repairs()
    for fixed in (False, True):
        handler = 'onclick="save()"' if fixed else 'oninput="save()"'
        html = (f'<!doctype html><input placeholder="Tâche" {"" if fixed else handler}>'
                f'<button {handler if fixed else ""}>Ajouter</button><output></output>'
                '<script>function save(){document.querySelector("output").textContent='
                'document.querySelector("input").value}</script>')
        (tmp_path / "index.html").write_text(html, encoding="utf-8")
        reply, = _run(tmp_path, [_call(flow=flow)], source=source)
        info = json.loads(reply["result"]["content"][0]["text"])
        assert "Bird 4826" not in str(reply)
        assert info["flow"] == ("passed" if fixed else "failed"), info
        assert info["touch_360"] == ("passed" if fixed else "unverified")
        repairs.observe({"html": html}, {}, preview.flow_checks(flow), info)
        assert bool(repairs.pending) is not fixed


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


@pytest.mark.skipif(not NODE or not PW or not Path(CHROME).is_file(),
                    reason="requested with BIRD_PLAYWRIGHT and local Chromium")
@pytest.mark.parametrize("reacts", [False, True])
def test_real_draft_menu_change_cannot_validate_an_inert_arrow(tmp_path, reacts):
    source = _replace(SOURCE, NODE, CHECKER).replace(
        'env = {"PATH":', 'env = {"BIRD_CHROMIUM": ' + repr(CHROME) + ', "BIRD_PLAYWRIGHT": ' + repr(PW) + ', "PATH":')
    key = "ArrowRight" if reacts else "unused"
    (tmp_path / "index.html").write_text(
        '<!doctype html><h1>Flight</h1><button onclick="this.hidden=true">Play</button><canvas></canvas>'
        f'<script>window.addEventListener("keydown", e => {{if(e.key==="{key}") '
        'document.querySelector("canvas").getContext("2d").fillRect(5,5,50,50)})</script>')
    flow = {**MOVE, "steps": [{"do": "click", "target": "Play"}, *MOVE["steps"]]}
    reply, = _run(tmp_path, [_call(flow=flow)], source=source)
    result = json.loads(reply["result"]["content"][0]["text"])
    assert result["flow"] == ("passed" if reacts else "inconclusive")
    assert result["control"] == ("effect" if reacts else "handled")
