"""A source file that arrives entity-escaped is decoded once on write (production, 17/12/2026: « Crée un mini-site
sur les châteaux de la Loire » left index.html as a placeholder, every full page arriving as « &lt;!doctype… »)."""

import pytest

from birds.canvas.coderepair import decode_entities, incomplete_html

PAGE = "<!doctype html>\n<html lang=\"fr\">\n<head><title>Loire</title></head>\n<body>\n<h1>Châteaux & jardins</h1>\n<p>a < b</p>\n</body>\n</html>\n"


def _esc(s: str) -> str:
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")


def test_an_escaped_page_is_decoded_and_then_accepted():
    out, changed = decode_entities("index.html", _esc(PAGE))
    assert changed and out == PAGE
    assert incomplete_html("index.html", out) == ""


def test_a_page_escaped_twice_is_decoded_too():
    out, changed = decode_entities("pages/histoire.html", _esc(_esc(PAGE)))
    assert changed and out.startswith("<!doctype html>") and "<h1>" in out


def test_a_real_page_that_shows_escaped_code_is_left_alone():
    page = "<!doctype html><html><body><pre>&lt;div class=&quot;a&quot;&gt;x&lt;/div&gt;</pre></body></html>"
    assert decode_entities("index.html", page) == (page, False)


def test_plain_text_with_an_ampersand_is_left_alone():
    assert decode_entities("index.html", "Tom &amp; Jerry") == ("Tom &amp; Jerry", False)
    assert decode_entities("notes.md", _esc(PAGE)) == (_esc(PAGE), False)


def test_escaped_script_and_style_are_decoded():
    js = "const f = (a, b) => a && b < 3 ? \"oui\" : \"non\";\nif (x > 1 && y) { go(); }\n"
    out, changed = decode_entities("js/script.js", _esc(js))
    assert changed and out == js
    css = "ul > li { content: \"a\"; }\nnav > a { color: red; }\n.a > .b { margin: 0; }\n"
    out, changed = decode_entities("css/style.css", _esc(css))
    assert changed and out == css


@pytest.mark.parametrize("text", [
    "const s = \"&lt;b&gt;\"; if (a < b && c > d) run();\n",
    "el.textContent = '&amp;';\n",
    "a { color: red; }\n",
])
def test_ordinary_code_is_left_alone(text):
    assert decode_entities("script.js", text) == (text, False)


def test_project_write_saves_the_decoded_page_and_says_so(tmp_path):
    from birds.web import codegit_tools, codegit_web

    store = codegit_web.Store(tmp_path / "objects", b"e" * 32)
    token, repo = store.new("Loire", {"kind": "bird"})
    tools = {t.name: t for t in codegit_tools.work_tools(store, token, lang="fr")}
    said = tools["project_write"].run(dict(path="index.html", content="<p>Bientôt</p>\n"))
    assert "decoded" not in said
    tools["project_read"].run(dict(path="index.html"))
    said = tools["project_write"].run(dict(path="index.html", content=_esc(PAGE), message="Écrit l'accueil"))
    assert "decoded" in said
    assert repo.files_at(None)["index.html"] == PAGE.encode()


@pytest.mark.parametrize("marker", ["#!/usr/bin/env html", "#!/usr/bin/env node\n", "# placeholder\n", "TODO"])
def test_a_marker_is_not_saved_as_the_entry_page(tmp_path, marker):
    from birds.harness import guard
    from birds.web import codegit_tools, codegit_web

    store = codegit_web.Store(tmp_path / "objects", b"e" * 32)
    token, repo = store.new("Loire", {"kind": "bird"})
    tools = {t.name: t for t in codegit_tools.work_tools(store, token, lang="fr")}
    with pytest.raises(guard.ToolError, match="marker, not a page"):
        tools["project_write"].run(dict(path="index.html", content=marker))
    assert not repo.ref()
    tools["project_write"].run(dict(path="index.html", content=PAGE))
    assert repo.files_at(None)["index.html"] == PAGE.encode()


