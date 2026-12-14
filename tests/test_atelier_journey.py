"""Automatic interaction on the final saved version, without a model or network."""
import json
import os
import shutil
import subprocess
import sys
import threading
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest

from birds.canvas import pagecheck
from birds.web import atelier_journey, atelier_page, canvas_work

CHECK = Path(__file__).resolve().parents[1] / "deploy/runner/check_page.cjs"
START = '<canvas width="240" height="120"></canvas><button onclick="this.hidden=true">Jouer</button>'
ADD = ('<input id="task" placeholder="New task"><button onclick="document.querySelector(\'output\').textContent='
       'document.querySelector(\'input\').value">Add</button><output></output>')


def _saved(body):
    snapshot = atelier_page.Snapshot("fr", rename=False)
    snapshot.head = "saved"
    source = '<!doctype html><html><head><title>Test</title></head><body><h1>Test</h1>' + body + '</body></html>'
    snapshot.doc = canvas_work.page_doc({"index.html": source}, lang="fr")
    return snapshot


@pytest.mark.parametrize(("html", "kind", "steps"), [
    (START, "start", 1), (ADD, "add", 2),
    ('<button>Suivant</button>', "change", 1),
    ('<button>Start game</button>', "start", 1),
    ('<canvas></canvas><script>window.onkeydown=move</script>', "game", 0),
    ('<canvas></canvas><script>window.onkeydown=e=>e.key==="ArrowLeft" && move()</script>', "change", 1),
    ('<canvas></canvas><script>window.onkeydown=move</script><button>Start flight</button>ArrowUp', "start", 2),
    ('<canvas></canvas><script>window.onkeydown=move</script><button>Buy</button>ArrowUp', "game", 0),
    ('<canvas></canvas><script>requestAnimationFrame(paint)</script>', "", 0),
    ('<button>Play</button><video></video>', "", 0),
    ('<input placeholder="email"><button>Ajouter</button>', "", 0),
    ('<input placeholder="Task"><input placeholder="Task"><button>Add</button>', "", 0),
    ('<input type="password"><button>Add task</button>', "", 0),
    ('<button disabled>Suivant</button>', "", 0),
    ('<button>Delete account</button>', "", 0),
])
def test_one_unambiguous_reversible_control_or_none(html, kind, steps):
    actual, flows = atelier_journey.infer(_saved(html).doc)
    assert actual == kind
    assert len(flows) == int(bool(steps))
    if flows:
        (name, (before, after)), = flows
        assert name == "index.html" and before["steps"] == []
        assert len(after["steps"]) == steps


def _verify(snapshot, client, health, head="saved", flow=None):
    return snapshot.verify(
        head=head, target=SimpleNamespace(runner_url="https://test.invalid", runner_token="test"),
        client=client, session="isolated", health=health,
        ctx=SimpleNamespace(seconds_left=lambda: 120, cancel=threading.Event()), layout="", flow=flow)


@pytest.mark.parametrize(("lang", "expected"), [("fr", "commande à tester"), ("en", "control to test")])
def test_unknown_game_controls_are_distinguished_from_a_failed_action(lang, expected):
    snapshot = _saved("<canvas></canvas><script>window.onkeydown=move</script>")
    snapshot.lang = lang
    report = _verify(snapshot, None, {})
    assert not report["ok"] and "accept" not in report
    assert any(expected in problem for problem in report["problems"])


def test_no_browser_or_stale_head_never_proves_gameplay():
    snapshot = _saved(START)
    assert _verify(snapshot, None, {}, "new-head") is None
    report = _verify(snapshot, None, {})
    assert report["interactive"] and not report["checked"] and not report["ok"]
    assert report["interaction_kind"] == "start" and "accept" not in report


def test_a_second_flow_does_not_disable_or_duplicate_the_launch_probe():
    _, inferred = atelier_journey.infer(_saved(START + '<script>window.onkeydown=move</script>ArrowRight').doc)
    _, launch = atelier_journey.infer(_saved(START).doc)
    other = ("other.html", launch[0][1])
    assert atelier_journey.extend_start((other, *launch), inferred) == (other, *inferred)
    both = (*launch, *inferred)
    assert atelier_journey.extend_start(both, inferred) == both


@pytest.mark.skipif(not os.getenv("BIRD_PLAYWRIGHT") or not shutil.which("chromium"),
                    reason="set BIRD_PLAYWRIGHT with Chromium installed")
