"""Receipt of an interaction on the saved tree. The menu and the resulting scene stay distinct."""
import base64
import io
import json
import threading
from types import SimpleNamespace as Obj

import httpx
import pytest
from PIL import Image

from birds.canvas import pagecheck
from birds.web import atelier_page, atelier_turn, atelier_visual, canvas_work, site_review
from birds.web.backends import HarnessBackend
from birds.workshop import preview_stdio as preview
from tests.test_pagecheck import FRAME, GOOD, PAGE, cfg, fake_runner
from tests.test_preview_flow import START, receipt
from tests.test_runner_check import TOKEN, needs_browser, service  # noqa: F401


def _frame(color, *, after=False, width=1280):
    buf = io.BytesIO()
    Image.new("RGB", (min(width, 640), 310), color).save(buf, "JPEG")
    return {"width": width, "scheme": "light", "jpeg": base64.b64encode(buf.getvalue()).decode(),
            **({"phase": "after"} if after else {})}


def _response():
    return {**GOOD, "shots": [_frame("red", width=360), _frame("red"), _frame("green", after=True)],
            "accept": receipt(after={"text_changed": True, "pixels_changed": True, "handlers": 1})}


@pytest.mark.parametrize("flag", [None, "handled", "effect"])
def test_missing_or_unproven_key_effect_is_not_a_pass_for_the_agent(flag):
    checks = preview.flow_checks({**START, "steps": [*START["steps"], {"do": "press", "key": "ArrowRight"}]})
    result = _response()
    if flag:
        result["accept"][1]["facts"]["control"] = flag
    info, *images = preview._observations(result, True, 0, 1, flow=checks)
    meta = json.loads(info["text"])
    assert meta["control"] == (flag or "unobserved")
    assert meta["flow"] == ("passed" if flag == "effect" else "inconclusive")
    assert len(images) == (3 if flag == "effect" else 2)


def test_another_journey_cannot_turn_an_inert_key_into_an_after_image():
    checks = preview.flow_checks({**START, "steps": [*START["steps"], {"do": "press", "key": "ArrowRight"}]})
    extra = [{**c, "name": c["name"] + "-2"} for c in preview.flow_checks(START)]
    result = _response()
    result["accept"][1]["facts"]["control"] = "handled"
    result["accept"] += [{**r, "name": r["name"] + "-2"} for r in _response()["accept"]]
    assert not any(s.after for s in pagecheck.parse(result, checks=checks + extra).shots)
    result["accept"][1]["facts"]["control"] = "effect"
    assert any(s.after for s in pagecheck.parse(result, checks=checks + extra).shots)


@pytest.mark.parametrize(("expect", "verified"), [
    ({"changed": True}, False), ({"gone": "OUVRIR  LE DEVIS"}, False),
    ({"text": "Devis validé"}, True), ({"gone": "Brouillon"}, True),
])
def test_opening_a_quote_cannot_confirm_that_validation_worked(expect, verified):
    steps = [{"do": "click", "target": "Ouvrir le devis"}, {"do": "click", "target": "Valider"}]
    checks = preview.flow_checks({"steps": steps, "expect": expect})
    result = _response()
    result["accept"][0]["facts"] = {"text_changed": False, "pixels_changed": False, "animated": False}
    result["accept"][1]["facts"].update(handlers=2, animated=False, last_step=True, mobile=True)
    info, *_ = preview._observations(result, True, 0, 1, flow=checks)
    meta = json.loads(info["text"])
    assert meta["flow"] == ("passed" if verified else "inconclusive")
    assert preview.verified_after(result, checks) is verified
    if not verified:
        assert "appears" in meta["control_note"] and "devis" not in info["text"].lower()


