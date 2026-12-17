"""The chat route (native tool calls): a call cut by the output limit reaches the work loop.

The provider's parser holds the unfinished call, so the text of the generation shows none: before 17/12/2026 the
loop saw an empty generation (« étapes sans résultat », then « La génération s'est interrompue ») instead of telling
the model to write the file in parts. Scripted model, local project: no provider, no browser.
"""
import json

import pytest

from birds.canvas import work as workmod
from birds.harness.chatroute import ChatDeltas
from birds.web import codegit_web
from tests.test_work_qwen import SECRET, Model, call, loop_for, results


class Native(Model):
    """The scripted model, with the extra fields of a chat-route generation (a dict item is returned as it is)."""

    def generate(self, prompt, max_tokens, stop=None, **kw):
        if self.texts and isinstance(self.texts[0], dict):
            item = self.texts.pop(0)
            self.seen.append({"prompt": str(prompt), "tokens": len(prompt) // 3, "max_tokens": max_tokens})
            return {"text": "", "completion_tokens": 8192, "prompt_tokens": 100, **item}
        return super().generate(prompt, max_tokens, stop, **kw)


@pytest.fixture
def project(tmp_path):
    store = codegit_web.Store(tmp_path / "p", SECRET)
    token, repo = store.new("Loire", {"kind": "zip"})
    repo.commit({"README.md": b"# Loire\n"}, "Importe")
    return store, token, repo


def run_with(project, tmp_path, texts):
    store, token, repo = project
    loop, msgs, llm = loop_for(store, token, [], tmp_path)
    native = Native(texts)
    loop.agent.llm = native
    return loop.run(msgs), native, repo


def feed(stream, name, args, finish=None):
    fn = {"arguments": args, **({"name": name} if name else {})}
    choice = {"delta": {"tool_calls": [{"index": 0, "function": fn}]}}
    if finish:
        choice["finish_reason"] = finish
    stream.feed({"choices": [choice]})


def test_the_stream_names_the_call_the_limit_cut_and_its_path():
    stream = ChatDeltas(thinking=False)
    feed(stream, "project_write", '{"path": "index.html", "cont')
    feed(stream, "", 'ent": "<!DOCTYPE html>\\n<html lang=\\"fr\\">', finish="length")
    assert stream.flush() == "" and stream.incomplete_calls
    assert stream.cut == {"name": "project_write", "path": "index.html"}
    # the path itself was cut: the name only, never a guess
    stream = ChatDeltas(thinking=False)
    feed(stream, "project_write", '{"path": "pages/cham', finish="length")
    stream.flush()
    assert stream.cut == {"name": "project_write", "path": ""}
    # a batch that ended by itself is whole: nothing is cut
    stream = ChatDeltas(thinking=False)
    feed(stream, "project_read", json.dumps({"path": "a.js"}), finish="tool_calls")
    assert "project_read" in stream.flush() and stream.cut is None and not stream.incomplete_calls


def test_a_native_write_cut_by_the_limit_is_answered_like_a_cut_read_in_the_text(project, tmp_path):
    cut = {"finish_reason": "length", "incomplete_tool_batch": True,
           "cut_call": {"name": "project_write", "path": "index.html"}}
    page = "<!doctype html><html><body><h1>Loire</h1></body></html>\n"
    run, llm, repo = run_with(project, tmp_path, [
        cut, call("project_write", path="index.html", content=page, message="Squelette"), "La page est écrite."])
    first = results(run)[0]
    assert first.startswith("Not executed") and "output limit (8192 tokens)" in first and "for index.html" in first
    assert "first real part" in first and '"append": true' in first
    assert repo.files_at()["index.html"] == page.encode() and run.stop_reason == "answer"
    assert run.report["work"]["cut_calls"] == 1 and len(llm.seen) == 3


def test_a_cut_without_a_readable_name_is_told_in_a_note_and_nothing_runs(project, tmp_path):
    cut = {"finish_reason": "length", "incomplete_tool_batch": True, "cut_call": {"name": "", "path": ""}}
    run, llm, repo = run_with(project, tmp_path, [cut, "Fait."])
    notes = [m["content"] for m in run.messages if m["role"] == "user" and workmod.HARNESS_OPEN in m["content"]]
    assert "limite de sortie" in notes[0] and run.answer == "Fait." and "index.html" not in repo.files_at()


def test_a_malformed_native_batch_that_was_not_cut_is_said_as_malformed(project, tmp_path):
    bad = {"finish_reason": "stop", "incomplete_tool_batch": True}
    run, llm, repo = run_with(project, tmp_path, [bad, call("project_read", path="README.md"), "Lu."])
    notes = [m["content"] for m in run.messages if m["role"] == "user" and workmod.HARNESS_OPEN in m["content"]]
    assert notes and workmod.MALFORMED["fr"] in notes[0]
    assert run.answer == "Lu." and run.report["work"]["malformed_calls"] == 1


# A provider can end a call cut by the output limit with « tool_calls » (or « stop »), not « length »: on the HF router,
# primeintellect, deepinfra and nextbit sent the JSON prefix of project_write's arguments and « tool_calls » at 600 of
# 600 tokens (featherless-ai said « length »; measured 17/12/2026). Read as a malformed call, the model sent the same
# long script.js again, three times, then nothing: production, the lawnmower game, « La génération s'est interrompue
# sans réponse exploitable », index.html and style.css written, script.js never.
@pytest.mark.parametrize("finish", ["tool_calls", "stop", None])
def test_a_call_cut_by_the_limit_is_a_cut_whatever_the_provider_says(finish):
    stream = ChatDeltas(thinking=False)
    feed(stream, "project_write", '{"path": "script.js", "message": "Jeu", "content": "// Tondeuse\\nconst scene')
    feed(stream, "", ' = new THREE.Scene();\\nfunction mow(', finish=finish)
    assert stream.flush() == "" and stream.incomplete_calls and stream.finish == "length"
    assert stream.cut == {"name": "project_write", "path": "script.js"}


def test_a_closed_but_broken_call_stays_malformed_unless_every_token_was_spent():
    broken = '{"path": "a.js", "content": "x\\q"}'  # a bad escape: closed, never parsed
    stream = ChatDeltas(thinking=False)
    feed(stream, "project_write", broken, finish="tool_calls")
    assert stream.flush() == "" and stream.incomplete_calls and stream.cut is None and stream.finish == "tool_calls"
    stream = ChatDeltas(thinking=False)
    stream.at_limit = True  # the usage says the output used all of max_tokens: the limit cut it
    feed(stream, "project_write", broken, finish="tool_calls")
    assert stream.flush() == "" and stream.cut == {"name": "project_write", "path": "a.js"}


@pytest.mark.parametrize("text,cut", [
    ('{"a": "x', True), ('{"a": [1, 2', True), ('{"a": "x\\"', True), ('{"a": tr', True), ('{"a": {"b": 1}', True),
    ('{"a": 1}', False), ('{"a": "}"}', False), ('{"a": 1}}', False), ("", False), ('{"a": "x\\q"}', False),
])
def test_unclosed_json(text, cut):
    from birds.harness.chatroute import unclosed_json

    assert unclosed_json(text) is cut


def test_the_client_reports_a_call_the_limit_cut_as_length_with_its_name_and_path():
    import httpx

    from birds.harness import chatroute, llm

    def event(**obj):
        return b"data: " + json.dumps(obj).encode() + b"\n\n"

    def tool(args, name=None, finish=None):
        fn = {"arguments": args, **({"name": name} if name else {})}
        return event(choices=[{"delta": {"tool_calls": [{"index": 0, "function": fn}]}, "finish_reason": finish}])

    chunks = [tool('{"path": "script.js", "content": "const a', name="project_write"),
              tool(' = 1;\\nconst b', finish="tool_calls"),
              event(choices=[], usage={"prompt_tokens": 900, "completion_tokens": 500}), b"data: [DONE]\n\n"]

    def serve(request):
        return httpx.Response(200, headers={"content-type": "text/event-stream"}, content=b"".join(chunks))

    client = llm.CompletionsClient("https://test.invalid/v1", "test", timeout=60, transport=httpx.MockTransport(serve))
    with client.http:
        out = client.generate("site", 500, llm.STOP, _convert=lambda: chatroute.ChatDeltas(False))
    assert out["finish_reason"] == "length" and out["incomplete_tool_batch"]
    assert out["cut_call"] == {"name": "project_write", "path": "script.js"} and "project_write" not in out["text"]
    # a whole call that ended by itself stays a call, and « tool_calls » is read as the end of the generation
    chunks[1] = tool(' = 1;"}', finish="tool_calls")
    chunks[2] = event(choices=[], usage={"prompt_tokens": 900, "completion_tokens": 20})
    client = llm.CompletionsClient("https://test.invalid/v1", "test", timeout=60, transport=httpx.MockTransport(serve))
    with client.http:
        out = client.generate("site", 500, llm.STOP, _convert=lambda: chatroute.ChatDeltas(False))
    assert out["finish_reason"] == "stop" and "cut_call" not in out and "project_write" in out["text"]
