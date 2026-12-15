"""A new code request is built by the work loop, file by file (birds/web/canvas_work.py « Every new code request »,
``BUILD``): on a model that works in a loop every new code request is (since 11/12/2026: the kit call's ``scope`` no
longer decides, tests/test_code_path.py), the project is opened in the store (or the repository the person
attached), the page is checked in a browser (``check_page``) before the turn ends, the canvas follows the commits
and ends bound to the project, and later turns work in the same repository. The 4B stays exactly as it was. A
scripted model plays the 35B; the runner is this machine's Python (tests/test_work_loop.py)."""

from __future__ import annotations

import dataclasses
import json

import pytest

from birds.canvas import code as codefiles
from birds.canvas import codekit, pagecheck, turn
from birds.canvas import work as workmod
from birds.harness.agent import Agent, Hooks
from birds.harness.config import Config
from birds.harness.models import BIRD_35B_FAST, BIRD_S_4B
from birds.web import canvas_web, canvas_work, codegit_web
from tests.test_work_loop import (  # noqa: F401 - the fixture, used by name
    SECRET,
    RCfg,
    Scripted,
    Tok,
    call,
    fake_runner,
)

INDEX = ('<!doctype html><html lang="fr"><head><meta charset="utf-8"><title>Kanban</title>'
         '<link rel="stylesheet" href="css/style.css"></head><body><h1>Kanban</h1><main id="board"></main>'
         '<script src="js/store.js" defer></script><script src="./js/app.js" defer></script></body></html>\n')  # fmt: skip
STORE_JS = ("window.App = window.App || {};\nApp.add = (cards, text) => [...cards, {text}];\n"
            'if (typeof module !== "undefined") module.exports = App;\n')  # fmt: skip
APP_JS = "document.getElementById('board').textContent = 'Prêt';\n"
CSS = ":root { color-scheme: light dark; }\nbody { margin: 0; font: 16px system-ui; }\n"


@pytest.fixture
def store(tmp_path, monkeypatch):
    from birds.canvas import acceptance

    s = codegit_web.Store(tmp_path / "p", SECRET)
    monkeypatch.setattr(codegit_web, "STORE", s)
    monkeypatch.setattr(codegit_web, "WHO", lambda request: "user:42")
    monkeypatch.delenv("BIRD_WORK_LOOP", raising=False)
    # a runner from before v10 (no acceptance checks: tests/test_code_path.py plays them)
    monkeypatch.setattr(acceptance, "offered", lambda cfg, client=None: (False, "runner_old"))
    return s


class Req:
    def __init__(self, repo=None):
        self.canvas = None
        self.repo = repo
        self.reflexion = None
        self.thinking = False
        self.code_owner = lambda: "user:42"  # server._code_owner: codegit_web.WHO on the HTTP request


class Ctx:
    def __init__(self):
        self.events = []

    def emit(self, ev):
        self.events.append(ev)


def checked(errors=()) -> pagecheck.PageCheck:
    return pagecheck.PageCheck(status="checked", rendered=True, errors=tuple(errors), errors_total=len(errors),
                               overflow={360: 0, 1280: 0}, clicks_tried=2, seconds=2.0)  # fmt: skip


def script_checks(monkeypatch, results):
    seen: list[dict] = []

    def fake(cfg_, doc, frame, **kw):
        assert frame == (canvas_web.FRAME_HTML, canvas_web.FRAME_CSP)
        seen.append(doc)
        return results[min(len(seen), len(results)) - 1]

    monkeypatch.setattr(pagecheck, "check", fake)
    return seen


def agent_for(tmp_path, texts, spec=BIRD_35B_FAST):
    cfg = Config(workspace=tmp_path, audit_file=None, runner_url=RCfg.runner_url, runner_token=RCfg.runner_token,
                 **{**spec.config(), "runner_wall_s": 60})  # fmt: skip
    return Agent(Scripted(texts), Tok(), cfg, confirm=lambda t, a: True, hooks=Hooks())


def plan(scope="project", **kit):
    return turn.Plan(mode="create", kind="code", aid="a0123456789ab",
                     kit={"template": "none", "patterns": [], "apis": [], "images": False, "subject": "",
                          "source": "model", "scope": scope, **kit})  # fmt: skip


