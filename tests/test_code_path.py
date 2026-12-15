"""The code path of a model that works in a loop (birds/web/canvas_work.py, 11/12/2026): every new code request is
built by the loop, whatever the kit call said of its size; the page is checked in a browser and the model's OWN
acceptance checks are played there (birds/canvas/acceptance.py), their failures going back to it; a turn that ends
with no file is asked once more, then said plainly; one user turn is one canvas version; the answer says what was
verified and what was not. Where projects are not kept (a serverless instance with no store) the loop still runs,
on a project of the turn, and a continuation restores it from its signed state or says it was lost.

A scripted model plays the 35B; ``pagecheck.check`` and ``acceptance.run`` are scripted (the real Chromium is
tests/test_runner_accept.py)."""

from __future__ import annotations

import dataclasses
import time

import pytest

from birds.canvas import acceptance, pagecheck, turn
from birds.canvas import code as codefiles
from birds.web import canvas_web, canvas_work, codegit_web
from tests.test_work_loop import SECRET, call, fake_runner  # noqa: F401 - the fixture, used by name
from tests.test_work_new_project import Ctx, Req, agent_for, checked, plan, script_checks

PAGE = ('<!doctype html><html lang="fr"><head><meta charset="utf-8"><title>Tâches</title></head><body><h1>Tâches</h1>'
        '<input id="t" placeholder="Nouvelle tâche"><button id="add">Ajouter</button><ul id="l"></ul>'
        "<script>add.onclick = () => { l.innerHTML += '<li>' + t.value + '</li>' }</script></body></html>\n")  # fmt: skip
CHECKS = [{"name": "Entrée ajoute la tâche",
           "steps": [{"do": "type", "target": "#t", "text": "Pain", "enter": True}], "expect": {"text": "Pain"}},
          {"name": "Le bouton ajoute la tâche",
           "steps": [{"do": "type", "target": "#t", "text": "Lait"}, {"do": "click", "target": "Ajouter"}],
           "expect": {"text": "Lait"}}]  # fmt: skip


@pytest.fixture
def store(tmp_path, monkeypatch):
    s = codegit_web.Store(tmp_path / "p", SECRET)
    monkeypatch.setattr(codegit_web, "STORE", s)
    monkeypatch.setattr(codegit_web, "WHO", lambda request: "user:42")
    monkeypatch.delenv("BIRD_WORK_LOOP", raising=False)
    monkeypatch.setattr(acceptance, "offered", lambda cfg, client=None: (True, ""))
    return s


def result(*passed: bool, names=("Entrée ajoute la tâche", "Le bouton ajoute la tâche")) -> acceptance.Result:
    return acceptance.Result(status="ran", outcomes=tuple(
        acceptance.Outcome(name=n, passed=ok, ran=True, why="" if ok else "the text « Pain » is not on the page",
                           facts={} if ok else {"text_after": "Tâches Ajouter"})
        for n, ok in zip(names, passed, strict=False)))  # fmt: skip


def script_accept(monkeypatch, results):
    played: list[list[dict]] = []

    def fake(cfg, doc, frame, checks, **kw):
        played.append(checks)
        return results[min(len(played), len(results)) - 1]

    monkeypatch.setattr(acceptance, "run", fake)
    return played


def new(agent, ctx=None, words="Crée une todo list", lang="fr", p=None):
    return canvas_work.run_new(agent, p or plan("page"), Req(), ctx or Ctx(), user_sent=words, words=words,
                               system="Tu es Bird.", history=[], lang=lang)  # fmt: skip


def say(text: str) -> str:
    """A final answer of the scripted model (its reasoning is closed first, as the live model's is)."""
    return "</think>" + text


WRITE = call("project_write", path="index.html", content=PAGE, message="Ajoute la page")


@pytest.mark.usefixtures("fake_runner")
def test_failed_browser_script_does_not_displace_native_page_check(store, tmp_path, monkeypatch):
    seen = script_checks(monkeypatch, [checked()])
    # No local Playwright script in the project. Its failure is real, but the page is still testable.
    command = "node playwright-check.cjs"
    texts = [WRITE, call("project_run", command=command)] + [say("Le script a échoué.")] * 7
    run = new(agent_for(tmp_path, texts))
    assert [step.tool for step in run.steps].count("project_run") == 1
    assert any("[exit code 1]" in m["content"] for m in run.messages if m["role"] == "tool")
    assert len(seen) == 1
    assert any(step.tool == "check_page" and step.info.get("gate") for step in run.steps)
    assert f"`{command}` échoue (exit 1)" in run.answer
    assert "dans un navigateur (360 et 1280 px)" in run.answer
    assert "Aucune vérification d'usage" in run.answer


def test_fallback_page_check_obeys_limits_and_only_probes_an_unchecked_revision():
    from types import SimpleNamespace

    from birds.canvas import work

    failed = {"head": "rev", "ok": False, "exit": 1, "command": "node smoke.cjs"}
    project = {"head": "rev", "last_run": failed.copy()}
    loop = SimpleNamespace(policy=work.WorkPolicy(), tools={}, lang="en", extra={"page": True},
                           project=project, head=lambda: project["head"])
    mem = {"gates": 0}
    gate = work.Loop._gate
    assert gate(loop, mem, "")[0] == "note"
    loop.tools["check_page"] = object()
    assert gate(loop, mem, "budget") is None
    project["web_missing"] = "style.css"
    assert gate(loop, mem, "")[0] == "note"
    del project["web_missing"]
    project["last_page"] = {"head": "rev", "checked": True, "ok": True}
    assert gate(loop, mem, "")[0] == "note"
    project["last_page"]["head"] = "old"
    assert gate(loop, mem, "") == ("check", "")
    assert gate(loop, mem, "")[0] == "note"  # even if no browser receipt arrived
    assert project["last_run"] == failed


# ------------------------------------------------------------------ the model's own checks, cleaned and read


def test_the_models_checks_are_cleaned_never_trusted():
    raw = [{"name": " Flèche  droite ", "steps": [{"do": "press", "key": " ", "times": 99}, {"do": "press", "key": "A"},
                                                  {"do": "press", "key": "rm -rf"}, {"do": "eval", "js": "x"},
                                                  {"do": "wait", "ms": 99999}], "expect": {"changed": True}},
           {"name": "sans attente", "steps": [{"do": "click", "target": "Start"}], "expect": {}},
           {"name": "sans geste", "steps": [], "expect": {"text": "x"}}, "nope",
           {"steps": [{"do": "type", "target": "#t", "text": "x" * 500, "enter": "yes"}], "expect": {"gone": "Vide"}}]  # fmt: skip
    got = acceptance.clean(raw)
    assert [c["name"] for c in got] == ["Flèche droite", "check 2"]
    assert got[0]["steps"] == [{"do": "press", "key": "Space", "times": 20}, {"do": "press", "key": "a", "times": 1},
                               {"do": "wait", "ms": 1500}]  # fmt: skip
    assert len(got[1]["steps"][0]["text"]) == 200 and got[1]["steps"][0]["enter"] is False
    site = acceptance.clean([{**CHECKS[0], "page": "./commande.html", "expect": {"moving": False}},
                             {**CHECKS[0], "page": "https://x.example/a.html"}, {**CHECKS[0], "page": "../a.html"}])  # fmt: skip
    assert [c.get("page") for c in site] == ["commande.html", None, None] and site[0]["expect"] == {"moving": False}
    assert acceptance.clean(None) == [] and acceptance.clean("x") == [] and acceptance.clean([{}]) == []
    assert len(acceptance.clean([CHECKS[0]] * 30)) == acceptance.MAX + 1


def test_the_runners_answer_is_read_as_facts_and_a_failure_is_one_line_for_the_model():
    got = acceptance.parse({"ok": True, "duration_ms": 6200, "accept": [
        {"name": "Entrée ajoute", "ran": True, "pass": False, "why": "the text « Pain » is not on the page",
         "facts": {"text_changed": False, "handlers": 0, "text_after": "Tâches", "secret": "x"}},
        {"name": "Bouton absent", "ran": True, "pass": False, "why": "no control « Vider »",
         "facts": {"controls": ["Ajouter", 3]}},
        {"name": "ok", "ran": True, "pass": True, "facts": {}}, "junk"]})  # fmt: skip
    assert got.ran and got.passed == 1 and not got.ok and got.seconds == 6.2
    assert "secret" not in got.outcomes[0].facts
    f = got.failures()
    assert f[0] == "acceptance check « Entrée ajoute » failed: the text « Pain » is not on the page (page text then: « Tâches »)"
    assert f[1].endswith("(controls on the page: Ajouter)")
    assert got.lines().startswith("Acceptance checks: 1/3 passed.\n- ok: ok\n- acceptance check")
    assert got.as_dict() == {"status": "ran", "reason": "", "passed": 1, "total": 3, "failed": ["Entrée ajoute", "Bouton absent"],
                             "skipped": 0}
    assert not acceptance.parse({"ok": False}).ran and acceptance.parse({"ok": True}).reason == "failed"
    assert acceptance.unavailable("runner_old").lines() == "Acceptance checks not run (runner_old)."


# ------------------------------------------------------------------ the loop is the path


def test_a_single_page_asked_of_a_loop_model_goes_through_the_loop_and_falls_back_when_it_cannot(tmp_path, monkeypatch, store):
    import inspect

    src = inspect.getsource(canvas_web._run_canvas)
    # the order in the turn: the loop first (an edit, then a creation), the page written at once only after it
    assert src.index("canvas_work.run_work(") < src.index("canvas_work.new_wanted(") < src.index("canvas_work.run_new(")
    agent = agent_for(tmp_path, [])
    assert canvas_work.new_wanted(agent, plan("page"), Req())
    monkeypatch.setattr(codegit_web.STORE, "new", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("quota")))
    assert new(agent) is None  # no project could be opened: the caller writes the page at once (the fallback)


