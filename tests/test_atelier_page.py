"""A native Qwen web project, its first Git tree and its actual offline browser check."""
import io
import json
import os
import shutil
import subprocess
import threading
import time
import zipfile
from pathlib import Path
from types import SimpleNamespace as Obj

import httpx
import pytest

from birds.canvas import gitrepo, pagecheck
from birds.canvas.turn import Plan
from birds.envs import sync
from birds.web import atelier_page, atelier_turn, canvas_work, codegit_web
from birds.workshop.workspace import Workspace
from tests.test_atelier_qwen_cli import CLI, _isolated_project, local_machine, local_request  # noqa: F401
from tests.test_codegit_store import instance

SITE = """<!doctype html><html lang="fr"><head><meta charset="utf-8"><title>Herbier</title>
<style>body{min-width:720px;color:#163b31}</style></head>
<body><h1>Herbier</h1><button>Afficher le nom</button><output></output>
<script>const action=document.querySelector('button');
action.onclick=()=>{throw new Error('private-diagnostic')};
action.click();</script>
</body></html>"""
SECTIONS = "".join(f"<section><h2>{name}</h2></section>" for name in ("Racines", "Feuilles", "Fleurs"))
FULL_SITE = SITE.replace("</body>", SECTIONS + "</body>")
CHECK = Path(__file__).resolve().parents[1] / "deploy/runner/check_page.cjs"


@pytest.mark.skipif(not CLI or not os.getenv("BIRD_PLAYWRIGHT") or not shutil.which("chromium"),
                    reason="set BIRD_TEST_QWEN_CLI and BIRD_PLAYWRIGHT with Chromium installed")
@pytest.mark.parametrize("seconds", [60, 240])
def test_cli_splits_first_tree_and_browser_catches_real_click_before_css_js_revision(
        tmp_path, local_machine, monkeypatch, seconds):  # noqa: F811
    monkeypatch.setenv("BIRD_ENGINE_BUDGETS", json.dumps({"atelier": {"seconds": seconds}}))
    machine = local_machine
    req, agent, _, plan, remote, _ = _isolated_project(machine, monkeypatch)
    health = {**atelier_turn.runner.health(None), "browser": True}
    monkeypatch.setattr(atelier_turn.runner, "health", lambda *_: health)
    monkeypatch.setattr(pagecheck, "_HEALTH", {})
    history, checks = [], []

    def transport(request):
        if request.url.path != "/v1/check-page":
            return local_request(machine, request)
        body = json.loads(request.content)
        checks.append(body)
        inp = tmp_path / "input.json"
        inp.write_text(json.dumps(body))
        proc = subprocess.run(["node", str(CHECK), str(inp)], capture_output=True, timeout=30, check=True)
        # Also exercise the page's own click at startup. The generic pointer probe may skip
        # a click that does not become actionable within 400ms under high CPU load.
        return httpx.Response(200, json=json.loads(proc.stdout))

    with httpx.Client(transport=httpx.MockTransport(transport)) as client:
        monkeypatch.setattr(atelier_turn, "Workspace", lambda *a, **kw: Workspace(*a, client=client, **kw))
        for i, words in enumerate(("Crée un herbier en plusieurs fichiers.", "Répare le bouton et le style mobile.")):
            machine.home = tmp_path / f"web-{i}"
            machine.home.mkdir()

            def path(name):
                return {"file_path": str(machine.home / "project" / name)}

            if i == 0:
                machine.actions = [("write_file", {**path("index.html"), "content": SITE}), None]
            else:
                machine.actions = [
                    ("read_file", path("style.css")),
                    ("edit", {**path("style.css"), "old_string": "min-width:720px", "new_string": "margin:1rem"}),
                    ("read_file", path("script.js")),
                    ("edit", {**path("script.js"), "old_string": "throw new Error('private-diagnostic')",
                              "new_string": "document.querySelector('output').textContent='Chêne'"}), None]
            # With time left, Qwen's Stop hook asks once for a missing preview. The scripted
            # model stops again, so the final browser check must still catch the real defect.
            if seconds > 60:
                machine.actions.append(None)
            before = len(machine.requests)
            req.messages = [*history, {"role": "user", "content": words}]
            ctx = Obj(seconds_left=lambda: 240, deadline=time.monotonic() + 240, cancel=threading.Event(),
                      emit=lambda _: None)
            projects = instance(remote, tmp_path, f"cache{i}")
            monkeypatch.setattr(codegit_web, "STORE", projects)
            invoke = canvas_work.run_new if i == 0 else canvas_work.run_work
            run = invoke(agent, plan, req, ctx, user_sent=words, words=words, history=history, lang="fr", system=None)
            assert not run.report.get("engine_failure") and not machine.actions
            reminders = [m for r in machine.requests[before:] for m in r["messages"]
                         if "Bird preview check." in str(m.get("content"))]
            assert len(reminders) == int(seconds > 60)
            assert len(checks) == i + 1 and checks[i]["widths"] == [360, 1280]
            assert "private-diagnostic" not in str([run.answer, run.report, run.widgets])
            card = next(w for w in run.widgets if w["type"] == "pagecheck")
            assert card["widths"] == [360, 1280] and card["clicks"] > 0
            if not i:
                token = run.canvas["project"]["id"]
            repo = projects.open(token)
            assert len(repo.log()) == i + 1
            saved = repo.files_at(None)
            assert set(saved) == {"index.html", "style.css", "script.js"}
            assert all(saved[f["name"]].decode() == f["text"] for f in checks[i]["doc"]["code"]["files"])
            if not i:
                original = saved["index.html"]
                assert card["status"] == "issues" and card["errors"] and not card["fits_360"]
                assert run.report["atelier_incomplete"] and "Terminé." not in run.answer
                assert "JavaScript" in run.answer and "360 px" in run.answer
            else:
                assert saved["index.html"] == original
                assert card["status"] == "verified" and not card["errors"] and card["fits_360"]
                assert "Page vérifiée" in run.answer and not run.report.get("atelier_incomplete")
            req.canvas = {"project": {"id": token, "head": repo.ref()}, "doc": run.canvas["doc"]}
            plan = Plan(mode="patch", kind="code", aid=plan.aid, base=run.canvas["doc"], version=i + 1)
            history += [dict(role="user", content=words), dict(role="assistant", content=run.answer)]
    assert checks[0]["session"] != checks[1]["session"]
    assert remote.calls.count("commit") == 2


