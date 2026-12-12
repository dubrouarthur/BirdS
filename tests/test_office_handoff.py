"""Local editor -> sealed work-docs MCP -> reopened OOXML. No model or cloud credentials.

Word and PowerPoint also exercise the web driver and the pinned CLI when BIRD_TEST_QWEN_CLI
is set. Excel uses a patch log in the chat. Its exported file is attached explicitly for MCP.
"""
import base64
import hashlib
import io
import json
import re
import subprocess
import uuid
from types import SimpleNamespace

import pytest
from docx import Document
from openpyxl import load_workbook
from pptx import Presentation

from birds.engine import execute, mcp_server, session, voice
from birds.web import office_delivery, office_turn
from birds.workshop import engine
from tests import test_atelier_qwen_cli as cli
from tests.test_atelier_qwen_cli import CLI, local_machine  # noqa: F401
from tests.test_deckcode import cfg  # noqa: F401
from tests.test_docx_round import _word
from tests.test_engine_execute import SECRET, fresh, world
from tests.test_native_office import PATH, client, encoded  # noqa: F401
from tests.test_native_slides import deck  # noqa: F401
from tests.test_office_turn_cli import office_driver  # noqa: F401
from tests.test_workbook_api import body


def manual(api, ext, slides):
    if ext == "xlsx":
        operations = [{"op": "set_values", "range": "Ventes!D4", "values": [["77"]]}]
        patch = api.post("/api/workbook/apply", json=body(patch={"ops": operations}))
        assert patch.status_code == 200 and patch.json()["version"] == 2
        exported = api.post("/api/workbook/export", json=body(patches=[patch.json()["patch"]]))
        assert exported.status_code == 200
        return base64.b64decode(body()["content"]), exported.content
    original = _word() if ext == "docx" else slides
    request = {"name": f"Bilan.{ext}", "data": encoded(original)}
    opened = api.post(PATH, json=request)
    assert opened.status_code == 200
    title = "Rénovation de l'école Jules Ferry" if ext == "docx" else "Titre"
    target = next(b for b in opened.json()["blocks"] if b.get("text") == title)
    change = {"id": target["id"], "text": "Projet Atlas 2024", "bold": True, "color": "#9C1740"}
    patch = {**request, "sha256": opened.json()["sha256"], "edits": [change]}
    result = api.post(PATH, json=patch)
    assert result.status_code == 200
    edited = base64.b64decode(result.json()["data"], validate=True)
    assert hashlib.sha256(edited).hexdigest() == result.json()["sha256"] != patch["sha256"]
    return original, edited


def request_for(ext, original, edited):
    name = f"Bilan-v2.{ext}"
    made = [{"turn": 1, "name": f"Bilan.{ext}", "content": encoded(original)},
            {"turn": 2, "name": name, "content": encoded(edited)}]
    if ext == "xlsx":
        return made, "Modifie le prix unitaire en Ventes!E4 pour le passer à 20.", {
            "op": "set_value", "id": "Ventes!E4", "value": 20}
    where = "Diapositive 2" if ext == "pptx" else "Page 1"
    prompt = (f"Modifie « {name} ».\n{where} — Remplace 2024 par 2026 dans le titre.\n"
              "Conserve le reste et fournis une nouvelle version modifiable.")
    return made, prompt, {"op": "replace_text", "find": "2024", "replace": "2026"}


def verify(ext, raw):
    stream = io.BytesIO(raw)
    if ext == "xlsx":
        wb = load_workbook(stream)
        sheet = wb["Ventes"]
        assert wb.sheetnames == ["Ventes", "Prix"]
        assert (sheet["D4"].value, sheet["E4"].value, sheet["F4"].value) == (77, 20, "=D4*E4")
        assert "Prix!" in sheet["G5"].value and sheet.freeze_panes == "A4"
        return
    if ext == "docx":
        doc = Document(stream)
        title = doc.paragraphs[0]
        assert doc.sections[0].header.paragraphs[0].text == "Mairie de Lyon — Service des bâtiments"
        assert doc.tables[0].cell(1, 1).text == "60 000 €" and len(doc.inline_shapes) == 1
        assert next(r for r in doc.paragraphs[3].runs if r.text == "100 000 euros").italic
    else:
        first, second = Presentation(stream).slides
        title = second.shapes.title.text_frame.paragraphs[0]
        assert first.notes_slide.notes_text_frame.text == "À conserver"
        assert first.shapes[0].text_frame.paragraphs[0].runs[-1].hyperlink.address == "https://example.org"
        assert first.shapes[1].image.ext == "png"
        assert tuple(first.shapes[2].chart.series[0].values) == (2, 3)
    assert title.text == "Projet Atlas 2026"
    assert title.runs[0].font.bold and str(title.runs[0].font.color.rgb) == "9C1740"


