"""Stored web views through the real Atelier adapter, Git save and chat finalizer. No CLI or network."""
import base64
import io
from types import SimpleNamespace as Obj

import pytest
from PIL import Image

from birds.canvas import gitrepo, pagecheck
from birds.envs import sync
from birds.harness import models
from birds.web import atelier_turn, atelier_visual, canvas_work, codegit_web
from birds.web.atelier_resume import Receipt
from tests.test_atelier_turn import OWNER, SECRET, _last_event, _stream, scenario  # noqa: F401


@pytest.mark.parametrize("case", ["slow", "late", "refused", "filtered", "moved", "other_commit", "store_error", "ok"])
def test_saved_page_receipt(scenario, tmp_path, monkeypatch, case):  # noqa: F811
    args, _, db, ws = scenario
    repo = gitrepo.Repo.init(tmp_path / "site.git")
    base, _ = repo.commit({"index.html": b"<h1>Before</h1>"}, "Create")
    receipt = args["ctx"].atelier_receipt = Receipt(db, SECRET, OWNER[5:], "turn123")
    ws.st = {"sync": {"commit": base, "branch": "main", "mark": "abc", "machine": "https://test.invalid"}}
    projects, req, agent = args["projects"], args["request"], args["agent"]
    projects.open = lambda _: repo
    monkeypatch.setattr(codegit_web, "STORE", projects)
    monkeypatch.setenv("BIRD_PAGECHECK_LOOK", "1")
    health = dict(atelier_turn.runner.health(None), browser=True)
    monkeypatch.setattr(atelier_turn.runner, "health", lambda *_: health)
    calls = []
    now = [100.0]
    monkeypatch.setattr(atelier_visual, "time", Obj(monotonic=lambda: now[0]))

    def workspace(*args, on_commit, **kwargs):
        def harvest(*_):
            sha, _ = repo.commit({"index.html": b"<h1>Saved</h1>"}, "Save")
            saved = sync.Accepted(sha, changed=["index.html"])
            ws.prepare_metadata(repo, saved, {})
            on_commit(sha)
            return saved

        ws.harvest = harvest
        return ws

    monkeypatch.setattr(atelier_turn, "Workspace", workspace)
    buffer = io.BytesIO()
    Image.new("RGB", (360, 240), "#319657").save(buffer, format="JPEG")
    jpeg = base64.b64encode(buffer.getvalue()).decode()

    def check(target, doc, frame, **kw):
        assert kw["shots"] and "Saved" in str(doc)
        calls.append("browser")
        return pagecheck.PageCheck("checked", rendered=True, timed_out=case == "slow",
                                   overflow={360: 0} if case == "slow" else {360: 0, 1280: 0},
                                   shots=(pagecheck.Shot(360, "light", jpeg),))

    def chat(messages, max_tokens, **kw):
        calls.append("vision")
        assert messages[-1]["content"][-1]["image_url"]["url"].endswith(jpeg)
        if case == "moved":
            repo.commit({"index.html": b"<h1>Other</h1>"}, "Concurrent")
        if case == "late":
            now[0] = kw["deadline"] + 1
        return {"text": '{"issues":[]}', "finish_reason": "content_filter" if case == "filtered" else "stop",
                "refusal": "private-reason" if case == "refused" else None,
                "prompt_tokens": 30, "completion_tokens": 6, "cached_tokens": 5}

    def execute(**kw):
        run, commits = atelier_turn.drive(**{**args, **kw})
        # A later commit in the same handoff must not inherit the earlier revision's receipt.
        if case == "other_commit":
            sha, _ = repo.commit({"index.html": b"<h1>Other</h1>"}, "Subsequent")
            commits.append(sha)
        if case == "store_error":
            def offline(token):
                raise gitrepo.GitError("store_error")
            projects.open = offline
        return run, commits

    monkeypatch.setattr(pagecheck, "check", check)
    agent.cfg = Obj()
    agent.llm = Obj(model_spec=models.BIRD_35B, chat=chat, router_structured="")
    req.runner_ask = False
    req.atelier_turn = execute
    extra = {"base": base, "token": args["token"], "names": ["index.html"], "words": args["prompt"]}
    run = atelier_turn.attempt(agent, req, args["ctx"], extra, args["prompt"], [], "fr", False)
    assert not run.report.get("engine_failure") and "atelier_page" not in run.report
    assert "private-reason" not in str([run.answer, run.report, run.steps, run.widgets])
    assert jpeg[:80] not in str([run.answer, run.report, run.steps])
    assert calls == (["browser"] if case == "slow" else ["browser", "vision"])
    if case != "slow":
        assert run.usage[-1] == {"prompt_tokens": 30, "completion_tokens": 6, "cached_tokens": 5}
        assert all(run.report[k] == sum(step.get(k, 0) for step in run.usage) for k in run.usage[-1])
    cards = [w for w in run.widgets if w["type"] == "pagecheck"]
    saved = receipt.read()
    assert saved["end"] and saved["incomplete"] is (case in ("slow", "moved", "other_commit", "store_error"))
    if case == "store_error":
        assert run.report["project_error"] == "store_error" and run.report["atelier_incomplete"] and not cards
        projects.open = lambda _: repo
        response, = [e for e in receipt.events(saved, projects) if e["type"] == "answer"]
        assert response["stop_reason"] == "interrupted"
        return
    if case in ("moved", "other_commit"):
        assert "Other" in str(run.canvas["doc"]) and not cards
        assert "version antérieure" in run.answer or "Non vérifié" in run.answer
        assert run.report["atelier_incomplete"] and "Terminé." not in run.answer
        return
    card, = cards
    assert card["previews"][0]["width"] == 360
    if case == "slow":
        assert card["timed_out"] and card["widths"] == [360] and card["status"] == "issues"
        assert run.report["atelier_incomplete"] and "Terminé" not in run.answer
        assert card["review_state"] == "skipped" and not card["looked"]
    elif case == "ok":
        assert card["review_state"] == "complete" and card["looked"] == ["360"]
    else:
        assert card["status"] == "verified" and card["widths"] == [360, 1280]
        assert card["review_state"] == "unavailable" and not card["looked"] and "review" not in card


