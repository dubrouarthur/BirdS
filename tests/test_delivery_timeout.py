"""One real symptom: terminal arithmetic can pass without ever exercising the page."""

import pytest

from birds.canvas import pagecheck
from birds.web import atelier_turn, canvas_web, canvas_work
from tests.test_browser_retries import timeout
from tests.test_code_path import CHECKS, PAGE, result, script_accept
from tests.test_code_path import store as store
from tests.test_work_new_project import agent_for, checked


@pytest.mark.parametrize("heading", ["**Testé :**", "### Tests réussis", "Tested:", "✅ Verified:"])
def test_standalone_success_heading_cannot_certify_unconfirmed_page(heading):
    src = f"Calcul\n{heading}\n- 100 et 60 → **40 %** ✓\n- Prix 0 → Non calculable ✅\n\nAutre détail."
    kept = atelier_turn._without_verdict(src, unsaved=False, unconfirmed_page=True)
    assert heading not in kept and "✓" not in kept and "✅" not in kept
    assert "40 %" in kept and "Non calculable" in kept and "Autre détail." in kept
    assert atelier_turn._without_verdict(src, unsaved=False, only_unverified=True, command_checked=True) == src


def test_preserve_qualified_claims_and_examples():
    body = "Testé dans Node uniquement.\n\n```\n**Testé :**\n- oui ✓\n```\n\n> Tested:\nTesté ?"
    assert atelier_turn._without_verdict(body, unsaved=False, unconfirmed_page=True) == body


@pytest.mark.parametrize("visual", [True, False])
def test_second_attempt_sheds_optional_pictures_and_preserves_interactions(store, tmp_path, monkeypatch, visual):
    token, repo = store.new("Tasks", {"kind": "bird"})
    repo.commit({"index.html": PAGE.encode()}, "Write")
    calls = []

    def attempt(_cfg, _doc, _frame, **kw):
        calls.append((kw.get("shot", 1280), kw.get("shots")))
        return timeout() if len(calls) == 1 else checked()

    monkeypatch.setattr(canvas_web, "page_sees", lambda a: True)
    monkeypatch.setattr(pagecheck, "check", attempt)
    played = script_accept(monkeypatch, [result(True, True)])
    state = {}
    tool = canvas_work.check_tool(agent_for(tmp_path, []), token, "en", None, state, "Check",
                                  extra={"visual_edit": visual})
    tool.run({"checks": CHECKS})
    tool.run({"checks": CHECKS})
    assert calls == [(1280, True), (1280, True) if visual else (0, False)]
    assert len(played) == 1 and len(played[0]) == 2
