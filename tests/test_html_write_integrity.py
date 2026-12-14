"""Simulated Qwen/XML and structured calls, local project only. No browser, provider or shell."""
import json
from types import SimpleNamespace

import pytest

from birds.canvas import gitrepo
from birds.harness import agentfirst, guard
from birds.harness.chatroute import ChatDeltas, call_text
from birds.parse import parse_step
from birds.web import codegit_tools, codegit_web
from birds.workshop.agent_tools import atelier_tools
from birds.workshop.workspace import Workspace
from tests.test_atelier_page import _accept
from tests.test_work_qwen import loop_for

PAGE = '<!DOCTYPE html>\n<html lang="fr"><body><h1>Forêt</h1></body></html>\n'
STUB = 'DOCTYPE html>'


@pytest.fixture
def project(tmp_path):
    store = codegit_web.Store(tmp_path / "objects", b"e" * 32)
    return store, *store.new("Expo", {"kind": "bird"})


def write(content):
    return call_text("project_write", dict(path="index.html", content=content, message="Ajoute l'accueil"))


def test_qwen_xml_and_json_stream_keep_all_the_html_even_with_literal_markers():
    xml = ('<tool_call><function name="write_file"><parameter name="file_path">index.html</parameter>'
           '<parameter name="content">\n' + PAGE + '\n</parameter></function></tool_call>')
    expected = {"name": "write_file", "arguments": {"file_path": "index.html", "content": PAGE}}
    assert parse_step(xml)[0]["tool_calls"] == [expected]
    html = PAGE.replace("<h1>", '<script>const tokens = ["</parameter>", "</function>", "</think>", '
                        '"<tool_call>", "<|im_end|>"];</script><h1>')
    stream = ChatDeltas(thinking=False)
    args = json.dumps({"file_path": "index.html", "content": html})
    for i, chunk in enumerate((args[:49], args[49:51], args[51:])):
        fn = {"arguments": chunk}
        if i == 0:
            fn["name"] = "write_file"
        assert not stream.feed({"choices": [{"delta": {"tool_calls": [{"index": 0, "function": fn}]}}]})
    parsed, broken = parse_step(stream.flush())
    assert not broken and parsed["tool_calls"] == [
        {"name": "write_file", "arguments": json.loads(args)}
    ]


def test_xml_source_tags_named_parameters_and_functions_do_not_truncate_a_file():
    source = "<functions><parameters><value>1</value></parameters></functions>"
    args = {"name": "example.xml", "content": source}
    parsed, broken = parse_step(call_text("write_file", args))
    assert not broken and parsed["tool_calls"] == [{"name": "write_file", "arguments": args}]


@pytest.mark.parametrize("suffix", [
    "<html><body>The rest fell outside the content parameter</body></html>",
    "<parameter=content>DOCTYPE html></parameter>",
    "<parameter=path>other.html</parameter>",
])
def test_bad_file_call_invalidates_the_batch_instead_of_running_a_prefix(suffix):
    xml = write(PAGE).replace("</function>", suffix + "</function>")
    parsed, broken = parse_step(call_text("project_read", {"path": "notes.txt"}) + xml)
    assert broken and not parsed["tool_calls"]


def test_unclosed_xml_does_not_authorise_an_incomplete_write():
    xml = ('<function=write_file><parameter=file_path>index.html</parameter>'
           '<parameter=content><!DOCTYPE html>\n<body>partial</function>')
    parsed, broken = parse_step(xml, truncated=True)
    assert broken and not parsed["tool_calls"]


@pytest.mark.parametrize("content", [STUB, "<!DOCTYPE html>", "<!doctype html", " \n  ", "\ufeff!DocType html>"])
def test_project_protects_new_files_and_last_good_version(project, content):
    store, token, repo = project
    tools = {t.name: t for t in codegit_tools.work_tools(store, token, lang="fr")}
    save = tools["project_write"].run
    with pytest.raises(guard.ToolError, match="incomplete_html"):
        save(dict(path="index.html", content=content))
    assert not repo.ref()
    save(dict(path="index.html", content=PAGE))
    head = repo.ref()
    with pytest.raises(guard.ToolError, match="incomplete_html"):
        save(dict(path="index.html", content=content))
    with pytest.raises(guard.ToolError, match="incomplete_html"):
        save(dict(path="index.html", content=STUB, append=True))
    with pytest.raises(guard.ToolError, match="incomplete_html"):
        tools["project_edit"].run(dict(path="index.html", edits=[{"old": PAGE, "new": content}]))
    assert repo.ref() == head and repo.files_at(None) == {"index.html": PAGE.encode()}
    save(dict(path="snippet.html", content="<h1>Bloc</h1>"))
    save(dict(path="snippet.html", content="<p>Suite</p>", append=True))
    save(dict(path="doctype.txt", content=STUB))
    assert repo.files_at(None)["snippet.html"] == b"<h1>Bloc</h1>\n<p>Suite</p>"