def build_texts(check_too=False):
    files = [call("todo_write", todos=[{"text": "Écrire la structure", "status": "in_progress"},
                                       {"text": "Vérifier la page", "status": "pending"}]),
             call("project_write", path="index.html", content=INDEX, message="Ajoute la page du tableau"),
             call("project_write", path="css/style.css", content=CSS, message="Ajoute les styles"),
             call("project_write", path="js/store.js", content=STORE_JS, message="Ajoute la logique des cartes"),
             call("project_write", path="js/app.js", content=APP_JS, message="Démarre l'application"),
             call("project_write", path="README.md", content="# Kanban\n\nTableau de tâches.\n",
                  message="Ajoute le README"),
             call("todo_write", todos=[{"text": "Écrire la structure", "status": "done"},
                                       {"text": "Vérifier la page", "status": "done"}])]  # fmt: skip
    return files + ([call("check_page")] if check_too else []) + ["Le tableau est construit et la page vérifiée."]


# ------------------------------------------------------------------ the model's decision


def test_the_kit_call_asks_page_or_project_only_of_a_model_that_works_in_a_loop():
    assert "scope" not in codekit.schema()["properties"] and "scope" not in codekit.catalogue_text("fr", free=True)
    sch = codekit.schema(project=True)
    assert sch["properties"]["scope"]["enum"] == ["page", "project"] and "scope" in sch["required"]
    for lg in ("fr", "en"):
        text = codekit.catalogue_text(lg, free=True, project=True)
        assert '"scope":"project"' in text and '"scope":"page"' in text and codekit._PROJECT[lg] in text
    assert len(codekit.PROJECT_SCOPES) == len(codekit.EXAMPLES)
    got, why = codekit.check({"template": "none", "scope": "project"})
    assert why == "" and got["scope"] == "project"
    assert "scope" not in codekit.check({"template": "none", "scope": "everything"})[0]
    # the small model's kit has no « scope » key at all (its path stays byte for byte)
    assert "scope" not in codekit.Picked().as_dict() and codekit.Picked(scope="page").as_dict()["scope"] == "page"


class KitLLM:
    def __init__(self, answer):
        self.answer, self.prompts, self.extras = answer, [], []

    def generate(self, prompt, max_tokens, stop=None, **kw):
        self.prompts.append(prompt)
        self.extras.append(kw.get("extra"))
        return {"text": json.dumps(self.answer)}


class KitTok:
    def apply_chat_template(self, msgs, tools=None, add_generation_prompt=True, tokenize=False, **kw):
        return "\n".join(m["content"] for m in msgs)


def test_decide_reads_the_scope_and_a_failed_call_says_none():
    llm = KitLLM({"template": "none", "patterns": [], "apis": [], "images": False, "subject": "", "scope": "project"})
    got = codekit.decide(llm, KitTok(), "fais-moi un kanban", structured="x", free=True, project=True)
    assert got.source == "model" and got.scope == "project" and "scope" in llm.prompts[0]
    got = codekit.decide(None, KitTok(), "fais-moi un kanban", mode="rules", free=True, project=True)
    assert got.scope == ""  # the rules never decide it: the page written at once is the safety net


def test_pick_kit_asks_the_scope_on_the_35b_only(store, tmp_path, monkeypatch):
    asked = []

    def fake(llm, tok, words, **kw):
        asked.append(kw.get("project"))
        return codekit.Picked(source="model", scope="project" if kw.get("project") else "")

    monkeypatch.setattr(codekit, "decide", fake)
    monkeypatch.setattr(codekit, "resolve_mode", lambda *a, **k: ("hybrid", "x"))
    big, small = agent_for(tmp_path, []), agent_for(tmp_path, [], BIRD_S_4B)
    assert canvas_web.pick_kit(big, "un kanban", "fr")["scope"] == "project"
    assert "scope" not in canvas_web.pick_kit(small, "un kanban", "fr")
    assert asked == [True, False]


def test_every_new_code_request_of_a_loop_model_is_built_by_the_loop(store, tmp_path, monkeypatch):
    big, small = agent_for(tmp_path, []), agent_for(tmp_path, [], BIRD_S_4B)
    assert canvas_work.new_wanted(big, plan(), Req())
    assert not canvas_work.new_wanted(small, plan(), Req())
    # since 11/12/2026 the loop builds every new code request of such a model, whatever the kit call said of its
    # size, its pictures or its subject (prepared first by the harness: canvas_web.loop_brief)
    assert canvas_work.new_wanted(big, plan("page"), Req())
    assert canvas_work.new_wanted(big, plan(images=True), Req())
    assert canvas_work.new_wanted(big, plan(subject="Saint-Malo"), Req())
    assert not canvas_work.new_wanted(big, dataclasses.replace(plan(), variants=2), Req())
    assert not canvas_work.new_wanted(big, dataclasses.replace(plan(), mode="patch"), Req())
    monkeypatch.setenv("BIRD_WORK_LOOP", "0")
    assert not canvas_work.new_wanted(big, plan(), Req())
    monkeypatch.setattr(codegit_web, "STORE", None)
    monkeypatch.setenv("BIRD_WORK_LOOP", "1")
    assert not canvas_work.new_wanted(big, plan(), Req())


