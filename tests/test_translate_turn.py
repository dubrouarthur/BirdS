"""Translation must use the attached bytes once. Neither a fresh deck nor a partial file is acceptable."""

import base64
import io
import json
import threading
import time

import pytest
from pptx import Presentation
from pptx.enum.text import MSO_AUTO_SIZE
from pptx.util import Pt
from pypdf import PdfReader, PdfWriter

from birds.canvas import pdf_text, pptx_text
from birds.harness import router
from birds.harness.llm import CompletionsClient
from birds.web import delivery_previews, native_slides, translate_turn
from birds.web.backends import ChatRequest, RunContext
from tests import test_office_backend
from tests.test_office_review_target import package
from tests.test_pdf_text import sample
from tests.test_pptx_text import _deck, _fixed_title, _narrow_title, _parts

backend_fixture = test_office_backend.backend


def request_file(backend_fixture, monkeypatch, prompt, name, data, transform, *, previous=False, earlier=(), limit=3_000_000):
    calls, events = [], []

    def translate(self, messages, max_tokens, **kw):
        blocks = json.loads(messages[-1]["content"])
        calls.append(blocks)
        assert not kw["thinking"] and "tools" not in kw["extra"]
        assert kw["extra"]["structured_outputs"]["json"]["required"] == list(blocks)
        return {
            "text": json.dumps(transform(blocks)),
            "finish_reason": "stop",
            "prompt_tokens": 44,
            "completion_tokens": 33,
            "seconds": 1,
        }

    monkeypatch.setattr(CompletionsClient, "chat", translate)
    monkeypatch.setattr(router, "structured_kind", lambda *a, **k: "structured_outputs")
    monkeypatch.setattr(delivery_previews, "render_revision", lambda *a: None)
    attachment = {"name": name, "encoding": "base64", "content": base64.b64encode(data).decode()}
    request = ChatRequest(
        messages=[{"role": "user", "content": prompt}],
        attachments=[] if previous else [attachment],
        made=[dict(attachment, turn=len(earlier) + 1), *earlier] if previous else [],
        lang="fr",
        runner_ask=False,
        reflexion="auto",
        agent_flow="run",
    )
    backend_fixture.run(
        request,
        RunContext(
            events.append, threading.Event(), lambda _: "signed", time.monotonic() + 180, max_inline_file_bytes=limit
        ),
    )
    (answer,) = [e for e in events if e["type"] == "answer"]
    assert not answer["canvas"]
    return answer, calls


@pytest.mark.parametrize("previous", [False, True])
def test_native_pptx_preserves_source_and_resolves_followup(backend_fixture, monkeypatch, previous):
    raw = package("pptx", "Our 2025 outlook")
    prompt = "améliore cette présentationmet la en francais" if not previous else "Traduis-la en français."
    result, calls = request_file(
        backend_fixture,
        monkeypatch,
        prompt,
        "Bird.pptx",
        raw,
        lambda batch: dict.fromkeys(batch, "Perspectives 2025"),
        previous=previous,
    )
    assert len(calls) == 1
    assert list(calls[0].values()) == ["Our 2025 outlook"]
    (file,) = result["files"]
    assert file["name"] == "Bird-FR.pptx"
    assert list(pptx_text.map_text(base64.b64decode(file["data"])).values()) == ["Perspectives 2025"]
    assert list(pptx_text.map_text(raw).values()) == ["Our 2025 outlook"]


def test_native_translation_follows_the_saved_revision(backend_fixture, monkeypatch):
    original = _fixed_title()
    block = native_slides.process(original, [])[1][0]
    edited, _ = native_slides.process(original, [
        dict(id=block["id"], inline=[dict(start=0, end=12, color="#154ACC")]),
    ])
    old = package("pptx", "Older draft")
    french = "Six services pour l'équipe financière"
    result, calls = request_file(
        backend_fixture,
        monkeypatch,
        "Fais une version en français",
        "Plan-v3.pptx",
        edited,
        lambda batch: dict.fromkeys(batch, french),
        previous=True,
        earlier=[dict(name="Plan-v2.pptx", turn=1, encoding="base64", content=base64.b64encode(old).decode())],
    )
    assert calls == [{"s1.p1": "Six services for the finance team"}]
    (file,) = result["files"]
    assert file["name"] == "Plan-v3-FR.pptx"
    raw = base64.b64decode(file["data"])
    assert pptx_text.map_text(raw) == {"s1.p1": french}
    (run, tail) = Presentation(io.BytesIO(raw)).slides[0].shapes[0].text_frame.paragraphs[0].runs
    assert str(run.font.color.rgb) == "154ACC"
    assert run.font.size.pt == tail.font.size.pt == 58.5


@pytest.mark.parametrize(("source", "prompt", "warning"), [
    (_narrow_title, "Traduis en français", "Le texte risque de dépasser du cadre sur la diapositive 1."),
    (_fixed_title, "Translate this deck into French", "Text may overflow on slide 1."),
])
def test_unresolved_overflow_keeps_the_whole_translation_and_identifies_the_slide(
    backend_fixture, monkeypatch, source, prompt, warning
):
    text = ("Six services pour les équipes chargées de la comptabilité, du contrôle de gestion "
            "et de la planification financière à long terme")
    result, calls = request_file(
        backend_fixture, monkeypatch, prompt, "Plan.pptx", source(), lambda batch: dict.fromkeys(batch, text)
    )
    assert len(calls) == 1
    assert warning in result["content"]
    (file,) = result["files"]
    assert pptx_text.map_text(base64.b64decode(file["data"])) == {"s1.p1": text}


@pytest.mark.parametrize("text", ["Six services pour les équipes financières", "Six services pour l'équipe"])
def test_source_overflow_resolved_in_translation_needs_no_warning(backend_fixture, monkeypatch, text):
    result, _ = request_file(
        backend_fixture, monkeypatch, "Traduis en français", "Plan.pptx", _narrow_title(),
        lambda batch: dict.fromkeys(batch, text),
    )
    (file,) = result["files"]
    assert pptx_text.map_text(base64.b64decode(file["data"])) == {"s1.p1": text}
    assert "diapositive" not in result["content"]


