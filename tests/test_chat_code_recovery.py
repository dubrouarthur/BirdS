"""Chat code turns keep the user's project and never repeat an already attempted mutation."""

from dataclasses import replace

import pytest

from birds.canvas import code, turn
from birds.canvas.gitrepo import GitError
from birds.harness.agent import Run
from birds.web import canvas_web, canvas_work, codegit_web
from tests.test_codegit_store import ALICE, FakeSupabase, instance
from tests.test_work_loop import SECRET, call
from tests.test_work_new_project import Ctx, Req, agent_for, plan

BASE = {"main.py": b"print(1)\n"}
WORDS = "Renomme main.py en app.py et ajoute un test."


@pytest.fixture
def projects(tmp_path, monkeypatch):
    projects = codegit_web.Store(tmp_path / "projects", SECRET)
    monkeypatch.setattr(codegit_web, "STORE", projects)
    monkeypatch.setenv("BIRD_WORK_LOOP", "1")
    return projects


def script(tmp_path, texts=()):
    agent = agent_for(tmp_path, list(texts))
    agent.cfg = replace(agent.cfg, runner_url="", runner_token="")
    return agent


def open_project(store):
    token, repo = store.new("Calcul", {"kind": "bird"}, owner="user:42")
    repo.commit(BASE, "Initial")
    req = Req()
    req.runner_ask = False
    req.canvas = {"project": {"id": token, "head": repo.ref()}}
    return token, repo, req


def chat(agent, req, ctx, lang="fr"):
    doc = canvas_work.files_doc({"main.py": BASE["main.py"].decode()}, lang)
    patch = turn.Plan(mode="patch", kind="code", aid="a0123456789ab", version=1, base=doc)
    return canvas_web.run_canvas(agent, patch, req, ctx, user_sent=WORDS, words=WORDS, lang=lang,
                                 mode="chat", history=[], system=None)


def test_open_script_survives_vm_unavailability_rename_and_new_python_test(projects, tmp_path):
    token, repo, req = open_project(projects)
    attempts = []
    req.atelier_turn = lambda **kw: attempts.append(kw["token"])  # no VM started
    move = call("project_move", **{"from": "main.py", "to": "app.py", "message": "Renomme"})
    add = call("project_write", path="test_app.py", content="import app\n", message="Vérifie")
    ctx = Ctx()
    run = chat(script(tmp_path, [move, add, "</think>Terminé."]), req, ctx)
    assert attempts == [token] and list(repo.files_at()) == ["app.py", "test_app.py"]
    assert run.canvas and run.canvas["version"] == 2
    doc = run.canvas["doc"]
    assert doc["title"] == "app.py"
    assert [f["name"] for f in code.normalize(doc["code"])["files"]] == ["app.py", "test_app.py"]
    assert len([e for e in ctx.events if e["type"] == "canvas" and e["phase"] == "final"]) == 1
    assert len(repo.log()) == 3


def test_new_files_fit_the_next_chat_request_and_exclude_private_data(projects):
    _, repo, _ = open_project(projects)
    base = repo.ref()
    repo.commit({**BASE, "oversize.js": b"z" * (code.MAX_FILE + 1), ".env.js": b"SECRET",
                 "read.py": b"print(42)", "secret.pem": b"SECRET"}, "Nouveaux fichiers")
    _, after = canvas_work.page_files(repo, base, repo.ref(), ["main.py"])
    assert [f["name"] for f in after] == ["main.py", "read.py"]
    assert code.normalize(code.make_code(after))["files"] == after


def test_css_only_edit_of_partial_canvas_publishes_the_checked_files(projects, tmp_path):
    token, repo = projects.new("Boutique", {"kind": "bird"}, owner="user:42")
    html = '<link rel="stylesheet" href="./style.css?v=1"><h1>Boutique</h1>'
    files = {"index.html": html.encode(), "style.css": b"h1{color:black}", "unrelated.js": b"private()"}
    base, _ = repo.commit(files, "Original")
    req, ctx = Req(), Ctx()
    req.runner_ask = False
    req.canvas = {"project": {"id": token, "head": base}}
    patch = turn.Plan(mode="patch", kind="code", aid="a0123456789ab", version=1,
                      base=canvas_work.page_doc({"index.html": html}))

    def execute(**kw):
        assert kw["token"] == token
        sha, _ = repo.commit({**files, "style.css": b"h1{color:orange}"}, "Orange")
        return Run(answer="Fait", stop_reason="answer"), [sha]

    req.atelier_turn = execute
    words = "Change le titre en orange."
    run = canvas_web.run_canvas(script(tmp_path), patch, req, ctx, user_sent=words, words=words, lang="fr",
                                mode="chat", history=[], system=None)
    assert run.canvas and run.canvas["version"] == 2
    final, = [e for e in ctx.events if e["type"] == "canvas" and e["phase"] == "final"]
    assert final["aid"] == patch.aid and final["base"] == 1
    assert {f["name"]: f["text"] for f in code.files_of(final["doc"])} == {
        "index.html": html, "style.css": "h1{color:orange}",
    }
    assert len(repo.log()) == 2


