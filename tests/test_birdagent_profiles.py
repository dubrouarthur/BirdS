"""The same Office requests, model and files through both tool profiles of BirdAgent."""
import pytest
from docx import Document

from birds.agent_cli import OFFICE
from birds.harness import officetools
from tests.test_office_edit_tools import agent_for, call, docx_bytes, offered


@pytest.mark.parametrize("compact", [False, True], ids=["hosted", "installed"])
def test_profile_preserves_the_latest_revision_and_reports_only_checked_changes(tmp_path, monkeypatch, compact):
    monkeypatch.delenv("BIRD_AGENT_FIRST", raising=False)
    monkeypatch.setenv("BIRD_AGENT_DEFER", "1")
    monkeypatch.setattr(officetools, "unsupported", lambda agent, content, said, deadline=None: [2])
    original = docx_bytes()
    source = tmp_path / "rapport.docx"
    source.write_bytes(original)
    profile = {"compact_office": True, "allowed_tools": OFFICE} if compact else {}
    for number, old, new in [(2, "Acme", "Orion"), (3, "2026", "2027")]:
        agent, llm = agent_for([
            call("read_file", path=source.name),
            call("edit_office_file", path=source.name,
                 operations=[{"op": "replace_text", "find": old, "replace": new}]),
            f"{old} est remplacé par {new}. J’ai aussi ajouté un graphique.",
        ], tmp_path, **profile)
        result = agent.run(f"Remplace {old} par {new} dans rapport.docx")
        assert result.files == [f"bird_out/rapport-v{number}.docx"]
        assert not any(step.error for step in result.steps)
        assert result.office_check == {"checked": True, "kept": 1, "removed": 1}
        assert "graphique" not in result.answer
        if compact:
            assert {"edit_office_file", "read_file"} <= set(offered(llm)) <= set(OFFICE)
        assert source.read_bytes() == original
    for v, year in [(2, "2026"), (3, "2027")]:
        doc = Document(tmp_path / "bird_out" / f"rapport-v{v}.docx")
        assert doc.paragraphs[0].text == "Rapport Orion " + year
        assert doc.paragraphs[0].style.name == "Title"
        assert doc.tables[0].cell(1, 1).text == "120"


@pytest.mark.parametrize("tools", [("read_file",), ("edit_office_file",), ()])
def test_compact_never_adds_file_access_implicitly(tmp_path, monkeypatch, tools):
    monkeypatch.delenv("BIRD_AGENT_FIRST", raising=False)
    (tmp_path / "rapport.docx").write_bytes(docx_bytes())
    agent, llm = agent_for(["Bonjour."], tmp_path, compact_office=True, allowed_tools=tools)
    agent.run("Quels outils puis-je utiliser pour mon rapport.docx ?")
    assert set(offered(llm)) <= {"read_file"} & set(tools)