@pytest.mark.parametrize("path", ["index.html", "pages/jeu.html"])
def test_a_script_under_a_shebang_is_named_as_code_not_as_a_marker(tmp_path, path):
    # review 17/12/2026: the game's own code behind « #!/usr/bin/env node » was told « a marker, not a page… Do not
    # send it again », as if it were to be dropped; it is code to write to script.js (NOT_HTML), like the same code
    # without its first line
    from birds.harness import guard
    from birds.web import codegit_tools, codegit_web

    game = ("#!/usr/bin/env node\nimport * as THREE from 'three';\nconst scene = new THREE.Scene();\n"
            "function loop(){ requestAnimationFrame(loop); }\n")
    assert incomplete_html(path, game) == "" and incomplete_html(path, game.split("\n", 1)[1]) == ""
    store = codegit_web.Store(tmp_path / "objects", b"e" * 32)
    token, repo = store.new("Jeu", {"kind": "bird"})
    tools = {t.name: t for t in codegit_tools.work_tools(store, token, lang="fr")}
    with pytest.raises(guard.ToolError) as got:
        tools["project_write"].run(dict(path=path, content=game))
    assert "not_html" in str(got.value) and "script.js" in str(got.value) and "marker" not in str(got.value)
    assert not repo.ref()


def test_a_shebang_is_refused_in_any_page_but_text_fragments_stay_legal():
    assert "marker" in incomplete_html("pages/histoire.html", "#!/usr/bin/env html")
    assert incomplete_html("partials/note.html", "Bonjour") == ""
    assert incomplete_html("snippet.html", "<h1>Bloc</h1>") == ""
    assert incomplete_html("index.html", "<p>Suite</p>", continuation=True) == ""


def test_project_edit_decodes_escaped_quotes_and_leaves_a_shown_sample_alone(tmp_path):
    from birds.canvas.coderepair import decode_edits
    from birds.web import codegit_tools, codegit_web

    store = codegit_web.Store(tmp_path / "objects", b"e" * 32)
    token, repo = store.new("Loire", {"kind": "bird"})
    tools = {t.name: t.run for t in codegit_tools.work_tools(store, token, lang="fr")}
    page = ('<!doctype html>\n<html lang="fr"><body>\n<h1>Loire</h1>\n<pre>&lt;b&gt;gras&lt;/b&gt;</pre>\n'
            "<p>Fin</p>\n</body></html>\n")
    tools["project_write"](dict(path="index.html", content=page))
    # the model escapes what it quotes: `old` only matches once decoded, `new` is decoded with it
    said = tools["project_edit"](dict(path="index.html", edits=[{
        "old": "&lt;h1&gt;Loire&lt;/h1&gt;", "new": "&lt;h1&gt;Châteaux &amp;amp; jardins&lt;/h1&gt;"}]))
    assert "decoded" in said and b"<h1>Ch\xc3\xa2teaux &amp; jardins</h1>" in repo.files_at(None)["index.html"]
    # `old` is in the file, `new` is escaped markup with no raw tag: decoded
    said = tools["project_edit"](dict(path="index.html", edits=[{
        "old": "<p>Fin</p>", "new": "&lt;section&gt;&lt;h2&gt;Chambord&lt;/h2&gt;&lt;/section&gt;"}]))
    assert "decoded" in said and b"<section><h2>Chambord</h2></section>" in repo.files_at(None)["index.html"]
    # escaped code the page shows, replaced by escaped code: exactly as written
    said = tools["project_edit"](dict(path="index.html", edits=[{
        "old": "&lt;b&gt;gras&lt;/b&gt;", "new": "&lt;i&gt;italique&lt;/i&gt;"}]))
    assert "decoded" not in said and b"<pre>&lt;i&gt;italique&lt;/i&gt;</pre>" in repo.files_at(None)["index.html"]
    # an ordinary edit, a text with an entity, another kind of file and another shape are untouched
    for path, edits in (("index.html", [{"old": "<h1>", "new": "<h1 class=\"a\">"}]),
                        ("index.html", [{"old": "Loire", "new": "Loire &amp; Cher"}]),
                        ("notes.md", [{"old": "a", "new": "&lt;b&gt;x&lt;/b&gt;"}]), ("index.html", "x"),
                        ("index.html", [{"old": 1, "new": "&lt;p&gt;x&lt;/p&gt;"}])):
        assert decode_edits(path, page, edits) == (edits, False)