# ------------------------------------------------------------------ the project's page, read from the repository


def test_the_page_is_the_entry_with_what_it_links_first():
    files = {"README.md": "# x", "tests/app.test.js": "x", "node_modules/a/index.html": "<p>x</p>",
             "about.html": "<h1>À propos</h1>", "index.html": INDEX, "css/style.css": CSS, "js/app.js": APP_JS,
             "js/store.js": STORE_JS, "js/extra.js": "1", "package.json": "{}"}  # fmt: skip
    assert canvas_work.entry_of(files) == "index.html"
    doc = canvas_work.page_doc(files, lang="fr")
    names = [f["name"] for f in codefiles.files_of(doc)]
    assert names[:4] == ["index.html", "css/style.css", "js/store.js", "js/app.js"]  # linked, in order
    assert set(names[4:]) == {"about.html", "js/extra.js"} and doc["title"] == "Kanban"
    assert codefiles.normalize(doc["code"])["entry"] == "index.html"  # the browser may send it back as it is
    many = {"index.html": INDEX, **{f"js/m{i}.js": "1" for i in range(20)}}
    assert len(codefiles.files_of(canvas_work.page_doc(many))) == canvas_work.PAGE_FILES
    # live 10/12/2026: a page of 3 stylesheets and 5 scripts (9 files with index.html) lost js/app.js at 8 files and
    # the preview said « Fichier absent : js/app.js »; every file the entry links comes before any other
    tags = "".join(f'<script src="js/s{i}.js" defer></script>' for i in range(9))
    big = {"index.html": f"<!doctype html><html><head><title>x</title></head><body>{tags}</body></html>",
           **{f"a{i}.html": "<p>x</p>" for i in range(10)}, **{f"js/s{i}.js": "1" for i in range(9)}}  # fmt: skip
    got = [f["name"] for f in codefiles.files_of(canvas_work.page_doc(big))]
    assert got[:10] == ["index.html"] + [f"js/s{i}.js" for i in range(9)] and len(got) == canvas_work.PAGE_FILES
    assert canvas_work.page_doc({"main.py": "print(1)"}) is None


# ------------------------------------------------------------------ the new project, end to end


@pytest.mark.usefixtures("fake_runner")
def test_a_new_project_is_built_file_by_file_checked_and_bound_to_the_canvas(store, tmp_path, monkeypatch):
    seen = script_checks(monkeypatch, [checked()])
    agent = agent_for(tmp_path, build_texts())
    ctx = Ctx()
    run = canvas_work.run_new(agent, plan(), Req(), ctx, user_sent="Fais-moi un kanban", words="Fais-moi un kanban",
                              system="Tu es Bird.", history=[], lang="fr")  # fmt: skip
    assert run.stop_reason == "answer"
    # the project: Bird's, owned by this person, every file a commit, named after its page
    token = run.canvas["project"]["id"]
    meta = store.meta(token)
    assert meta["source"] == {"kind": "bird"} and meta["owner"] == "user:42" and meta["name"] == "Kanban"
    repo = store.open(token)
    assert set(repo.files_at()) == {"index.html", "css/style.css", "js/store.js", "js/app.js", "README.md"}
    assert len(repo.log()) == 5
    # the model was told it builds a real project, from an empty repository
    system = run.messages[0]["content"]
    assert canvas_work.BUILD["fr"] in system and workmod.PROTOCOL["fr"] in system
    first = [m for m in run.messages if m["role"] == "user"][0]["content"]
    assert "Fais-moi un kanban" in first and "neuf et vide" in first
    # the harness checked the page itself before the turn ended (the model never called check_page)
    assert len(seen) == 1 and [f["name"] for f in seen[0]["code"]["files"]][:4] == [
        "index.html", "css/style.css", "js/store.js", "js/app.js"]
    gate = [s for s in run.steps if s.tool == "check_page"]
    assert gate and gate[0].info.get("gate") and gate[0].info.get("pagecheck", {}).get("status") == "verified"
    assert "Page vérifiée dans un navigateur" in run.answer and "Projet créé : " in run.answer and "fichiers" in run.answer
    assert any(w.get("type") == "pagecheck" and w["status"] == "verified" for w in run.widgets)
    # the canvas followed the commits (the page as it was built), then got the first version, bound to the project
    canvas = [e for e in ctx.events if e["type"] == "canvas"]
    assert {e["phase"] for e in canvas[:-1]} == {"stream"} and canvas[-1]["phase"] == "final"
    assert canvas[-1]["project"]["id"] == token and canvas[-1]["project"]["head"] == repo.ref()
    assert canvas[-1]["doc"]["code"]["entry"] == "index.html" and canvas[-1]["base"] is None
    assert run.canvas["version"] == 1 and run.canvas["aid"] == "a0123456789ab"


