"""A usage check that concerns what only a phone shows is played on a phone.

Owner's report, 17/12/2026 (a mini-site of several pages): « le menu mobile s'ouvre et se ferme » was played at
1280 px, where the burger button is hidden, failed for no defect, and the model went on « fixing » a menu that
worked. The model that states a check says where it plays (``"at": "phone"``: 360 px, touch); the runner says in
/healthz whether it can (``check.accept.at``); a runner that cannot does not play it at all: « not checked on a
phone », never a defect, never a pass, never an action whose state is uncertain (review 17/12/2026). The runner here is
a fake: what Bird Runner itself plays is its own test's to hold."""

from __future__ import annotations

import httpx
import pytest

from birds.canvas import acceptance
from birds.web import canvas_work
from tests.test_code_path import store  # noqa: F401 - the fixture, used by name
from tests.test_edit_failures import play, runner_cfg  # noqa: F401
from tests.test_work_new_project import agent_for, checked, script_checks

MENU = {"name": "le menu mobile s'ouvre", "at": "phone", "steps": [{"do": "click", "target": "#burger"}],
        "expect": {"text": "Contact"}}
TITLE = {"name": "titre", "steps": [{"do": "wait", "ms": 0}], "expect": {"text": "Loire"}}
SITE = """<!doctype html><html lang=fr><head><meta charset=utf-8><meta name=viewport content="width=device-width">
<title>Loire</title><style>#burger{display:none}nav{display:flex;gap:1rem}
@media (max-width:700px){#burger{display:block}nav{display:none}nav.open{display:block}}</style></head><body>
<h1>Loire</h1><button id=burger aria-label="Menu" aria-expanded=false>☰</button>
<nav id=nav><a href="#a">Histoire</a><a href="#c">Contact</a></nav>
<script>const b=document.getElementById('burger'),n=document.getElementById('nav');
b.onclick=()=>{b.setAttribute('aria-expanded',String(n.classList.toggle('open')));};</script></body></html>"""


class Browser:
    def __init__(self, *rows):
        self.rows, self.sent = rows, []

    def post(self, url, json, **kwargs):
        self.sent.append(json["accept"])
        return httpx.Response(200, json={"ok": True, "accept": [r for r in self.rows if r["name"] in
                                                                {c["name"] for c in json["accept"]}]})


def test_the_model_says_where_a_check_plays_and_nothing_else_is_kept():
    assert acceptance.SCHEMA["items"]["properties"]["at"] == {"type": "string", "enum": ["phone"]}
    assert '"at":"phone"' in acceptance.HOW and "360 px" in acceptance.HOW
    kept = acceptance.clean([MENU, {**TITLE, "at": "tablet"}, {**TITLE, "name": "t2", "at": 360}])
    assert [c.get("at") for c in kept] == ["phone", None, None]


def test_a_runner_that_plays_on_a_phone_is_sent_the_field_and_the_result_says_where(runner_cfg, monkeypatch):  # noqa: F811
    monkeypatch.setattr(acceptance, "phone", lambda cfg, client=None: True)
    browser = Browser({"name": MENU["name"], "pass": True, "ran": True,
                       "facts": {"width": 360, "text_at_start": False, "text_before": "Loire ☰", "text_after": "Loire Contact"}},
                      {"name": "titre", "pass": True, "ran": True, "facts": {"text_after": "Loire Histoire Contact"}})  # fmt: skip
    got = play(runner_cfg, browser, [MENU, TITLE])
    assert browser.sent[0][0]["at"] == "phone" and "at" not in browser.sent[0][1]
    # « Contact » stands on the wide page at load: that is not what the phone showed, the check is not vacuous
    assert got.ok and not got.outcomes[0].vacuous
    assert f"- ok on a phone (360 px, touch): {MENU['name']}" in got.lines() and "- ok: titre" in got.lines()


def test_a_runner_that_only_plays_wide_never_plays_a_phone_check(runner_cfg, monkeypatch):  # noqa: F811
    monkeypatch.setattr(acceptance, "phone", lambda cfg, client=None: False)
    # whatever the wide page would answer: a hidden burger (a failure), or a button also shown there (a pass that would
    # claim a touch control checked on a phone, review 17/12/2026)
    for row in ({"name": MENU["name"], "pass": False, "ran": True, "why": "step click: no visible element matches "
                 "« #burger »", "facts": {"controls": ["histoire", "contact"]}},
                {"name": MENU["name"], "pass": True, "ran": True, "facts": {"text_after": "Loire Contact"}}):
        browser = Browser(row, {"name": "titre", "pass": True, "ran": True, "facts": {"text_after": "Loire"}})
        got = play(runner_cfg, browser, [MENU, TITLE])
        assert [[c["name"] for c in call] for call in browser.sent] == [["titre"]]  # never sent: no « at » either
        menu, title = got.outcomes
        assert menu.unplayable and not menu.passed and not menu.timed and not menu.ran and title.passed
        assert got.failures() == [] and got.skipped == 0 and got.passed == 1 and len(got.played) == 1 and got.ok
        text = got.lines()
        assert "Acceptance checks: 1/1 passed." in text and f"- ok: {MENU['name']}" not in text
        assert "not checked on a phone" in text and f"« {MENU['name']} »" in text
        assert "Incomplete checks" not in text and "may have started" not in text
        assert got.as_dict() == {"status": "ran", "reason": "", "passed": 1, "total": 1, "failed": [], "skipped": 0,
                                 "phone_only": [MENU["name"]]}
    # only phone checks: nothing is sent, not even the page-at-load probe
    browser = Browser()
    got = play(runner_cfg, browser, [MENU])
    assert browser.sent == [] and got.ran and not got.ok and got.outcomes[0].unplayable


