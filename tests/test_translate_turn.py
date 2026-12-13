"""Translation must use the attached bytes once. Neither a fresh deck nor a partial file is acceptable."""

import base64
import io
import json
import threading
import time

import pytest
from pptx import Presentation

from birds.canvas import pdf_text, pptx_text
from birds.harness import router
from birds.harness.llm import CompletionsClient
from birds.web import delivery_previews, native_slides, translate_turn
from birds.web.backends import ChatRequest, RunContext
from tests import test_office_backend
from tests.test_office_review_target import package
from tests.test_pdf_text import sample
from tests.test_pptx_text import _fixed_title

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
    assert len(calls) == (0 if fault == "corrupt" else 1)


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
    assert not choose([], ["Plan.pptx"], both)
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


@pytest.mark.parametrize("fail_last", [False, True])
def test_long_deck_all_or_nothing(backend_fixture, monkeypatch, fail_last):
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
    assert [len(b) for b in calls] == [32, 3]
    if fail_last:
        assert not result.get("files") and "intact" in result["content"]
    else:
        (file,) = result["files"]
        translated = pptx_text.map_text(base64.b64decode(file["data"]))
        assert list(translated.values()) == [f"Marché {n}" for n in range(35)]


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
