"""A file is what its name says: a script is never saved as a page, an append never puts code after a closed page.

Production, 17/12/2026 (« Crée un mini jeu : Secret santa… »): index.html held the game's JavaScript with the
markup of its strings entity-escaped, the preview showed the source as text and the console said « Cannot use import
statement outside a module ». Local project only: no browser, no provider.
"""
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from birds.canvas import coderepair
from birds.canvas.coderepair import bad_append, open_raw, uses_modules, wrong_kind
from birds.harness import agentfirst, guard
from birds.web import codegit_tools, codegit_web

PAGE = ('<!DOCTYPE html>\n<html lang="fr"><head><link rel="stylesheet" href="style.css"></head>\n'
        '<body><canvas id="c"></canvas><script type="module" src="script.js"></script></body></html>\n')
JS = ("#!/usr/bin/env node\nimport * as THREE from 'three';\nconst scene = new THREE.Scene();\n"
      "function loop(){ requestAnimationFrame(loop); }\n") * 3
ESCAPED = "&lt;!DOCTYPE html&gt;\n&lt;html&gt;&lt;body&gt;&lt;h1&gt;Jeu&lt;/h1&gt;&lt;/body&gt;&lt;/html&gt;\n"
VECTORS = json.loads((Path(__file__).parent / "data" / "page_kind_vectors.json").read_text(encoding="utf-8"))


@pytest.fixture
def project(tmp_path):
    store = codegit_web.Store(tmp_path / "objects", b"e" * 32)
    token, repo = store.new("Jeu", {"kind": "bird"})
    return repo, {t.name: t.run for t in codegit_tools.work_tools(store, token, lang="fr")}


@pytest.mark.parametrize(("text", "bad"), VECTORS)
def test_the_same_vectors_as_the_preview_bundler(text, bad):
    # tests/js/canvas-code.test.mjs reads the same file for ``notPage``: the write guard and the preview agree
    assert (wrong_kind("game.html", text)[0] == "not_html") is bad


def test_kinds_and_messages_name_the_next_call():
    kind, why = wrong_kind("index.html", JS)
    assert kind == "not_html" and "script.js" in why and "project_write" in why and 'type="module"' in why
    assert "JavaScript" in why and why.startswith("No change saved.")
    assert "CSS" in wrong_kind("index.html", "body { margin: 0 }\nh1 { color: red }")[1]
    kind, why = wrong_kind("index.html", ESCAPED)
    assert kind == "entity_escaped" and "&lt;" in why and "real < and >" in why
    assert wrong_kind("jeu.htm", ESCAPED)[0] == "entity_escaped"
    for path, text in (("script.js", "<!doctype html><html></html>"), ("lib/a.mjs", "\n<html><body>"),
                       ("script.js", "<script>\nconst a = 1;\n</script>"), ("style.css", "<style>a{}</style>"),
                       ("style.css", "<!DOCTYPE html>")):
        kind, why = wrong_kind(path, text)
        assert kind == "is_html" and path in why, (path, text)
    for path, text in (("script.js", "const tpl = '<html>';"), ("style.css", "a{}"), ("script.js", ""),
                       ("index.html", "<p>On écrit &lt;div&gt; ainsi</p>"), ("index.html", " \n"),
                       ("notes.txt", JS), ("data.json", "{}"), ("index.html", PAGE),
                       ("index.html", "<div id=app></div><script>" + JS + "</script>"),
                       ("index.html", "Texte &lt;b&gt; sans balise")):
        assert wrong_kind(path, text) == ("", ""), (path, text)
    assert wrong_kind("index.html", JS.encode())[0] == "not_html"


def test_uses_modules_matches_the_bundler_rule():
    for js in ("import * as THREE from 'three';", "#!/usr/bin/env node\nimport a from 'b';", 'import "./s.js";',
               "let a = 1;import d, { e } from 'c';", "export const n = 7;", "const n = 7;\nexport { n };",
               "// x\n/* import x from 'y' */\nexport * from './a.js';"):
        assert uses_modules(js), js
    for js in ("const m = await import('./a.js');", "console.log(import.meta.url)", "// import a from 'b'\nvar a;",
               "const s = `\nimport x from 'y'\n`;", "module.exports = {}; obj.import = 2;", ""):
        assert not uses_modules(js), js