def _accept(repo, body, words):
    raw = body.encode()
    request = Obj(messages=[{"role": "user", "content": words}])
    meta = {"v": 1, "changed": [{"path": "index.html", "sha": gitrepo.object_sha("blob", raw)}]}
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as archive:
        archive.writestr("f/index.html", raw)
    return sync.accept(repo, meta, buf.getvalue(), base=repo.ref(), message="Web",
                       page_layout=atelier_page.layout(request))


@pytest.mark.parametrize("words,content,split", [
    ("Crée un exemple simple.", SITE, False),
    ("Crée un herbier.", FULL_SITE, True),
    ("Tout dans un seul fichier HTML.", FULL_SITE, False),
    ("Keep everything in a single HTML file.", FULL_SITE, False),
    ("Separate CSS and JS.", SITE, True),
])
def test_first_commit_organizes_only_eligible_pages(tmp_path, words, content, split):
    repo = gitrepo.Repo.init(tmp_path / "web.git")
    saved = _accept(repo, content, words)
    files = repo.files_at(saved.sha)
    assert len(repo.log()) == 1
    if split:
        assert set(files) == set(saved.resend) == set(saved.changed) == {"index.html", "style.css", "script.js"}
        assert not repo.has(gitrepo.object_sha("blob", content.encode()))  # no duplicate monolith in the Git archive
        for path in ("style.css", "script.js"):
            assert path.encode() in files["index.html"] and files[path].decode() in content
    else:
        assert files == {"index.html": content.encode()} and not saved.resend
    revised = content.replace("Herbier", "Jardin")
    saved = _accept(repo, revised, "Separate CSS and JS")
    assert repo.files_at(saved.sha)["index.html"] == revised.encode()
    assert saved.changed == ["index.html"] and not saved.resend


def test_references_are_resolved_at_the_saved_entry_without_exposing_file_names():
    doc = canvas_work.page_doc({"web/index.html": '<link href="./css/site.css?x=3" rel="stylesheet">'
                                                '<script defer src="private-name.js"></script>',
                                "web/css/site.css": "body{margin:0}", "web/other.js": "// OK"})
    check = pagecheck.PageCheck("checked", rendered=True, overflow={360: 0, 1280: 0})
    result = atelier_page._report(doc, check, "en", "")
    assert not result["ok"] and "missing" in result["problems"][0] and "private-name" not in str(result)
    assert atelier_page._resources(doc) == {"web/private-name.js"}


