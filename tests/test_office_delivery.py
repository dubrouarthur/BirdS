"""From the actual Office writers and the MCP store to the chat, without a model or network."""

from dataclasses import asdict
from io import BytesIO
from types import SimpleNamespace

import pytest
from docx import Document
from openpyxl import Workbook
from PIL import Image
from pptx import Presentation

from birds.engine import execute, session, store
from birds.harness import deckcode, doccode, docrender
from birds.harness.agent import Run, Step
from birds.web.delivery_previews import delivered_previews
from birds.web.office_delivery import collect

_SECRET = b"test-signing-secret-0123456789abcdef"
_OWNER = session.owner_key(_SECRET, "one")


@pytest.fixture
def turn(tmp_path):
    db = store.EngineStore(store.MemoryCalls())
    _, row = session.open_session(db, _SECRET, owner=_OWNER, cid="cid", turn="turn", mode="work-docs", machine="m1",
                                  lang="fr", request="private",
                                  tools=["make_slides", "make_document", "make_sheet", "read_file"])
    execute.attach(db, row, "bird_out/previous.docx", b"private attachment")
    chat = tmp_path / "chat"
    chat.mkdir()
    return db, row["tid"], _OWNER, chat, Run(answer="CLI verdict", stop_reason="finish", report={"cli": True})


def _make(turn, tool="make_word", render=True, pdf=False, change=None, status="done", content="normal"):
    db, tid, owner, chat, _ = turn
    work = chat.parent / "mcp"
    row = db.load_session(tid)[0]
    ctx = SimpleNamespace(workspace=work, files=[], step_info={})
    raw, jpeg = BytesIO(), BytesIO()
    Image.new("RGB", (18, 12), "orange").save(jpeg, "JPEG")
    images = [jpeg.getvalue()] if render else []
    if tool == "make_deck":
        deck = Presentation()
        slide = deck.slides.add_slide(deck.slide_layouts[0])
        if content == "empty":
            slide.notes_slide.notes_text_frame.text = "Private notes do not count as a slide."
        elif content == "picture":
            slide.shapes.add_picture(BytesIO(jpeg.getvalue()), 0, 0)
        else:
            slide.shapes.title.text = "Ville"
        if content == "title_missing":
            deck.slides.add_slide(deck.slide_layouts[6])
        deck.save(raw)
        manifest = {"title": "Ville", "slides": [{"n": 1, "layout": "cover", "title": "Ville"}]}
        if content in ("incomplete", "title_missing"):
            manifest["slides"].append({"n": 2, "layout": "timeline", "title": "Lost slide"})
        deckcode._deliver(ctx, Run(), "private script", raw.getvalue(), manifest, images, [], None, 1)
    elif tool == "make_excel":
        wb = Workbook()
        wb.active.append(["Ville", "Loyer"])
        wb.active.append(["Paris", 28])
        wb.save(raw)
        doccode._deliver(ctx, "xlsx", "private script", raw.getvalue(), {"title": "Loyers"},
                         docrender.Rendered(), [], None, 1, [], False)
    else:
        doc = Document()
        if content == "empty":
            doc.sections[0].header.paragraphs[0].text = "Letterhead"
            doc.add_paragraph("\xa0\u200b")
        elif content == "picture":
            doc.add_picture(BytesIO(jpeg.getvalue()))
        elif content == "table":
            doc.add_table(rows=1, cols=1).cell(0, 0).text = "La Seine"
        else:
            doc.add_paragraph("La Seine")
        doc.save(raw)
        rendered = docrender.Rendered(images, b"%PDF-1.6\n%%EOF", ["La Seine"], len(images))
        doccode._deliver(ctx, "docx", "private script", raw.getvalue(), {"title": "Paris"}, rendered, [],
                         None, 1, [], pdf)
    files = execute._harvest(db, row, SimpleNamespace(cfg=ctx, ctx=ctx), 0)
    cid = f"call-{len(row['state']['files'])}"
    step = Step(len(row["state"]["files"]), tool, {"code": "private script"}, result="private", info=ctx.step_info)
    rec = {"call_id": cid, "bird": tool, "tool": tool, "step": asdict(step), "files": files, "status": status}
    if change:
        change(rec)
    db.put_call(owner, tid, cid, rec)

    def update(row):
        for item in files:
            row["state"]["files"][item["name"]] = {"size": item["size"], "fkey": item["fkey"], "call": cid}
        row["state"]["sources"] = ["https://example.org/a", "https://example.org/b?token=private",
                                   "https://example.org/c"]
        row["state"]["fetched"] = [["web", "URL: https://example.org/a\nTitle: Seine\nprivate"]]
        return row

    db.update_session(tid, update)
    return work