@pytest.mark.parametrize(("source", "kind", "passed"), [
    (START, "start", 1), (START.replace("this.hidden=true", "void 0"), "start", 0),
    (ADD, "add", 1), (ADD.replace("textContent=", "title="), "add", 0),
])
def test_saved_app_is_actually_used_when_the_model_omits_a_flow(tmp_path, monkeypatch, source, kind, passed):
    report = _chromium(tmp_path, monkeypatch, source)
    assert report["interaction_kind"] == kind
    assert report.get("accept") == {"status": "ran", "total": 1, "passed": passed}, report["problems"]
    assert report["ok"] is bool(passed), report["problems"]
    assert "Bird 4826" not in str(report)


def _chromium(tmp_path, monkeypatch, source, flow=None):
    if sys.platform != "linux":
        pytest.skip("the production runner imports Linux modules")
    from deploy.runner import runner

    calls = []
    monkeypatch.setattr(pagecheck, "available", lambda *a, **kw: (True, ""))
    monkeypatch.setattr(runner, "BROWSER", True)
    monkeypatch.setattr(runner, "session_dir", lambda _: tmp_path)
    monkeypatch.setattr(runner, "usage", lambda _: {})
    monkeypatch.setattr(runner, "ids_for", lambda _: None)

    def execute(session, kind, name, timeout):
        # A local subprocess for these synthetic fixtures only. Keep the actual v10 request
        # validator, checker, image handoff and response parser on both sides.
        assert session == "isolated" and kind == "check" and name == runner.CHECK_INPUT
        env = {k: os.environ[k] for k in ("PATH", "BIRD_CHROMIUM", "BIRD_PLAYWRIGHT") if k in os.environ}
        proc = subprocess.run(["node", str(CHECK), str(tmp_path / name)], env=env, cwd=tmp_path,
                              capture_output=True, timeout=timeout + 3, check=True, text=True)
        return {"ok": True, "stdout": proc.stdout}

    monkeypatch.setattr(runner, "execute", execute)

    def transport(request):
        assert request.url.path == "/v1/check-page"
        calls.append(request.url.path)
        body = json.loads(request.content)
        return httpx.Response(200, json=runner.check_page("isolated", runner.check_request(body)))

    with httpx.Client(transport=httpx.MockTransport(transport)) as client:
        report = _verify(_saved(source), client, {"browser": True, "check": {"accept": {}}}, flow=flow)
    assert 1 <= len(calls) <= 2
    return report


@pytest.mark.skipif(not os.getenv("BIRD_PLAYWRIGHT") or not shutil.which("chromium"),
                    reason="set BIRD_PLAYWRIGHT with Chromium installed")
@pytest.mark.parametrize("case", ["premature", "mobile-inert", "working"])
def test_quote_requires_the_final_button_on_both_viewports(tmp_path, monkeypatch, case):
    from birds.workshop import preview_stdio as preview

    source = """<main><h1>Devis</h1><button id="open">Ouvrir</button><button hidden id="confirm">Valider</button>
    <p id="status">En attente</p></main>
    <script>
    const text = document.getElementById("status"), confirmButton = document.getElementById("confirm");
    const mode = "CASE";
    document.getElementById("open").onclick = () => {
      confirmButton.hidden = false;
      text.innerText = mode === "premature" ? "Devis validé" : "Prêt";
    };
    confirmButton.onclick = () => {
      if (mode !== "premature" && (innerWidth > 640 || (mode === "working" && navigator.maxTouchPoints)))
        text.innerText = "Devis validé";
    };
    </script>""".replace("CASE", case)
    checks = preview.flow_checks({"steps": [{"do": "click", "target": "Ouvrir"}, {"do": "click", "target": "Valider"}],
                                  "appears": "Devis validé"})
    report = _chromium(tmp_path, monkeypatch, source, flow=[("index.html", checks)])
    assert report["checked"]
    assert report["ok"] is (case == "working"), report.get("problems")
    assert bool(report.get("accept", {}).get("passed")) is (case == "working")
    if case != "working":
        cause = "dernière action" if case == "premature" else "tactile à 360 px"
        assert cause in " ".join(report["problems"])
        assert not any(s.get("phase") == "after" for s in report["card"].get("previews", []))
