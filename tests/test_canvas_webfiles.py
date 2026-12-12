"""Non-Qwen generation: the checked sources, the Git tree and the offline download must agree."""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from birds.canvas import code, turn
from birds.web import canvas_web, canvas_work
from tests import test_code_path
from tests.test_code_path import CHECKS, new, result, say, script_accept
from tests.test_work_loop import call, fake_runner  # noqa: F401
from tests.test_work_new_project import agent_for, checked, script_checks

projects = test_code_path.store

SITE = """<!doctype html>
<html lang="fr">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Itinéraire</title>
<style>body{color:rgb(8,77,51);margin:1rem}button{padding:1rem}</style>
</head>
<body>
<h1>Val de Loire</h1>
<section>Chambord</section>
<section>Blois</section>
<section>Amboise</section>
<button>Ajouter</button><output>0</output>
<script>
const output=document.querySelector('output');
document.querySelector('button').onclick=() => output.value=Number(output.value)+1;
</script>
</body>
</html>"""


def render(words, fence, base=None):
    p = turn.Plan("patch" if base else "create", "code", "a123", base=base)
    doc = turn.compute_for(p, words, "fr")(fence)
    assert doc
    canvas_web.tidy_code(p, doc, "fr", [], words)
    return doc


def versions():
    """Also used by tests/e2e/canvas_site_files.spec.js with the real preview bundler and iframe."""
    first = render("Crée un site sur les châteaux de la Loire", "```html index.html\n" + SITE + "\n```")
    second = render("Le texte en bleu", "```css style.css\nbody{color:rgb(21,62,133);margin:1rem}\n```", first)
    html = SITE[:SITE.index("<style>")] + SITE[SITE.index("</head>"):SITE.index("<script>")] + "</body></html>"
    third = render("Renomme le site", "```html index.html\n" + html.replace("Val de Loire", "Circuit") + "\n```", second)
    return first, second, third


def test_revisions_work_on_individual_files_and_restore_omitted_links():
    first, second, third = versions()
    first_files, second_files, third_files = map(code.files_of, (first, second, third))
    assert [f["name"] for f in first_files] == ["index.html", "style.css", "script.js"]
    assert first_files[0] == second_files[0] and first_files[1] != second_files[1]
    assert first_files[2] == second_files[2] == third_files[2]
    assert second_files[1] == third_files[1]
    assert 'href="style.css"' in third["code"]["text"] and 'src="script.js"' in third["code"]["text"]


def test_adopt_complete_pages_from_both_chat_and_file_tools():
    for answer, steps in [
        ("```html index.html\n" + SITE + "\n```", []),
        ("Le site est prêt.", [SimpleNamespace(tool="write_file", arguments={"name": "index.html", "content": SITE},
                                               error=None)]),
    ]:
        run = SimpleNamespace(steps=steps, answer=answer, canvas=None, files=[], chips=[])
        canvas_web.adopt_files(run, None, "fr", "Fais ce site")
        assert [f["name"] for f in code.files_of(run.canvas["doc"])] == ["index.html", "style.css", "script.js"]


def test_chat_adoption_keeps_pictures_used_in_extracted_styles():
    base = versions()[0]
    media = {"w1": {"kind": "web", "file": "images/loire.jpg", "credit": "Léa"}}
    base["media"] = media
    html = SITE.replace("body{", "body{background-image:url('images/loire.jpg');")
    run = SimpleNamespace(steps=[], answer="```html index.html\n" + html + "\n```", canvas=None, files=[], chips=[])
    canvas_web.adopt_files(run, None, "fr", "Mets la photo en fond", {"aid": "a1", "version": 1, "doc": base})
    assert run.canvas["version"] == 2 and run.canvas["doc"]["media"] == media
    assert any("images/loire.jpg" in f["text"] for f in code.files_of(run.canvas["doc"]) if f["lang"] == "css")


@pytest.mark.usefixtures("fake_runner")
@pytest.mark.parametrize("single", [False, True])
def test_loop_checks_and_delivers_the_same_git_files(projects, tmp_path, monkeypatch, single):
    seen = script_checks(monkeypatch, [checked()])
    script_accept(monkeypatch, [result(True, True)])
    texts = [call("project_write", path="index.html", content=SITE, message="Crée le site"),
             call("check_page", checks=CHECKS), say("Le parcours est prêt.")]
    words = "Crée un site sur les châteaux de la Loire" + (" en un seul fichier" if single else "")
    run = new(agent_for(tmp_path, texts), words=words)
    ref = run.canvas["project"]
    repo = projects.open(ref["id"])
    current = repo.files_at()
    assert ref["head"] == repo.ref()
    assert set(current) == ({"index.html"} if single else {"index.html", "style.css", "script.js"})
    for doc in (seen[-1], run.canvas["doc"]):
        assert {f["name"]: f["text"].encode() for f in code.files_of(doc)} == current
    assert "Page vérifiée" in run.answer and "version antérieure" not in run.answer


def test_no_runner_still_yields_a_downloadable_site(projects, tmp_path, monkeypatch):
    monkeypatch.setattr(canvas_work, "checks_page", lambda *args, **kwargs: False)
    texts = [call("project_write", path="index.html", content=SITE, message="Crée le site"), say("Voici le site.")]
    run = new(agent_for(tmp_path, texts), words="Crée un site pour la Loire")
    assert set(projects.open(run.canvas["project"]["id"]).files_at()) == {"index.html", "style.css", "script.js"}


def test_only_html_needed_to_detect_a_page_and_only_web_sources_loaded_to_verify(projects, monkeypatch):
    _, repo = projects.new("Site", {"kind": "zip"})
    rev, _ = repo.commit({"index.html": SITE.encode(), "data.csv": b"name,price", "photo.jpg": b"\0" * 100,
                          "tests/case.js": b"test()"}, "Import")
    blobs = {oid: path for path, (_, oid) in repo.read_tree(repo.commit_of(rev).tree).items()}
    get, reads = repo.get, []

    def spy(oid):
        if oid in blobs:
            reads.append(blobs[oid])
        return get(oid)

    monkeypatch.setattr(repo, "get", spy)
    assert canvas_work._has_page(repo) and reads == ["index.html"]
    assert canvas_work._tree_text(repo, page_only=True) == {"index.html": SITE}
    assert reads == ["index.html", "index.html"]


def test_organizer_will_not_rewrite_an_attached_project_or_a_concurrent_edit(projects):
    token, repo = projects.new("Site", {"kind": "zip"})
    sha, _ = repo.commit({"index.html": SITE.encode()}, "Import")
    state = {"head": sha}
    extra = {"token": token, "new": True, "attached": True}
    doc = canvas_work.page_doc({"index.html": SITE})
    assert canvas_work._organize(repo, state, extra, doc, "fr") == doc and repo.ref() == sha
    extra["attached"] = False
    next_sha, _ = repo.commit({"index.html": b"<h1>Autre page</h1>"}, "Modification simultanée")
    assert canvas_work._organize(repo, state, extra, doc, "fr") == doc and repo.ref() == next_sha


def test_a_linked_built_script_is_kept_even_when_the_directory_is_not_otherwise_loaded(projects):
    _, repo = projects.new("Site", {"kind": "zip"})
    repo.commit({"index.html": b'<script src="dist/app.js?v=3"></script>', "dist/app.js": b"boot()",
                 "dist/other.js": b"other()"}, "Import")
    assert set(canvas_work._tree_text(repo, page_only=True)) == {"index.html", "dist/app.js"}
