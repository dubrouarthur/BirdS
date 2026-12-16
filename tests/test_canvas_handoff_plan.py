"""One task list across chat, the HTML canvas and signed work continuations."""

from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from birds.canvas import codekit, pagecheck
from birds.harness import agentfirst, models
from birds.harness.agent import Run
from birds.web.backends import _canvas_with_plan
from tests.test_agent_first import call
from tests.test_canvas import _chat
from tests.test_pagecheck import FIXED, PAGE, _script, checked
from tests.test_web import harness_app

ASK = "Crée un mini-site sur les châteaux de la Loire"
TASKS = [{"text": "Préparer les repères", "status": "done"},
         {"text": "Ajouter une carte de Villandry", "status": "in_progress"},
         {"text": "Contrôler la navigation", "status": "pending"}]


def request_page(monkeypatch, result, tasks=None):
    monkeypatch.delenv("BIRD_AGENT_FIRST", raising=False)
    monkeypatch.setattr(codekit, "decide", lambda *a, **k: codekit.Picked())
    checks = _script(monkeypatch, [result])
    tools = [call("todo_write", todos=tasks)] if tasks else []
    app, llm = harness_app([*tools, call("create_in_canvas", kind="code", request=ASK),
                            f"```html\n{FIXED}\n```"], config={"agent_first": True})
    llm.model_spec = models.BIRD_35B
    with TestClient(app) as client:
        events = _chat(client, ASK)
    assert len(checks) == 1
    answer = next(e for e in events if e["type"] == "answer")
    return events, answer, llm


def test_model_plan_survives_the_writer_without_injecting_instructions(monkeypatch):
    events, answer, llm = request_page(monkeypatch, checked(), TASKS)
    plan = answer["plan"]
    assert plan["source"] == "model" and plan["done"] == 1 and plan["partial"] and plan["final"]
    assert [i["label"] for i in plan["items"]] == [t["text"] for t in TASKS]
    # The writer cannot close a task by rendering a page. No model label enters a follow-up prompt.
    assert not plan.get("missing") and "Villandry" in answer["memo"]
    assert "Villandry" not in llm.prompts[-1]
    steps = [(e["index"], e["tool"]) for e in events if e["type"] == "step" and e["status"] == "done"]
    assert steps == [(0, "todo_write"), (1, "create_in_canvas"), (2, "check_page")]
    assert not answer["sources"]


@pytest.mark.parametrize("valid", [True, False])
def test_unplanned_html_shows_one_dynamic_list_and_requires_a_final_receipt(monkeypatch, valid):
    result = checked() if valid else pagecheck.unavailable("runner_down")
    events, answer, _ = request_page(monkeypatch, result)
    plans = [e for e in events if e["type"] == "plan"]
    statuses = [[i["status"] for i in p["items"]] for p in plans]
    assert statuses == [["running", "todo"], ["done", "running"], ["done", "done" if valid else "todo"]]
    assert events.index(plans[0]) < next(i for i, e in enumerate(events) if e["type"] == "canvas")
    assert answer["plan"] == {k: v for k, v in plans[-1].items() if k != "type"}
    assert answer["plan"]["partial"] is not valid


def test_checked_model_boxes_cannot_override_a_browser_outage(monkeypatch):
    tasks = [dict(t, status="done") for t in TASKS]
    _, answer, _ = request_page(monkeypatch, pagecheck.unavailable("time"), tasks)
    assert answer["plan"]["partial"] and answer["plan"]["missing"] == ["Vérifier dans le navigateur"]


def test_signed_work_resume_keeps_only_the_latest_list_outside_the_model_messages():
    events = []
    ctx = SimpleNamespace(emit=events.append)
    latest = agentfirst.todo_plan(TASKS[1:], "fr")
    original = agentfirst.todo_plan(TASKS, "fr", final=True)

    def pause():
        ctx.emit({"type": "plan", **latest})
        return Run(stop_reason="continue", state={"k": "work", "messages": [], "project": {}})

    checkpoint = _canvas_with_plan(ctx, pause, "fr", offset=3, plan=original)
    state = checkpoint.state
    assert state["project"] == {} and state["messages"] == [] and state["canvas_progress"]["offset"] == 3
    assert not events[-1]["final"]
    result = Run(stop_reason="answer")
    result.canvas = {"doc": PAGE}
    completed = _canvas_with_plan(ctx, lambda: result, "fr", **state["canvas_progress"])
    assert completed.plan["final"] and completed.plan["items"] == latest["items"]
    assert completed.plan["partial"] and len(events) == 2


@pytest.mark.parametrize("card", [
    {}, {"status": "issues"}, {"status": "verified"},
    {"status": "verified", "rendered": True, "scenarios": {"pending": 1, "total": 2, "passed": 1}},
    {"status": "verified", "rendered": True, "scenarios": {"total": 2, "passed": 1}},
])
def test_only_the_retained_version_counts(card):
    ctx = SimpleNamespace(emit=lambda _: None)
    run = Run(stop_reason="answer", widgets=[{"type": "pagecheck", **card}])
    run.canvas = {"doc": PAGE}
    out = _canvas_with_plan(ctx, lambda: run, "en", offset=1)
    assert out.plan["done"] == 1 and out.plan["missing"] == ["Check in the browser"]


def test_no_browser_checklist_for_a_script():
    ctx = SimpleNamespace(emit=lambda e: pytest.fail(str(e)))
    run = Run(stop_reason="answer")
    run.canvas = {"doc": {"kind": "code", "code": {"lang": "py", "text": "print(2)"}}}
    assert _canvas_with_plan(ctx, lambda: run, "fr", offset=1).plan is None


