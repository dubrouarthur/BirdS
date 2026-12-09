"""The ``file_job`` tool in the chat (birds/harness/tools/actions.py, docs/RUNNER.md): the vetted file jobs of Bird's
remote computer, offered only with Bird Runner and a file at hand; the hint, the catalogue entry, and a whole turn
through a real local runner (« convertis ce PDF en JPG » with an attached PDF → JPEG downloads + the « Exécution »
card)."""

import json
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from birds import filejob_schemas
from birds.harness import Agent, Config, FakeClient, catalog, filejobs, guard, intents, router
from birds.harness.tools import TOOLS
from birds.tools import BIRD_TOOL_NAMES, EXTRA_TOOL_NAMES, PRODUCT_TOOL_NAMES
from birds.web.widgets import build_widgets
from tests.test_filejobs import pdf
from tests.test_runner import TOKEN, cfg_for, service  # noqa: F401 - the real runner service, started once

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import bench_filejob as BF  # noqa: E402

NOW = datetime(2026, 12, 9, 10, 0, tzinfo=ZoneInfo("Europe/Paris"))


class Tok:
    def apply_chat_template(self, messages, tools=None, enable_thinking=False, tokenize=False,
                            add_generation_prompt=False):  # fmt: skip
        return json.dumps({"tools": [t["function"]["name"] for t in tools or []], "messages": messages},
                          ensure_ascii=False)  # fmt: skip


def agent(cfg, outputs):
    return Agent(FakeClient(outputs), Tok(), cfg, search=None)


# ---------------------------------------------------------------- one source of truth: filejobs.JOBS


def test_the_schema_and_the_catalogue_list_exactly_the_vetted_jobs():
    schema = guard.SCHEMAS["file_job"]["properties"]
    assert schema["job"]["enum"] == list(filejobs.JOBS) == filejob_schemas.JOB_NAMES
    formats = {c for j in filejobs.JOBS.values() if "format" in j.params for c in j.params["format"].choices}
    assert set(schema["format"]["enum"]) == formats == set(catalog.BY_NAME["file_job"].args["format"].choices)
    assert schema["quality"]["enum"] == list(filejobs.JOBS["compress_pdf"].params["quality"].choices)
    params = {p for j in filejobs.JOBS.values() for p in j.params}
    assert params == set(schema) - {"job"} == set(catalog.BY_NAME["file_job"].args) - {"job"}
    assert catalog.BY_NAME["file_job"].args["job"].choices == tuple(filejobs.JOBS)
    assert "file_job" in EXTRA_TOOL_NAMES and "file_job" in PRODUCT_TOOL_NAMES and "file_job" in TOOLS
    assert "file_job" in guard.SIDE_EFFECT_TOOLS and "file_job" in guard.EXTERNAL_TOOLS
    for ex, args in catalog.BY_NAME["file_job"].examples:  # every example of the catalogue is a valid, checked job
        clean, why = catalog.check_args("file_job", args)
        assert clean == args, (ex, why)
        _, err = guard.validate_args("file_job", dict(args), PRODUCT_TOOL_NAMES)
        assert err is None, (ex, err)


# ---------------------------------------------------------------- the hint (intents.file_job)


@pytest.mark.parametrize("words,want,files", BF.FILEJOB_YES)
def test_the_hint_reads_the_job_and_its_parameters(words, want, files):
    hit = intents.file_job(words, "fr", files)
    assert hit is not None and hit.args == want and hit.keep_web is False


@pytest.mark.parametrize("words", BF.FILEJOB_NO)
def test_the_hint_stays_silent(words):
    assert intents.file_job(words) is None
    assert intents.file_job(words, "fr", BF.ALL_FILES) is None