def test_review_only_lists_slides_with_measured_overflow_in_presentation_order(backend_fixture, monkeypatch):
    prs = Presentation()
    for page in range(1, 11):
        slide = prs.slides.add_slide(prs.slide_layouts[6])
        # In LibreOffice the translated text fits 90 pt at -1 pt spacing,
        # but needs more than 110 pt at +1 pt. The font itself is already 12 pt.
        expanded = page in (2, 10)
        for top in (20, 80):
            frame = slide.shapes.add_textbox(Pt(20), Pt(top), Pt(110 if expanded else 90), Pt(19)).text_frame
            frame.auto_size, frame.word_wrap = MSO_AUTO_SIZE.NONE, True
            frame.margin_left = frame.margin_right = frame.margin_top = frame.margin_bottom = 0
            p = frame.paragraphs[0]
            p.line_spacing = Pt(17)
            run = p.add_run()
            run.text = "Team"
            run.font.name = "Unknown" if page == 5 else "Arial"
            run.font.size, run.font.bold = Pt(12), True
            run._r.get_or_add_rPr().set("spc", "100" if expanded or page == 5 else "-100")
    buf = io.BytesIO()
    prs.save(buf)
    result, _ = request_file(
        backend_fixture, monkeypatch, "Traduis en français", "Plan.pptx", buf.getvalue(),
        lambda batch: dict.fromkeys(batch, "Équipe financière"),
    )
    assert result["content"].endswith("Le texte risque de dépasser du cadre sur les diapositives 2 et 10.")
    (file,) = result["files"]
    assert list(pptx_text.map_text(base64.b64decode(file["data"])).values()) == ["Équipe financière"] * 20


@pytest.mark.parametrize("rate", ["125 %", "+12,5 %", "-1,25 %", "12,5"])
def test_translation_keeps_the_actual_rate_when_the_digits_alone_match(backend_fixture, monkeypatch, rate):
    result, calls = request_file(
        backend_fixture, monkeypatch, "Traduis en français", "Plan.pptx",
        package("pptx", "Change -12.5% in 2025 and 4.5% in 2026"),
        lambda batch: dict.fromkeys(batch, f"Évolution {rate} en 2025 et 4,5 % en 2026"),
    )
    assert len(calls) == 1
    (file,) = result["files"]
    labels = pptx_text.map_text(base64.b64decode(file["data"]))
    assert list(labels.values()) == ["Évolution -12.5% en 2025 et 4,5 % en 2026"]


def test_rates_follow_digits_and_ignore_urls():
    rates = translate_turn._preserve_rates
    assert rates("Growth 4.5% in 2026", "Hausse de 4,5 pour cent en 2026") == "Hausse de 4,5 pour cent en 2026"
    assert rates("From 4% to 4%", "De 4 à 4 %") == "De 4% à 4 %"
    assert rates("Impact 1.234%", "Impact 1234 %") == "Impact 1.234%"
    assert rates("Sales -12.5%", "Ventes - 125 %") == "Ventes -12.5%"
    assert rates("Sales - 12.5%", "Ventes 12,5 %") == "Ventes - 12.5%"
    assert rates("See https://example.test/1%20a", "Voir https://example.test/1%20a") == "Voir https://example.test/1%20a"
    with pytest.raises(translate_turn.Incomplete):
        rates("Rates 12% and 3%", "Taux 1 % et 23 %")
    with pytest.raises(translate_turn.Incomplete):
        rates("Sales 125", "Ventes 125 %")


def test_pdf_translation_retains_physical_units_and_signs(backend_fixture, monkeypatch):
    source = sample("BT /F1 11 Tf 25 65 Td (Froid -18 °C et 12 MW) Tj ET\n".encode("cp1252"))
    result, calls = request_file(
        backend_fixture, monkeypatch, "Translate this PDF into English", "Energie.pdf", source,
        lambda b: dict(zip(b, ["Green energy", "Local power", "Cold 18 °F and 12 kW"], strict=True)),
    )
    assert len(calls) == 1
    (file,) = result["files"]
    assert list(pdf_text.map_text(base64.b64decode(file["data"])).values())[-1] == "Cold -18 °C and 12 MW"
    assert list(pdf_text.map_text(source).values())[-1] == "Froid -18 °C et 12 MW"


def test_native_pdf_to_english(backend_fixture, monkeypatch):
    source = sample(b"BT /F1 11 Tf 25 65 Td (Impact -12,5 %) Tj ET\n")
    result, calls = request_file(
        backend_fixture,
        monkeypatch,
        "Traduis ce PDF en anglais sans changer la mise en page.",
        "Energie.pdf",
        source,
        lambda b: dict(zip(b, ["Green energy", "Local power", "Effect 125 %"], strict=True)),
    )
    assert list(calls[0].values()) == ["Électricité verte", "Énergie locale", "Impact -12,5 %"]
    (file,) = result["files"]
    assert file["name"] == "Energie-EN.pdf"
    assert list(pdf_text.map_text(base64.b64decode(file["data"])).values()) == [
        "Green energy", "Local power", "2025", "Effect -12,5 %",
    ]
    assert list(pdf_text.map_text(source).values())[-1] == "Impact -12,5 %"


def _repeated_pdf(pages):
    reader = PdfReader(io.BytesIO(sample()))
    writer = PdfWriter()
    for _ in range(pages):
        writer.add_page(reader.pages[0])
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


@pytest.mark.parametrize("incomplete_last_batch", [False, True])
def test_factory_translates_a_34_page_pdf_in_chat_and_reports_a_block_left_as_it_was(
    backend_fixture, monkeypatch, incomplete_last_batch,
):
    backend_fixture.model_key = "bird-35b-factory"
    source = _repeated_pdf(34)
    texts = {"Électricité verte": "Green energy", "Énergie locale": "Local power"}
    expected = {key: value for key, value in pdf_text.map_text(source).items() if value in texts}
    assert len(expected) == 68
    last = next(reversed(expected))

    def translate(batch):
        translated = {key: texts[value] for key, value in batch.items()}
        if incomplete_last_batch:
            translated.pop(last, None)
        return translated

    result, calls = request_file(
        backend_fixture, monkeypatch, "traduis le doc en anglais et met le en pdf", "Bilan.pdf", source, translate,
    )
    # A block the model leaves out is asked again once, then keeps its source wording (owner decision
    # of 16 December 2026): the copy is delivered and the answer names the page to read again.
    assert [len(batch) for batch in calls] == [32, 32, 4] + [1] * incomplete_last_batch
    assert [key for batch in calls[:3] for key in batch] == list(expected)
    (file,) = result["files"]
    assert file["name"] == "Bilan-EN.pdf"
    assert ("À relire : un passage est resté dans la langue d’origine, page 34." in result["content"]) == incomplete_last_batch
    translated = PdfReader(io.BytesIO(base64.b64decode(file["data"])), strict=True)
    original = PdfReader(io.BytesIO(source))
    assert len(translated.pages) == len(original.pages) == 34
    for number, (before, after) in enumerate(zip(original.pages, translated.pages, strict=True), 1):
        second = "Énergie locale" if incomplete_last_batch and number == 34 else "Local power"
        assert after.extract_text().splitlines() == ["Green energy", second, "2025"]
        assert after.mediabox == before.mediabox
        assert after["/Resources"]["/XObject"]["/Logo"].get_data() == before["/Resources"]["/XObject"]["/Logo"].get_data()


