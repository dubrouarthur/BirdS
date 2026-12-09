"""Files, documents and charts working together across turns (docs/HARNESS.md § 32): a file Bird delivered earlier
is at hand again (« convertis-le en PDF »), a figure a run drew goes into a document (« ajoute cette figure au
document »), a chart Bird drew too, and the deliverable open in the canvas is exported by the remote computer
(« exporte en PDF »). The model is scripted; the runner is the real local service of tests/test_runner.py."""

import base64
import io
import json
import shutil
import threading
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from PIL import Image, PngImagePlugin

from birds.canvas import convert, dsl, inserts, patch, turn
from birds.canvas import files as convfiles
from birds.harness import Agent, FakeClient, intents
from birds.harness.tools import actions
from birds.harness.tools import files as file_tools
from birds.web import made
from birds.web.backends import sanitize_filename
from tests.test_file_job import Tok
from tests.test_filejobs import pdf
from tests.test_runner import TOKEN, cfg_for, service  # noqa: F401 - the real runner service, started once

OFFICE = shutil.which("soffice") or shutil.which("libreoffice")
needs_office = pytest.mark.skipif(not OFFICE, reason="LibreOffice is not installed here")


def png(w=640, h=400, color=(30, 90, 200), text=None) -> bytes:
    im = Image.new("RGB", (w, h), "white")
    for x in range(40, w - 40, 60):  # a few bars: a drawn figure, flat colours
        im.paste(color, (x, h - 40 - (x % 200), x + 36, h - 40))
    info = PngImagePlugin.PngInfo()
    if text:
        info.add_text("Comment", text)
    buf = io.BytesIO()
    im.save(buf, "PNG", pnginfo=info)
    return buf.getvalue()


def b64(raw: bytes) -> str:
    return base64.b64encode(raw).decode("ascii")


def docx_bytes(tmp_path: Path, title="Rapport ventes") -> bytes:
    from birds.harness.office import build_docx

    path = tmp_path / "src.docx"
    build_docx(path, title, [{"heading": "Contexte", "content": "Les ventes progressent."},
                             {"heading": "Résultats", "content": "- T1 : 12\n- T2 : 15"}])  # fmt: skip
    raw = path.read_bytes()
    path.unlink()
    return raw


DOC = {"title": "Rapport ventes", "sections": [{"heading": "Contexte", "content": "Les ventes progressent."},
                                                {"heading": "Résultats", "content": "- T1 : 12\n- T2 : 15"}]}  # fmt: skip


def open_doc() -> dict:
    return convert.from_tool("make_document", DOC, "fr")


def canvas_of(doc, **more) -> dict:
    return {"doc": doc, "aid": "a0123456789ab", "version": 1, "open": True, "fresh": True, "charts": [],
            "versions": [], "target": None, **more}  # fmt: skip


# ---------------------------------------------------------------- what the app sends back is checked (made.clean)


def test_only_safe_names_of_known_types_come_back_and_the_newest_copy_wins():
    items = [
        {"name": "../../etc/passwd", "content": "QUJD", "turn": 3},  # no known type once reduced to a basename
        {"name": "..\\..\\rapport final.docx", "content": "QUJD", "turn": 2},
        {"name": "figure-1.png", "content": "QUJD", "turn": 1},
        {"name": "figure-1.png", "content": "REVG", "turn": 5},
        {"name": "run.sh", "content": "QUJD", "turn": 6},
        {"name": "page.svg", "content": "QUJD", "turn": 6},
        {"name": "x.pdf", "content": "not base64 !", "turn": 6},
        {"name": "y.pdf", "content": "", "turn": 6},
        {"name": "z.pdf", "content": "QUJD", "turn": True},  # a boolean is not a position
    ]
    got = made.clean(items, sanitize_filename)
    assert [(m["name"], m["turn"]) for m in got] == [("figure-1.png", 5), ("rapport-final.docx", 2), ("z.pdf", 0)]
    assert got[0]["content"] == "REVG"
    many = [{"name": f"f{i}.png", "content": "QUJD", "turn": i} for i in range(20)]
    kept = made.clean(many, sanitize_filename)
    assert len(kept) == made.MAX_FILES and kept[0]["name"] == "f19.png"  # the newest eight