@pytest.mark.usefixtures("fake_runner")
def test_early_interactions_wait_for_the_linked_stylesheet_and_run_on_the_final_revision(store, tmp_path, monkeypatch):
    seen = script_checks(monkeypatch, [checked()])
    played = script_accept(monkeypatch, [result(True, True)])
    html = PAGE.replace("</head>", '<link rel="stylesheet" href="style.css"></head>')
    agent = agent_for(tmp_path, [
        call("project_write", path="index.html", content=html, message="Crée la liste"),
        call("check_page", checks=CHECKS),
        call("project_write", path="style.css", content="body{margin:0}", message="Ajoute les styles"),
        say("La liste est prête."),
    ])
    run = new(agent)
    assert len(seen) == 1 and played == [acceptance.clean(CHECKS)]
    assert {f["name"] for f in codefiles.files_of(seen[0])} == {"index.html", "style.css"}
    assert run.canvas["project"]["head"] == store.open(run.canvas["project"]["id"]).ref()


@pytest.mark.usefixtures("fake_runner")
def test_the_models_checks_are_played_their_failure_goes_back_and_the_fixed_page_is_played_again(store, tmp_path, monkeypatch):
    script_checks(monkeypatch, [checked()])
    played = script_accept(monkeypatch, [result(False, True), result(True, True)])
    texts = [WRITE, call("check_page", checks=CHECKS),
             call("project_edit", path="index.html", message="Entrée ajoute la tâche",
                  edits=[{"old": "<script>", "new": "<script>t.onkeydown = (e) => e.key === 'Enter' && add.click();"}]),
             call("check_page"), "La liste est prête : Entrée ou le bouton ajoutent une tâche."]  # fmt: skip
    ctx = Ctx()
    run = new(agent_for(tmp_path, texts), ctx)
    tool = [m["content"] for m in run.messages if m["role"] == "tool"]
    first = next(t for t in tool if "Acceptance checks: 1/2 passed." in t)
    assert "acceptance check « Entrée ajoute la tâche » failed" in first and "the CHECK is wrong" in first
    # the second call stated none: the ones of this turn are played again, on the fixed page
    assert len(played) == 2 and played[1] == played[0] == acceptance.clean(CHECKS)
    assert any("Acceptance checks: 2/2 passed." in t for t in tool)
    assert "2 vérifications écrites par Bird, jouées dans le navigateur : 2/2 passent." in run.answer
    assert "Page vérifiée dans un navigateur (360 et 1280 px)" in run.answer
    card = next(w for w in run.widgets if w["type"] == "pagecheck")
    assert card["status"] == "verified" and card["scenarios"] == {"passed": 2, "total": 2, "pending": 0}
    # the project keeps them: the next turn's edit plays the same checks without stating them again
    token = run.canvas["project"]["id"]
    assert store.meta(token)["page_checks"] == acceptance.clean(CHECKS)
    assert canvas_work._stored_checks(token) == acceptance.clean(CHECKS)
    assert run.harness_answer is True  # no « Vérifications faites n/n chiffres » card under a code turn


@pytest.mark.usefixtures("fake_runner")
@pytest.mark.parametrize("repair", [False, True])
@pytest.mark.parametrize("rewrite", [False, True])
def test_replacing_a_failed_enter_key_cannot_clear_it(store, tmp_path, monkeypatch, repair, rewrite):
    script_checks(monkeypatch, [checked()])
    subset = [{**CHECKS[0], "expect": {"changed": True}}, CHECKS[1]] if rewrite else [CHECKS[1]]
    passed = result(True, True, names=[c["name"] for c in subset])
    played = script_accept(monkeypatch, [result(False, True), passed, result(True, True)])
    texts = [WRITE, call("check_page", checks=CHECKS), call("check_page", checks=subset), say("C’est prêt.")]
    if repair:
        # A genuine edit triggers the harness's automatic check of the saved page.
        texts.append(call("project_edit", path="index.html", message="Entrée ajoute la tâche",
                          edits=[{"old": "<script>", "new": "<script>t.onkeydown = (e) => e.key === 'Enter' && add.click();"}]))
    run = new(agent_for(tmp_path, texts + [say("C’est prêt.")] * 8))
    notes = [m["content"] for m in run.messages if m["role"] == "user"]
    assert any("not replayed" in n and CHECKS[0]["name"] in n for n in notes)
    assert canvas_work._stored_checks(run.canvas["project"]["id"]) == acceptance.clean(CHECKS)
    card = next(w for w in run.widgets if w["type"] == "pagecheck")
    if repair:
        assert len(played) == 3 and played[2] == played[0]
        assert card["status"] == "verified" and "2/2 passent" in run.answer
    else:
        assert len(played) == 2 and card["status"] == "issues"
        assert "C’est prêt" not in run.answer and "Page vérifiée" not in run.answer
        assert "non rejoué" in run.answer and CHECKS[0]["name"] in run.answer


@pytest.mark.usefixtures("fake_runner")
def test_next_edit_cannot_discard_the_failed_enter_key_and_an_exact_replay_retires_it(store, tmp_path, monkeypatch):
    script_checks(monkeypatch, [checked()])
    button = result(True, names=(CHECKS[1]["name"],))
    played = script_accept(monkeypatch, [result(False, True), button, result(True, True), button])
    initial = new(agent_for(tmp_path, [WRITE, call("check_page", checks=CHECKS)] + [say("C’est prêt.")] * 8))
    token = initial.canvas["project"]["id"]
    req = Req()
    req.canvas = initial.canvas
    change = call("project_edit", path="index.html", message="Gestion du clavier",
                  edits=[{"old": "<script>", "new": "<script>t.onkeydown = (e) => e.key === 'Enter' && add.click();"}])
    texts = [change, call("check_page", checks=CHECKS[1:]), say("C’est prêt."), call("check_page"), say("Testé.")]
    words = "Corrige le clavier"
    edited = canvas_work.run_work(agent_for(tmp_path, texts), edit_plan(), req, Ctx(), user_sent=words,
                                  words=words, system=None, history=[], lang="fr")
    assert any("not replayed" in m["content"] for m in edited.messages if m["role"] == "user")
    assert played[2] == played[0] and "2/2 passent" in edited.answer
    st = {}
    tool = canvas_work.check_tool(agent_for(tmp_path, []), token, "fr", None, st, "Vérifie le bouton")
    assert "not replayed" not in tool.run({"checks": CHECKS[1:]})
    assert st["last_page"]["ok"] and canvas_work._stored_checks(token) == acceptance.clean(CHECKS[1:])


@pytest.mark.parametrize("stale", [False, True])
def test_read_only_turn_preserves_a_failure_without_demanding_an_edit_and_unrelated_revision_drops_it(
        store, tmp_path, monkeypatch, stale):
    token, repo = store.new("Liste", {"kind": "bird"})
    repo.commit({"index.html": PAGE.encode()}, "Liste")
    script_checks(monkeypatch, [checked()])
    button = result(True, names=(CHECKS[1]["name"],))
    played = script_accept(monkeypatch, [result(False, True), button])
    agent = agent_for(tmp_path, [])
    canvas_work.check_tool(agent, token, "fr", None, {}, "Teste").run({"checks": CHECKS})
    st = {}
    tool = canvas_work.check_tool(agent, token, "fr", None, st, "Décris la page", base=repo.ref)
    assert "Do not claim a fix" in tool.run({})
    assert len(played) == 1 and st["last_page"]["ok"] and st["last_page"]["card"]["status"] == "issues"
    assert "Page vérifiée" not in " ".join(canvas_work.verified_lines(st, repo.ref(), "fr"))
    current = PAGE.replace("Tâches", "Commandes") if stale else PAGE
    if stale:
        repo.commit({"index.html": current.encode()}, "Autre version")
    base = repo.ref()
    repo.commit({"index.html": current.encode(), "style.css": b"h1 {color: navy}"}, "Ajuste le style")
    st = {}
    edit = canvas_work.check_tool(agent, token, "fr", None, st, "Ajuste le style", base=lambda: base)
    report = edit.run({"checks": CHECKS[1:]})
    assert ("not replayed" in report) is not stale
    assert st["last_page"]["ok"] is stale
    assert canvas_work._stored_checks(token) == acceptance.clean(CHECKS[1:] if stale else CHECKS)


def test_unavailable_browser_on_an_edit_cannot_clear_a_previous_failure(store, tmp_path, monkeypatch):
    token, repo = store.new("Liste", {"kind": "bird"})
    repo.commit({"index.html": PAGE.encode()}, "Liste")
    script_checks(monkeypatch, [checked()])
    button = result(True, names=(CHECKS[1]["name"],))
    script_accept(monkeypatch, [result(False, True), acceptance.unavailable("busy"), button])
    agent = agent_for(tmp_path, [])
    canvas_work.check_tool(agent, token, "fr", None, {}, "Teste").run({"checks": CHECKS})
    base = repo.ref()
    repo.commit({"index.html": (PAGE + "\n").encode()}, "Première tentative")
    canvas_work.check_tool(agent, token, "fr", None, {}, "Corrige", base=lambda: base).run({})
    base = repo.ref()
    repo.commit({"index.html": (PAGE + "\n\n").encode()}, "Deuxième tentative")
    again = canvas_work.check_tool(agent, token, "fr", None, {}, "Continue", base=lambda: base)
    assert "not replayed" in again.run({"checks": CHECKS[1:]})


