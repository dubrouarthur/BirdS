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


def test_editor_attachment_survives_the_empty_workspace_check(tmp_path):
    """As served by /api/chat, only made[] from the browser, no new uploads."""
    import base64

    from birds.web import made

    made.write(tmp_path, [{"name": "budget.pptx", "turn": 1, "content": base64.b64encode(pptx_bytes())}])
    agent, llm = agent_for([
        call("read_file", path="budget.pptx"),
        call("edit_office_file", path="budget.pptx",
             operations=[{"op": "replace_text", "find": "Plants", "replace": "Operations"}]),
        "Complete.",
    ], tmp_path)
    run = agent.run(EN, lang="en")
    assert [s.tool for s in run.steps] == ["read_file", "edit_office_file"]
    assert not any(s.error for s in run.steps)
    assert "Insister sur le budget" in llm.prompts[1]
    assert "bird_out/budget-v2.pptx" in run.files


def test_previous_text_deliverables_are_not_treated_as_user_uploads(tmp_path):
    from birds.harness.tools import files
    from tests.test_office_edit_tools import ctx_for

    ctx = ctx_for(tmp_path)
    for n in (1, 2):
        folder = tmp_path / ".bird_made" / f"{n:04d}"
        folder.mkdir(parents=True)
        (folder / "report.txt").write_text(f"Draft {n}")
    assert files._workspace_names(ctx) == ["report.txt"]
    assert files.read_file({"path": "report.txt"}, ctx) == "Draft 2"
    assert not ctx.read_own
    (tmp_path / "report.txt").write_text("Upload")
    assert files.read_file({"path": "report.txt"}, ctx) == "Upload"
    assert ctx.read_own


def test_a_link_is_not_a_previous_delivery(tmp_path):
    from birds.harness.tools import files
    from tests.test_office_edit_tools import ctx_for

    ctx = ctx_for(tmp_path)
    root = tmp_path / ".bird_made"
    root.mkdir()
    folder = tmp_path / "internal"
    folder.mkdir()
    (folder / "report.txt").write_text("Not a deliverable")
    (root / "0001").symlink_to(folder, target_is_directory=True)
    assert files._workspace_names(ctx) == []
    assert files._attached(ctx, "report.txt") is None


def test_kept_workspace_reads_only_the_existing_office_family(tmp_path):
    out = tmp_path / "bird_out"
    out.mkdir()
    (out / "budget-v2.pptx").write_bytes(pptx_bytes())
    agent, llm = agent_for([call("read_file", path="budget.pptx", slide=3), "Complete."], tmp_path)
    run = agent.run("Review slide 3 of budget.pptx.", lang="en")
    assert [step.tool for step in run.steps] == ["read_file"] and not run.steps[0].error
    assert "base_revision=v2-" in llm.prompts[1] and "Insister sur le budget" in llm.prompts[1]
    for name in ("other.pptx", "budget-v3.pptx"):
        agent, llm = agent_for([call("read_file", path=name), "Missing."], tmp_path)
        run = agent.run("Review the presentation.", lang="en")
        assert not run.steps and "Insister sur le budget" not in llm.prompts[1]