@pytest.mark.parametrize(("lang", "last", "mobile"), [
    ("fr", "dernière action", "tactile à 360 px"), ("en", "last action", "touch at 360 px"),
])
@pytest.mark.parametrize("case", ["premature", "mobile", "old_runner", "timeout", "blank"])
def test_saved_form_identifies_measured_failure_without_disclosing_fields(lang, last, mobile, case):
    snapshot = atelier_page.Snapshot(lang, rename=False)
    snapshot.head = "saved"
    snapshot.doc = canvas_work.page_doc({"index.html": "<h1>Test</h1><input><button>OK</button>"})
    steps = [{"do": "type", "target": "Name", "text": "Private marker"}, {"do": "click", "target": "OK"}]
    checks = preview.flow_checks({"steps": steps, "appears": "Saved marker"})
    result = _response()
    if case != "old_runner":
        result["accept"][1]["facts"].update(last_step=case != "premature", mobile=case != "mobile")
    if case == "timeout":
        result["timed_out"] = True
    if case == "blank":
        result["widths"] = {**result["widths"], "360": {"rendered": False, "overflow_px": 0}}
    with fake_runner(result) as client:
        report = snapshot.verify(head="saved", target=cfg(), client=client, session="test-form",
                                 health={"browser": True, "check": {"accept": {}}}, layout="",
                                 ctx=Obj(seconds_left=lambda: 120, cancel=threading.Event()),
                                 flow=[("index.html", checks)])
    assert report["checked"] and not report["ok"]
    assert "marker" not in str(report)
    assert ("accept" in report) is (case in ("premature", "mobile"))
    assert (last in " ".join(report["problems"])) is (case == "premature")
    assert (mobile in " ".join(report["problems"])) is (case == "mobile")


@pytest.mark.parametrize(("expect", "verified"), [
    ({"changed": True}, False), ({"gone": "Jouer"}, False),
    ({"text": "Score 1"}, True), ({"gone": "Score 0"}, True),
])
def test_saved_replay_distinguishes_a_missing_menu_from_a_specific_game_result(expect, verified):
    snapshot = atelier_page.Snapshot("fr", rename=False)
    snapshot.head = "saved"
    snapshot.doc = canvas_work.page_doc({"index.html": "<!doctype html><canvas></canvas><button>Jouer</button>"
                                                      "<button>Droite</button><output>Score 0</output>"})
    steps = [*START["steps"], {"do": "click", "target": "Droite"}]
    checks = preview.flow_checks({"steps": steps, "expect": expect})
    result = _response()
    result["accept"][1]["facts"].update(handlers=2, last_step=True, mobile=True)
    with fake_runner(result) as client:
        report = snapshot.verify(head="saved", target=cfg(), client=client, session="flight-replay",
                                 health={"browser": True, "check": {"accept": {}}}, layout="",
                                 ctx=Obj(seconds_left=lambda: 120, cancel=threading.Event()),
                                 flow=[("index.html", checks)])
    assert report["checked"] and report["ok"] is verified
    assert (report.get("accept", {}).get("passed") == 1) is verified
    assert any(p.get("phase") == "after" for p in _delivery(report["card"])["previews"]) is verified


def _delivery(card):
    ctx = Obj(geo={}, secret=None)
    req = Obj(tz=None, messages=[], attachments=None, resume=None)
    return HarnessBackend._widgets(None, Obj(steps=[], widgets=[card]), req, ctx, "fr", None)[0]