def test_read_only_request_out_of_time_does_not_claim_a_save(scenario, tmp_path, monkeypatch):  # noqa: F811
    args, _, _, ws = scenario
    repo = gitrepo.Repo.init(tmp_path / "site.git")
    head, _ = repo.commit({"index.html": b"<h1>Saved</h1>"}, "Create")
    projects, req, agent, ctx = args["projects"], args["request"], args["agent"], args["ctx"]
    projects.open = lambda _: repo
    monkeypatch.setattr(codegit_web, "STORE", projects)
    health = dict(atelier_turn.runner.health(None), browser=True)
    monkeypatch.setattr(atelier_turn.runner, "health", lambda *_: health)
    monkeypatch.setattr(pagecheck, "check", lambda *a, **kw: pytest.fail("unexpected browser call"))
    ws.st = {"sync": {"commit": head}}
    ws.harvest = lambda *_: setattr(ctx, "seconds_left", lambda: 10)
    _stream(ws, [("mcp__preview__check_page", {"entry": "index.html"}, False)], "Terminé.")
    req.runner_ask = False
    req.atelier_turn = lambda **kw: atelier_turn.drive(**{**args, **kw})
    agent.cfg = Obj()
    extra = {"base": head, "token": args["token"]}
    run = atelier_turn.attempt(agent, req, ctx, extra, "Vérifie le rendu.", [], "fr", False)
    card, = [w for w in run.widgets if w["type"] == "pagecheck"]
    assert card["status"] == "unverified" and card["reason"] == "time"
    assert "Non vérifié" in run.answer and "Aucun fichier modifié" in run.answer
    assert "enregistrés" not in run.answer and "Terminé" not in run.answer
    assert run.report["atelier_incomplete"]