@pytest.mark.parametrize("ext", ["docx", "pptx", "xlsx"])
def test_editor_hands_off_exact_bytes_and_rejects_old_read(client, deck, ext):  # noqa: F811
    original, edited = manual(client, ext, deck)
    made, prompt, operation = request_for(ext, original, edited)
    name = made[-1]["name"]
    path = f".bird_made/0002/{name}"
    if ext != "xlsx":
        assert office_turn._revision(SimpleNamespace(made=made), prompt) == (path, edited)
        followup = "Remplace 2024 par 2026 dans le titre."
        assert office_turn._revision(SimpleNamespace(made=made[1:]), followup) == (path, edited)
        # An older branch or a second copy of the same version requires the full context.
        for other in (name, f"Bilan-v3.{ext}"):
            extra = dict(made[0], name=other, turn=3)
            assert office_turn._revision(SimpleNamespace(made=[*made, extra]), prompt) is None
    store, executor, token, record = world(["read_file"], prompt, mode="work-docs", web="off",
                                           context={"office_revision": path})
    execute.attach(store, record, path, edited)
    server = mcp_server.Server(store, session.token_key(SECRET), executor)

    def call(i, tool, args, *, error=False):
        msg = {"jsonrpc": "2.0", "id": i, "method": "tools/call", "params": {"name": tool, "arguments": args}}
        response = server.handle(json.dumps(msg).encode(), {"Authorization": f"Bearer {token}"})
        result = response.body["result"]
        assert result["isError"] is error, result["content"][0]["text"][:150]
        return result["content"][0]["text"]

    # A cached map from different bytes must not pass even with the expected version number.
    focus = {"pptx": {"slide": 2}, "xlsx": {"sheet": "Ventes", "range": "D4:F4"}}.get(ext, {})
    first = call(1, "read_attachment", {"path": name, **focus})
    if ext == "pptx":
        assert "[s2]" in first and "Projet Atlas 2024" in first and "À conserver" not in first
    elif ext == "xlsx":
        assert "[Ventes!D4] 77" in first and "=D4*E4" in first and "Prix!" not in first
    stale = "v2-" + hashlib.sha256(original).hexdigest()
    args = {"path": name, "operations": [operation], "base_revision": stale}
    assert "base_revision" in call(2, "edit_office_file", args, error=True)
    assert not office_delivery._read(store, fresh(store, token))[0]
    latest = call(3, "read_attachment", {"path": name})
    revision = re.search(r"base_revision=(v2-[a-f0-9]{64})", latest)[1]
    assert revision == "v2-" + hashlib.sha256(edited).hexdigest() and revision in first
    call(4, "edit_office_file", {**args, "base_revision": revision})
    files, _ = office_delivery._read(store, fresh(store, token))
    output = f"bird_out/Bilan-v3.{ext}"
    assert list(files) == [output]
    verify(ext, files[output])


@pytest.mark.skipif(not CLI, reason="set BIRD_TEST_QWEN_CLI to the pinned Qwen Code entry")
@pytest.mark.parametrize("ext", ["docx", "pptx"])
def test_real_cli_reopens_and_revises_the_api_result(client, deck, office_driver, ext):  # noqa: F811
    original, edited = manual(client, ext, deck)
    made, prompt, operation = request_for(ext, original, edited)
    name = made[-1]["name"]
    revision = "v2-" + hashlib.sha256(edited).hexdigest()
    focus = {"slide": 2} if ext == "pptx" else {}
    actions = [("mcp__bird__read_attachment", {"path": name, **focus}),
               ("mcp__bird__edit_office_file", {"path": name, "base_revision": revision, "operations": [operation]})]
    run, _, machine, workspace = office_driver(prompt, actions, "Année corrigée.", made=made)
    messages = str(machine.requests[1]["messages"])
    assert revision in messages and "Projet Atlas 2024" in messages
    if ext == "pptx":
        assert "[s2]" in messages and "[s1]" not in messages and "À conserver" not in messages
    assert run.files == [f"bird_out/Bilan-v3.{ext}"]
    verify(ext, (workspace / run.files[0]).read_bytes())