def test_preview_model_and_saved_receipt_do_not_swap_before_and_after():
    checks = preview.flow_checks(START)
    result, sent = _response(), []
    with fake_runner(result, seen=sent) as client:
        checked = pagecheck.check(cfg(), PAGE, FRAME, session="test", checks=checks, shots=True, client=client)
    assert sent[0]["after_shot"] is True
    assert [s.key for s in checked.shots] == ["360", "1280", "1280-after"]
    assert checked.shots[1].data != checked.shots[2].data
    info, *images = preview._observations(result, True, 0, 1, flow=checks)
    meta = json.loads(info["text"])
    assert len(images) == 3 and meta["screenshots"][-1] == {"phase": "after", "width": 1280, "scheme": "light"}
    assert meta["flow"] == "passed" and images[-1]["data"] == checked.shots[2].data
    report = {"card": checked.preview_card(), "checked": True, "ok": True, "interaction_kind": "start",
              "accept": {"status": "ran", "total": 1, "passed": 1}}
    # The card and the reviewer have separate image budgets and independent success conditions.
    assert atelier_turn._page_evidence(report, "fr") == (False, True)
    assert "sans examen visuel" in report["coverage"]
    report["card"] = _delivery(report["card"])
    thumbs = report["card"]["previews"]
    assert [p.get("phase") for p in thumbs] == [None, None, "after"]
    assert len(json.dumps(thumbs)) <= pagecheck.PREVIEW_CHARS
    assert "previews" not in checked.card()
    seen = []

    def review(messages, *args, **kwargs):
        seen.extend(p["text"] for p in messages[-1]["content"] if p["type"] == "text")
        return {"text": '{"issues":[]}'}

    ctx = Obj(seconds_left=lambda: 120, cancel=threading.Event())
    atelier_visual.review(Obj(chat=review, router_structured=""), checked, ctx, report)
    assert len(seen) == 3 and "after the first tested interaction" in seen[-1]
    assert report["card"]["looked"] == ["360", "1280", "1280-after"]
    assert atelier_turn._page_evidence(report, "en") == (False, True)
    assert "reviewed" in report["coverage"] and "before the action" not in report["coverage"]


@pytest.mark.parametrize("case", ["legacy", "bad_phase", "wrong_width", "wrong_scheme", "unverified",
                                  "failed", "timeout", "typed", "no_change", "secondary_mismatch",
                                  "same_pixels", "repeated_frame"])
def test_a_phase_never_becomes_an_initial_view_or_a_spurious_verdict(case):
    result, checks = _response(), preview.flow_checks(START)
    if case == "legacy":
        result["shots"].pop()
    if case == "bad_phase":
        result["shots"][-1]["phase"] = "unknown"
    if case == "wrong_width":
        result["shots"][-1]["width"] = 360
    if case == "wrong_scheme":
        result["shots"][-1]["scheme"] = "dark"
    if case == "unverified":
        checks = []
    if case == "failed":
        result["accept"][-1]["pass"] = False
    if case == "timeout":
        result["timed_out"] = True
    if case == "typed":
        checks[-1]["steps"].insert(0, {"do": "type", "target": "Task", "text": "Test"})
    if case == "no_change":
        result["accept"][-1]["facts"]["text_changed"] = False
    if case == "same_pixels":
        result["accept"][-1]["facts"]["pixels_changed"] = False
    if case == "repeated_frame":
        result["shots"][-1]["jpeg"] = result["shots"][1]["jpeg"]
    if case == "secondary_mismatch":
        checks[-1]["page"] = "other.html"
    checked = pagecheck.parse(result, checks=checks)
    assert [s.key for s in checked.shots] == ["360", "1280"]
    info, *images = preview._observations(result, True, 0, 1, flow=checks)
    assert len(images) == 2 and "phase" not in json.loads(info["text"])["screenshots"][-1]
    assert all("phase" not in p for p in checked.preview_card()["previews"])


def test_colour_review_uses_only_opening_views():
    checked = pagecheck.parse(_response(), checks=preview.flow_checks(START))
    assert checked.complete and checked.shots[-1].after
    assert site_review.missing_colour("Make the whole website red", checked) == []
    assert set(site_review.missing_colour("Make the whole website green", checked)) == {360, 1280}


def test_unrecognized_fields_or_duplicate_action_frames_cannot_pass_through_the_widget():
    card = pagecheck.parse(_response(), checks=preview.flow_checks(START)).preview_card()
    frame = card["previews"].pop()
    for change in ({"width": 360}, {"phase": "next"}, {"scheme": "dark"}, {"secret": "private"}):
        result = _delivery({**card, "previews": [{**frame, **change}, frame, frame]})
        assert result["previews"] == [frame]


