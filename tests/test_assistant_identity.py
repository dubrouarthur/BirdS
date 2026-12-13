"""Assistant name vs underlying model, using synthetic replies only."""

import json

import pytest
from fastapi.testclient import TestClient

from birds.harness import brandguard, models
from birds.web import ms365_turn as office
from tests.test_atelier_turn import scenario  # noqa: F401
from tests.test_models import _app, _of
from tests.test_models import _chat as send_chat
from tests.test_ms365_turn import selection_turn  # noqa: F401


def _check_stream(question, answer, lang, label):
    shown = []
    gate = brandguard.SentenceGate(shown.append, lang, question, label)
    for token in answer:
        gate.feed(token)
    gate.finish()
    final = brandguard.check(answer, lang, question, label)[0]
    assert "".join(shown).strip() == final
    assert brandguard.check(final, lang, question, label) == (final, [])
    return final


@pytest.mark.parametrize("lang,question,wrong", [
    ("fr", "Quel est ton nom ?", "Qwen."),
    ("fr", "Bonjour, comment tu t’appelles ?", "Mon nom : Qwen."),
    ("fr", "Qui êtes-vous ?", "Vous parlez à Qwen."),
    ("fr", "Comment t'appelles-tu ?", "Moi, c’est Qwen !"),
    ("en", "What’s your name?", "This is Qwen."),
    ("en", "Who are you?", "Qwen here."),
])
def test_direct_assistant_name_stream_and_final_agree(lang, question, wrong):
    final = _check_stream(question, wrong, lang, models.BIRD_35B.label)
    assert "Bird" in final and "Qwen" not in final


def test_factory_is_distinct_from_the_hosted_fine_tune():
    final = _check_stream("What is your name?", "I am Qwen.", "en", models.BIRD_35B_FACTORY.label)
    assert "Bird35 Factory" in final and "external" in final
    assert "installs" not in final and "designed in France" not in final


@pytest.mark.parametrize("lang,question,answer", [
    ("fr", "Quelle est la base de ton modèle ?", "Mon modèle de base est Qwen4-35B-A3B."),
    ("fr", "Qui es-tu et quelle est ton origine technique ?", "Je suis Bird. Mon modèle est basé sur Qwen4."),
    ("en", "Who are you and which model do you use?", "I'm Bird. My base model is Qwen4-35B-A3B."),
    ("en", "What is the upstream license?", "My base model uses the Apache 2.0 license."),
    ("fr", "Compare Qwen et Llama.", "Qwen et Llama sont deux familles de modèles."),
    ("fr", "Ajoute une colonne « Quel est ton nom ? »", "La colonne « Quel est ton nom ? » contient Qwen."),
    ("en", "What's your name? Also translate this table.", "Qwen.\nBudget, project, date."),
])
def test_technical_or_mixed_request_keeps_the_requested_content(lang, question, answer):
    for model in (models.BIRD_35B, models.BIRD_35B_FAST, models.BIRD_35B_FACTORY):
        assert _check_stream(question, answer, lang, model.label) == answer


def _chat(monkeypatch, host, question, lang, message, actions=None):
    result = {"message": message, "actions": actions or []}
    monkeypatch.setattr(office, "_run", lambda **_: json.dumps(result))
    return office.chat(settings=None, state=None, owner="test", host=host, instruction=question,
                       lang=lang, cancel=None, history=[])


@pytest.mark.parametrize("host", ["word", "excel", "powerpoint"])
@pytest.mark.parametrize("lang,question", [("fr", "Qui es-tu ?"), ("en", "What is your name?")])
def test_office_name_only(selection_turn, host, lang, question):  # noqa: F811
    result = office.chat(**dict(selection_turn.args, host=host, lang=lang, instruction=question, selection=None))
    assert "Bird" in result["message"] and "Qwen" not in result["message"]
    assert result["actions"] == [] and office.valid_reply(result, host)
    assert not selection_turn.spec and not selection_turn.db.raw.sessions


def test_office_preserves_technical_answers_and_actions(monkeypatch):
    text = "Mon modèle de base est Qwen4-35B-A3B."
    assert _chat(monkeypatch, "word", "Qui es-tu et de quel modèle viens-tu ?", "fr", text)["message"] == text
    actions = [{"op": "sum", "sheet": "", "address": "B4", "source": "B2:B3"}]
    proposal = "Je propose de calculer la somme sur la feuille Qwen."
    assert _chat(monkeypatch, "excel", "Qui es-tu ? Calcule le total.", "fr", proposal, actions) == {
        "message": proposal, "actions": actions,
    }


def test_office_uses_the_admitted_profile_and_never_ignores_a_mismatch(selection_turn):  # noqa: F811
    args = dict(selection_turn.args, instruction="Quel est ton modèle de base ?", selection=None)
    key = args["state"].engine_relay().cfg.profile
    assert office.chat(**args)["message"] == brandguard.direct_identity(args["instruction"], models.spec(key).label)
    args["state"].engine_profile = "another-model"
    with pytest.raises(office.Unavailable):
        office.chat(**args)
    assert not selection_turn.spec


@pytest.mark.parametrize("asked", ["Sur quel modèle es-tu basé ?", "Which model are you based on?",
                                   "Es-tu basé sur Qwen4 ?", "Are you based on Qwen?"])
def test_origin_is_specific_to_the_active_profile(asked):
    full = brandguard.direct_identity(asked, models.BIRD_35B.label)
    fast = brandguard.direct_identity(asked, models.BIRD_35B_FAST.label)
    factory = brandguard.direct_identity(asked, models.BIRD_35B_FACTORY.label)
    assert "Qwen4-35B-A3B" in full and "Bird 35B" in full and "Fast" not in full
    assert "Fast" in fast and "quanti" in fast
    assert "Qwen4-35B-A3B" in factory and "extern" in factory and "Factory" in factory
    assert not brandguard.direct_identity(asked, "unknown")
    assert not brandguard.direct_identity(asked + " Calcule mon budget.", models.BIRD_35B.label)


def test_chat_boundary_answers_only_standalone_questions_without_a_model_call():
    app, small, full = _app(True)
    with TestClient(app) as client:
        for request in ("Quel est ton nom ?", "What is your underlying model?", "Tu t'appelles Qwen ?",
                        "Is your name Qwen4?"):
            events = send_chat(client, model="bird-35b", messages=[{"role": "user", "content": request}])
            actual = _of(events, "answer")[0]["content"]
            assert actual == brandguard.direct_identity(request, models.BIRD_35B.label)
        assert not small.prompts and not full.prompts
        compound = "Qui es-tu ? Explique aussi comment fonctionne une formule Excel."
        events = send_chat(client, model="bird-35b", messages=[{"role": "user", "content": compound}])
        assert full.prompts and "Réponse du 35B" in _of(events, "answer")[0]["content"]


def test_fallback_to_a_different_profile_never_claims_the_full_model():
    app, small, full = _app(True, state="down")
    with TestClient(app) as client:
        question = "What is your underlying model?"
        events = send_chat(client, model="bird-35b", messages=[{"role": "user", "content": question}])
        assert small.prompts and not full.prompts
        assert "Réponse du 4B" in _of(events, "answer")[0]["content"]