@pytest.mark.usefixtures("fake_runner")
@pytest.mark.parametrize("runner", [False, True])
def test_linked_files_are_finished_before_a_site_can_be_verified(store, tmp_path, monkeypatch, runner):
    seen = script_checks(monkeypatch, [checked()])
    monkeypatch.setattr(canvas_work, "checks_page", lambda *a, **kw: runner)
    calls = build_texts()
    agent = agent_for(tmp_path, [calls[1], "Le site est prêt.", *calls[2:5], "Terminé."])
    run = canvas_work.run_new(agent, plan(), Req(), Ctx(), user_sent="Un site", words="Un site",
                              system="Tu es Bird.", history=[], lang="fr")
    files = store.open(run.canvas["project"]["id"]).files_at()
    expected = {"index.html", "css/style.css", "js/store.js", "js/app.js"}
    assert set(files) == expected
    assert len(seen) == int(runner)
    if runner:
        assert {file["name"] for file in seen[0]["code"]["files"]} == expected
    assert any("css/style.css" in m["content"] and "js/app.js" in m["content"]
               for m in run.messages if m["role"] == "tool")


@pytest.mark.usefixtures("fake_runner")
@pytest.mark.parametrize("available", [True, False])
def test_browser_instructions_and_checks_follow_the_selected_runner(store, tmp_path, monkeypatch, available):
    seen = []
    monkeypatch.setenv("BIRD_WORK_BG", "0")  # no capability probe against the fictitious URL

    def check(cfg, *args, **kwargs):
        seen.append(cfg.runner_url)
        return checked()

    monkeypatch.setattr(pagecheck, "check", check)
    ctx = Ctx()
    ctx.project_runner = lambda _, cfg, *__: dataclasses.replace(
        cfg, runner_url="https://private.invalid" if available else None,
        runner_token="private" if available else None,
    )
    agent = agent_for(tmp_path, build_texts())
    if available:  # no shared runner, but an independent private VM
        agent.cfg.runner_url = agent.cfg.runner_token = None
    run = canvas_work.run_new(agent, plan(), Req(), ctx, user_sent="Un site", words="Un site",
                              system=None, history=[], lang="fr")
    assert (canvas_work.PAGE_RULE["fr"] in run.messages[0]["content"]) is available
    assert (canvas_work.NO_RUNNER["fr"] in run.messages[0]["content"]) is not available
    assert seen == (["https://private.invalid"] if available else [])


@pytest.mark.parametrize("still_online", [True, False])
def test_only_the_original_account_can_resume_private_commands_across_instances(
    store, tmp_path, monkeypatch, still_online, fake_runner,  # noqa: F811
):
    from birds.harness import guard

    monkeypatch.setattr(canvas_work, "bound", lambda *_: False)
    monkeypatch.setenv("BIRD_WORK_BG", "0")
    ctx, req = Ctx(), Req()
    ctx.secret, ctx.code_owner = SECRET, req.code_owner
    selected = []

    def route(_, cfg, projects, token, state, extra):
        assert projects.owner(token) == "user:42"
        assert "session" not in state and "bg" not in state
        state["workspace_kind"] = "private"
        selected.append(token)
        if len(selected) > 1 and not still_online:
            return dataclasses.replace(cfg, runner_url=None, runner_token=None)
        return cfg

    ctx.project_runner = route
    req.runner_ask = True
    agent = agent_for(tmp_path, [call("project_write", path="test.py", content="assert 42 > 0\n", message="Test"),
                                 call("project_run", command="python test.py"), "Terminé."])
    agent.confirm = lambda *_: guard.PAUSE
    run = canvas_work.run_new(agent, plan(), req, ctx, user_sent="Teste", words="Teste",
                              system=None, history=[], lang="fr")
    assert run.stop_reason == "confirm" and not fake_runner.calls
    run.state["project"].update(session="old-machine", bg={"old-task": {"status": "running"}})
    saved = json.dumps(run.state)
    assert "user:42" not in saved and "account" in run.state["extra"]["snap"]
    # A signed state may have the same model and conversation on a different account.
    ctx.code_owner = lambda: "user:43"
    assert canvas_work.resume_work(agent, json.loads(saved), True, ctx).answer == canvas_work.LOST["fr"]
    other = codegit_web.Store(tmp_path / "other", SECRET)
    monkeypatch.setattr(codegit_web, "STORE", other)
    for who in ("user:43", "anon:visitor", ""):
        ctx.code_owner = lambda who=who: who
        assert canvas_work.resume_work(agent, json.loads(saved), True, ctx).answer == canvas_work.LOST["fr"]
    legacy = json.loads(saved)
    del legacy["extra"]["snap"]["account"]
    ctx.code_owner = req.code_owner
    assert canvas_work.resume_work(agent, legacy, True, ctx).answer == canvas_work.LOST["fr"]
    assert not list(other.root.iterdir()) and len(selected) == 1 and not fake_runner.calls
    done = canvas_work.resume_work(agent, json.loads(saved), True, ctx)
    assert done.stop_reason == "answer" and fake_runner.calls == (["python test.py"] if still_online else [])
    assert (canvas_work.PAGE_RULE["fr"] in done.messages[0]["content"]) is still_online
    assert (canvas_work.NO_RUNNER["fr"] in done.messages[0]["content"]) is not still_online
    assert len(set(selected)) == 2 and other.owner(selected[-1]) == "user:42"


