"""Opt-in work-docs from the web driver to the chat attachment, through Qwen Code 0.29.9.

Use the local CLI from test_atelier_qwen_cli. A scripted SSE model, fake VM and in-memory
store exercise the real launcher, relay, MCP server, Office Runner and output serializer.
"""

import base64
import hashlib
import io
import json
import threading
import time
from dataclasses import replace
from types import SimpleNamespace

import httpx
import pytest
from docx import Document
from pptx import Presentation
from starlette.requests import Request

from birds.harness import deckcode, doccode
from birds.harness.agent import Agent
from birds.web import accounts, atelier_turn, backends, canvas_web, delivery_previews, workspace_access
from birds.web.studio import identity
from tests import test_atelier_qwen_cli as cli
from tests.test_atelier_plan import _tasks
from tests.test_atelier_qwen_cli import local_machine  # noqa: F401
from tests.test_deckcode import SCRIPT, cfg  # noqa: F401
from tests.test_qwen_office_cli import NOTE

pytestmark = pytest.mark.skipif(not cli.CLI, reason="set BIRD_TEST_QWEN_CLI to the pinned Qwen Code entry")

INTERIM = "Je prépare le fichier et je vérifierai la marge."
FINAL = "Voici le fichier. La marge de 18 % correspond à 432 000 €."


def _narrated(stream, final):
    """Include a pre-tool promise in the upstream model response, then a different final answer."""

    def reply(request, number, action):
        for line in stream(request, number, action):
            if line.startswith(b"data: {"):
                event = json.loads(line[5:])
                for choice in event["choices"]:
                    delta = choice["delta"]
                    if delta.get("role") == "assistant":
                        delta["content"] = INTERIM if action else final
                line = b"data: " + json.dumps(event).encode()
            yield line

    return reply


@pytest.fixture
def office_driver(tmp_path, local_machine, cfg, monkeypatch):  # noqa: F811
    from birds.web import office_turn

    machine = local_machine
    _, _, settings, _, _, _ = cli._isolated_project(machine, monkeypatch)
    monkeypatch.setenv("BIRD_DECK_NATIVE", "1")
    monkeypatch.setenv("BIRD_DOCS_NATIVE", "1")
    machine.backend.config.update(runner_url=cfg.runner_url, runner_token=cfg.runner_token)
    machine.home = tmp_path / "machine"
    machine.home.mkdir()
    workspace = tmp_path / "chat"
    workspace.mkdir()
    config = replace(
        cfg,
        workspace=workspace,
        agent_first=True,
        runner_ask=False,
        allowed_tools=("calculator", "make_slides", "make_document", "read_file"),
    )
    # Simulate the account already resolved by middleware. Keep identity lookup, access gates
    # and binding of the Office capability to the signed-in account on their actual web path.
    member = accounts.Member(id=cli.ALICE, email="member@example.org", tier="free")
    settings.admin_emails = {"admin@example.org"}
    state = SimpleNamespace(
        account_of=lambda _: member, engine_relay=lambda: machine.gateway, engine={"store": machine.db}
    )
    web_request = Request({"type": "http", "method": "POST", "path": "/api/chat", "app": SimpleNamespace(state=state)})
    user = identity.current(web_request)
    assert user.signed_in and user.user_id == cli.ALICE and user.tier == "free"
    assert user.email == member.email and user.email.lower() not in settings.admin_emails
    monkeypatch.setenv("BIRD_ATELIER", "1")
    monkeypatch.setenv("BIRD_ATELIER_RAILWAY_ENVIRONMENT", atelier_turn.ENVIRONMENT)
    monkeypatch.setenv("BIRD_ENGINE_MODES", "atelier,work-docs:owner")
    grant = workspace_access.Grant(cli.ALICE, "plus")
    restricted = atelier_turn.bind(web_request, settings, grant=grant)
    assert callable(restricted) and not hasattr(restricted, "office")
    monkeypatch.setenv("BIRD_ENGINE_MODES", "atelier,work-docs")
    original = office_turn.OfficeWorkspace
    with httpx.Client(transport=httpx.MockTransport(lambda req: cli.local_request(machine, req))) as client:

        def local_workspace(*args, **kwargs):
            ws = original(*args, **kwargs)
            ws._client = client
            return ws

        monkeypatch.setattr(office_turn, "OfficeWorkspace", local_workspace)
        llm = SimpleNamespace(generate=lambda *a, **kw: pytest.fail("unexpected classic generation"))
        agent = Agent(llm, None, config, http=client, search=False)

        def invoke(prompt, actions, final=FINAL, made=None):
            machine.actions = [*actions, None]
            monkeypatch.setattr(cli, "stream_reply", _narrated(cli.stream_reply, final))
            messages = [{"role": "user", "content": prompt}]
            if made:
                messages[:0] = [{"role": "user", "content": "Crée un document."},
                                {"role": "assistant", "content": "Voici la première version."}]
            request = backends.ChatRequest(messages=messages, runner_ask=False, made=made)
            request.atelier_turn = atelier_turn.bind(web_request, settings, grant=grant)
            assert callable(request.atelier_turn.office)
            events = []
            ctx = SimpleNamespace(
                seconds_left=lambda: 240, deadline=time.monotonic() + 240, cancel=threading.Event(), emit=events.append
            )
            run = office_turn.attempt(agent, request, ctx, prompt, "fr")
            assert run is not None and not run.report.get("engine_failure")
            assert not machine.actions and len(machine.requests) == len(actions) + 1
            assert run.report["engine_mode"] == "work-docs" and run.usage
            assert run.stop_reason == "answer"
            assert not getattr(run, "canvas", None)
            assert not any(e["type"] == "canvas" for e in events)
            return run, events, machine, workspace

        yield invoke


