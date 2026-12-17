"""The hosted 35B's reasoning in a work loop (production 17/12/2026, « jeu 3D de tondeuse »): the provider ignored the
template's thinking switch, the reasoning filled the whole output budget twice, the cut reasoning was then resumed as
if it were an answer, and every index.html the model sent after that was a marker (« ... », « doctype html> ») or a
page whose « < » were written « &lt; ». Five refused writes, then « stuck »."""

from __future__ import annotations

import json

import httpx
import pytest

from birds.canvas import work as workmod
from birds.canvas.coderepair import decode_entities, incomplete_html
from birds.harness import models
from tests.test_work_loop import SECRET, call, loop_for, project  # noqa: F401

OFF = {"_reasoning_off": models.REASONING_OFF}
PAGE = "<!doctype html>\n<html lang=\"fr\">\n<head><title>Tonte</title></head>\n<body><h1>Tonte</h1></body>\n</html>\n"


class Client:
    def __init__(self, spec, route):
        self.model_spec, self.route = spec, route


def test_the_switch_that_stops_the_reasoning_is_sent_only_on_the_hosted_route():
    assert models.reasoning_off_of(Client(models.BIRD_35B_FACTORY, "chat")) == OFF
    assert models.reasoning_off_of(Client(models.BIRD_35B_FACTORY, "raw")) == {}  # the template's own switch there
    assert models.reasoning_off_of(Client(models.BIRD_35B, "chat")) == {}  # its template switch is honoured
    assert models.reasoning_off_of(object()) == {}
    got = models.reasoning_off_of(Client(models.BIRD_35B_FACTORY, "chat"))
    assert got["_reasoning_off"] is models.REASONING_OFF  # recognised by identity on the wire (factory._provider_body)
    got.clear()  # a copy: one request never changes the table
    assert models.BIRD_35B_FACTORY.reasoning_off == OFF


class Hosted:
    """The hosted 35B as the loop sees it: the next scripted output, the body fields each generation carried."""

    def __init__(self, outputs, spec=models.BIRD_35B_FACTORY):
        self.outputs, self.prompts, self.extras = list(outputs), [], []
        self.model_spec, self.route = spec, "chat"

    def generate(self, prompt, max_tokens, stop=None, **kw):
        self.prompts.append(prompt)
        self.extras.append(dict(kw.get("extra") or {}))
        out = self.outputs.pop(0) if self.outputs else "Fini."
        text, finish = out if isinstance(out, tuple) else (out, "stop")
        return {"text": text, "completion_tokens": 20, "prompt_tokens": 100, "finish_reason": finish}


def hosted_loop(store, token, outputs, tmp_path, thinking, spec=models.BIRD_35B_FACTORY):
    loop, messages, _ = loop_for(store, token, [], tmp_path, policy=workmod.WorkPolicy(end_gates=0))
    llm = Hosted(outputs, spec)
    loop.agent.llm = llm
    loop.thinking = thinking
    return loop, messages, llm


WRITE = call("project_write", path="style.css", content="h1{color:red}\n", message="Style")


@pytest.mark.parametrize("thinking", [False, True])
def test_every_step_of_a_work_loop_goes_without_reasoning_on_the_hosted_route(project, tmp_path, thinking):  # noqa: F811
    store, token, repo = project
    assert models.work_reasoning(Client(models.BIRD_35B_FACTORY, "chat")) is False
    loop, messages, llm = hosted_loop(store, token, [WRITE, "Fini."], tmp_path, thinking)
    loop.run(messages)
    assert llm.extras and all(e.get("_reasoning_off") is models.REASONING_OFF for e in llm.extras)
    assert repo.files_at()["style.css"] == b"h1{color:red}\n"


def test_a_model_whose_reasoning_is_bounded_keeps_it_in_the_loop(project, tmp_path):  # noqa: F811
    store, token, repo = project
    assert models.work_reasoning(Client(models.BIRD_35B, "chat")) is True
    loop, messages, llm = hosted_loop(store, token, [WRITE, "Fini."], tmp_path, True, spec=models.BIRD_35B)
    loop.run(messages)
    assert all("_reasoning_off" not in e for e in llm.extras)