def test_missing_link_does_not_yield_a_false_verified_site_or_an_infinite_retry(store, tmp_path, monkeypatch):
    seen = script_checks(monkeypatch, [checked()])
    agent = agent_for(tmp_path, [build_texts()[1], call("check_page")] + ["</think>Tout fonctionne."] * 6)
    run = canvas_work.run_new(agent, plan(), Req(), Ctx(), user_sent="Un site", words="Un site",
                              system="Tu es Bird.", history=[], lang="fr")
    assert not seen and not any(w.get("type") == "pagecheck" for w in run.widgets)
    assert "css/style.css" in run.answer and "js/app.js" in run.answer
    assert "Tout fonctionne" not in run.answer and "Page vérifiée" not in run.answer
    assert len(agent.llm.prompts) == 4 and run.report["work"]["gates"] == 1


@pytest.mark.usefixtures("fake_runner")
def test_placeholders_cannot_get_a_browser_receipt_before_real_assets_arrive(store, tmp_path, monkeypatch):
    seen = script_checks(monkeypatch, [checked()])
    html = ('<html><head><link rel="stylesheet" href="style.css?1"></head>'
            '<body><main id="board"></main><script src="logic.js"></script></body></html>')
    files = {"index.html": html, "style.css": "/* design */", "logic.js": "// later"}
    texts = [call("project_write", path=name, content=body, message="Crée") for name, body in files.items()]
    texts.append(call("check_page"))
    for name, content in (("logic.js", APP_JS), ("style.css", CSS)):
        texts.append(call("project_edit", path=name, message="Complète", edits=[{"old": files[name], "new": content}]))
    texts.append("Terminé.")  # The gate checks the repaired revision even if the model stops here.
    run = canvas_work.run_new(agent_for(tmp_path, texts), plan(), Req(), Ctx(), user_sent="Un site", words="Un site",
                              system=None, history=[], lang="fr")
    results = [m["content"] for m in run.messages if m["role"] == "tool"]
    assert any("Browser not run" in r and "style.css, logic.js" in r for r in results)
    assert len(seen) == 1
    checked_files = {f["name"]: f["text"].strip() for f in codefiles.files_of(seen[0])}
    assert checked_files["logic.js"] == APP_JS.strip() and checked_files["style.css"] == CSS.strip()
    assert "Page vérifiée dans un navigateur" in run.answer


def test_missing_links_are_static_local_styles_and_scripts_of_the_entry_page_only():
    html = """<link rel="icon" href="icon.css"><link rel="stylesheet" href="../css/app.css?v=1">
        <script src="logic.js?x=1"></script><script src="/other.mjs#main"></script>
        <script src="//cdn.invalid/lib.js"></script><script src="https://example.test/lib.js"></script>
        <!-- <script src="old.js"></script> --><script data-src="deferred.js"></script>
        <template><script src="example.js"></script></template><script src="../../outside.js"></script>"""
    files = {"pages/index.html": html, "pages/logic.js":" ", "css/app.css":CSS}
    assert canvas_work._missing_web(canvas_work.page_doc(files)) == ["pages/logic.js", "other.mjs"]
    files["pages/index.html"] = '<base href="https://example.test/">' + html
    assert not canvas_work._missing_web(canvas_work.page_doc(files))


