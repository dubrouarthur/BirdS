"""A real headless coding loop and offline browser. No real model, remote machine or external project."""

import base64
import io
import json
import os
import shutil
import subprocess
import threading
import time
from pathlib import Path
from types import SimpleNamespace as Obj

import httpx
import pytest
from PIL import Image

from birds.canvas import pagecheck
from birds.canvas.turn import Plan
from birds.harness import models
from birds.web import atelier_turn, atelier_visual, canvas_work, codegit_web
from birds.workshop import engine
from birds.workshop.workspace import Workspace
from tests.test_atelier_qwen_cli import CLI, _isolated_project, local_machine, local_request  # noqa: F401
from tests.test_codegit_store import instance

CHECK = Path(__file__).resolve().parents[1] / "deploy/runner/check_page.cjs"


def _images(messages):
    images = []
    for msg in messages:
        for part in msg.get("content") or []:
            if isinstance(part, dict) and part.get("type") == "image_url":
                url = part["image_url"]["url"]
                assert url.startswith("data:image/jpeg;base64,")
                with Image.open(io.BytesIO(base64.b64decode(url.split(",", 1)[1], validate=True))) as im:
                    im.load()
                    images.append((im.width, im.getpixel((8, 8))))
    return images


def test_preview_only_for_private_code_and_only_images_for_vision():
    mcp = {"url": "https://relay.test/mcp", "token": "token", "more": True}
    for profile, vision in [("chat", True), ("code", True), ("code", False)]:
        settings = engine.settings(32768, profile=profile, web=False, mcp={
            **mcp, "preview": atelier_visual.server(vision), "vision": vision})
        assert settings["mcp"]["allowed"] == ["bird", "connectors"] + (["preview"] if profile == "code" else [])
        gen = settings["model"]["generationConfig"]
        assert gen["contextWindowSize"] == 32768
        assert gen.get("modalities", {}).get("image", False) is (vision and profile == "code")
        assert "web_fetch" in settings["permissions"]["deny"]


@pytest.mark.parametrize(("reply", "state"), [
    ('{"issues":["overlap","overlap"]}', "complete"),
    ('```json\n{"issues":["overlap"]}\n```', "complete"),
    ('```json\n{"issues":[]}\n```\nprivate-diagnostic', "unavailable"),
    ('{"issues":["not-a-code"]}', "unavailable"),
    ('{"issues":["overlap"], "text":"private-diagnostic"}', "unavailable"),
    ('{"issues":null}', "unavailable"), ("private-diagnostic", "unavailable"), (None, "unavailable"),
])
@pytest.mark.parametrize(("lang", "issue"), [("fr", "chevauchement"), ("en", "overlap")])
def test_review_only_accepts_bounded_observations_and_preserves_playwright_facts(reply, state, lang, issue):
    check = pagecheck.PageCheck("checked", rendered=True, overflow={360: 0, 1280: 0},
                                shots=(pagecheck.Shot(360, "light", "local"),))
    report = {"ok": True, "card": check.card(lang), "problems": []}
    ctx = Obj(seconds_left=lambda: 60, cancel=threading.Event())

    def generate(messages, maximum, **kwargs):
        assert maximum == 96 and not kwargs["thinking"] and kwargs["cancel"] is ctx.cancel
        assert messages[-1]["role"] == "user" and messages[-1]["content"][-1]["type"] == "image_url"
        if reply is None:
            raise TimeoutError("private-diagnostic")
        return {"text": reply}

    atelier_visual.review(Obj(chat=generate, router_structured=""), check, ctx, report)
    card = report["card"]
    assert card["review_state"] == state and card["widths"] == [360, 1280]
    assert "private-diagnostic" not in str(report)
    if state == "complete":
        assert not report["ok"] and card["looked"] == ["360"] and card["review"] == ["overlap"]
        assert report["problems"][0].lower().count(issue) == 1
        assert card["status"] == "issues"
    else:
        assert report["ok"] and not card["looked"] and "review" not in card