def test_focused_run_can_reveal_a_second_failure_without_losing_the_first(store, tmp_path, monkeypatch):
    token, repo = store.new("Liste", {"kind": "bird"})
    repo.commit({"index.html": PAGE.encode()}, "Liste")
    script_checks(monkeypatch, [checked()])
    played = script_accept(monkeypatch, [result(False), result(False, names=(CHECKS[1]["name"],)), result(True, True)])
    st = {}
    tool = canvas_work.check_tool(agent_for(tmp_path, []), token, "fr", None, st, "Vérifie")
    for check in CHECKS:
        tool.run({"checks": [check]})
        assert not st["last_page"]["ok"]
    tool.run({})
    assert played[-1] == acceptance.clean(CHECKS) and st["last_page"]["ok"]


def test_timeout_does_not_clear_a_failure_or_lock_a_new_check(store, tmp_path, monkeypatch):
    token, repo = store.new("Liste", {"kind": "bird"})
    repo.commit({"index.html": PAGE.encode()}, "Liste")
    canvas_work._keep_checks(token, acceptance.clean(CHECKS))
    script_checks(monkeypatch, [checked()])
    first, second = result(False, True).outcomes
    # This retry is safe only when the runner explicitly confirms it never started the action.
    timeout = acceptance.Result("ran", outcomes=(dataclasses.replace(first, ran=False, timed=True, not_started=True), second))
    button = result(True, names=(CHECKS[1]["name"],))
    played = script_accept(monkeypatch, [result(False, True), timeout, button, result(True, True), timeout, button])
    st = {}
    tool = canvas_work.check_tool(agent_for(tmp_path, []), token, "fr", None, st, "Vérifie")
    tool.run({})  # inherited from the project
    tool.run({})
    narrowed = {"checks": [CHECKS[1]]}
    assert "not replayed" in tool.run(narrowed)
    assert not st["last_page"]["ok"]
    tool.run({})
    assert played[3] == played[0] and st["last_page"]["ok"]
    # A timeout by itself is not a new defect.
    tool.run({})
    assert "not replayed" not in tool.run(narrowed)
    assert st["last_page"]["ok"]


@pytest.mark.parametrize("reason", ["timeout", "no_results", "partial"])
def test_ambiguous_game_actions_are_not_repeated_or_mistaken_for_a_repair(
    store, tmp_path, monkeypatch, reason,
):
    from birds.canvas.work import Loop, WorkPolicy

    token, repo = store.new("Jeu", {"kind": "bird"})
    repo.commit({"index.html": b"<canvas></canvas>"}, "Jeu")
    bite = {"name": "Espace mord", "steps": [{"do": "press", "key": "Space"}], "expect": {"text": "Score 0"}}
    left = {"name": "Tourner", "steps": [{"do": "press", "key": "ArrowLeft"}], "expect": {"changed": True}}
    right = {"name": "Avancer", "steps": [{"do": "press", "key": "ArrowRight"}], "expect": {"changed": True}}
    seen = script_checks(monkeypatch, [checked()])
    missing = (acceptance.Result("ran", outcomes=(acceptance.Outcome("Tourner", False, False, timed=True),))
               if reason == "partial" else acceptance.unavailable(reason))
    played = script_accept(monkeypatch, [result(False, names=("Espace mord",)), missing,
                                         result(True, names=("Avancer",)), result(True, names=("Espace mord",))])
    state = {}
    tool = canvas_work.check_tool(agent_for(tmp_path, []), token, "fr", None, state, "Vérifie")
    tool.run({"checks": [bite]})
    report = tool.run({"checks": [left]})
    assert "Do not replay" in report and "Run check_page" not in report and "Espace mord" in report
    page = state["last_page"]
    assert not page["ok"] and page["incomplete"] and not page["problems"]
    assert state["checks_pending"] == [0] and page["accept"]["omitted"] == ["Espace mord"]
    loop = Loop(None, {"check_page": tool}, WorkPolicy(), project=state, head=repo.ref, extra={"page": True})
    assert loop._gate({"gates": 0}, "") is None
    # A new segment, a renamed check and a different assertion cannot bypass the earlier timeout.
    resumed = canvas_work.check_tool(agent_for(tmp_path, []), token, "fr", None, state, "Vérifie")
    retry = dict(left, name="Gauche", page="./index.html", expect={"text": "Gauche"})
    assert "Not rerun" in resumed.run({}) and "Not rerun" in resumed.run({"checks": [retry]})
    assert len(played) == len(seen) == 2
    resumed.run({"checks": [retry, right]})
    assert played[2] == acceptance.clean([right])
    assert state["last_page"]["card"]["scenarios"]["pending"] == 1
    assert not state["last_page"]["ok"] and state["checks_pending"] == [0]
    repo.commit({"index.html": b"<canvas id='game'></canvas>"}, "Corrige le jeu")
    resumed.run({})
    assert played[3] == acceptance.clean([bite]) and state["last_page"]["ok"]


@pytest.mark.usefixtures("fake_runner")
@pytest.mark.parametrize("batch", [False, True])
def test_adjacent_identical_success_checks_reuse_one_browser_run_then_revalidate_after_edit(
    store, tmp_path, monkeypatch, batch,
):
    seen = script_checks(monkeypatch, [checked()])
    played = script_accept(monkeypatch, [result(True, True)])
    check = call("check_page", checks=CHECKS)
    repeat = [check + "\n" + check] if batch else [check, check]
    edit = call("project_edit", path="index.html", message="Renomme la liste",
                edits=[{"old": "<h1>Tâches</h1>", "new": "<h1>Courses</h1>"}])
    run = new(agent_for(tmp_path, [WRITE, *repeat, edit, say("Fait."), say("Vérifié.")]))
    steps = [s for s in run.steps if s.tool == "check_page"]
    assert len(steps) == 3 and steps[1].info["reused"] and "pagecheck" not in steps[1].info
    assert steps[-1].info["gate"] and steps[-1].info["pagecheck"]["status"] == "verified"
    assert len(seen) == 2 and played == [acceptance.clean(CHECKS)] * 2
    assert "Courses" not in seen[0]["code"]["text"] and "Courses" in seen[1]["code"]["text"]
    assert run.canvas["project"]["head"] == store.open(run.canvas["project"]["id"]).ref()
    assert "2/2 passent" in run.answer


@pytest.mark.usefixtures("fake_runner")
@pytest.mark.parametrize("change", ["scenario", "expectation", "tool", "request", "implicit", "failure", "incomplete"])
def test_adjacent_checks_are_independent_when_requested_or_not_proven(store, tmp_path, monkeypatch, change):
    first = dataclasses.replace(checked(), timed_out=True) if change == "incomplete" else checked()
    seen = script_checks(monkeypatch, [first, checked()])
    played = script_accept(monkeypatch, [result(change != "failure", True), result(True, True)])
    check = call("check_page", checks=CHECKS)
    other = check
    if change == "scenario":
        other = call("check_page", checks=[{**CHECKS[0], "page": "liste.html"}, CHECKS[1]])
    elif change == "expectation":
        other = call("check_page", checks=[{**CHECKS[0], "expect": {"changed": True}}, CHECKS[1]])
    elif change == "implicit":
        other = call("check_page")  # replay the suite from the saved project
    between = [call("project_read", path="index.html")] if change == "tool" else []
    words = "Crée la liste et vérifie-la deux fois." if change == "request" else "Crée la liste."
    run = new(agent_for(tmp_path, [WRITE, check, *between, other, say("Terminé.")]), words=words)
    assert len(seen) == len(played) == 2
    assert not any(s.info.get("reused") for s in run.steps if s.tool == "check_page")


@pytest.mark.usefixtures("fake_runner")
def test_person_can_ask_for_another_run_after_a_successful_check(store, tmp_path, monkeypatch):
    from birds.canvas import work

    ctx = Ctx()
    seen = script_checks(monkeypatch, [checked()])
    played = []

    def steer(cfg, doc, frame, checks, **kwargs):
        played.append(checks)
        if len(played) == 1:
            key = next(e["run"] for e in ctx.events if e["type"] == "work_steer_open")
            assert work.STEER.deliver(key, {"id": "test", "text": "Refais la même vérification."})
        return result(True, True)

    monkeypatch.setattr(acceptance, "run", steer)
    check = call("check_page", checks=CHECKS)
    run = new(agent_for(tmp_path, [WRITE, check, check, say("Terminé.")]), ctx)
    assert len(played) == len(seen) == 2 and played[0] == played[1]
    assert any("Refais la même" in m["content"] for m in run.messages if m["role"] == "user")


@pytest.mark.parametrize("change", ["session", "runner", "vision", "frame", "widths", "branch", "head", "bundle"])
def test_verified_check_is_local_to_the_browser_and_exact_project(store, tmp_path, monkeypatch, change):
    token, repo = store.new("Liste", {"kind": "bird"})
    repo.commit({"index.html": PAGE.encode()}, "Liste")
    seen = script_checks(monkeypatch, [checked()])
    played = script_accept(monkeypatch, [result(True, True)])
    agent = agent_for(tmp_path, [])
    st, ctx = {}, Ctx()
    monkeypatch.setattr(canvas_web, "page_sees", lambda a: False)
    tool = canvas_work.check_tool(agent, token, "fr", ctx, st, "Crée la liste", extra={"new": True}, live={})
    tool.run({"checks": CHECKS})
    assert "Not rerun" in tool.run({"checks": CHECKS}) and len(seen) == 1
    if change == "session":
        agent.cfg.cache_salt = "other"
    elif change == "runner":
        agent.cfg.runner_url = "https://other.invalid"
    elif change == "vision":
        monkeypatch.setattr(canvas_web, "page_sees", lambda a: True)
    elif change == "frame":
        monkeypatch.setattr(canvas_web, "FRAME_CSP", "default-src 'none'")
    elif change == "bundle":
        monkeypatch.setattr(pagecheck, "bundler", lambda: {"canvas-code.js": "changed"})
    elif change == "widths":
        monkeypatch.setattr(pagecheck, "SHOT_WIDTHS", (390, 1280))
    elif change == "branch":
        repo.set_ref("branch", repo.ref())
        repo.set_head("branch")
    else:
        repo.commit({"index.html": PAGE.replace("Tâches", "Courses").encode()}, "Titre")
    assert "Not rerun" not in tool.run({"checks": CHECKS})
    assert len(seen) == len(played) == 2 and "verified_page" not in st


