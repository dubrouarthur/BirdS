"""One original and independent, verified PDF copies across chat turns."""
import base64
import io
import json
import threading
import time
from types import SimpleNamespace

import pytest
from pypdf import PdfReader

from birds.harness import router
from birds.harness.llm import CompletionsClient
from birds.web import translate_turn
from birds.web.backends import ChatRequest, RunContext
from tests.test_pdf_plain_translation import _word_pdf
from tests.test_translate_turn import backend_fixture  # noqa: F401

AGENT = SimpleNamespace(_allowed=lambda: {"read_file", "make_document"})
HISTORY = [{"role": "user", "content": "traduis en anglais"}, {"role": "assistant", "content": "Bilan-EN.pdf"}]


@pytest.mark.parametrize("text", ["en allemand et en chinois", "en allemand et chinois", "in German and Chinese",
                                  "en allemand & en chinois simplifié", "Traduis le PDF en allemand et en chinois."])
def test_followup_prefers_the_only_uploaded_original(text):
    made = [{"turn": 1, "name": "Bilan-EN.pdf"}]
    assert translate_turn.plan(AGENT, text, [], ["Bilan.pdf"], made, HISTORY) == (
        "Bilan.pdf", ("German", "Chinese"))


@pytest.mark.parametrize("prompt", [
    "Traduis uniquement la page 1 en allemand", "Pas en allemand et en chinois", "Réponds en allemand et en chinois",
    "en allemand ou en chinois", "résume en allemand", "en anglais et en chinois traditionnel",
    "en chinois, puis publie-le", "Traduis en anglais et en allemand seulement le titre",
])
def test_no_implicit_whole_file_action(prompt):
    assert not translate_turn.plan(AGENT, prompt, [], ["Bilan.pdf"], [], HISTORY)


def test_no_ambiguous_source_or_recent_unrelated_task():
    text = "en allemand et en chinois"
    assert not translate_turn.plan(AGENT, text, [], ["Bilan.pdf"], [], [])
    assert not translate_turn.plan(AGENT, text, [], ["Bilan.pdf"], [], HISTORY + [{"role":"user","content":"Explique"}])
    assert not translate_turn.plan(AGENT, text, [], ["A.pdf", "B.pdf"], [], HISTORY)
    assert not translate_turn.plan(AGENT, text, [], ["A.pdf"], [{"name":"B-EN.pdf","turn":1}], HISTORY)
    assert not translate_turn.plan(AGENT, text, ["A.pdf"], [], [], HISTORY)
    assert not translate_turn.plan(AGENT, text, [], ["A.docx"], [], HISTORY)
    assert translate_turn.plan(AGENT, "Traduis en allemand", ["A.pdf"], [], []) == ("A.pdf", "German")
    assert translate_turn.plan(AGENT, "en chinois", [], ["A.pdf"], [], HISTORY) == ("A.pdf", "Chinese")


@pytest.mark.parametrize("fail", ["", "German", "Chinese"])
def test_both_languages_through_chat(backend_fixture, monkeypatch, fail):  # noqa: F811
    original = _word_pdf()
    events, calls = [], []
    def translate(self, messages, max_tokens, **kw):
        language = messages[0]["content"].split("into ")[1].split(".")[0]
        calls.append(language)
        batch = json.loads(messages[-1]["content"])
        converted = ({"Électricité verte":"Grüner Strom", "Énergie locale":"Lokaler Strom", "Bilan annuel":"Jahresbilanz"}
                     if language == "German" else
                     {"Électricité verte":"绿色电力", "Énergie locale":"本地能源", "Bilan annuel":"年度报告"})
        return {"text": json.dumps({k: converted[v] for k, v in batch.items()} if language != fail else {}),
                "finish_reason":"stop", "prompt_tokens":44, "completion_tokens":33, "seconds":1}

    monkeypatch.setattr(CompletionsClient, "chat", translate)
    monkeypatch.setattr(router, "structured_kind", lambda *a, **k: "structured_outputs")
    req = ChatRequest(
        messages=HISTORY + [{"role":"user", "content":"en allemand et en chinois"}],
        attachments=[{"name":"Bilan.pdf","fresh":False,"encoding":"base64","content":base64.b64encode(original).decode()}],
        made=[{"name":"Bilan-EN.pdf","turn":1,"encoding":"base64","content":base64.b64encode(b"unused").decode()}],
        lang="fr", runner_ask=False, reflexion="auto", agent_flow="run")
    backend_fixture.run(req, RunContext(events.append, threading.Event(), lambda _: "signed", time.monotonic() + 180,
                                        max_inline_file_bytes=3_000_000))
    answer, = [e for e in events if e["type"]=="answer"]
    # An empty answer is asked again once for that language only.
    assert calls == [language for language in ("German", "Chinese") for _ in range(1 + (language == fail))]
    results = {f["name"]:PdfReader(io.BytesIO(base64.b64decode(f["data"]))).pages[0].extract_text() for f in answer["files"]}
    assert len(results) == 2 - bool(fail), answer["content"]
    if fail != "German":
        assert "Jahresbilanz" in results["Bilan-DE.pdf"]
    if fail != "Chinese":
        assert "年度报告" in results["Bilan-ZH.pdf"]
    if fail:
        assert "pas obtenu de traduction exploitable" in answer["content"] and "deux copies" not in answer["content"]
    steps = [e for e in events if e["type"] == "step" and e["status"] in ("done","error")]
    assert [s["index"] for s in steps] == [0,1]


@pytest.mark.parametrize(("amount", "unit"), [("50 Mio. €", "50M€"), ("3 Mrd. EUR", "3Md€")])
def test_german_compact_currency_is_not_applied_twice(amount, unit):
    output = translate_turn._translated_value("Recettes " + unit, "Umsatz " + amount, "German", {},
                                              pdf=True, recompose=True)
    assert output == "Umsatz " + unit


def test_chinese_copy_rejects_latin_only_translation_of_a_full_paragraph():
    with pytest.raises(translate_turn.CopiedPassage):
        translate_turn._translated_value("Le comité approuve le plan de financement de cette entreprise.",
                                         "The committee approves the company's funding plan.", "Chinese", {},
                                         pdf=True, recompose=True)