def test_incomplete_measurements_are_not_a_success():
    doc = canvas_work.page_doc({"index.html": "<h1>Hi</h1>"})
    check = pagecheck.PageCheck("checked", rendered=True, overflow={360: 0})
    result = atelier_page._report(doc, check, "fr", "split")
    assert not result["ok"] and result["card"]["status"] == "issues"
    assert "plusieurs fichiers" in result["problems"][0] and "largeurs" in result["problems"][1]


def test_explicit_single_file_request_is_checked_even_when_the_browser_passes():
    doc = canvas_work.page_doc({"index.html": '<script src="script.js"></script>', "script.js": "void 0;"})
    check = pagecheck.PageCheck("checked", rendered=True, overflow={360: 0, 1280: 0})
    request = Obj(messages=[{"role": "user", "content": "Tout dans un seul fichier HTML."}])
    result = atelier_page._report(doc, check, "fr", atelier_page.layout(request))
    assert not result["ok"] and "plusieurs fichiers" in result["problems"][0]


def test_snapshot_is_private_bound_to_the_commit_and_skips_an_expired_budget(tmp_path, monkeypatch):
    repo = gitrepo.Repo.init(tmp_path / "web.git")
    saved = _accept(repo, SITE, "Un seul fichier")
    meta = {"source": {"kind": "bird"}, "name": "Ancien"}
    snapshot = atelier_page.Snapshot("en", rename=True)
    snapshot.prepare(repo, saved, meta)
    assert meta["name"] == "Herbier"
    ctx = Obj(seconds_left=lambda: 10, cancel=threading.Event())
    args = dict(target=None, client=None, session="isolated", health={"browser": True}, ctx=ctx, layout="")
    monkeypatch.setattr(pagecheck, "check", lambda *a, **kw: pytest.fail("unexpected check"))
    assert snapshot.verify(head="another", **args) is None
    status = snapshot.verify(head=saved.sha, **args)
    assert not status["checked"] and status["reason"] == "time"
    assert "private-diagnostic" not in str(status)
    ctx.seconds_left = lambda: 160
    status = snapshot.verify(head=saved.sha, **{**args, "health": {"browser": False}})
    assert not status["checked"] and status["reason"] == "no_browser"


@pytest.mark.parametrize("case", ["covered", "multiple", "revoked"])
def test_generic_replay_respects_coverage_budget_and_revocation(monkeypatch, case):
    snapshot = atelier_page.Snapshot("en", rename=False)
    snapshot.doc = canvas_work.page_doc({"index.html": "<h1>Home</h1><button>OK</button>",
                                        "shop.html": "<button>Pay</button>", "list.html": "<button>List</button>"})
    snapshot.head = "saved"
    opened = []

    def browser(*args, **kwargs):
        opened.append(True)
        return pagecheck.PageCheck("checked", rendered=True, overflow={360: 0, 1280: 0}, clicked=1, clicks_tried=1)

    monkeypatch.setattr(pagecheck, "check", browser)
    failed = {"index.html"} if case == "covered" else {"shop.html"}
    if case == "multiple":
        failed.add("list.html")
    ctx = Obj(seconds_left=lambda: 120, cancel=threading.Event(), atelier_receipt=Obj(stopped=lambda: case == "revoked"))
    report = snapshot.verify(head="saved", target=None, client=None, session=None, health={"browser": True},
                             ctx=ctx, layout="", failed_pages=failed)
    assert len(opened) == 1
    assert report["ok"] is (case == "covered")
    if case != "covered":
        assert "unconfirmed" in report["problems"][0]


def test_skips_scripts_and_attached_repositories(tmp_path):
    repo = gitrepo.Repo.init(tmp_path / "app.git")
    request = Obj(repo={"id": "attached"}, messages=[{"role": "user", "content": "Separate CSS and JS."}])
    assert atelier_page.layout(request) == ""
    head, _ = repo.commit({"main.py": b"print(2)"}, "Create")
    snapshot = atelier_page.Snapshot("fr", rename=False)
    snapshot.prepare(repo, sync.Accepted(head, changed=["main.py"]), {"source": {"kind": "bird"}})
    assert snapshot.doc is None