@pytest.mark.usefixtures("fake_runner")
def test_an_uncertain_browser_receipt_never_prompts_the_loop_to_replay_the_action(
    store, tmp_path, monkeypatch,
):
    seen = script_checks(monkeypatch, [checked()])
    played = script_accept(monkeypatch, [acceptance.unavailable("timeout")])
    check = call("check_page", checks=CHECKS)
    run = new(agent_for(tmp_path, [WRITE, check, check, call("check_page"), say("Contrôle incomplet.")]))
    reports = [m["content"] for m in run.messages if m["role"] == "tool"]
    assert len(played) == len(seen) == 1 and run.report["work"]["gates"] == 0
    assert "Do not replay" in reports[1] and "Not rerun" in reports[2]
    assert not any("Fix the interaction and replay" in r or "Run check_page" in r for r in reports)


@pytest.mark.usefixtures("fake_runner")
@pytest.mark.parametrize("next_step", ["correct", "answer", "repeat"])
def test_repeated_uninformative_check_has_one_reminder_and_leaves_a_corrected_check_open(store, tmp_path, monkeypatch, next_step):
    seen = script_checks(monkeypatch, [checked()])
    inconclusive = acceptance.parse({"ok": True, "accept": [
        {"name": c["name"], "ran": True, "pass": True, "facts": {"text_at_start": not i}}
        for i, c in enumerate(CHECKS)]}, checks=CHECKS)
    played = script_accept(monkeypatch, [inconclusive, result(True, True)])
    same = call("check_page", checks=CHECKS)
    changed = call("check_page", checks=[{**CHECKS[0], "expect": {"changed": True}}, CHECKS[1]])
    texts = [WRITE, same, same, same]
    if next_step == "correct":
        texts.append(changed)
    if next_step == "repeat":
        texts.append(same)
    run = new(agent_for(tmp_path, [*texts, say("La liste est créée.")]))
    reports = [m["content"] for m in run.messages if m["role"] == "tool"]
    assert sum("proves nothing" in t for t in reports) == 1
    assert "corrected" in reports[2] and "not verified" in reports[3] and len(reports[3]) < 100
    assert len(played) == len(seen) == (2 if next_step == "correct" else 1)
    assert sum(s.tool == "check_page" for s in run.steps) == len(played) + 1
    assert run.report["work"]["reason"] == ("no_progress" if next_step == "repeat" else "answer")
    assert ("2/2" if next_step == "correct" else "1/2") in run.answer
    assert run.report["work"]["gates"] == 0


@pytest.mark.usefixtures("fake_runner")
def test_a_page_whose_checks_still_fail_is_said_with_the_failing_scenario_never_called_verified(store, tmp_path, monkeypatch):
    script_checks(monkeypatch, [checked()])
    script_accept(monkeypatch, [result(False, True)])
    texts = [WRITE, call("check_page", checks=CHECKS)] + ["C'est prêt."] * 8
    run = new(agent_for(tmp_path, texts))
    assert "2 vérifications écrites par Bird, jouées dans le navigateur : 1/2 passe ; en échec : « Entrée ajoute la tâche »." in run.answer
    card = next(w for w in run.widgets if w["type"] == "pagecheck")
    assert card["status"] == "issues"
    assert card["scenarios"] == {"passed": 1, "total": 2, "pending": 0}
    assert "Page vérifiée" not in run.answer
    assert "C'est prêt" not in run.answer
    assert run.chips[0]["label"] == "Corrige les problèmes restants"
    # the end gate sent the failure back (bounded: the turn ended all the same)
    notes = [m["content"] for m in run.messages if m["role"] == "user"]
    assert any("acceptance check « Entrée ajoute la tâche » failed" in n for n in notes)
    assert run.stop_reason == "answer"


@pytest.mark.parametrize("sees", [False, True])
def test_identical_uninformative_check_keeps_its_report_until_a_new_check_commit_or_turn(store, tmp_path, monkeypatch, sees):
    token, repo = store.new("Liste", {"kind": "bird"})
    repo.commit({"index.html": PAGE.encode()}, "Liste")
    looks = []

    def look(*args, **kwargs):
        looks.append(True)
        return pagecheck.Look(looked=True)

    monkeypatch.setattr(canvas_web, "page_sees", lambda agent: sees)
    monkeypatch.setattr(pagecheck, "look", look)
    shots = (pagecheck.Shot(360, "light", "x"),) if sees else ()
    seen = script_checks(monkeypatch, [dataclasses.replace(checked(), shots=shots)])
    inconclusive = acceptance.parse({"ok": True, "accept": [
        {"name": c["name"], "ran": True, "pass": True, "facts": {"text_at_start": not i}}
        for i, c in enumerate(CHECKS)]}, checks=CHECKS)
    played = script_accept(monkeypatch, [inconclusive] * 3 + [result(False, True), result(True, True)])
    st = {}
    tool = canvas_work.check_tool(agent_for(tmp_path, []), token, "fr", Ctx(), st, "Crée une liste")
    first = tool.run({"checks": CHECKS})
    report = st["last_page"]
    assert "proves nothing" in first and not report["ok"]
    assert tool.run({"checks": CHECKS}).endswith(first) and tool.after() == {"reused": True}
    assert "not run again" in tool.run({})
    assert st["last_page"] is report and len(seen) == len(played) == 1
    assert len(looks) == int(sees)
    repo.commit({"index.html": PAGE.replace("Tâches", "Mes tâches").encode()}, "Titre")
    tool.run({})
    assert len(seen) == len(played) == 2
    tool = canvas_work.check_tool(agent_for(tmp_path, []), token, "fr", Ctx(), st, "Revérifie")
    tool.run({})
    assert len(seen) == len(played) == 3
    corrected = [{**CHECKS[0], "expect": {"changed": True}}, CHECKS[1]]
    assert "1/2 passed" in tool.run({"checks": corrected})
    assert "2/2 passed" in tool.run({})  # a genuine failure is always retried
    assert len(seen) == len(played) == 5 and st["last_page"]["ok"]
    assert len(looks) == (5 if sees else 0)


def test_acceptance_overlaps_only_the_visual_review_and_both_failures_reach_the_model(store, tmp_path, monkeypatch):
    import threading

    token, repo = store.new("Liste", {"kind": "bird"})
    repo.commit({"index.html": PAGE.encode()}, "Liste")
    seen = script_checks(monkeypatch, [dataclasses.replace(checked(), shots=(pagecheck.Shot(360, "light", "x"),))])
    monkeypatch.setattr(canvas_web, "page_sees", lambda agent: True)
    together = threading.Barrier(2, timeout=3)
    calls = []

    def look(*args, source, **kwargs):
        assert seen == [source]
        calls.append("look")
        together.wait()
        return pagecheck.Look(looked=True, defects=["overlapping labels"])

    def play(cfg, doc, frame, checks, **kwargs):
        assert seen == [doc]
        calls.append("play")
        together.wait()
        return result(False, True)

    monkeypatch.setattr(pagecheck, "look", look)
    monkeypatch.setattr(acceptance, "run", play)
    st = {}
    tool = canvas_work.check_tool(agent_for(tmp_path, []), token, "fr", Ctx(), st, "Crée une liste")
    report = tool.run({"checks": CHECKS})
    info = tool.after()
    assert sorted(calls) == ["look", "play"] and info["looked"]
    assert info["pagecheck"]["status"] == st["last_page"]["card"]["status"] == "issues"
    assert "overlapping labels" in report and "1/2 passed" in report
    assert not st["last_page"]["ok"] and not st["last_page"]["browser_ok"]


@pytest.mark.usefixtures("fake_runner")
@pytest.mark.parametrize("pending", [False, True])
def test_previews_do_not_upgrade_a_failed_or_incomplete_flow(store, tmp_path, monkeypatch, pending):
    script_checks(monkeypatch, [dataclasses.replace(checked(), shots=(pagecheck.Shot(360, "light", "x"),))])
    monkeypatch.setattr(canvas_web, "page_sees", lambda agent: True)
    monkeypatch.setattr(pagecheck, "look", lambda *a, **k: pagecheck.Look(looked=True))
    monkeypatch.setattr(pagecheck, "_preview_jpeg", lambda *a: "preview")
    outcome = result(True, False)
    if pending:
        first, second = outcome.outcomes
        outcome = dataclasses.replace(outcome, outcomes=(first, dataclasses.replace(second, ran=False, timed=True)))
    script_accept(monkeypatch, [outcome])
    run = new(agent_for(tmp_path, [WRITE, call("check_page", checks=CHECKS)] + ["C’est prêt."] * 8))
    card = next(w for w in run.widgets if w["type"] == "pagecheck")
    assert card["previews"][0]["jpeg"] == "preview"
    assert card["status"] == "issues"
    assert card["scenarios"] == {"passed": 1, "total": 2, "pending": int(pending)}
    assert "Page vérifiée" not in run.answer
    assert "C’est prêt" not in run.answer