def test_a_job_the_files_cannot_feed_is_not_hinted():
    assert intents.file_job("fusionne ces deux PDF", "fr", ["seul.pdf"]) is None  # one PDF: nothing to merge
    assert intents.file_job("convertis ce PDF en JPG", "fr", ["notes.docx"]) is None
    assert intents.file_job("convertis ce document en PDF", "fr", ["rapport.pdf"]) is None  # already a PDF
    assert intents.file_job("convertis-le en JPG", "fr", None) is None  # nothing says what « le » is


def test_a_job_asked_with_a_task_on_the_content_is_only_offered():
    for words in BF.OFFERED:
        hit = intents.file_job(words, "fr", BF.ALL_FILES)
        assert hit is not None and hit.args is None, words
        assert not intents.file_job_only(words)
    assert intents.file_job_only("convertis ce PDF en JPG")


def test_veto_and_grounding_of_what_the_router_writes():
    call = router.Call("file_job", {"job": "pdf_to_images", "format": "jpg"})
    assert router.veto_reason(call, "convertis ce PDF en JPG", attached=True) == ""
    assert router.veto_reason(call, "comment convertir un PDF en JPG ?", attached=True)
    assert router.veto_reason(call, "résume ce PDF", attached=True)
    assert router.veto_reason(call, "exporte ta réponse en PDF", attached=True)
    assert router.veto_reason(call, "mets-moi ça en images", attached=True) == ""  # unknown words: the model decides
    split = router.Call("file_job", {"job": "split_pdf", "pages": "2-4"})
    assert router.ground(split, "extrais les pages 2 à 4", "") == ""
    assert router.ground(router.Call("file_job", {"job": "split_pdf", "pages": "1-3"}), "extrais les 3 premières pages", "") == ""
    assert router.ground(router.Call("file_job", {"job": "split_pdf", "pages": "5-9"}), "extrais quelques pages", "")
    assert router.ground(router.Call("file_job", {"job": "pdf_to_images", "dpi": 300}), "convertis ce PDF en JPG", "")


# ---------------------------------------------------------------- offered only with Bird Runner AND a file


def test_offered_only_with_the_remote_computer_and_a_file(tmp_path):
    with_runner = Config(workspace=tmp_path, audit_file=None, runner_url="https://r.example", runner_token=TOKEN)
    without = Config(workspace=tmp_path, audit_file=None)
    assert "file_job" not in catalog.text("fr") and "file_job" not in {m.name for m in catalog.available()}
    a = agent(without, ["ok"])
    assert "file_job" not in a._allowed() and "file_job" not in router.available_names(without, a)
    a = agent(with_runner, ["Je n'ai aucun fichier à convertir."])
    assert "file_job" not in router.available_names(with_runner, a)  # no run yet: no file known
    run = a.run("convertis ce PDF en JPG")  # nothing attached: no job, the trained tool block as it was
    tools = json.loads(a.llm.prompts[0])["tools"]
    assert not run.steps and "file_job" not in tools and "file_job" not in a._allowed()
    assert "file_job" not in router.available_names(with_runner, a)
    pdf(tmp_path / "scan.pdf")
    a = agent(with_runner, ["Bonjour."])
    a.run("Écris un mail de relance à Paul")  # a file at hand, but an ordinary turn: the trained tools only
    tools = json.loads(a.llm.prompts[0])["tools"]
    assert tools == [n for n in BIRD_TOOL_NAMES if n in tools] and "file_job" in a._allowed()
    assert "file_job" in router.available_names(with_runner, a)
    assert "file_job(job*=pdf_to_images|" in catalog.text("fr", router.available_names(with_runner, a))
    a = agent(Config(workspace=tmp_path, audit_file=None), ["ok"])  # a file, no remote computer
    run = a.run("convertis ce PDF en JPG", attached=True)
    assert not any(s.tool == "file_job" for s in run.steps) and "file_job" not in json.loads(a.llm.prompts[0])["tools"]