def test_native_writers_keep_bytes_previews_and_cli_verdict(turn):
    db, tid, _, chat, run = turn
    emitted = {"engine": True}
    run.steps = [Step(0, "mcp__bird__make_word", {}, result="Writer", seconds=3, info=emitted)]
    work = _make(turn, pdf=True)
    _make(turn, "make_deck")
    before = db.load_session(tid)
    assert collect(*turn) == 3
    assert db.load_session(tid) == before
    assert run.answer == "CLI verdict" and run.stop_reason == "finish" and run.report == {"cli": True}
    assert run.sources == ["https://example.org/a"]
    assert run.source_titles == {"https://example.org/a": "Seine"}
    assert emitted == {"engine": True}
    assert run.files == ["bird_out/paris.docx", "bird_out/runner/paris.pdf", "bird_out/ville.pptx"]
    assert all((chat / rel).read_bytes() == (work / rel).read_bytes() for rel in run.files)
    assert not (chat / "bird_out/previous.docx").exists()
    assert "private" not in repr(run.steps)
    assert len(run.steps) == 2 and run.steps[0].seconds == 3 and run.steps[0].result == "Writer"
    previews, revision = delivered_previews(run)
    assert revision is None
    assert previews["bird_out/paris.docx"]["pages"][0]["alt"] == "La Seine"
    assert previews["bird_out/ville.pptx"]["slides"][0]["title"] == "Ville"


def test_native_workbook_rebuilds_an_excerpt_without_claiming_a_render(turn):
    _make(turn, "make_excel")
    assert collect(*turn) == 1
    run = turn[-1]
    previews, _ = delivered_previews(run)
    assert previews["bird_out/loyers.xlsx"]["excerpt"]
    assert not run.steps[0].info["workbook"]["rendered"]


@pytest.mark.parametrize(("writer", "content", "issue"), [
    ("make_word", "empty", "empty"), ("make_deck", "empty", "empty"),
    ("make_deck", "incomplete", "incomplete"), ("make_deck", "title_missing", "incomplete"),
])
def test_unusable_package_cannot_hide_a_valid_peer_or_publish_its_own_pdf(turn, writer, content, issue):
    peer = "make_word" if writer == "make_deck" else "make_deck"
    _make(turn, writer, content=content, pdf=True)
    _make(turn, peer)
    assert collect(*turn) == 1
    chat, run = turn[-2:]
    assert [s.tool for s in run.steps] == [peer]
    assert run.report["office_delivery_issues"] == {writer: issue}
    assert run.answer == "CLI verdict" and run.stop_reason == "finish"
    assert list((chat / "bird_out").iterdir()) == [chat / run.files[0]]


@pytest.mark.parametrize(("tool", "content"), [
    ("make_word", "picture"), ("make_word", "table"), ("make_deck", "picture"),
])
def test_visual_only_outputs_and_corrected_drafts_are_valid(turn, tool, content):
    _make(turn, tool, content="empty")
    _make(turn, tool, content=content)
    assert collect(*turn) == 1
    run = turn[-1]
    assert "office_delivery_issues" not in run.report
    assert len(run.files) == 1 and "-2." in run.files[0]