@pytest.mark.parametrize("lang", ["fr", "en"])
@pytest.mark.parametrize("case", [
    "notes", "same", "visual", "expired", "moved", "partial", "optional", "stop_unavailable", "stop_complete",
])
def test_page_check_follows_the_accepted_tree(
        scenario, tmp_path, monkeypatch, capsys, lang, case):  # noqa: F811
    """A preview step can accompany a non-web edit. The final report and reload must agree."""
    args, _, db, ws = scenario
    repo = gitrepo.Repo.init(tmp_path / "site.git")
    base, _ = repo.commit({"index.html": b"<h1>Saved</h1>"}, "Create")
    projects, req, agent, ctx = args["projects"], args["request"], args["agent"], args["ctx"]
    projects.open = lambda _: repo
    monkeypatch.setattr(codegit_web, "STORE", projects)
    health = dict(atelier_turn.runner.health(None), browser=True)
    monkeypatch.setattr(atelier_turn.runner, "health", lambda *_: health)
    ctx.atelier_receipt = Receipt(db, SECRET, OWNER[5:], "turn123")
    ws.st = {"sync": {"commit": base, "branch": "main", "mark": "abc", "machine": "https://test.invalid"}}
    seen = []

    def check(target, doc, frame, **kw):
        assert kw["shots"] and "Saved" in str(doc)
        seen.append(repo.ref())
        if case.startswith("stop_"):
            ctx.cancel.set()
            if case == "stop_unavailable":
                return pagecheck.unavailable("time")
        return pagecheck.PageCheck("checked", rendered=True, overflow={360: 0, 1280: 0})

    def workspace(*args, on_commit, **kwargs):
        def harvest(*_):
            if case in ("same", "visual"):
                return sync.Accepted(None)
            sha, _ = repo.commit({"index.html": b"<h1>Saved</h1>", "notes.md": b"Notes"}, "Save")
            saved = sync.Accepted(sha, changed=["notes.md"])
            if case == "partial":
                saved.conflicts = ["style.css"]
            ws.prepare_metadata(repo, saved, {})
            on_commit(sha)
            if case == "expired":
                ctx.seconds_left = lambda: 10
            elif case == "moved":
                repo.commit({"index.html": b"<h1>New</h1>"}, "Concurrent")
            return saved

        ws.harvest = harvest
        return ws

    monkeypatch.setattr(atelier_turn, "Workspace", workspace)
    monkeypatch.setattr(pagecheck, "check", check)
    verdict = "Terminé." if lang == "fr" else "Done."
    steps = [] if case in ("optional", "visual") else [("mcp__preview__check_page", {"entry": "index.html"}, False)]
    _stream(ws, steps, verdict)
    req.runner_ask = False
    req.atelier_turn = lambda **kw: atelier_turn.drive(**{**args, **kw})
    agent.cfg = Obj()
    extra = {"base": base, "token": args["token"], "names": ["index.html"]}
    if case == "visual":
        extra.update(visual_edit=True, words="Tout le site en orange")
    run = atelier_turn.attempt(agent, req, ctx, extra, args["prompt"], [], lang, False)
    event, receipt = _last_event(capsys), ctx.atelier_receipt.read()
    cards = [w for w in run.widgets if w["type"] == "pagecheck"]
    if case.startswith("stop_"):
        assert event["reason"] == run.report["engine_failure"] == "stopped"
        assert receipt["end"] and receipt["failed"] and receipt["head"] == repo.ref()
        assert verdict not in run.answer and not run.report.get("atelier_notice")
        assert not cards
        return
    partial = case in ("expired", "moved", "partial")
    assert bool(run.report.get("atelier_incomplete")) is partial
    assert receipt["end"] and not receipt["failed"] and receipt["incomplete"] is partial
    assert event["outcome"] == ("partial" if partial else "completed")
    assert seen == ([repo.ref()] if case in ("notes", "same", "visual") else [])
    assert (verdict in run.answer) == (not partial and case != "visual")
    if case in ("notes", "same", "visual"):
        assert len(cards) == 1 and cards[0]["status"] == "verified"
    elif case == "expired":
        assert len(cards) == 1 and cards[0]["status"] == "unverified" and cards[0]["reason"] == "time"
    else:
        assert not cards
    if receipt.get("head") and case != "moved":
        resumed = ctx.atelier_receipt.events(receipt, projects)
        answer, = [e for e in resumed if e["type"] == "answer"]
        assert answer["stop_reason"] == ("interrupted" if partial else "answer")