def test_written_under_their_turn_and_the_folder_starts_empty_each_time(tmp_path):
    root = tmp_path / actions.MADE_DIR
    (root / "0001").mkdir(parents=True)
    (root / "0001" / "old.pdf").write_bytes(b"old")
    names = made.write(tmp_path, [{"name": "a.docx", "content": b64(b"doc"), "turn": 4},
                                  {"name": "bad.pdf", "content": "QUJ", "turn": 4}])  # fmt: skip
    assert names == ["a.docx"] and not (root / "0001").exists()
    assert (root / "0004" / "a.docx").read_bytes() == b"doc"
    assert [(t, list(g)) for t, g in actions.made_groups(tmp_path)] == [(4, ["a.docx"])]


def test_the_request_refuses_what_exceeds_the_binary_budget_and_ignores_bad_entries():
    from birds.web.server import create_app
    from tests.test_web import post_chat, settings

    app = create_app(settings(max_binary_chars=1000))
    with TestClient(app) as client:
        body = {"messages": [{"role": "user", "content": "bonjour"}],
                "made": [{"name": "a.png", "content": "QUJD" * 300, "turn": 1}]}  # fmt: skip
        r = client.post("/api/chat", json=body)
        assert r.status_code == 413 and r.json()["detail"]["code"] == "attachment_too_long"
        body["made"] = [{"name": "evil.sh", "content": "QUJD" * 300, "turn": 1}]  # not a file Bird delivers: left out
        assert post_chat(client, body)[-1] == {"type": "done"}
        body["made"] = [{"name": f"f{i}.png", "content": "QQ==", "turn": 1} for i in range(9)]
        assert client.post("/api/chat", json=body).status_code == 422  # more than eight


# ---------------------------------------------------------------- which files a request means (job_tiers)


def ctx_of(tmp_path, attached=False, files=()):
    return SimpleNamespace(workspace=tmp_path, files=list(files), attached=attached)


def put(tmp_path, turn_no, name, data=b"x"):
    d = tmp_path / actions.MADE_DIR / f"{turn_no:04d}"
    d.mkdir(parents=True, exist_ok=True)
    (d / name).write_bytes(data)


def test_the_latest_delivery_comes_first_then_the_attachments(tmp_path):
    (tmp_path / "contrat.docx").write_bytes(b"x")  # attached in an earlier turn
    put(tmp_path, 2, "ancien.docx")
    put(tmp_path, 6, "rapport.docx")
    put(tmp_path, 6, "figure-1.png")
    ctx = ctx_of(tmp_path)
    assert actions.job_tiers(ctx)[0] == ["figure-1.png", "rapport.docx"]
    assert actions.job_inputs(ctx, "office_to_pdf") == ["figure-1.png", "rapport.docx"]  # the job keeps the .docx
    assert intents.file_job_hint("convertis-le en PDF", "fr", actions.job_tiers(ctx)).args == {"job": "office_to_pdf"}
    # a message that brings its own file means that file, whatever Bird made before
    assert actions.job_tiers(ctx_of(tmp_path, attached=True))[0] == ["contrat.docx"]
    # a job the latest delivery cannot feed falls back on the attachments, then on everything
    pdf(tmp_path / "a.pdf", 1)
    put(tmp_path, 3, "b.pdf", (tmp_path / "a.pdf").read_bytes())
    assert actions.job_inputs(ctx, "compress_pdf") == ["a.pdf", "contrat.docx"]
    assert set(actions.job_inputs(ctx, "merge_pdf")) >= {"a.pdf", "b.pdf"}
    # « fusionne ces deux PDF » with two PDFs attached never takes a PDF Bird made earlier
    pdf(tmp_path / "c.pdf", 1)
    names = actions.job_inputs(ctx_of(tmp_path, attached=True), "merge_pdf")
    assert "b.pdf" not in names and {"a.pdf", "c.pdf"} <= set(names)


