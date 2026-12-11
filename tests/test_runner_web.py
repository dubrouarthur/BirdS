"""Bird Runner through the web layer, end to end (audit of 09/12/2026): POST /api/chat → backend → agent → a real
local runner → the events the page receives. A scripted model stands in for Bird; nothing here says what the real
model does. One test per defect the audit found, plus the security checks of what was added that day."""

import base64
import io
import json
import os
import shutil
import zipfile

import httpx
import pytest
from fastapi.testclient import TestClient

from birds.harness import filejobs, intents, runner, toolerrors
from birds.harness.config import Config, Context
from birds.harness.guard import ToolError
from birds.harness.tools import actions
from birds.harness.tools.actions import run_file_job, run_python
from tests.test_filejobs import ctx_for, pdf
from tests.test_runner import TOKEN, cfg_for, files_post, post, service  # noqa: F401 - the real runner, started once
from tests.test_web import _tool_call, chat, harness_app

CID = "11111111-1111-4111-8111-111111111111"
OTHER = "22222222-2222-4222-8222-222222222222"


def text_pdf(pages: int = 2, password: str | None = None) -> bytes:
    """A PDF whose pages hold real text (no scan), written by hand; ``password``: encrypted with it."""
    objs = ["<< /Type /Catalog /Pages 2 0 R >>",
            f"<< /Type /Pages /Kids [{' '.join(f'{3 + 2 * i} 0 R' for i in range(pages))}] /Count {pages} >>"]  # fmt: skip
    font = 3 + 2 * pages
    for i in range(pages):
        stream = f"BT /F1 24 Tf 72 700 Td (Bonjour page {i + 1} du document de test avec du texte lisible) Tj ET"
        objs.append(f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents {4 + 2 * i} 0 R "
                    f"/Resources << /Font << /F1 {font} 0 R >> >> >>")  # fmt: skip
        objs.append(f"<< /Length {len(stream)} >>\nstream\n{stream}\nendstream")
    objs.append("<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")
    out, offsets = "%PDF-1.4\n", []
    for n, o in enumerate(objs, 1):
        offsets.append(len(out))
        out += f"{n} 0 obj\n{o}\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n" + "".join(f"{o:010d} 00000 n \n" for o in offsets)
    out += f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n"
    raw = out.encode("latin-1")
    if password:
        from pypdf import PdfReader, PdfWriter

        w = PdfWriter(clone_from=PdfReader(io.BytesIO(raw)))
        w.encrypt(password)
        buf = io.BytesIO()
        w.write(buf)
        raw = buf.getvalue()
    return raw


def attached(name: str, raw: bytes) -> dict:
    return {"name": name, "content": base64.b64encode(raw).decode(), "encoding": "base64", "fresh": True}


def scan(tmp_path, pages: int = 2) -> bytes:
    pdf(tmp_path / "scan-src.pdf", pages)  # pictures only: a scanned PDF
    return (tmp_path / "scan-src.pdf").read_bytes()


def turn(url, text, outputs, lang="fr", cid=CID, **extra):
    config = {"runner_url": url, "runner_token": TOKEN, "python_wall_s": 30.0, **extra.pop("config", {})}
    app, llm = harness_app(outputs, config=config, runner_url=url, runner_token=TOKEN)
    with TestClient(app) as client:
        events = chat(client, text, lang=lang, conversation_id=cid, **extra)
    return events, llm


def of(events, kind):
    return [e for e in events if e["type"] == kind]


def last_prompt(llm, n=-1):
    return json.loads(llm.prompts[n])["messages"][-1]["content"]


@pytest.fixture(autouse=True)
def no_wait(monkeypatch):
    monkeypatch.setattr(runner, "_sleep", lambda s: None)  # the pauses for a runner that wakes


# ---------------------------------------------------------------- the whole path: a file job, a figure


def test_en_png_under_a_pdf_converts_it(service, tmp_path):  # noqa: F811
    """Live 09/12/2026: « en png » with a PDF attached was answered by reading the PDF aloud."""
    url, _ = service
    events, llm = turn(url, "en png", ["Voici votre PDF en PNG."], attachments=[attached("scan.pdf", scan(tmp_path))])
    steps = of(events, "step")
    assert [(s["tool"], s["status"]) for s in steps] == [("file_job", "running"), ("file_job", "done")]
    assert steps[0]["arguments"] == {"job": "pdf_to_images", "format": "png"}
    answer = of(events, "answer")[0]
    assert [f["name"] for f in answer["files"]] == ["scan-page-01.png", "scan-page-02.png"]
    assert "read_file" not in json.loads(llm.prompts[0])["tools"]