def _model_jpegs(request):
    """Inspect Qwen's actual upstream request. splitToolMedia may put pictures in a separate message."""
    images = []
    for msg in request["messages"]:
        content = msg.get("content")
        if not isinstance(content, list):
            continue
        for part in content:
            if part.get("type") == "image_url":
                head, _, encoded = part["image_url"]["url"].partition(",")
                assert head == "data:image/jpeg;base64"
                raw = base64.b64decode(encoded, validate=True)
                assert raw.startswith(b"\xff\xd8\xff") and raw.endswith(b"\xff\xd9")
                images.append(hashlib.sha256(raw).digest())
    return images


def _preview_jpegs(preview):
    assert preview["kind"] == "slides" and preview["rendered"]
    keys = [page["shapes"][0]["img"] for page in preview["slides"]]
    return [hashlib.sha256(base64.b64decode(preview["media"][key], validate=True)).digest() for key in keys]


def test_office_cli_sees_the_rendered_deck_after_creation(office_driver, monkeypatch):
    monkeypatch.setattr(canvas_web, "page_sees", lambda agent: True)
    prompt = ("Prépare une présentation PowerPoint sur le T3 2026 à partir de ces chiffres. "
              "CA de 2,4 M€ (+12 %), marge 18 %, 3 nouveaux clients.")
    run, _, machine, workspace = office_driver(
        prompt, [("mcp__bird__make_deck", {"code": SCRIPT})], "Voici la présentation.")
    rel, = run.files
    assert len(Presentation(workspace / rel).slides) == 7
    previews, _ = delivery_previews.delivered_previews(run)
    rendered = _preview_jpegs(previews[rel])
    assert not _model_jpegs(machine.requests[0])
    seen = _model_jpegs(machine.requests[1])
    assert 1 <= len(seen) <= 3 and set(seen) <= set(rendered)


def test_office_cli_repeated_creation_keeps_one_rendered_deck(office_driver, monkeypatch):
    prompt = ("Prépare une présentation PowerPoint sur le T3 2026 à partir de ces chiffres. "
              "CA de 2,4 M€ (+12 %), marge 18 %, 3 nouveaux clients.")
    writes = []
    deliver = deckcode._deliver

    def record(*args, **kwargs):
        writes.append(True)
        return deliver(*args, **kwargs)

    monkeypatch.setattr(deckcode, "_deliver", record)
    calls = [("mcp__bird__make_deck", {"code": SCRIPT}) for _ in range(3)]
    run, _, _, workspace = office_driver(prompt, calls, "Voici la présentation.")
    assert len(writes) == 1
    assert run.files == ["bird_out/resultats-du-trimestre.pptx"]
    assert not run.report.get("atelier_incomplete")
    assert len(Presentation(workspace / run.files[0]).slides) == 7
    previews, _ = delivery_previews.delivered_previews(run)
    assert set(previews) == set(run.files)
    assert previews[run.files[0]]["total"] == 7