@pytest.mark.usefixtures("fake_runner")
def test_the_harness_checks_the_page_itself_and_asks_for_the_checks_the_model_did_not_state(store, tmp_path, monkeypatch):
    seen = script_checks(monkeypatch, [checked()])
    played = script_accept(monkeypatch, [result(True, True)])
    texts = [WRITE, "C'est prêt.", call("check_page", checks=CHECKS), "Vérifié avec deux scénarios."]
    run = new(agent_for(tmp_path, texts))
    gate = [s for s in run.steps if s.tool == "check_page"]
    assert gate[0].info.get("gate") and len(seen) == 2 and len(played) == 1
    assert any(canvas_work.NO_CHECKS in m["content"] for m in run.messages if m["role"] in ("user", "tool"))
    assert "2 vérifications écrites par Bird, jouées dans le navigateur : 2/2 passent." in run.answer


@pytest.mark.usefixtures("fake_runner")
def test_a_runner_that_plays_no_scenario_is_said_and_never_owed(store, tmp_path, monkeypatch):
    monkeypatch.setattr(acceptance, "offered", lambda cfg, client=None: (False, "runner_old"))
    script_checks(monkeypatch, [checked()])
    run = new(agent_for(tmp_path, [WRITE, "C'est prêt."]))
    assert "Aucune vérification d'usage jouée dans le navigateur." in run.answer
    assert not any(canvas_work.NO_CHECKS in str(m["content"]) for m in run.messages)
    # the scripted model's closing words never came (reasoning only): the answer opens on the harness's own lead
    assert run.answer.startswith(canvas_work.NO_WORDS["fr"] + "\n\n- Projet créé")


def _game_build():
    html = ('<!doctype html><link rel="stylesheet" href="style.css"><canvas></canvas>'
            '<script src="game.js"></script>\n')
    return [
        call("project_write", path="index.html", content=html, message="Écran du jeu"),
        call("project_write", path="style.css", content="canvas{width:100%}\n", message="Plateau"),
        call("project_write", path="game.js", content="const speed = 0;\nstartGame();\n", message="Démarrage"),
        *[call("project_edit", path="game.js", edits=[{"old": f"speed = {i}", "new": f"speed = {i+1}"}],
               message=f"Vitesse {i+1}") for i in range(6)],
        call("project_edit", path="game.js", edits=[{"old": "startGame();", "new": "document.title = 'Jeu';"}],
             message="Corrige le démarrage"),
    ]


@pytest.mark.usefixtures("fake_runner")
def test_ten_commits_without_a_text_answer_still_test_the_saved_game_and_its_last_repair(
    store, tmp_path, monkeypatch,
):
    from birds.canvas.work import WorkPolicy

    policy = WorkPolicy(max_steps=10, extend_steps=0, writes=10, tool_calls=12)
    monkeypatch.setattr(WorkPolicy, "for_cfg", lambda *a, **kw: policy)
    monkeypatch.setattr(acceptance, "offered", lambda *a, **kw: (False, "runner_old"))
    issue = "ReferenceError: startGame is not defined"
    seen = script_checks(monkeypatch, [checked([pagecheck.PageError(text=issue, file="game.js", line=2)]), checked()])
    agent = agent_for(tmp_path, _game_build() + [say("Fin du tour.")])
    run = new(agent, words="Crée un jeu de course")
    checks = [s for s in run.steps if s.tool == "check_page"]
    assert len(seen) == len(checks) == 2 and all(s.info.get("reserve") for s in checks)
    assert any(issue in str(prompt) for prompt in agent.llm.prompts[3:9])
    assert "startGame();" in next(f["text"] for f in seen[0]["code"]["files"] if f["name"] == "game.js")
    assert seen[-1]["code"]["files"] == run.canvas["doc"]["code"]["files"]
    assert "startGame();" not in str(seen[-1]["code"]["files"])
    assert run.report["work"]["steps"] == 10 and policy.calls == 12 and policy.wrote == 10
    assert len(store.open(run.canvas["project"]["id"]).log()) == 10


@pytest.mark.usefixtures("fake_runner")
@pytest.mark.parametrize(("limits", "count"), [
    ({"tool_calls": 4}, 1), ({"tool_calls": 3}, 0), ({"session_s": 30}, 0), ({"end_gates": 0}, 0),
])
def test_only_a_complete_page_with_time_permission_and_a_real_tool_slot_is_checked(
    store, tmp_path, monkeypatch, limits, count,
):
    from birds.canvas.work import WorkPolicy

    policy = WorkPolicy(max_steps=3, extend_steps=0, **limits)
    monkeypatch.setattr(WorkPolicy, "for_cfg", lambda *a, **kw: policy)
    seen = script_checks(monkeypatch, [checked()])
    run = new(agent_for(tmp_path, _game_build()[:3] + [say("Fin du tour.")]), words="Crée un jeu")
    assert len(seen) == count and policy.calls == 3 + count
    assert run.report["work"]["steps"] == 3
    if seen:
        assert {f["name"] for f in seen[0]["code"]["files"]} == {"index.html", "style.css", "game.js"}


@pytest.mark.usefixtures("fake_runner")
def test_stopping_at_the_last_write_cancels_the_reserved_check_and_the_model_summary(
    store, tmp_path, monkeypatch,
):
    import threading

    from birds.canvas.work import WorkPolicy

    policy = WorkPolicy(max_steps=3, extend_steps=0)
    monkeypatch.setattr(WorkPolicy, "for_cfg", lambda *a, **kw: policy)
    seen = script_checks(monkeypatch, [checked()])
    agent = agent_for(tmp_path, _game_build()[:3])
    agent.hooks.cancel = threading.Event()
    agent.hooks.on_step_end = lambda i, step: agent.hooks.cancel.set() if i == 2 else None
    run = new(agent, words="Crée un jeu")
    assert not seen and len(agent.llm.prompts) == 3 and policy.calls == 3
    assert run.report["work"]["reason"] == "stopped"


@pytest.mark.usefixtures("fake_runner")
def test_the_reserve_does_not_spend_more_than_the_turn_output_allowance(store, tmp_path, monkeypatch):
    from birds.canvas.work import WorkPolicy

    policy = WorkPolicy(out_tokens=80)
    monkeypatch.setattr(WorkPolicy, "for_cfg", lambda *a, **kw: policy)
    seen = script_checks(monkeypatch, [checked()])
    agent = agent_for(tmp_path, _game_build())
    generate = agent.llm.generate
    allowances = []

    def observe(prompt, max_tokens, *args, **kw):
        allowances.append(max_tokens)
        return generate(prompt, max_tokens, *args, **kw)  # 20 completion tokens per generation

    monkeypatch.setattr(agent.llm, "generate", observe)
    run = new(agent, words="Crée un jeu")
    assert allowances == [80, 60, 40, 20]
    assert len(seen) == 1 and run.report["work"]["tokens_out"] == 80
    assert run.report["work"]["reason"] == "budget"


# ------------------------------------------------------------------ a code turn with no file


@pytest.mark.usefixtures("fake_runner")
def test_a_description_instead_of_a_file_is_reasked_before_any_browser_check(store, tmp_path, monkeypatch):
    script_checks(monkeypatch, [checked()])
    script_accept(monkeypatch, [result(True, True)])
    texts = [say("Voici un minuteur avec un grand cadran et trois boutons."), WRITE, call("check_page", checks=CHECKS),
             say("Le minuteur est dans index.html.")]  # fmt: skip
    run = new(agent_for(tmp_path, texts))
    # No automatic check_page on a project with no head. The file contract comes from the harness once.
    asked = [m for m in run.messages if m["role"] == "user" and canvas_work.FILE_CONTRACT["new"]["fr"] in m["content"]]
    assert len(asked) == 1
    assert [step.tool for step in run.steps] == ["project_write", "check_page"]
    assert run.canvas and run.canvas["version"] == 1 and "Projet créé : 1 fichier" in run.answer
    assert run.answer.startswith("Le minuteur est dans index.html.") and "cadran" not in run.answer


def test_without_a_runner_the_turn_that_wrote_nothing_is_asked_once_more_with_the_file_contract(store, tmp_path):
    import dataclasses

    agent = agent_for(tmp_path, [say("Voici un minuteur avec un grand cadran."), WRITE, say("Le minuteur est écrit.")])
    agent.cfg = dataclasses.replace(agent.cfg, runner_url="", runner_token="")
    run = new(agent)
    assert any(canvas_work.FILE_CONTRACT["new"]["fr"] in m["content"] for m in run.messages if m["role"] == "user")
    assert run.canvas and "Projet créé : 1 fichier" in run.answer and "cadran" not in run.answer
    # nothing could be checked: said, never implied
    assert "Non vérifié dans le navigateur (Bird Runner n'est pas configuré)." in run.answer


@pytest.mark.parametrize("lang", ["fr", "en"])
@pytest.mark.usefixtures("fake_runner")
def test_still_no_file_with_too_little_time_for_the_independent_writer_gives_a_retry(store, tmp_path, lang):
    ctx = Ctx()
    ctx.deadline = time.monotonic() + 240
    words = "Crée un minuteur pomodoro" if lang == "fr" else "Build me a pomodoro timer"
    agent = agent_for(tmp_path, [say("Voici un minuteur avec un grand cadran.")] * 6)
    generate = agent.llm.generate

    def slow(*args, **kw):
        response = generate(*args, **kw)
        if len(agent.llm.prompts) == 2:  # the second generation consumed most of the remaining budget
            ctx.deadline = time.monotonic() + 44
        return response

    agent.llm.generate = slow
    run = new(agent, ctx, words=words, lang=lang)
    assert run.answer == canvas_work.NO_FILE[lang] and getattr(run, "canvas", None) is None and run.harness_answer is True
    assert run.chips == [canvas_web.retry_chip(words, lang)]
    assert not [e for e in ctx.events if e["type"] == "canvas" and e.get("phase") == "final"]
    assert not [e for e in ctx.events if e["type"] == "project"]
    assert not list(store.root.iterdir())
    asked = [m for m in run.messages if m["role"] == "user" and canvas_work.FILE_CONTRACT["new"][lang] in m["content"]]
    assert len(asked) == 1  # once, never a loop of re-asks