def test_a_picture_delivered_last_is_what_le_means(tmp_path):
    (tmp_path / "contrat.docx").write_bytes(b"x")
    put(tmp_path, 4, "figure-1.png", png())
    tiers = actions.job_tiers(ctx_of(tmp_path))
    assert intents.file_job_hint("convertis-le en PDF", "fr", tiers).args == {"job": "images_to_pdf"}
    assert intents.file_job_hint("convertis ce document en PDF", "fr", tiers).args == {"job": "office_to_pdf"}
    assert intents.file_job_hint("résume-le", "fr", tiers) is None


@pytest.mark.parametrize("words", ["exporte en PDF", "Exporte en PDF", "télécharge-le en pdf", "donne-moi le PDF",
                                   "donne-moi une version PDF stp", "je veux le PDF", "export as PDF", "Export as PDF",
                                   "give me the PDF", "ok, exporte-le en PDF"])  # fmt: skip
def test_a_bare_export_is_the_pdf_of_what_is_at_hand(words):
    assert intents.file_job(words, "fr", ["Rapport-ventes.docx"]).args == {"job": "office_to_pdf"}
    assert intents.file_job(words) is None  # nothing at hand: nothing says what to export
    assert intents.file_job(words, "fr", ["scan.pdf"]) is None  # a PDF is never « exported in PDF »


@pytest.mark.parametrize("words", ["ajoute une section sur l'export PDF", "comment exporter en PDF ?",
                                   "exporte ta réponse en PDF", "le PDF est-il à jour ?", "parle-moi du format PDF",
                                   "ajoute un paragraphe sur les avantages du PDF", "résume le PDF",
                                   "donne-moi le plan du document"])  # fmt: skip
def test_a_request_about_content_is_never_an_export(words):
    hit = intents.file_job(words, "fr", ["Rapport-ventes.docx", "scan.pdf"])
    assert hit is None or hit.args is None


# ---------------------------------------------------------------- a picture of the conversation in a document


def test_names_are_data_never_paths():
    assert convfiles.file_name("figure-1.png") == "figure-1.png"
    assert convfiles.file_name("bird_out/runner/figure-1.png") == "figure-1.png"
    assert convfiles.file_name("../../secret.png") == "secret.png"  # only ever matched against the conversation's names
    for target in ("https://example.com/a.png", "//cdn/a.png", "data:image/png;base64,AAAA", "figure.svg", "notes.txt",
                   "file:///etc/passwd.png", ""):  # fmt: skip
        assert convfiles.file_name(target) == ""
    assert convfiles.label_of("figure-1.png") == "Figure 1" and convfiles.label_of("ventes_2026.jpg") == "Ventes 2026"
    assert convfiles.title_of("figure-1.png") == "Figure" and convfiles.title_of("ventes_2026.jpg") == "Ventes 2026"


def test_a_picture_is_re_encoded_bounded_and_loses_its_metadata():
    raw = png(3000, 1800, text="secret-author@example.com")
    assert b"secret-author" in raw
    m = convfiles.media_of({"name": "figure-1.png", "raw": raw}, "u1")
    assert m.fmt == "png" and m.kind == "user" and max(m.w, m.h) == 1600 and b"secret-author" not in m.data
    assert len(m.data) <= 240_000 and Image.open(io.BytesIO(m.data)).format == "PNG"
    photo = io.BytesIO()
    noisy = Image.effect_noise((1200, 900), 80).convert("RGB")
    exif = Image.Exif()
    exif[0x010E] = "GPS 48.85,2.35"
    noisy.save(photo, "JPEG", quality=95, exif=exif)
    m = convfiles.media_of({"name": "photo.jpg", "b64": b64(photo.getvalue())}, "u2")
    assert m.fmt == "jpeg" and b"GPS 48.85" not in m.data and len(m.data) <= 240_000
    svg = b'<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>'
    assert convfiles.media_of({"name": "figure.png", "raw": svg}, "u3") is None  # an SVG under a PNG name
    assert convfiles.media_of({"name": "figure.png", "raw": b"not a picture"}, "u3") is None
    assert convfiles.media_of({"name": "figure.png", "b64": "!!"}, "u3") is None