def test_office_cli_sees_only_the_rendered_pptx_revision(office_driver, monkeypatch):
    monkeypatch.setattr(canvas_web, "page_sees", lambda agent: True)
    original = Presentation()
    for title in ("Plan de financement", "Budget 2024"):
        original.slides.add_slide(original.slide_layouts[0]).shapes.title.text = title
    buf = io.BytesIO()
    original.save(buf)
    name = "Plan-v1.pptx"
    made = [{"name": name, "turn": 1, "content": base64.b64encode(buf.getvalue()).decode()}]
    prompt = (f"Modifie « {name} ».\nPage 2 — Remplace Budget 2024 par Budget 2026.\n"
              "Conserve le reste et fournis une nouvelle version modifiable.")
    actions = [("mcp__bird__read_attachment", {"path": name}),
               ("mcp__bird__edit_office_file", {"path": name, "operations": [
                   {"op": "replace_text", "find": "Budget 2024", "replace": "Budget 2026"}]})]
    run, _, machine, workspace = office_driver(prompt, actions, "Voici la version corrigée.", made=made)
    rel = "bird_out/Plan-v2.pptx"
    assert run.files == [rel]
    assert [s.shapes.title.text for s in Presentation(workspace / rel).slides] == ["Plan de financement", "Budget 2026"]
    previews, revised = delivery_previews.delivered_previews(run)
    assert revised == rel
    step = next(s for s in run.steps if s.tool == "edit_office_file" and not s.error)
    rendered = _preview_jpegs(step.info["preview"])
    assert rendered == _preview_jpegs(previews[rel])
    assert len(rendered) == 2 and rendered[0] != rendered[1]
    assert not any(_model_jpegs(call) for call in machine.requests[:2])
    assert _model_jpegs(machine.requests[2]) == [rendered[1]]


@pytest.mark.parametrize("ext", ["docx", "pptx"])
@pytest.mark.parametrize("script", [False, True])
def test_office_cli_preserves_the_manual_revision(office_driver, ext, script):
    from tests.test_office_review_target import package

    original = package(ext, "Initial 2024")
    source = io.BytesIO(original)
    if ext == "docx":
        doc = Document(source)
        doc.paragraphs[0].runs[0].text = "Retouche 2024"
    else:
        doc = Presentation(source)
        doc.slides[0].shapes.title.text = "Retouche 2024"
        doc.slides[0].notes_slide.notes_text_frame.text = "Notes conservées"
    edited = io.BytesIO()
    doc.save(edited)
    name = "Plan-v2." + ext
    made = [{"name": "Plan-v1." + ext, "turn": 1, "content": base64.b64encode(original).decode()},
            {"name": name, "turn": 2, "content": base64.b64encode(edited.getvalue()).decode()}]
    prompt = (f"Modifie « {name} ».\nPage 1 — Remplace 2024 par 2026.\n"
              "Conserve le reste et fournis une nouvelle version modifiable.")
    actions = [("mcp__bird__read_attachment", {"path": name}),
               ("mcp__bird__edit_office_file", {"path": name, "operations": [
                   {"op": "replace_text", "find": "2024", "replace": "2026"}]})]
    if script:
        # A map read taints the turn. Use a self-contained native script, then verify the actual output.
        code = ('import docx\nd = docx.Document("in.docx")\nr = d.paragraphs[0].runs[0]\n'
                'r.text = r.text.replace("2024", "2026")\nd.save("out.docx")' if ext == "docx" else
                'from pptx import Presentation\nd = Presentation("in.pptx")\nr = d.slides[0].shapes.title\n'
                'r.text = r.text.replace("2024", "2026")\nd.save("out.pptx")')
        actions = [("mcp__bird__run_office_script", {"path": name, "code": code}),
                   ("mcp__bird__read_attachment", {"path": "Plan-v3." + ext})]
    run, _, machine, workspace = office_driver(prompt, actions, "Année corrigée.", made=made)
    if script:
        assert "Retouche 2026" in str(machine.requests[2]["messages"]), str(machine.requests[1]["messages"][-1])[:500]
    else:
        assert "Retouche 2024" in str(machine.requests[1]["messages"])
    tools = {t["function"]["name"] for t in machine.requests[0]["tools"]}
    assert "mcp__bird__run_office_script" in tools
    assert not tools.intersection({"mcp__bird__make_word", "mcp__bird__make_deck", "mcp__bird__web_search"})
    assert run.files == ["bird_out/Plan-v3." + ext]
    assert delivery_previews.delivered_previews(run)[1] == run.files[0]
    assert "Aperçu indisponible" not in run.answer
    dest = workspace / run.files[0]
    if ext == "docx":
        p = Document(dest).paragraphs[0]
        assert p.text == "Retouche 2026" and p.runs[0].bold
    else:
        slide = Presentation(dest).slides[0]
        assert slide.shapes.title.text == "Retouche 2026"
        assert slide.notes_slide.notes_text_frame.text == "Notes conservées"

    # A follow-up without the review header must use the actual latest bytes, not reopen the manual source.
    machine.requests.clear()
    latest = dest.name
    made.insert(0, {"name": latest, "turn": 3, "content": base64.b64encode(dest.read_bytes()).decode()})
    actions = [("mcp__bird__read_attachment", {"path": latest}),
               ("mcp__bird__edit_office_file", {"path": latest, "operations": [
                   {"op": "replace_text", "find": "2026", "replace": "2027"}]})]
    run, _, machine, workspace = office_driver("Remplace 2026 par 2027 dans le titre.", actions, "Corrigé.", made=made)
    assert "Retouche 2026" in str(machine.requests[1]["messages"])
    assert run.files == ["bird_out/Plan-v4." + ext]
    if ext == "docx":
        p = Document(workspace / run.files[0]).paragraphs[0]
        assert p.text == "Retouche 2027" and p.runs[0].bold
    else:
        slide = Presentation(workspace / run.files[0]).slides[0]
        assert slide.shapes.title.text == "Retouche 2027"
        assert slide.notes_slide.notes_text_frame.text == "Notes conservées"