@pytest.mark.usefixtures("fake_runner")
def test_explicit_check_of_an_empty_project_returns_the_file_contract(store, tmp_path, monkeypatch):
    script_checks(monkeypatch, [checked()])
    script_accept(monkeypatch, [result(True, True)])
    texts = [call("check_page", checks=CHECKS), WRITE, call("check_page", checks=CHECKS), say("Minuteur créé.")]
    run = new(agent_for(tmp_path, texts))
    tool = [m["content"] for m in run.messages if m["role"] == "tool"]
    assert "the project is empty: no file was written" in tool[0] and "not its description" in tool[0]
    assert run.canvas and run.canvas["version"] == 1


@pytest.mark.parametrize("change", ["commit", "branch", "rename"])
def test_project_changed_before_cleanup_is_never_deleted_or_replayed(store, tmp_path, monkeypatch, change):
    discard = store.discard_empty
    kept = []

    def race(token, original):
        kept.append(token)
        with store.lock(token):
            repo = store.open(token)
            if change == "rename":
                store.write_meta(token, {**original, "name": "Mon projet"})
            else:
                if change == "branch":
                    repo.set_head("work")
                repo.commit({"test.txt": b"mon travail"}, "Ajout")
                if change == "branch":
                    repo.set_head("main")
        return discard(token, original)

    monkeypatch.setattr(store, "discard_empty", race)
    ctx = Ctx()
    run = new(agent_for(tmp_path, [say("Voici le minuteur.")] * 6), ctx)
    assert run.answer == canvas_work.NO_FILE["fr"]
    assert not [e for e in ctx.events if e["type"] == "project"]
    (token,) = kept
    if change == "rename":
        assert store.meta(token)["name"] == "Mon projet"
    else:
        assert store.open(token).ref("work" if change == "branch" else "main")


@pytest.mark.parametrize("failure", ["", "save", "unavailable"])
def test_no_file_after_atelier_start_never_replays_the_turn(store, tmp_path, monkeypatch, failure):
    from birds.harness.agent import Run
    from birds.workshop import engine

    calls = []

    def execute(**kw):
        calls.append(kw["token"])
        run = Run(lang="fr", stop_reason="answer", answer=engine.failure(failure) if failure else "Terminé.")
        if failure:
            run.report["engine_failure"] = failure
        return run, []

    def unexpected(*a, **kw):
        pytest.fail("the conventional loop was launched after Atelier")

    monkeypatch.setattr(canvas_work, "_start", unexpected)
    req, ctx = Req(), Ctx()
    req.atelier_turn, req.runner_ask = execute, False
    run = canvas_work.run_new(agent_for(tmp_path, []), plan(), req, ctx, user_sent="Minuteur", words="Minuteur",
                              system=None, history=[], lang="fr")
    assert len(calls) == 1 and run is not None
    assert run.answer == (engine.failure(failure) if failure else "Aucun fichier n’a été enregistré dans le projet.")
    assert run.chips == [canvas_web.retry_chip("Minuteur", "fr")]
    assert not [e for e in ctx.events if e["type"] in ("canvas", "project")]


# ------------------------------------------------------------------ one user turn, one version


@pytest.mark.usefixtures("fake_runner")
def test_one_turn_is_one_version_whatever_the_number_of_commits(store, tmp_path, monkeypatch):
    script_checks(monkeypatch, [checked()])
    script_accept(monkeypatch, [result(True, True)])
    texts = [WRITE, call("project_write", path="style.css", content="body{margin:0}\n", message="Styles"),
             call("project_edit", path="index.html", message="Titre", edits=[{"old": "<h1>Tâches</h1>", "new": "<h1>Mes tâches</h1>"}]),
             call("check_page", checks=CHECKS), "Fini."]  # fmt: skip
    ctx = Ctx()
    run = new(agent_for(tmp_path, texts), ctx)
    kinds = [(e["type"], e.get("phase")) for e in ctx.events if e["type"] in ("canvas", "project")]
    # drafts while it is built (no version client-side), ONE final, then one « project » event for the Projet tab
    assert kinds[-2:] == [("canvas", "final"), ("project", None)]
    assert all(k == ("canvas", "stream") for k in kinds[:-2]) and len(kinds) >= 4
    assert run.canvas["version"] == 1 and "(3 étapes dans l'historique du projet)" in run.answer


@pytest.mark.usefixtures("fake_runner")
def test_where_projects_are_not_kept_the_loop_still_builds_and_the_canvas_is_bound_to_none(store, tmp_path, monkeypatch):
    monkeypatch.setattr(canvas_work, "bound", lambda store=None: False)
    script_checks(monkeypatch, [checked()])
    script_accept(monkeypatch, [result(True, True)])
    ctx = Ctx()
    run = new(agent_for(tmp_path, [WRITE, call("check_page", checks=CHECKS), "Fini."]), ctx)
    final = [e for e in ctx.events if e["type"] == "canvas"][-1]
    assert final["phase"] == "final" and not final.get("project") and "project" not in run.canvas
    assert not [e for e in ctx.events if e["type"] == "project"]
    assert "2 vérifications écrites par Bird, jouées dans le navigateur : 2/2 passent." in run.answer


# ------------------------------------------------------------------ an edit of a page that has no project


def edit_plan(files=None, version=2):
    base = {"kind": "code", "title": "Tâches", "code": codefiles.make_code(
        files or [{"name": "index.html", "lang": "html", "text": PAGE}])}  # fmt: skip
    return turn.Plan(mode="patch", kind="code", aid="a0123456789ab", base=base, version=version)


@pytest.mark.usefixtures("fake_runner")
def test_an_edit_of_a_page_with_no_project_works_in_one_seeded_from_the_canvas(store, tmp_path, monkeypatch):
    script_checks(monkeypatch, [checked()])
    played = script_accept(monkeypatch, [result(True, True)])
    texts = [call("project_edit", path="index.html", message="Mode sombre",
                  edits=[{"old": "<h1>Tâches</h1>", "new": "<h1>Tâches</h1><button id=\"dark\">Mode sombre</button>"}]),
             call("check_page", checks=CHECKS), "Le mode sombre est ajouté."]  # fmt: skip
    agent, req, ctx, p = agent_for(tmp_path, texts), Req(), Ctx(), edit_plan()
    req.canvas = {}
    assert canvas_work.wanted(agent, p, req)
    run = canvas_work.run_work(agent, p, req, ctx, user_sent="ajoute un mode sombre", words="ajoute un mode sombre",
                               system="Tu es Bird.", history=[], lang="fr")  # fmt: skip
    final = [e for e in ctx.events if e["type"] == "canvas"][-1]
    assert final["phase"] == "final" and run.canvas["version"] == 3 and len(played) == 1
    token = final["project"]["id"]  # bound from now on: the next turn opens it
    assert store.meta(token)["source"] == {"kind": "canvas", "seeded": True} and store.meta(token)["owner"] == "user:42"
    assert len(store.open(token).log()) == 2 and "Mode sombre" in run.canvas["doc"]["code"]["files"][0]["text"]
    assert "Fichiers modifiés" in run.answer and "Page vérifiée dans un navigateur" in run.answer


@pytest.mark.usefixtures("fake_runner")
def test_an_edit_that_changes_nothing_is_asked_once_then_the_models_reason_stands(store, tmp_path, monkeypatch):
    script_checks(monkeypatch, [checked()])
    agent, req, ctx = agent_for(tmp_path, [say("La page a déjà un mode sombre.")] * 8), Req(), Ctx()
    req.canvas = {}
    run = canvas_work.run_work(agent, edit_plan(), req, ctx, user_sent="ajoute un mode sombre",
                               words="ajoute un mode sombre", system=None, history=[], lang="fr")  # fmt: skip
    asked = [m for m in run.messages if m["role"] == "user" and canvas_work.FILE_CONTRACT["edit"]["fr"] in m["content"]]
    assert len(asked) == 1 and run.answer.startswith("La page a déjà un mode sombre.")
    assert "Aucun fichier modifié." in run.answer and not [e for e in ctx.events if e["type"] == "canvas"]
    # and a turn that changed nothing is not asked for acceptance checks: one re-ask, no gate rounds about checks
    assert not any(canvas_work.NO_CHECKS in str(m["content"]) for m in run.messages) and len(agent.llm.prompts) == 3


def test_a_project_that_is_not_a_page_shows_its_source_files(store):
    doc = canvas_work.files_doc({"main.py": "print('bonjour')\n", "README.md": "# x\n"}, "fr")
    assert doc["kind"] == "code" and [f["name"] for f in codefiles.files_of(doc)][0] == "main.py"
    assert canvas_work.files_doc({}, "fr") is None


# ------------------------------------------------------------------ what was verified, and what was not


