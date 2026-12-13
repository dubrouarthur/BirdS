"""Bird Runner v10's acceptance checks (deploy/runner/check_page.cjs ``accept``, runner.py ``accept_request``): the
steps a person would do, stated by the model that wrote the page (birds/canvas/acceptance.py), played in the real
headless Chromium of the sandbox, and what was observed. The service is started for real (tests/test_runner_check.py);
the tests skip without Chromium. What they hold, each found on a page of this morning's journeys (11/12/2026):

- a to-do list whose Enter key adds nothing fails « Enter adds the task » (the typed text in the field is not proof);
- a button that does nothing fails, a control that does not exist is named with the controls the page has;
- a canvas game: a handled key passes, a key no handler takes fails, however the canvas animates;
- a pause that cannot be resumed fails « moving again » (the live snake of 11/12/2026);
- the checks are data: unknown verbs, key names or fields are refused by the service (400)."""

from __future__ import annotations

from types import SimpleNamespace

import httpx
import pytest

from birds.canvas import acceptance
from birds.web.canvas_web import FRAME_CSP, FRAME_HTML
from tests.test_runner_check import CHROMIUM, NODE, PLAYWRIGHT, TOKEN, body, check, needs_browser, page, start, stop

TODO = """<!doctype html><html lang=fr><head><meta charset=utf-8><title>Todo</title></head><body><h1>Tâches</h1>
<input id=t placeholder="Nouvelle tâche"><button id=add>Ajouter</button><button id=clear>Tout effacer</button><ul id=l></ul>
<script>const l=document.getElementById('l'),t=document.getElementById('t');
function add(){ if(!t.value.trim())return; const li=document.createElement('li'); li.textContent=t.value;
  const b=document.createElement('button'); b.textContent='Supprimer'; b.onclick=()=>li.remove(); li.append(b); l.append(li); t.value=''; }
document.getElementById('add').onclick=add;</script></body></html>"""
GAME = """<!doctype html><html><head><meta charset=utf-8><title>Jeu</title></head><body>
<canvas id=c width=300 height=200></canvas><button id=start>Démarrer</button>
<script>const c=document.getElementById('c').getContext('2d');let x=10,on=false,t=0;
function draw(){c.fillStyle='#000';c.fillRect(0,0,300,200);c.fillStyle='#0f0';c.fillRect(x,90,20,20);}
setInterval(()=>{ if(on){ x=(x+3)%280; draw(); } },30); draw();
document.addEventListener('keydown',e=>{ if(e.key==='ArrowRight'){ on=true; } else if(e.key===' '){ on=false; } });</script></body></html>"""


@pytest.fixture(scope="module")
def service():
    if not (CHROMIUM and PLAYWRIGHT and NODE):
        pytest.skip("no Chromium / playwright-core here")
    p, url, work = start(RUNNER_CHECKS_PER_MIN="60")
    if not httpx.get(url + "/healthz", timeout=5).json().get("browser"):
        stop(p, work)
        pytest.skip("the runner found no browser here")
    yield url, work
    stop(p, work)


def accept(url, html, checks, session):
    r = check(url, body(page(html), session, widths=[1280], shot=0, clicks=False, accept=checks))
    assert r.status_code == 200, r.text
    return {row["name"]: row for row in r.json()["accept"]}


@needs_browser
def test_health_says_the_runner_plays_acceptance_checks(service):
    url, _ = service
    h = httpx.get(url + "/healthz", timeout=5).json()
    assert h["version"] >= 10 and h["check"]["accept"] == {"max": 6, "steps": 8}
    cfg = SimpleNamespace(runner_url=url, runner_token=TOKEN, conversation_id="acc-health")
    assert acceptance.offered(cfg) == (True, "")