@pytest.mark.parametrize("lang,text,job,said", [
    ("fr", "convertis ce PDF en JPG", "PDF en images", "French"),
    ("en", "convert this PDF to JPG", "PDF to images", "English"),
])  # fmt: skip
def test_a_scanned_pdf_becomes_jpeg_downloads_with_previews(service, tmp_path, lang, text, job, said):  # noqa: F811
    url, _ = service
    events, llm = turn(url, text, ["Voici les deux pages de votre PDF en JPEG."], lang=lang,
                       attachments=[attached("scan.pdf", scan(tmp_path))])  # fmt: skip
    steps = of(events, "step")
    # the job alone: a scan is not sent page by page to the vision model before a conversion that reads nothing
    assert [(s["tool"], s["status"]) for s in steps] == [("file_job", "running"), ("file_job", "done")]
    assert all(s["info"]["runner"]["remote"] is True for s in steps) and steps[1]["info"]["auto"]
    assert steps[0]["arguments"] == {"job": "pdf_to_images", "format": "jpg"}
    out = "".join(e["text"] for e in of(events, "step_output"))
    assert "2 pages" in out and events.index(steps[0]) < events.index(of(events, "step_output")[0]) < events.index(steps[1])
    answer = of(events, "answer")[0]
    assert answer["content"] == "Voici les deux pages de votre PDF en JPEG." and len(llm.prompts) == 1
    card = next(w for w in answer["widgets"] if w["type"] == "terminal")
    assert card["job"] == job and card["run"] == 0 and card["exit_code"] == 0
    assert [i["name"] for i in card["images"]] == card["downloads"] == ["scan-page-01.jpg", "scan-page-02.jpg"]
    assert [(f["name"], f["mime"]) for f in answer["files"]] == [("scan-page-01.jpg", "image/jpeg"),
                                                                ("scan-page-02.jpg", "image/jpeg")]  # fmt: skip
    assert base64.b64decode(answer["files"][0]["data"])[:3] == b"\xff\xd8\xff"
    assert f"in {said}" in last_prompt(llm) and "read_file" not in json.loads(llm.prompts[0])["tools"]
    assert of(events, "user")[0]["conv_lang"] == lang


def test_a_french_order_stays_french_under_an_english_interface(service):  # noqa: F811
    url, _ = service
    events, llm = turn(url, "convertis ce PDF en JPG", ["Voici les pages."], lang="en",
                       attachments=[attached("doc.pdf", text_pdf())])  # fmt: skip
    card = next(w for w in of(events, "answer")[0]["widgets"] if w["type"] == "terminal")
    assert card["job"] == "PDF en images" and "in French" in last_prompt(llm)
    # the agent on its own (no language given: scripts, the command line) reads these short orders as French too
    from birds.harness.agent import detect_lang

    assert detect_lang("convertis ce PDF en JPG") == detect_lang("fusionne ces deux PDF") == "fr"
    assert detect_lang("merge these PDFs") == detect_lang("convert this PDF to JPG") == "en"
    assert detect_lang("zip") == "en"  # no word says it: as before


FIGURE = "import seaborn as sns\nimport matplotlib.pyplot as plt\nsns.barplot(x=['a','b'], y=[1,2])\nprint('fait')\nplt.show()"


@pytest.mark.parametrize("lang,text,answer", [
    ("fr", "trace un graphique en barres avec seaborn en Python",
     "Voici le graphique en barres : la barre b est deux fois plus haute que la barre a."),
    ("en", "draw a bar chart with seaborn in Python",
     "Here is the bar chart: the bar b is twice as high as the bar a, which is the smallest one."),
])  # fmt: skip
def test_a_figure_drawn_in_python_is_the_chart_of_the_answer(service, lang, text, answer):  # noqa: F811
    """The harness used to send the answer back (« No chart was shown: call make_chart ») although the figure of
    the run was under it; in English it also looked for a bar near « Python » first."""
    pytest.importorskip("seaborn")
    url, _ = service
    events, llm = turn(url, text, [_tool_call("run_python", code=FIGURE), answer, "UNE RELANCE DE TROP"], lang=lang)
    steps = of(events, "step")
    assert [(s["tool"], s["status"]) for s in steps] == [("run_python", "running"), ("run_python", "done")]
    assert "".join(e["text"] for e in of(events, "step_output")) == "fait\n"
    got = of(events, "answer")[0]
    assert got["content"] == answer and len(llm.prompts) == 2 and not of(events, "delta_reset")
    card = next(w for w in got["widgets"] if w["type"] == "terminal")
    assert [i["name"] for i in card["images"]] == ["figure-1.png"] and card["images"][0]["mime"] in ("image/png", "image/jpeg")
    assert [(f["name"], f["mime"]) for f in got["files"]] == [("figure-1.png", "image/png")]
    assert "The user sees these pictures" in last_prompt(llm)


def test_a_bar_chart_is_not_a_bar_to_find():
    for text in ("draw a bar chart with seaborn in Python", "bar chart in Excel", "make a bar plot in matplotlib",
                 "a progress bar in React", "stacked bars in Python"):  # fmt: skip
        assert intents.places(text, "en") is None, text
    assert intents.places("a bar in Paris", "en").args == {"query": "bar", "near": "Paris"}
    assert intents.places("best wine bar in Lyon", "en") is not None


