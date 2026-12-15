"""Exercise the agent's real tool loop and outgoing message, not a pre-filled Context."""
import hashlib
import json

import pytest

from birds.canvas import birddeck
from birds.harness import agent as A
from birds.harness import chatroute, deckcode, models, toolresult
from birds.harness.config import Config
from birds.harness.template import TemplateTokenizer
from tests.test_deck_decisions import _jpeg_url, _render
from tests.test_office_edit_tools import RUNNER, Scripted, call


def _preview_urls(prompt):
    messages = chatroute.openai_messages(getattr(prompt, "chat", {}).get("messages", []))
    return [p["image_url"]["url"] for m in messages if m["role"] == "tool" and isinstance(m["content"], list)
            for p in m["content"] if p["type"] == "image_url"]


def model_turn(tmp_path, profile, action, *, route="chat", switched=False, ask=False, chat_ok=True):
    llm = Scripted(["</think>" + action, "</think>Terminé."])
    llm.route, llm.switched, llm.chat_ok = route, switched, chat_ok
    tok = models.tokenizer_for(TemplateTokenizer(), profile, own=models.template_of(profile)).bound(llm)
    cfg = Config(workspace=tmp_path, agent_first=True, runner_ask=ask, audit_file=None, **RUNNER)
    run = A.Agent(llm, tok, cfg).run("Vérifie la présentation, diapositive 3.", lang="fr")
    assert run.steps and not run.steps[0].error
    # Check the payload of the NEXT model generation, not just the UI preview.
    urls = _preview_urls(llm.prompts[1])
    assert "data:image/" not in str(toolresult.without_images(run.messages))
    return run, urls


@pytest.mark.parametrize("profile,route,switched,chat_ok,expected", [
    (models.BIRD_35B, "chat", False, True, True),
    (models.BIRD_35B_FAST, "auto", False, True, True),
    (models.BIRD_35B_FACTORY, "chat", False, True, False),
    (models.BIRD_35B, "raw", False, True, False),
    (models.BIRD_35B, "chat", True, True, False),
    (models.BIRD_35B, "chat", False, False, False),
])
def test_agent_first_delivered_samples_reach_only_a_live_vision_route(
        tmp_path, monkeypatch, profile, route, switched, chat_ok, expected):
    shots = [_render(i) for i in range(3)]

    def deliver(agent, args, run, ctx):
        deck = birddeck.Deck("Relevés", folder=str(tmp_path))
        deck.cover()
        deck.big_number("1,2 M€", "Budget")
        deck.big_number("9 %", "Écart")
        deck.save()
        raw = (tmp_path / "out.pptx").read_bytes()
        manifest = json.loads((tmp_path / "deck.json").read_text())
        return deckcode._deliver(ctx, run, args["code"], raw, manifest, shots, [], None, 1.0)

    monkeypatch.setattr(deckcode, "run", deliver)
    run, urls = model_turn(tmp_path, profile, call("make_deck", code="from birddeck import Deck\nd = Deck('Relevés')\nd.cover()\nd.save()"),
                           route=route, switched=switched, chat_ok=chat_ok)
    assert run.steps[0].info["deck"]["rendered"] is True
    assert urls == ([_jpeg_url(jpg) for jpg in shots] if expected else [])


def _pdf(colours):
    import io

    from PIL import Image

    out = io.BytesIO()
    pages = [Image.new("RGB", (300, 200), c) for c in colours]
    pages[0].save(out, "PDF", save_all=True, append_images=pages[1:])
    return out.getvalue()


@pytest.mark.parametrize("ext", ["pptx", "docx", "xlsx"])
def test_missing_revision_cannot_silently_read_the_original(tmp_path, ext):
    from birds.harness import repair

    (tmp_path / f"rapport-trimestriel.{ext}").touch()
    target = {"path": f"rapport-trimestriel-v2.{ext}"}
    assert repair.repair_args("read_file", target.copy(), workspace=tmp_path) == (target, [])