def test_the_answer_says_what_was_verified_and_what_was_not():
    v = canvas_work.verified_lines
    assert v({}, "h1", "fr") == ["Non vérifié dans le navigateur."]
    assert v({}, "h1", "en", checker=False) == ["Not verified in the browser (Bird Runner is not configured)."]
    assert v({"last_page": {"checked": False, "reason": "runner_down"}}, "h1", "fr") == [
        "Non vérifié dans le navigateur (Bird Runner ne répond pas)."]
    assert v({}, "h1", "fr", page=False) == ["Non vérifié : aucun test ni programme lancé."]
    # a command that exited 0 is a command that ran, not a proof (live s2: a `node -e` string search said « Vérifié »)
    ran = v({"last_run": {"command": "node -e \"1\"\nmore", "ok": True, "head": "h1"}}, "h1", "fr", page=False)
    assert ran == ['Commande lancée : `node -e "1" more`, terminée sans erreur.']
    old = v({"last_run": {"command": "pytest", "ok": False, "exit": 1, "head": "h0"}}, "h1", "en", page=False)
    assert old == ["Last command: `pytest` fails (exit 1) (on an earlier version)."]
    pg = {"checked": True, "ok": False, "browser_ok": True, "head": "h0", "problems": ["x"],
          "accept": {"status": "ran", "passed": 2, "total": 3, "failed": ["Rejouer relance"]}}  # fmt: skip
    got = v({"last_page": pg}, "h1", "en")
    assert got[0].startswith("Page opened in a browser (360 and 1280 px)") and "the final one was not checked again" in got[0]
    assert got[1] == "3 checks written by Bird, played in the browser: 2/3 pass; failing: « Rejouer relance »."
    none = v({"last_page": {**pg, "head": "h1", "browser_ok": False, "accept": {"status": "unavailable"}}}, "h1", "fr")
    assert none == ["Page vérifiée dans un navigateur : 1 problème restant.", "Aucune vérification d'usage jouée dans le navigateur."]


def test_the_chips_never_offer_tests_to_a_project_that_has_none(store):
    token, repo = store.new("Tâches", {"kind": "bird"})
    with store.lock(token):
        repo.commit({"index.html": PAGE.encode()}, "Page")
    labels = [c["label"] for c in canvas_work.chips({}, "fr", repo)]
    assert labels == ["Annule ce tour"] and not canvas_work.has_tests(repo)
    with store.lock(token):
        repo.commit({**repo.files_at(), "tests/app.test.js": b"test('x', () => {})\n"}, "Tests")
    assert canvas_work.has_tests(repo)
    assert [c["label"] for c in canvas_work.chips({}, "en", repo)] == ["Run the tests", "Undo this turn"]
    not_checked = canvas_work.chips({"last_page": {"checked": False, "reason": "runner_down"}}, "fr", repo)
    assert not_checked[0]["label"] == "Vérifie la page"


# ------------------------------------------------------------------ a paused turn where projects are not kept


class Paused:
    def __init__(self):
        self.state = {"lang": "fr", "project": {"base": None, "last_page": {"checked": True}}, "extra": {}}


def test_a_paused_turn_carries_its_files_only_where_the_store_does_not_keep_them(store, tmp_path, monkeypatch):
    token, repo = store.new("Tâches", {"kind": "canvas", "seeded": True})
    with store.lock(token):
        base, _ = repo.commit({"index.html": PAGE.encode()}, "Page du canevas")
        repo.commit({"index.html": PAGE.replace("Tâches", "Mes tâches").encode(), "app.js": b"let n = 1;\n"}, "Suite")
    extra = {"token": token, "base": base, "words": "ajoute un filtre"}
    kept = Paused()
    canvas_work._snapshot(kept, extra)
    assert "snap" not in kept.state["extra"]  # a persistent store: the state stays small, the project is there
    monkeypatch.setattr(canvas_work, "bound", lambda store=None: False)
    run = Paused()
    run.state["extra"] = dict(extra)
    canvas_work._snapshot(run, run.state["extra"])
    snap = run.state["extra"]["snap"]
    assert set(snap["now"]) == {"index.html", "app.js"} and set(snap["before"]) == {"index.html"}
    # another instance: an empty store. The project is made again, the turn's base follows
    other = codegit_web.Store(tmp_path / "other", SECRET)
    monkeypatch.setattr(codegit_web, "STORE", other)
    state = run.state
    new_token = canvas_work._restore(state, state["extra"])
    again = other.open(new_token)
    assert again.files_at()["app.js"] == b"let n = 1;\n" and len(again.log()) == 2
    assert state["project"]["base"] == state["extra"]["base"] and state["project"]["head"] == again.ref()
    assert "last_page" not in state["project"]  # checked on commits that no longer exist
    # too large to travel: no snapshot, and the continuation then says the work was lost
    monkeypatch.setattr(codegit_web, "STORE", store)
    monkeypatch.setattr(canvas_work, "SNAP_CHARS", 10)
    big = Paused()
    big.state["extra"] = dict(extra)
    canvas_work._snapshot(big, big.state["extra"])
    assert "snap" not in big.state["extra"]


@pytest.mark.parametrize("lang", ["fr", "en"])
def test_a_continuation_whose_project_is_gone_says_so_plainly(store, tmp_path, lang):
    state = {"lang": lang, "extra": {"token": "cp_" + "0" * 32, "words": "x"}, "project": {}}
    run = canvas_work.resume_work(agent_for(tmp_path, []), state, None, Ctx())
    assert run.answer == canvas_work.LOST[lang] and run.stop_reason == "answer" and run.harness_answer is True


# ------------------------------------------------------------------ pictures and research do not exclude the loop


def test_the_brief_of_a_plain_page_is_none_and_a_brief_travels_as_json():
    import json

    assert canvas_web.loop_brief(None, plan("page"), Ctx(), "un snake", "fr", "hybrid") is None
    b = canvas_work.Brief(note="Images trouvées", media={"a.jpg": {"src": "x"}}, pics=[["a.jpg", {"title": "t"}]])
    assert json.loads(json.dumps(b.state())) == {"media": {"a.jpg": {"src": "x"}}, "pics": [["a.jpg", {"title": "t"}]],
                                                 "research": None, "grounding": None}  # fmt: skip


def test_the_build_prompt_leaves_the_structure_to_the_model_and_names_no_game():
    for lg in ("fr", "en"):
        text = canvas_work.BUILD[lg].lower()
        assert "index.html" in text and "check_page" in text
        assert not any(w in text for w in ("snake", "tetris", "pomodoro", "casse-briques", "breakout"))


def test_a_memo_the_model_copied_into_its_answer_is_never_shown():
    said = ("La vitesse est ralentie.\n\n[Mémo de ce tour — outils : project_read « index.html » ; check_page]\n\n"
            "Dites-moi si c'est mieux.")  # fmt: skip
    assert canvas_work._no_memo(said) == "La vitesse est ralentie.\n\nDites-moi si c'est mieux."
    assert canvas_work._no_memo("Done.\n\n[Memo of this turn — tools: check_page]") == "Done."
    assert canvas_work._no_memo("Un tableau [1, 2] reste.") == "Un tableau [1, 2] reste."


def test_a_segment_that_pauses_leaves_no_item_in_progress_on_the_page():
    # the page's checklist threw on a paused turn whose list had an item « running », and never sent the continuation
    ctx = Ctx()
    project = {"todos": [{"text": "Écrire index.html", "status": "done"}, {"text": "Vérifier", "status": "in_progress"},
                         {"text": "Corriger", "status": "pending"}]}  # fmt: skip
    canvas_work._rest_plan(ctx, project, "fr")
    assert [(i["label"], i["status"]) for i in ctx.events[-1]["items"]] == [
        ("Écrire index.html", "done"), ("Vérifier", "todo"), ("Corriger", "todo")]
    assert ctx.events[-1]["type"] == "plan" and project["todos"][1]["status"] == "in_progress"  # the list itself is kept
    quiet = Ctx()
    canvas_work._rest_plan(quiet, {"todos": [{"text": "x", "status": "done"}]}, "fr")
    assert quiet.events == []


# ------------------------------------------------------------------ a heavy page: the browser's time is not a defect


class FakeRunner:
    """A runner that has time for one check a call (a three.js page in software WebGL)."""

    def __init__(self, verdicts):
        self.verdicts, self.calls = verdicts, []

    def post(self, url, json=None, **kw):
        self.calls.append([c["name"] for c in json["accept"]])
        rows = [{"name": c["name"], "ran": i == 0, "pass": i == 0 and self.verdicts.get(c["name"], True),
                 "why": "" if i == 0 else "not run: the check's time was spent", "timeout": i > 0, "facts": {}}
                for i, c in enumerate(json["accept"])]  # fmt: skip
        if not self.verdicts.get(json["accept"][0]["name"], True):
            rows[0]["why"] = "nothing visible changed on the page after the steps"

        class R:
            status_code = 200

            @staticmethod
            def json():
                return {"ok": True, "accept": rows, "duration_ms": 15000}

        return R()