# ---------------------------------------------------------------- the runner does not answer


@pytest.mark.parametrize("lang,calm", [
    ("fr", "L'ordinateur distant de Bird ne répond pas pour le moment : réessayez dans un instant."),
    ("en", "Bird's remote computer is not answering right now: try again in a moment."),
])  # fmt: skip
def test_an_unreachable_runner_is_said_calmly_in_the_person_s_language(lang, calm):
    text = "lance ce programme Python" if lang == "fr" else "run this Python program"
    sorry = "L'ordinateur distant ne répond pas pour le moment." if lang == "fr" else "The remote computer is not answering."
    events, llm = turn("http://127.0.0.1:9", text, [_tool_call("run_python", code="print(1)"), sorry], lang=lang)
    failed = of(events, "step")[-1]
    assert failed["status"] == "error" and failed["summary"] == calm and failed["info"]["code"] == "tool_unreachable"
    assert "ConnectError" not in json.dumps(of(events, "step")) and "remote computer did not" not in last_prompt(llm)
    assert ("Invent no data" if lang == "en" else "N'invente aucune donnée") in last_prompt(llm)
    cards = of(events, "answer")[0]["widgets"]
    assert [(w["type"], w["tool"], w["summary"], w["retry"]) for w in cards] == [("unavailable", "run_python", calm, True)]


def test_the_runner_s_own_failures_have_a_code_and_a_program_s_error_keeps_its_words():
    d = toolerrors.describe
    assert d("file_job", "error", "the remote computer is busy; try again in a moment", "fr")["code"] == "busy"
    assert d("run_python", "error", "the remote computer did not answer (ReadTimeout)", "fr")["code"] == "timeout"
    down = d("file_job", "error", "the remote computer could not run the code (network isolation is not available "
                                  "on this machine)", "fr")  # fmt: skip
    assert down["code"] == "down" and down["summary"].startswith("L'ordinateur distant de Bird est en panne")
    assert d("run_python", "error", "the remote computer could not run the code (this session's folder is full)", "en")
    # what a program or a job said is never dressed up as an outage, whatever its words
    assert d("run_python", "error", "the code ran longer than 10 s and was stopped", "fr") is None
    assert d("file_job", "error", "pdf_to_images failed: connection unavailable, HTTP 503, timeout", "fr") is None


def test_a_runner_that_wakes_is_asked_again_and_a_dead_one_is_not_waited_for_file_after_file(tmp_path, monkeypatch):
    cfg = Config(workspace=tmp_path, audit_file=None, runner_url="https://r.example", runner_token=TOKEN)
    ok = {"ok": True, "exit_code": 0, "stdout": "1\n", "stderr": "", "timed_out": False, "truncated": False,
          "duration_ms": 3, "files": [], "network": "isolated"}  # fmt: skip
    waits, calls = [], []
    monkeypatch.setattr(runner, "_sleep", waits.append)

    def waking(request):
        calls.append(request.url.path)
        if len(calls) == 1:
            raise httpx.ConnectError("refused")
        if len(calls) == 2:
            return httpx.Response(502, text="<html>Application failed to respond</html>")
        return httpx.Response(200, json=ok if request.url.path == "/v1/exec" else {"ok": True, "name": "a", "bytes": 1})

    with httpx.Client(transport=httpx.MockTransport(waking)) as client:
        assert runner.execute(cfg, "print(1)", client=client) == ok and waits == [1.0, 3.0]
        assert runner.put_file(cfg, "s", "a.txt", b"x", client=client)["ok"] and len(calls) == 4
    # the runner's own refusal (JSON with "ok") is an answer: not asked again
    calls.clear()
    refuse = httpx.MockTransport(lambda r: (calls.append(1), httpx.Response(503, json={"ok": False, "error": "not_isolated"}))[1])
    with httpx.Client(transport=refuse) as client, pytest.raises(runner.RunnerError, match="not_isolated"):
        runner.execute(cfg, "print(1)", client=client)
    assert len(calls) == 1
    # it never answers: one RunnerDown, and the files of the conversation are not each waited for in turn
    for name in ("a.txt", "b.txt", "c.txt"):
        (tmp_path / name).write_text("x")
    puts = []
    monkeypatch.setattr(runner, "put_file", lambda *a, **k: (puts.append(a[2]), (_ for _ in ()).throw(runner.RunnerDown("the remote computer did not answer (ConnectError)")))[1])
    monkeypatch.setattr(actions, "RUNNER_TRANSFERS", 1)
    with pytest.raises(ToolError, match="did not answer"):
        run_python({"code": "print(1)"}, Context(config=cfg, http=None))
    assert len(puts) == 3  # asked together, once each; nothing run after


# ---------------------------------------------------------------- files a job cannot work on


