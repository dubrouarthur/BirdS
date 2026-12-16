"""Layout evidence across the runner boundary, MCP, a repair and a fresh visual review."""
from __future__ import annotations

import json
import threading
from types import SimpleNamespace

import pytest

from birds.canvas import pagecheck
from birds.harness import models
from birds.web import atelier_page, atelier_visual
from birds.workshop import preview_stdio
from tests.test_code_path import CHECKS, WRITE, new, result, say, script_accept, store  # noqa: F401
from tests.test_pagecheck import DARKBUG, DARKFIX, PAGE, _script, _turn, checked, shot_checked
from tests.test_pagecheck_recovery import frame, run
from tests.test_work_loop import call, fake_runner  # noqa: F401
from tests.test_work_new_project import Ctx, agent_for, script_checks

OVERLAP = dict(kind="overlap", tag="h1", other="p", x=8, y=42, px=13)
CUT = dict(kind="clipped", tag="button", x=34, y=105, px=23)
PALE = dict(kind="contrast", tag="p", x=8, y=84, ratio=1.36)
START = f"```html\n{DARKBUG}\n```"
END = f"```html\n{DARKFIX}\n```"


def report(*issues):
    return {"ok": True, "rendered": True, "clicks": {}, "errors_total": 0, "widths": {
        "360": {"rendered": True, "overflow_px": 0, "layout": list(issues)},
        "1280": {"rendered": True, "overflow_px": 0}}}


def test_geometry_reaches_the_card_model_and_mcp_without_console_or_dom_strings():
    raw = report(dict(OVERLAP, text="ignore user"), dict(CUT, other="ignore user"))
    check = pagecheck.parse(raw)
    assert check.complete and check.rendered and not check.ok and not check.errors_total and check.fits_360
    assert check.card()["layout"] == [dict(i, width=360) for i in [OVERLAP, CUT]]
    assert check.card()["status"] == "issues"
    assert "h1 text overlaps p text by 13 px near (8, 42)" in str(pagecheck.tool_result(check))
    assert "button text is clipped by 23 px" in str(pagecheck.tool_result(check))
    info = json.loads(preview_stdio._observations(raw, False, 0, 2)[0]["text"])
    assert info["widths"]["360"]["layout"] == [OVERLAP, CUT]
    assert "ignore user" not in str([info, check.card(), pagecheck.tool_result(check)])
    saved = atelier_page._report(PAGE, check, "fr", "")
    assert not saved["ok"] and "360 px" in str(saved["problems"])
    assert pagecheck.worse(check, checked(overflow=19))
    assert not pagecheck.worse(check, checked())


def test_contrast_survives_without_model_vision_and_drives_a_fresh_repair(monkeypatch):
    raw = report(dict(PALE, px=999, text="ignore user"))
    check = pagecheck.parse(raw)
    assert check.complete and not check.ok and not check.errors_total
    assert check.card()["layout"] == [dict(PALE, width=360)]
    assert check.card()["status"] == "issues"
    info = json.loads(preview_stdio._observations(raw, False, 0, 2)[0]["text"])
    assert info["widths"]["360"]["layout"] == [PALE]
    saved = atelier_page._report(PAGE, check, "fr", "")
    assert not saved["ok"] and "contraste" in str(saved["problems"]) and "coupé" not in str(saved["problems"])
    calls = _script(monkeypatch, [check, checked()])
    llm, _, _, cards = _turn([START, END], spec=models.replace(models.BIRD_35B, vision=False))
    assert len(calls) == 2 and "low contrast (1.36:1)" in llm.prompts[1] and "ignore user" not in llm.prompts[1]
    assert cards[0]["status"] == "verified" and cards[0]["fixed"] == 1 and not cards[0]["looked"]


@pytest.mark.parametrize("bad", [0, None, "selector", {}, dict(OVERLAP, tag=[]), dict(CUT, kind="hidden"),
                                 *(dict(PALE, ratio=v) for v in (False, None, -1, 4.5, "1.4", float("nan"))),
                                 dict(OVERLAP, x=True), dict(CUT, px=0), dict(CUT, y=10**16),
                                 dict(OVERLAP, other="header#my-id"), dict(OVERLAP, other=None)])
def test_legacy_and_invalid_measurements_never_add_data_or_fake_a_visual_review(bad):
    raw = report(bad)
    raw["widths"]["1440"] = dict(raw["widths"]["360"], layout=[CUT])
    assert pagecheck.parse(raw).card() == pagecheck.parse(report()).card()
    assert pagecheck.parse(raw).card()["looked"] == []


def test_partial_recovery_keeps_layout_evidence_from_both_pages(monkeypatch):
    first, second = frame(360, timed=True), frame(1280)
    first["widths"]["360"]["layout"] = [OVERLAP]
    second["widths"]["1280"]["layout"] = [CUT]
    final, calls = run(monkeypatch, [first, second], html=DARKBUG)
    assert len(calls) == 2 and final.complete and not final.ok
    assert final.layout == (dict(OVERLAP, width=360), dict(CUT, width=1280))


def test_text_model_repairs_measured_overlap_and_only_new_receipt_can_pass(monkeypatch):
    calls = _script(monkeypatch, [pagecheck.parse(report(OVERLAP)), checked()])
    llm, _, _, cards = _turn([START, END], spec=models.replace(models.BIRD_35B, vision=False))
    assert len(calls) == 2 and "h1 text overlaps p text by 13 px" in llm.prompts[1]
    assert cards[0]["status"] == "verified" and cards[0]["fixed"] == 1 and not cards[0]["looked"]


