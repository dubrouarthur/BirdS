"""Reissue an explicit whole-PDF translation without guessing a file or language."""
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
from tests.test_pdf_plain_translation import _WORDS, _word_pdf
from tests.test_translate_turn import backend_fixture  # noqa: F401

AGENT = SimpleNamespace(_allowed=lambda: {"read_file", "make_document"})
RETRY = "bah vas y traduis le"
REFUSAL = (
    "Je n’ai pas pu vérifier que la copie traduite reprendrait tout le texte visible. "
    "Le PDF original est intact. Une version modifiable permettrait de reprendre la traduction."
)


def history(prompt="traduis en anglais\n\n[Fichier joint : Bilan.pdf]", answer=REFUSAL):
    return [{"role": "user", "content": prompt}, {"role": "assistant", "content": answer}]


@pytest.mark.parametrize(("prior", "retry", "language"), [
    ("Traduis ce PDF en allemand\n\n[Fichier joint : pieces-jointes/Bilan.pdf]", "Vas-y, traduis-le !", "German"),
    ("Translate into French\n\n[Attached file : Bilan.pdf]", "Go ahead, translate it please.", "French"),
    ("Traduis en chinois simplifié", "Traduis-le quand même", "Chinese"),
    ("traduis en anglais", RETRY, "English"),
])
def test_retry_inherits_one_target_from_the_user(prior, retry, language):
    assert translate_turn.plan(AGENT, retry, [], ["Bilan.pdf"], [], history(prior)) == ("Bilan.pdf", language)


@pytest.mark.parametrize("prior", [
    "Traduis en anglais\n\n[Fichier joint : Autre.pdf]",
    "Traduis en anglais\n\n[Fichier joint : ailleurs/Bilan.pdf]",
    "Traduis en anglais\n\n[Fichier joint : Autre.pdf]\n[Fichier joint : Bilan.pdf]",
    "Traduis en anglais\n\n[Fichier joint : Bilan.pdf]\nUniquement la couverture",
    "Traduis en anglais et en allemand",
    "Traduis uniquement la page 1 en anglais",
    "Ne le traduis pas en anglais",
    "Explique en anglais le contenu du document",
    "en anglais",
])
def test_no_guessed_previous_request(prior):
    assert not translate_turn.plan(AGENT, RETRY, [], ["Bilan.pdf"], [], history(prior))


@pytest.mark.parametrize("retry", [
    "Ne le traduis pas", "oui vas-y", "traduis-le puis publie-le", "traduis seulement la première page",
    "don't translate it", "Translate it and send it", "Pourquoi le traduire ?",
])
def test_no_implicit_new_task(retry):
    assert not translate_turn.plan(AGENT, retry, [], ["Bilan.pdf"], [], history())


def test_retry_requires_same_source_previous_exchange_and_rights():
    before = history()
    old = ["Bilan.pdf"]
    assert not translate_turn.plan(AGENT, RETRY, ["Bilan.pdf"], old, [], before)
    assert not translate_turn.plan(AGENT, RETRY, [], [*old, "Autre.pdf"], [], before)
    assert not translate_turn.plan(AGENT, RETRY, [], old, [{"name": "Bilan-EN.pdf", "turn": 1}], before)
    assert not translate_turn.plan(AGENT, RETRY, [], ["Bilan.docx"], [], history("Traduis en anglais"))
    assert not translate_turn.plan(AGENT, RETRY, [], old, [], before[:1])
    assert not translate_turn.plan(AGENT, RETRY, [], old, [], before + history("Analyse les ventes"))
    assert not translate_turn.plan(AGENT, "en anglais", [], ["Autre.pdf"], [], before)
    limited = SimpleNamespace(_allowed=lambda: {"read_file"})
    assert not translate_turn.plan(limited, RETRY, [], old, [], before)
    assert translate_turn.plan(AGENT, "Traduis-le en allemand", [], old, [], before) == ("Bilan.pdf", "German")