@pytest.mark.parametrize("name,raw,fr,line", [
    ("vide.pdf", b"", "Ce fichier est vide.", "the file vide.pdf is empty"),
    ("secret.pdf", text_pdf(password="x"), "Ce fichier est protégé par un mot de passe : Bird ne peut pas l'ouvrir.",
     "the file secret.pdf is protected by a password"),
    ("faux.pdf", b"ceci n'est pas un PDF" * 20, "Ce fichier est illisible : il est abîmé ou n'est pas du type annoncé.",
     "the file faux.pdf could not be read"),
    ("long.pdf", text_pdf(61), "Ce PDF a 61 pages : la limite est de 60 pages à la fois.", "the PDF has 61 pages"),
])  # fmt: skip
def test_a_file_the_job_cannot_open_ends_in_one_plain_sentence(service, name, raw, fr, line):  # noqa: F811
    url, _ = service
    events, llm = turn(url, "convertis ce PDF en JPG", ["Je n'ai pas pu convertir ce fichier."],
                       attachments=[attached(name, raw)])  # fmt: skip
    failed = of(events, "step")[-1]
    assert (failed["tool"], failed["status"], failed["summary"]) == ("file_job", "error", fr)
    assert failed["info"]["widget"]["note"] == fr  # the console says it under the program's own line
    told = last_prompt(llm)
    assert line in told and "Traceback" not in told and "nothing was made" in told
    assert "Traceback" not in "".join(e["text"] for e in of(events, "step_output"))
    answer = of(events, "answer")[0]
    assert answer["content"] == "Je n'ai pas pu convertir ce fichier." and not answer["files"]
    assert not [w for w in answer["widgets"] if w["type"] in ("terminal", "unavailable")]


def test_what_a_job_says_in_french_and_in_english():
    assert filejobs.reason("pages 7-9 are outside the document (it has 1 pages)") == \
        "Ces pages n'existent pas : le document a 1 pages."
    assert filejobs.reason("the PDF has 22 pages; at most 20 are read at once", "en") == \
        "This PDF has 22 pages: the limit is 20 pages at once."
    assert filejobs.reason("LibreOffice is not installed on this computer").startswith("Cette tâche n'est pas encore")
    assert filejobs.reason("pdf_to_images needs 1 file(s) of type .pdf; found 0", "en") == \
        "No file of the conversation fits this job."
    assert filejobs.reason("ZeroDivisionError: division by zero") == "La tâche n'a pas abouti."  # never the raw line
    assert filejobs.reason("anything else", "en") == "The job did not complete."


def test_names_with_accents_uppercase_extensions_and_two_files_of_one_name(service):  # noqa: F811
    from birds.web.backends import sanitize_filename

    assert sanitize_filename("Reçu d’été (2).PDF") == "Recu-d-ete-2-.PDF"  # as the page names it, never « Re-u-d-t- »
    assert sanitize_filename("../../etc/passwd") == "passwd" and sanitize_filename("日本") == "fichier"
    url, _ = service
    events, _ = turn(url, "convertis ce PDF en JPG", ["Voici la page."],
                     attachments=[attached("Reçu d'été.PDF", text_pdf(1))])  # fmt: skip
    assert [f["name"] for f in of(events, "answer")[0]["files"]] == ["Recu-d-ete-page-01.jpg"]
    # a client that sends two files under one name: the second no longer replaces the first on disk
    events, _ = turn(url, "fusionne ces deux PDF", ["Voici le PDF fusionné."],
                     attachments=[attached("a.pdf", text_pdf(1)), attached("a.pdf", text_pdf(3))])  # fmt: skip
    assert "[Fichier joint : a.pdf]\n[Fichier joint : a-2.pdf]" in of(events, "user")[0]["content"]
    assert "2 files, 4 pages" in "".join(e["text"] for e in of(events, "step_output"))
    assert [f["name"] for f in of(events, "answer")[0]["files"]] == ["fusion.pdf"]


def test_many_pages_come_back_as_one_archive_through_the_web(service):  # noqa: F811
    url, _ = service
    events, _ = turn(url, "convertis ce PDF en PNG", ["Voici une archive des 40 pages."],
                     attachments=[attached("moyen.pdf", text_pdf(40))])  # fmt: skip
    files = of(events, "answer")[0]["files"]
    assert [(f["name"], f["mime"]) for f in files] == [("moyen-pages-png.zip", "application/zip")]
    with zipfile.ZipFile(io.BytesIO(base64.b64decode(files[0]["data"]))) as z:
        assert len(z.namelist()) == 40