@pytest.mark.parametrize("case,expected", [
    ("duplicate", ["360", "360-dark", "1280"]), ("no_mobile_measurement", ["1280"]), ("no_measurement", []),
])
def test_review_only_sends_distinct_views_with_a_browser_measurement(case, expected):
    def shot(width, scheme, color):
        data = io.BytesIO()
        Image.new("RGB", (min(width, 640), 240), color).save(data, format="JPEG")
        return {"width": width, "scheme": scheme, "jpeg": base64.b64encode(data.getvalue()).decode()}

    row = {"rendered": True, "overflow_px": 0}
    widths = {360: row, 1280: row} if case == "duplicate" else {1280: row} if case == "no_mobile_measurement" else {}
    result = pagecheck.parse({"ok": True, "widths": widths, "shots": [
        shot(360, "light", "green"), shot(360, "light", "red"),
        shot(360, "dark", "green"), shot(1280, "light", "green"),
    ]})
    report = {"card": result.preview_card("en"), "ok": result.ok, "problems": []}
    ctx = Obj(seconds_left=lambda: 180, cancel=threading.Event())
    images = []

    def review(messages, *a, **kw):
        images.extend(_images(messages))
        return {"text": '{"issues":[]}'}

    atelier_visual.review(Obj(chat=review, router_structured=""), result, ctx, report)
    assert report["card"]["looked"] == expected
    assert report["card"]["review_state"] == ("complete" if expected else "skipped")
    assert [w for w, _ in images] == [640 if key == "1280" else 360 for key in expected]
    assert all(g > r for _, (r, g, _) in images)


def test_no_visual_inference_or_receipt_when_budget_is_short_or_cancelled():
    check = pagecheck.PageCheck("checked", shots=(pagecheck.Shot(360, "light", "local"),))
    ctx = Obj(seconds_left=lambda: 10, cancel=threading.Event())
    report = {"card": check.card("en")}
    llm = Obj(chat=lambda *args, **kw: pytest.fail("unexpected inference"), router_structured="")
    for stopped in (False, True):
        if stopped:
            ctx.cancel.set()
            ctx.seconds_left = lambda: 60
        atelier_visual.review(llm, check, ctx, report)
        assert not report["card"]["looked"] and report["card"]["review_state"] == "skipped"


@pytest.mark.skipif(not os.getenv("BIRD_PLAYWRIGHT") or not shutil.which("chromium"),
                    reason="set BIRD_PLAYWRIGHT with Chromium installed")
def test_late_measurement_keeps_complete_frame_but_never_passes_a_crop_as_the_page(tmp_path):
    from birds.web.canvas_web import FRAME_CSP, FRAME_HTML

    html = ("<!doctype html><style>body{margin:0;background:#08844a}"
            "@media(max-width:480px){main{min-height:1300px}}</style><main><h1>Herbier</h1></main>")
    doc = {"kind": "code", "code": {"files": [{"name": "index.html", "text": html}]}}
    body = pagecheck.request_body(doc, (FRAME_HTML, FRAME_CSP), "sample", shots=True)
    # Deterministically put each viewport inside the reserve after measuring it. No extra browser sleep.
    marker = "out.widths[width] = row;"
    source = CHECK.read_text()
    assert source.count(marker) == 1
    script = tmp_path / CHECK.name
    script.write_text(source.replace(marker, marker + "\n  deadline = Date.now() + 1800;"))
    shutil.copyfile(CHECK.with_name("page_probe.cjs"), tmp_path / "page_probe.cjs")
    path = tmp_path / "request.json"
    path.write_text(json.dumps(body))
    out = json.loads(subprocess.run(["node", str(script), str(path)], capture_output=True,
                                    check=True, timeout=30).stdout)
    check = pagecheck.parse(out)
    assert check.checked and not check.timed_out and set(check.overflow) == {360, 1280}
    assert [(s["width"], s["scheme"]) for s in out["shots"]] == [(1280, "light")]
    with Image.open(io.BytesIO(base64.b64decode(out["shots"][0]["jpeg"], validate=True))) as im:
        assert im.format == "JPEG" and im.size == (640, 400)
        assert im.getpixel((8, 8))[1] > 100


needs_cli_browser = pytest.mark.skipif(not CLI or not os.getenv("BIRD_PLAYWRIGHT") or not shutil.which("chromium"),
                                       reason="set BIRD_TEST_QWEN_CLI and BIRD_PLAYWRIGHT with Chromium installed")