@pytest.mark.parametrize(("summary", "retry", "lang"), [
    ("résume le doc", "traduis-le", "fr"),
    ("Résumé du PDF", "traduis le", "fr"),
    ("Fais-moi un résumé du document", RETRY, "fr"),
    ("Summarize this document", "Translate it", "en"),
    ("Résume ce document en 5 points clés.", "Traduis-le", "fr"),
    ("Summarise this document in 5 key points.", "Translate it", "en"),
    ("Résume ce document en 5 points", RETRY, "fr"),
    ("Summarise this document in 5 points", "Translate it", "en"),
])
def test_missing_target_after_summary_is_clarified_and_scoped_to_one_pdf(summary, retry, lang):
    upload = "Fichier joint" if lang == "fr" else "Attached file"
    previous = history(summary + f"\n\n[{upload} : Bilan.pdf]", "Rapport annuel.")
    plan = translate_turn.plan(AGENT, retry, [], ["Bilan.pdf"], [], previous)
    assert plan == ("Bilan.pdf", None)
    run = translate_turn.attempt(AGENT, None, lang, plan)
    assert run.report["awaiting_input"] and not run.steps and not run.files
    assert ("quelle langue" if lang == "fr" else "Which language") in run.answer
    previous += history(retry, run.answer)
    assert translate_turn.plan(AGENT, "en anglais", [], ["Bilan.pdf"], [], previous) == ("Bilan.pdf", "English")
    assert translate_turn.plan(AGENT, "German", [], ["Bilan.pdf"], [], previous) == ("Bilan.pdf", "German")
    assert not translate_turn.plan(AGENT, "anglais", [], ["Autre.pdf"], [], previous)
    assert not translate_turn.plan(AGENT, "anglais", ["Autre.pdf"], ["Bilan.pdf"], [], previous)
    assert not translate_turn.plan(AGENT, "anglais puis envoie-le", [], ["Bilan.pdf"], [], previous)
    assert not translate_turn.plan(AGENT, "anglais", [], ["Bilan.pdf"], [], previous[:-2])


@pytest.mark.parametrize(("before", "prompt", "reply"), [
    (history(), RETRY, None),
    (history("Résume ce PDF", "Rapport annuel."), "traduis le en anglais", None),
    (history("Fais un résumé du doc", "Rapport annuel."), "traduis le", "anglais"),
])
def test_chat_routes_the_original_once_to_native_translation(
        backend_fixture, monkeypatch, before, prompt, reply):  # noqa: F811
    original = _word_pdf()
    calls = []

    def translate(self, messages, max_tokens, **kw):
        assert "into English" in messages[0]["content"]
        batch = json.loads(messages[-1]["content"])
        calls.append(batch)
        return {"text": json.dumps({k: _WORDS[v] for k, v in batch.items()}),
                "finish_reason": "stop", "prompt_tokens": 44, "completion_tokens": 33, "seconds": 1}

    monkeypatch.setattr(CompletionsClient, "chat", translate)
    monkeypatch.setattr(router, "structured_kind", lambda *a, **k: "structured_outputs")

    def send(messages):
        events = []
        request = ChatRequest(
            messages=messages,
            attachments=[{"name": "Bilan.pdf", "fresh": False, "encoding": "base64",
                          "content": base64.b64encode(original).decode()}],
            lang="fr", runner_ask=False, reflexion="auto", agent_flow="run",
        )
        backend_fixture.run(request, RunContext(events.append, threading.Event(), lambda _: "signed",
                                                time.monotonic() + 180, max_inline_file_bytes=3_000_000))
        answer, = [e for e in events if e["type"] == "answer"]
        sent, = [e["content"] for e in events if e["type"] == "user"]
        return answer, sent

    messages = before + [{"role": "user", "content": prompt}]
    answer, sent = send(messages)
    if reply:
        assert answer["awaiting_input"] and not answer["files"] and not calls
        answer, _ = send(before + history(sent, answer["content"]) + [{"role": "user", "content": reply}])
    file, = answer["files"]
    assert len(calls) == 1 and file["name"] == "Bilan-EN.pdf"
    page, = PdfReader(io.BytesIO(base64.b64decode(file["data"])), strict=True).pages
    assert page.extract_text().splitlines() == ["Green energy", "Local energy", "2025", "Annual report"]
