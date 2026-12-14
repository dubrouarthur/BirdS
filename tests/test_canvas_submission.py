"""A successful form check must observe the confirmation produced by Submit."""

import pytest

from birds.canvas import acceptance
from tests.test_code_path import agent_for, call, checked, fake_runner, new, say, script_checks, store  # noqa: F401
from tests.test_edit_failures import play, runner_cfg  # noqa: F401

FORM = ('<!doctype html><h1>Devis</h1><input id="client"><button id="submit">Valider</button>'
        '<output id="result"></output><script>document.getElementById("client").oninput = () => '
        'document.getElementById("result").textContent = "Devis validé";</script>')
SUBMIT = {"name": "Validation du devis",
          "steps": [{"do": "type", "target": "#client", "text": "Démo"}, {"do": "click", "target": "Valider"}],
          "expect": {"text": "Devis validé"}}


def receipt(check, **facts):
    return {"name": check["name"], "ran": True, "pass": True, "facts": facts}


@pytest.mark.usefixtures("fake_runner", "store")
@pytest.mark.parametrize(("repair", "lang"), [(True, "fr"), (False, "fr"), (False, "en")])
def test_premature_success_returns_to_the_model_then_replays_the_same_submission(tmp_path, monkeypatch, repair, lang):
    """Script model turns and runner responses. Keep the actual local Git tree and end gate."""
    script_checks(monkeypatch, [checked()])
    played = []

    def post(cfg, doc, frame, checks, session, client):
        fixed = 'getElementById("submit").onclick' in doc["code"]["files"][0]["text"]
        if checks[0]["name"] == SUBMIT["name"]:
            played.append((checks, fixed))
            rows = [receipt(checks[0], text_changed=True, text_after="Devis Valider Devis validé", last_step=fixed)]
        else:
            rows = [receipt(check, text_after="Devis Valider") for check in checks]
        return acceptance.parse({"ok": True, "accept": rows}, checks=checks)

    monkeypatch.setattr(acceptance, "_post", post)
    claim = "Tout fonctionne." if lang == "fr" else "Everything works."
    detail = "Le formulaire est dans index.html." if lang == "fr" else "The form is in index.html."
    answer = say(claim + " " + detail)
    turns = [call("project_write", path="index.html", content=FORM, message="Ajoute le formulaire"),
             call("check_page", checks=[SUBMIT]), answer]
    if repair:
        turns.append(call("project_edit", path="index.html", message="Valide au clic",
                          edits=[{"old": 'getElementById("client").oninput', "new": 'getElementById("submit").onclick'}]))
    run = new(agent_for(tmp_path, turns + [answer] * 6), words="Crée un formulaire de devis", lang=lang)
    assert any("final action" in m["content"] for m in run.messages if m["role"] == "user")
    checks = acceptance.clean([SUBMIT])
    assert played == ([(checks, False), (checks, True)] if repair else [(checks, False)])
    card = next(w for w in run.widgets if w["type"] == "pagecheck")
    assert card["scenarios"]["passed"] == int(repair)
    assert (card["status"] == "verified") is repair
    assert detail in run.answer and (claim in run.answer) is repair
    if repair:
        assert any(step.info.get("gate") and step.tool == "check_page" for step in run.steps)
    else:
        assert "Validation du devis" in run.answer


class OlderRunner:
    """The existing intermediate probe sees the message as soon as the field is filled."""

    def __init__(self, early):
        self.early = early
        self.batches = []

    def post(self, url, json=None, **kw):
        self.batches.append(json["accept"])
        rows = []
        for check in json["accept"]:
            typed = check["name"] == "__bird_after_input"
            appears = check["name"] == SUBMIT["name"] or (typed and self.early)
            row = receipt(check, text_after="Devis validé" if appears else "Devis Valider", text_changed=appears)
            if typed and appears:
                row["pass"] = False
            rows.append(row)
        return type("Response", (), {"status_code": 200, "json": lambda self: {"ok": True, "accept": rows}})()


@pytest.mark.parametrize("early", [True, False])
@pytest.mark.parametrize("waits", [0, 1, 2])
def test_an_existing_legacy_probe_can_disprove_an_inert_submit_without_an_extra_request(runner_cfg, early, waits):  # noqa: F811
    browser = OlderRunner(early)
    check = {**SUBMIT, "steps": SUBMIT["steps"] + [{"do": "wait", "ms": 100}] * waits}
    result = play(runner_cfg, browser, [check])
    assert result.ok is not early
    assert len(browser.batches) == 2 and len(browser.batches[-1]) == 2
    assert browser.batches[0] == acceptance.clean([check])
    assert browser.batches[-1][1]["steps"] == browser.batches[0][0]["steps"][:1]


@pytest.mark.parametrize("fault", ["wrong_order", "not_run", "duplicate", "bad_row"])
def test_a_misbound_receipt_cannot_clear_a_different_scenario(runner_cfg, fault):  # noqa: F811
    class BrokenRunner:
        def post(self, url, json=None, **kw):
            rows = [receipt(check, last_step=True) for check in json["accept"]]
            if fault == "wrong_order":
                rows.reverse()
            elif fault == "not_run":
                rows[0]["ran"] = False
            elif fault == "duplicate":
                rows[0] = rows[1]
            else:
                rows[0] = None
            return type("Response", (), {"status_code": 200, "json": lambda self: {"ok": True, "accept": rows}})()

    checks = [SUBMIT, {**SUBMIT, "name": "Autre page", "page": "other.html"}]
    outcome = play(runner_cfg, BrokenRunner(), checks)
    assert not outcome.ran and not outcome.ok and outcome.passed == 0


def test_a_wait_after_submission_is_not_the_action_under_test():
    check = {**SUBMIT, "steps": [*SUBMIT["steps"], {"do": "wait", "ms": 100}]}
    result = acceptance.parse({"ok": True, "accept": [receipt(check, last_step=False)]}, checks=[check])
    assert result.ok


def test_a_positive_last_step_receipt_only_proves_the_literal_step():
    # A message that appeared while waiting could also be a delayed reaction to typing.
    waited = {**SUBMIT, "steps": [*SUBMIT["steps"], {"do": "wait", "ms": 100}]}
    for check, needs_probe in [(SUBMIT, False), (waited, True)]:
        supplied = acceptance.clean([check])
        row = acceptance.parse({"ok": True, "accept": [receipt(check, last_step=True)]}, checks=supplied)
        probe = acceptance._intermediate_probe(supplied, {0: row.outcomes[0]}, [True])
        assert (probe is not None) is needs_probe


@pytest.mark.parametrize("trailing_wait", [False, True])
def test_a_reset_may_restore_the_initial_text_when_the_intermediate_value_was_proven(runner_cfg, trailing_wait):  # noqa: F811
    from tests.test_acceptance_reset import CHECKS, Browser

    class ResetRunner(Browser):
        def post(self, url, json=None, **kw):
            response = super().post(url, json=json, **kw)
            for row in response.json()["accept"]:
                if row["name"] == "restaurer":
                    row["facts"]["last_step"] = False  # the initial and final values match
            return response

    reset = CHECKS[1]
    if trailing_wait:
        reset = {**reset, "steps": [*reset["steps"], {"do": "wait", "ms": 100}]}
    result = play(runner_cfg, ResetRunner(), [CHECKS[0], reset])
    assert result.ok and result.outcomes[-1].facts["return_verified"]
    assert play(runner_cfg, ResetRunner(probe=True), [reset]).ok
    assert not play(runner_cfg, ResetRunner(), [reset]).ok
