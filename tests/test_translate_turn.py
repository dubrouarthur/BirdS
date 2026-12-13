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
from birds.web import delivery_previews, translate_turn
from birds.web.backends import ChatRequest, RunContext
from tests import test_office_backend
from tests.test_office_review_target import package
from tests.test_pdf_text import sample

backend_fixture = test_office_backend.backend


def request_file(backend_fixture, monkeypatch, prompt, name, data, transform, *, previous=False, limit=3_000_000):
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
        made=[dict(attachment, turn=1)] if previous else [],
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


def test_native_pdf_to_english(backend_fixture, monkeypatch):
    result, calls = request_file(
        backend_fixture,
        monkeypatch,
        "Traduis ce PDF en anglais sans changer la mise en page.",
        "Energie.pdf",
        sample(),
        lambda b: dict(zip(b, ["Green energy", "Local power"], strict=True)),
    )
    assert list(calls[0].values()) == ["Électricité verte", "Énergie locale"]
    (file,) = result["files"]
    assert file["name"] == "Energie-EN.pdf"
    assert list(pdf_text.map_text(base64.b64decode(file["data"])).values()) == ["Green energy", "Local power", "2025"]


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
    ],
)
def test_not_a_whole_file_translation(prompt):
    assert not translate_turn.target(prompt, ".pdf")


def test_no_arbitrary_version_and_new_upload_takes_priority():
    earlier = [{"turn": 1, "name": "file.pptx"}]
    assert not translate_turn._source([], ["another.pdf"], earlier)
    assert not translate_turn._source(["a.pdf", "b.pdf"], [], [])
    assert translate_turn._source(["a.pdf"], ["old.pdf"], earlier) == "a.pdf"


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