@pytest.mark.parametrize("lang,answer,note", [
    ("fr", "C’est fait. J’ai enregistré la page. Les tests passent.", "La dépendance manque."),
    ("en", "Done. I saved the page. All tests passed.", "The dependency is missing."),
])
def test_denial_drops_chained_verdicts_only(scenario, lang, answer, note):  # noqa: F811
    args, _, _, ws = scenario
    detail = f"{note}\n```\n{answer}\n```"
    _stream(ws, [], f"{answer} {detail}", denied=True)
    run, commits = atelier_turn.drive(**{**args, "lang": lang})
    assert not commits and run.report["atelier_incomplete"]
    assert run.answer == run.report["atelier_notice"] + "\n\n" + detail


@pytest.mark.parametrize("lang", ["fr", "en"])
@pytest.mark.parametrize("own_save,read_only", [(False, False), (True, False), (False, True)])
def test_concurrent_save_is_visible_but_not_credited_to_atelier(
        scenario, tmp_path, monkeypatch, lang, own_save, read_only):  # noqa: F811
    args, _, _, ws = scenario
    repo = gitrepo.Repo.init(tmp_path / "site.git")
    base, _ = repo.commit({"index.html": b"<h1>Before</h1>"}, "Create")
    projects, req, agent = args["projects"], args["request"], args["agent"]
    projects.open = lambda _: repo
    monkeypatch.setattr(codegit_web, "STORE", projects)
    claim = "Tous les tests passent." if lang == "fr" else "All tests passed."
    if read_only:
        _stream(ws, [("run_shell_command", {"command": "npm test"}, False)], claim)
    else:
        _stream(ws, [("write_file", {"file_path": "style.css", "content": "body{}"}, False)], "")

    def execute(**kw):
        run, commits = atelier_turn.drive(**{**args, **kw})
        repo.commit({"index.html": b"<h1>Other editor</h1>"}, "Concurrent")
        if own_save:
            sha, _ = repo.commit({"index.html": b"<h1>Other editor</h1>", "style.css": b"body{}"}, "Save")
            commits.append(sha)
        return run, commits

    req.runner_ask = False
    req.atelier_turn = execute
    agent.cfg = Obj()
    extra = {"base": base, "token": args["token"], "names": ["index.html"], "words": args["prompt"]}
    run = atelier_turn.attempt(agent, req, args["ctx"], extra, args["prompt"], [], lang, False)
    assert "Other editor" in str(run.canvas["doc"])
    assert "index.html" not in run.answer
    if own_save:
        assert "style.css" in run.answer
    else:
        assert run.report["atelier_incomplete"] and claim not in run.answer
        assert ("en parallèle" if lang == "fr" else "concurrently") in run.answer
        assert ("Aucun fichier" if lang == "fr" else "No file") in run.answer
        assert ("C'est écrit" if lang == "fr" else "It is written") not in run.answer


@pytest.mark.parametrize("claim,detail", [
    ("300 superbes photos ajoutées.", "Le catalogue contient 300 photos. J’ai corrigé le titre."),
    ("I added 300 photos.", "I counted 300 photos. I fixed the title."),
])
def test_picture_receipt_preserves_unrelated_facts_and_code(claim, detail):
    rest = f"{detail}\n```\n{claim}\n```"
    assert canvas_work._picture_receipt(f"{claim}\n{rest}", "OK") == f"{rest}\n\nOK"


def test_interleaved_edits_do_not_credit_a_combined_diff(tmp_path):
    repo = gitrepo.Repo.init(tmp_path / "site.git")
    base, _ = repo.commit({"index.html": b"before"}, "Create")
    first, _ = repo.commit({"index.html": b"after"}, "Save")
    repo.commit({**repo.files_at(), "another.txt": b"editor"}, "Concurrent")
    last, _ = repo.commit({**repo.files_at(), "style.css": b"body{}"}, "Save again")
    run = Obj(report={"engine_mode": "atelier"}, stop_reason="answer")
    text = canvas_work.summary(repo, {"base": base, "made": [first, last]}, run, "fr")
    assert "2 étapes" in text and "en parallèle" in text and "another.txt" not in text
