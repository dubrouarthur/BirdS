"""Automatic interaction on the final saved version, without a model or network."""
import json
import os
import shutil
import subprocess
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


def _verify(snapshot, client, health, head="saved"):
    return snapshot.verify(
        head=head, target=SimpleNamespace(runner_url="https://test.invalid", runner_token="test"),
        client=client, session="isolated", health=health,
        ctx=SimpleNamespace(seconds_left=lambda: 120, cancel=threading.Event()), layout="")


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
    calls = []
    monkeypatch.setattr(pagecheck, "available", lambda *a, **kw: (True, ""))

    def transport(request):
        assert request.url.path == "/v1/check-page"
        calls.append(request.url.path)
        inp = tmp_path / "input.json"
        body = json.loads(request.content)
        # Match deploy/runner/runner.py's wire timeout -> node budget conversion.
        inp.write_text(json.dumps({**body, "budget_s": min(body["timeout"], 15) - 1}))
        proc = subprocess.run(["node", str(CHECK), str(inp)], capture_output=True, timeout=32, check=True)
        return httpx.Response(200, json=json.loads(proc.stdout))

    with httpx.Client(transport=httpx.MockTransport(transport)) as client:
        report = _verify(_saved(source), client, {"browser": True, "check": {"accept": {}}})
    assert 1 <= len(calls) <= 2
    assert report["interaction_kind"] == kind
    assert report.get("accept") == {"status": "ran", "total": 1, "passed": passed}, report["problems"]
    assert report["ok"] is bool(passed), report["problems"]
    assert "Bird 4826" not in str(report)