@pytest.mark.parametrize("duplicate", [False, True])
def test_office_cli_does_not_confirm_a_missing_photo_or_send_a_duplicate_slide(office_driver, duplicate):
    from tests.test_office_review_target import package
    from tests.test_office_visual_revision import CLAIM, REQUEST

    name = "Mode-v1.pptx"
    made = [{"name": name, "turn": 1, "content": base64.b64encode(package("pptx", "Collection")).decode()}]
    actions = [("mcp__bird__read_attachment", {"path": name}),
               ("mcp__bird__edit_office_file", {"path": name, "operations": [
                   {"op": "set_theme", "id": "s1", "background": "F37021"},
                   {"op": "format_text", "id": "s1", "font": "Georgia"}]})]
    if duplicate:
        code = ('from pptx import Presentation\nd = Presentation("in.pptx")\n'
                's = d.slides.add_slide(d.slide_layouts[0])\ns.shapes.title.text = "Collection"\n'
                'd.save("out.pptx")')
        actions = [("mcp__bird__run_office_script", {"path": name, "code": code})]
    run, _, _, workspace = office_driver(REQUEST, actions, CLAIM, made=made)
    if duplicate:
        assert len(Presentation(workspace / "bird_out/Mode-v2.pptx").slides) == 2  # Rejected after checking bytes.
        assert not run.files and delivery_previews.delivered_previews(run) == ({}, None)
        assert run.report["atelier_incomplete"] and "diapositives" in run.answer and CLAIM not in run.answer
        return
    assert run.files == ["bird_out/Mode-v2.pptx"] and run.report["atelier_incomplete"]
    assert "photo" in run.answer and CLAIM not in run.answer
    slide, = Presentation(workspace / run.files[0]).slides
    assert str(slide.background.fill.fore_color.rgb) == "F37021"
    assert slide.shapes.title.text_frame.paragraphs[0].runs[0].font.name == "Georgia"