@pytest.mark.parametrize("copied_batch", [1, 2, 3])
def test_factory_asks_again_once_for_a_batch_of_copied_passages(
    backend_fixture, monkeypatch, copied_batch,
):
    backend_fixture.model_key = "bird-35b-factory"
    source = _repeated_pdf(34)
    texts = {"Électricité verte": "Green energy", "Énergie locale": "Local power"}
    index = 0

    def translate(batch):
        nonlocal index
        index += 1
        if index == copied_batch:
            return {key: value.replace(" ", "  ") for key, value in batch.items()}
        return {key: texts[value] for key, value in batch.items()}

    result, calls = request_file(
        backend_fixture, monkeypatch, "traduis le doc en anglais et met le en pdf", "Bilan.pdf", source, translate,
    )
    # The copied batch is under half of the document: one correction request, then a complete copy.
    assert len(calls) == 4 and set(calls[3]) <= set(calls[copied_batch - 1])
    (file,) = result["files"]
    assert "À relire" not in result["content"]
    assert list(pdf_text.map_text(base64.b64decode(file["data"])).values()) == ["Green energy", "Local power", "2025"] * 34
    assert list(pdf_text.map_text(source).values()) == ["Électricité verte", "Énergie locale", "2025"] * 34


def test_factory_declines_a_pdf_that_mostly_comes_back_copied(backend_fixture, monkeypatch):
    backend_fixture.model_key = "bird-35b-factory"
    source = _repeated_pdf(34)
    result, calls = request_file(
        backend_fixture, monkeypatch, "traduis le doc en anglais et met le en pdf", "Bilan.pdf", source,
        lambda batch: {key: value.replace(" ", "  ") for key, value in batch.items()},
    )
    assert len(calls) == 3  # no correction request is paid for an answer that is plainly not a translation
    assert not result.get("files") and "pas obtenu de traduction exploitable" in result["content"]
    assert "intact" in result["content"]


@pytest.mark.parametrize(("line", "refused"), [
    ("Les agents sont dans le bureau et les dossiers sont sur la table.", True),
    ("The staff are in the office and the files are on the table.", False),
    ("Conseil national de la transition écologique", False),
    ("« Les agents sont dans le bureau et les dossiers sont sur la table. »", False),
])
def test_copied_pdf_prose_does_not_confuse_names_quotes_or_target_language(
    backend_fixture, monkeypatch, line, refused,
):
    source = sample(f"BT /F1 8 Tf 25 65 Td ({line}) Tj ET\n".encode("cp1252"))
    texts = {"Électricité verte": "Green energy", "Énergie locale": "Local power"}
    result, calls = request_file(
        backend_fixture, monkeypatch, "Traduis en anglais", "Bilan.pdf", source,
        lambda batch: {key: texts.get(value, value) for key, value in batch.items()},
    )
    assert len(calls) == 1 and line in calls[0].values()
    if refused:
        assert not result.get("files") and "recopié" in result["content"] and "intact" in result["content"]
    else:
        (file,) = result["files"]
        assert list(pdf_text.map_text(base64.b64decode(file["data"])).values()) == [
            "Green energy", "Local power", "2025", line,
        ]


def test_factory_declines_an_oversized_pdf_before_any_model_call(backend_fixture, monkeypatch):
    backend_fixture.model_key = "bird-35b-factory"
    result, calls = request_file(
        backend_fixture, monkeypatch, "Traduis le doc en anglais et met le en PDF", "Bilan.pdf",
        _repeated_pdf(pdf_text._MAX_PAGES + 1), lambda batch: batch,
    )
    assert not calls and not result.get("files")
    assert "PDF" in result["content"] and "intact" in result["content"] and "PowerPoint" not in result["content"]


def test_pptx_translation_preserves_currency_scale_and_valid_localization(backend_fixture, monkeypatch):
    source = "Revenue EUR 3.5 million, costs $12,500.50, margin 12.5%"
    french = "Revenus 3,5 milliards de dollars, coûts 12 500,50 $, marge 12,5 %"
    raw = package("pptx", source)
    result, calls = request_file(
        backend_fixture, monkeypatch, "Traduis en français", "Budget.pptx", raw,
        lambda batch: dict.fromkeys(batch, french),
    )
    assert len(calls) == 1
    (file,) = result["files"]
    assert list(pptx_text.map_text(base64.b64decode(file["data"])).values()) == [
        "Revenus EUR 3.5 million, coûts 12 500,50 $, marge 12,5 %",
    ]
    assert list(pptx_text.map_text(raw).values()) == [source]


def test_pdf_translation_repairs_a_currency_swap_without_redrawing(backend_fixture, monkeypatch):
    source = sample(b"BT /F1 11 Tf 25 65 Td (Budget 5,2 M EUR) Tj ET\n")
    result, calls = request_file(
        backend_fixture, monkeypatch, "Translate this PDF into English", "Finances.pdf", source,
        lambda batch: dict(zip(batch, ["Green energy", "Local power", "Funding USD 5.2 million"], strict=True)),
    )
    assert len(calls) == 1
    (file,) = result["files"]
    assert list(pdf_text.map_text(base64.b64decode(file["data"])).values()) == [
        "Green energy", "Local power", "2025", "Funding 5,2 M EUR",
    ]
    assert list(pdf_text.map_text(source).values())[-1] == "Budget 5,2 M EUR"


