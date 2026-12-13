"""Stored web views through the real Atelier adapter, Git save and chat finalizer. No CLI or network."""
import base64
import io
from types import SimpleNamespace as Obj

import pytest
from PIL import Image

from birds.canvas import gitrepo, pagecheck
from birds.envs import sync
from birds.harness import models
from birds.web import atelier_turn, atelier_visual, codegit_web
from tests.test_atelier_turn import _stream, scenario  # noqa: F401


@pytest.mark.parametrize("case", ["slow", "late", "refused", "filtered", "moved", "other_commit", "ok"])
def test_saved_page_receipt(scenario, tmp_path, monkeypatch, case):  # noqa: F811
    args, _, _, ws = scenario
    repo = gitrepo.Repo.init(tmp_path / "site.git")
    base, _ = repo.commit({"index.html": b"<h1>Before</h1>"}, "Create")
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
    if case in ("moved", "other_commit"):
        assert "Other" in str(run.canvas["doc"]) and not cards
        assert "version antérieure" in run.answer or "Non vérifié" in run.answer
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