def _assert_final_delivery(run, final, names):
    """A missing renderer leaves usable files, but requires one warning per unchecked format."""
    assert run.files == ["bird_out/" + name for name in names]
    previews, _ = delivery_previews.delivered_previews(run)
    warnings = []
    for slot, label in (("deck", "PowerPoint"), ("document", "Word")):
        versions = [step.info[slot] for step in run.steps if not step.error and slot in step.info]
        if not versions:
            continue
        for meta in versions:
            rel = "bird_out/" + meta["file"]
            assert rel in run.files and meta["defects"] == 0
            assert meta["rendered"] is (rel in previews)
            assert meta["checked"] is (rel in previews)
        if not versions[-1]["checked"]:
            warnings.append(f"La mise en page du fichier {label} n’a pas pu être vérifiée.")
    missing = set(run.files) - set(previews)
    assert bool(run.report.get("office_preview_missing")) == bool(missing)
    assert bool(run.report.get("office_quality_warning")) == bool(warnings)
    prefix = " ".join(warnings) + "\n\n" if warnings else ""
    suffix = "\n\nAperçu indisponible." if missing else ""
    assert run.answer == prefix + final + suffix


@pytest.mark.parametrize(
    "subject,format_name,script,ext",
    [
        ("make_deck", "une présentation PowerPoint", SCRIPT, "pptx"),
        ("make_word", "une note Word", NOTE, "docx"),
    ],
)
def test_office_cli_delivers_the_native_file_and_only_the_final_answer(
    office_driver, subject, format_name, script, ext
):
    prompt = (
        f"Prépare {format_name} sur le T3 2026 à partir de ces chiffres. "
        "CA de 2,4 M€ (+12 %), marge 18 %, 3 nouveaux clients. "
        "Après avoir créé le fichier, calcule aussi la marge en euros dans ta réponse."
    )
    writer = "mcp__bird__" + subject
    actions = [
        _tasks("in_progress", "pending"),
        (writer, {"code": script}),
        ("mcp__bird__calculate", {"question": "Combien font 18 % de 2 400 000 € ?"}),
        _tasks("completed", "completed"),
    ]
    run, events, machine, workspace = office_driver(prompt, actions)
    for body in machine.requests:
        names = {t["function"]["name"] for t in body["tools"]}
        assert {writer, "mcp__bird__calculate", "todo_write"} <= names
        assert names <= {writer, "mcp__bird__calculate", "todo_write", "task_stop", "skill"}

    # Each new generation must have seen the actual output of the previous operation.
    def last_tool(request):
        # Qwen may append plan reminders after an observation.
        return next(m for m in reversed(request["messages"]) if m["role"] == "tool")

    assert f".{ext}" in str(last_tool(machine.requests[2]))
    observation = str(last_tool(machine.requests[2]))
    assert "Check the full request" in observation
    assert "already delivered" not in observation and "then offer 2-3" not in observation
    computed = json.dumps(last_tool(machine.requests[3]), ensure_ascii=False)
    assert "432000" in "".join(computed.split())
    _assert_final_delivery(run, FINAL, ["resultats-du-trimestre." + ext])
    assert not run.report.get("atelier_plan_open")
    assert [s["summary"] for s in events if s.get("tool") == "todo_write" and s["status"] == "done"] == [
        "Plan · 0 / 2",
        "Plan · 2 / 2",
    ]
    assert "private-task-" not in str([events, run.steps, run.answer, run.report])
    assert INTERIM not in str(events) and script.splitlines()[0] not in str(events)
    assert INTERIM in machine.result["text"]  # Verify that a non-final message really reached the driver.
    assert [s.tool for s in run.steps] == ["todo_write", subject, "calculate", "todo_write"]
    assert all(not s.error and not s.arguments for s in run.steps)

    # Bind the same path and bytes that the web layer serializes for download.
    (rel,) = run.files
    path = backends.output_file(workspace, rel)
    assert path is not None and path.suffix == "." + ext
    previews, _ = delivery_previews.delivered_previews(run)
    entry = backends.inline_file(path, previews.get(rel), 8 * 1024 * 1024)
    assert ("Aperçu indisponible." in run.answer) == (entry["preview"] is None)
    if entry["preview"]:
        preview = entry["preview"]
        assert preview["rendered"] and preview["kind"] == ("slides" if ext == "pptx" else "document")
        assert preview["total"] == len(preview["slides" if ext == "pptx" else "pages"])
    data = base64.b64decode(entry["data"], validate=True)
    if ext == "pptx":
        slides = Presentation(io.BytesIO(data)).slides
        assert len(slides) == 7 and any(shape.has_chart for shape in slides[3].shapes)
        source, meta = deckcode.embedded(data)
        assert "d.chart(" in source and meta["fp"] == deckcode.fingerprint(data)
    else:
        tables = Document(io.BytesIO(data)).tables
        assert any(c.text == "18 %" for table in tables for row in table.rows for c in row.cells)
        assert "d.table(" in doccode.embedded(data)[0]