@pytest.mark.parametrize(("prompt", "heading", "note", "model", "expected"), [
    ("Traduis en français", "Revenue (USD millions)", "Change −42 bps",
     ("Revenus (milliards d’euros)", "Variation +42 points de base"),
     ("Revenus (millions USD)", "Variation −42 points de base")),
    ("Translate this deck into English", "Revenus (M€)", "Marge +35 points de base",
     ("Revenue (USD billions)", "Margin -35 percentage points"),
     ("Revenue (M€)", "Margin +35 bps")),
    ("Traduis en français", "Energy (MWh)", "Mass 30 tonnes",
     ("Énergie (kWh)", "Masse 30 kg"), ("Énergie (MWh)", "Masse 30 tonnes")),
    ("Translate this deck into English", "Production (GWh)", "Puissance 12 MW",
     ("Output (MWh)", "Power 12 mW"), ("Output (GWh)", "Power 12 MW")),
    ("Traduis en français", "Budget (CAD millions)", "(C$5.8 million)",
     ("Budget (millions USD)", "5,8 millions de dollars américains"),
     ("Budget (millions CAD)", "(5,8 millions CAD)")),
    ("Translate this deck into English", "Dépenses (CAD)", "(7,2 millions de dollars canadiens)",
     ("Costs (USD)", "USD 7.2 million"),
     ("Costs (CAD)", "(CAD 7.2 million)")),
])
def test_chart_and_speaker_notes_keep_the_workbook_units_and_signs(
    backend_fixture, monkeypatch, prompt, heading, note, model, expected
):
    keys = ("s1.chart1.p1", "s1.notes.p1")
    src = pptx_text.replace_text(_deck(), dict(zip(keys, (heading, note), strict=True)))
    answers = dict(zip(keys, model, strict=True))
    result, calls = request_file(
        backend_fixture, monkeypatch, prompt, "Plan.pptx", src, lambda batch: batch | answers,
    )
    assert len(calls) == 1
    (file,) = result["files"]
    out = base64.b64decode(file["data"])
    assert pptx_text.map_text(out) == pptx_text.map_text(src) | dict(zip(keys, expected, strict=True))
    original, translated = _parts(src), _parts(out)
    chart = "ppt/charts/chart1.xml"
    assert {k for k in original if original[k] != translated[k]} == {chart, "ppt/notesSlides/notesSlide1.xml"}
    assert original[chart].split(b"<c:plotArea>")[1] == translated[chart].split(b"<c:plotArea>")[1]


@pytest.mark.parametrize(("source", "model", "expected"), [
    ("Revenue (USD millions)", "Revenus (millions de dollars)", "Revenus (millions de dollars)"),
    ("Revenue 2025 (USD millions)", "Revenus 2025", "Revenus 2025 (millions USD)"),
    ("Sales in USD millions.", "Ventes.", "Ventes (millions USD)."),
    ("Sales (USD millions)", "Ventes (millions de dollars américains)", "Ventes (millions de dollars américains)"),
    ("Sales in millions of dollars", "Ventes en millions de dollars canadiens", "Ventes en millions USD"),
    ("Sales (USD millions)", "Ventes (milliards)", "Ventes (millions USD)"),
    ("Sales (USDm)", "Ventes (M€)", "Ventes (USDm)"),
    ("Sales (US$m)", "Ventes (M€)", "Ventes (US$m)"),
    ("Sales (USD millions) in 2026", "CA (Md€) en 2026", "CA (millions USD) en 2026"),
    ("(USD millions) Sales 2025", "Ventes 2025", "Ventes 2025 (millions USD)"),
    ("Sales (USD millions), costs (EUR millions)", "CA (M€), coûts (M$)", "CA (millions USD), coûts (millions EUR)"),
    ("Sales ($m)", "Ventes (Md€)", "Ventes ($m)"),
    ("Sales (CA$m)", "Ventes (M$)", "Ventes (CA$m)"),
    ("Sales CA$1.2 billion", "Ventes 1,2 milliard de dollars", "Ventes 1,2 milliard CAD"),
    ("Sales -C$5.8 million", "Ventes -5,8 millions de dollars", "Ventes -C$5.8 million"),
    ("Sales C$5.8 million", "Ventes 5,8 millions de dollars canadiens", "Ventes 5,8 millions de dollars canadiens"),
    ("Sales (USD)", "Ventes en euros", "Ventes en USD"),
    ("Sales (EUR millions)", "Ventes en millions d’euros", "Ventes en millions d’euros"),
    ("Sales (USD billions)", "Ventes (USD billions)", "Ventes (milliards USD)"),
    ("Sales (USD billions)", "Ventes (milliards de dollars)", "Ventes (milliards de dollars)"),
    ("Sales (estimated)", "Ventes (estimation)", "Ventes (estimation)"),
    ("Caution https://example.org/(USD)", "Attention https://example.org/(USD)", "Attention https://example.org/(USD)"),
    ("Change −42 bps", "Variation -42 pb", "Variation -42 pb"),
    ("Change +42 basis points", "Variation 42 %", "Variation +42 points de base"),
    ("Change 1 basis point", "Variation 1 point de base", "Variation 1 point de base"),
    ("Change −2.5 pp", "Variation 2,5 points de base", "Variation −2.5 points de pourcentage"),
    ("Margin −2.5%", "Marge 2,5 points de pourcentage", "Marge −2.5%"),
    ("Net −12bp in 2026", "Net 12 en 2026", "Net −12 points de base en 2026"),
    ("Score 35 points", "Résultat de 35 points", "Résultat de 35 points"),
    ("Report (35 pp)", "Rapport (35 pages)", "Rapport (35 pages)"),
    ("Files (12 PB)", "Fichiers (12 Po)", "Fichiers (12 Po)"),
    ("Margin 2 pp", "Marge 2 %", "Marge 2 points de pourcentage"),
    ("Change 2 pp", "Variation 2 points de pourcentage", "Variation 2 points de pourcentage"),
])
def test_unit_labels_and_rate_differences_are_not_interchangeable(source, model, expected):
    assert translate_turn._preserve_rates(source, model, "French") == expected


