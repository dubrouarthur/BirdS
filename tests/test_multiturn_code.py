"""Multi-turn code projects (docs/measures/multiturn-code-2026-12-11.md): the creation rule's structure, and a game
laid out by that rule really running in the preview (bundler, import map, three.js, modules after classic scripts)
and its rules running in Node."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from birds.canvas import work as workmod

ROOT = Path(__file__).resolve().parents[1]
SPLIT = ROOT / "evals" / "multiturn_code" / "split3d"
CHROMIUM = Path("/opt/pw-browsers/chromium_headless_shell-1243/chrome-headless-shell-linux64/chrome-headless-shell")


def test_only_a_short_page_is_one_file_and_a_game_is_split_by_role():
    fr, en = workmod.NEW_PROJECT["fr"], workmod.NEW_PROJECT["en"]
    assert "Seule une page courte" in fr and "Only a short page" in en
    assert "ne mets jamais un jeu ou une application dans un seul fichier" in fr
    assert "never put a game or an application in one file" in en
    assert "Ne découpe pas une page courte en dix fichiers" in fr and "Do not split a short page into ten files" in en
    # the « small game in one index.html » of before is gone in both languages
    assert "petit jeu (une vue, peu d'état) : un seul index.html" not in fr
    assert "small game (one view, little state): one index.html" not in en
    for text in (fr, en):
        # roles named, a README that says them (later turns read it), the rules testable in Node
        for word in ("css/style.css", "main.js", "README.md", "globalThis.App", "module.exports", "node --test"):
            assert word in text, word
        assert "window.App" not in text
    for text in (workmod.WEB_ENV["fr"], workmod.WEB_ENV["en"]):
        # the preview's rule, told on every turn: three.js files are modules placed after the classic scripts;
        # never import/export between the project's own files (they share globalThis.App)
        assert 'type="module"' in text and "defer" in text and "globalThis.App" in text
        assert "import/export" in text and "index.html" in text
        assert "window.App" not in text


def test_the_split_game_fixture_follows_the_rule():
    html = (SPLIT / "index.html").read_text(encoding="utf-8")
    classic = html.index('<script src="js/game.js" defer>')
    assert all(html.index(f'<script type="module" src="js/{n}.js">') > classic for n in ("render", "input", "main"))
    assert "import" not in (SPLIT / "js" / "game.js").read_text(encoding="utf-8")


@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
def test_the_rules_file_of_a_split_game_runs_in_node():
    code = "const g=require('./js/game.js');const s=g.create();g.step(s,1,{up:true});console.log(s.car.z)"
    out = subprocess.run(["node", "-e", code], cwd=SPLIT, capture_output=True, text=True, timeout=30, check=True)
    assert out.stdout.strip() == "-5"


@pytest.mark.skipif(shutil.which("node") is None or not CHROMIUM.exists(), reason="no browser here")
def test_a_split_three_js_game_runs_in_the_preview_frame():
    """The layout the rule asks for (logic as a classic deferred script, rendering, input and start as modules that
    import "three" themselves, sharing globalThis.App) runs in the preview's own frame, bundler and three.js copy."""
    sys.path.insert(0, str(ROOT / "scripts"))
    import multiturn_code_eval as m

    from birds.web import canvas_work

    files = {str(p.relative_to(SPLIT)): p.read_text(encoding="utf-8") for p in SPLIT.rglob("*") if p.is_file()}
    doc = canvas_work.page_doc(files, "Split", "fr")
    journeys = json.loads(m.JOURNEYS.read_text(encoding="utf-8"))["journeys"]
    gta = next(j for j in journeys if j["id"] == "gta")
    probes = [{**p, "turn": k} for k, t in enumerate(gta["turns"], 1) for p in t["probes"] if k in (1, 5)]
    got = m.probe(doc, probes, None)
    assert got.get("ok"), got
    assert got["load"]["errors"] == [] and got["load"]["webgl"]
    assert [p["ok"] for p in got["probes"]] == [True, True, True], got["probes"]


# ---------------------------------------------------------------- what every turn of a web project is told
from tests.test_work_new_project import (  # noqa: E402, F401 - the fixtures, used by name
    Ctx,
    Req,
    agent_for,
    build_texts,
    checked,
    fake_runner,
    plan,
    script_checks,
    store,
)
from tests.test_work_loop import call  # noqa: E402