def test_office_cli_repairs_powerpoint_then_delivers_word_in_the_same_turn(office_driver):
    prompt = (
        "Prépare une présentation PowerPoint et une note Word sur le T3 2026. "
        "CA de 2,4 M€ (+12 %), marge 18 %, 3 nouveaux clients. "
        "Garde la première version puis crée une deuxième version avec un titre plus précis "
        "pour la deuxième diapositive. Mets les indicateurs dans un tableau pour la note."
    )
    final = "Les deux versions de la présentation et la note sont prêtes."
    deck, word = "mcp__bird__make_deck", "mcp__bird__make_word"
    stem = "resultats-du-trimestre"
    first, revised, memo = f"{stem}.pptx", f"{stem}-v2.pptx", f"{stem}.docx"
    actions = [
        (deck, {"code": SCRIPT}),
        (
            deck,
            {
                "path": first,
                "replace": [
                    {"old": "Un trimestre record", "new": "Progression du CA"},
                    {"old": "d.cover(", "new": "d.cover(image='missing.jpg', "},
                ],
            },
        ),
        # A partial correction without a path must reuse the failed revision of the same original.
        (deck, {"replace": [{"old": "image='missing.jpg', ", "new": ""}]}),
        (word, {"code": NOTE}),
    ]
    run, events, machine, workspace = office_driver(prompt, actions, final)
    for body in machine.requests:
        names = {t["function"]["name"] for t in body["tools"]}
        assert {deck, word} <= names <= {deck, word, "mcp__bird__calculate", "todo_write", "task_stop", "skill"}
    for request, expected in zip(
        machine.requests[1:], [first, "image 'missing.jpg' is unknown", revised, memo], strict=True
    ):
        response = next(m for m in reversed(request["messages"]) if m["role"] == "tool")
        assert expected in str(response)
    _assert_final_delivery(run, final, [first, revised, memo])
    assert not run.report.get("atelier_incomplete")
    assert INTERIM not in str(events) and "missing.jpg" not in str(events)
    assert [s.tool for s in run.steps] == ["make_deck", "make_deck", "make_deck", "make_word"]
    assert [bool(s.error) for s in run.steps] == [False, True, False, False]
    assert "deck" not in run.steps[1].info and "preview" not in run.steps[1].info
    assert {path.name for path in (workspace / "bird_out").iterdir()} == {first, revised, memo}
    previews, _ = delivery_previews.delivered_previews(run)
    assert (len(previews) < 3) == bool(run.report.get("office_preview_missing"))
    for rel, title in zip(run.files, ["Un trimestre record", "Progression du CA", None], strict=True):
        entry = backends.inline_file(backends.output_file(workspace, rel), previews.get(rel), 8 * 1024 * 1024)
        data = base64.b64decode(entry["data"], validate=True)
        if title:
            slides = Presentation(io.BytesIO(data)).slides
            assert slides[1].shapes.title.text == title
            assert len(slides) == 7 and any(shape.has_chart for shape in slides[3].shapes)
            source, meta = deckcode.embedded(data)
            assert title in source and "missing.jpg" not in source and meta["fp"] == deckcode.fingerprint(data)
            if entry["preview"]:
                assert entry["preview"]["slides"][1]["title"] == title
        else:
            assert "d.table(" in doccode.embedded(data)[0]
            assert any(
                c.text == "18 %" for table in Document(io.BytesIO(data)).tables for row in table.rows for c in row.cells
            )
            if entry["preview"]:
                assert entry["preview"]["kind"] == "document"


