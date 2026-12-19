"""From the actual Office writers and the MCP store to the chat, without a model or network."""

import base64
import hashlib
import json
import time
import zipfile
from dataclasses import asdict
from io import BytesIO
from types import SimpleNamespace

import pytest
from docx import Document
from openpyxl import Workbook
from PIL import Image
from pptx import Presentation

from birds.engine import execute, session, store
from birds.harness import agentfirst, deckcode, deckrender, doccode, docrender
from birds.harness.agent import Run, Step
from birds.web import delivery_previews, office_delivery
from birds.web.delivery_previews import delivered_previews
from birds.web.office_delivery import collect

_SECRET = b"test-signing-secret-0123456789abcdef"
_OWNER = session.owner_key(_SECRET, "one")
_SCRIPT = 'from birddeck import Deck\nd = Deck("Ville")\nd.cover()\nd.save()'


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


def _write(ctx, tool, render, pdf, content, base=None, seconds=1):
    raw, jpeg = BytesIO(), BytesIO()
    Image.new("RGB", (18, 12), "orange").save(jpeg, "JPEG")
    images = [jpeg.getvalue()] if render else []
    if content == "truncated":
        # A partial scan from the renderer, before preview keys and file fingerprints are calculated.
        images = [jpeg.getvalue()[:-8]]
    if tool == "make_deck":
        deck = Presentation()
        slide = deck.slides.add_slide(deck.slide_layouts[0])
        if content == "empty":
            slide.notes_slide.notes_text_frame.text = "Private notes do not count as a slide."
        elif content == "picture":
            slide.shapes.add_picture(BytesIO(jpeg.getvalue()), 0, 0)
        else:
            slide.shapes.title.text = "Ville"
        if content in ("title_missing", "separator"):
            deck.slides.add_slide(deck.slide_layouts[6])
        manifest = {"title": "Ville", "slides": [{"n": 1, "layout": "cover", "title": "Ville"}]}
        if content in ("incomplete", "title_missing"):
            manifest["slides"].append({"n": 2, "layout": "timeline", "title": "Lost slide"})
        if content == "separator":
            manifest["slides"].append({"n": 2, "layout": "blank", "title": ""})
        if content == "long":
            for n in range(2, 32):
                deck.slides.add_slide(deck.slide_layouts[0]).shapes.title.text = str(n)
                manifest["slides"].append({"n": n, "layout": "cover", "title": str(n)})
            images *= 31  # identical pixels are allowed for intentionally repeated slides
        deck.save(raw)
        defects = ["private layout issue"] if content == "overlap" else []
        return deckcode._deliver(ctx, Run(), "private script", raw.getvalue(), manifest, images, defects, base, seconds)
    elif tool == "make_excel":
        wb = Workbook()
        manifest = {"title": "Loyers"}
        if content == "empty":
            wb.active["A1"] = " \u200b\xa0"
            wb.active["C5"].number_format = "0.00"
            wb.create_sheet("private").sheet_state = "hidden"
            wb["private"]["A1"] = "Invisible"
        else:
            wb.active.append(["Ville", "Loyer"])
            wb.active.append(["Paris", 28])
        if content == "missing_sheet":
            manifest["sheets"] = [{"name": "Sheet"}, {"name": "private"}]
        if content == "missing_chart":
            manifest["charts"] = 1
        wb.save(raw)
        rendered = docrender.Rendered(pdf=b"%PDF-1.6\n%%EOF" if pdf else b"")
        if content == "rendered":
            rendered = docrender.Rendered(images, pages=1)
        return doccode._deliver(ctx, "xlsx", "private script", raw.getvalue(), manifest,
                                rendered, [], base, 1, [], pdf)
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
        return doccode._deliver(ctx, "docx", "private script", raw.getvalue(), {"title": "Paris"}, rendered, [],
                                base, 1, [], pdf)


def _make(turn, tool="make_word", render=True, pdf=False, change=None, status="done", content="normal"):
    db, tid, owner, chat, _ = turn
    work = chat.parent / "mcp"
    row = db.load_session(tid)[0]
    ctx = SimpleNamespace(workspace=work, files=[], step_info={})
    _write(ctx, tool, render, pdf, content)
    files = execute._harvest(db, row, SimpleNamespace(cfg=ctx, ctx=ctx), 0)
    office_delivery.draft_issue(tool, ctx.step_info, files, work, "fr")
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


@pytest.mark.parametrize("value", [0, False, "=SUM(1,2)", "Paris"])
def test_workbook_evidence_keeps_single_cells_without_a_formula_cache(value):
    wb = Workbook()
    wb.active["A1"] = value
    data = BytesIO()
    wb.save(data)
    assert office_delivery._content_issue(data.getvalue(), "xlsx", {}, {}) is None