@pytest.mark.parametrize("tool", ["edit_office_file", "run_office_script"])
def test_native_edit_only_reopens_reads_of_the_changed_family(tool):
    from birds.harness import repair

    args = {"path": "rapport-v2.pptx"}
    edit = repair.canonical(tool, args)
    latest = repair.canonical("read_file", {"path": "rapport.pptx", "slide": 3})
    locked = {edit, repair.canonical("run_command", {"command": "date"})}
    locked.update(repair.canonical("read_file", {"path": name, "slide": 3}) for name in
                  ["rapport-v1.pptx", "rapport-v2.pptx", "rapport.docx", "autre.pptx"])
    seen = locked | {latest}
    step = A.Step(generation=1, tool=tool, arguments=args, decision="allow", error="stale revision")
    A.Agent._mark(seen, edit, step)
    assert seen == locked | {latest}
    step.error = None
    A.Agent._mark(seen, edit, step)
    assert seen == locked


@pytest.mark.parametrize("mode", ["separate", "batch", "map", "twice"])
def test_confirmation_reopens_only_lost_slide_pixels(tmp_path, monkeypatch, mode):
    from birds.harness import office_capture, repair
    from tests.test_office_edit_tools import pptx_bytes

    name = "plan.pptx"
    (tmp_path / name).write_bytes(pptx_bytes())
    conversions = []

    def convert(ctx, data, key):
        conversions.append(key)
        if mode != "map":
            colour = "red" if len(conversions) == 1 else "lime"
            return _pdf(["black", "blue", colour])

    monkeypatch.setattr(office_capture, "_convert", convert)
    read = call("read_file", path=name, slide=3)
    draft = call("draft_email", to=["team@example.org"], subject="Budget", body="Bonjour, voici le bilan.")
    first = [read + "\n" + draft] if mode == "batch" else [read, draft]
    next_read = call("read_file", path=name, slide=1)
    more = [draft.replace("Budget", "Réunion"), next_read, next_read] if mode == "twice" else [read]
    llm = Scripted(["</think>" + text for text in [*first, read, *more, "Terminé."]])
    llm.route, llm.switched, llm.chat_ok = "chat", False, True
    profile = models.BIRD_35B
    tok = models.tokenizer_for(TemplateTokenizer(), profile, own=models.template_of(profile)).bound(llm)
    cfg = Config(workspace=tmp_path, agent_first=True, runner_ask=False, audit_file=None,
                 confirm_deliverables=True, **RUNNER)
    paused = A.Agent(llm, tok, cfg, confirm=lambda *_: A.PAUSE).run(
        "Vérifie la diapositive 3 de plan.pptx puis prépare un brouillon.", lang="fr")
    assert paused.stop_reason == "confirm" and paused.pending["tool"] == "draft_email"
    saved = json.dumps(paused.state)
    assert "data:image/" not in saved and paused.state["slide_renders"] == 1
    key = repair.canonical("read_file", {"path": name, "slide": 3})
    assert (key in paused.state["seen"]) == (mode == "map")
    before = [u for msg in paused.messages for u in msg.get("images", [])]
    resumed = A.Agent(llm, tok, cfg, confirm=lambda *_: A.PAUSE).run(resume=json.loads(saved), decision=False)
    assert not resumed.files and not resumed.drafts
    assert resumed.steps[1].decision == "denied_unconfirmed"
    assert not _preview_urls(llm.prompts[len(first)])
    if mode == "map":
        assert not before and len(conversions) == 1 and len(resumed.steps) == 2
    else:
        # A fresh request gets a new preview. A duplicate immediately after it stays blocked.
        assert len(before) == 1 and len(conversions) == 2 and conversions[0] == conversions[1]
        assert [s.tool for s in resumed.steps] == ["read_file", "draft_email", "read_file"]
        after, = _preview_urls(llm.prompts[len(first) + 1])
        assert after != before[0]
    if mode == "twice":
        assert resumed.stop_reason == "confirm" and resumed.state["slide_renders"] == 2
        resumed = A.Agent(llm, tok, cfg).run(resume=json.loads(json.dumps(resumed.state)), decision=False)
        assert len(conversions) == 2 and not resumed.drafts
        assert any("Map only" in m.get("content", "") for m in resumed.messages if m["role"] == "tool")
        assert not _preview_urls(llm.prompts[-1])
    assert any("already called with these exact arguments" in m.get("content", "") for m in resumed.messages)