@pytest.mark.parametrize("lang", ["fr", "en"])
@pytest.mark.parametrize("case", ["passed", "failed", "timeout", "wrong_order", "old_runner", "missing", "no_change"])
def test_single_usage_check_replayed_in_the_same_browser_call_without_exposing_inputs_or_page_text(
        lang, case, monkeypatch):
    snapshot = atelier_page.Snapshot(lang, rename=False)
    snapshot.doc = canvas_work.page_doc({"index.html": "<h1>Home</h1>", "shop.html": "<button>Buy</button>"})
    snapshot.head = "saved"
    track = atelier_turn._Checks()
    args = {"entry": "missing.html" if case == "missing" else "shop.html",
            "flow": {"steps": [{"do": "click", "target": "private-target"}], "appears": "private-expectation"}}
    for i, tool in enumerate(("check_page", "edit", "check_page")):
        event = {"index": i, "tool": tool, "arguments": args if not i else {}}
        track.observe({**event, "status": "running"})
        track.observe({**event, "status": "done"})
    requests = []

    def transport(request):
        data = json.loads(request.content)
        requests.append(data)
        assert data["widths"] == [360, 1280] and data["shots"] == [360, 1280]
        if case in ("old_runner", "missing"):
            assert "accept" not in data and data.get("clicks", True)
        else:
            assert data["clicks"] is False
            assert [x["page"] for x in data["accept"]] == ["shop.html"] * 2
            assert data["accept"][0]["steps"] == [] and data["accept"][1]["steps"] == args["flow"]["steps"]
        rows = [{"name": "before", "ran": True, "pass": True},
                {"name": "after", "ran": True, "pass": case != "failed", "timeout": case == "timeout",
                 "facts": {"text_changed": case != "no_change", "text_after": "private-text"}}]
        if case == "wrong_order":
            rows.reverse()
        return httpx.Response(200, json={"ok": True, "widths": {str(w): {"overflow_px": 0, "rendered": True}
                                                               for w in (360, 1280)}, "accept": rows})

    monkeypatch.setattr(pagecheck, "available", lambda *a: (True, ""))
    health = {"browser": True, "check": {} if case == "old_runner" else {"accept": {}}}
    ctx = Obj(seconds_left=lambda: 120, cancel=threading.Event())
    target = Obj(runner_url="https://test.invalid", runner_token="test")
    with httpx.Client(transport=httpx.MockTransport(transport)) as client:
        report = snapshot.verify(head="saved", target=target, client=client, session="isolated",
                                 health=health, ctx=ctx, layout="", flow=track.flow)
    assert len(requests) == 1 and "private-" not in str(report)
    assert report["ok"] is (case == "passed") and bool(report["problems"]) is not report["ok"]
    assert report["card"]["status"] == ("verified" if case == "passed" else "issues")
    if case in ("passed", "failed"):
        assert report["accept"] == {"status": "ran", "total": 1, "passed": int(case == "passed")}
    else:
        assert "accept" not in report


@pytest.mark.parametrize("lang", ["fr", "en"])
@pytest.mark.parametrize("case", ["passed", "first_failed", "timeout", "missing", "reordered", "duplicate", "short",
                                  "offline"])
