"""The public 35B chat profile, with synthetic responses at the HTTP boundary."""
import json

import httpx
import pytest
from fastapi.testclient import TestClient

from birds.harness import models
from birds.harness.factory import FactoryClient
from birds.harness.template import TemplateTokenizer
from birds.render import prompt
from tests.test_factory_transport import FACTORY, NOTICE
from tests.test_models import _app, _backend, _sse, _Up

ASK = "Crée un mini-site sur les châteaux de la Loire"
SPEC = models.BIRD_35B_FACTORY
HTML = "```html index.html\n<!doctype html><html lang='fr'><style>h1{color:navy}</style>" \
       "<main><h1>Les châteaux de la Loire</h1></main></html>\n```"


def tokenizer():
    return models.tokenizer_for(TemplateTokenizer(), SPEC, own=models.template_of(SPEC))


def service(responses):
    calls = []

    def respond(req):
        calls.append(json.loads(req.content))
        d, finish = responses[min(len(calls), len(responses)) - 1]
        parts = [{"reasoning_content": "NEVER_SHOW"}, d]
        events = [{"choices": [{"delta": x}]} for x in parts]
        events += [{"choices": [{"delta": {}, "finish_reason": finish}]},
                   {"choices": [], "usage": {"prompt_tokens": 70, "completion_tokens": 8192 if finish == "length" else 33}}]
        text = "".join("data: " + json.dumps(e) + "\n\n" for e in events) + "data: [DONE]\n\n"
        return httpx.Response(200, headers={"content-type": "text/event-stream"}, text=text)

    return FactoryClient("synthetic", transport=httpx.MockTransport(respond)), calls


@pytest.mark.parametrize("finish", ["length", "stop"])
def test_visible_page_is_never_thinking_even_past_the_character_budget(finish):
    llm, calls = service([({"content": HTML}, finish)])
    rendered = prompt(tokenizer(), [{"role": "user", "content": ASK}], [], True)
    pieces = []
    out = llm.generate(rendered + "", 8192, [], think_limit=48, on_token=pieces.append)
    assert out["text"] == "".join(pieces)
    assert out["text"].split("</think>") == ["", HTML]
    assert out["finish_reason"] == finish and "NEVER_SHOW" not in out["text"]
    assert len(calls) == 1 and "chat_template_kwargs" not in calls[0]
    assert llm.generate(rendered + "closed</think>", 8192, [])["text"] == HTML


@pytest.mark.parametrize("full", [False, True])
def test_live_profile_turn_hands_a_site_to_canvas_and_delivers_the_first_answer(monkeypatch, full):
    from birds.canvas import codekit
    from birds.web import codegit_web

    monkeypatch.setattr(codekit, 'decide', lambda *a, **k: codekit.Picked())
    monkeypatch.setenv("BIRD_NEXTSTEPS", "off")
    action = {"index": 0, "type": "function", "id": "create",
              "function": {"name": "create_in_canvas", "arguments": json.dumps({"kind": "code", "request": ASK})}}
    from birds.canvas.gitrepo import GitError

    reservations = []

    class Full:
        def new(self, *args, **kwargs):
            reservations.append(True)
            raise GitError("quota")

    outputs = [({"tool_calls": [action]}, "tool_calls")]
    if full:
        outputs.append(({"reasoning_content": "NEVER_SHOW"}, "length"))
    llm, calls = service([*outputs, ({"content": HTML}, "stop")])
    app, _, _ = _app(False)
    hosted = app.state.hosted
    hosted.extra[FACTORY] = _backend(llm, FACTORY, tokenizer())
    hosted.extra[FACTORY].config.update(SPEC.config())
    hosted.extra[FACTORY].config.update(router='regex', allowed_tools=('create_in_canvas',))
    hosted.status[FACTORY] = _Up("ready")
    hosted.status[models.DEFAULT] = _Up("down")
    hosted.switch.set([FACTORY])
    with TestClient(app) as c:
        monkeypatch.setattr(codegit_web, "STORE", Full() if full else None)
        res = c.post("/api/chat", json={"messages": [{"role": "user", "content": ASK}],
                                        "lang": "fr", "reflexion": "faucon"}, headers=NOTICE)
    assert res.status_code == 200 and "NEVER_SHOW" not in res.text
    events = _sse(res)
    files = [f for e in events if e.get("phase") == "final" and e["type"] == "canvas"
             for f in e["doc"]["code"]["files"]]
    assert len(files) == 1 and "navy" in files[0]["text"], [e["type"] for e in events]
    assert len(calls) == (3 if full else 2)
    if full:
        assert reservations == [True]
        assert "Budget de réflexion atteint" not in res.text
        assert "espace de projets est plein" in res.text
        assert ASK in json.dumps(calls[-1], ensure_ascii=False)
        assert not any(e.get("project") for e in events if e["type"] == "canvas")