def test_a_reasoning_cut_by_the_limit_is_never_resumed_as_an_answer(project, tmp_path):  # noqa: F811
    store, token, repo = project
    draft = "<think>The user wants a 3D lawn-mowing game. Draft of index.html:\n<!doctype html>\n<html>\n<body>\n" * 40
    loop, messages, llm = hosted_loop(store, token, [
        (draft, "length"),
        call("project_write", path="index.html", content=PAGE, message="Page"),
        "Fini.",
    ], tmp_path, False)
    final = loop.run(messages)
    assert final.answer == "Fini."
    assert repo.files_at()["index.html"] == PAGE.encode()
    # the next step is a fresh one, without reasoning: never « resume exactly where it stops » on a draft
    assert workmod.CONTINUE["fr"][:40] not in llm.prompts[1]
    assert "lawn-mowing" not in llm.prompts[1]
    assert llm.extras[1]["_reasoning_off"] is models.REASONING_OFF


@pytest.mark.parametrize("sent", [
    '&lt;!doctype html>\n&lt;html lang="fr">&lt;body>&lt;h1>Tonte&lt;/h1>&lt;/body>&lt;/html>',
    '&lt;!doctype html&gt;\n&lt;html lang="fr"&gt;&lt;body&gt;&lt;h1&gt;Tonte&lt;/h1&gt;&lt;/body&gt;&lt;/html&gt;',
])
def test_a_page_whose_tags_arrive_escaped_is_saved_as_a_page(project, tmp_path, sent):  # noqa: F811
    store, token, repo = project
    loop, messages, llm = hosted_loop(store, token, [
        call("project_write", path="game.html", content=sent, message="Page"), "Fini."], tmp_path, False)
    loop.run(messages)
    saved = repo.files_at()["game.html"].decode()
    assert saved.startswith("<!doctype html>") and "<h1>Tonte</h1>" in saved and "&lt;" not in saved


@pytest.mark.parametrize(("text", "decoded"), [
    ('  &lt;div class="overlay" hidden>\n    &lt;p>Fin&lt;/p>\n  &lt;/div>', True),  # only « < » escaped
    ("&lt;!doctype html&gt;&lt;p&gt;x&lt;/p&gt;", True),
    ('<p>Écrivez &lt;b> pour du gras</p>', False),  # a real page that shows a tag as text: left as written
    ("placeholder", False),
    ("...", False),
])
def test_half_escaped_markup_is_decoded_and_real_markers_are_not(text, decoded):
    out, changed = decode_entities("index.html", text)
    assert changed is decoded
    if decoded:
        assert "&lt;" not in out and "<" in out
    else:
        assert out == text
    assert decode_entities("app.js", 'const tag = "&lt;div>";\n')[1] is False  # code: never on one entity
    assert incomplete_html("index.html", decode_entities("index.html", "...")[0])  # a marker is still refused


FACTORY = models.BIRD_35B_FACTORY
QUESTION = [{"role": "user", "content": "Bonjour"}]


def _ok(text="Bonjour."):
    return httpx.Response(200, json={"choices": [{"message": {"role": "assistant", "content": text},
                                                  "finish_reason": "stop"}],
                                     "usage": {"prompt_tokens": 9, "completion_tokens": 2}})


def provider(reply):
    """A synthetic router: ``reply(model, body)`` answers each request; every body sent is kept."""
    from birds.harness.factory import FactoryClient

    bodies = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        bodies.append(body)
        return reply(body["model"], body)

    return FactoryClient("synthetic", transport=httpx.MockTransport(handler)), bodies


def test_the_provider_client_turns_the_switch_into_effort_none_and_never_a_forged_one():
    llm, bodies = provider(lambda model, body: _ok())
    llm.chat(QUESTION, 64, extra=dict(OFF))
    llm.chat(QUESTION, 64, extra={"_reasoning_off": "reasoning-off-v1", "reasoning_effort": "none",
                                  "reasoning": {"enabled": False}})  # decoded JSON: never the switch
    llm.chat(QUESTION, 64)
    assert bodies[0]["reasoning_effort"] == "none"
    assert all("reasoning_effort" not in b and "reasoning" not in b and "_reasoning_off" not in b for b in bodies[1:])


def test_the_measured_providers_are_asked_first_and_the_next_one_answers_a_refusal():
    order = [f"{FACTORY.served}:{p}" for p in FACTORY.providers] + [FACTORY.served]
    assert FACTORY.providers and "makora" not in FACTORY.providers  # it answered with markers only (measure doc)

    def busy_then_ok(model, body):
        if model == order[0]:
            return httpx.Response(429, json={"error": "rate limited"})
        if model == order[1]:
            return httpx.Response(400, json={"error": {"message": f"The requested model '{FACTORY.served}' is not "
                                                       f"supported by provider 'x'.", "code": "model_not_supported"}})
        if model == order[2]:
            return httpx.Response(503, json={"error": "no capacity"})
        return _ok("Réponse.")

    llm, bodies = provider(busy_then_ok)
    assert llm.chat(QUESTION, 64)["text"] == "Réponse."
    assert [b["model"] for b in bodies] == order[:4]