def _browser_project(tmp_path, machine, monkeypatch):
    req, agent, _, plan, remote, _ = _isolated_project(machine, monkeypatch)
    health = {**atelier_turn.runner.health(None), "browser": True, "check": {"accept": {}}}
    monkeypatch.setattr(atelier_turn.runner, "health", lambda *_: health)
    monkeypatch.setattr(pagecheck, "_HEALTH", {})
    monkeypatch.setenv("BIRD_ENGINE_BUDGETS", '{"atelier":{"seconds":240}}')
    # Keep the golden image layout; only replace paths unavailable on the host.
    src = atelier_visual.CHECKER.read_text().replace("/usr/bin/node", shutil.which("node"))
    src = src.replace("/opt/bird-runner/check_page.cjs", str(CHECK))
    src = src.replace('env = {"PATH":', 'env = {"BIRD_PLAYWRIGHT": ' + repr(os.environ["BIRD_PLAYWRIGHT"]) + ', "PATH":')
    local = tmp_path / "checker.py"
    local.write_text(src)
    monkeypatch.setattr(atelier_visual, "CHECKER", local)
    machine.home = tmp_path / "first"
    machine.home.mkdir()
    published = []

    def transport(request):
        if request.url.path != "/v1/check-page":
            return local_request(machine, request)
        body = json.loads(request.content)
        published.append(body)
        data = tmp_path / "input.json"
        # Mirror runner.check_request's one-second reserve when bypassing the HTTP runner.
        data.write_text(json.dumps({**body, "budget_s": max(3, body["timeout"] - 1)}))
        proc = subprocess.run(["node", str(CHECK), str(data)], capture_output=True, timeout=30, check=True)
        return httpx.Response(200, json=json.loads(proc.stdout))

    projects = instance(remote, tmp_path, "cache")
    monkeypatch.setattr(codegit_web, "STORE", projects)
    return req, agent, plan, projects, published, transport


@needs_cli_browser
@pytest.mark.parametrize("case", ["same-assertion", "weaker-assertion", "stronger-assertion"])
def test_qwen_replays_both_clicks_and_checks_the_final_action_on_the_saved_quote(
        tmp_path, local_machine, monkeypatch, case):  # noqa: F811
    machine = local_machine
    req, agent, plan, projects, published, transport = _browser_project(tmp_path, machine, monkeypatch)
    monkeypatch.setenv("BIRD_PAGECHECK_LOOK", "0")  # A text-only model still needs the actual interaction.
    path = {"file_path": str(machine.home / "project" / "index.html")}
    broken = """<!doctype html><html lang="fr"><h1>Devis</h1>
    <button id="open">Ouvrir le devis</button><section hidden><strong>Devis brouillon</strong>
    <button id="save">Valider</button><output></output></section>
    <script>
    document.querySelector('#open').onclick=e=>{e.target.hidden=true; document.querySelector('section').hidden=false};
    document.querySelector('#save').onclick=()=>{};
    </script></html>"""
    fixed = broken.replace("()=>{}", "()=>{document.querySelector('output').textContent='Devis validé'}")
    repair = case != "weaker-assertion"
    updated = fixed if repair else broken.replace("<h1>Devis</h1>", "<h1>Mon devis</h1>")
    steps = [{"do": "click", "target": "Ouvrir le devis"}, {"do": "click", "target": "Valider"}]
    flow = {"steps": steps, "appears": "Devis validé"}
    weak = {"steps": steps, "expect": {"gone": "Ouvrir le devis"}}
    first = weak if case == "stronger-assertion" else flow
    retry = flow if repair else weak
    machine.actions = [
        ("write_file", {**path, "content": broken}),
        ("mcp__preview__check_page", {"flow": first}), "Terminé sans correction.",
        ("edit", {**path, "old_string": broken, "new_string": updated}),
        ("mcp__preview__check_page", {"flow": retry}), None,
    ]
    words = "Crée un devis interactif. Ouvrir puis valider doit afficher « Devis validé ». Vérifie et corrige."
    req.messages = [{"role": "user", "content": words}]
    ctx = Obj(seconds_left=lambda: 240, deadline=time.monotonic() + 240, cancel=threading.Event(), emit=lambda _: None)
    with httpx.Client(transport=httpx.MockTransport(transport)) as client:
        monkeypatch.setattr(atelier_turn, "Workspace", lambda *a, **kw: Workspace(*a, client=client, **kw))
        run = canvas_work.run_new(agent, plan, req, ctx, user_sent=words, words=words, history=[], lang="fr", system=None)
    assert not run.report.get("engine_failure") and not machine.actions and len(machine.requests) == 6
    assert "sans correction" not in run.answer
    if case == "stronger-assertion":
        assert "inconclusive" in str(machine.requests[2]["messages"][-1])
        assert "Bird preview check" in str(machine.requests[3]["messages"][-1])
        assert "preview_repair" not in run.report  # An ambiguous result was never a measured failure.
    else:
        assert "Do not weaken the check" in machine.requests[2]["messages"][0]["content"]
        assert "Bird repair check" in str(machine.requests[3]["messages"][-1])
        assert run.report["preview_repair"] == ("rechecked" if repair else "pending")
    body, = published
    assert body["widths"] == [360, 1280]
    assert body["accept"][1]["steps"] == steps
    assert [row["expect"] for row in body["accept"][:2]] == [{"gone": "Devis validé"}, {"text": "Devis validé"}]
    assert len(body["accept"]) == (2 if repair else 4)
    repo = projects.open(run.canvas["project"]["id"])
    assert len(repo.log()) == 1
    assert all(repo.files_at(None)[f["name"]].decode() == f["text"] for f in body["doc"]["code"]["files"])
    card, = [w for w in run.widgets if w["type"] == "pagecheck"]
    if repair:
        assert card["status"] == "verified" and "1/1" in run.answer
        assert not run.report.get("atelier_incomplete")
    else:
        assert card["status"] == "issues" and run.report["atelier_incomplete"]
        assert "Terminé." not in run.answer and "1/2" not in run.answer
        assert "inconclusive" in str(machine.requests[-1]["messages"][-1])