def test_office_cli_keeps_v1_without_confirming_a_failed_revision_even_when_word_succeeds(office_driver):
    prompt = ("Prépare une présentation PowerPoint et une note Word sur le T3 2026. "
              "Garde la première version puis modifie la couverture de la présentation.")
    deck = "mcp__bird__make_deck"
    first = "resultats-du-trimestre.pptx"
    claim = "La version corrigée est prête."
    actions = [
        (deck, {"code": SCRIPT}),
        (deck, {"path": first, "replace": [{"old": "d.cover(", "new": "d.cover(image='missing.jpg', "}]}),
        ("mcp__bird__make_word", {"code": NOTE}),
    ]
    run, events, machine, workspace = office_driver(prompt, actions, claim + " La marge est de 18 %.")
    assert claim in machine.result["text"]
    assert [bool(s.error) for s in run.steps] == [False, True, False]
    assert run.report.get("atelier_incomplete")
    assert "dernière modification du fichier PowerPoint" in run.answer
    assert "18 %" in run.answer and claim not in run.answer and claim not in str(events)
    assert "missing.jpg" not in str(events)
    assert run.files == ["bird_out/" + first, "bird_out/resultats-du-trimestre.docx"]
    assert len(Presentation(workspace / run.files[0]).slides) == 7
    assert Document(workspace / run.files[1]).tables


def test_office_cli_sees_an_empty_body_before_its_next_call_and_repairs_that_draft(office_driver, monkeypatch):
    # Simulate a writer losing the body after rendering an otherwise convincing preview.
    deliver = doccode._deliver

    def lose_first_body(ctx, kind, code, data, *args, **kwargs):
        if "Activité du T3 2026" in code:
            empty = io.BytesIO()
            Document().save(empty)
            data = empty.getvalue()
        return deliver(ctx, kind, code, data, *args, **kwargs)

    monkeypatch.setattr(doccode, "_deliver", lose_first_body)
    prompt = "Prépare une note Word sur le T3 2026. CA 2,4 M€ (+12 %), marge 18 %, 3 nouveaux clients."
    word, name = "mcp__bird__make_word", "resultats-du-trimestre.docx"
    actions = [
        (word, {"code": NOTE}),
        (word, {"path": name, "replace": [{"old": "Activité du T3 2026", "new": "Bilan du T3 2026"}]}),
    ]
    run, _, machine, workspace = office_driver(prompt, actions, "La note est prête.")
    reply = next(m for m in reversed(machine.requests[1]["messages"]) if m["role"] == "tool")
    assert name in str(reply) and "corps du document est vide" in str(reply)
    assert "File created" not in str(reply) and not run.report.get("atelier_incomplete")
    assert [bool(s.error) for s in run.steps] == [True, False]
    assert run.files == ["bird_out/resultats-du-trimestre-v2.docx"]
    assert not (workspace / "bird_out" / name).exists()
    assert any(p.text == "Bilan du T3 2026" for p in Document(workspace / run.files[0]).paragraphs)


def test_office_cli_preserves_word_and_rejects_a_claim_about_a_missing_pdf_copy(office_driver, monkeypatch):
    deliver = doccode._deliver

    def lose_pdf(ctx, *args, **kwargs):
        result = deliver(ctx, *args, **kwargs)
        for rel in ctx.files:
            if rel.endswith(".pdf"):
                (ctx.workspace / rel).unlink()
        return result

    monkeypatch.setattr(doccode, "_deliver", lose_pdf)
    prompt = "Prépare une note Word sur le T3 2026. CA 2,4 M€ (+12 %), marge 18 %, 3 nouveaux clients."
    claim = "Le PDF est prêt."
    run, events, machine, workspace = office_driver(
        prompt, [("mcp__bird__make_word", {"code": NOTE, "pdf": True})], claim + " La marge est de 18 %."
    )
    reply = next(m for m in reversed(machine.requests[1]["messages"]) if m["role"] == "tool")
    assert "PDF non joint" in str(reply) and "resultats-du-trimestre.pdf" not in str(reply)
    assert claim in machine.result["text"] and claim not in run.answer and claim not in str(events)
    assert run.report["atelier_incomplete"] and "copie PDF" in run.answer and "18 %" in run.answer
    assert run.files == ["bird_out/resultats-du-trimestre.docx"]
    assert any(p.text == "Activité du T3 2026" for p in Document(workspace / run.files[0]).paragraphs)