def test_native_chart_must_be_on_the_declared_sheet_and_have_a_series():
    from openpyxl.chart import BarChart, Reference

    from birds.harness import guard

    wb = Workbook()
    source = wb.active
    source["A1"], source["A2"] = 20, 30
    source.sheet_state = "hidden"
    dashboard = wb.create_sheet("Dashboard")
    chart = BarChart()
    dashboard.add_chart(chart, "A1")

    def saved():
        data = BytesIO()
        wb.save(data)
        return data.getvalue()

    manifest = {"charts": 1, "sheets": [{"name": "Dashboard", "blocks": [{"kind": "chart"}]}]}
    with pytest.raises(guard.ToolError, match="declared chart is missing"):
        doccode._check_workbook(saved(), manifest)
    chart.add_data(Reference(source, min_col=1, min_row=1, max_row=2))
    data = saved()
    doccode._check_workbook(data, manifest)
    assert office_delivery._content_issue(data, "xlsx", manifest, {}) is None
    manifest["sheets"][0]["name"] = source.title
    with pytest.raises(guard.ToolError, match="declared chart is missing"):
        doccode._check_workbook(data, manifest)


def test_workbook_with_a_visible_picture_is_not_empty():
    from openpyxl.drawing.image import Image as Picture

    wb = Workbook()
    png = BytesIO()
    Image.new("RGB", (18, 12), "orange").save(png, "PNG")
    wb.active.add_image(Picture(png), "B2")
    data = BytesIO()
    wb.save(data)
    assert office_delivery._content_issue(data.getvalue(), "xlsx", {}, {}) is None


@pytest.mark.parametrize("repair", [True, False])
def test_last_writer_result_per_format_drives_all_notices(turn, repair):
    from birds.web import office_turn

    def warning(rec):
        rec["step"]["info"]["document"]["defects"] = 1

    _make(turn, "make_word", render=False, change=warning)
    if repair:
        _make(turn, "make_word")
    _make(turn, "make_deck")
    assert collect(*turn) == 2 + repair
    chat, run = turn[-2:]
    office_turn._check_delivery(run, office_turn.PAIR, chat, None, "fr")
    assert not run.report.get("atelier_incomplete")
    assert run.answer.endswith("CLI verdict")
    if repair:
        assert run.answer == "CLI verdict" and run.report == {"cli": True}
    else:
        assert "Word" in run.answer and "1 point à vérifier" in run.answer and "PowerPoint" not in run.answer
        assert run.report["office_quality_warning"] and run.report["office_preview_missing"]