@needs_cli_browser
def test_qwen_receives_real_screens_before_edit_and_after_then_publishes_only_saved_revision(
        tmp_path, local_machine, monkeypatch):  # noqa: F811
    machine = local_machine
    req, agent, plan, projects, published, transport = _browser_project(tmp_path, machine, monkeypatch)
    monkeypatch.setenv("BIRD_PAGECHECK_LOOK", "1")
    path = {"file_path": str(machine.home / "project" / "index.html")}
    bad = "background:#d01424;min-width:720px"
    good = "background:#08844a;margin:0"
    # A value known to the interaction only. The project itself (including its
    # source and edits) is expected to reach the user through the canvas.
    html = ("<!doctype html><style>body{" + bad + "}</style><main><h1>Herbier</h1>"
            "<input id='tree'><button>Identifier</button><output></output></main><script>"
            "document.querySelector('button').onclick=()=>document.querySelector('output').textContent="
            "document.querySelector('input').value</script>")
    flow = {"steps": [{"do": "type", "target": "#tree", "text": "Chêne"},
                      {"do": "click", "target": "Identifier"}], "appears": "Chêne"}
    preview = ("mcp__preview__check_page", {"entry": "index.html", "flow": flow})
    # The first draft has both a desktop-only layout and a button that does nothing.
    # A real Qwen CLI places JPEGs in a separate turn following the MCP receipt.
    broken = html.replace(".onclick=", ".ondblclick=")
    repaired = html.replace(bad, good)
    # Bird 35B sometimes returns the nested flow as JSON text. The pinned CLI must
    # restore the structured argument before both the draft check and saved replay.
    retry = ("mcp__preview__check_page", {"entry": "index.html", "flow": json.dumps(flow, ensure_ascii=False)})
    machine.actions = [("write_file", {**path, "content": broken}), preview, "Terminé sans correction.",
                       ("run_shell_command", {"command": "printf would-have-run"}),
                       ("edit", {**path, "old_string": broken, "new_string": repaired}), retry, None]
    emitted, reviewed = [], []

    def review(messages, *args, **kwargs):
        reviewed.extend(_images(messages))
        return {"text": '{"issues":[]}', "prompt_tokens": 84, "completion_tokens": 5}

    agent.llm = Obj(model_spec=models.BIRD_35B, chat=review, router_structured="")

    words = "Prépare une page herbier sur fond vert et vérifie le rendu mobile."
    req.messages = [{"role": "user", "content": words}]
    ctx = Obj(seconds_left=lambda: 240, deadline=time.monotonic() + 240, cancel=threading.Event(), emit=emitted.append)
    with httpx.Client(transport=httpx.MockTransport(transport)) as client:
        monkeypatch.setattr(atelier_turn, "Workspace", lambda *a, **kw: Workspace(*a, client=client, **kw))
        run = canvas_work.run_new(agent, plan, req, ctx, user_sent=words, words=words, history=[], lang="fr", system=None)
    assert not run.report.get("engine_failure") and not machine.actions
    assert len(machine.requests) == 7
    assert "Do not weaken the check" in machine.requests[2]["messages"][0]["content"]
    assert "Bird repair check" in str(machine.requests[3]["messages"][-1])
    assert "Bird preview repair only" in str(machine.requests[4]["messages"][-1])
    assert run.report["preview_repair"] == "rechecked"
    assert "Bird preview observation:" not in machine.requests[6]["messages"][0]["content"]
    assert "sans correction" not in run.answer
    before = _images(machine.requests[2]["messages"])
    after = _images(machine.requests[6]["messages"])
    assert {w for w, _ in before} == {360, 640}
    assert all(r > g for _, (r, g, _) in before)
    assert {w for w, (r, g, _) in after if g > r} == {360, 640}
    assert sum(s.tool == "check_page" and not s.error for s in run.steps) == 2
    assert len(published) == 1 and published[0]["shots"] == [360, 1280]
    assert [row["expect"] for row in published[0]["accept"]] == [{"gone": "Chêne"}, {"text": "Chêne"}]
    assert "1/1" in run.answer
    assert "Chêne" not in str(run.report)
    for event in emitted:
        assert "Chêne" not in str(event), event.get("type")
    assert "Chêne" not in str(run.steps)
    assert {w for w, _ in reviewed} == {360, 640} and all(g > r for _, (r, g, _) in reviewed)
    assert len(projects.open(run.canvas["project"]["id"]).log()) == 1
    card, = [w for w in run.widgets if w["type"] == "pagecheck"]
    assert card["review_state"] == "complete" and card["looked"] == ["360", "1280"]
    assert card["status"] == "verified" and len(card["previews"]) == 2
    assert run.usage[-1]["completion_tokens"] == 5
    assert "base64" not in str([run.report, emitted, run.steps])
    assert all(item["jpeg"][:100] not in str([run.report, emitted, run.steps]) for item in card["previews"])

    # A follow-up asking for a second look should show the images without a second version or edit.
    token = run.canvas["project"]["id"]
    head = projects.open(token).ref()
    req.canvas = {"project": {"id": token, "head": head}, "doc": run.canvas["doc"]}
    plan = Plan(mode="patch", kind="code", aid=plan.aid, base=run.canvas["doc"], version=1)
    history = [*req.messages, {"role": "assistant", "content": run.answer}]
    words = "Montre-moi les captures sans rien modifier."
    req.messages = [*history, {"role": "user", "content": words}]
    machine.home = tmp_path / "second"
    machine.home.mkdir()
    machine.actions = [("mcp__preview__check_page", {"entry": "index.html"}), None]
    with httpx.Client(transport=httpx.MockTransport(transport)) as client:
        monkeypatch.setattr(atelier_turn, "Workspace", lambda *a, **kw: Workspace(*a, client=client, **kw))
        again = canvas_work.run_work(agent, plan, req, ctx, user_sent=words, words=words,
                                     history=history, lang="fr", system=None)
    assert not again.report.get("engine_failure") and not machine.actions
    assert "accept" not in published[-1]  # inputs stay local to the originating turn
    assert projects.open(token).ref() == head and len(projects.open(token).log()) == 1
    assert len(published) == 2 and published[0]["session"] != published[1]["session"]
    assert any(w.get("previews") and w["status"] == "verified" for w in again.widgets)