def test_checks_the_browser_had_no_time_for_are_played_again_alone_and_never_called_failures(store, tmp_path):
    from types import SimpleNamespace

    cfg = SimpleNamespace(runner_url="http://runner.test", runner_token="t" * 24, conversation_id="c1")
    doc = canvas_work.page_doc({"index.html": PAGE})
    names = ["lancer", "piloter", "pause", "reprise"]
    checks = [{"name": n, "steps": [{"do": "press", "key": "p"}], "expect": {"moving": True}} for n in names]
    fake = FakeRunner({"lancer": True, "piloter": True, "pause": False, "reprise": True})
    res = acceptance.run(cfg, doc, (canvas_web.FRAME_HTML, canvas_web.FRAME_CSP), checks, session="s", client=fake)
    # three calls at most: each plays what the one before had no time for (no call left to look at the page at
    # load: acceptance.AT_LOAD_CHECK is never sent with the model's checks, it would take their time)
    assert fake.calls == [names, names[1:], names[2:]]
    assert [(o.name, o.passed, o.timed) for o in res.outcomes] == [
        ("lancer", True, False), ("piloter", True, False), ("pause", False, False), ("reprise", False, True)]
    assert res.passed == 2 and res.skipped == 1 and not res.ok
    assert res.failures() == ["acceptance check « pause » failed: nothing visible changed on the page after the steps"]
    assert "NOT a defect to fix" in res.lines() and "« reprise »" in res.lines().splitlines()[-1]
    assert res.as_dict() == {"status": "ran", "reason": "", "passed": 2, "total": 3, "failed": ["pause"], "skipped": 1}
    said = canvas_work.verified_lines({"last_page": {"checked": True, "ok": True, "head": "h", "accept": res.as_dict()}}, "h", "fr")
    assert said[1] == ("3 vérifications écrites par Bird, jouées dans le navigateur : 2/3 passent ; en échec : « pause » ; 1 non "
                       "joué (page lourde, temps du navigateur écoulé).")  # fmt: skip
    # all passed and one never played: the played ones decide, the answer still says one was not played
    fine = acceptance.run(cfg, doc, (canvas_web.FRAME_HTML, canvas_web.FRAME_CSP), checks, session="s",
                          client=FakeRunner(dict.fromkeys(names, True)))  # fmt: skip
    assert fine.ok and fine.failures() == [] and fine.skipped == 1


@pytest.mark.parametrize("missing", ["render", "actions", "js"])
def test_no_measurements_do_not_invent_problems_or_mask_javascript_errors(store, tmp_path, monkeypatch, missing):
    from types import SimpleNamespace

    from birds.canvas import work

    token, repo = store.new("Paris", {"kind": "bird"})
    repo.commit({"index.html": PAGE.encode()}, "Page")
    white = "Uncaught ReferenceError: white is not defined"
    c = checked() if missing == "actions" else pagecheck.parse({
        "ok": True, "timed_out": True, "widths": {}, "errors": [{"text": white}] if missing == "js" else [],
    })
    script_checks(monkeypatch, [c])
    script_accept(monkeypatch, [acceptance.unavailable("no_results")])
    project = {}
    tool = canvas_work.check_tool(agent_for(tmp_path, []), token, "fr", None, project, "Teste")
    tool.run({"checks": CHECKS})
    pg = project["last_page"]
    assert not pg["ok"] and pg["card"]["scenarios"]["pending"] == len(CHECKS)
    assert pg["card"]["status"] == "issues"
    last = " ".join(canvas_work.verified_lines(project, repo.ref(), "fr"))
    assert "0/0" not in last and "problème" not in last
    loop = SimpleNamespace(policy=work.WorkPolicy(), tools={"check_page": tool}, lang="fr",
                           extra={"page": True}, project=project, head=repo.ref)
    gate = work.Loop._gate(loop, {"gates": 0}, "")
    if missing == "js":
        assert gate[0] == "note" and white in gate[1] and "measurement" not in gate[1]
        repo.commit({"index.html": (PAGE + " ").encode()}, "Corrige la couleur")
        mem = {"gates": loop.policy.end_gates}
        assert work.Loop._gate(loop, mem, "budget") is None
        assert work.Loop._gate(loop, mem, "") == ("check", "")
        assert work.Loop._gate(loop, mem, "") is None
    else:
        assert gate is None and pg["incomplete"] and not pg["problems"]
        assert canvas_work.chips(project, "fr")[0]["label"] == "Reprendre la vérification"
        assert "Parcours restant" in last


def _game_canvas():
    p = edit_plan([
        {"name": "index.html", "lang": "html",
         "text": '<!doctype html><canvas></canvas><output></output><script type="module" src="script.js"></script>\n'},
        {"name": "script.js", "lang": "js", "text": """import * as THREE from 'three';
const scene = new THREE.Scene();
const camera = new THREE.PerspectiveCamera(60, 2, 0.1, 100);
camera.position.set(6, 3, 0);
camera.lookAt(0, 0, 0);
const renderer = new THREE.WebGLRenderer({canvas: document.querySelector('canvas')});
const player = new THREE.Mesh(new THREE.BoxGeometry(), new THREE.MeshNormalMaterial());
scene.add(player);
const step = 2;
function draw() {
    renderer.render(scene, camera);
    document.querySelector('output').textContent = 'Position ' + player.position.x;
}
addEventListener('keydown', e => {
    if (e.key === 'ArrowLeft') player.position.x -= step;
    if (e.key === 'ArrowRight') player.position.x += step;
    draw();
});
draw();
"""},
    ])
    p.base["title"] = "La poursuite"
    return {"aid": p.aid, "version": p.version, "doc": p.base, "fresh": True, "open": False}


@pytest.mark.usefixtures("fake_runner")
@pytest.mark.parametrize("words", [
    "il faut qu'on vois le personnage de derriere c trop dur de le piloter la",
    "mets la caméra derrière le chat", "j'aimerais voir le personnage de dos",
    "I need to see the player from behind", "the game controls are too sensitive",
    "place la caméra derrière mon joueur", "move the camera behind my character",
])
def test_followup_after_interrupted_game_edits_the_saved_files(store, tmp_path, monkeypatch, words):
    raw = _game_canvas()
    token, repo = store.new("La poursuite", {"kind": "bird"}, owner="user:42")
    source = {f["name"]: f["text"].encode() for f in raw["doc"]["code"]["files"]}
    repo.commit(source, "Jeu")
    raw["project"] = {"id": token, "head": repo.ref()}
    req = Req()
    req.canvas = canvas_web.canvas_in(raw)
    p = canvas_web._plan_for(req, words, "fr")
    assert p and p.mode == "patch" and p.aid == raw["aid"] and p.version == 2
    assert req.canvas["project"]["id"] == token
    if "sensitive" in words:
        old, new, label, step = "const step = 2", "const step = 1", "Commandes adoucies", 1
    else:
        old, new, label, step = "camera.position.set(6, 3, 0)", "camera.position.set(0, 3, 6)", "Vue arrière", 2
    checks = [
        {"name": "Virage à gauche", "steps": [{"do": "press", "key": "ArrowLeft"}],
         "expect": {"text": f"Position {-step}"}},
        {"name": "Virage à droite", "steps": [{"do": "press", "key": "ArrowRight"}],
         "expect": {"text": f"Position {step}"}},
    ]
    seen = script_checks(monkeypatch, [checked()])
    played = script_accept(monkeypatch, [result(True, True, names=[c["name"] for c in checks])])
    edits = [{"old": old, "new": new}]
    agent = agent_for(tmp_path, [call("project_edit", path="script.js", edits=edits, message=label),
                                 call("check_page", checks=checks), say(label)])
    ctx = Ctx()
    run = canvas_work.run_work(agent, p, req, ctx, user_sent=words, words=words,
                               history=[], lang="fr", system="Bird")
    assert run.canvas["version"] == 3 and run.canvas["aid"] == raw["aid"]
    saved = store.open(token)
    assert len(saved.log()) == 2 and saved.files_at(raw["project"]["head"]) == source
    assert {"type": "project", "id": token, "head": saved.ref()} in ctx.events
    expected = {**source, "script.js": source["script.js"].replace(old.encode(), new.encode())}
    assert saved.files_at() == expected
    assert played == [acceptance.clean(checks)]
    for doc in (run.canvas["doc"], seen[-1]):
        assert {f["name"]: f["text"].encode() for f in doc["code"]["files"]} == expected


@pytest.mark.parametrize("words", [
    "comment piloter ce jeu ?", "je veux acheter une caméra", "j'aimerais voir la photo de dos",
    "je veux un nouveau jeu de course en vue arrière", "il faut que je voie le client demain",
    "do not move the camera", "Don't move the camera", "ne déplace pas la caméra", "comment changer de caméra ?",
    "je veux contrôler les factures", "il faut contrôler les comptes", "j'aimerais piloter une équipe",
    "I want to steer the company", "I want to know what's behind the flight delay",
    "je veux changer le point de vue du client",
])
def test_viewpoint_words_do_not_invent_edits_of_a_game(words):
    c = _game_canvas()
    p = turn.plan(words, c, "fr")
    assert not p or p.mode != "patch"
    assert not turn.plan("il faut qu'on voie le personnage de derrière", dict(c, fresh=False), "fr")
    assert not turn.plan("il faut qu'on voie le personnage de derrière", dict(c, doc=edit_plan().base), "fr")


@pytest.mark.usefixtures("fake_runner")
def test_readme_alone_is_not_the_game_and_one_bounded_recovery_writes_the_page(store, tmp_path, monkeypatch):
    seen = script_checks(monkeypatch, [checked()])
    docs = call("project_write", path="README.md", content="# Chasse", message="Décrit le jeu")
    agent = agent_for(tmp_path, [docs, say("J'ai fini."), *_game_build()[:3], say("Voici la page.")])
    run = new(agent, words="Crée un mini jeu en 3D")
    assert run.canvas and seen
    files = store.open(run.canvas["project"]["id"]).files_at()
    assert set(files) == {"README.md", "index.html", "style.css", "game.js"}


@pytest.mark.usefixtures("fake_runner")
def test_a_second_readme_only_answer_does_not_claim_success(store, tmp_path):
    docs = call("project_write", path="README.md", content="# Chasse", message="Documentation")
    run = new(agent_for(tmp_path, [docs, say("Jeu prêt."), say("Jeu prêt.")]), words="Crée un mini jeu en 3D")
    assert "Seule la documentation" in run.answer and "Jeu prêt" not in run.answer
