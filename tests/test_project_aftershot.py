"""Project previews keep the first confirmed action, without replaying a gesture."""

import dataclasses
import json
from types import SimpleNamespace

import httpx
import pytest

from birds.canvas import acceptance, pagecheck
from birds.web import atelier_visual, canvas_web, canvas_work
from tests.test_atelier_after_action import _response
from tests.test_code_path import store  # noqa: F401
from tests.test_pagecheck import FRAME, GOOD, cfg
from tests.test_runner_after_shot import START, TITLE, run
from tests.test_runner_check import needs_browser
from tests.test_work_new_project import agent_for, script_checks

LAUNCH = {"name": "Démarrer la course", **START}
DOC = canvas_work.page_doc({"index.html": TITLE})


@pytest.mark.parametrize("stale", [False, True])
@pytest.mark.parametrize("leased", [False, True])
def test_only_current_project_gets_the_accepted_frame(store, tmp_path, monkeypatch, stale, leased):  # noqa: F811
    token, repo = store.new("Course", {"kind": "bird"})
    repo.commit({"index.html": TITLE.encode()}, "Course")
    raw = _response()
    initial = pagecheck.parse(raw)
    script_checks(monkeypatch, [initial])
    monkeypatch.setattr(atelier_visual, "hosted_review", lambda _: False)
    monkeypatch.setattr(canvas_web, "page_sees", lambda _: True)
    monkeypatch.setattr(pagecheck, "look", lambda *a, **kw: pagecheck.Look(looked=True))
    sent = []

    def post(_url, *, json, **kw):
        if leased:
            assert _url.startswith("https://private.invalid/")
        sent.append(json)
        if stale:
            repo.commit({"index.html": b"<h1>Different</h1>"}, "New version")
        return httpx.Response(200, json=raw)

    monkeypatch.setattr(acceptance.httpx, "post", post)
    st, live = {}, {}
    agent = agent_for(tmp_path, [])
    if leased:
        target = dataclasses.replace(agent.cfg, runner_url="https://private.invalid")
        lease = SimpleNamespace(acquire=lambda: target, session="a" * 40)
        agent.cfg = dataclasses.replace(agent.cfg, runner_lease=lease, runner_url=None, runner_token=None)
    tool = canvas_work.check_tool(agent, token, "fr", None, st, "Teste", live=live)
    raw["accept"][0]["facts"] = {"text_after": "Jouer"}
    text = tool.run({"checks": [LAUNCH]})
    assert len(sent) == 1 and sent[0]["after_shot"] and sent[0]["shots"] == [1280]
    assert [c["steps"] for c in sent[0]["accept"]] == [[], LAUNCH["steps"]]
    assert sent[0]["accept"][1]["expect"] == LAUNCH["expect"]
    assert "Démarrer la course" in text and "1/1 passed" in text
    page, report = live["page_preview"]
    assert st["last_page"] is page and st["page_checks"] == [LAUNCH]
    assert page["card"]["looked"] == ["360", "1280"]
    assert ("1280-after" in [s.key for s in report.shots]) is not stale
    assert "jpeg" not in json.dumps(st) and raw["shots"][-1]["jpeg"] not in text
    assert any(p.get("phase") == "after" for p in report.preview_card()["previews"]) is not stale


@pytest.mark.parametrize("issue", ["legacy", "no-change", "timeout", "failed", "duplicate", "js", "missing", "invalid"])
def test_no_after_frame_without_verified_pair(monkeypatch, issue):
    raw = _response()
    raw["accept"][0]["facts"] = {"text_after": "Jouer"}
    if issue == "legacy":
        raw.pop("shots")
    elif issue == "no-change":
        raw["accept"][1]["facts"]["pixels_changed"] = False
    elif issue == "timeout":
        raw["timed_out"] = True
    elif issue == "failed":
        raw["accept"][1]["pass"] = False
    elif issue == "duplicate":
        raw["shots"][-1]["jpeg"] = raw["shots"][1]["jpeg"]
    elif issue == "js":
        raw["errors_total"] = 1
    elif issue == "missing":
        raw["accept"].pop()
    else:
        raw["accept"][1]["name"] = "wrong"
    calls = []

    def post(_url, *, json, **kw):
        calls.append(json)
        return httpx.Response(200, json=raw)

    monkeypatch.setattr(acceptance, "offered", lambda *_: (True, ""))
    monkeypatch.setattr(acceptance.httpx, "post", post)
    result = acceptance.run(cfg(), DOC, FRAME, [LAUNCH], preview=True)
    assert result.after is None and len(calls) == 1
    if issue == "missing":
        assert result.skipped == 1 and not result.ok
    elif issue == "failed":
        assert result.as_dict()["failed"] == [LAUNCH["name"]]
    elif issue == "invalid":
        assert not result.ran