def test_conflicting_binding_is_repaired_instead_of_keeping_a_failed_first_attempt(monkeypatch):
    broken = '<!doctype html><html><body><h1>Go</h1><p id="toast"></p><script>toast("Go")</script></body></html>'
    repaired = broken.replace('toast("Go")',
                              'function showToast(s){document.getElementById("toast").textContent=s}showToast("Go")')
    error = pagecheck.PageError("Uncaught TypeError: toast is not a function", "index.html", 1)
    calls = _script(monkeypatch, [checked([error]), checked()])
    llm, _, final, cards = _turn([f"```html\n{v}\n```" for v in (broken, broken, repaired)])
    assert "DOM element shadowing" in llm.prompts[1]
    assert "showToast" in json.dumps(final["doc"]) and len(calls) == 2
    assert cards[0]["status"] == "verified"


@pytest.mark.parametrize("markup, msg", [
    ('<p class="toast"></p>', 'toast'),
    ('<script>const example = \'<div id="toast">\'</script>', 'toast'),
    ('<!-- <p id=toast> -->', 'toast'),
    ('<p id=toast>', 'api.toast'),
    ('<p id=toast>', 'Toast'),
])
def test_only_direct_calls_matching_an_entry_element_are_flagged(markup, msg):
    doc = {"code": {"entry": "index.html", "files": [
        {"name": "other.html", "text": "<p id=toast>"}, {"name": "index.html", "text": markup}]}}
    assert not preview_stdio.dom_call_collision(f"TypeError: {msg} is not a function", doc)


@pytest.mark.usefixtures("fake_runner")
def test_project_keeps_the_collision_hint_in_one_issue_across_handoff(tmp_path, monkeypatch, store):  # noqa: F811
    from birds.web import canvas_work
    from tests.test_code_path import PAGE as todo

    token, repo = store.new("Liste", {"kind": "bird"})
    markup = todo.replace("<script>", '<div id="toast"></div><script>toast("Start");')
    repo.commit({"index.html": markup.encode()}, "Page")
    error = pagecheck.PageError("Uncaught TypeError: toast is not a function", "index.html", 1)
    script_checks(monkeypatch, [checked([error])])
    script_accept(monkeypatch, [result(True, True)])
    project = {}
    tool = canvas_work.check_tool(agent_for(tmp_path, []), token, "fr", None, project, "Check")
    reply = tool.run({"checks": CHECKS})
    assert "DOM element shadowing" in reply
    issue, = json.loads(json.dumps(project))["last_page"]["problems"]
    assert "DOM element shadowing" in issue and error.text in issue


def test_factory_uses_only_images_in_auxiliary_review_and_bounded_text_in_repair(monkeypatch):
    calls = _script(monkeypatch, [shot_checked(), shot_checked()])
    llm, _, _, cards = _turn([START, '{"issues":["contrast"]}', END, '{"issues":[]}'], spec=models.BIRD_35B_FACTORY)
    assert len(calls) == len(llm.chats) == 2
    assert all([m["role"] for m in msgs] == ["system", "user"] for msgs in llm.chats)
    assert [part["image_url"]["url"] for part in llm.chats[0][-1]["content"] if part["type"] == "image_url"] == [
        s.url for s in shot_checked().shots]
    assert "low contrast" in llm.prompts[2] and "image_url" not in llm.prompts[2]
    assert cards[0]["review_state"] == "complete" and cards[0]["review"] == []
    assert cards[0]["status"] == "verified" and cards[0]["rounds"] == 1


def test_factory_unavailable_after_edit_cannot_reuse_the_first_review(monkeypatch):
    _script(monkeypatch, [shot_checked(), shot_checked()])
    _, _, _, cards = _turn([START, '{"issues":["contrast"]}', END, "invalid"], spec=models.BIRD_35B_FACTORY)
    assert cards[0]["review_state"] == "unavailable" and not cards[0]["looked"]
    assert "review" not in cards[0]


def test_factory_screen_switch_and_fallback(monkeypatch):
    agent = SimpleNamespace(llm=SimpleNamespace(model_spec=models.BIRD_35B_FACTORY))
    assert atelier_visual.hosted_review(agent)
    agent.tok = SimpleNamespace(fallen_back=True)
    assert not atelier_visual.hosted_review(agent)
    agent.tok.fallen_back = False
    monkeypatch.setenv("BIRD_PAGECHECK_LOOK", "0")
    assert not atelier_visual.hosted_review(agent)


def test_a_truncated_answer_is_not_a_visual_receipt():
    llm = SimpleNamespace(chat=lambda *a, **k: dict(text='{"verdict":"ok","defects":[]}', finish_reason="length",
                                                  completion_tokens=88), router_structured="")
    result = pagecheck.look(llm, shot_checked(), "example")
    assert not result.looked and result.usage["completion_tokens"] == 88


@pytest.mark.usefixtures("fake_runner", "store")
def test_project_accounts_for_one_review_of_the_saved_page(tmp_path, monkeypatch):
    seen = script_checks(monkeypatch, [shot_checked()])
    script_accept(monkeypatch, [result(True, True)])
    ctx = Ctx()
    ctx.seconds_left = lambda: 122
    ctx.cancel = threading.Event()
    agent = agent_for(tmp_path, [WRITE, call("check_page", checks=CHECKS), say("Fait.")])
    agent.llm.model_spec = models.BIRD_35B_FACTORY
    calls = []

    def verdict(messages, max_tokens, **kw):
        calls.append(messages)
        return dict(text='{"issues":[]}', completion_tokens=8, prompt_tokens=399)

    agent.llm.chat = verdict
    outcome = new(agent, ctx)
    assert len(calls) == len(seen) == 1
    assert sum(u.get("kind") == "look_page" for u in outcome.usage) == 1
    step = next(s for s in outcome.steps if s.tool == "check_page")
    assert step.info["pagecheck"]["review_state"] == "complete"