PICS = [{"name": "figure-1.png", "turn": 3, "raw": png()}]
META = [{"name": "figure-1.png", "turn": 3}]


@pytest.mark.parametrize("words,where", [
    ("ajoute cette figure au document", "end"),
    ("ajoute ce graphique au document", "end"),  # a run's figure is « ce graphique » when Bird drew no chart
    ("mets cette image dans le document", "end"),
    ("insère figure-1.png dans le document", "end"),
    ("ajoute la figure à la fin", "end"),
    ("add this figure to the document", "end"),
    ("mets la figure après la section 1", "b1"),
])  # fmt: skip
def test_the_conversations_picture_is_placed_by_the_harness(words, where):
    p = turn.plan(words, canvas_of(open_doc(), pictures=META), "fr")
    assert p is not None and p.mode == "direct" and p.ops[0]["op"] == "insert" and p.ops[0]["after"] == where
    part = p.ops[0]["block"]["parts"][0]
    assert part["t"] == "image" and part["file"] == "figure-1.png"
    assert "figure-1.png" in p.said and [c["prompt"] for c in p.chips][-1].startswith("Export")
    assert 2 <= len(p.chips) <= 3 and p.label in ("Image insérée", "Picture inserted")


def test_inside_a_named_section_and_the_new_version_shows_it():
    p = turn.plan("ajoute l'image figure-1.png dans la section 2", canvas_of(open_doc(), pictures=META), "fr")
    assert p.ops == [{"op": "append", "id": "b2", "part": p.ops[0]["part"]}]
    doc, done, failed = patch.apply_all(p.base, p.ops)
    assert done and not failed
    entries, unknown = convfiles.place(doc, PICS)
    assert not unknown and [e["id"] for e in entries] == ["u1"] and entries[0]["fmt"] == "png"
    part = doc["blocks"][1]["parts"][-1]
    assert part["media"] == "u1" and "file" not in part and part["query"] == "figure-1.png"
    assert doc["media"]["u1"]["kind"] == "user" and doc["media"]["u1"]["query"] == "figure-1.png"
    again = dsl.validate(doc)  # what the browser sends back the next turn
    assert again["blocks"][1]["parts"][-1]["media"] == "u1"
    assert '::: image file="figure-1.png"' in dsl.to_dsl(again)  # a rewrite of the block keeps the same picture
    # … and a rewrite that drops the media id finds the picture already in the document: no bytes needed
    again["blocks"][1]["parts"][-1].pop("media")
    entries, unknown = convfiles.place(again, [])
    assert not entries and not unknown and again["blocks"][1]["parts"][-1]["media"] == "u1"


@pytest.mark.parametrize("words", ["ajoute une image de tramway", "ajoute cette image ?", "ajoute une figure",
                                   "retire l'image", "remplace l'image par une photo de vélo",
                                   "ajoute une section sur les figures de style"])  # fmt: skip
def test_a_picture_to_search_or_another_request_is_not_an_insertion(words):
    assert inserts.ask_picture(words) is None
    p = turn.plan(words, canvas_of(open_doc(), pictures=META), "fr")
    assert p is None or not any((o.get("block") or {}).get("parts", [{}])[0].get("file") for o in p.ops or []
                                if o.get("op") == "insert")  # fmt: skip


