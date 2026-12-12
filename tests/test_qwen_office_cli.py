"""Opt-in work-docs through Qwen Code 0.29.9, the local MCP gateway and a real local Bird Runner.

Use BIRD_TEST_QWEN_CLI as in test_atelier_qwen_cli. Only the model responses are scripted.
The test provisions its own work-docs session. It does not enable Office on an Atelier code project.
"""

import io
import json
import subprocess
import uuid

import pytest
from docx import Document
from pptx import Presentation

from birds.engine import session, voice
from birds.harness import deckcode, doccode
from birds.workshop import engine
from tests.test_atelier_qwen_cli import CLI, SECRET, local_machine  # noqa: F401
from tests.test_deckcode import SCRIPT, cfg  # noqa: F401

pytestmark = pytest.mark.skipif(not CLI, reason="set BIRD_TEST_QWEN_CLI to the pinned Qwen Code entry")

NOTE = """from birddoc import Doc
d = Doc("Résultats du trimestre", kind="memo")
d.heading("Activité du T3 2026")
d.para("Le chiffre d'affaires atteint 2,4 M€, en hausse de 12 % sur un an.")
d.table(["Indicateur", "T3 2026"], [["Marge", "18 %"], ["Nouveaux clients", "3"]])
d.save()
"""


def test_qwen_office_mcp_creates_and_repairs_native_revision(tmp_path, local_machine, cfg, monkeypatch):  # noqa: F811
    monkeypatch.setenv("BIRD_DECK_NATIVE", "1")
    monkeypatch.setenv("BIRD_DOCS_NATIVE", "1")
    machine = local_machine
    machine.backend.config.update(runner_url=cfg.runner_url, runner_token=cfg.runner_token)
    home = tmp_path / "home"
    home.mkdir()
    turn, mode, origin = "office123", "work-docs", "https://relay.test"
    prompt = ("Présente les résultats du T3 2026. CA 2,4 M€ (+12 %), marge 18 %, 3 nouveaux clients. "
              "Fais ensuite une deuxième version avec un titre plus précis sur la deuxième diapositive. "
              "Ajoute une note Word avec un tableau de synthèse.")
    token, _ = session.open_session(
        machine.db, SECRET, owner=session.owner_key(SECRET, "acct"), cid="c1", turn=turn, mode=mode,
        machine="m1", lang="fr", request=prompt, tools=["make_slides", "make_document"], web="off",
    )
    relay_token = engine.turn_token(machine.gateway, secret=SECRET, account="acct", machine_address="m1",
                                    turn=turn, mode=mode)
    mcp = {"url": origin + "/api/engine/mcp", "token": token}
    deck = "mcp__bird__make_deck"
    word = "mcp__bird__make_word"
    spec = {
        "turn": turn, "session": str(uuid.uuid4()), "relay": engine.relay_base(origin), "token": relay_token,
        "prompt": prompt, "model": engine.ALIAS, "max_wall": "90s",
        "system_prompt": voice.compose(mode, "fr", tools=[deck, word], web="off"),
        "settings": engine.settings(32768, web=False, profile="chat", mcp=mcp, voice_settings=voice.settings()),
    }
    (home / engine.TURN_FILE).write_text(json.dumps(spec))
    name = "resultats-du-trimestre"
    # Force a real validation failure on v2, then fix the last script without
    # repeating the filename. The model must receive the diagnostic and MCP
    # must remember which original the corrected script belongs to.
    machine.actions = [
        (deck, {"code": SCRIPT}),
        (deck, {"path": name + ".pptx", "replace": [{"old": "Un trimestre record", "new": "Progression du CA"},
                                                    {"old": "d.cover(", "new": "d.cover(image='missing.jpg', "}]}),
        (deck, {"replace": [{"old": "image='missing.jpg', ", "new": ""}]}),
        (word, {"code": NOTE}),
        None,
    ]
    proc = subprocess.run([tmp_path / "launch", engine.TURN_FILE], env={**machine.env, "HOME": str(home)},
                          cwd=home, timeout=100, text=True, capture_output=True)
    assert proc.returncode == 0 and len(machine.requests) == 5, proc.stdout[-1200:]
    names = {t["function"]["name"] for t in machine.requests[0]["tools"]}
    assert {deck, word} <= names
    assert names.isdisjoint({"mcp__bird__make_slides", "mcp__bird__make_document", "mcp__bird__make_excel"})
    assert "image 'missing.jpg' is unknown" in str(machine.requests[2]["messages"][-1])
    rec = session.authenticate(machine.db, session.token_key(SECRET), token)
    files = rec["state"]["files"]
    assert set(files) == {f"bird_out/{name}.pptx", f"bird_out/{name}-v2.pptx", f"bird_out/{name}.docx"}
    note = machine.db.get_file(rec["owner"], rec["tid"], files[f"bird_out/{name}.docx"]["fkey"])
    assert "d.table(" in doccode.embedded(note)[0]
    assert any("18 %" in cell.text for table in Document(io.BytesIO(note)).tables
               for row in table.rows for cell in row.cells)
    for suffix, title in [("", "Un trimestre record"), ("-v2", "Progression du CA")]:
        entry = files[f"bird_out/{name}{suffix}.pptx"]
        data = machine.db.get_file(rec["owner"], rec["tid"], entry["fkey"])
        slides = Presentation(io.BytesIO(data)).slides
        assert slides[1].shapes.title.text == title
        assert len(slides) == 7 and any(shape.has_chart for shape in slides[3].shapes)
        assert title in deckcode.embedded(data)[0]