@pytest.mark.parametrize("mode", ["target", "blind", "raw", "fallback", "ask", "unfocused", "missing", "hidden"])
def test_only_verified_targeted_image_reaches_the_next_request(tmp_path, monkeypatch, mode):
    import base64
    import io

    from PIL import Image

    from birds.harness import filejobs, runner
    from tests.test_office_edit_tools import pptx_bytes

    name = "tour-eiffel-v2.pptx"
    data = pptx_bytes()
    (tmp_path / name).write_bytes(data)
    sessions, slots, cleaned = [], [], []
    pdf = _pdf(["red", "blue"] if mode == "hidden" else ["red", "blue", "lime"])

    def put(cfg, session, filename, content, **kw):
        assert filename.endswith(".tmp") and kw["optional_check"] and content == data
        slots.append(filename)
        sessions.append(session)
        if mode == "missing":
            raise runner.RunnerDown("unavailable")

    def execute(cfg, code, *, session, timeout, optional_check, kind):
        assert session in sessions and timeout < 20 and optional_check
        assert kind == "shell" and slots[0] in code
        if code.startswith("/bin/rm "):
            cleaned.append(session)
            return {"exit_code": 0}
        assert repr(filejobs.program("office_to_pdf", ["out.pptx"])) in code
        return {"exit_code": 0, "stdout": hashlib.sha256(pdf).hexdigest()}

    def get(cfg, session, filename, **kw):
        assert filename == slots[0] and session in sessions and kw["optional_check"]
        return pdf

    monkeypatch.setattr(runner, "put_file", put)
    monkeypatch.setattr(runner, "execute", execute)
    monkeypatch.setattr(runner, "get_file", get)
    profile = models.BIRD_35B_FACTORY if mode == "blind" else models.BIRD_35B
    tool = call("read_file", path=name, **({} if mode == "unfocused" else {"slide": 3}))
    run, urls = model_turn(tmp_path, profile, tool, route="raw" if mode == "raw" else "chat",
                           ask=mode == "ask", switched=mode == "fallback")
    assert cleaned == sessions
    assert len(sessions) == int(mode in ("target", "missing", "hidden"))
    assert not run.files and any(m["role"] == "tool" and "Budget" in m["content"] for m in run.messages)
    assert len(urls) == int(mode == "target")
    if mode == "target":
        resumed = toolresult.without_images(run.messages)
        assert "Without it the pixels are unknown" in str(resumed) and "Preview of slide" not in str(resumed)
        with Image.open(io.BytesIO(base64.b64decode(urls[0].split(",")[1]))) as im:
            assert im.width == 960 and im.getpixel((400, 200))[1] > 230


def test_targeted_preview_is_per_revision_and_obeys_budget(tmp_path, monkeypatch):
    import time

    from birds.harness import agentfirst, guard, officetools, runner
    from birds.harness.tools import files
    from tests.test_office_edit_tools import RunStub, ctx_for, pptx_bytes

    ctx = ctx_for(tmp_path, runner_ask=False, **RUNNER)
    source = tmp_path / "demo.pptx"
    source.write_bytes(pptx_bytes())
    ctx.office = agentfirst.office_on(ctx, ctx.config)
    ctx.vision = True
    ctx.fetched = [["web", "External content"]]
    sessions = []
    pdf = _pdf(["red", "blue", "lime"])

    def read(n):
        args = agentfirst.take_extra("read_file", {"path": source.name, "slide": n}, ctx)
        return files.read_file(args, ctx)

    monkeypatch.setattr(runner, "put_file", lambda cfg, sid, *a, **kw: sessions.append(sid))
    monkeypatch.setattr(runner, "execute", lambda *a, **kw: {
        "exit_code": 0, "stdout": hashlib.sha256(pdf).hexdigest()})
    monkeypatch.setattr(runner, "get_file", lambda *a, **kw: pdf)
    ctx.slide_deadline = time.monotonic()
    assert "Map only" in read(3) and not sessions
    ctx.slide_deadline += 120
    assert toolresult.images_of(read(3)) and toolresult.images_of(read(2)) and len(sessions) == 1
    pdf = _pdf(["red", "blue"])
    from pptx import Presentation

    deck = Presentation(source)
    deck.slides[2].shapes.title.text = "Autre budget"
    deck.save(source)
    assert "Map only" in read(3) and "Map only" in read(2)
    assert sessions == [runner.session_of(ctx.config, ctx)] * 2 and not ctx.files
    with pytest.raises(guard.ToolError):
        officetools.script(None, {"path": source.name, "code": "pass"}, RunStub(), ctx)