def test_partial_canvas_reads_only_its_linked_assets_at_the_pinned_revisions(projects):
    _, repo = projects.new("Boutique", {"kind": "bird"}, owner="user:42")
    page = "pages/index.html"
    html = (b'<link rel="stylesheet" href="../styles/site.css#section"><script src="/app.js"></script>'
            b'<link href="//remote.example/test.css"><link href="../../private.css"><script src="/.env.js"></script>')
    files = {page: html, "styles/site.css": b"h1{color:black}", "app.js": b"init()",
             "remote.example/test.css": b"remote", "private.css": b"private", ".env.js": b"secret"}
    base, _ = repo.commit(files, "Initial")
    head, _ = repo.commit({**files, "styles/site.css": b"h1{color:orange}"}, "Orange")
    deleted, _ = repo.commit({page: html}, "Suppression")
    before, after = canvas_work.page_files(repo, base, head, [page])
    assert [f["name"] for f in before] == [f["name"] for f in after] == [page, "styles/site.css", "app.js"]
    assert before[1]["text"] == "h1{color:black}" and after[1]["text"] == "h1{color:orange}"
    _, after = canvas_work.page_files(repo, head, deleted, [page])
    assert [f["name"] for f in after] == [page]


def test_failed_project_rename_does_not_hide_the_committed_page(projects, tmp_path, monkeypatch):
    write_meta = projects.write_meta
    def rename(token, meta):
        if meta["name"] == "Horloge":
            raise GitError("quota", "private detail")
        write_meta(token, meta)
    monkeypatch.setattr(projects, "write_meta", rename)
    write = call("project_write", path="index.html", message="Horloge", content="<title>Horloge</title>\n")
    run = canvas_work.run_new(script(tmp_path, [write, "</think>Fait."]), plan(), Req(), Ctx(), user_sent="Un cadran",
                              words="Un cadran", lang="fr", history=[], system=None)
    project = run.canvas["project"]
    assert projects.open(project["id"]).ref() == project["head"]
    assert project["name"] == "Un cadran" and "private detail" not in run.answer


@pytest.mark.parametrize("outage", [1, 2])
def test_failure_reading_saved_atelier_commit_never_restarts_the_task(projects, tmp_path, monkeypatch, outage):
    token, repo, req = open_project(projects)
    original = projects.open
    reads = []
    def unavailable(t):
        reads.append(t)
        if len(reads) <= outage:
            raise GitError("store_error", "private detail")
        return original(t)
    def execute(**kw):
        sha, _ = repo.commit({"main.py": b"print(2)\n"}, "Change")
        monkeypatch.setattr(projects, "open", unavailable)
        return Run(answer="Done", stop_reason="answer"), [sha]
    req.atelier_turn = execute
    agent, ctx = script(tmp_path), Ctx()
    run = chat(agent, req, ctx, "en")
    assert len(repo.log()) == 2 and not agent.llm.prompts and reads == [token, token]
    if outage == 1:
        assert run.canvas and run.canvas["doc"]["code"]["text"] == "print(2)\n"
    else:
        assert "project history" in run.answer and "private detail" not in run.answer
        assert not [ev for ev in ctx.events if ev["type"] == "canvas"]


def test_remote_first_write_over_quota_returns_an_honest_answer(tmp_path, monkeypatch):
    remote = FakeSupabase()
    projects = instance(remote, tmp_path, max_owner_bytes=1)
    monkeypatch.setattr(codegit_web, "STORE", projects)
    req, ctx = Req(), Ctx()
    req.code_owner = lambda: "user:" + ALICE
    write = call("project_write", path="main.py", message="Crée", content="print(1)\n")
    run = canvas_work.run_new(script(tmp_path, [write, "</think>Tout est enregistré."]), plan(), req, ctx,
                              user_sent=WORDS, words=WORDS, lang="fr", history=[], system=None)
    assert "plein" in run.answer and "Tout est enregistré" not in run.answer
    assert not [ev for ev in ctx.events if ev["type"] in ("canvas", "project")]
    assert remote.calls.count("commit") == 1