@needs_browser
def test_a_todo_list_whose_enter_key_adds_nothing_is_caught(service):
    url, _ = service
    got = accept(url, TODO, [
        {"name": "bouton", "steps": [{"do": "type", "target": "Nouvelle tâche", "text": "Pain"},
                                     {"do": "click", "target": "Ajouter"}], "expect": {"text": "Pain"}},
        {"name": "entrée", "steps": [{"do": "type", "target": "#t", "text": "Lait", "enter": True}],
         "expect": {"text": "Lait"}},
        {"name": "supprimer", "steps": [{"do": "type", "target": "#t", "text": "Oeufs"}, {"do": "click", "target": "Ajouter"},
                                        {"do": "click", "target": "Supprimer"}], "expect": {"gone": "Oeufs"}},
        {"name": "inerte", "steps": [{"do": "click", "target": "Tout effacer"}], "expect": {"changed": True}},
        {"name": "absent", "steps": [{"do": "click", "target": "Filtrer"}], "expect": {"changed": True}}], "acc-todo")  # fmt: skip
    assert got["bouton"]["pass"] and got["supprimer"]["pass"], got
    assert not got["entrée"]["pass"] and "« Lait » is not on the page" in got["entrée"]["why"]
    assert not got["inerte"]["pass"] and "nothing" in got["inerte"]["why"]
    assert not got["absent"]["pass"] and "ajouter" in got["absent"]["facts"]["controls"]
    # Text checks keep the actual DOM observations. Unmeasured pixels are not proof of stillness.
    assert got["bouton"]["facts"]["text_changed"] is True
    assert got["entrée"]["facts"]["text_changed"] is False
    for name in ("bouton", "entrée", "supprimer"):
        assert {"animated", "pixels_changed"}.isdisjoint(got[name]["facts"])
    assert got["inerte"]["facts"]["animated"] is False
    assert got["inerte"]["facts"]["pixels_changed"] is False


@needs_browser
def test_a_canvas_game_is_judged_on_its_keys_and_on_whether_it_moves(service):
    url, _ = service
    got = accept(url, GAME, [
        {"name": "droite lance", "steps": [{"do": "press", "key": "ArrowRight"}], "expect": {"moving": True}},
        {"name": "au repos", "steps": [{"do": "wait", "ms": 200}], "expect": {"moving": False}},
        {"name": "pause", "steps": [{"do": "press", "key": "ArrowRight"}, {"do": "press", "key": "Space"}],
         "expect": {"moving": False}},
        # the live snake of 11/12/2026: Space paused and nothing resumed
        {"name": "reprise", "steps": [{"do": "press", "key": "ArrowRight"}, {"do": "press", "key": "Space"},
                                      {"do": "press", "key": "Space"}], "expect": {"moving": True}},
        {"name": "bouton inerte", "steps": [{"do": "click", "target": "Démarrer"}], "expect": {"changed": True}}], "acc-game")  # fmt: skip
    assert got["droite lance"]["pass"] and got["au repos"]["pass"] and got["pause"]["pass"]
    assert not got["reprise"]["pass"] and "not moving after the steps" in got["reprise"]["why"]
    assert not got["bouton inerte"]["pass"]


@needs_browser
def test_the_harness_side_reads_the_same_run(service):
    url, _ = service
    cfg = SimpleNamespace(runner_url=url, runner_token=TOKEN, conversation_id="acc-harness")
    doc = {"kind": "code", "code": {"files": [{"name": "index.html", "lang": "html", "text": TODO}]}}
    res = acceptance.run(cfg, doc, (FRAME_HTML, FRAME_CSP), [
        {"name": "entrée", "steps": [{"do": "type", "target": "#t", "text": "Lait", "enter": True}], "expect": {"text": "Lait"}},
        {"name": "bouton", "steps": [{"do": "type", "target": "#t", "text": "Pain"}, {"do": "click", "target": "Ajouter"}],
         "expect": {"text": "Pain"}}], session="acc-harness")  # fmt: skip
    assert res.ran and res.passed == 1 and not res.ok
    assert res.failures()[0].startswith("acceptance check « entrée » failed: the text « Lait » is not on the page")
    assert res.as_dict()["failed"] == ["entrée"]


