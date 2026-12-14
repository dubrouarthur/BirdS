"""A real local Git save and chat finalizer. No network, model or browser."""
from types import SimpleNamespace

import pytest

from birds.canvas import gitrepo, pagecheck
from birds.envs import sync
from birds.web import atelier_page, atelier_turn, codegit_web
from tests.test_atelier_turn import _stream, scenario  # noqa: F401


@pytest.mark.parametrize("case", ["broken", "repaired", "removed", "partial", "low_time", "draft_retested", "regressed"])
def test_passing_home_flow_does_not_clear_a_generic_failure_on_another_page(
        scenario, tmp_path, monkeypatch, case):  # noqa: F811
    args, _, _, ws = scenario
    repo = gitrepo.Repo.init(tmp_path / "store.git")
    files = {"index.html": b"<button>Home</button>", "shop/cart.html": b"<button>Confirm</button>"}
    base, _ = repo.commit(files, "Create")
    ws.st = {"sync": {"commit": base}}
    projects, req, agent = args["projects"], args["request"], args["agent"]
    projects.open = lambda _: repo
    monkeypatch.setattr(codegit_web, "STORE", projects)
    health = {**atelier_turn.runner.health(None), "browser": True, "check": {"accept": {}}}
    monkeypatch.setattr(atelier_turn.runner, "health", lambda *_: health)

    def workspace(*args, on_commit, **kwargs):
        def harvest(*_):
            files["index.html"] += b"<h1>Shop</h1>"
            if case == "removed":
                del files["shop/cart.html"]
            sha, _ = repo.commit(files, "Save")
            saved = sync.Accepted(sha, changed=["index.html"])
            ws.prepare_metadata(repo, saved, {})
            on_commit(sha)
            return saved

        ws.harvest = harvest
        return ws

    opened = []

    def browser(target, doc, frame, **kw):
        opened.append(doc["code"]["entry"])
        good = dict(rendered=True, overflow={360: 0, 1280: 0})
        if len(opened) == 1:
            assert kw.get("checks")
            if case == "low_time":
                args["ctx"].seconds_left = lambda: 5
            outcomes = tuple({"name": c["name"], "ran": True, "pass": True, "facts": {"text_changed": True}}
                             for c in kw["checks"])
            return pagecheck.PageCheck("checked", **good, outcomes=outcomes)
        assert not kw.get("checks") and not kw.get("shots")
        return pagecheck.PageCheck("checked", **good, clicks_tried=2, clicked=1 if case == "partial" else 2,
                                   click_errors=int(case in ("broken", "regressed")))

    monkeypatch.setattr(atelier_turn, "Workspace", workspace)
    monkeypatch.setattr(pagecheck, "check", browser)
    preview = "mcp__preview__check_page"
    actions = [(preview, {"entry": "./shop/cart.html"}, False), ("edit", {"file_path": "index.html"}, False)]
    outputs = {0: '{"open_checks":1}'}
    if case in ("draft_retested", "regressed"):
        outputs[len(actions)] = '{"open_checks":0}'
        actions.append(actions[0])
        if case == "regressed":
            actions.append(("edit", {"file_path": "shop/cart.html"}, False))
    else:
        outputs[len(actions)] = '{"open_checks":1}'
    actions.append((preview, {"flow": {"steps": [{"do": "click", "target": "Home"}], "appears": "Welcome"}}, False))
    _stream(ws, actions, "Le site est prêt !", outputs=outputs)
    agent.cfg = SimpleNamespace()
    req.runner_ask = False
    req.atelier_turn = lambda **kw: atelier_turn.drive(**{**args, **kw})
    extra = {"base": base, "token": args["token"], "names": list(files), "words": "Vérifie le site"}
    run = atelier_turn.attempt(agent, req, args["ctx"], extra, args["prompt"], [], "fr", False)
    confirmed = case in ("repaired", "draft_retested")
    assert not run.report.get("engine_failure")
    assert bool(run.report.get("atelier_incomplete")) != confirmed
    assert ("Le site est prêt" in run.answer) == confirmed
    assert "shop/cart.html" not in run.report.get("atelier_notice", "")
    if not confirmed:
        assert ("erreur JavaScript" if case in ("broken", "regressed") else "reste à confirmer") in run.answer
    card, = [w for w in run.widgets if w["type"] == "pagecheck"]
    assert card["click_errors"] == int(case in ("broken", "regressed"))
    assert opened == (["index.html"] if case in ("removed", "low_time") else ["index.html", "shop/cart.html"])