def test_missing_links_allow_only_classic_three_covered_by_the_preview_and_zip():
    html = """<script src="three.min.js"></script><script defer src="./lib/three.min.js?v=128"></script>
        <script type="text/javascript" src="../vendor/THREE.MIN.JS#build"> </script>
        <script src="/three.min.js" type="application/javascript"></script>
        <link rel="stylesheet" href="style.css"><script src="app.js"></script>
        <script src="three.js"></script><script src="my-three.min.js"></script>
        <script src="three.module.min.js"></script><script src="OrbitControls.js"></script>"""
    files = {"pages/index.html": html}
    assert canvas_work._missing_web(canvas_work.page_doc(files)) == [
        "pages/style.css", "pages/app.js", "pages/three.js", "pages/my-three.min.js",
        "pages/three.module.min.js", "pages/OrbitControls.js",
    ]


@pytest.mark.usefixtures("fake_runner")
def test_missing_classic_three_reaches_the_browser_check_without_a_dummy_file(store, tmp_path, monkeypatch):
    seen = script_checks(monkeypatch, [checked()])
    html = ('<!doctype html><h1>Mesure</h1><script src="lib/three.min.js"></script>'
            '<script>document.querySelector("h1").textContent=new THREE.Vector3(3,4,0).length()</script>')
    agent = agent_for(tmp_path, [call("project_write", path="index.html", content=html, message="Mesure"),
                                 call("check_page"), "La mesure est affichée."])
    run = canvas_work.run_new(agent, plan(), Req(), Ctx(), user_sent="Un site", words="Un site",
                              system="Tu es Bird.", history=[], lang="fr")
    assert len(seen) == 1 and any(w.get("type") == "pagecheck" for w in run.widgets)
    assert [f["name"] for f in codefiles.files_of(seen[0])] == ["index.html"]


@pytest.mark.parametrize("required", [
    '<script type=module src="lib/three.min.js"></script>',
    '<script src="lib/three.min.js" TYPE="MODULE"></script>',
    '<script type="application/json" src="lib/three.min.js"></script>',
    '<script src="lib/three.min.js">fallback()</script>',
    '<link rel="stylesheet" href="lib/three.min.js">',
])
def test_classic_alias_does_not_hide_another_required_reference(required):
    classic = '<script src="./lib/three.min.js?v=1"></script>'
    for html in (classic + required, required + classic):
        files = {"index.html": html}
        assert canvas_work._missing_web(canvas_work.page_doc(files)) == ["lib/three.min.js"]
        files["lib/three.min.js"] = "window.ownBuild = true;"
        doc = canvas_work.page_doc(files)
        assert not canvas_work._missing_web(doc)
        assert codefiles.files_of(doc)[1]["text"] == files["lib/three.min.js"]


@pytest.mark.usefixtures("fake_runner")
def test_a_failing_page_check_goes_back_to_the_model_and_is_checked_again(store, tmp_path, monkeypatch):
    broken = checked([pagecheck.PageError(text="ReferenceError: board is not defined", file="js/app.js", line=1)])
    seen = script_checks(monkeypatch, [broken, checked()])
    texts = build_texts(check_too=True)
    texts.insert(-1, call("project_edit", path="js/app.js", message="Corrige le démarrage",
                          edits=[{"old": "'Prêt'", "new": "'Prêt !'"}]))  # fmt: skip
    texts.append("Corrigé et vérifié.")
    run = canvas_work.run_new(agent_for(tmp_path, texts), plan(), Req(), Ctx(), user_sent="Un kanban",
                              words="Un kanban", system=None, history=[], lang="fr")  # fmt: skip
    results = [m["content"] for m in run.messages if m["role"] == "tool"]
    assert any("js/app.js line 1" in r and "Problems to fix" in r for r in results)
    assert len(seen) == 2  # the model's own check, then the harness's on the fixed version
    assert "Page vérifiée dans un navigateur" in run.answer


@pytest.mark.usefixtures("fake_runner")
def test_the_repository_the_person_attached_is_the_one_bird_builds_in(store, tmp_path, monkeypatch):
    script_checks(monkeypatch, [checked()])
    token, repo = store.new("Mon dépôt", {"kind": "github"}, owner="user:42")
    repo.commit({"README.md": b"# Mon site\n", "package.json": b"{}\n"}, "Import")
    run = canvas_work.run_new(agent_for(tmp_path, build_texts()), plan(), Req({"id": token}), Ctx(),
                              user_sent="Fais le site", words="Fais le site", system=None, history=[], lang="fr")  # fmt: skip
    assert run.canvas["project"]["id"] == token and store.meta(token)["name"] == "Mon dépôt"  # its name is kept
    first = [m for m in run.messages if m["role"] == "user"][0]["content"]
    assert "README.md" in first and "package.json" in first and "neuf et vide" not in first
    assert "index.html" in store.open(token).files_at()
    # another person's repository never reaches the turn (server.py: codegit_web.turn_repo), so a new project then
    other, _ = store.new("Autre", {"kind": "github"}, owner="user:7")
    assert codegit_web.turn_repo({"id": other}, object(), "fr") is None
    tok2, attached = canvas_work._target_repo(Req(None), "Fais le site", "fr")
    assert tok2 != other and not attached and store.meta(tok2)["owner"] == "user:42"
    # outside the web app (no owner to ask) the project is made all the same
    bare = Req(None)
    bare.code_owner = None
    tok3, _ = canvas_work._target_repo(bare, "Fais le site", "fr")
    assert not store.meta(tok3).get("owner")