@needs_browser
def test_the_checks_are_data_checked_by_the_service(service):
    url, _ = service
    ok = {"name": "x", "steps": [{"do": "press", "key": "ArrowUp"}], "expect": {"changed": True}}
    bad = [[{**ok, "steps": [{"do": "eval", "js": "fetch('/')"}]}],
           [{**ok, "steps": [{"do": "press", "key": "rm -rf /"}]}],
           [{**ok, "expect": {"script": "x"}}], [{**ok, "expect": {"moving": "yes"}}],
           [{**ok, "extra": 1}], [ok] * 7, "checks", [{**ok, "steps": [ok["steps"][0]] * 9}]]  # fmt: skip
    for accept_ in bad:
        r = check(url, body(page(TODO), "acc-bad", widths=[1280], shot=0, accept=accept_))
        assert r.status_code == 400, (accept_, r.text)
    assert check(url, body(page(TODO), "acc-bad", widths=[1280], shot=0, accept=[ok])).status_code == 200


SITE = {"index.html": "<!doctype html><html><head><title>Boulangerie</title></head><body><h1>Accueil</h1>"
                      "<a href='commande.html'>Commander</a></body></html>",
        "commande.html": "<!doctype html><html><head><title>Commande</title></head><body><h1>Commande</h1>"
                         "<input id=q type=number value=0><p>Total : <span id=t>0,00</span> €</p>"
                         "<script src=script.js></script></body></html>",
        "script.js": "q.oninput = () => { t.textContent = (q.value * 1.2).toFixed(2).replace('.', ','); };"}  # fmt: skip


@needs_browser
def test_a_check_plays_on_the_page_it_names_in_a_site_of_several_pages(service):
    # live 11/12/2026 (bakery): the order form is on commande.html; 15 check_page calls could not reach it from
    # index.html and the model could not say whether the total was right
    url, _ = service
    total = {"steps": [{"do": "type", "target": "#q", "text": "3"}], "expect": {"text": "3,60"}}
    r = check(url, body(SITE, "acc-site", widths=[1280], shot=0, clicks=False, accept=[
        {"name": "total", "page": "commande.html", **total}, {"name": "sans page", **total},
        {"name": "absente", "page": "panier.html", **total}]))  # fmt: skip
    assert r.status_code == 200, r.text
    got = {row["name"]: row for row in r.json()["accept"]}
    assert got["total"]["pass"], got["total"]
    assert not got["sans page"]["pass"]  # the entry page has no such field
    assert not got["absente"]["pass"] and "commande.html" in got["absente"]["why"] and not got["absente"]["ran"]
    for bad in ("https://evil.example/x.html", "../x.html", "x.js", 3):
        assert check(url, body(SITE, "acc-site", widths=[1280], shot=0, accept=[{"name": "x", "page": bad, **total}])).status_code == 400


CLOCK = """<!doctype html><html><head><meta charset=utf-8><title>Tetris</title></head><body>
<canvas id=c width=200 height=300></canvas><p>TEMPS</p><p id=t>0:00</p><p id=s>Score 0</p>
<script>let n=0,k=0;setInterval(()=>{n++;t.textContent='0:0'+(n%10)},400);
document.addEventListener('keydown',e=>{ if(e.key==='ArrowUp'){k++;s.textContent='Score '+k;} /* the other keys: a piece that never came */ });</script></body></html>"""


@needs_browser
def test_a_clock_is_not_a_reaction_to_the_keys(service):
    # live 11/12/2026: a Tetris with an empty board passed « play with the keyboard: changed » 4/4, its timer being
    # the only thing that moved; the answer said « Scénarios 4/4 réussis » over a game nobody could play
    url, _ = service
    got = accept(url, CLOCK, [
        {"name": "touches sans effet", "steps": [{"do": "press", "key": "ArrowLeft", "times": 3}], "expect": {"changed": True}},
        {"name": "touche qui compte", "steps": [{"do": "press", "key": "ArrowUp", "times": 2}], "expect": {"changed": True}}],
        "acc-clock")  # fmt: skip
    assert not got["touches sans effet"]["pass"] and "by itself" in got["touches sans effet"]["why"]
    assert got["touches sans effet"]["facts"]["self_changing"] is True
    assert got["touche qui compte"]["pass"], got["touche qui compte"]