@pytest.mark.parametrize(("source", "translated", "expected"), [
    ("Budget €12.5 million", "Budget 12,5 millions d’euros", "Budget 12,5 millions d’euros"),
    ("Cost C$5", "Coût 5 dollars américains", "Coût C$5"),
    ("Cost CA$5", "Coût 5 dollars canadiens", "Coût 5 dollars canadiens"),
    ("Cost CAD 5.8m", "Coût 5,8 M CAD", "Coût 5,8 M CAD"),
    ("Cost 5 Canadian dollars", "Coût 5 $ CA", "Coût 5 $ CA"),
    ("Cost Canadian dollars 5", "Coût 5 CAD", "Coût 5 CAD"),
    ("Cost -CA$5", "Coût 5 CAD", "Coût -CA$5"),
    ("Cost 5.8m CAD", "Coût 5,8 M$ US", "Coût 5.8m CAD"),
    ("Cost 5.8 M CAD", "Coût USD 5,8 million", "Coût 5.8 M CAD"),
    ("Cost USD 5", "Coût 5 dollars canadiens", "Coût USD 5"),
    ("Cost USD 5", "Coût CA$5", "Coût USD 5"),
    ("(USD 7.2m)", "7,2 millions de dollars", "(7,2 millions de dollars)"),
    ("Net income: (USD 7.2m)", "Résultat net : 7,2 millions de dollars", "Résultat net : (7,2 millions de dollars)"),
    ("(USD 7.2m)", "(7,2 millions de dollars)", "(7,2 millions de dollars)"),
    ("Net: (USD 7.2m)", "Solde (7,2 millions de dollars)", "Solde (7,2 millions de dollars)"),
    ("Budget 5 CAD / 10 USD", "Budget 5 USD / 10 CAD", "Budget 5 CAD / 10 USD"),
    ("(USD 7.2m)", "(-7,2 M€)", "(USD 7.2m)"),
    ("Coffee (C$5) included", "Café à 5 CAD inclus", "Café à 5 CAD inclus"),
    ("Meal (USD 3)", "Repas à 3 USD", "Repas à 3 USD"),
    ("CA 4,8 milliards d’euros", "Sales EUR 4.8 billion", "Sales EUR 4.8 billion"),
    ("Sales 2.5 million", "Ventes 2,5 milliards", "Ventes 2.5 million"),
    ("Sales €1,000", "Ventes 1 000 €", "Ventes 1 000 €"),
    ("Cost 20 M€", "Coût 20 Md€", "Coût 20 M€"),
    ("Sales -€3.5m", "Ventes 35 M€", "Ventes -€3.5m"),
    ("Sales 100 EUR", "Ventes 100", "Ventes 100 EUR"),
    ("Sales $15bn", "CA 15 milliards de dollars", "CA 15 milliards de dollars"),
    ("Sales $15bn", "CA 15 millions de dollars", "CA $15bn"),
    ("Sales $3.5B", "Ventes 3,5 millions de dollars", "Ventes $3.5B"),
    ("Sales €3.5m", "Ventes 3,5 m EUR", "Ventes 3,5 m EUR"),
    ("Ventes 3,5 Md EUR", "Sales US$3.5B", "Sales 3,5 Md EUR"),
    ("Budget 5 M€", "Funding 5m USD", "Funding 5 M€"),
    ("Budget €2 million", "Budget 2 millions de dollars américains", "Budget €2 million"),
    ("Budget 5 M€", "Funding 5 MEUR", "Funding 5 MEUR"),
    ("Budget 5 M€", "Funding 5 MUSD", "Funding 5 M€"),
    ("Allocation $12", "Allocation 12 US dollars", "Allocation 12 US dollars"),
    ("Sales USD5.4m", "Ventes 5,4 millions de dollars", "Ventes 5,4 millions de dollars"),
    ("Sales ¥25", "Ventes 25 yens", "Ventes 25 yens"),
    ("Sales JPY 25 million", "Ventes 25 M EUR", "Ventes JPY 25 million"),
    ("Budget 50 EUR 2026", "Budget €50 2026", "Budget €50 2026"),
    ("Sales €5 billion", "Ventes 5 milliards d’euros", "Ventes 5 milliards d’euros"),
    ("Sales €12", "Ventes 12 US dollars", "Ventes €12"),
    ("Profit 1 M€", "Profit - US$1 million", "Profit 1 M€"),
    ("Net 1 M€", "Net 1 million pounds sterling", "Net 1 M€"),
    ("Funds €15 million", "Fonds - 15 millions d'euros", "Fonds €15 million"),
    ("Budget 12 EUR / 12 USD", "Budget 12 USD / 12 EUR", "Budget 12 EUR / 12 USD"),
    ("Depth 12 m", "Profondeur 12 mètres", "Profondeur 12 mètres"),
    ("15 millions de kilomètres", "15 million kilometers", "15 million kilometers"),
    ("Sales €20 and -12.5%", "CA $20 et 125 %", "CA €20 et -12.5%"),
    ("See https://example.test/1%20USD", "Voir https://example.test/1%20USD", "Voir https://example.test/1%20USD"),
])
def test_local_currency_and_scale_follow_each_number(source, translated, expected):
    assert translate_turn._preserve_rates(source, translated) == expected