def test_more_than_an_insertion_is_the_models_with_the_pictures_named():
    c = canvas_of(open_doc(), pictures=META)
    p = turn.plan("ajoute cette image et commente-la", c, "fr")
    assert p.mode == "patch" and 'file="figure-1.png"' in p.offer  # never a web search for « cette image »
    assert "figure-1.png" in turn.turn_message(p, "ajoute cette image et commente-la", "fr")
    assert turn.plan("ajoute figure-9.png au document", c, "fr").mode == "patch"  # not in the conversation
    # with no picture in the conversation, nothing changes
    assert inserts.plan("ajoute cette figure au document", open_doc(), [], None, "fr", pictures=[]) is None


def test_the_model_names_a_file_and_an_unknown_one_is_never_searched():
    text = ('# Résultats\nLes ventes montent.\n\n::: image file="figure-1.png" caption="Ventes par mois"\n:::\n\n'
            "# Annexe\n![Carte des agences](carte.png)\n\n![Vélo en ville](https://example.com/velo.jpg)\n")  # fmt: skip
    doc = dsl.parse(text, "doc", "fr")
    parts = [p for b in doc["blocks"] for p in b["parts"] if p["t"] == "image"]
    assert [p.get("file") for p in parts] == ["figure-1.png", "carte.png", None]
    assert parts[0]["caption"] == "Ventes par mois" and parts[2]["query"] == "Vélo en ville"  # a URL is never followed
    entries, unknown = convfiles.place(doc, PICS)
    assert [e["title"] for e in entries] == ["figure-1.png"] and unknown == ["carte.png"]
    assert parts[1]["missing"] is True and parts[1]["query"] == "Carte" and "file" not in parts[1]
    assert "media" not in parts[2]  # the search is the search's (images.resolve), untouched here


def test_ce_graphique_is_the_newest_of_the_chart_and_the_runs_figure():
    chart = inserts.chart_part({"type": "bar", "title": "Ventes", "unit": "k€", "columns": ["Mois", "CA"],
                                "rows": [["Jan", 10], ["Fév", 12]], "source": "request"})  # fmt: skip
    assert chart is not None
    doc = open_doc()
    ops, what, said = inserts.plan("ajoute ce graphique au document", doc, [chart], None, "fr", pictures=META,
                                   chart_turn=5)  # fmt: skip
    assert what == "chart" and ops[0]["block"]["parts"][0]["t"] == "chart" and "données de la conversation" in said
    ops, what, _ = inserts.plan("ajoute ce graphique au document", doc, [chart], None, "fr", pictures=META, chart_turn=1)
    assert what == "picture" and ops[0]["block"]["parts"][0]["file"] == "figure-1.png"
    own = [{"name": "photo.jpg", "turn": 9999, "own": True}]  # a photo sent with the message is not « ce graphique »
    assert inserts.plan("ajoute ce graphique au document", doc, [chart], None, "fr", pictures=own, chart_turn=1)[1] == "chart"
    assert inserts.plan("ajoute cette photo au document", doc, [], None, "fr", pictures=own)[1] == "picture"


def test_a_bird_chart_goes_into_the_docx_drawn_from_its_own_data(tmp_path):
    """No remote computer for this (owner's rule): the chart is drawn by Bird's own renderer, from its data."""
    from docx import Document

    from birds.canvas import export

    chart = inserts.chart_part({"type": "bar", "title": "Ventes", "unit": "k€", "columns": ["Mois", "CA"],
                                "rows": [["Jan", 10], ["Fév", 12], ["Mar", 15]], "source": "request"})  # fmt: skip
    p = turn.plan("ajoute ce graphique au document", canvas_of(open_doc(), charts=[chart]), "fr")
    doc, done, _ = patch.apply_all(p.base, p.ops)
    assert done and doc["blocks"][-1]["parts"][0]["rows"] == [["Jan", 10], ["Fév", 12], ["Mar", 15]]
    data, _, name = export.export(dsl.validate(doc), "docx", {})
    (tmp_path / name).write_bytes(data)
    d = Document(str(tmp_path / name))
    assert len(d.inline_shapes) == 1 and "Ventes" in "\n".join(p.text for p in d.paragraphs)