def test_a_result_too_large_to_hand_over_is_said_to_the_model_not_announced(service, tmp_path):  # noqa: F811
    """The page takes 3 MB per file (inline_file): a larger result used to be fetched, announced to the model as
    « shown to the user as download cards », then shown as « Fichier trop volumineux »."""
    url, _ = service
    cfg = cfg_for(url, tmp_path, cache_salt="too-large", runner_file_bytes=50_000)
    ctx = Context(config=cfg, http=None)
    code = "import os\nopen('gros.bin','wb').write(os.urandom(120_000))\nopen('petit.txt','w').write('ok')"
    out = run_python({"code": code}, ctx)
    assert ctx.files == ["bird_out/runner/petit.txt"] and not (tmp_path / "bird_out/runner/gros.bin").exists()
    assert "download cards: petit.txt." in out and "NOT handed to the user" in out and "gros.bin (1 MB)" in out
    from birds.web.backends import HarnessBackend, RunContext

    assert Config(workspace=tmp_path).runner_file_bytes == 0  # the harness alone: its own ceiling only
    assert "runner_file_bytes = ctx.max_inline_file_bytes" in __import__("inspect").getsource(HarnessBackend._config)
    assert RunContext.__dataclass_fields__["max_inline_file_bytes"].default == 3_000_000


def test_a_file_over_the_transfer_limit_is_named_as_such(tmp_path, monkeypatch):
    monkeypatch.setattr(runner, "MAX_TRANSFER", 1000)
    (tmp_path / "enorme.pdf").write_bytes(text_pdf(3))
    ctx = Context(config=Config(workspace=tmp_path, audit_file=None, runner_url="https://r.example", runner_token=TOKEN),
                  http=None)  # fmt: skip
    with pytest.raises(ToolError, match=r"the file enorme.pdf is larger than 0 MB: too large for this job"):
        run_file_job(ctx, "pdf_to_images", {}, "fr")
    assert ctx.step_info == {"code": "tool_job", "summary": "Ce fichier est trop volumineux pour cette tâche."}


# ---------------------------------------------------------------- several runs, the cap, the sessions


def test_the_cap_of_one_turn_and_a_failed_run_followed_by_a_good_one(service):  # noqa: F811
    url, _ = service
    bad, good = "print('essai')\nraise ValueError('boom')", "print('ok')"
    calls = [_tool_call("run_python", code=bad), _tool_call("run_python", code=good)]
    calls += [_tool_call("run_python", code=f"print({i})") for i in range(5)]
    events, llm = turn(url, "lance ces programmes Python", [*calls, "Fait."])
    ends = [s for s in of(events, "step") if s["status"] != "running"]
    assert [s["status"] for s in ends] == ["done"] * 5 + ["denied"] * 2  # five runs a turn, whoever asks
    assert ends[5]["summary"] == "Limite d'actions par requête atteinte"
    cards = [w for w in of(events, "answer")[0]["widgets"] if w["type"] == "terminal"]
    # each card says which run it is: the page puts the right command over the right output
    assert [(w["run"], w["exit_code"], w["stdout"]) for w in cards] == [
        (0, 1, "essai"), (1, 0, "ok"), (2, 0, "0"), (3, 0, "1"), (4, 0, "2")]  # fmt: skip
    assert "ValueError: boom" in cards[0]["stderr"]


def test_one_conversation_keeps_its_folder_and_another_never_sees_it(service):  # noqa: F811
    url, _ = service
    write = "open('note.txt', 'w').write('secret de la conversation A')\nprint('écrit')"
    read = "import os\nprint(sorted(os.listdir('.')), open('note.txt').read() if os.path.exists('note.txt') else 'RIEN')"
    turn(url, "lance ce programme Python", [_tool_call("run_python", code=write), "Fait."], cid=CID)
    events, _ = turn(url, "lance ce programme Python", [_tool_call("run_python", code=read), "Fait."], cid=CID)
    assert "secret de la conversation A" in "".join(e["text"] for e in of(events, "step_output"))
    events, _ = turn(url, "lance ce programme Python", [_tool_call("run_python", code=read), "Fait."], cid=OTHER)
    seen = "".join(e["text"] for e in of(events, "step_output"))
    assert "RIEN" in seen and "note.txt" not in seen
    # the folder is named from the conversation's identifier only (a salted hash): stable from turn to turn
    from birds.web.backends import cache_salt

    a = runner.session_of(Config(workspace=".", cache_salt=cache_salt(CID)))
    assert a == runner.session_of(Config(workspace=".", cache_salt=cache_salt(CID))) and CID not in a
    assert a != runner.session_of(Config(workspace=".", cache_salt=cache_salt(OTHER)))


