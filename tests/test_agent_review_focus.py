"""The UI's pinned review uses a smaller catalogue. All normal capabilities remain callable."""
import json

import pytest

from birds.harness import agentfirst
from birds.harness import reflexion as reflex
from tests.test_office_edit_tools import agent_for, call, docx_bytes, offered, pptx_bytes

FR = ("Modifie « rapport.docx ».\nPage 1 — Remplace Acme par Orion.\n"
      "Conserve le reste et fournis une nouvelle version modifiable.")
EN = ("Edit « budget.pptx ».\nSlide 3 — Change Plants to Operations.\n"
      "Preserve the rest and return a new editable version.")
RUNNER = {"runner_url": "http://runner.test", "runner_token": "fixture"}


@pytest.mark.parametrize(("req", "file", "fixture", "native"), [
    (FR, "rapport.docx", docx_bytes, "make_word"),
    (EN, "budget.pptx", pptx_bytes, "make_deck"),
])
def test_review_offers_native_editor_and_keeps_stable_prefix(tmp_path, req, file, fixture, native, monkeypatch):
    (tmp_path / file).write_bytes(fixture())
    monkeypatch.setattr(reflex, "decide", lambda *a, **kw: pytest.fail("unnecessary Auto call"))
    agent, llm = agent_for([call("read_file", path=file), "OK."], tmp_path, **RUNNER)
    run = agent.run(req, reflexion="auto")
    assert run.reflexion["decide"]["why"] == "office_review"
    names = offered(llm)
    assert {"read_file", "edit_office_file", "run_office_script", native, "search_tools"} <= set(names)
    assert not ({"make_deck", "make_word", "make_excel"} - {native}) & set(names)
    assert offered(llm, 1) == names
    assert run.steps[0].tool == "read_file" and not run.steps[0].error


@pytest.mark.parametrize("first", [
    call("search_tools", query="make_excel"), call("read_file", path="absent.docx"),
])
def test_reviews_automatically_recover_the_catalogue(tmp_path, first):
    (tmp_path / "rapport.docx").write_bytes(docx_bytes())
    agent, llm = agent_for([first, "OK."], tmp_path, **RUNNER)
    agent.run(FR)
    assert "make_excel" not in offered(llm)
    assert "make_excel" in offered(llm, 1)
    if "search_tools" in first:
        assert "make_excel" in str(json.loads(llm.prompts[1])["messages"][-1])


def test_mixed_requests_and_missing_sources_keep_everything(tmp_path):
    (tmp_path / "other.docx").write_bytes(docx_bytes())
    for req, attached in [(FR, False), (FR.replace("rapport", "other"), True),
                          ("Fais aussi un classeur.\n" + FR.replace("rapport", "other"), False),
                          (FR.replace("rapport", "other") + "\nFais aussi un classeur.", False)]:
        agent, llm = agent_for(["OK."], tmp_path, **RUNNER)
        agent.run(req, attached=attached)
        assert {"make_excel", "make_deck", "make_word"} <= set(offered(llm))


def test_review_does_not_override_deliberate_thinking_or_complex_auto(tmp_path, monkeypatch):
    (tmp_path / "rapport.docx").write_bytes(docx_bytes())
    called = []

    def selector(*args, **kw):
        called.append(args[2])
        return reflex.Choice("faucon", "model")

    monkeypatch.setattr(reflex, "decide", selector)
    for note in ["Vérifie les ventes puis réécris la synthèse.", "Remplace Acme par Orion.\nPage 2 — Mets à jour le total."]:
        req = FR.replace("Remplace Acme par Orion.", note)
        assert not agentfirst.simple_review(req)
        agent, llm = agent_for(["OK."], tmp_path, **RUNNER)
        agent.run(req, reflexion="auto")
        assert called[-1] == req
    agent, llm = agent_for(["OK."], tmp_path, **RUNNER)
    run = agent.run(FR, reflexion="faucon")
    assert len(called) == 2 and run.reflexion["decide"]["source"] == "user"