def test_the_router_gets_the_hint_and_its_decision_is_checked(tmp_path):
    pdf(tmp_path / "scan.pdf")
    cfg = Config(workspace=tmp_path, audit_file=None, runner_url="https://r.example", runner_token=TOKEN)
    a = agent(cfg, [])
    a._job_names = ["scan.pdf"]
    names = router.available_names(cfg, a)
    base = router.file_job_base(a, "convertis ce PDF en JPG", None, True, "fr", names)
    assert base.tools() == ["file_job"] and base.modules[0].args == {"job": "pdf_to_images", "format": "jpg"}
    assert router.file_job_base(a, "résume ce PDF", None, True, "fr", names) is None
    assert router.file_job_base(a, "convertis ce PDF en JPG", None, True, "fr", names - {"file_job"}) is None
    prompt = router.messages("convertis ce PDF en JPG", hints=base, names=names)
    assert 'file_job {"job":"pdf_to_images","format":"jpg"}' in prompt[-1]["content"]
    schema = json.dumps(catalog.decision_schema(names))
    assert '"file_job"' in schema and '"ocr_pdf_or_image"' in schema
    assert '"file_job"' not in json.dumps(catalog.decision_schema(router.available_names(cfg)))
    good = {"modules": [{"tool": "file_job", "args": {"job": "pdf_to_images", "format": "jpg"}}], "agent": "off",
            "needs_web": False}  # fmt: skip
    d, dropped, vetoed = router.validate(good, "convertis ce PDF en JPG", names=names, attached=True)
    assert d.tools() == ["file_job"] and not dropped and not vetoed
    d, dropped, vetoed = router.validate(good, "résume ce PDF", names=names, attached=True)
    assert not d.modules and vetoed
    bad = {"modules": [{"tool": "file_job", "args": {"job": "rm_rf"}}], "agent": "off", "needs_web": False}
    d, dropped, _ = router.validate(bad, "convertis ce PDF en JPG", names=names, attached=True)
    assert not d.modules and dropped
    d, dropped, _ = router.validate(good, "convertis ce PDF en JPG", names=names - {"file_job"}, attached=True)
    assert not d.modules and dropped == [("file_job", "not in the catalogue")]
    plan = router.Plan(router.Decision([router.Call("file_job", {"job": "merge_pdf"})], "off", False, "model"))
    found = plan.found([])
    assert found[0].tool == "file_job" and found[0].args == {"job": "merge_pdf"}


# ---------------------------------------------------------------- a whole turn through a real local runner


def test_convertis_ce_pdf_en_jpg_runs_the_job_and_delivers_the_pictures(service, tmp_path):  # noqa: F811
    url, _ = service
    (tmp_path / "pieces-jointes").mkdir()
    pdf(tmp_path / "pieces-jointes" / "scan.pdf", 2)
    a = agent(cfg_for(url, tmp_path, cache_salt="chat-job-1"), ["Voici les deux pages de votre PDF en JPEG."])
    run = a.run("convertis ce PDF en JPG\n\n[Fichier joint : pieces-jointes/scan.pdf]",
                request_text="convertis ce PDF en JPG", attached=True, lang="fr")  # fmt: skip
    assert [s.tool for s in run.steps] == ["file_job"]  # the job, made by the harness; read_file never called
    step = run.steps[0]
    assert step.info["auto"] and not step.error and step.arguments == {"job": "pdf_to_images", "format": "jpg"}
    assert run.files == ["bird_out/runner/scan-page-01.jpg", "bird_out/runner/scan-page-02.jpg"]
    from PIL import Image

    assert Image.open(tmp_path / run.files[0]).format == "JPEG"
    prompt = json.loads(a.llm.prompts[0])  # the one generation: after the job, with its result, nothing to read
    assert "read_file" not in prompt["tools"] and "web_search" not in prompt["tools"]
    result = prompt["messages"][-1]["content"]
    assert prompt["messages"][-2]["tool_calls"][0]["function"]["name"] == "file_job"
    assert "2 pages" in result and "scan-page-01.jpg, scan-page-02.jpg" in result and "one or two sentences" in result
    assert run.answer.startswith("Voici les deux pages") and len(a.llm.prompts) == 1
    # the « Exécution » card reaches the answer's widgets, with the pictures the runner wrote
    cards = build_widgets(run.steps, "convertis ce PDF en JPG", "fr", NOW, b"secret")
    card = next(w for w in cards if w["type"] == "terminal")
    assert card["job"] == "PDF en images" and card["auto"] and card["exit_code"] == 0
    assert card["downloads"] == ["scan-page-01.jpg", "scan-page-02.jpg"]
    assert [i["name"] for i in card["images"]] == ["scan-page-01.jpg", "scan-page-02.jpg"]
    assert card["images"][0]["mime"] == "image/jpeg" and len(json.dumps(card)) <= 46_000


