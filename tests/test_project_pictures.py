"""Pictures on a page bound to a project must survive the preview, the commit, and the download."""
import base64
import io
import zipfile

import pytest
from test_canvas_code_create_pictures import _media
from test_work_loop import Ctx, Req
from test_work_new_project import agent_for

from birds.canvas import code, codemedia, gitrepo, turn
from birds.harness.agent import Run
from birds.web import canvas_web, canvas_work, codegit_web

ADD = "Ajoute des images libres de droits à la page."
PHOTO = '<img src="https://upload.wikimedia.org/not-verified.jpg" alt="Vue du château de Blois">'
PAGE = ('<html lang="fr"><head><title>Châteaux de la Loire</title></head><body><h1>Châteaux de la Loire</h1>'
        f'<article>{PHOTO}<h2>Château de Blois</h2></article><article><h2>Château de Chambord</h2></article>'
        '<img src="images/local.jpg" alt="Local"><img src="https://example.org/logo.png" alt="Logo"></body></html>')


@pytest.fixture()
def site(monkeypatch, tmp_path):
    store = codegit_web.Store(tmp_path / "p", b"x" * 32)
    monkeypatch.setattr(codegit_web, "STORE", store)
    monkeypatch.setattr(canvas_work, "bound", lambda: True)
    token, repo = store.new("Châteaux de la Loire", {"kind": "bird"})
    repo.commit({"index.html": PAGE.encode(), "main.sh": (gitrepo.MODE_EXEC, b"echo hi"),
                 "images/local.jpg": b"\x00\x80", "readme": (gitrepo.MODE_LINK, b"docs/README.md")}, "v2")
    req = Req(token)
    req.atelier_turn = lambda **kw: pytest.fail("A standalone photo request should not start a VM")
    agent = agent_for(tmp_path, [])
    ctx = Ctx()
    ctx.seconds_left = lambda: 170
    monkeypatch.setattr(canvas_web, "_finder", lambda *a, **k: lambda q, excluded, mid: _media(q, mid, len(excluded)))

    def ask(words=ADD, doc=None, lang="fr"):
        base = doc or {"title": "Châteaux de la Loire", "kind": "code", "code": code.make_code([
            {"name": "index.html", "lang": "html", "text": "Stale client data"}])}
        p = turn.Plan(mode="patch", kind="code", aid="a0123456789ab", base=base, version=2)
        return canvas_work.run_work(agent, p, req, ctx, user_sent=words, words=words, system="Bird", history=[],
                                    lang=lang, mode="demo")

    return ask, repo, ctx, req


@pytest.mark.parametrize("words,lang", [(ADD, "fr"), ("Add free-licence pictures to the page.", "en")])
def test_repair_previous_site_with_verified_photos(site, words, lang):
    ask, repo, ctx, req = site
    base = repo.ref()
    run = ask(words, lang=lang)
    assert run.canvas["version"] == 3 and run.harness_answer
    assert [ev["type"] for ev in ctx.events] == ["canvas_media", "canvas", "project"]
    assert ctx.events[-1]["head"] == repo.ref() != base
    doc = run.canvas["doc"]
    out = code.files_of(doc)[0]["text"]
    assert "not-verified" not in out and "https://example.org/logo.png" in out and "local.jpg" in out
    assert out.count("images/chateau-de-blois.jpg") == out.count("images/chateau-de-chambord.jpg") == 1
    assert "CC BY-SA 4.0" in out and "CC BY-SA 4.0" in run.answer and "Stale client" not in out
    assert "ZIP" in run.answer and "images/" not in run.answer
    assert len(codemedia.used(code.files_of(doc), doc)) == 2
    new = codegit_web.STORE.open(req.canvas["project"]["id"])
    assert new.ref() == repo.ref()
    assert new.files_at(base)["index.html"] == PAGE.encode()
    tree = new.read_tree(new.commit_of(new.ref()).tree)
    assert tree["main.sh"][0] == gitrepo.MODE_EXEC and tree["readme"][0] == gitrepo.MODE_LINK
    with zipfile.ZipFile(io.BytesIO(new.zip()[0])) as archive:
        assert archive.read("index.html") == out.encode()
        assert archive.read("images/local.jpg") == b"\x00\x80"
        for e in ctx.events[0]["media"]:
            assert archive.read(e["file"]) == base64.b64decode(e["data"])


def test_replace_then_remove_keeps_history(site):
    ask, repo, ctx, _ = site
    doc = ask().canvas["doc"]
    previous = repo.ref()
    replaced = ask("Change l’image du haut de la page.", doc)
    edited = replaced.canvas["doc"]
    assert "images/chateau-de-blois-2.jpg" in repo.files_at()
    assert "chateau-de-blois-2.jpg" in code.files_of(edited)[0]["text"]
    removed = ask("Retire les images de la page.", edited)
    assert not codemedia.used(code.files_of(removed.canvas["doc"]), removed.canvas["doc"])
    assert "data-bird=" not in repo.files_at()["index.html"].decode()
    assert b"data-bird=" in repo.files_at(previous)["index.html"]
    assert sum(e["type"] == "canvas" for e in ctx.events) == 3