@needs_browser
@pytest.mark.parametrize("reacts", [True, False])
@pytest.mark.parametrize("explicit", [False, True])
def test_flight_distinguishes_a_key_effect_from_dismissing_the_start_screen(service, reacts, explicit):  # noqa: F811
    url, _ = service
    snapshot = atelier_page.Snapshot("fr", rename=False)
    snapshot.head = "saved"
    key = "ArrowRight" if reacts else "unused"
    snapshot.doc = canvas_work.page_doc({"index.html": """<!doctype html>
    <html><title>Le vol</title><style>body{background:#173449;color:white}</style>
    <main><canvas width="180" height="90"></canvas>
    <button onclick="this.hidden=true;window.flying=true;setTimeout(()=>timer.textContent++,800)">Commencer le vol</button>
    <span id="timer">0</span>
    <span>Utiliser ArrowRight</span></main>
    <script>
    document.addEventListener("keydown", event => {
      if(window.flying && event.key === 'KEY') {
        const c = document.querySelector("canvas").getContext("2d");
        c.fillStyle="orange"; c.fillRect(50,10,90,80);
      }
    });
    </script></html>""".replace("'KEY'", repr(key))})
    launch = [{"do": "click", "target": "Commencer le vol"}]
    if explicit:
        flow = preview.flow_checks({"steps": [*launch, {"do": "press", "key": "ArrowRight"}],
                                    "expect": {"changed": True}})
    else:
        flow = preview.flow_checks({"steps": launch, "expect": {"gone": "Commencer le vol"}})
    ctx = Obj(seconds_left=lambda: 120, cancel=threading.Event())
    with httpx.Client() as client:
        report = snapshot.verify(head="saved", target=Obj(runner_url=url, runner_token=TOKEN), client=client,
                                 session="journey-flight", health={"browser": True, "check": {"accept": {}}},
                                 ctx=ctx, layout="", flow=[("index.html", flow)])
    assert report["checked"]
    assert report.get("control") == ("effect" if reacts else "handled"), report["problems"]
    assert report["ok"] is reacts
    assert atelier_turn._page_evidence(report, "fr") == (not reacts, True)
    assert ("reste à confirmer" in report["coverage"]) is not reacts


@needs_browser
def test_runner_returns_the_visible_scene_after_jouer_on_the_saved_version(service):  # noqa: F811
    url, _ = service
    snapshot = atelier_page.Snapshot("fr", rename=False)
    snapshot.head = "saved"
    snapshot.doc = canvas_work.page_doc({"index.html": """<!doctype html>
    <html><title>Le parcours</title><style>
    body{margin:0;background:#b32323}button{font-size:30px}
    </style><main><canvas width="50" height="50"></canvas>
    <button onclick="this.hidden=true;document.body.style.background='#086542'">Jouer</button>
    </main></html>"""})
    ctx = Obj(seconds_left=lambda: 120, cancel=threading.Event())
    health = {"browser": True, "check": {"accept": {}}}
    with httpx.Client() as client:
        report = snapshot.verify(head="saved", target=Obj(runner_url=url, runner_token=TOKEN), client=client,
                                 session="journey-game", health=health, ctx=ctx, layout="")
    assert report["checked"] and report["ok"], report.get("problems")
    assert report["accept"] == {"status": "ran", "total": 1, "passed": 1}
    images = _delivery(report["card"])["previews"]
    desktop = [p for p in images if p["width"] == 1280]
    assert [p.get("phase") for p in desktop] == [None, "after"]
    for p in desktop:
        with Image.open(io.BytesIO(base64.b64decode(p["jpeg"]))) as im:
            r, g, _ = im.getpixel((im.width // 2, im.height // 2))
            assert (g > r) == (p.get("phase") == "after")
