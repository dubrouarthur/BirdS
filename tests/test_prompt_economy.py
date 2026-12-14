"""Measure the actual hosted request shape with the default web notebook, no external inference."""
import json
from types import SimpleNamespace

import pytest

from birds.harness.agent import Agent
from birds.harness.config import Config
from birds.harness.models import BIRD_35B_FACTORY, BIRD_35B_FAST, ModelTemplate, template_of
from birds.harness.template import TemplateTokenizer
from birds.web import atelier_turn, notes_web, translate_turn
from birds.web.backends import prepare_turn


@pytest.mark.parametrize("profile", [BIRD_35B_FAST, BIRD_35B_FACTORY])
@pytest.mark.parametrize("level", ["auto", "albatros"])
def test_opening_with_web_notebook_and_native_tools(tmp_path, profile, level, monkeypatch):
    for key in ("BIRD_DECK_NATIVE", "BIRD_DOCS_NATIVE", "BIRD_AGENT_FIRST"):
        monkeypatch.setenv(key, "1")
    requests = []

    class Model:
        def generate(self, prompt, *args, **kw):
            requests.append(prompt.chat)
            return {"text": "OK</think>Bonjour !" if level != "auto" else "Bonjour !",
                    "prompt_tokens": 112, "completion_tokens": 3, "finish_reason": "stop"}

    def send(text, *, history=None, attached=False):
        system, _, raw, _ = prepare_turn([{"role": "user", "content": text}], "fr", "fr", [], [], 12000, 6000)
        notebook = notes_web.bind({"scope": "conversation", "items": {}})
        cfg = Config(workspace=tmp_path, audit_file=None, runner_url="https://runner.invalid",
                     runner_token="fixture", **profile.config())
        template = ModelTemplate(TemplateTokenizer(), profile, own=template_of(profile))
        agent = Agent(Model(), template, cfg, search=object(), extras=notebook.extras)
        agent._canvas_ok = True
        return agent.run(raw, lang="fr", history=history, system=system+"\nRéponds en français.",
                         reflexion=level, request_text=text, attached=attached)

    run = send("salut")
    assert len(requests) == 1 and not requests[0]["tools"] and not run.steps
    assert run.reflexion["level"] == ("colibri" if level == "auto" else level)
    msg = requests[0]["messages"]
    assert msg[-1]["content"] == "salut" and "Réponds en français." in msg[0]["content"]
    assert profile.identity["fr"] in msg[0]["content"] and len(msg[0]["content"]) < 900
    assert "make_deck" not in json.dumps(msg)
    if level == "auto":
        return
    for words, opts in [("Salut, rédige une lettre.", {}), ("Bonjour", {"attached": True}),
                        ("OK", {"history": [{"role": "user", "content": "Mon fichier"},
                                            {"role": "assistant", "content": "Je le vérifie ?"}]})]:
        n = len(requests)
        send(words, **opts)
        assert {"notes", "web_search"} <= {t["function"]["name"] for t in requests[n]["tools"]}


@pytest.mark.parametrize("counts", [{"requests": 1}, {"prompt": 5, "completion": 2, "cached": 10}])
def test_incomplete_relay_or_translation_is_never_an_exact_zero(counts, monkeypatch):
    run = SimpleNamespace(usage=[], report={})
    atelier_turn.record_usage(run, counts)
    assert run.report["tokens_exact"] is False
    run = SimpleNamespace(usage=[], report={})
    llm = SimpleNamespace(chat=lambda *a, **k: {"text": '{"a":"Revenue"}', "completion_tokens": 3})
    monkeypatch.setattr(translate_turn.router, "structured_kind", lambda *a, **kw: "")
    agent = SimpleNamespace(llm=llm, cfg=SimpleNamespace())
    ctx = SimpleNamespace(deadline=float("inf"), cancel=None, check=lambda: None)
    assert translate_turn._translate(agent, ctx, run, {"a": "Recettes"}, "English") == {"a": "Revenue"}
    assert run.report["tokens_exact"] is False and run.report["completion_tokens"] == 3