def test_several_runs_with_pictures_keep_every_card_and_the_last_run_s_pictures():
    from datetime import datetime
    from types import SimpleNamespace
    from zoneinfo import ZoneInfo

    from birds.web import widgets

    def step(n, images):
        card = {"type": "terminal", "v": 1, "lang": "python", "code": f"print({n})", "stdout": "x" * 3000,
                "stderr": "", "cut": False, "exit_code": 0, "timed_out": False, "ms": 5, "files": [], "isolated": True,
                "downloads": [], "images": [{"name": f"f{n}-{i}.png", "mime": "image/png", "data": "A" * 12_000}
                                            for i in range(images)]}  # fmt: skip
        return SimpleNamespace(tool="run_python", arguments={}, error=None, result="ok",
                               info={"runner": {"remote": True}, "widget": card})  # fmt: skip

    now = datetime(2026, 12, 9, 10, 0, tzinfo=ZoneInfo("Europe/Paris"))
    cards = widgets.build_widgets([step(0, 3), step(1, 0), step(2, 3)], "x", "fr", now, b"s")
    # before: the first card kept its three pictures and the third run was left out of the answer altogether
    assert [(w["run"], len(w["images"])) for w in cards] == [(0, 0), (1, 0), (2, 3)]
    assert sum(len(json.dumps(w)) for w in cards) <= widgets.MAX_TOTAL_BYTES + 600
    one = widgets.build_widgets([step(0, 3)], "x", "fr", now, b"s")
    assert len(one[0]["images"]) == 3 and len(json.dumps(one[0])) <= widgets.MAX_TERMINAL_BYTES


def test_a_studio_agent_is_never_given_the_remote_computer():
    from birds.tools import PRODUCT_TOOL_NAMES
    from birds.web.studio import spec

    assert "file_job" in PRODUCT_TOOL_NAMES and "run_python" in PRODUCT_TOOL_NAMES
    assert "file_job" not in spec.BUILTIN and "run_python" not in spec.BUILTIN
    assert {"web_search", "read_file", "make_document"} <= set(spec.BUILTIN)


# ---------------------------------------------------------------- security of what was added


def test_a_link_named_like_a_figure_gives_nothing_back(service, tmp_path):  # noqa: F811
    """The figure saver runs inside the sandbox, as the program: a link named figure-1.png makes it write where the
    program could write anyway. The service then lists and reads plain files only: the link's target never comes
    back, as a download or as a picture."""
    pytest.importorskip("matplotlib")
    url, _ = service
    secret = tmp_path / "ailleurs.txt"
    secret.write_text("SECRET HORS SESSION")
    code = (f"import os\nos.symlink({str(secret)!r}, 'figure-1.png')\nimport matplotlib.pyplot as plt\n"
            "plt.plot([1, 2, 3])\nplt.show()")  # fmt: skip
    ctx = ctx_for(url, tmp_path / "w", "figure-link")
    (tmp_path / "w").mkdir()
    out = run_python({"code": code}, ctx)
    assert ctx.files == [] and "figure-1.png" not in out and ctx.step_info["widget"]["images"] == []
    got = files_post(url, "/v1/file", {"session": runner.session_of(ctx.config), "name": "figure-1.png"})
    assert got.status_code == 404


def test_the_stream_asks_for_the_token_before_it_says_anything(service):  # noqa: F811
    url, _ = service
    body = {"session": "s", "kind": "python", "code": "print('x')", "stream": True}
    with httpx.stream("POST", url + "/v1/exec", json=body, headers={"Authorization": "Bearer wrong"}, timeout=10) as r:
        assert r.status_code == 401 and "ndjson" not in r.headers.get("content-type", "")
        assert json.loads(r.read()) == {"ok": False, "error": "unauthorized"}
    big = {**body, "code": "x = 1\n" * 40_000}  # over the request limit: refused before anything runs
    r = httpx.post(url + "/v1/exec", json=big, headers={"Authorization": f"Bearer {TOKEN}"}, timeout=10)
    assert r.status_code == 413


@pytest.mark.skipif(not shutil.which("gs"), reason="Ghostscript is not installed here")
def test_ghostscript_runs_safer_on_a_postscript_file_named_pdf(service, tmp_path):  # noqa: F811
    url, _ = service
    target = tmp_path / "ecrit-par-gs.txt"
    (tmp_path / "piege.pdf").write_text(
        f"%!PS\n({target}) (w) file dup (pwned) writestring closefile\n(/etc/passwd) (r) file 200 string readstring pop print\n"
        "showpage\n")  # fmt: skip
    ctx = ctx_for(url, tmp_path, "gs-safer")
    with pytest.raises(ToolError) as e:
        run_file_job(ctx, "compress_pdf", {}, "fr")
    assert not target.exists() and "root:" not in str(e.value) and "root:" not in json.dumps(ctx.step_info)
    assert "-dSAFER" in filejobs.program("compress_pdf", ["a.pdf"])