@needs_browser
def test_a_game_that_steps_twice_a_second_is_seen_moving(service):
    # live 11/12/2026 (snake, evening): at 3 cells per second two captures 320 ms apart were identical, three checks
    # read « not moving » on a snake that ran, and the model changed its grid to pass them
    url, _ = service
    slow = GAME.replace("},30); draw();", "},500); draw();")
    assert slow != GAME
    got = accept(url, slow, [
        {"name": "avance lentement", "steps": [{"do": "press", "key": "ArrowRight"}], "expect": {"moving": True}},
        {"name": "au repos", "steps": [{"do": "wait", "ms": 200}], "expect": {"moving": False}}], "acc-slow")  # fmt: skip
    assert got["avance lentement"]["pass"], got["avance lentement"]["why"]
    assert got["au repos"]["pass"]


# A driving game that opens on its failure state (owner's report, production, 11/12/2026: « Mini GTA 3D » showed
# « COLLISION » at load, speed 0): the car is placed inside an obstacle, so the state the keys should cause is there
# before any key.
CRASHED = """<!doctype html><html><head><meta charset=utf-8><title>Mini GTA</title></head><body>
<div id=hud>Vitesse: <b id=v>0</b> km/h</div><div id=msg></div><canvas id=c width=300 height=200></canvas>
<script>const car={x:150,v:0},wall={x:START,w:40},msg=document.getElementById('msg'),v=document.getElementById('v');
function step(){ const hit=car.x>wall.x&&car.x<wall.x+wall.w; msg.textContent=hit?'COLLISION':''; if(hit) car.v=0;
  car.x+=car.v; v.textContent=car.v; requestAnimationFrame(step); }
document.addEventListener('keydown',e=>{ if(e.key==='ArrowUp') car.v=2; }); step();</script></body></html>"""


@needs_browser
def test_a_game_that_opens_on_its_failure_state_is_seen_before_any_key(service):
    url, _ = service
    cfg = SimpleNamespace(runner_url=url, runner_token=TOKEN, conversation_id="acc-crashed")
    checks = [{"name": "foncer dans le mur", "steps": [{"do": "press", "key": "ArrowUp", "times": 3}, {"do": "wait", "ms": 1200}],
               "expect": {"text": "COLLISION"}},
              {"name": "la vitesse est affichée", "steps": [{"do": "wait", "ms": 300}], "expect": {"text": "km/h"}}]  # fmt: skip

    def play(start: int, session: str):
        doc = {"kind": "code", "code": {"files": [{"name": "index.html", "lang": "html",
                                                    "text": CRASHED.replace("START", str(start))}]}}  # fmt: skip
        return acceptance.run(cfg, doc, (FRAME_HTML, FRAME_CSP), checks, session=session)

    bad = play(130, "acc-crashed")  # the car starts inside the wall
    assert bad.ran and not bad.ok and bad.outcomes[0].vacuous and bad.outcomes[1].passed
    assert bad.outcomes[0].facts["text_at_start"] is True and "COLLISION" in bad.outcomes[0].facts["text_before"]
    assert "« COLLISION » was already on the page before the first step" in bad.failures()[0]
    assert "Page text at load, before any input: « Vitesse: 0 km/h COLLISION »" in bad.lines()
    good = play(200, "acc-driving")  # the wall is ahead: the keys cause the collision, the same check is a proof
    assert good.ok and good.outcomes[0].facts["text_at_start"] is False
    assert "COLLISION" not in good.outcomes[0].facts["text_before"]