def test_an_english_turn_and_a_job_that_cannot_run(service, tmp_path):  # noqa: F811
    url, _ = service
    pdf(tmp_path / "a.pdf", 1)
    pdf(tmp_path / "b.pdf", 2)
    a = agent(cfg_for(url, tmp_path, cache_salt="chat-job-2"), ["Your two PDFs are merged into one file of 3 pages."])
    run = a.run("merge these PDFs", attached=True, lang="en")
    assert [s.tool for s in run.steps] == ["file_job"] and run.files == ["bird_out/runner/fusion.pdf"]
    card = build_widgets(run.steps, "merge these PDFs", "en", NOW, b"secret")[0]
    assert card["job"] == "Merge PDFs" and "in English" in json.loads(a.llm.prompts[0])["messages"][-1]["content"]
    # the model may call the tool itself (offered on a mixed ask); an impossible job is an error it can explain
    a = agent(cfg_for(url, tmp_path, cache_salt="chat-job-3"), [
        '<tool_call>\n{"name": "file_job", "arguments": {"job": "split_pdf", "pages": "7-9"}}\n</tool_call>',
        "Ce PDF n'a qu'une page : je ne peux pas en extraire les pages 7 à 9.",
    ])  # fmt: skip
    (tmp_path / "b.pdf").unlink()
    run = a.run("résume ce PDF puis extrais les pages 7 à 9", attached=True)
    tools = json.loads(a.llm.prompts[0])["tools"]
    assert "file_job" in tools and "read_file" in tools  # offered beside read_file, not run before the model
    step = next(s for s in run.steps if s.tool == "file_job")
    assert "outside the document" in step.error and not run.files
    assert not [w for w in build_widgets(run.steps, "x", "fr", NOW, b"s") if w["type"] == "terminal"]