def hostile_odt(path, target: str, link: str) -> None:
    """A Writer document with a Basic macro bound to its opening (it writes ``target``) and a section linked to
    the local file ``link``."""
    content = f"""<?xml version="1.0" encoding="UTF-8"?>
<office:document-content xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0"
 xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0" xmlns:xlink="http://www.w3.org/1999/xlink"
 xmlns:script="urn:oasis:names:tc:opendocument:xmlns:script:1.0" office:version="1.2">
 <office:scripts><office:event-listeners>
  <script:event-listener script:language="ooo:script" script:event-name="dom:load"
   xlink:href="vnd.sun.star.script:Standard.Module1.Main?language=Basic&amp;location=document" xlink:type="simple"/>
 </office:event-listeners></office:scripts>
 <office:body><office:text><text:p>Bonjour, document de test.</text:p>
  <text:section text:name="lien"><text:section-source xlink:href="file://{link}" xlink:type="simple" xlink:show="embed"/>
   <text:p>ancien contenu</text:p></text:section>
 </office:text></office:body></office:document-content>"""
    module = f"""<?xml version="1.0" encoding="UTF-8"?>
<script:module xmlns:script="http://openoffice.org/2000/script" script:name="Module1" script:language="StarBasic">
Sub Main
  Dim n As Integer
  n = FreeFile
  Open "{target}" For Output As #n
  Print #n, "macro ran"
  Close #n
End Sub
</script:module>"""
    lib = ('<?xml version="1.0" encoding="UTF-8"?>\n<library:library xmlns:library="http://openoffice.org/2000/library" '
           'library:name="Standard" library:readonly="false" library:passwordprotected="false">'
           '<library:element library:name="Module1"/></library:library>')  # fmt: skip
    libs = ('<?xml version="1.0" encoding="UTF-8"?>\n<library:libraries xmlns:library="http://openoffice.org/2000/library" '
            'xmlns:xlink="http://www.w3.org/1999/xlink"><library:library library:name="Standard" library:link="false"/>'
            "</library:libraries>")  # fmt: skip
    parts = ["content.xml", "Basic/Standard/Module1.xml", "Basic/Standard/script-lb.xml", "Basic/script-lc.xml"]
    manifest = ('<?xml version="1.0" encoding="UTF-8"?>\n<manifest:manifest xmlns:manifest="urn:oasis:names:tc:'
                'opendocument:xmlns:manifest:1.0" manifest:version="1.2"><manifest:file-entry manifest:full-path="/" '
                'manifest:media-type="application/vnd.oasis.opendocument.text"/>'
                + "".join(f'<manifest:file-entry manifest:full-path="{p}" manifest:media-type="text/xml"/>' for p in parts)
                + "</manifest:manifest>")  # fmt: skip
    with zipfile.ZipFile(path, "w") as z:
        z.writestr(zipfile.ZipInfo("mimetype"), "application/vnd.oasis.opendocument.text")
        for name, data in zip(["META-INF/manifest.xml", *parts], [manifest, content, module, lib, libs], strict=True):
            z.writestr(name, data)


@pytest.mark.skipif(not (shutil.which("soffice") or shutil.which("libreoffice")), reason="LibreOffice is not installed here")
def test_libreoffice_runs_no_macro_and_follows_no_link_of_a_hostile_document(service, tmp_path):  # noqa: F811
    from pypdf import PdfReader

    url, _ = service
    work = tmp_path / "w"
    work.mkdir()
    ran, secret = tmp_path / "macro-ran.txt", tmp_path / "secret.txt"
    secret.write_text("CONTENU-SECRET-LIE")
    hostile_odt(work / "piege.odt", str(ran), str(secret))
    ctx = ctx_for(url, work, "lo-hostile")
    out = run_file_job(ctx, "office_to_pdf", {}, "fr")
    assert "piege.odt" in out and ctx.files == ["bird_out/runner/piege.pdf"] and not ran.exists()
    text = PdfReader(work / "bird_out/runner/piege.pdf").pages[0].extract_text()
    assert "Bonjour" in text and "CONTENU-SECRET-LIE" not in text
    # the profile LibreOffice starts with: macros off whatever the document says, links never refreshed
    code = filejobs.program("office_to_pdf", ["a.odt"])
    assert "--norestore" in code and "registrymodifications.xcu" in code
    for setting in ('oor:name="DisableMacrosExecution" oor:op="fuse"><value>true', 'oor:name="MacroSecurityLevel" oor:op="fuse"><value>3',
                    'oor:name="BlockUntrustedRefererLinks" oor:op="fuse"><value>true'):  # fmt: skip
        assert setting in filejobs.LO_PROFILE
    if post(url, {"session": "probe", "kind": "shell", "code": "true"}).json().get("network") == "isolated":
        got = post(url, {"session": runner.session_of(ctx.config), "kind": "python", "timeout": 10,
                         "code": "import socket\ntry:\n    socket.create_connection(('1.1.1.1', 53), 2)\n    print('OPEN')\n"
                                 "except OSError:\n    print('CUT')"}).json()  # fmt: skip
        assert got["stdout"].strip() == "CUT"  # what LibreOffice runs in: no interface at all