@pytest.mark.usefixtures("fake_runner")
def test_the_next_turn_works_in_the_same_project_with_its_page_checked(store, tmp_path, monkeypatch):
    seen = script_checks(monkeypatch, [checked()])
    run = canvas_work.run_new(agent_for(tmp_path, build_texts()), plan(), Req(), Ctx(), user_sent="Un kanban",
                              words="Un kanban", system=None, history=[], lang="fr")  # fmt: skip
    proj, doc = run.canvas["project"], run.canvas["doc"]
    req = Req()
    req.canvas = {"project": {"id": proj["id"], "head": proj["head"]}, "doc": doc}
    p = turn.Plan(mode="patch", kind="code", aid=run.canvas["aid"], base=doc, version=1)
    agent = agent_for(tmp_path, [call("project_edit", path="css/style.css", message="Fond plus clair",
                                      edits=[{"old": "margin: 0;", "new": "margin: 0; background: #fafafa;"}]),
                                 "Le fond est plus clair."])  # fmt: skip
    assert canvas_work.wanted(agent, p, req)
    ctx = Ctx()
    run2 = canvas_work.run_work(agent, p, req, ctx, user_sent="Fond plus clair", words="Fond plus clair",
                                system=None, history=[], lang="fr")  # fmt: skip
    assert run2.canvas["version"] == 2 and len(seen) == 2  # the page checked again at the end of this turn too
    assert "background: #fafafa" in store.open(proj["id"]).files_at()["css/style.css"].decode()


def test_the_new_project_brief_and_the_protocol_say_the_same_in_both_languages():
    for key in ("fr", "en"):
        brief = workmod.NEW_PROJECT[key]
        for word in ("todo_write", "project_write", "check_page", "README.md", "css/", "js/", "node --test",
                     "module.exports", "prefers-color-scheme"):
            assert word in brief, (key, word)
    assert "jamais une démo minimale" in workmod.NEW_PROJECT["fr"] and "never a minimal" in workmod.NEW_PROJECT["en"]
    assert "Ne réduis jamais le livrable" in workmod.PROTOCOL["fr"]
    assert "Never shrink the deliverable" in workmod.PROTOCOL["en"]


def test_a_json_file_written_whole_reaches_the_tool_as_its_text():
    """Live 10/12/2026: « bloqué par une erreur répétée sur l'écriture de package.json » — the call's parser decoded
    the file's JSON text, the schema wanted a string, the same call was refused four times."""
    from birds.harness import extras
    from birds.parse import parse_output

    text = call("project_write", path="package.json", message="Ajoute package.json",
                content='{\n  "name": "kanban",\n  "scripts": {"test": "node --test"}\n}')  # fmt: skip
    args = parse_output(text)["tool_calls"][0]["arguments"]
    schema = {"type": "function", "function": {"name": "project_write", "parameters": {
        "type": "object", "required": ["path", "content", "message"], "additionalProperties": False,
        "properties": {"path": {"type": "string"}, "content": {"type": "string"}, "message": {"type": "string"}}}}}  # fmt: skip
    got, err = extras.validate(extras.ExtraTool("project_write", schema, lambda a: "ok"), args)
    assert err is None and json.loads(got["content"]) == {"name": "kanban", "scripts": {"test": "node --test"}}
    # a value that may be an object or a text stays as the model wrote it
    loose = {"type": "object", "properties": {"x": {"type": ["string", "object"]}}}
    assert extras.validate(extras.ExtraTool("t", {"type": "function", "function": {"name": "t", "parameters": loose}},
                                            lambda a: ""), {"x": {"a": 1}})[0] == {"x": {"a": 1}}  # fmt: skip


def test_the_chat_request_carries_who_owns_the_new_project(store, monkeypatch):
    # live 10/12/2026: the turn's ChatRequest has no HTTP client; the owner is asked of the HTTP request, lazily
    from birds.web import server
    from birds.web.backends import ChatRequest

    assert ChatRequest(messages=[]).code_owner is None
    asked = []
    monkeypatch.setattr(codegit_web, "WHO", lambda request: asked.append(request) or "user:9")
    who = server._code_owner("http-request")
    assert asked == [] and who() == "user:9" and asked == ["http-request"]
    monkeypatch.setattr(codegit_web, "WHO", None)
    assert server._code_owner("http-request") is None