def test_project_write_refuses_a_script_as_a_page_and_keeps_the_last_version(project):
    repo, tools = project
    save = tools["project_write"]
    for content, code in ((JS, "not_html"), ("import * as THREE from 'three';\nconst s = 1;\n", "not_html"),
                          ("'use strict';\nclass Game { constructor(){ } }\n", "not_html"),
                          ("class Game{}", "not_html"), ("(function(){ start(); })();", "not_html"),
                          ("// Secret santa\nconst a = 1;", "not_html")):
        with pytest.raises(guard.ToolError, match=code):
            save(dict(path="index.html", content=content))
    with pytest.raises(guard.ToolError, match="not_html"):
        save(dict(path="game.html", content="const a = 1;\nfunction f(){ return 1; }\n"))
    for path in ("script.js", "style.css"):
        with pytest.raises(guard.ToolError, match="is_html"):
            save(dict(path=path, content="<!DOCTYPE html><html><body></body></html>"))
    assert not repo.ref()
    save(dict(path="index.html", content=PAGE))
    save(dict(path="script.js", content=JS))
    save(dict(path="style.css", content="body { margin: 0 }"))
    save(dict(path="note.html", content="Bonjour tout le monde"))
    save(dict(path="app.html", content="<div id=app></div><script>const a=1;document.title=a</script>"))
    head = repo.ref()
    with pytest.raises(guard.ToolError, match="not_html"):
        save(dict(path="index.html", content=JS))
    with pytest.raises(guard.ToolError, match="not_html"):
        tools["project_edit"](dict(path="index.html", edits=[{"old": PAGE, "new": JS}]))
    assert repo.ref() == head and repo.files_at(None)["index.html"] == PAGE.encode()


def test_append_is_checked_on_the_whole_result(project):
    repo, tools = project
    save = tools["project_write"]
    save(dict(path="index.html", content=PAGE))
    head = repo.ref()
    # the page is closed: nothing goes after </html>, be it code or markup
    for part in ("const a = 1;\nfunction f(){ return 1; }\n", "<p>Suite</p>", "&lt;div&gt;&lt;/div&gt;\n</body></html>"):
        with pytest.raises(guard.ToolError, match="page_closed"):
            save(dict(path="index.html", content=part, append=True))
    assert repo.ref() == head
    # an unfinished page: markup continues it, code with nothing open to receive it does not
    save(dict(path="long.html", content="<!doctype html><html><body><h1>Jeu</h1>"))
    save(dict(path="long.html", content="<p>Règles</p>", append=True))
    with pytest.raises(guard.ToolError, match="not_html") as e:
        save(dict(path="long.html", content="const a = 1; function f(){}", append=True))
    assert "script.js" in str(e.value) and "SAME file" in str(e.value)
    with pytest.raises(guard.ToolError, match="not_html") as e:
        save(dict(path="long.html", content="body { margin: 0 }\nh1 { color: red }", append=True))
    assert "style.css" in str(e.value)
    # inside a script that is really open, the continuation is the normal way to write a long file
    save(dict(path="long.html", content="<script>\nfunction start() {", append=True))
    save(dict(path="long.html", content="const a = 1; return a; }\n</script>\n</body></html>", append=True))
    assert repo.files_at(None)["long.html"].endswith(b"</script>\n</body></html>")
    with pytest.raises(guard.ToolError, match="page_closed"):
        save(dict(path="long.html", content="start();", append=True))
    # other kinds: an append continues the same file, unchanged
    save(dict(path="script.js", content="const a = 1;"))
    save(dict(path="script.js", content="const b = 2;", append=True))
    save(dict(path="style.css", content="a{}"))
    save(dict(path="style.css", content="b{}", append=True))
    assert repo.files_at(None)["script.js"] == b"const a = 1;\nconst b = 2;"


def test_open_raw_reads_the_structure_not_a_tag_count():
    assert open_raw("<h1>x</h1><script>function f() {") == "script"
    assert open_raw("<style>a{") == "style"
    assert open_raw("<p>x</p><!-- note") == "comment"
    assert open_raw("<form><textarea>abc") == "textarea"
    assert open_raw("<script>var s = '<script>';</script><p>") == ""
    assert open_raw(PAGE) == ""
    assert bad_append("index.html", "<script>let a;", "a = 1;</script>") == ("", "")
    assert bad_append("index.html", "", JS) == ("", "")  # nothing to continue: the whole-write rule applies
    assert bad_append("index.html", PAGE, "  \n") == ("", "")


def test_an_existing_wrong_file_can_still_be_repaired_by_an_edit(project):
    repo, tools = project
    # a project saved before the guard: the edit that improves it is not refused for what the file already was
    repo.commit({"index.html": JS.encode()}, "Ancien état")
    tools["project_read"]({"path": "index.html"})
    tools["project_edit"](dict(path="index.html", edits=[{"old": "const scene", "new": "const world", "replace_all": True}]))
    assert b"const world" in repo.files_at(None)["index.html"]
    tools["project_write"](dict(path="index.html", content=PAGE))
    assert repo.files_at(None)["index.html"] == PAGE.encode()