def test_large_pictures_reach_the_card_as_small_previews(tmp_path):
    """A photo of several hundred kB is shown in the « Exécution » card as a preview made from its bytes (the file
    itself stays a download); the card never outgrows its ceiling and loses pictures rather than disappear."""
    import base64
    import io
    import os
    from types import SimpleNamespace

    from PIL import Image

    from birds.harness.tools import actions
    from birds.harness.tools.files import OUT_DIR
    from birds.web import widgets

    out = tmp_path / OUT_DIR / actions.RUNNER_DIR
    out.mkdir(parents=True)
    for name in ("a.jpg", "b.png", "c.webp"):
        Image.frombytes("RGB", (900, 700), os.urandom(900 * 700 * 3)).save(out / name, quality=92)
    assert min((out / n).stat().st_size for n in ("a.jpg", "b.png", "c.webp")) > 150_000
    Image.new("RGB", (40, 30), "white").save(out / "petit.png")
    images = actions._runner_images(SimpleNamespace(workspace=tmp_path), ["a.jpg", "b.png", "c.webp", "notes.txt"])
    assert [i["name"] for i in images] == ["a.jpg", "b.png", "c.webp"] and all(i["preview"] for i in images)
    raw = [base64.b64decode(i["data"]) for i in images]
    assert sum(map(len, raw)) <= actions.TERMINAL_IMAGE_BYTES
    assert all(i["mime"] == "image/jpeg" and Image.open(io.BytesIO(b)).format == "JPEG"
               for i, b in zip(images, raw, strict=True))  # fmt: skip
    small = actions._runner_images(SimpleNamespace(workspace=tmp_path), ["petit.png"])
    assert small[0]["mime"] == "image/png" and "preview" not in small[0]  # small enough: the runner's own bytes
    assert base64.b64decode(small[0]["data"]) == (out / "petit.png").read_bytes()
    # the card with its three previews fits; an oversized one keeps its text and drops pictures, never the card
    step = SimpleNamespace(tool="file_job", arguments={}, error=None, result="ok", info={"widget": {
        "type": "terminal", "kind": "python", "code": "print(1)", "stdout": "1", "stderr": "", "exit_code": 0,
        "seconds": 0.1, "files": [], "downloads": [i["name"] for i in images], "images": images}})  # fmt: skip
    card = next(w for w in build_widgets([step], "x", "fr", NOW, b"s") if w["type"] == "terminal")
    assert len(card["images"]) == 3 and len(json.dumps(card)) <= widgets.MAX_TERMINAL_BYTES
    step.info["widget"]["images"] = [{**i, "data": i["data"] * 3} for i in images]
    card = next(w for w in build_widgets([step], "x", "fr", NOW, b"s") if w["type"] == "terminal")
    assert len(card["images"]) < 3 and card["stdout"] == "1" and len(json.dumps(card)) <= widgets.MAX_TERMINAL_BYTES


def test_the_tool_text_says_when_it_is_on(tmp_path):
    from types import SimpleNamespace

    from birds.web.server import tools_info
    from birds.web.settings import Settings

    def state(settings, backend):
        return next(t for t in tools_info(settings, backend)["tools"] if t["name"] == "file_job")

    on = Settings(runner_url="https://r.example", runner_token=TOKEN)
    live = SimpleNamespace(tools=["read_file"], search_info=None, kind="harness")
    got = state(on, live)
    assert got["state"] == "on" and "ordinateur distant" in got["fr"] and "remote computer" in got["en"]
    assert state(Settings(), live)["state"] == "off" and "Désactivé" in state(Settings(), live)["fr"]
    assert state(on, SimpleNamespace(tools=[], search_info=None, kind="demo"))["state"] == "off"


@pytest.mark.parametrize("words,files,want", [
    ("en png", ["cv.pdf"], {"job": "pdf_to_images", "format": "png"}),  # live 09/12/2026: answered by reading the PDF
    ("et en JPG stp", ["cv.pdf"], {"job": "pdf_to_images", "format": "jpg"}),
    ("le même en png", ["cv.pdf"], {"job": "pdf_to_images", "format": "png"}),
    ("as png please", ["cv.pdf"], {"job": "pdf_to_images", "format": "png"}),
    ("convertis en png", ["cv.pdf"], {"job": "pdf_to_images", "format": "png"}),
    ("en webp", ["photo.jpg"], {"job": "convert_image", "format": "webp"}),
    ("en pdf", ["note.docx"], {"job": "office_to_pdf"}),
    ("en excel", ["ventes.csv"], {"job": "convert_table", "format": "xlsx"}),
])  # fmt: skip
def test_a_bare_format_converts_the_file_at_hand(words, files, want):
    hit = intents.file_job(words, "fr", files)
    assert hit is not None and hit.args == want


@pytest.mark.parametrize("words,files", [
    ("en png", None), ("en png", []),  # no file at hand: nothing to convert
    ("en webp", ["cv.pdf"]), ("en excel", ["photo.jpg"]),  # a job the file cannot feed
    ("en français", ["cv.pdf"]), ("en bref", ["cv.pdf"]), ("en png c'est mieux qu'en jpg ?", ["cv.pdf"]),
])  # fmt: skip
def test_a_bare_format_is_read_only_with_a_file_it_fits(words, files):
    assert intents.file_job(words, "fr", files) is None