@pytest.mark.parametrize("lang,claim,detail", [
    ("fr", "Le vélo est corrigé.", "J’ai ajusté la position du guidon dans le code."),
    ("en", "The bike is fixed.", "I changed the handlebar position in the code."),
])
@pytest.mark.parametrize("case", ["slow", "missing", "no_flow", "start", "change", "add", "failed", "passed", "moved",
                                  "visual_only", "skipped", "command", "repaired"])
def test_game_claim_requires_a_final_check(scenario, tmp_path, monkeypatch, lang, claim, detail, case):  # noqa: F811
    args, _, _, ws = scenario
    repo = gitrepo.Repo.init(tmp_path / "bike.git")
    base, _ = repo.commit({"index.html": b"<h1>Bike</h1>"}, "Create")
    ws.st = {"sync": {"commit": base}}
    projects, req, agent = args["projects"], args["request"], args["agent"]
    projects.open = lambda _: repo
    monkeypatch.setattr(codegit_web, "STORE", projects)

    def workspace(*args, on_commit, **kwargs):
        def harvest(*_):
            sha, _ = repo.commit({"index.html": b"<button>Start</button><canvas></canvas>"}, "Save")
            saved = sync.Accepted(sha, changed=["index.html"])
            ws.prepare_metadata(repo, saved, {})
            on_commit(sha)
            return saved

        ws.harvest = harvest
        return ws

    def verify(snapshot, **kwargs):
        if case == "missing":
            return None
        slow = case == "slow"
        check = pagecheck.PageCheck("checked", rendered=True, timed_out=slow,
                                    overflow={360: 0} if slow else {360: 0, 1280: 0},
                                    clicked=1, clicks_tried=1)
        report = atelier_page._report(snapshot.doc, check, lang, "")
        if case == "visual_only":
            return report
        report["interactive"] = True
        if case not in ("no_flow", "slow"):
            report["accept"] = {"status": "ran", "total": 1, "passed": int(case != "failed")}
        if case == "skipped":
            report["accept"]["skipped"] = 1
        if case in ("start", "change", "add"):
            report["interaction_kind"] = case
            report["card"]["looked"] = ["360"]
        if case == "moved":
            repo.commit({"index.html": b"<h1>Other</h1>"}, "Concurrent")
        return report

    monkeypatch.setattr(atelier_turn, "Workspace", workspace)
    monkeypatch.setattr(atelier_page.Snapshot, "verify", verify)
    actions = []
    if case in ("command", "repaired"):
        actions = [("run_shell_command", {"command": "npm test"}, True),
                   ("run_shell_command", {"command": "npm test" if case == "repaired" else "pytest"}, False)]
    ready = "Le jeu est prêt !" if lang == "fr" else "The game is now ready!"
    warning = "Vérifie les collisions." if lang == "fr" else "Check collisions."
    _stream(ws, actions, f"{claim} {detail} **{ready}** {warning}")
    agent.cfg = SimpleNamespace()
    req.runner_ask = False
    req.atelier_turn = lambda **kw: atelier_turn.drive(**{**args, **kw})
    extra = {"base": base, "token": args["token"], "names": ["index.html"], "words": "Fix the bicycle",
             "visual_edit": case in ("missing", "visual_only")}
    run = atelier_turn.attempt(agent, req, args["ctx"], extra, args["prompt"], [], lang, False)
    assert not run.report.get("engine_failure")
    confirmed = case in ("passed", "repaired")
    assert detail in run.answer and warning in run.answer
    assert (claim in run.answer) == confirmed
    assert (ready in run.answer) == confirmed
    assert bool(run.report.get("atelier_incomplete")) != confirmed
    if case == "command":
        assert "code 9" in run.answer
    if case in ("slow", "no_flow", "failed", "moved"):
        assert "Page vérifiée" not in run.answer and "Page checked in a browser" not in run.answer
    if case == "slow":
        assert "360 px" in run.answer and "1280 px" in run.answer
        assert ("délai" if lang == "fr" else "timed out") in run.answer.lower()
        assert ("Aucune vérification d'usage" if lang == "fr" else "No usage check") in run.answer
    if case == "start":
        assert ("démarrage" if lang == "fr" else "start") in run.answer.lower()
    if case == "change":
        assert ("changement visuel" if lang == "fr" else "visual change") in run.answer.lower()
    if case == "add":
        assert ("rechargement" if lang == "fr" else "reload") in run.answer.lower()
    if case in ("start", "change", "add"):
        assert ("précèdent l’action" if lang == "fr" else "before the action") in run.answer
    if case == "failed":
        assert "0/1" in run.answer
    if case == "passed":
        assert "1/1" in run.answer
    if case in ("slow", "no_flow", "failed", "visual_only", "start", "change", "add"):
        assert [w["status"] for w in run.widgets if w.get("type") == "pagecheck"] == ["issues"]