@pytest.mark.parametrize("claim", ["Voici le fichier.", "La présentation est prête, veux-tu aussi le PDF ?"])
def test_office_cli_rejects_an_unsupported_delivery_claim(office_driver, claim):
    run, events, machine, _ = office_driver("Prépare une présentation PowerPoint pour le comité.", [], claim)
    assert claim in machine.result["text"]  # The upstream model really claimed success.
    assert not run.files and run.report.get("atelier_incomplete")
    assert not run.report.get("awaiting_input")
    assert claim not in run.answer and claim not in str(events)
    assert "Aucun fichier" in run.answer


def test_office_cli_keeps_the_file_but_not_a_false_clean_layout_verdict(office_driver, monkeypatch):
    from birds.harness import deckrender

    traces = []
    monkeypatch.setattr(atelier_turn, "_trace", lambda *args, **kw: traces.append(args))

    def failed_check(*args, **kwargs):
        raise ValueError("private diagnostic")

    monkeypatch.setattr(deckrender, "check", failed_check)
    prompt = "Prépare une présentation PowerPoint sur le T3 2026. CA 2,4 M€, marge 18 %, 3 nouveaux clients."
    claim = "Présentation vérifiée, aucun défaut."
    run, events, machine, workspace = office_driver(prompt, [("mcp__bird__make_deck", {"code": SCRIPT})],
                                                     claim + " La marge est de 18 %.")
    assert claim in machine.result["text"] and len(machine.requests) == 2
    assert len(run.files) == 1 and len(Presentation(workspace / run.files[0]).slides) == 7
    assert run.report["office_quality_warning"] and not run.report.get("atelier_incomplete")
    assert ("office_collect", "partial", "office_quality_warning") in traces
    assert "n’a pas pu être vérifiée" in run.answer and "18 %" in run.answer and claim not in run.answer
    assert "private diagnostic" not in str([events, run.answer, run.report])


def test_office_cli_keeps_a_clarifying_question_without_a_file(office_driver):
    question = "Quel indicateur faut-il présenter au comité ?"
    run, _, _, _ = office_driver("Prépare une présentation PowerPoint pour le comité.", [], question)
    assert not run.files and run.answer == question
    assert not run.report.get("atelier_incomplete")


def test_office_cli_receives_a_repair_before_finishing_and_delivers_one_revision(office_driver):
    from tests.test_office_visual_revision import FR, deck

    name, v2 = "Mode-v1.pptx", "Mode-v2.pptx"
    made = [{"name": name, "turn": 1, "content": base64.b64encode(deck()).decode()}]
    actions = [("mcp__bird__read_attachment", {"path": name}),
               ("mcp__bird__edit_office_file", {"path": name, "operations": [
                   {"op": "set_theme", "id": "s2", "background": "FFA500"}]}),
               ("mcp__bird__read_attachment", {"path": v2}),
               ("mcp__bird__edit_office_file", {"path": v2, "operations": [
                   {"op": "format_text", "id": "s2", "font": "Georgia"}]})]
    run, _, machine, workspace = office_driver(
        FR.split(", et la photo")[0], actions, "Fond orange et texte en Georgia sur la diapositive 2.", made=made)
    assert "Slide 2: font georgia" in json.dumps(machine.requests[2]["messages"][-1])
    assert "Unverified" not in json.dumps(machine.requests[-1]["messages"][-1])
    assert not run.report.get("atelier_incomplete")
    # The audit trail retains both writes. Only the last revision should reach the chat.
    assert run.files == ["bird_out/Mode-v2.pptx", "bird_out/Mode-v3.pptx"]
    previews, _ = delivery_previews.delivered_previews(run)
    outputs = [(rel, backends.inline_file(workspace / rel, previews.get(rel), 1_000_000)) for rel in run.files]
    card, = delivery_previews.delivery_cards(run, outputs)
    assert card["name"] == "Mode-v3.pptx"
    first, second = Presentation(io.BytesIO(base64.b64decode(card["data"]))).slides
    assert first.shapes[0].text == "Collection" and len(second.shapes) == 2
    assert second.shapes[0].text_frame.paragraphs[0].runs[0].font.name == "Georgia"
    assert str(second.background.fill.fore_color.rgb) == "FFA500"