@pytest.mark.usefixtures("fake_runner")
def test_every_turn_of_a_web_project_is_told_the_preview_rule_and_never_the_one_file_block(store, tmp_path,
                                                                                         monkeypatch):  # fmt: skip
    """Live 11/12/2026 (docs/measures/multiturn-code-2026-12-11.md): the split rule lived in the creation prompt
    only, and the chat's code environment (« écris-la entière dans un bloc ```html index.html autonome ») closed
    every code turn's system message, after the creation rule it contradicted."""
    from birds.harness import models
    from birds.sources.identity import DEFAULT_SYSTEM

    from birds.web import canvas_work

    script_checks(monkeypatch, [checked()])
    run = canvas_work.run_new(agent_for(tmp_path, build_texts()), plan(), Req(), Ctx(), user_sent="Un kanban",
                              words="Un kanban", system=None, history=[], lang="fr")  # fmt: skip
    first = run.messages[0]["content"]
    assert workmod.WEB_ENV["fr"] in first and workmod.NEW_PROJECT["fr"] in first
    proj, doc = run.canvas["project"], run.canvas["doc"]
    req = Req()
    req.canvas = {"project": {"id": proj["id"], "head": proj["head"]}, "doc": doc}
    from birds.canvas import turn

    p = turn.Plan(mode="patch", kind="code", aid=run.canvas["aid"], base=doc, version=1)
    agent = agent_for(tmp_path, [call("project_edit", path="css/style.css", message="Fond plus clair",
                                      edits=[{"old": "margin: 0;", "new": "margin: 0; background: #fafafa;"}]),
                                 "Le fond est plus clair."])  # fmt: skip
    run2 = canvas_work.run_work(agent, p, req, Ctx(), user_sent="Fond plus clair", words="Fond plus clair",
                                system=None, history=[], lang="fr")  # fmt: skip
    later = run2.messages[0]["content"]
    # a later turn (no creation prompt) still knows how the preview loads the project's files
    assert workmod.WEB_ENV["fr"] in later and workmod.NEW_PROJECT["fr"] not in later
    for lang in ("fr", "en"):
        spec = models.spec("bird-35b-fast")
        loop_system = DEFAULT_SYSTEM[lang] + "\n\n" + workmod.PROTOCOL[lang] + "\n\n" + workmod.WEB_ENV[lang]
        out = models.with_identity([{"role": "system", "content": loop_system}], spec)[0]["content"]
        # the identity is there, the chat's « one self-contained index.html block » is not
        assert spec.identity[lang] in out and spec.code_env[lang] not in out
        # the main chat answer keeps its code environment
        chat = models.with_identity([{"role": "system", "content": DEFAULT_SYSTEM[lang]}], spec)[0]["content"]
        assert spec.code_env[lang] in chat
        assert workmod.PROTOCOL[lang].startswith(models.WORK_LOOP_OPENING[0 if lang == "fr" else 1])


def test_a_project_without_a_page_is_not_told_the_preview_rule(store, tmp_path):
    from birds.canvas import turn

    from birds.web import canvas_work, codegit_web

    token, repo = store.new("Script", {"kind": "bird"}, owner="user:42")
    with store.lock(token):
        repo.commit({"main.py": b"print('ok')\n"}, "Script")
    req = Req()
    req.canvas = {"project": {"id": token, "head": repo.ref()}, "doc": None}
    p = turn.Plan(mode="patch", kind="code", aid="a0123456789ab", base={"kind": "code", "code": {"files": [
        {"name": "main.py", "text": "print('ok')\n"}]}}, version=1)  # fmt: skip
    assert codegit_web.STORE is store
    run = canvas_work.run_work(agent_for(tmp_path, ["Rien à changer."]), p, req, Ctx(), user_sent="Explique",
                               words="Explique", system=None, history=[], lang="fr")  # fmt: skip
    assert workmod.WEB_ENV["fr"] not in run.messages[0]["content"]


def test_a_to_do_item_named_with_a_word_is_kept(tmp_path):
    """Live 11/12/2026: « structure » as an id was refused twice (8 characters at most) before the plan was kept."""
    from birds.web import codegit_tools, codegit_web

    s = codegit_web.Store(tmp_path / "p", b"k" * 32)
    token, _ = s.new("P", {"kind": "bird"}, owner="u")
    tools = {t.name: t for t in codegit_tools.work_tools(s, token, lang="fr", state={})}
    todo = tools["todo_write"]
    from birds.harness import extras

    args = {"todos": [{"id": "structure", "text": "Écrire index.html", "status": "in_progress"},
                      {"id": "structure-2", "text": "Écrire js/game.js", "status": "pending"}]}  # fmt: skip
    got, err = extras.validate(todo, args)
    assert err is None, err
    out = todo.run(got)
    assert "2 items" in out
    # two ids alike once shortened for the card: the second takes its rank
    assert [t["id"] for t in todo.after()["work"]["todos"]] == ["structur", "2"]