def test_replay_distinct_flows_once_with_strict_pairing_and_no_input_retention(lang, case, monkeypatch):
    snapshot = atelier_page.Snapshot(lang, rename=False)
    snapshot.doc = canvas_work.page_doc({"index.html": "<h1>Home</h1>", "shop.html": "<button>Buy</button>"})
    snapshot.head = "saved"
    track = atelier_turn._Checks()
    second = "missing.html" if case == "missing" else "shop.html"
    for i, (entry, text) in enumerate([("index.html", "A"), ("./index.html", "A"), (second, "B"),
                                       ("index.html", "C"), ("index.html", "")]):
        flow = {"steps": [{"do": "type", "target": "#search", "text": text}], "appears": "private-result"}
        track.observe({"index": i, "status": "done", "tool": "check_page", "arguments": {"entry": entry, "flow": flow}})
        flow["steps"][0]["text"] = "private-modified"
    assert len(track.flow) == 3
    requests = []

    def transport(request):
        checks = json.loads(request.content)["accept"]
        requests.append(checks)
        rows = [{"name": t["name"], "ran": True, "pass": True,
                 "facts": {"text_changed": True, "text_after": "private-text"}} for t in checks]
        if case == "first_failed":
            rows[1]["pass"] = False
        if case == "timeout":
            rows[1]["timeout"] = True
        if case == "reordered":
            rows[:4] = rows[2:4] + rows[:2]
        if case == "duplicate":
            rows[2]["name"] = rows[0]["name"]
        if case == "short":
            rows.pop()
        return httpx.Response(200, json={"ok": True, "widths": {str(w): {"overflow_px": 0, "rendered": True}
                                                               for w in (360, 1280)}, "accept": rows})

    monkeypatch.setattr(pagecheck, "available", lambda *a: (True, ""))
    health = {"browser": case != "offline", "check": {"accept": {}}}
    ctx = Obj(seconds_left=lambda: 120, cancel=threading.Event())
    target = Obj(runner_url="https://test.invalid", runner_token="test")
    with httpx.Client(transport=httpx.MockTransport(transport)) as client:
        report = snapshot.verify(head="saved", target=target, client=client, session="isolated",
                                 health=health, ctx=ctx, layout="", flow=track.flow)
    assert track.flow == [] and "private-" not in str(report)
    assert report["ok"] is (case == "passed")
    if case != "offline":
        checks, = requests
        expected = ["A", "C"] if case == "missing" else ["A", "B", "C"]
        assert len({t["name"] for t in checks}) == len(checks) == 2 * len(expected)
        assert [t["steps"][0]["text"] for t in checks[1::2]] == expected
        assert [t.get("page") for t in checks] == [None] * 2 + (["shop.html"] * 2 if "B" in expected else []) + [None] * 2
        assert report["card"]["status"] == ("verified" if case == "passed" else "issues")
    else:
        assert not requests
    if case in ("passed", "first_failed", "missing", "timeout"):
        assert report["accept"] == {"status": "ran", "total": 2 if case in ("missing", "timeout") else 3,
                                    "passed": 3 if case == "passed" else 2}
    else:
        assert "accept" not in report
    if case != "passed":
        assert ("sur 3" if lang == "fr" else "of 3") in report["problems"][-1]


@pytest.mark.parametrize("case", ["stronger", "other-entry", "other-steps", "unknown", "failure",
                                  "failed-then-ambiguous", "weaker", "different-result"])
def test_only_a_proven_ambiguous_control_can_be_replaced_by_a_specific_result(case):
    track = atelier_turn._Checks()
    steps = [{"do": "click", "target": "Ouvrir"}, {"do": "click", "target": "Valider"}]
    weak = {"steps": steps, "expect": {"changed": True}}
    strong = {"steps": steps, "appears": "Devis validé"}

    def observe(flow, *, entry="index.html", unclear=False, failed=False):
        info = {"open_checks": 1} if failed else {"inconclusive_control": True} if unclear else {}
        track.observe({"index": len(track.flow), "status": "done", "tool": "check_page",
                       "arguments": {"entry": entry, "flow": flow}, "info": info})

    if case == "failed-then-ambiguous":
        observe(weak, failed=True)
    observe(strong if case in ("weaker", "different-result") else weak,
            unclear=case not in ("unknown", "failure"), failed=case == "failure")
    second = weak if case == "weaker" else strong
    if case == "different-result":
        second = {**strong, "appears": "Devis ouvert"}
    if case == "other-steps":
        second = {**strong, "steps": [steps[0]]}
    observe(second, entry="other.html" if case == "other-entry" else "./index.html")
    assert len(track.flow) == (1 if case == "stronger" else 2)
    if case == "stronger":
        assert track.flow[0][1][1]["expect"] == {"text": "Devis validé"}


def test_stale_snapshot_discards_bounded_turn_local_flows():
    track = atelier_turn._Checks()
    for i in range(4):
        flow = {"steps": [{"do": "press", "key": "Enter"}], "appears": f"private-{i}"}
        track.observe({"index": i, "status": "done", "tool": "check_page", "arguments": {"flow": flow}})
    assert len(track.flow) == 3 and not atelier_turn._Checks().flow
    snapshot = atelier_page.Snapshot("en", rename=False)
    snapshot.doc = canvas_work.page_doc({"index.html": "<h1>Home</h1>"})
    snapshot.head = "old"
    assert snapshot.verify(head="new", target=None, client=None, session=None, health={}, ctx=None,
                           layout="", flow=track.flow) is None
    assert not track.flow