@pytest.mark.parametrize("checks", [
    [{**LAUNCH, "page": "other.html"}],
    [{**LAUNCH, "steps": [{"do": "click", "target": "mot de passe"}]}],
    [{**LAUNCH, "steps": [{"do": "press", "key": "a"}]}],
    [{**LAUNCH, "steps": [{"do": "press", "key": "Enter", "times": 2}]}],
    [{**LAUNCH, "steps": [*LAUNCH["steps"], {"do": "click", "target": "Pause"}]}],
    [LAUNCH, {**LAUNCH, "steps": [{"do": "type", "text": "example"}]}],
    [LAUNCH, {**LAUNCH, "steps": [{"do": "wait", "ms": 0}]}],
    [LAUNCH] * 4,
])
def test_constraints_do_not_change_the_sent_actions(monkeypatch, checks):
    calls = []

    def post(_url, *, json, **kw):
        calls.append(json)
        return httpx.Response(504)

    monkeypatch.setattr(acceptance, "offered", lambda *_: (True, ""))
    monkeypatch.setattr(acceptance.httpx, "post", post)
    result = acceptance.run(cfg(), DOC, FRAME, checks, preview=True)
    assert len(calls) == 1 and calls[0]["accept"] == acceptance.clean(checks)
    assert "after_shot" not in calls[0] and not result.after


@needs_browser
@pytest.mark.parametrize("hidden_input", [False, True])
def test_project_action_in_chromium_has_one_gesture_and_private_forms_have_no_after(tmp_path, monkeypatch, hidden_input):
    html = TITLE + ("<input hidden>" if hidden_input else "")
    calls = []

    def post(_url, *, json, **kw):
        calls.append(json)
        rows, images = run(tmp_path, html=html, checks=json["accept"], width=json["widths"],
                           shots=json.get("shots", ()), enabled=json.get("after_shot"))
        return httpx.Response(200, json={**GOOD, "accept": rows, "shots": images})

    monkeypatch.setattr(acceptance, "offered", lambda *_: (True, ""))
    monkeypatch.setattr(acceptance.httpx, "post", post)
    doc = canvas_work.page_doc({"index.html": html})
    result = acceptance.run(cfg(), doc, FRAME, [LAUNCH], preview=True)
    assert len(calls) == 1 and result.ok and result.passed == 1
    assert result.outcomes[0].facts["text_after"].endswith("Piste libre")
    assert bool(result.after) is not hidden_input

MOTION = {**LAUNCH, "steps": [*LAUNCH["steps"], {"do": "wait", "ms": 550}, {"do": "wait", "ms": 250}],
          "expect": {"moving": True, "gone": "Arrivée"}}


@pytest.mark.parametrize("missing", ["motion", "pixels", "handler", "idle", "idle_change", "none"])
def test_launch_requires_motion_and_gesture_evidence(missing):
    raw = _response()
    raw["accept"][0]["facts"] = {"animated": missing == "idle", "pixels_changed": missing == "idle_change",
                                  "text_changed": False}
    raw["accept"][1]["facts"] = {"animated": False, "handlers": int(missing != "handler"),
                                  "moving_after": missing != "motion", "pixels_changed": missing != "pixels"}
    pair = acceptance._preview_pair([MOTION])
    assert pair[1]["steps"] == MOTION["steps"] and pair[1]["expect"] == MOTION["expect"]
    result = pagecheck.parse(raw, checks=pair)
    assert any(s.after for s in result.shots) == (missing == "none")


@needs_browser
@pytest.mark.parametrize("automatic", [False, True])
def test_delayed_motion_without_input_is_not_gameplay(tmp_path, automatic):
    html = TITLE.replace("function start() {", """function start() {
    document.querySelector("h1").animate([{transform:"translateY(0)"}, {transform:"translateY(340px)"}], 14000);""")
    if automatic:
        html += """<script>setTimeout(() => document.querySelector("h1").animate(
            [{transform:"translateX(0)"}, {transform:"translateX(360px)"}], 14000), 750)</script>"""
    checks = acceptance._preview_pair([MOTION])
    rows, images = run(tmp_path, checks=checks, html=html)
    assert rows[1]["pass"] and rows[1]["facts"]["moving_after"], rows
    result = pagecheck.parse({**GOOD, "accept": rows, "shots": images}, checks=checks)
    assert any(s.after for s in result.shots) is not automatic