def test_a_phone_check_is_never_judged_by_the_wide_page_at_load(runner_cfg, monkeypatch):  # noqa: F811
    # rows shaped like today's runner (no text_at_start, no text_before): « Contact » stands in the wide page's nav,
    # the phone shows it only once the burger opened it (review 17/12/2026)
    monkeypatch.setattr(acceptance, "phone", lambda cfg, client=None: True)
    browser = Browser({"name": MENU["name"], "pass": True, "ran": True, "facts": {"width": 360, "text_after": "Loire Contact"}},
                      {"name": "titre", "pass": True, "ran": True, "facts": {"text_after": "Loire Histoire Contact"}})  # fmt: skip
    got = play(runner_cfg, browser, [MENU, TITLE])
    assert got.ok and not got.outcomes[0].vacuous and got.outcomes[0].passed
    # the same check played wide is judged by that page, as before
    wide = {**MENU, "name": "le menu s'ouvre"}
    wide.pop("at")
    browser = Browser({"name": wide["name"], "pass": True, "ran": True, "facts": {"text_after": "Loire Contact"}},
                      {"name": "titre", "pass": True, "ran": True, "facts": {"text_after": "Loire Histoire Contact"}})  # fmt: skip
    assert play(runner_cfg, browser, [wide, TITLE]).outcomes[0].vacuous


ADD = {"name": "ajoute une tâche", "steps": [{"do": "click", "target": "Ajouter"}], "expect": {"text": "Pain"}}


@pytest.mark.parametrize("lang", ["fr", "en"])
def test_a_phone_check_left_unplayed_is_no_uncertain_action_and_hides_no_real_failure(store, tmp_path, monkeypatch,  # noqa: F811
                                                                                     runner_cfg, lang):  # noqa: F811
    # review 17/12/2026: a phone check failed at 1280 px was marked « timed »: an action that may have started, so every
    # replay on the revision was refused, ON_FAILED was dropped for a real failure, the person read « Certaines
    # actions ont pu démarrer », and « Reprendre la vérification » was offered for a check that can never run here
    monkeypatch.setattr(acceptance, "phone", lambda cfg, client=None: False)
    real = acceptance.run
    token, repo = store.new("Liste", {"kind": "bird"})
    repo.commit({"index.html": SITE.encode()}, "Page")
    for added in (True, False):
        row = ({"name": ADD["name"], "pass": True, "ran": True, "facts": {"text_after": "Pain"}} if added else
               {"name": ADD["name"], "pass": False, "ran": True, "why": "the text « Pain » is not on the page",
                "facts": {"text_after": "Loire"}})  # fmt: skip
        browser = Browser(row)
        monkeypatch.setattr(acceptance, "run", lambda cfg, doc, frame, checks, browser=browser, **kw: real(
            runner_cfg, doc, frame, checks, session="s", client=browser))
        script_checks(monkeypatch, [checked()] * 3)
        project: dict = {}
        tool = canvas_work.check_tool(agent_for(tmp_path, []), token, lang, None, project, "Check")
        text = tool.run({"checks": [MENU, ADD]})
        page = project["last_page"]
        assert "uncertain_actions" not in project and not page.get("incomplete") and "coverage" not in page
        assert "not checked on a phone" in text and "may already have started" not in text
        assert (canvas_work.ON_FAILED in text) is (not added)
        assert page["accept"]["phone_only"] == [MENU["name"]]
        labels = [c["label"] for c in canvas_work.chips(project, lang, repo)]
        assert "Reprendre la vérification" not in labels and "Resume verification" not in labels
        assert "may already have started" not in tool.run({})  # the saved checks replay
        said = " ".join(canvas_work.verified_lines(project, repo.ref(), lang))
        assert ("non jouée sur téléphone" if lang == "fr" else "not played on a phone") in said
        assert f"« {MENU['name']} »" in said and "Certaines actions" not in said
    # a phone check alone (a project of its own): said as such, never « flows still to verify »
    token, repo = store.new("Menu", {"kind": "bird"})
    repo.commit({"index.html": SITE.encode()}, "Page")
    project = {}
    tool = canvas_work.check_tool(agent_for(tmp_path, []), token, lang, None, project, "Check")
    tool.run({"checks": [MENU]})
    said = " ".join(canvas_work.verified_lines(project, repo.ref(), lang))
    assert said.endswith("Vérification d'usage non jouée sur téléphone (ce navigateur ne joue qu'en grand écran) : "
                          f"« {MENU['name']} »." if lang == "fr" else "Usage check not played on a phone (this browser "
                          f"plays on a wide screen only): « {MENU['name']} ».")
    assert "uncertain_actions" not in project and not project["last_page"].get("incomplete")