def test_partial_results_never_claim_complete_coverage(site, monkeypatch):
    ask, repo, _, _ = site
    monkeypatch.setattr(canvas_web, "_finder", lambda *a: lambda q, _, mid: _media(q, mid) if "Blois" in q else None)
    run = ask()
    assert "1 image sous licence" in run.answer and "Sans photo vérifiée pour Château de Chambord" in run.answer
    assert b"not-verified" not in repo.files_at()["index.html"]


@pytest.mark.parametrize("sensitive", [False, True])
def test_no_result_means_no_new_version(site, monkeypatch, sensitive):
    ask, repo, ctx, _ = site
    if sensitive:
        repo.commit({**repo.files_at(), "index.html": PAGE.replace("Château de Blois", "secret@example.org").encode()},
                    "Contact")
        monkeypatch.setattr(canvas_web, "_finder", lambda *a: pytest.fail("private heading"))
    else:
        monkeypatch.setattr(canvas_web, "_finder", lambda *a: lambda *_: None)
    head = repo.ref()
    run = ask()
    assert repo.ref() == head and not ctx.events
    assert "inchangée" in run.answer and not getattr(run, "canvas", None)


def test_concurrent_edits_do_not_get_overwritten(site, monkeypatch):
    ask, repo, ctx, _ = site
    plan = canvas_web.plan_code_pictures

    def change(*a, **k):
        out = plan(*a, **k)
        repo.commit({**repo.files_at(), "index.html": b"My local changes"}, "Nouvelle version")
        return out

    monkeypatch.setattr(canvas_web, "plan_code_pictures", change)
    run = ask()
    assert repo.files_at()["index.html"] == b"My local changes" and run.harness_answer
    assert all(ev["type"] != "canvas" for ev in ctx.events)


@pytest.mark.parametrize("found", [True, False])
def test_atelier_compound_edit_keeps_other_changes_and_reports_verified_count(site, monkeypatch, found):
    ask, repo, _, req = site
    if not found:
        monkeypatch.setattr(canvas_web, "_finder", lambda *a: lambda *_: None)

    def atelier(**kw):
        assert ("chateau-de-blois.jpg" in kw["prompt"]) is found
        html = PAGE.replace("<body>", '<body class="guide"><img src="https://example.org/fake.jpg" alt="fiction">')
        head, _ = repo.commit({**repo.files_at(), "index.html": html.encode()}, "Style")
        return Run(answer="300 superbes photos ajoutées.", stop_reason="answer"), [head]

    req.atelier_turn = atelier
    run = ask("Ajoute des images libres de droits et améliore le style du guide.")
    html = repo.files_at()["index.html"].decode()
    assert 'class="guide"' in html and "fake.jpg" not in html and "300 superbes" not in run.answer
    assert ("2 images sous licence" in run.answer) is found
    assert ("Aucune nouvelle photo" in run.answer) is not found
    assert code.files_of(run.canvas["doc"])[0]["text"] == html


def test_never_overwrite_an_unrelated_local_asset(site):
    ask, repo, _, _ = site
    name = "images/chateau-de-blois.jpg"
    repo.commit({**repo.files_at(), name: b"original"}, "Custom image")
    run = ask()
    assert repo.files_at()[name] == b"original"
    assert "images/chateau-de-blois-2.jpg" in code.files_of(run.canvas["doc"])[0]["text"]


def test_keep_all_five_monument_names_when_the_page_has_explicit_titles(site):
    ask, repo, _, _ = site
    titles = ["Château de Blois", "Château de Chenonceau", "Château d’Amboise", "Château de Chambord",
              "Château d’Azay-le-Rideau"]
    html = "<title>Châteaux de la Loire</title><body>" + "".join(f"<h2>{t}</h2>" for t in titles) + "</body>"
    repo.commit({"index.html": html.encode()}, "Les cinq étapes")
    run = ask()
    assert [step.arguments["query"] for step in run.steps] == titles
    assert "5 images sous licence" in run.answer and len(repo.files_at()) == 6


def test_new_site_saves_the_bytes_from_the_brief(site, tmp_path):
    _, repo, ctx, req = site
    req.repo = req.canvas["project"]
    req.canvas = None
    work = {}
    name, entry = codemedia.register(work, _media("Blois", "w1"), "Château de Blois", "Château de Blois")
    brief = canvas_work.Brief(media=work["media"], pics=[[name, entry]])

    def atelier(**kw):
        html = PAGE.replace(PHOTO, f'<img src="{name}">').replace('https://example.org/logo.png', 'images/local.jpg')
        head, _ = repo.commit({**repo.files_at(), "index.html": html.encode()}, "Style")
        return Run(answer="Site", stop_reason="answer"), [head]

    req.atelier_turn = atelier
    p = turn.Plan(mode="create", kind="code", aid="a0123456789ab", kit={"images": True})
    run = canvas_work.run_new(agent_for(tmp_path, []), p, req, ctx, user_sent="Site", words="Site", system="Bird",
                              history=[], lang="fr", brief=brief)
    assert repo.files_at()[name] == base64.b64decode(entry["data"])
    assert repo.files_at()["images/local.jpg"] == b"\x00\x80"
    assert b"data-bird=" in repo.files_at()["index.html"]
    assert run.canvas["doc"]["media"]["w1"]["file"] == name