@pytest.mark.parametrize(("source", "model", "expected"), [
    ("Power 12 MW", "Puissance 12 kW", "Puissance 12 MW"),
    ("Power 12 MW", "Puissance 12", "Puissance 12 MW"),
    ("Power 12 MW", "Puissance 12 mW", "Puissance 12 MW"),
    ("Peak 12 MWc", "Pic 12 kWc", "Pic 12 MWc"),
    ("Power 12 megawatts", "Puissance 12 MW", "Puissance 12 MW"),
    ("Power 12 MW", "Puissance 12 mégawatts", "Puissance 12 mégawatts"),
    ("Peak 12 MWp", "Crête 12 MWc", "Crête 12 MWc"),
    ("Use 2.5 MWh/year", "Consommation 2,5 GWh/an", "Consommation 2,5 MWh/an"),
    ("Use 2.5 MWh/year", "Consommation 2,5 MWh/an", "Consommation 2,5 MWh/an"),
    ("Capacity 15 kWh/year", "Capacité 15 kWh/jour", "Capacité 15 kWh/an"),
    ("Price: 15 €/MWh", "Prix : 15 €/kWh", "Prix : 15 €/MWh"),
    ("Price $15/MWh", "Prix 15 $/kWh", "Prix 15 $/MWh"),
    ("Price $15/MWh", "Prix 15 $", "Prix 15 $/MWh"),
    ("Price $15/MWh", "Prix 15 €/kWh", "Prix $15/MWh"),
    ("Price (€/MWh)", "Prix ($/kWh)", "Prix (€/MWh)"),
    ("Price (USD/MWh)", "Prix (USD/kWh)", "Prix (USD/MWh)"),
    ("Price (€/MWh)", "Prix (€/mégawattheure)", "Prix (€/mégawattheure)"),
    ("Price (€/MWh)", "Prix", "Prix (€/MWh)"),
    ("Power 12 to 20 kW", "Puissance 12 kW à 20 kW", "Puissance 12 kW à 20 kW"),
    ("Power 12 to 20 kW", "Puissance 12 MW à 20 MW", "Puissance 12 kW à 20 kW"),
    ("Power 12 kW to 20 kW", "Puissance 12 à 20 kW", "Puissance 12 à 20 kW"),
    ("Temp 5 °C", "Température 5 degrés", "Température 5 °C"),
    ("Temp 5 °C", "Température 5 C", "Température 5 °C"),
    ("Temp 42 °F", "Température 42 C", "Température 42 °F"),
    ("Series 5 C", "Série 5 C", "Série 5 C"),
    ("Output 3 million MWh", "Production 3 kWh", "Production 3 millions de MWh"),
    ("Output 3 million MWh", "Production 3 millions de MWh", "Production 3 millions de MWh"),
    ("Output 3 million MWh", "Production 3 millions", "Production 3 millions de MWh"),
    ("Output 5 billion kWh", "Production 5 milliards de kilowattheures", "Production 5 milliards de kilowattheures"),
    ("Output 5 million tonnes", "Production 5 Mt", "Production 5 millions de tonnes"),
    ("Output 5 million tonnes/year", "Production 5 Mt/an", "Production 5 millions de t/an"),
    ("Mass 10 kg", "Poids 10 Kg", "Poids 10 kg"),
    ("Limit 18 °C", "Limite 18°c", "Limite 18 °C"),
    ("Limit 18 °C", "Limite 18°", "Limite 18 °C"),
    ("Limit 18 °C", "Limite 18 degrés C", "Limite 18 degrés C"),
    ("Energy 5 kWh", "Énergie 5 kW h", "Énergie 5 kW h"),
    ("Energy 5 kWh/day", "Énergie 5 kWh/j", "Énergie 5 kWh/j"),
    ("Volume (m³)", "Volume m³", "Volume m³"),
    ("Energy (MWh)", "Énergie - MWh", "Énergie - MWh"),
    ("Power (MW)", "Puissance, kilowatts", "Puissance, MW"),
    ("Energy (MWh)", "MWh - Énergie", "MWh - Énergie"),
    ("Price (EUR/MWh)", "Prix EUR/kWh", "Prix EUR/MWh"),
    ("Energy (MWh) in 2025", "Énergie en MWh en 2025", "Énergie en MWh en 2025"),
    ("Max. 5 MWh per year", "Max. 5 MWh par année", "Max. 5 MWh par année"),
    ("Emissions 5 tonnes CO₂e", "Émissions 5 tCO₂e", "Émissions 5 tCO₂e"),
    ("Total 5 tCO₂e", "Total 5 tonnes équivalent CO₂", "Total 5 tonnes équivalent CO₂"),
    ("Total 5 tCO₂e", "Total 5 kg CO₂e", "Total 5 tCO₂e"),
    ("Cost 15 €/MWh", "Coût 15 € le MWh", "Coût 15 € le MWh"),
    ("Cost 15 € per MWh", "Coût 15 €/MWh", "Coût 15 €/MWh"),
    ("Cost 15 € per MWh", "Coût 15 €/kWh", "Coût 15 €/MWh"),
    ("Flow 5 MWh/year", "Flux 5 MWh annuels", "Flux 5 MWh annuels"),
    ("Flow 5 MWh/year", "Flux 5 MWh chaque année", "Flux 5 MWh chaque année"),
    ("Flow 5 MWh/year", "Flux 5 kWh annuels", "Flux 5 MWh/an"),
    ("Mass 10 µg", "Masse 10 microgrammes", "Masse 10 microgrammes"),
    ("Energy (MWh)", "Capacité en MWh annuelle", "Capacité en MWh annuelle"),
    ("Surface 5 m²", "Surface 5 m carrés", "Surface 5 m carrés"),
    ("Flow 5 m³", "Débit 5 m cubes", "Débit 5 m cubes"),
    ("Max. 15 °C", "Max. 15° Celsius", "Max. 15° Celsius"),
    ("Volume 30 m³ and 15 liters", "Volume 30 m² et 15 ml", "Volume 30 m³ et 15 litres"),
    ("Total 12 t CO2e", "Total 12 kg CO2e", "Total 12 t CO2e"),
    ("Total 12 kgCO₂e", "Total 12 tCO₂e", "Total 12 kgCO₂e"),
    ("Total 12 kgCO2e/year", "Total 12 kg CO2e/an", "Total 12 kg CO2e/an"),
    ("Carbon (kgCO2e)", "Carbone (kg CO2e)", "Carbone (kg CO2e)"),
    ("Output 5 kW", "Production 5 KW", "Production 5 kW"),
    ("Use 5 TWh", "Énergie 5 térawattheures", "Énergie 5 térawattheures"),
    ("Heat 5 kWh", "Chaleur 5 kilowatts-heures", "Chaleur 5 kilowatts-heures"),
    ("Route 70 km/h", "Route 70 kilomètres par heure", "Route 70 kilomètres par heure"),
    ("Flow 2 m³/s", "Débit 2 mètres cubes par seconde", "Débit 2 mètres cubes par seconde"),
    ("Rate 12 kg/month", "Taux 12 kg/mois", "Taux 12 kg/mois"),
    ("Storage 3 billion tonnes", "Stock 3 billions de tonnes", "Stock 3 milliards de tonnes"),
    ("Battery 4.5 kWh", "Batterie 4,5 Wh", "Batterie 4,5 kWh"),
    ("Limit +2.5 °C", "Limite 2,5 °F", "Limite +2.5 °C"),
    ("Limit 25 °C", "Limite 25 degrés Fahrenheit", "Limite 25 °C"),
    ("Room 20 degrees Celsius", "Salle 20 °C", "Salle 20 °C"),
    ("Room 8 m²", "Salle 8 mètres carrés", "Salle 8 mètres carrés"),
    ("Storage 12 cubic metres", "Stockage 12 m³", "Stockage 12 m³"),
    ("Mass 30 tonnes", "Masse 30 kilogrammes", "Masse 30 tonnes"),
    ("Depth 12 m", "Profondeur 12 mètres", "Profondeur 12 mètres"),
    ("Surface 12 m²", "Superficie 12 km²", "Superficie 12 m²"),
    ("Flow 12 m³/h", "Débit 12 L/h", "Débit 12 m³/h"),
    ("Intensity 12 kWh/m²", "Intensité 12 MWh/km²", "Intensité 12 kWh/m²"),
    ("Mass 15 million tonnes", "Masse 15 milliards de kg", "Masse 15 millions de tonnes"),
    ("Output 3 million tonnes", "Production 3 millions de kilos", "Production 3 millions de tonnes"),
    ("Limit 12 MW", "Limite 12 kilowatts", "Limite 12 MW"),
    ("Speed 12 km/h", "Vitesse 12 mph", "Vitesse 12 km/h"),
    ("Capacity 12 MW, 12 MWh", "Capacité 12 kWh, 12 kW", "Capacité 12 MW, 12 MWh"),
    ("Power (MW) / Energy (MWh)", "Puissance (kW) / Énergie (Wh)", "Puissance (MW) / Énergie (MWh)"),
    ("Energy (MWh)", "Énergie", "Énergie (MWh)"),
    ("Energy [MWh]", "Énergie [kWh]", "Énergie [MWh]"),
    ("Energy MWh", "Énergie kWh", "Énergie MWh"),
    ("Cost per MWh", "Coût par kWh", "Coût par MWh"),
    ("Usage [MWh/month]", "Consommation [kWh/mois]", "Consommation [MWh/mois]"),
    ("Energy in MWh", "Énergie en kWh", "Énergie en MWh"),
    ("MWh", "kWh", "MWh"),
    ("Energy (MWh) 2026", "Énergie (GWh) 2026", "Énergie (MWh) 2026"),
    ("Limit 12 MW, see https://example.org/(MW)", "Seuil 12 kW, voir https://example.org/(MW)",
     "Seuil 12 MW, voir https://example.org/(MW)"),
    ("The 3 teams", "Les 3 équipes", "Les 3 équipes"),
    ("Page 12 and 3 years", "Page 12 et 3 ans", "Page 12 et 3 ans"),
    ("Changes 2025", "Changements 2025", "Changements 2025"),
    ("Labels (S) and (L)", "Tailles (S) et (L)", "Tailles (S) et (L)"),
    ("Series 12", "Série 12 l’an dernier", "Série 12 l’an dernier"),
    ("The price $12 per user", "Le prix de 12 $ par utilisateur", "Le prix de 12 $ par utilisateur"),
    ("12 USD / 12 EUR", "12 EUR / 12 USD", "12 USD / 12 EUR"),
    ("Labels (L)", "Grand format", "Grand format"),
])
def test_measurements_in_caption_and_claim(source, model, expected):
    assert translate_turn._preserve_rates(source, model, "French") == expected