@pytest.mark.parametrize("claim", [
    "Le vélo est **corrigé**.", "J’ai vérifié le rendu.", "Le jeu fonctionne désormais.",
    "The bike has been fixed.", "The bike is now working.", "The screenshot shows the rider after clicking Play.",
    "J’ai corrigé la collision.", "Tout fonctionne parfaitement !", "Le jeu est enfin prêt à jouer !",
    "I’ve fixed the collision.", "Everything works now!", "The game’s ready to play!",
])
def test_only_the_unsupported_verdict_is_removed(claim):
    detail = "J’ai modifié le calcul. Je ne peux pas confirmer que le vélo est corrigé."
    caveat = "I can't confirm whether the game is working."
    code = f"\x60{claim}\x60\n\x60\x60\x60\n{claim}\n\x60\x60\x60"
    text = f"{detail} {claim} {caveat}\n{code}"
    assert atelier_turn._without_verdict(text, unsaved=False, unconfirmed_page=True) == f"{detail} {caveat}\n{code}"


@pytest.mark.parametrize("lang,claim,warning", [
    ("fr", "J’ai corrigé le jeu, mais", "la collision reste à tester."),
    ("en", "I fixed the game, but", "the collision still needs testing."),
    ("fr", "J’ai corrigé `game.js`, mais", "je ne peux pas confirmer le résultat."),
    ("en", "I fixed `game.js`, but", "I can't confirm the outcome."),
])
def test_command_failure_preserves_caveat_on_same_line(scenario, lang, claim, warning):  # noqa: F811
    args, _, _, ws = scenario
    _stream(ws, [("run_shell_command", {"command": "npm test"}, True)], f"{claim} {warning}")
    run, _ = atelier_turn.drive(**{**args, "lang": lang})
    assert run.report["atelier_incomplete"] and "code 9" in run.answer
    assert claim not in run.answer and warning.lower() in run.answer.lower()


@pytest.mark.parametrize("answer,expected", [
    ("Le jeu est prêt : la vitesse augmente à chaque tour.", "La vitesse augmente à chaque tour."),
    ("The speed increases each turn — everything works as expected.", "The speed increases each turn."),
    ("Le jeu n’est pas prêt. Est-ce que tout fonctionne ?", None),
    ("I can't confirm whether the game is ready. Is everything working?", None),
    ("« Avertissement : le jeu est prêt ! »", None),
    ("> Example: the game is ready!", None),
])
def test_conditional_and_quoted_statements_are_not_verdicts(answer, expected):
    assert atelier_turn._without_verdict(answer, unsaved=False, unconfirmed_page=True) == (expected or answer)


def test_preview_prompt_distinguishes_changed_pixels_from_an_application_outcome(scenario, monkeypatch):  # noqa: F811
    args, spec, *_ = scenario
    args["agent"].cfg = SimpleNamespace()
    health = dict(atelier_turn.runner.health(None), browser=True)
    monkeypatch.setattr(atelier_turn.runner, "health", lambda *_: health)
    atelier_turn.drive(**args)
    assert '"expect":{"gone":"Jouer"}' in spec["system_prompt"]
    assert '"expect":{"changed":true}' in spec["system_prompt"]
    assert "Only screenshots explicitly marked phase=after show the result" in spec["system_prompt"]
    assert "test gameplay beyond Start" in spec["system_prompt"]
