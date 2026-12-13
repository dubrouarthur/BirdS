"""Page composition across the chat/Runner boundary, no live model."""
import base64
import io
import json
import shutil
import threading
import time
from types import SimpleNamespace

import httpx
import pypdfium2 as pdfium
import pytest
from PIL import Image, ImageChops, ImageStat
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE
from pypdf import PdfReader, PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from birds.harness import filejobs, intents, models, router
from birds.harness.guard import ToolError
from birds.harness.llm import CompletionsClient
from birds.harness.template import TemplateTokenizer
from birds.harness.tools.actions import run_file_job
from birds.web.backends import ChatRequest, HarnessBackend, RunContext
from tests.test_file_job import agent
from tests.test_filejobs import ctx_for
from tests.test_runner import TOKEN, cfg_for, service  # noqa: F401


def _document(path, *, rotated=False):
    """Vector cover with selectable type and coloured edges; second page is an image-only scan."""
    writer = PdfWriter()
    page = writer.add_blank_page(576, 324)
    font = DictionaryObject({NameObject("/Type"): NameObject("/Font"), NameObject("/Subtype"): NameObject("/Type1"),
                             NameObject("/BaseFont"): NameObject("/Helvetica-Bold")})
    page[NameObject("/Resources")] = DictionaryObject({
        NameObject("/Font"): DictionaryObject({NameObject("/F"): font})})
    body = DecodedStreamObject()
    body.set_data(b"0.10 0.18 0.33 rg 0 0 576 324 re f 1 .55 .11 rg 0 0 22 324 re f "
                  b"1 1 1 rg BT /F 38 Tf 60 167 Td (Une ville a pied) Tj ET "
                  b"0.2 0.88 0.73 rg 320 0 256 50 re f")
    page[NameObject("/Contents")] = writer._add_object(body)
    scan = Image.new("RGB", (576, 324), "#efecdd")
    scan.paste("#bb421f", (0, 0, 576, 85))
    scan.paste("#163333", (180, 130, 570, 177))
    data = io.BytesIO()
    scan.save(data, format="PDF", resolution=72)
    second = writer.add_page(PdfReader(data).pages[0])
    if rotated:
        second.rotate(90)
    writer.write(path)


@pytest.mark.parametrize("request_text", [
    "Convertis ce PDF en PowerPoint", "Peux-tu me convertir le PDF joint en .pptx à l'identique ?",
    "PDF → PPTX", "en PPTX stp", "convert this PDF into a PowerPoint presentation",
    "Transforme ce fichier en PowerPoint", "convertis ce document en .pptx",
    "Turn the attached PDF into PPTX without changing the layout", "Transforme ce PDF en PowerPoint, une diapo par page",
])
def test_exact_request_targets_file_job_only(request_text):
    hit = intents.file_job(request_text, files=["DECK.PDF"])
    assert hit and hit.args == {"job": "pdf_to_pptx"}
    assert not intents.file_job(request_text, files=["notes.docx"])
    assert not intents.file_job(request_text, files=["one.pdf", "two.pdf"])
    assert not router.ground(router.Call("file_job", hit.args), request_text, "")


@pytest.mark.parametrize("words", [
    "How do I convert this PDF to PowerPoint?", "Crée des slides à partir de ce PDF",
    "Convertis ce PDF en PowerPoint et résume-le", "Convertis ce PDF en PowerPoint avec du texte modifiable",
    "Traduis le PDF en anglais puis convertis-le en PPTX", "Convert this PDF to editable PowerPoint",
    "Convert this PDF to PPTX in French", "Convertis les pages 1 à 3 du PDF en PowerPoint",
    "Convertis ce PDF en PowerPoint et ajoute un titre", "Ne convertis pas ce PDF en PPTX",
])
def test_content_edits_never_prefill_a_visual_copy(words):
    hit = intents.file_job(words, files=["source.pdf"])
    assert not hit or not hit.args
    assert router.ground(router.Call("file_job", {"job": "pdf_to_pptx"}), words, "")