@pytest.mark.skipif(not CLI, reason="set BIRD_TEST_QWEN_CLI to the pinned Qwen Code entry")
def test_real_cli_with_explicit_workbook_export(tmp_path, client, local_machine):  # noqa: F811
    """Provision work-docs explicitly. This does not claim that chat routes workbook logs to the CLI."""
    original, edited = manual(client, "xlsx", None)
    made, prompt, operation = request_for("xlsx", original, edited)
    name = made[-1]["name"]
    path = f".bird_made/0002/{name}"
    turn, origin, mode = "sheet123", "https://relay.test", "work-docs"
    token, record = session.open_session(
        local_machine.db, cli.SECRET, owner=session.owner_key(cli.SECRET, "acct"), cid="c1", turn=turn, mode=mode,
        machine="m1", lang="fr", request=prompt, tools=["read_file"], web="off", context={"office_revision": path})
    execute.attach(local_machine.db, record, path, edited)
    relay_token = engine.turn_token(local_machine.gateway, secret=cli.SECRET, account="acct", machine_address="m1",
                                    turn=turn, mode=mode)
    read, edit = "mcp__bird__read_attachment", "mcp__bird__edit_office_file"
    mcp = {"url": origin + "/api/engine/mcp", "token": token}
    spec = {
        "turn": turn, "session": str(uuid.uuid4()), "relay": engine.relay_base(origin), "token": relay_token,
        "prompt": prompt, "model": engine.ALIAS, "max_wall": "90s",
        "system_prompt": voice.compose(mode, "fr", tools=[read, edit], web="off"),
        "settings": engine.settings(32768, web=False, profile="chat", mcp=mcp, voice_settings=voice.settings()),
    }
    home = tmp_path / "home"
    home.mkdir()
    (home / engine.TURN_FILE).write_text(json.dumps(spec))
    revision = "v2-" + hashlib.sha256(edited).hexdigest()
    local_machine.actions = [(read, {"path": name, "sheet": "Ventes", "range": "D4:F4"}),
                             (edit, {"path": name, "base_revision": revision, "operations": [operation]}), None]
    subprocess.run([tmp_path / "launch", engine.TURN_FILE], env={**local_machine.env, "HOME": str(home)},
                   cwd=home, timeout=100, check=True, capture_output=True)
    assert len(local_machine.requests) == 3 and revision in str(local_machine.requests[1]["messages"])
    result = str(local_machine.requests[1]["messages"][-1])
    assert "[Ventes!D4] 77" in result and "=D4*E4" in result and "Prix!" not in result
    row = session.authenticate(local_machine.db, session.token_key(cli.SECRET), token)
    files, _ = office_delivery._read(local_machine.db, row)
    assert list(files) == ["bird_out/Bilan-v3.xlsx"]
    verify("xlsx", files["bird_out/Bilan-v3.xlsx"])


@pytest.mark.parametrize("ext", ["docx", "pptx", "xlsx"])
def test_kept_workspace_prefers_manual_save_then_this_turns_output(tmp_path, client, deck, ext):  # noqa: F811
    from birds.harness import officetools
    from birds.harness.agent import Run
    from birds.harness.config import Config, Context
    from birds.harness.tools.files import read_file

    original, edited = manual(client, ext, deck)
    made, _, operation = request_for(ext, original, edited)
    bare, name = (entry["name"] for entry in made)
    old = tmp_path / "bird_out" / name
    source = tmp_path / ".bird_made" / "0002" / name
    for path, data in ((old, original), (source, edited)):
        path.parent.mkdir(parents=True)
        path.write_bytes(data)
    ctx = Context(config=Config(workspace=tmp_path, audit_file=None), http=None, lang="fr",
                  request="Modifie le prix." if ext == "xlsx" else "Passe le titre à 2026.")
    ctx.agent_first = True
    revision = "v2-" + hashlib.sha256(edited).hexdigest()
    for path in (bare, name):
        assert f"base_revision={revision}" in read_file({"path": path}, ctx)
    args = {"path": bare, "base_revision": revision, "operations": [operation]}
    officetools.edit(None, args, Run(lang="fr"), ctx)
    assert ctx.files == [f"bird_out/Bilan-v3.{ext}"]
    latest = tmp_path / ctx.files[0]
    verify(ext, latest.read_bytes())
    assert old.read_bytes() == original and source.read_bytes() == edited

    # Even a same-named browser copy must not mask a file just created in this turn.
    source.with_name(latest.name).write_bytes(original)
    current = "v3-" + hashlib.sha256(latest.read_bytes()).hexdigest()
    for path in (bare, latest.name):
        assert f"base_revision={current}" in read_file({"path": path}, ctx)
        assert officetools.resolve_for(ctx, path, write=True)[0] == latest