def test_the_router_choice_comes_last_and_a_refusal_everywhere_is_an_error():
    from birds.harness.llm import EndpointError

    llm, bodies = provider(lambda model, body: httpx.Response(429, json={"error": "busy"}))
    with pytest.raises(EndpointError):
        llm.chat(QUESTION, 64)
    assert [b["model"] for b in bodies] == [f"{FACTORY.served}:{p}" for p in FACTORY.providers] + [FACTORY.served]


@pytest.mark.parametrize("status", [401, 402])
def test_a_refusal_that_another_provider_would_repeat_is_not_sent_again(status):
    from birds.harness.llm import EndpointError

    llm, bodies = provider(lambda model, body: httpx.Response(status, json={"error": "no"}))
    with pytest.raises(EndpointError):
        llm.chat(QUESTION, 64)
    assert len(bodies) == 1  # a key or credit problem is the same on every provider: one paid request at most


def test_a_generation_that_failed_after_its_first_words_is_never_sent_to_another_provider():
    from birds.harness.llm import EndpointError

    def half(model, body):
        events = [{"choices": [{"delta": {"content": "Bonj"}, "index": 0}]}, {"error": {"message": "upstream lost"}}]
        data = "".join(f"data: {json.dumps(e)}\n\n" for e in events)
        return httpx.Response(200, headers={"content-type": "text/event-stream"}, content=data.encode())

    llm, bodies = provider(half)
    with pytest.raises(EndpointError):
        llm.chat(QUESTION, 64)
    assert len(bodies) == 1


def test_a_provider_that_refuses_the_switch_still_answers():
    def refuse_effort(model, body):
        if "reasoning_effort" in body:
            return httpx.Response(400, json={"error": "Unrecognized request argument supplied: reasoning_effort"})
        return _ok()

    llm, bodies = provider(refuse_effort)
    assert llm.chat(QUESTION, 64, extra=dict(OFF))["text"] == "Bonjour."
    assert bodies[0]["reasoning_effort"] == "none" and "reasoning_effort" not in bodies[-1]
    assert bodies[-1]["model"] == bodies[0]["model"]  # the same provider, asked once more without the switch


LONG = ("Création de la structure HTML de base avec les trois colonnes du kanban, le formulaire d'ajout et les "
        "raccourcis clavier")


@pytest.mark.parametrize("tool", ["project_write", "project_edit"])
def test_a_long_commit_subject_is_shortened_never_a_refused_write(project, tmp_path, tool):  # noqa: F811
    from birds.canvas import commitmsg

    store, token, repo = project
    first = call("project_write", path="index.html", content=PAGE, message=LONG)
    edit = call("project_edit", path="index.html", edits=[{"old": "<h1>Tonte</h1>", "new": "<h1>Tonte !</h1>"}],
                message=LONG)
    steps = [first, edit, "Fini."] if tool == "project_edit" else [first, "Fini."]
    loop, messages, llm = hosted_loop(store, token, steps, tmp_path, False)
    run = loop.run(messages)
    assert not [m for m in run.messages if m["role"] == "tool" and "invalid arguments" in str(m.get("content"))]
    subject = repo.log()[0].subject
    assert subject.endswith("…") and len(subject) <= commitmsg.SUBJECT_MAX and subject.startswith("Création de la")
    assert ("<h1>Tonte !</h1>" in repo.files_at()["index.html"].decode()) is (tool == "project_edit")


def test_shorten_cuts_at_a_word_and_leaves_short_or_odd_values_alone():
    from birds.canvas import commitmsg

    assert commitmsg.shorten("Ajoute  la page\nde contact") == "Ajoute la page de contact"
    cut = commitmsg.shorten(LONG)
    assert len(cut) <= commitmsg.SUBJECT_MAX and cut.endswith("…") and not cut[:-1].endswith(" ")
    assert LONG.startswith(cut[:-1])
    assert commitmsg.shorten(None) is None and commitmsg.shorten(42) == 42
    assert commitmsg.check({"subject": commitmsg.shorten("x" * 80)}) == "X" + "x" * 70 + "…"