# ---------------------------------------------------------------- make_document places a named picture (.docx)


def test_make_document_places_a_runs_figure_named_in_a_section(tmp_path):
    from docx import Document

    out = tmp_path / "bird_out" / "runner"
    out.mkdir(parents=True)
    (out / "figure-1.png").write_bytes(png(text="made-by: someone"))
    put(tmp_path, 2, "ancienne.png", png(color=(200, 40, 40)))
    (tmp_path / actions.MADE_DIR / "0002" / "figure.svg").write_text("<svg/>")
    ctx = SimpleNamespace(workspace=tmp_path, files=["bird_out/runner/figure-1.png"], attached=False, lang="fr",
                          request="", config=SimpleNamespace(canvas_sink=None), step_info=None)  # fmt: skip
    args = {"title": "Rapport ventes", "sections": [
        {"heading": "Contexte", "content": "Les ventes progressent."},
        {"heading": "Résultats", "content": "Voici la courbe.\n\n![Ventes par mois en 2026](figure-1.png)\n\nEt l'an passé :"
                                            "\n\n![](ancienne.png)\n\n![Inconnue](absente.png)\n\n![x](../figure.svg)"},
    ]}  # fmt: skip
    text = file_tools.make_document(json.loads(json.dumps(args)), ctx)
    assert "2 figure(s)" in text and args["sections"][1]["content"].count("![") == 4  # the model's arguments untouched
    path = tmp_path / ctx.files[-1]
    d = Document(str(path))
    assert len(d.inline_shapes) == 2
    body = "\n".join(p.text for p in d.paragraphs)
    assert "Ventes par mois en 2026" in body and "figure-1.png" not in body  # its caption, not a stray Markdown line
    blobs = [part.blob for part in d.part.related_parts.values() if "image" in part.content_type]
    assert len(blobs) == 2 and all(b"made-by" not in b for b in blobs)
    preview = ctx.step_info["preview"]
    kinds = [b["k"] for b in preview["blocks"]]
    assert kinds.count("img") == 2 and len(preview["media"]) == 2  # shown in the chat preview of the file
    cap = next(b for b in preview["blocks"] if b["k"] == "cap")
    assert "Ventes par mois en 2026" in "".join(r[0] for r in cap["r"])


def test_the_same_arguments_open_in_the_canvas_with_the_picture():
    args = {"title": "Rapport", "sections": [{"heading": "Résultats",
                                              "content": "La courbe.\n\n![Ventes par mois](figure-1.png)"}]}  # fmt: skip
    doc = convert.from_tool("make_document", args, "fr")
    entries, unknown = convfiles.place(doc, PICS)
    assert len(entries) == 1 and not unknown
    part = next(p for p in doc["blocks"][0]["parts"] if p["t"] == "image")
    assert part["media"] == "u1" and part["alt"] == "Ventes par mois"


# ---------------------------------------------------------------- whole turns: the agent and a real local runner


def agent(cfg, outputs):
    return Agent(FakeClient(outputs), Tok(), cfg, search=None)


@needs_office
def test_convertis_le_en_pdf_right_after_bird_made_a_document(service, tmp_path):  # noqa: F811
    url, _ = service
    (tmp_path / "pieces-jointes").mkdir()
    pdf(tmp_path / "pieces-jointes" / "ancien-scan.pdf", 1)  # attached three turns ago: not what « le » means
    put(tmp_path, 4, "rapport-ventes-20261209.docx", docx_bytes(tmp_path))
    a = agent(cfg_for(url, tmp_path, cache_salt="conv-files-1"), ["Votre document est converti en PDF."])
    run = a.run("maintenant convertis-le en PDF", lang="fr")
    assert [s.tool for s in run.steps] == ["file_job"] and run.steps[0].arguments == {"job": "office_to_pdf"}
    assert run.steps[0].info["auto"] and not run.steps[0].error
    assert run.files == ["bird_out/runner/rapport-ventes-20261209.pdf"]
    assert (tmp_path / run.files[0]).read_bytes().startswith(b"%PDF")
    result = json.loads(a.llm.prompts[0])["messages"][-1]["content"]
    assert "rapport-ventes-20261209.pdf" in result and "one or two sentences" in result