@pytest.mark.skipif(not shutil.which("tesseract"), reason="Tesseract is not installed here")
def test_tesseract_on_a_broken_picture_ends_in_a_sentence(service, tmp_path):  # noqa: F811
    url, _ = service
    (tmp_path / "abime.png").write_bytes(b"\x89PNG\r\n\x1a\n" + os.urandom(400))
    ctx = ctx_for(url, tmp_path, "ocr-broken")
    with pytest.raises(ToolError) as e:
        run_file_job(ctx, "ocr_pdf_or_image", {}, "fr")
    assert "Traceback" not in str(e.value) and ctx.step_info["code"] == "tool_job"
    assert ctx.step_info["summary"] in ("La tâche n'a pas abouti.", "Aucun texte reconnu dans ce fichier.",
                                        "Ce fichier est illisible : il est abîmé ou n'est pas du type annoncé.")  # fmt: skip
    assert not ctx.files


def test_bird_works_in_its_console_through_the_web(service):  # noqa: F811
    """« dézippe cette archive… » with a zip attached: two commands in one working folder, each one a step marked
    for the console from its start, its output sent while it runs, a « sh » card numbered like its run, and the
    file the last command wrote handed over."""
    url, _ = service
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("janvier.csv", "jour,montant\n1,10\n2,20\n")
        z.writestr("fevrier.csv", "jour,montant\n1,5\n")
    answer = "L'archive contient deux relevés, soit 5 lignes en tout ; le total est dans total.txt."
    events, llm = turn(url, "dézippe cette archive et compte les lignes", [
        _tool_call("run_command", command="unzip -o releves.zip && ls"),
        _tool_call("run_command", command="wc -l *.csv | tail -1 > total.txt && cat total.txt"),
        answer, "UNE RELANCE DE TROP",
    ], attachments=[attached("releves.zip", buf.getvalue())])  # fmt: skip
    steps = of(events, "step")
    assert [(s["tool"], s["status"]) for s in steps] == [("run_command", "running"), ("run_command", "done")] * 2
    assert all(s["info"].get("runner") for s in steps)  # shown in the console from the first event
    out = "".join(e["text"] for e in of(events, "step_output"))
    assert "janvier.csv" in out and "5 total" in out
    got = of(events, "answer")[0]
    assert got["content"] == answer and len(llm.prompts) == 3
    cards = [w for w in got["widgets"] if w["type"] == "terminal"]
    assert [(c["lang"], c["run"], c["exit_code"]) for c in cards] == [("sh", 0, 0), ("sh", 1, 0)]
    assert cards[0]["code"].startswith("unzip") and cards[1]["files"] == ["total.txt"]
    assert "total.txt" in [f["name"] for f in got["files"]]


def test_a_file_only_the_computer_opens_is_accepted_with_it_and_refused_without(service):  # noqa: F811
    url, _ = service
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("a.txt", "un\n")
    app, _ = harness_app(["ok"])  # no remote computer on this deployment
    with TestClient(app) as client:
        assert client.get("/api/health").json()["computer_files"] == []
        r = client.post("/api/chat", json={"messages": [{"role": "user", "content": "ouvre"}],
                                           "attachments": [attached("a.zip", buf.getvalue())]})  # fmt: skip
        assert r.status_code == 415
    app, _ = harness_app(["ok"], config={"runner_url": url, "runner_token": TOKEN}, runner_url=url, runner_token=TOKEN)
    with TestClient(app) as client:
        assert "zip" in client.get("/api/health").json()["computer_files"]
    # an archive is never « read »: read_file says where it is, the plan owes no reading
    from birds.harness import plan, turnchecks

    note = "regarde\n\n[Fichier joint : pieces-jointes/a.zip]"
    assert turnchecks.console_file(note) and not turnchecks.console_file("regarde\n\n[Fichier joint : a.pdf]")
    assert not [i for i in plan.extract("regarde", "fr", note) if i.kind == "read"]
    assert [i for i in plan.extract("regarde", "fr", note.replace(".zip", ".pdf")) if i.kind == "read"]


def test_a_picture_of_an_earlier_message_is_converted_one_message_later(service):  # noqa: F811
    """Live 09/12/2026: after « Reconnais le texte de cette image », « convertis l'image en png » was answered « je
    n'ai accès ni à vos fichiers… ». The page now sends the person's earlier picture back with the next message."""
    from PIL import Image

    url, _ = service
    buf = io.BytesIO()
    Image.new("RGB", (320, 200), (200, 120, 60)).save(buf, "JPEG")
    made = [{"name": "affiche.jpg", "content": base64.b64encode(buf.getvalue()).decode(), "turn": 0}]
    events, llm = turn(url, "convertis l'image en png", ["Voici votre image en PNG."], made=made)
    steps = of(events, "step")
    assert [(s["tool"], s["status"]) for s in steps] == [("file_job", "running"), ("file_job", "done")]
    assert steps[0]["arguments"] == {"job": "convert_image", "format": "png"}
    assert [f["name"] for f in of(events, "answer")[0]["files"]] == ["affiche.png"]