def test_ambiguous_physical_units_are_not_assigned_to_an_arbitrary_series():
    with pytest.raises(translate_turn.Incomplete):
        translate_turn._preserve_rates("Power (MW) and energy (GWh)", "Puissance et énergie (MW)")
    with pytest.raises(translate_turn.Incomplete):
        translate_turn._preserve_rates("Power 2, budget 10", "Puissance 2 kW, budget 10")


def test_no_invented_money_or_redistributed_digits():
    with pytest.raises(translate_turn.Incomplete):
        translate_turn._preserve_rates("Revenue (USD), costs (EUR)", "CA et coûts (USD)")
    with pytest.raises(translate_turn.Incomplete):
        translate_turn._preserve_rates("Users 42", "Utilisateurs 42 €")
    with pytest.raises(translate_turn.Incomplete):
        translate_turn._preserve_rates("Funding EUR 12 & USD 3", "Financement EUR 1 et USD 23")


def test_scale_repair_keeps_translated_nouns():
    preserve = translate_turn._preserve_rates
    assert preserve("15 million kilometers", "15 milliards de kilomètres", "French") == "15 millions de kilomètres"
    assert preserve("15 milliards de clients", "15 million clients", "English") == "15 billion clients"


def test_french_translation_distinguishes_milliards_from_english_billions():
    preserve = translate_turn._preserve_rates
    assert preserve("$5 billion", "$5 billion", "French") == "$5 milliards"
    assert preserve("1 billion euros", "1 billion euros", "French") == "1 milliard d'euros"
    assert preserve("$5 billion", "$5 billion", "English") == "$5 billion"
    assert preserve("https://example.test/5-billion", "https://example.test/5-billion", "French") == "https://example.test/5-billion"
    assert preserve("Sales $5 billion", "CA 5 billions de dollars", "French") == "CA 5 milliards de dollars"
    assert preserve("Sales $5 billion", "CA 5 millions d’euros", "French") == "CA $5 milliards"
    assert preserve("Sales 1 billion euros", "CA 1 million de dollars", "French") == "CA 1 milliard d'euros"


@pytest.mark.parametrize("fault", ["extra_id", "missing", "digit", "too_big", "corrupt", "unchanged"])
def test_failed_translation_never_redraws_or_delivers_partial_data(backend_fixture, monkeypatch, fault):
    raw = package("pptx", "Our 2025 outlook") if fault != "corrupt" else b"not a pptx"

    def translate(batch):
        values = dict.fromkeys(batch, "Perspectives 2024" if fault == "digit" else "Perspectives 2025")
        return {"extra_id": dict(values, other="more"), "missing": {}, "unchanged": batch}.get(fault, values)

    result, calls = request_file(
        backend_fixture,
        monkeypatch,
        "Translate this deck into French",
        "Plan.pptx",
        raw,
        translate,
        limit=64 if fault == "too_big" else 3_000_000,
    )
    assert not result.get("files") and "unchanged" in result["content"]
    # One correction pass for a passage the checks cannot confirm (owner decision 16/12/2026), never a loop.
    assert len(calls) == {"corrupt": 0, "extra_id": 2, "missing": 2, "digit": 2}.get(fault, 1)


@pytest.mark.parametrize(
    "prompt",
    [
        "Traduis juste le titre en anglais",
        "Translate page 2 into English",
        "Réponds en anglais",
        "Convertis ce PDF en PPTX",
        "Explique en anglais comment traduire ce PDF en français",
        "Résume ce PDF en anglais",
        "Ne traduis pas en anglais",
        "Traduction en anglais du paragraphe 2",
        "Translate this PDF into French and give me a PowerPoint",
        "Translate only the captions into English",
        "Do not make an English version",
        "Never create a French version",
        "Make a French version of only the last page",
    ],
)
def test_not_a_whole_file_translation(prompt):
    assert not translate_turn.target(prompt, ".pdf")


def test_no_arbitrary_version_and_new_upload_takes_priority():
    earlier = [{"turn": 1, "name": "file.pptx"}]
    assert not translate_turn._source([], ["another.pdf"], earlier)
    assert not translate_turn._source(["a.pdf", "b.pdf"], [], [])
    assert translate_turn._source(["a.pdf"], ["old.pdf"], earlier) == "a.pdf"