def test_chat_file_tools_refuse_the_same_and_name_their_own_tool(tmp_path):
    ctx = SimpleNamespace(workspace=tmp_path, files=[], request="Crée un mini jeu 3D")
    with pytest.raises(guard.ToolError, match="write_file") as e:
        agentfirst._write(None, {"name": "index.html", "content": JS}, None, ctx)
    assert "project_write" not in str(e.value) and "not HTML" in str(e.value)
    agentfirst._write(None, {"name": "index.html", "content": PAGE}, None, ctx)
    path, = ctx.files
    with pytest.raises(guard.ToolError, match="not HTML"):
        agentfirst._edit(None, {"path": path, "old": PAGE, "new": JS}, None, ctx)
    assert (tmp_path / path).read_text() == PAGE


@pytest.mark.parametrize("name, content", [("script.js", "// TODO"), ("index.html", "# placeholder\n"),
                                           ("page.html", "#!/usr/bin/env html")])
def test_a_chat_refusal_never_offers_an_append_write_file_does_not_have(tmp_path, name, content):
    # review 17/12/2026: « extend it afterwards with write_file and "append": true », then write_file{append} refused
    # by its own schema (additionalProperties: false): a step lost
    ctx = SimpleNamespace(workspace=tmp_path, files=[], request="Crée un mini jeu 3D")
    with pytest.raises(guard.ToolError) as e:
        agentfirst._write(None, {"name": name, "content": content}, None, ctx)
    said = str(e.value)
    assert said.startswith("No change saved.") and "append" not in said and "project_" not in said
    assert "edit_file" in said
    props = next(t for t in agentfirst.schemas([], False) if t["function"]["name"] == "write_file")["function"]
    props = props["parameters"]
    assert "append" not in props["properties"] and props.get("additionalProperties") is False


def test_messages_are_plain_instructions():
    for text in (coderepair.NOT_HTML, coderepair.ENTITY_ESCAPED, coderepair.IS_HTML, coderepair.PAGE_CLOSED,
                 coderepair.APPEND_CODE):
        assert text.startswith("No change saved.") and "{path}" in text


@pytest.mark.parametrize("marker", ["PLACEHOLDER", "PLACEHOLDER2\n", "// TODO", "/* placeholder */", "<!-- TODO -->",
                                    "# placeholder removed\n", "…", "à compléter"])
def test_a_marker_alone_is_never_saved_as_a_page_a_style_sheet_or_a_script(tmp_path, marker):
    from birds.canvas.coderepair import placeholder_only
    from birds.harness import guard
    from birds.web import codegit_tools, codegit_web

    store = codegit_web.Store(tmp_path / "objects", b"e" * 32)
    token, repo = store.new("Loire", {"kind": "bird"})
    tools = {t.name: t.run for t in codegit_tools.work_tools(store, token, lang="fr")}
    for path in ("histoire.html", "css/style.css", "js/app.js"):
        with pytest.raises(guard.ToolError, match="placeholder: No change saved"):
            tools["project_write"](dict(path=path, content=marker))
    assert not repo.ref()
    # real content that mentions the word, another kind of file, a long file: saved as written
    for path, text in (("js/app.js", "// TODO: sons\nconst score = 0;\n"), ("notes.md", marker),
                       ("histoire.html", "<h1>Histoire</h1>\n<p>placeholder</p>\n"), ("a.css", "a{color:red}")):
        assert placeholder_only(path, text) == ""


def test_the_write_in_parts_advice_never_leads_a_page_into_a_closed_append():
    # review 17/12/2026: « a first real part (working as it is…) », then « project_write and "append": true » first:
    # a working page ends with </body></html>, and every append after it is refused (PAGE_CLOSED). The advice names
    # project_edit first (it inserts before </body>), append second, and never asks a part to work on its own.
    from birds.canvas import work

    texts = {"PROTOCOL fr": work.PROTOCOL["fr"], "PROTOCOL en": work.PROTOCOL["en"], "CUT_WRITE": work.CUT_WRITE,
             "CUT_NOTE fr": work.CUT_NOTE["fr"], "CUT_NOTE en": work.CUT_NOTE["en"],
             "RETRY_HINTS": work.RETRY_HINTS["project_write"], "PLACEHOLDER": coderepair.PLACEHOLDER}
    for name, text in texts.items():
        at = text.index("partie réelle" if name.endswith("fr") else "real part")
        rest = text[at:]
        assert rest.index("project_edit") < rest.index("append"), name
        for said in ("working as it is", "real, working", "qui fonctionne", "working content"):
            assert said not in text, (name, said)
    # the route it names first works on a page closed at once; the second is refused with the first named
    closed = "<!doctype html><html><body><h1>Jeu</h1></body></html>\n"
    assert bad_append("index.html", closed, "<p>Suite</p>")[0] == "page_closed" and "project_edit" in coderepair.PAGE_CLOSED
