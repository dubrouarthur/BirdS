"""Layout evidence across the runner boundary, MCP, a repair and a fresh visual review."""
from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from birds.canvas import pagecheck
from birds.harness import models
from birds.web import atelier_page, atelier_visual
from birds.workshop import preview_stdio
from tests.test_pagecheck import DARKBUG, DARKFIX, PAGE, _script, _turn, checked, shot_checked
from tests.test_pagecheck_recovery import frame, run

OVERLAP = dict(kind="overlap", tag="h1", other="p", x=8, y=42, px=13)
CUT = dict(kind="clipped", tag="button", x=34, y=105, px=23)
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


@pytest.mark.parametrize("bad", [0, None, "selector", {}, dict(OVERLAP, tag=[]), dict(CUT, kind="hidden"),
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