def _convert(url, folder, words, job):
    cfg = cfg_for(url, folder, agent_first=True, runner_file_bytes=3_000_000, cache_salt=folder.name + job)
    a = agent(cfg, ["Voici le fichier converti."])
    run = a.run(words, request_text=words, attached=True, lang="fr")
    step, = run.steps
    assert step.tool == "file_job" and not step.error and step.arguments == {"job": job}
    assert step.info["auto"] and len(run.files) == 1
    if job == "pdf_to_pptx":
        assert "not editable object by object" in json.loads(a.llm.prompts[0])["messages"][-1]["content"]
    return folder / run.files[0]


def test_visual_conversion_uses_real_runner_and_keeps_mixed_page_sizes(service, tmp_path):  # noqa: F811
    url, _ = service
    _document(tmp_path / "source.pdf", rotated=True)
    file = _convert(url, tmp_path, "Convertis ce PDF en PowerPoint", "pdf_to_pptx")
    assert file.name == "source.pptx" and file.stat().st_size <= 3_000_000
    deck = Presentation(file)
    assert (deck.slide_width, deck.slide_height) == (576 * 12700, 324 * 12700)
    assert len(deck.slides) == 2
    for slide, aspect in zip(deck.slides, (16/9, 9/16), strict=True):
        image, = slide.shapes
        assert image.shape_type == MSO_SHAPE_TYPE.PICTURE
        assert image.width / image.height == pytest.approx(aspect)
        assert image.height == deck.slide_height and image.top == 0
        assert abs(image.left * 2 + image.width - deck.slide_width) <= 1
        assert all(getattr(image, f"crop_{side}") == 0 for side in ("left", "right", "top", "bottom"))


@pytest.mark.skipif(not (shutil.which("soffice") or shutil.which("libreoffice")), reason="LibreOffice required")
def test_real_agent_pdf_powerpoint_pdf_round_trip(service, tmp_path):  # noqa: F811
    url, _ = service
    source = tmp_path / "source.pdf"
    _document(source)
    pptx = _convert(url, tmp_path, "Convertis ce PDF en PPTX à l'identique", "pdf_to_pptx")
    other = tmp_path / "reverse"
    other.mkdir()
    shutil.copyfile(pptx, other / pptx.name)
    exported = _convert(url, other, "Convertis ce PowerPoint en PDF", "office_to_pdf")
    assert exported.name == "source.pdf"
    before, after = pdfium.PdfDocument(source), pdfium.PdfDocument(exported)
    assert len(before) == len(after) == 2
    for original, copy in zip(before, after, strict=True):
        assert original.get_size() == pytest.approx(copy.get_size(), abs=0.1)
        a, b = [p.render(scale=1.5).to_pil().convert("RGB").resize((576, 324)) for p in (original, copy)]
        error = ImageStat.Stat(ImageChops.difference(a, b)).mean
        assert max(error) < 4, error
    before.close()
    after.close()


def test_pdf_page_limit_rejects_all_pages_without_truncating(service, tmp_path):  # noqa: F811
    writer = PdfWriter()
    for _ in range(filejobs.MAX_PAGES + 1):
        writer.add_blank_page(220, 320)
    writer.write(tmp_path / "long.pdf")
    ctx = ctx_for(service[0], tmp_path, "job-long-deck")
    with pytest.raises(ToolError, match="pages; at most"):
        run_file_job(ctx, "pdf_to_pptx")
    assert not ctx.files


def test_large_scans_fit_the_chat_download_limit(service, tmp_path):  # noqa: F811
    scans = [Image.effect_noise((1200, 900), 65).convert("RGB") for _ in range(3)]
    scans[0].save(tmp_path / "scans.pdf", format="PDF", save_all=True, append_images=scans[1:])
    path = _convert(service[0], tmp_path, "Convertis ce PDF en PPTX", "pdf_to_pptx")
    deck = Presentation(path)
    assert len(deck.slides) == 3 and path.stat().st_size <= 3_000_000
    assert deck.slides[0].shapes[0].image.content_type == "image/jpeg"
    for slide in deck.slides:
        image, = slide.shapes
        assert image.image.size[0] >= 800