def test_a_figure_of_an_earlier_run_is_an_input_again(service, tmp_path):  # noqa: F811
    url, _ = service
    put(tmp_path, 2, "figure-1.png", png())
    a = agent(cfg_for(url, tmp_path, cache_salt="conv-files-2"), ["Votre figure est maintenant un PDF d'une page."])
    run = a.run("convertis cette image en PDF", lang="fr")
    assert [s.tool for s in run.steps] == ["file_job"] and run.steps[0].arguments == {"job": "images_to_pdf"}
    assert len(run.files) == 1 and (tmp_path / run.files[0]).read_bytes().startswith(b"%PDF")
    # a run of code finds it too, and the model is told its name
    a = agent(cfg_for(url, tmp_path, cache_salt="conv-files-3"), [
        '<tool_call>\n{"name": "run_python", "arguments": {"code": "import os\\nprint(sorted(os.listdir(\'.\')))"}}\n</tool_call>',
        "Le fichier est là.",
    ])  # fmt: skip
    run = a.run("liste les fichiers en Python", lang="fr")
    step = next(s for s in run.steps if s.tool == "run_python")
    assert "figure-1.png" in step.result and "Files of the conversation available" in step.result


# ---------------------------------------------------------------- the web chat, end to end


class Probe(FakeClient):
    """The scripted model of a web turn: the short deciders (router, levels) give nothing, their fallbacks decide."""

    def __init__(self, outputs):
        super().__init__(outputs)
        self.lock = threading.Lock()

    def generate(self, prompt, max_tokens, stop, **kw):
        with self.lock:
            if max_tokens <= 320:
                return {"text": "", "prompt_tokens": 100, "completion_tokens": 0}
        return super().generate(prompt, max_tokens, stop, **kw)


def web_turn(monkeypatch, body, outputs, url=None):
    from birds.canvas import images
    from birds.web.backends import HarnessBackend
    from birds.web.server import create_app
    from tests.test_web import _Tok, post_chat, settings

    monkeypatch.setattr(images, "search_commons", lambda *a, **k: None)
    monkeypatch.setattr(images, "search_openverse", lambda *a, **k: None)
    config = {"runner_url": url, "runner_token": TOKEN} if url else {}
    llm = Probe(outputs)
    app = create_app(settings(), server_backend=HarnessBackend(llm, _Tok(), kind="completions", model="bird-test",
                                                               config=config))  # fmt: skip
    with TestClient(app) as client:
        return post_chat(client, {"reflexion": "auto", **body}), llm


def history(*pairs):
    out = []
    for q, a in pairs:
        out += [{"role": "user", "content": q}, {"role": "assistant", "content": a}]
    return out


@needs_office
def test_web_the_document_made_last_turn_becomes_a_pdf(service, monkeypatch, tmp_path):  # noqa: F811
    url, _ = service
    body = {"messages": [*history(("fais un document Word sur les ventes", "Voici le document.")),
                         {"role": "user", "content": "maintenant convertis-le en PDF"}],
            "conversation_id": "11111111-1111-4111-8111-111111111111",
            "made": [{"name": "rapport-ventes.docx", "content": b64(docx_bytes(tmp_path)), "turn": 1}]}  # fmt: skip
    events, llm = web_turn(monkeypatch, body, ["Votre document est converti en PDF."], url)
    steps = [e for e in events if e["type"] == "step" and e.get("tool") == "file_job"]
    assert steps and steps[-1]["status"] == "done"
    answer = next(e for e in events if e["type"] == "answer")
    assert [f["name"] for f in answer["files"]] == ["rapport-ventes.pdf"]
    assert base64.b64decode(answer["files"][0]["data"]).startswith(b"%PDF") and answer["files"][0]["mime"] == "application/pdf"
    assert any(w["type"] == "terminal" and w.get("job") == "Document en PDF" for w in answer.get("widgets") or [])