@pytest.mark.parametrize("key,files,job", [
    ("ocr", ["photo.jpg"], "ocr_pdf_or_image"), ("shrink", ["photo.jpg"], "convert_image"),
    ("imgpdf", ["photo.jpg"], "images_to_pdf"), ("pdfimg", ["cv.pdf"], "pdf_to_images"),
    ("pdfsmall", ["cv.pdf"], "compress_pdf"), ("toxlsx", ["ventes.csv"], "convert_table"),
    ("tocsv", ["ventes.xlsx"], "convert_table"), ("merge", ["a.pdf", "b.pdf"], "merge_pdf"),
    ("zip", ["a.pdf", "photo.jpg"], "zip_files"), ("topdf", ["note.docx"], "office_to_pdf"),
    ("topdf", ["lettre.doc"], "office_to_pdf"),
])  # fmt: skip
def test_the_buttons_under_an_attached_file_send_words_that_start_their_job(key, files, job):
    """« Avec votre image », « Avec votre document »: each button's sentence (i18n qa.<key>.doc), FR and EN, is read
    as the job it names for the kind of file it is shown with."""
    import re

    js = (Path(__file__).resolve().parents[1] / "birds/web/static/i18n.js").read_text(encoding="utf-8")
    said = re.findall(rf'"qa\.{key}\.doc": "([^"]+)"', js)
    assert len(said) == 2
    for lang, words in zip(("fr", "en"), said, strict=True):
        hit = intents.file_job(words, lang, files)
        assert hit is not None and hit.args and hit.args["job"] == job, (lang, words, hit)


def test_the_job_read_against_the_files_stands_over_another_job_from_the_router():
    """Live 09/12/2026: the model chose file_job but the wrong job 10 times out of 40 (Excel → CSV as office_to_pdf)."""
    hint = router.Decision([router.Call("file_job", {"job": "convert_table", "format": "csv"})], "off", False, "regex")
    d = router.Decision([router.Call("file_job", {"job": "office_to_pdf"})], "off", False, "model", {})
    router._keep_file_job(d, hint)
    assert d.get("file_job").args == {"job": "convert_table", "format": "csv"} and d.meta["file_job_hint"] == "job kept"
    d = router.Decision([], "off", False, "model", {})
    router._keep_file_job(d, hint)
    assert d.get("file_job").args == {"job": "convert_table", "format": "csv"} and d.meta["file_job_hint"] == "added"
    same = router.Decision([router.Call("file_job", {"job": "convert_table", "format": "xlsx"})], "off", False, "model", {})
    router._keep_file_job(same, hint)
    assert same.get("file_job").args == {"job": "convert_table", "format": "xlsx"} and "file_job_hint" not in same.meta
    none = router.Decision([router.Call("get_weather", {"place": "Lyon"})], "off", False, "model", {})
    router._keep_file_job(none, router.Decision([], "off", False, "regex"))
    assert none.get("file_job") is None  # no hint: the model's decision is untouched


def test_a_mac_screenshot_s_name_reaches_the_remote_computer_under_a_plain_one(tmp_path):
    from birds.harness.config import Context
    from birds.harness.tools import actions

    name = "Capture d’écran 2026-12-09 à 21.04.11.png"
    (tmp_path / name).write_bytes(b"\x89PNG\r\n\x1a\n")
    (tmp_path / "note.txt").write_text("ok", encoding="utf-8")
    ctx = Context(config=Config(workspace=tmp_path, audit_file=None), http=None)
    files = actions.conversation_files(ctx)
    assert "Capture d-écran 2026-12-09 à 21.04.11.png" in files and "note.txt" in files
    assert all(actions._RUNNER_NAME.fullmatch(n) for n in files)
    assert actions.runner_name("’’’") == "fichier" and actions.runner_name("?.png") == "fichier.png"
