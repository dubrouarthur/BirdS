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