def test_qwen_tools_refuse_stub_before_creation_or_replacement(project):
    store, token, repo = project

    def offline():
        pytest.fail("No machine should be needed to write a file")

    ws = Workspace(offline, session="t" * 40, store=store, token=token, state={})
    tools = {t.name: t for t in atelier_tools(store, token, ws, lang="fr", state={}, live={}, arm="qwen")}
    with pytest.raises(guard.ToolError, match="incomplete_html"):
        tools["write_file"].run({"file_path": "index.html", "content": STUB})
    assert not repo.ref()
    tools["write_file"].run({"file_path": "index.html", "content": PAGE})
    head = repo.ref()
    with pytest.raises(guard.ToolError, match="incomplete_html"):
        tools["edit"].run({"file_path": "index.html", "old_string": PAGE, "new_string": STUB})
    assert repo.ref() == head and repo.files_at(None)["index.html"] == PAGE.encode()


def test_chat_write_and_edit_never_replace_the_last_download(tmp_path):
    ctx = SimpleNamespace(workspace=tmp_path, files=[], request="Crée une page")
    agentfirst._write(None, {"name": "index.html", "content": PAGE}, None, ctx)
    path, = ctx.files
    with pytest.raises(guard.ToolError, match="HTML body"):
        agentfirst._write(None, {"name": "index.html", "content": STUB}, None, ctx)
    with pytest.raises(guard.ToolError, match="HTML body"):
        agentfirst._edit(None, {"path": path, "old": PAGE, "new": STUB}, None, ctx)
    assert (tmp_path / path).read_text() == PAGE and ctx.files == [path]


def test_native_cli_harvest_never_commits_a_doctype_as_a_page(tmp_path):
    repo = gitrepo.Repo.init(tmp_path / "native.git")
    for content in (None, PAGE):
        if content:
            _accept(repo, content, "Garde la page dans un fichier unique")
        before = repo.ref()
        result = _accept(repo, STUB, "Crée la page")
        assert result.skipped == [{"path": "index.html", "why": "incomplete_html"}]
        assert result.resend == ["index.html"] and not result.sha and repo.ref() == before
        if before:
            assert repo.files_at(None) == {"index.html": PAGE.encode()}


def test_scripted_recovery_only_publishes_the_complete_rewrite(project, tmp_path):
    store, token, repo = project
    loop, msgs, llm = loop_for(store, token, [write(STUB), write(PAGE), "Page prête."], tmp_path)
    run = loop.run(msgs)
    assert run.steps[0].error and "incomplete_html" in llm.seen[1]["prompt"]
    assert len(repo.log()) == 1 and repo.files_at(None) == {"index.html": PAGE.encode()}


def test_loire_plan_keeps_a_page_when_the_model_replays_a_script_tail(project):
    from birds.canvas.work import todo_plan

    store, token, repo = project
    state = {}
    tools = {t.name: t.run for t in codegit_tools.work_tools(store, token, state=state)}
    tasks = ["Écrire index.html", "Écrire style.css", "Écrire script.js", "Vérifier la page"]
    tools["todo_write"]({"todos": [{"text": text, "status": "pending"} for text in tasks]})
    assert todo_plan(state["todos"], "fr")["items"][0]["status"] == "running"
    legacy = [{"text": tasks[0], "status": "completed"}]
    assert todo_plan(legacy, "fr")["done"] == 1
    tools["todo_write"]({"todos": legacy + [{"text": text, "status": "pending"} for text in tasks[1:]]})
    assert todo_plan(state["todos"], "fr")["done"] == 1
    path = "index.html"
    tail = "}\n  if (flag) s += flagAt(x);\n  return s;\n}\nfunction rect(x) {\n  return 'svg';\n}\n</script></html>"
    save = tools["project_write"]
    with pytest.raises(guard.ToolError, match="incomplete_html"):
        save(dict(path=path, content=tail))
    assert not repo.ref()
    save(dict(path=path, content=PAGE))
    head = repo.ref()
    for _ in range(2):
        with pytest.raises(guard.ToolError, match="keep_entry"):
            tools["project_delete"]({"paths": [path], "message": "Supprimer le fichier corrompu"})
        with pytest.raises(guard.ToolError, match="incomplete_html"):
            save(dict(path=path, content=tail))
    assert repo.ref() == head and repo.files_at(None)[path] == PAGE.encode()
    save(dict(path=path, content="<h1>Loire</h1><script>function name() {"))
    save(dict(path=path, content="const chateau = 'Amboise'; return chateau; }</script>", append=True))
    assert b"Amboise" in repo.files_at(None)[path]
    # Deleting a pre-existing file in a later task remains supported.
    later = {t.name: t.run for t in codegit_tools.work_tools(store, token)}
    later["project_delete"]({"paths": [path], "message": "Retirer le prototype"})
    assert not repo.files_at(None)


def test_empty_final_tree_cannot_be_reported_as_a_created_or_verified_site(project):
    from birds.web.canvas_work import summary

    store, token, repo = project
    state = {}
    tools = {t.name: t.run for t in codegit_tools.work_tools(store, token, state=state)}
    tools["project_write"]({"path": "test.html", "content": PAGE})
    state["last_page"] = {"checked": True, "ok": True, "head": repo.ref()}
    tools["project_delete"]({"paths": ["test.html"], "message": "Remove example"})
    receipt = summary(repo, state, SimpleNamespace(stop_reason="no_progress"), "fr")
    assert "Aucun fichier conservé" in receipt and "Aucune page à vérifier" in receipt
    assert "Projet créé" not in receipt and "sans erreur JavaScript" not in receipt