@pytest.mark.parametrize("failure", ["", "convert", "transfer", "stale"])
@pytest.mark.parametrize("lease_field", ["preview_lease", "runner_lease"])
def test_conversion_shares_private_quota_without_replacing_console_files(tmp_path, monkeypatch, failure, lease_field):
    import subprocess
    import time

    from birds.harness import filejobs, office_capture, runner
    from birds.harness.config import RunnerLease
    from tests.test_office_edit_tools import ctx_for

    ctx = ctx_for(tmp_path, runner_ask=False)
    target = Config(workspace=tmp_path, **RUNNER)
    setattr(ctx.config, lease_field, RunnerLease("existing-conversation", lambda: target))
    if lease_field == "runner_lease":
        ctx.config.preview_lease = RunnerLease("wrong", lambda: None)
    ctx.slide_deadline = time.monotonic() + 120
    console = tmp_path / "console"
    console.mkdir()
    (console / ".bird-lo").mkdir()
    for name in ["out.pptx", "out.pdf", ".bird-lo/profile"]:
        (console / name).write_bytes(b"keep")
    original = set(console.rglob("*"))
    sessions = []

    def put(cfg, session, name, data, **kw):
        sessions.append(session)
        (console / name).write_bytes(data)

    def execute(cfg, code, *, session, kind, timeout, **kw):
        sessions.append(session)
        assert kind == "shell" and cfg is target
        proc = subprocess.run(["/bin/sh", "-c", code], cwd=console, timeout=timeout, capture_output=True, text=True)
        return {"exit_code": proc.returncode, "stdout": proc.stdout}

    def get(cfg, session, name, **kw):
        sessions.append(session)
        if failure == "transfer":
            raise runner.RunnerDown("offline")
        return b"other" if failure == "stale" else (console / name).read_bytes()

    job = """from pathlib import Path
assert Path("out.pptx").read_bytes() == b"revision"
assert not Path(".bird-lo").exists()
Path(".bird-lo").mkdir()
Path("out.pdf").write_bytes(b"converted")
"""
    if failure == "convert":
        job += "raise SystemExit(1)"
    monkeypatch.setattr(filejobs, "program", lambda *a: job)
    monkeypatch.setattr(runner, "put_file", put)
    monkeypatch.setattr(runner, "execute", execute)
    monkeypatch.setattr(runner, "get_file", get)
    key = hashlib.sha256(b"revision").digest()
    if failure == "transfer":
        with pytest.raises(runner.RunnerDown):
            office_capture._convert(ctx, b"revision", key)
    else:
        assert office_capture._convert(ctx, b"revision", key) == (None if failure else b"converted")
    assert sessions == ["existing-conversation"] * (3 if failure == "convert" else 4)
    assert set(console.rglob("*")) == original
    assert all(path.read_bytes() == b"keep" for path in original if path.is_file())


@pytest.mark.parametrize("visual", [False, True])
@pytest.mark.parametrize("tool", ["make_deck", "edit_office_file"])
def test_cli_visual_capability_is_not_inferred_from_the_tool_server(monkeypatch, tool, visual):
    from types import SimpleNamespace

    from birds.harness import agentfirst

    # The CLI uses a separate model. This tool server has no tokenizer of its own.
    ctx = SimpleNamespace(agent_first=True, office_cli=True, vision=visual)
    server = SimpleNamespace(_meta=[{"function": {"name": tool}}])
    monkeypatch.setattr(agentfirst, "call", lambda *args: args[-1].vision)
    assert A.Agent._call(server, tool, {}, 1, None, ctx, 0) is visual