@pytest.mark.parametrize("failure", ["empty", "truncated", "store"])
def test_attempting_a_write_does_not_count_as_delivery(failure):
    events = []
    ctx = SimpleNamespace(emit=events.append)

    def build():
        ctx.emit({"type": "step", "tool": "project_write", "status": "running", "arguments": {"path": "index.html"}})
        ctx.emit({"type": "step", "tool": "check_page", "status": "running"})
        run = Run(stop_reason="answer", widgets=[checked().card()])
        if failure != "empty":
            run.canvas = {"doc": PAGE}
        if failure == "truncated":
            run.widgets[0]["source_incomplete"] = True
        if failure == "store":
            run.report["project_error"] = "store_error"
        return run

    out = _canvas_with_plan(ctx, build, "fr", offset=1)
    assert events[0]["type"] == "plan" and events[0]["done"] == 0
    assert all(e["done"] == 0 for e in events if e["type"] == "plan")
    assert out.plan["done"] == 0 and out.plan["partial"]


def test_new_model_snapshot_overrides_automatic_list_and_keeps_real_count():
    events = []
    ctx = SimpleNamespace(emit=events.append)
    latest = agentfirst.todo_plan(TASKS, "fr")

    def build():
        ctx.emit({"type": "canvas", "phase": "stream", "kind": "code", "doc": PAGE})
        ctx.emit({"type": "plan", **latest})
        ctx.emit({"type": "step", "tool": "check_page", "status": "running"})
        run = Run(stop_reason="answer", widgets=[checked().card()])
        run.canvas = {"doc": PAGE}
        return run

    out = _canvas_with_plan(ctx, build, "fr", offset=1)
    assert [e["source"] for e in events if e["type"] == "plan"] == ["canvas", "model", "model"]
    assert out.plan["done"] == 1 and out.plan["items"] == latest["items"]


def page_plan(card, lang="fr", *, doc=PAGE, report=None):
    ctx = SimpleNamespace(emit=lambda _: None)
    run = Run(stop_reason="answer", widgets=[card])
    run.report.update(report or {})
    run.canvas = {"doc": doc}
    return _canvas_with_plan(ctx, lambda: run, lang, offset=1).plan


@pytest.mark.parametrize("lang", ["fr", "en"])
def test_one_screenshot_and_timeout_do_not_erase_a_saved_page_or_verify_it(lang):
    card = {**checked().card(lang), "status": "issues", "timed_out": True, "widths": [360],
            "overflow_1280": None, "previews": [{"width": 360}]}
    plan = page_plan(card, lang)
    assert plan["done"] == 1 and plan["partial"]
    assert plan["items"][0]["status"] == "done"
    assert plan["missing"] == [plan["items"][1]["label"]]
    assert "360" in plan["items"][1]["note"] and "1280" in plan["items"][1]["note"]
    draft = page_plan({**card, "source_incomplete": True}, lang)
    assert draft["done"] == 0 and draft["partial"]
    assert draft["items"][0]["label"] == ("Terminer la page" if lang == "fr" else "Finish the page")
    assert draft["items"][0]["note"] == ("Brouillon disponible" if lang == "fr" else "Draft available")
    assert draft["missing"] == [i["label"] for i in draft["items"]]


@pytest.mark.parametrize("override", [
    {"widths": [360]}, {"timed_out": True}, {"fits_360": False}, {"errors": 1}, {"click_errors": 1},
    {"overflow_1280": 45}, {"review": ["Contrast"]}, {"scenarios": {"total": 2, "passed": 2, "rewritten": 1}},
    {"scenarios": {"total": 2, "passed": 2, "reason": "timeout"}}, {"scenarios": {"total": 0, "passed": 0}},
])
def test_canvas_plan_checks_browser_evidence_even_when_card_status_is_green(override):
    plan = page_plan({**checked().card(), **override})
    assert plan["partial"] and plan["done"] == 1 and plan["missing"] == ["Vérifier dans le navigateur"]


def test_a_visual_check_does_not_claim_user_scenarios():
    plan = page_plan({**checked().card(), "render_only": True})
    assert plan["done"] == 2 and not plan["partial"]
    assert plan["items"][1]["note"] == "Affichage seul"


def test_html_snapshot_alone_does_not_confirm_saving_a_project():
    plan = page_plan(checked().card(), report={"project_error": "store_error"})
    assert plan["done"] == 0 and plan["partial"]
    assert plan["items"][0]["note"] == "Enregistrement non confirmé"


def test_plan_checks_the_actual_files_even_without_a_source_warning():
    # Project previews can report just “issues”. An earlier successful render
    # or a CSS stub cannot substitute for the stylesheet of the final version.
    files = [{"name": "index.html", "lang": "html",
              "text": '<link rel="stylesheet" href="theme.css"><h1>Chambord</h1>'},
             {"name": "theme.css", "lang": "css", "text": "/* À venir */"}]
    doc = {"kind": "code", "code": {"files": files}}
    plan = page_plan(checked().card(), doc=doc)
    assert plan["done"] == 0 and plan["partial"]
    assert plan["items"][0]["note"] == "Brouillon disponible"
    files[1]["text"] = "h1 {color: navy}"
    fixed = page_plan(checked().card(), doc=doc)
    assert fixed["done"] == 2 and not fixed["partial"]