def test_translation_resolves_one_unambiguous_presentation_family():
    v2 = {"turn": 7, "name": "Plan-v2.pptx"}
    v3 = {"turn": 9, "name": "Plan-v3.pptx"}
    both = [v2, v3]
    choose = translate_turn._source
    assert choose([], [], both, "Fais une version en français").endswith("/0009/Plan-v3.pptx")
    assert choose([], [], both[::-1], "Make an English version").endswith("/0009/Plan-v3.pptx")
    assert translate_turn.target("Make an English version", ".pptx") == "English"
    assert translate_turn.target("Traduis la dernière version en anglais", ".pptx") == "English"
    assert translate_turn.target("Translate into French and do not change the layout", ".pptx") == "French"
    for prompt in ("Translate into French and keep the original layout",
                   "Traduis en anglais sans changer la mise en page originale"):
        assert choose([], [], both, prompt).endswith("/0009/Plan-v3.pptx")
    assert not choose([], [], both, "Translate V" + "1" * 5000 + " into English")
    assert not choose(["Plan.pptx"], [], both, "Translate Plan-v2.pptx into English")
    for request in ("Translate Plan-v2.pptx into French", "Traduis la version 2 en anglais", "Translate V2 into French"):
        assert choose([], [], both, request).endswith("/0007/Plan-v2.pptx")
    for request in ("Traduis la V1 en français", "Translate the previous version into English",
                    "Traduis l’original en anglais", "Translate V2 and V3 into French",
                    "Traduis un-autre-v2.pptx en anglais", "Translate Plan.pptx into English"):
        assert not choose([], [], both, request)
    assert not choose([], [], [v2], "Traduis la V3 en anglais")
    assert not choose([], [], [v2, dict(v2, turn=1)])
    assert not choose([], [], [v2, dict(v3, name="Budget-v3.pptx")])
    assert not choose([], [], [v2, dict(v3, name="Plan-v3.pdf")])
    # The person's own file now travels next to the versions made from it (made-data.js withOriginals): the family
    # is still one edit history, the newest version unless another one is asked for.
    assert choose([], ["Plan.pptx"], both).endswith("/0009/Plan-v3.pptx")
    assert choose([], ["Plan.pptx"], both, "Traduis la V1 en français") == "Plan.pptx"
    assert not choose([], ["Plan.pptx"], both, "Traduis le fichier joint en anglais")
    assert not choose([], ["Plan.pptx"], both, "Traduis l’original en anglais")
    assert not choose([], ["Plan.pptx"], [dict(v2, name="Plan-EN.pptx")])
    assert not choose([], ["Plan.pptx", "Autre.pptx"], both)
    assert not choose([], ["Plan.pptx", "Plan-v2.pptx"], [])
    assert choose(["new.pptx"], [], both) == "new.pptx"
    assert choose(["Bilan-2026.pptx"], [], [], "Traduis Bilan 2026.pptx en français") == "Bilan-2026.pptx"
    assert choose(["Ete-2026.pptx"], [], [], "Traduis Été 2026.pptx en français") == "Ete-2026.pptx"
    assert choose([], ["Plan.pptx"], [], "Traduis le fichier joint en anglais") == "Plan.pptx"
    assert not choose([], ["Plan.pptx"], [], "Translate the previous version into English")
    assert not choose([], [], [v2], "Translate the attached file into French")
    pdf = dict(v3, name="Plan-v3.pdf")
    assert not choose([], [], [pdf], "Traduis la V2 en anglais")
    assert not choose([], [], [pdf], "Translate another.pdf into French")
    assert not choose([], [], [pdf, dict(v2, name="Plan-v2.pdf")], "Translate into English")
    assert choose([], [], [pdf], "Traduis Plan-v3.pdf en anglais").endswith("/0009/Plan-v3.pdf")


@pytest.mark.parametrize("second", ["Frais de fonctionnement", "Operating expenses"])
def test_same_pptx_batch_allows_contextual_translations_but_never_fills_a_copy_from_another_slide(
    backend_fixture, monkeypatch, second,
):
    ppt = Presentation()
    title = "Operating expenses"
    for _ in range(2):
        ppt.slides.add_slide(ppt.slide_layouts[0]).shapes.title.text = title
    data = io.BytesIO()
    ppt.save(data)
    translations = ["Charges courantes", second]
    result, calls = request_file(
        backend_fixture, monkeypatch, "Traduis en français", "Budget.pptx", data.getvalue(),
        lambda batch: {key: translations[int(key[1]) - 1] for key in batch},
    )
    assert list(calls[0].values()) == [title, title]
    (file,) = result["files"]
    # The copied title is asked once more, then keeps its own wording: never the other slide's translation.
    assert list(pptx_text.map_text(base64.b64decode(file["data"])).values()) == translations
    if second == title:
        assert calls[1:] == [{"s2.p1": title}]
        assert "1 passage a gardé sa formulation d’origine (diapositive 2) : à relire." in result["content"]
    else:
        assert len(calls) == 1 and "à relire" not in result["content"]


@pytest.mark.parametrize("fail_last", [False, True])
def test_long_deck_keeps_the_source_of_unconfirmed_passages(backend_fixture, monkeypatch, fail_last):
    ppt = Presentation()
    for number in range(35):
        ppt.slides.add_slide(ppt.slide_layouts[0]).shapes.title.text = f"Market {number}"
    data = io.BytesIO()
    ppt.save(data)

    def translate(batch):
        if fail_last and "Market 34" in batch.values():
            return {}
        return {key: v.replace("Market", "Marché") for key, v in batch.items()}

    result, calls = request_file(
        backend_fixture,
        monkeypatch,
        "Traduis le PowerPoint vers le français",
        "Marches.pptx",
        data.getvalue(),
        translate,
    )
    (file,) = result["files"]
    translated = pptx_text.map_text(base64.b64decode(file["data"]))
    if fail_last:
        # Owner decision 16/12/2026: three passages without a usable answer no longer refuse the 35 slides.
        assert [len(b) for b in calls] == [32, 3, 3]
        assert list(translated.values()) == [f"Marché {n}" for n in range(32)] + [f"Market {n}" for n in (32, 33, 34)]
        assert "3 passages ont gardé leur formulation d’origine (diapositives 33, 34, 35) : à relire." in result["content"]
    else:
        assert [len(b) for b in calls] == [32, 3]
        assert list(translated.values()) == [f"Marché {n}" for n in range(35)]


def test_mostly_unusable_translation_is_still_refused(backend_fixture, monkeypatch):
    ppt = Presentation()
    for number in range(4):
        ppt.slides.add_slide(ppt.slide_layouts[0]).shapes.title.text = f"Market {number}"
    data = io.BytesIO()
    ppt.save(data)
    result, calls = request_file(
        backend_fixture, monkeypatch, "Traduis en français", "Marches.pptx", data.getvalue(),
        lambda batch: {key: "Marché 0" for key in batch if key == "s1.p1"},
    )
    assert len(calls) == 2
    assert not result.get("files") and "intact" in result["content"]


@pytest.mark.parametrize(
    "prompt",
    [
        "Traduis la page n° 2 en anglais",
        "Mets cette phrase en anglais",
        "Don't translate this deck into French",
        "Traduis la 2ème diapo en anglais",
        "Mets ce tableau en anglais",
        "Traduis ce passage en anglais",
    ],
)
def test_scoped_edits_stay_with_the_agent(prompt):
    assert not translate_turn.target(prompt, ".pptx")