def test_a_new_project_names_its_files_counted_never_cut_at_six():
    ch = [{"path": f"js/m{i}.js", "status": "added", "plus": 10} for i in range(12)]
    fr = canvas_work.created_line(ch, 9, True)
    assert fr.startswith("Projet créé : 12 fichiers, 120 lignes (js/m0.js") and "et 2 autres" in fr
    assert "(9 étapes dans l'historique du projet)" in fr
    en = canvas_work.created_line(ch[:1], 1, False)
    assert en == "Project created: 1 file, 10 lines (js/m0.js) (1 step in the project history)"


def test_a_store_that_refuses_a_new_project_gives_none_so_the_page_is_written_at_once(monkeypatch):
    """Review 10/12/2026: the owner's quota or a store outage must not fail the turn (canvas_web falls back)."""
    from birds.canvas.gitrepo import GitError
    from birds.web import canvas_work, codegit_web

    class Full:
        def new(self, *a, **k):
            raise GitError("quota")

        def open(self, token):
            raise GitError("not_found")

    monkeypatch.setattr(codegit_web, "STORE", Full())

    class Req:
        repo = None
        code_owner = staticmethod(lambda: "owner")

    out = canvas_work.run_new(object(), object(), Req(), object(), user_sent="x", words="kanban", system=None,
                              history=[], lang="fr")  # fmt: skip
    assert out is None


@pytest.mark.parametrize("stage, reason", [
    ("create", "quota"), ("create", "no_owner"), ("open", "not_found"), ("meta", "store_error"), ("meta", "unknown"),
])
def test_direct_page_reports_only_a_bounded_storage_reason(monkeypatch, capsys, stage, reason):
    from birds.canvas.gitrepo import GitError

    def failure(*args, **kwargs):
        if reason == "no_owner":
            raise GitError("store_error", "no owner")
        raise GitError("private project title" if reason == "unknown" else reason, "secret endpoint")

    class Store:
        def new(self, *args, **kwargs):
            return "sensitive-token", object()

        def open(self, token):
            return object()

    monkeypatch.setattr(Store, "new" if stage == "create" else stage, failure, raising=False)
    monkeypatch.setattr(codegit_web, "STORE", Store())
    out = canvas_work.run_new(object(), object(), Req(), Ctx(), user_sent="private", words="sensitive", system=None,
                              history=[], lang="fr", brief=lambda: pytest.fail("no lookup before reservation"))
    assert out is None
    assert json.loads(capsys.readouterr().out) == {
        "event": "code_path", "path": "direct", "stage": stage, "reason": reason}


def test_empty_game_uses_independent_canvas_writer(store, tmp_path, monkeypatch):
    script_checks(monkeypatch, [checked()])
    agent = agent_for(tmp_path, ["C'est prêt."] * 8)
    words = "Crée un jeu de fps"
    ctx = Ctx()
    run = canvas_work.run_new(agent, plan(), Req(), ctx, user_sent=words, words=words,
                              system=None, history=[], lang="fr")
    assert run is None  # run_canvas continues with its independent single-page writer
    assert not list(store.root.iterdir())
    assert not [e for e in ctx.events if e["type"] in ("canvas", "project")]


@pytest.mark.usefixtures("fake_runner")
@pytest.mark.parametrize("reason", ["confirmation", "unavailable", "cap", "fleet"])
def test_classic_project_steps_keep_the_fallback_reason(store, tmp_path, monkeypatch, reason):
    script_checks(monkeypatch, [checked()])
    req = Req()
    req.runner_ask = reason == "confirmation"
    def attempt(*, ctx, **kw):
        if req.runner_ask:
            pytest.fail("must honour confirmation")
        if reason in ("cap", "fleet"):
            ctx.atelier_capacity = (reason, 2)

    req.atelier_turn = attempt
    run = canvas_work.run_new(agent_for(tmp_path, build_texts()), plan(), req, Ctx(),
                              user_sent="Un kanban", words="Un kanban", system=None, history=[], lang="fr")
    writes = [s for s in run.steps if s.tool == "project_write"]
    assert writes and all(s.info["studio"]["atelier_fallback"] == reason for s in writes)
    assert all(s.info["studio"].get("atelier_limit") == (2 if reason == "cap" else None) for s in writes)
    assert all(s.info["studio"]["project"] is True and "engine" not in s.info for s in writes)