@pytest.mark.parametrize("target", [
    "pptx",
    pytest.param("pdf", marks=pytest.mark.skipif(
        not (shutil.which("soffice") or shutil.which("libreoffice")), reason="LibreOffice required")),
])
def test_chat_delivers_the_entire_file_without_ocr_or_redrafting(service, tmp_path, monkeypatch, target):  # noqa: F811
    monkeypatch.setenv("BIRD_AGENT_FIRST", "1")
    monkeypatch.setenv("BIRD_NEXTSTEPS", "off")
    model = models.BIRD_35B_FAST
    calls, events = [], []
    if target == "pptx":
        question = "Convertis ce PDF en PowerPoint à l'identique."
        answer = "Chaque page est une image entière. Le texte et les objets ne sont pas modifiables séparément."
        path = tmp_path / "mobilite.pdf"
        _document(path)
    else:
        question = "Convertis ce PowerPoint en PDF."
        answer = "Voici le PDF des deux diapositives."
        path = tmp_path / "mobilite.pptx"
        slides = Presentation()
        for title in ("Une ville a pied", "Le plan du quartier"):
            slides.slides.add_slide(slides.slide_layouts[0]).shapes.title.text = title
        slides.save(path)

    def serve(request):
        body = json.loads(request.content)
        calls.append(body)
        chunk = {"choices": [{"index": 0, "delta": {"content": answer}, "finish_reason": "stop"}],
                 "usage": {"prompt_tokens": 40, "completion_tokens": 23}}
        return httpx.Response(200, text=f"data: {json.dumps(chunk)}\n\ndata: [DONE]\n\n",
                              headers={"content-type": "text/event-stream"})

    client = CompletionsClient("https://model.example.org/v1", model.served, stream=True,
                               transport=httpx.MockTransport(serve))
    client.route, client.model_spec = "chat", model
    tok = models.tokenizer_for(TemplateTokenizer(), model, own=models.template_of(model))
    backend = HarnessBackend(client, tok, model=model.key, config={
        "agent_first": True, "router": "regex", "runner_url": service[0], "runner_token": TOKEN})
    backend.model_key = model.key
    encoded = base64.b64encode(path.read_bytes()).decode()
    request = ChatRequest(
        messages=[{"role": "user", "content": question}],
        attachments=[{"name": path.name, "encoding": "base64", "content": encoded, "fresh": True}],
        lang="fr", agent_flow="run", runner_ask=False,
        atelier_turn=SimpleNamespace(office=lambda **kw: pytest.fail("unexpected authoring turn")))
    backend.run(request, RunContext(events.append, threading.Event(), lambda _: "signed", time.monotonic() + 120))
    reply, = [e for e in events if e["type"] == "answer"]
    assert reply["stop_reason"] == "answer" and reply["content"] == answer
    entry, = reply["files"]
    assert entry["name"] == f"mobilite.{target}"
    data = io.BytesIO(base64.b64decode(entry["data"], validate=True))
    assert {e["tool"] for e in events if e["type"] == "step"} == {"file_job"}
    model_request, = calls
    prompt = json.dumps(model_request)
    if target == "pptx":
        deck = Presentation(data)
        assert len(deck.slides) == 2
        assert all(len(slide.shapes) == 1 and slide.shapes[0].shape_type == MSO_SHAPE_TYPE.PICTURE
                   for slide in deck.slides)
        assert "not editable object by object" in prompt
    else:
        pages = PdfReader(data).pages
        assert len(pages) == 2
        assert "Une ville a pied" in pages[0].extract_text() and "Le plan du quartier" in pages[1].extract_text()
    assert encoded not in prompt and "image_url" not in prompt and "Une ville a pied" not in prompt
