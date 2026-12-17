"""A usage check that concerns what only a phone shows is played on a phone.

Owner's report, 17/12/2026 (a mini-site of several pages): « le menu mobile s'ouvre et se ferme » was played at
1280 px, where the burger button is hidden, failed for no defect, and the model went on « fixing » a menu that
worked. The model that states a check says where it plays (``"at": "phone"``: 360 px, touch); the runner says in
/healthz whether it can (``check.accept.at``); a runner that cannot plays it at 1280 px and a failure there is said
unverified, never a defect. The runner here is a fake: what Bird Runner itself plays is its own test's to hold."""

from __future__ import annotations

import httpx

from birds.canvas import acceptance
from tests.test_edit_failures import play, runner_cfg  # noqa: F401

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


def test_a_runner_that_only_plays_wide_never_turns_a_hidden_phone_control_into_a_defect(runner_cfg, monkeypatch):  # noqa: F811
    monkeypatch.setattr(acceptance, "phone", lambda cfg, client=None: False)
    lost = {"name": MENU["name"], "pass": False, "ran": True, "why": "step click: no visible element matches « #burger »",
            "facts": {"controls": ["histoire", "contact"]}}  # fmt: skip
    browser = Browser(lost, {"name": "titre", "pass": True, "ran": True, "facts": {"text_after": "Loire"}})
    got = play(runner_cfg, browser, [MENU, TITLE])
    assert all("at" not in c for call in browser.sent for c in call)  # an older service refuses a field it does not know
    assert got.failures() == [] and got.skipped == 1 and got.passed == 1 and got.ok
    text = got.lines()
    assert "Incomplete checks are NOT a defect to fix" in text
    assert "not checked on a phone (this browser played it at 1280 px" in text and f"« {MENU['name']} »" in text
    assert got.as_dict()["failed"] == [] and got.as_dict()["skipped"] == 1