@pytest.mark.parametrize("tool", ["make_word", "make_deck"])
@pytest.mark.parametrize("render", [False, True])
def test_unrendered_or_damaged_preview_does_not_hide_verified_file(turn, tool, render):
    def damage(rec):
        if render:
            rec["step"]["info"]["preview"]["media"].clear()

    work = _make(turn, tool, render=render, change=damage)
    chat, run = turn[-2:]
    assert collect(*turn) == 1
    assert run.report["office_preview_missing"]
    assert delivered_previews(run) == ({}, None)
    assert (chat / run.files[0]).read_bytes() == (work / run.files[0]).read_bytes()


@pytest.mark.parametrize("case", ["owner", "tid", "revoked", "mode", "expired"])
def test_check_session_before_opening_any_call(turn, monkeypatch, case):
    db, tid, owner, chat, run = turn
    _make(turn)
    monkeypatch.setattr(db, "get_call", lambda *_: pytest.fail("read before authentication"))
    if case == "owner":
        owner = session.owner_key(_SECRET, "other")
    elif case == "tid":
        tid = session.new_tid()
    elif case == "revoked":
        db.revoke(tid)
    elif case == "mode":
        db.update_session(tid, lambda row: {**row, "mode": "agent"})
    else:
        db.update_session(tid, lambda row: {**row, "exp": 0})
    with pytest.raises(ValueError, match="office_delivery"):
        collect(db, tid, owner, chat, run)
    assert not run.files and not run.steps and not list(chat.iterdir())


@pytest.mark.parametrize("case", ["../paris.docx", "bird_out/../paris.docx", "bird_out//paris.docx",
                                  "/tmp/paris.docx", "bird_out/.paris.docx", "wrong_name", "wrong_tool",
                                  "wrong_bytes", "wrong_size", "missing_record", "input"])
def test_only_bound_verified_files(turn, case, monkeypatch):
    db, tid, owner, chat, run = turn

    def change(rec):
        if case == "wrong_name":
            rec["step"]["info"]["document"]["file"] = "other.docx"
        elif case == "wrong_tool":
            rec["step"]["tool"] = "make_deck"
        elif case == "wrong_size":
            rec["files"][0]["size"] += 1
        elif case == "missing_record":
            rec["files"] = []
        elif case == "input":
            rec["files"][0].update(db.load_session(tid)[0]["state"]["files"]["bird_out/previous.docx"])
            del rec["files"][0]["own"]
        elif case == "wrong_bytes":
            monkeypatch.setattr(db, "get_file", lambda *_: b"x" * rec["files"][0]["size"])
        else:
            rec["files"][0]["name"] = case

    _make(turn, change=change)
    with pytest.raises(ValueError, match="office_delivery"):
        collect(*turn)
    assert not run.files and not run.steps and not list(chat.iterdir())


def test_failed_calls_and_inputs_alone_deliver_nothing(turn):
    _make(turn, status="error")
    chat, run = turn[-2:]
    assert collect(*turn) == 0
    assert not run.files and not run.steps and not list(chat.iterdir())


@pytest.mark.parametrize("case", ["collision", "symlink"])
def test_rollback_without_overwriting_existing_files_or_following_links(turn, case):
    chat, run = turn[-2:]
    _make(turn, pdf=True)
    out = chat / "bird_out"
    out.mkdir()
    if case == "collision":
        (out / "runner").mkdir()
        (out / "runner/paris.pdf").write_bytes(b"keep")
    else:
        (out / "runner").symlink_to(chat.parent, target_is_directory=True)
    with pytest.raises(ValueError, match="office_delivery"):
        collect(*turn)
    assert not run.files and not run.steps and not (out / "paris.docx").exists()
    assert not (chat.parent / "paris.pdf").exists()
    if case == "collision":
        assert (out / "runner/paris.pdf").read_bytes() == b"keep"