def test_web_a_runs_figure_goes_into_the_open_document(monkeypatch):
    doc = open_doc()
    body = {"messages": [*history(("trace les ventes en Python", "Voici la figure.")),
                         {"role": "user", "content": "ajoute cette figure au document"}],
            "canvas": {"aid": "a0123456789ab", "version": 2, "doc": doc},
            "made": [{"name": "figure-1.png", "content": b64(png(text="author: x")), "turn": 1},
                     {"name": "notes.txt", "content": b64(b"hello"), "turn": 1}]}  # fmt: skip
    events, llm = web_turn(monkeypatch, body, [])
    media = [e for e in events if e["type"] == "canvas_media"]
    assert len(media) == 1 and media[0]["aid"] == "a0123456789ab"
    entry = media[0]["media"][0]
    assert entry["id"] == "u1" and entry["kind"] == "user" and entry["fmt"] == "png"
    assert b"author: x" not in base64.b64decode(entry["data"])  # re-encoded: the text chunk is gone
    final = [e for e in events if e["type"] == "canvas" and e["phase"] == "final"][-1]
    assert final["base"] == 2 and final["label"] == "Image insérée"
    last = final["doc"]["blocks"][-1]
    assert last["title"] == "Figure" and last["parts"][0]["media"] == "u1" and len(final["doc"]["blocks"]) == 3
    answer = next(e for e in events if e["type"] == "answer")
    assert "figure-1.png" in answer["content"] and answer["canvas"]["version"] == 3
    assert not llm.prompts  # the harness placed it: no generation
    steps = [c["prompt"] for c in answer.get("next_steps") or answer.get("chips") or []]
    assert "Exporte en PDF" not in steps  # no remote computer on this deployment: the export is not proposed


@needs_office
def test_web_exporte_en_pdf_converts_the_open_document_as_it_stands(service, monkeypatch):  # noqa: F811
    url, _ = service
    doc = open_doc()
    doc["blocks"][0]["parts"][0]["text"] = "Texte modifié dans le canevas, version trois."
    body = {"messages": [*history(("fais un document sur les ventes", "Voici le document.")),
                         {"role": "user", "content": "exporte en PDF"}],
            "conversation_id": "22222222-2222-4222-8222-222222222222",
            "canvas": {"aid": "a0123456789ab", "version": 3, "doc": doc}}  # fmt: skip
    events, llm = web_turn(monkeypatch, body, ["Voici le PDF de votre document."], url)
    assert not [e for e in events if e["type"] == "canvas" and e["phase"] == "final"]  # the document is not changed
    answer = next(e for e in events if e["type"] == "answer")
    assert [f["name"] for f in answer["files"]] == ["Rapport-ventes.pdf"]
    raw = base64.b64decode(answer["files"][0]["data"])
    assert raw.startswith(b"%PDF")
    from pypdf import PdfReader

    text = "\n".join(page.extract_text() for page in PdfReader(io.BytesIO(raw)).pages)
    assert "version trois" in text  # the current version, not the file of the first one


def test_web_an_edit_of_the_open_document_is_still_an_edit(service, monkeypatch):  # noqa: F811
    url, _ = service
    body = {"messages": [{"role": "user", "content": "supprime la section 2"}],
            "canvas": {"aid": "a0123456789ab", "version": 1, "doc": open_doc()}}  # fmt: skip
    events, _ = web_turn(monkeypatch, body, [], url)
    final = [e for e in events if e["type"] == "canvas" and e["phase"] == "final"]
    assert final and len(final[-1]["doc"]["blocks"]) == 1
    assert not [e for e in events if e["type"] == "step" and e.get("tool") == "file_job"]