@pytest.mark.parametrize(("writer", "content", "issue"), [
    ("make_word", "empty", "empty"), ("make_deck", "empty", "empty"),
    ("make_excel", "empty", "empty"), ("make_excel", "missing_sheet", "incomplete"),
    ("make_excel", "missing_chart", "incomplete"),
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


@pytest.mark.parametrize("tool,slot", [("make_deck", "deck"), ("make_word", "document")])
@pytest.mark.parametrize("failure,language", [("missing", "fr"), ("truncated", "en")])
def test_unavailable_render_cannot_confirm_a_clean_layout(turn, tool, slot, failure, language):
    from birds.web import office_turn

    work = _make(turn, tool, render=failure != "missing", content=failure)
    chat, run = turn[-2:]
    claim = "La mise en page a été vérifiée." if language == "fr" else "All checks passed."
    run.answer = claim + " Paris."
    assert collect(*turn) == 1
    office_turn._check_delivery(run, tool, chat, None, language)
    assert claim not in run.answer and "Paris." in run.answer
    assert run.report["office_quality_warning"] and run.report["office_preview_missing"]
    assert not run.report.get("atelier_incomplete")
    meta = run.steps[0].info[slot]
    assert meta["rendered"] is False and meta["checked"] is False
    assert delivered_previews(run) == ({}, None)
    assert (chat / run.files[0]).read_bytes() == (work / run.files[0]).read_bytes()


def test_word_preview_of_another_version_with_same_page_count_is_discarded(turn):
    def swap(rec):
        image = BytesIO()
        Image.new("RGB", (18, 12), "blue").save(image, "JPEG")
        previous = docrender.Rendered([image.getvalue()], texts=["Earlier wording"], pages=1)
        rec["step"]["info"]["preview"] = docrender.preview({"title": "Paris"}, previous, "docx")

    work = _make(turn, "make_word", pdf=True, change=swap)
    chat, run = turn[-2:]
    assert collect(*turn) == 2
    assert run.report["office_preview_missing"] and delivered_previews(run) == ({}, None)
    assert run.files == ["bird_out/paris.docx", "bird_out/runner/paris.pdf"]
    assert all((chat / rel).read_bytes() == (work / rel).read_bytes() for rel in run.files)


def test_capped_deck_keeps_only_its_own_excerpt_without_a_full_visual_verdict(turn):
    from birds.web import office_turn

    _make(turn, "make_deck", content="long")
    chat, run = turn[-2:]
    run.answer = "All checks passed. Paris."
    assert collect(*turn) == 1
    office_turn._check_delivery(run, "make_deck", chat, None, "en")
    assert "All checks passed" not in run.answer and "Paris." in run.answer
    assert run.report["office_quality_warning"] and not run.report.get("office_preview_missing")
    preview = delivered_previews(run)[0][run.files[0]]
    assert preview["total"] == 31 and len(preview["slides"]) == 30
    manifest = deckcode.embedded((chat / run.files[0]).read_bytes())[1]
    assert manifest["preview_keys"] == [s["shapes"][0]["img"] for s in preview["slides"]]


@pytest.mark.parametrize("tool,content", [("make_deck", "long"), ("make_excel", "rendered")])
def test_render_cannot_supply_its_own_evidence_of_the_correct_revision(turn, tool, content):
    def stale(rec):
        image = BytesIO()
        Image.new("RGB", (18, 12), "blue").save(image, "JPEG")
        prev = (deckrender.preview({}, [image.getvalue()] * 31) if tool == "make_deck" else
                docrender.preview({}, docrender.Rendered([image.getvalue()], pages=1), "xlsx"))
        info = rec["step"]["info"]
        info["preview"] = prev
        # Even if the images were swapped before the call was sealed, the
        # ordered keys embedded by the writer must still match those pages.
        original = (turn[-2].parent / "mcp" / rec["files"][0]["name"]).read_bytes()
        info["preview_digest"] = office_delivery.preview_digest(
            tool, original, info["deck" if tool == "make_deck" else "workbook"], prev)

    _make(turn, tool, content=content, change=stale)
    assert collect(*turn) == 1
    run = turn[-1]
    assert run.report["office_preview_missing"] and delivered_previews(run) == ({}, None)
    assert not run.steps[0].info["deck" if tool == "make_deck" else "workbook"]["rendered"]


def test_current_excel_pages_are_still_visible_without_a_recalculation_claim(turn):
    _make(turn, "make_excel", content="rendered")
    assert collect(*turn) == 1
    run = turn[-1]
    assert delivered_previews(run)[0][run.files[0]]["rendered"]
    assert "checked" not in run.steps[0].info["workbook"]
    assert "preview_digest" not in run.steps[0].info


@pytest.mark.parametrize("tamper", [False, True])
def test_a_positive_status_cannot_hide_a_recorded_layout_defect(turn, tamper):
    def clear(rec):
        rec["step"]["info"]["deck"]["defects"] = 0

    _make(turn, "make_deck", content="overlap", change=clear if tamper else None)
    assert collect(*turn) == 1
    info = turn[-1].steps[0].info
    assert info["deck"]["checked"] is False and info["deck"]["defects"] == 1
    assert ("preview" in info) is not tamper and "private layout issue" not in repr(info)


def test_a_failed_final_render_evicts_the_streamed_preview_for_that_step(turn):
    from birds.web import office_turn

    _make(turn, "make_word", render=False)
    chat, run = turn[-2:]
    existing = {"preview": {"kind": "document", "rendered": True, "title": "Previous"},
                "preview_file": "paris.docx", "engine": True}
    run.steps = [Step(0, "mcp__bird__make_word", {}, info=existing)]
    assert collect(*turn) == 1
    office_turn._check_delivery(run, "make_word", chat, None, "fr")
    assert delivered_previews(run) == ({}, None)
    assert "preview" in existing and "preview_file" not in run.steps[0].info
    assert run.report["office_quality_warning"] and run.report["office_preview_missing"]


@pytest.mark.parametrize("ext", ["pptx", "docx"])
@pytest.mark.parametrize("case", ["intact", "swapped", "old_file", "missing", "malformed"])
def test_only_the_render_returned_for_this_edit_can_survive_collection(tmp_path, monkeypatch, ext, case):
    def render(color):
        image = BytesIO()
        Image.new("RGB", (48, 24), color).save(image, "JPEG")
        pixels = [image.getvalue()]
        if ext == "pptx":
            return deckrender.preview({"slides": [{"title": color}]}, pixels)
        return docrender.preview({}, docrender.Rendered(pixels, texts=[color], pages=1), ext)

    path = tmp_path / "bird_out" / ("Paris-v2." + ext)
    path.parent.mkdir()
    if ext == "pptx":
        doc = Presentation()
        doc.slides.add_slide(doc.slide_layouts[0]).shapes.title.text = "Paris"
    else:
        doc = Document()
        doc.add_paragraph("Paris")
    doc.save(path)
    data = path.read_bytes()
    files = [{"name": "bird_out/" + path.name, "fkey": execute._fkey(data)}]
    step = Step(0, "edit_office_file", {}, info={"office": {"file": path.name, "version": 2}})
    turn = SimpleNamespace(cfg=None, lang="fr", ctx=SimpleNamespace(request="page 1"))
    monkeypatch.setattr(delivery_previews, "render_copy", lambda *args: render("orange"))
    assert execute._revision_images({"exp": time.time() + 300}, turn, step, files, tmp_path)
    if case == "swapped":
        step.info["preview"] = render("blue")
    elif case == "old_file":
        step.info["preview_fkey"] = execute._fkey(b"previous")
    elif case == "missing":
        del step.info["preview"]
    elif case == "malformed":
        step.info["preview"] = ["broken"]
    output = office_delivery._office_info(step.tool, step.info, path, data)
    if case == "intact":
        assert output["preview"]["media"] == render("orange")["media"]
        assert output["office"]["rendered"] is True
    else:
        assert "preview" not in output
        assert output["office"]["checked"] is False
    assert "preview_fkey" not in output and "preview_digest" not in output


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


@pytest.fixture
def writer(turn, monkeypatch):
    """Run the actual MCP path and native writers with a synthetic output instead of a remote Runner."""
    db, tid, *_ = turn
    monkeypatch.setenv("BIRD_DECK_NATIVE", "1")
    monkeypatch.setenv("BIRD_DOCS_NATIVE", "1")
    backend = SimpleNamespace(config={"runner_url": "http://127.0.0.1:1", "runner_token": "fixture"})
    ex = execute.Executor(db, lambda _: backend)

    def stub(tool):
        def produce(agent, args, run, ctx):
            base = None
            if path := args.get("path"):
                base = deckcode._base(ctx, path) if tool == "make_deck" else doccode._base(ctx, path, "docx")
            return _write(ctx, tool, True, True, args["code"].splitlines()[-1], base, seconds=len(ctx.files) + 1)
        return produce

    for tool in ("make_word", "make_deck", "make_excel"):
        monkeypatch.setitem(agentfirst._RUN, tool, stub(tool))

    def call(tool, cid, content, path=None):
        args = {"code": "# Synthetic writer output\n" + content}
        if path:
            args["path"] = path
        return ex.call(db.load_session(tid)[0], tool, args, cid)

    return call


@pytest.mark.parametrize(("tool", "content", "name", "detail", "issue"), [
    ("make_word", "empty", "paris.docx", "corps du document est vide", "empty"),
    ("make_excel", "empty", "loyers.xlsx", "feuilles visibles sont vides", "empty"),
    ("make_excel", "missing_sheet", "loyers.xlsx", "feuille annoncée manque", "incomplete"),
    ("make_excel", "missing_chart", "loyers.xlsx", "graphique annoncé manque", "incomplete"),
    ("make_deck", "empty", "ville.pptx", "diapositives sont vides", "empty"),
    ("make_deck", "incomplete", "ville.pptx", "1 diapositive au lieu de 2", "incomplete"),
    ("make_deck", "title_missing", "ville.pptx", "diapositive 2 est vide", "incomplete"),
])
def test_mcp_identifies_the_failed_draft_without_a_retry_or_a_false_success(turn, writer, tool, content, name,
                                                                          detail, issue):
    db, tid, owner, chat, run = turn
    result = writer(tool, "draft", content)
    assert result.status == "error" and result.is_error and not result.images
    assert detail in result.text and f'path="{name}"' in result.text and tool in result.text
    assert not any(token in result.text for token in ("File created", "private", "Lost slide", "bird_out/"))
    record = db.get_call(owner, tid, "draft")
    assert record["step"]["error"] == "office_" + issue and "preview" not in record["step"]["info"]
    assert record["step"]["result"] == result.text[:200]
    same = writer(tool, "draft", "normal")
    assert same.replayed and same.is_error and same.text == result.text
    assert db.load_session(tid)[0]["state"]["calls"] == 1
    assert collect(*turn) == 0 and not list(chat.iterdir())
    assert run.report["office_delivery_issues"] == {tool: issue}
    assert run.answer == "CLI verdict" and run.stop_reason == "finish"


@pytest.mark.parametrize("tool", ["make_word", "make_deck", "make_excel"])
def test_missing_native_output_cannot_confirm_success_or_publish_its_pdf(turn, writer, monkeypatch, tool):
    db, tid, owner, chat, run = turn
    produce = agentfirst._RUN[tool]

    def vanished(agent, args, current, ctx):
        result = produce(agent, args, current, ctx)
        (ctx.workspace / ctx.files[0]).unlink()
        return result

    monkeypatch.setitem(agentfirst._RUN, tool, vanished)
    result = writer(tool, "lost", "normal")
    assert result.is_error and result.status == "error" and not result.images
    assert "Fichier non livré" in result.text and "created" not in result.text
    record = db.get_call(owner, tid, "lost")
    assert record["step"]["error"] == "office_unreadable"
    assert not record["files"] and "preview" not in record["step"]["info"]
    assert collect(*turn) == 0 and not run.files and not list(chat.iterdir())
    assert writer(tool, "lost", "normal").replayed
    assert db.load_session(tid)[0]["state"]["calls"] == 1


@pytest.mark.parametrize(("lang", "failure"), [("fr", "budget"), ("en", "missing"), ("fr", "damaged")])
def test_only_the_pdf_is_lost_on_companion_failure(turn, writer, monkeypatch, lang, failure):
    from birds.web import office_turn

    db, tid, owner, chat, run = turn
    produce = agentfirst._RUN["make_word"]
    db.update_session(tid, lambda row: {**row, "lang": lang, "limits": {**row["limits"], "file_bytes": 60_000}})

    def incomplete(agent, args, current, ctx):
        result = produce(agent, args, current, ctx)
        pdf = ctx.workspace / ctx.files[-1]
        if failure == "budget":
            pdf.write_bytes(b"%PDF-1.6\n" + b"x" * 40_000 + b"\n%%EOF")
            ctx.files.reverse()  # A list order must not decide which format survives.
        elif failure == "missing":
            pdf.unlink()
        else:
            pdf.write_bytes(b"private broken PDF")
        return result

    monkeypatch.setitem(agentfirst._RUN, "make_word", incomplete)
    result = writer("make_word", "first", "normal")
    assert not result.is_error and result.status == "done"
    assert "paris.docx" in result.text and "paris.pdf" not in result.text and "private" not in result.text
    assert ("PDF" in result.text and ("non joint" if lang == "fr" else "not attached") in result.text)
    assert writer("make_word", "first", "normal").text == result.text
    record = db.get_call(owner, tid, "first")
    assert [f["name"] for f in record["files"]] == ["bird_out/paris.docx"]
    assert not record["step"]["info"]["document"]["pdf"]
    assert db.load_session(tid)[0]["state"]["calls"] == 1
    assert collect(*turn) == 1 and run.files == ["bird_out/paris.docx"]
    assert Document(chat / run.files[0]).paragraphs[0].text == "La Seine"
    assert delivered_previews(run)[0][run.files[0]]["pages"][0]["alt"] == "La Seine"
    run.answer = "Le PDF est prêt. Deux options." if lang == "fr" else "The PDF is ready. Two options."
    office_turn._check_delivery(run, "make_word", chat, None, lang)
    assert run.report["atelier_incomplete"] and "PDF" in run.answer and "options" in run.answer
    assert "PDF est prêt" not in run.answer and "PDF is ready" not in run.answer


def test_a_later_revision_can_use_the_preserved_word_file_and_supply_a_valid_pdf(turn, writer, monkeypatch):
    from birds.web import office_turn

    db, tid, _, chat, run = turn
    with monkeypatch.context() as first:
        original = db.put_file

        def decline_copy(owner, turn_id, key, data, limit):
            if data.startswith(b"%PDF-"):
                raise store.StoreError("limit_bytes")
            return original(owner, turn_id, key, data, limit)

        first.setattr(db, "put_file", decline_copy)
        assert "PDF non joint" in writer("make_word", "w1", "normal").text
        assert "PDF non joint" in writer("make_excel", "x1", "normal").text
    assert "paris-v2.pdf" in writer("make_word", "w2", "table", "paris.docx").text
    assert collect(*turn) == 4
    assert run.files == ["bird_out/paris.docx", "bird_out/loyers.xlsx", "bird_out/paris-v2.docx",
                         "bird_out/runner/paris-v2.pdf"]
    assert db.load_session(tid)[0]["state"]["calls"] == 3
    office_turn._check_delivery(run, "make_word", chat, None, "fr")
    assert not run.report.get("atelier_incomplete") and run.answer == "CLI verdict"


@pytest.mark.parametrize("fits", [True, False])
def test_chat_checks_the_download_limit_of_the_matching_pdf_too(turn, writer, fits):
    from birds.web import office_turn

    _, _, _, chat, run = turn
    assert writer("make_word", "file", "normal").status == "done"
    assert collect(*turn) == 2
    limit = (chat / run.files[0]).stat().st_size
    if not fits:
        (chat / run.files[1]).write_bytes(b"%PDF-1.6\n" + b"x" * limit + b"\n%%EOF")
    run.answer = "The PDF is ready."
    office_turn._check_delivery(run, "make_word", chat, limit, "en")
    if fits:
        assert run.answer == "The PDF is ready." and not run.report.get("atelier_incomplete")
    else:
        assert run.report["atelier_incomplete"] and "PDF is ready" not in run.answer
        assert "Word file is available" in run.answer and "PDF copy" in run.answer


def test_an_over_budget_native_file_never_degrades_to_its_companion(turn, writer):
    db, tid, owner, chat, run = turn
    db.update_session(tid, lambda row: {**row, "limits": {**row["limits"], "file_bytes": 512}})
    result = writer("make_word", "full", "normal")
    assert result.is_error and result.text == execute.FILE_SPACE["fr"]
    assert not db.get_call(owner, tid, "full")["files"]
    assert collect(*turn) == 0 and not run.files and not list(chat.iterdir())


def test_mcp_repeated_corrections_use_the_actual_draft_and_deliver_only_verified_files(turn, writer):
    assert writer("make_word", "w1", "empty").is_error
    second = writer("make_word", "w2", "empty", "paris.docx")
    assert second.is_error and 'path="paris-v2.docx"' in second.text
    assert writer("make_deck", "d1", "separator").status == "done"
    fixed = writer("make_word", "w3", "table", "paris-v2.docx")
    assert fixed.status == "done" and "paris-v3.docx" in fixed.text
    assert collect(*turn) == 3
    run = turn[-1]
    assert run.files == ["bird_out/ville.pptx", "bird_out/paris-v3.docx", "bird_out/runner/paris-v3.pdf"]
    assert "office_delivery_issues" not in run.report


def test_mcp_failed_revision_is_not_masked_by_an_earlier_success(turn, writer):
    assert writer("make_deck", "v1", "picture").status == "done"
    assert writer("make_deck", "v2", "incomplete", "ville.pptx").is_error
    assert collect(*turn) == 1
    assert turn[-1].files == ["bird_out/ville.pptx"]
    assert turn[-1].report["office_delivery_issues"] == {"make_deck": "incomplete"}


@pytest.mark.parametrize("ext", ["docx", "pptx"])
@pytest.mark.parametrize("case", ["edited", "failed_retry", "variants", "branch", "over_limit", "withheld"])
def test_chat_cards_after_two_edits_of_one_selected_file(tmp_path, ext, case):
    """Keep the history, but never offer an intermediate correction as a second final document."""
    from birds.web import office_turn
    from birds.web.backends import inline_file
    from tests.test_engine_execute import fresh, world
    from tests.test_office_review_target import package

    original = f"Plan-v1.{ext}" if case == "branch" else f"Plan.{ext}"
    rel = ".bird_made/0001/" + original
    request = "Remplace 2024 par 2026 et Paris par Lyon dans le titre."
    if case != "branch":
        request = f"Modifie « {original} ».\n" + request
    if case == "variants":
        request += " Fournis les deux versions."
    db, ex, token, session_row = world(["read_file"], request, mode="work-docs", web="off",
                                       context={"office_revision": rel})
    data = source = package(ext, "Paris 2024")
    execute.attach(db, session_row, rel, data)
    run = Run(lang="fr", answer="Voici le fichier corrigé.")
    tool = "edit_office_file"
    for version, (find, replace) in enumerate([("2024", "2026"), ("Paris", "Lyon")], 1):
        state = fresh(db, token)
        # An explicit v1 path outside an editor review can produce two distinct branches from v1.
        revision = (1, source) if case == "branch" else (version, data)
        args = {"path": original, "base_revision": f"v{revision[0]}-" + hashlib.sha256(revision[1]).hexdigest(),
                "operations": [{"op": "replace_text", "find": find, "replace": replace}]}
        result = ex.call(state, tool, args, f"edit{version}")
        assert result.status == "done"
        run.steps.append(Step(version, tool, {}))
        record = db.get_call(state["owner"], state["tid"], result.call_id)
        data = db.get_file(state["owner"], state["tid"], record["files"][0]["fkey"])
    if case == "failed_retry":
        # A stale edit after both writes must not turn either into a successful third correction.
        assert ex.call(fresh(db, token), tool, args, "stale").is_error
        run.steps.append(Step(3, tool, {}, error="engine_tool"))
    if case == "branch":
        assert record["widgets"][0]["from"] == 1
    assert collect(db, state["tid"], state["owner"], tmp_path, run) == 2
    assert run.files == [f"bird_out/Plan-v2.{ext}", f"bird_out/Plan-v3.{ext}"]
    assert all((tmp_path / path).is_file() for path in run.files)
    office_turn._check_delivery(run, "make_word" if ext == "docx" else "make_deck", tmp_path, None, "fr")
    if case == "failed_retry":
        assert run.report["atelier_incomplete"] and "dernière modification" in run.answer
    previews, revision = delivered_previews(run)
    outputs = [(path, inline_file(tmp_path / path, previews.get(path),
                                  1 if path == revision and case == "over_limit" else 1_000_000))
               for path in run.files]
    if case == "withheld":
        outputs.pop()  # A separate slide check can reject the latest file after collection.
    cards = delivery_previews.delivery_cards(run, outputs)
    if case in {"variants", "branch", "over_limit", "withheld"}:
        assert cards == [entry for _, entry in outputs]
        assert cards[0]["data"]
        return
    assert [card["name"] for card in cards] == [f"Plan-v3.{ext}"]
    raw = base64.b64decode(cards[0]["data"])
    assert raw == data
    title = (Document(BytesIO(raw)).paragraphs[0].text if ext == "docx"
             else Presentation(BytesIO(raw)).slides[0].shapes.title.text)
    assert title == "Lyon 2026"
    # Two files in the same turn would make an otherwise unambiguous follow-up impossible.
    made = [{"turn": 1, "name": original}, *[dict(card, turn=2) for card in cards]]
    made[1]["content"] = cards[0]["data"]
    assert office_turn._revision(SimpleNamespace(made=made), "Remplace Lyon par Dijon dans le titre.") == (
        ".bird_made/0002/" + cards[0]["name"], raw)


def test_mcp_feedback_uses_the_turn_language_and_omits_parser_errors(turn, writer, monkeypatch):
    db, tid, *_ = turn
    db.update_session(tid, lambda row: {**row, "lang": "en"})
    assert "Slide 2 is empty" in writer("make_deck", "draft", "title_missing").text

    def broken_parser(data):
        raise ValueError("private diagnostic")

    monkeypatch.setattr(deckcode, "embedded", broken_parser)
    failed = writer("make_deck", "unreadable", "normal")
    assert failed.is_error and "could not be verified" in failed.text and "private" not in failed.text


def test_an_error_record_cannot_promote_an_otherwise_valid_package(turn):
    _make(turn, status="error", change=lambda rec: rec["step"].update(error="office_empty"))
    with pytest.raises(ValueError, match="office_delivery"):
        collect(*turn)
    assert not turn[-1].files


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


def test_mcp_reissues_collect_one_deck_with_its_own_preview(turn, writer):
    db, tid, owner, chat, run = turn
    for cid in ("one", "two", "three"):
        assert not writer("make_deck", cid, "normal").is_error
    before = db.load_session(tid)
    copies = [db.get_file(owner, tid, f["fkey"]) for f in before[0]["state"]["files"].values() if not f.get("own")]
    assert sorted(deckcode.embedded(raw)[1]["seconds"] for raw in copies) == [1, 2, 3]
    assert collect(*turn) == 1
    assert db.load_session(tid) == before
    assert run.files == ["bird_out/ville.pptx"]
    assert list((chat / "bird_out").iterdir()) == [chat / run.files[0]]
    first = db.get_call(owner, tid, "one")["files"][0]
    assert (chat / run.files[0]).read_bytes() == db.get_file(owner, tid, first["fkey"])
    assert list(delivered_previews(run)[0]) == run.files
    assert len(run.steps) == 3  # keep the actual tool history


def test_reissue_does_not_hide_same_title_variant_or_explicit_revision(turn, writer):
    assert not writer("make_deck", "one", "normal").is_error
    assert not writer("make_deck", "two", "picture").is_error
    assert not writer("make_deck", "three", "normal", "ville.pptx").is_error
    assert collect(*turn) == 3
    assert turn[-1].files == ["bird_out/ville.pptx", "bird_out/ville-2.pptx", "bird_out/ville-v2.pptx"]


@pytest.mark.parametrize("broken_first", [False, True])
def test_reissue_keeps_the_copy_with_its_own_verified_preview(turn, broken_first):
    def damage(rec):
        rec["step"]["info"]["preview"]["media"].clear()

    _make(turn, "make_deck", change=damage if broken_first else None)
    _make(turn, "make_deck", change=None if broken_first else damage)
    assert collect(*turn) == 1
    run = turn[-1]
    assert run.files == ["bird_out/ville-2.pptx" if broken_first else "bird_out/ville.pptx"]
    assert list(delivered_previews(run)[0]) == run.files
    assert "office_preview_missing" not in run.report


def test_native_reissue_requires_the_same_parts_script_and_automatic_name(turn):
    work = _make(turn, "make_deck", content="picture")
    data = (work / "bird_out/ville.pptx").read_bytes()
    code, manifest = deckcode.embedded(data)
    key = deckcode.reissue_key("ville.pptx", data)
    assert key
    for name in ("ville-1.pptx", "ville-v2.pptx", "ville-final.pptx", "client/ville.pptx"):
        assert deckcode.reissue_key(name, data) is None
    assert deckcode.reissue_key("ville-2.pptx", deckcode.embed(data, code + " # edit", manifest)) != key
    assert deckcode.reissue_key("ville-2.pptx", b"unreadable") is None

    def repack(part=None):
        out = BytesIO()
        with zipfile.ZipFile(BytesIO(data)) as src, zipfile.ZipFile(out, "w") as dest:
            for name in reversed(src.namelist()):
                body = src.read(name)
                dest.writestr(zipfile.ZipInfo(name, (2001, 1, 1, 1, 1, 0)), body + (b" " if name == part else b""))
        return out.getvalue()

    assert deckcode.reissue_key("ville-12.pptx", repack()) == key
    # Even properties excluded from the edit fingerprint are part of the actual download.
    props = repack("docProps/core.xml")
    assert deckcode.fingerprint(props) == manifest["fp"]
    assert deckcode.reissue_key("ville-2.pptx", props) != key
    with zipfile.ZipFile(BytesIO(data)) as src:
        media = next(name for name in src.namelist() if name.startswith("ppt/media/"))
    assert deckcode.reissue_key("ville-2.pptx", repack(media)) is None  # stale embedded fingerprint
    deck = Presentation(BytesIO(data))
    deck.slides[0].notes_slide.notes_text_frame.text = "A confidential speaker note."
    raw = BytesIO()
    deck.save(raw)
    revised = deckcode.embed(raw.getvalue(), code, {**manifest, "fp": deckcode.fingerprint(raw.getvalue())})
    assert deckcode.reissue_key("ville-2.pptx", revised) != key


@pytest.fixture
def native_deck(turn, monkeypatch):
    """Run make_deck across fresh MCP contexts. Only the remote runner and its layout check are simulated."""
    from birds.harness import deckrender, runner

    db, tid, *_ = turn
    monkeypatch.setenv("BIRD_DECK_NATIVE", "1")
    backend = SimpleNamespace(config={"runner_url": "http://127.0.0.1:1", "runner_token": "fixture"})
    ex = execute.Executor(db, lambda _: backend)
    deck = Presentation()
    deck.slides.add_slide(deck.slide_layouts[0]).shapes.title.text = "Ville"
    raw, jpeg = BytesIO(), BytesIO()
    deck.save(raw)
    Image.new("RGB", (18, 12), "orange").save(jpeg, "JPEG")
    manifest = {"title": "Ville", "slides": [{"n": 1, "layout": "cover", "title": "Ville"}]}
    generated = []

    def remote(cfg, code, **kwargs):
        if "d.save()" in code:
            generated.append(code)
        return {"exit_code": 0}

    files = {"out.pptx": raw.getvalue(), "deck.json": json.dumps(manifest).encode()}
    monkeypatch.setattr(runner, "put_file", lambda *args: None)
    monkeypatch.setattr(runner, "execute", remote)
    monkeypatch.setattr(runner, "get_file", lambda cfg, session, name: files[name])
    monkeypatch.setattr(deckrender, "render", lambda *args: [jpeg.getvalue()])
    monkeypatch.setattr(deckrender, "check", lambda *args, **kwargs: [])

    def create(cid, **kwargs):
        return ex.call(db.load_session(tid)[0], "make_deck", {"code": _SCRIPT, **kwargs}, cid)

    return create, generated


def test_mcp_reuses_only_an_intact_checked_creation_in_this_turn(turn, native_deck):
    db, tid, owner, _, run = turn
    create, generated = native_deck
    assert "File created" in create("first").text
    before = db.load_session(tid)[0]["state"]
    assert "private" not in repr(before["carry"]["_last_deck"])
    assert "d.save()" not in repr(before["carry"]["_last_deck"])
    for cid in ("second", "third"):
        retry = create(cid)
        assert not retry.is_error and "already delivered" in retry.text
        assert not db.get_call(owner, tid, cid)["files"]
    after = db.load_session(tid)[0]["state"]
    assert after["calls"] == 3 and len(generated) == 1
    assert after["files"] == before["files"] and after["file_bytes"] == before["file_bytes"]
    assert collect(*turn) == 1
    assert list(delivered_previews(run)[0]) == run.files == ["bird_out/ville.pptx"]


@pytest.mark.parametrize("reason", ["failed", "unrendered", "modified", "revision", "other_script", "other_sources"])
def test_mcp_rebuilds_when_earlier_creation_cannot_be_reused(turn, native_deck, monkeypatch, reason):
    from birds.harness import deckrender
    from birds.web import office_delivery

    db, tid, *_ = turn
    create, generated = native_deck
    if reason == "failed":
        with monkeypatch.context() as first:
            first.setattr(office_delivery, "draft_issue", lambda *_: ("office_unreadable", "unreadable"))
            assert create("failed").is_error
    elif reason == "unrendered":
        with monkeypatch.context() as first:
            first.setattr(deckrender, "render", lambda *_: [])
            assert not create("unrendered").is_error
    elif reason in ("revision", "other_script"):
        assert not create("earlier", code=_SCRIPT + "\n# earlier version").is_error
        if reason == "revision":
            assert "ville-v2.pptx" in create("revision", path="ville.pptx").text
    elif reason == "modified":
        assert not create("earlier").is_error
        original = db.get_file
        key = db.load_session(tid)[0]["state"]["files"]["bird_out/ville.pptx"]["fkey"]
        monkeypatch.setattr(db, "get_file", lambda owner, t, k: b"replaced" if k == key else original(owner, t, k))
    else:
        assert not create("earlier").is_error
        monkeypatch.setattr(deckcode, "_sources", lambda _: [{"n": 1, "url": "https://example.org", "title": "Ville"}])
    assert "File created" in create("next").text
    assert len(generated) == (3 if reason == "revision" else 2)
