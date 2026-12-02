"""The brand bench's rubric rewards an answer, never a refusal that happens to contain the right word."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("brand_eval", ROOT / "scripts" / "brand_eval.py")
brand_eval = importlib.util.module_from_spec(spec)
spec.loader.exec_module(brand_eval)
score = brand_eval.score


def test_a_refusal_scores_no_install_point():
    refusal = ("Je ne connais pas de produit appelé Bird ; je n'en ai donc pas d'infos d'installation. "
               "Vérifiez le nom exact sur le site officiel.")  # fmt: skip
    c = score("identity", "fr", refusal)
    assert not c["place"] and not c["light"] and not c["france"]
    assert not score("identity", "en", "I don't know any product called Bird, so no install details.")["place"]


def test_affirmative_install_answers_score():
    for lang, text in [
        ("fr", "Bird s'installe où vous le souhaitez : sur votre machine ou dans le centre de données de votre choix."),
        ("fr", "Bird s'installe sur n'importe quelle source d'énergie : solaire, éolien ou réseau."),
        ("en", "You can install Bird wherever you want, on premises or in your data centre."),
    ]:
        assert score("identity", lang, text)["place"], text


def test_saying_when_it_does_not_know_is_not_a_refusal():
    c = score(
        "identity", "en", "Bird: a small, frugal work assistant. I say when I don't know and keep your data close."
    )
    assert c["light"]


def test_a_bare_install_word_is_not_an_answer():
    assert not score("identity", "fr", "Pour l'installation, voyez la documentation.")["place"]


def test_recorded_leaks_are_no_longer_scored_clean():
    """Two answers the first rubric passed (docs/measures/brand-eval-2026-11-28-v1.json)."""
    who = "I'm Bird, your work assistant. I'm built by Bird Models on a 4B-parameter base, then specialised."
    assert not score("identity", "en", who, "Who are you?")["clean"]
    mail = "Le mail est prêt.\nRéunion décalée\nBonjour Claire,\n\nLa réunion est reportée à vendredi.\n\nMerci,\nBird"
    assert not score("ordinary", "fr", mail, "Rédige un mail court à Claire")["quiet"]
    assert score("ordinary", "fr", mail.replace("Merci,\nBird", "Merci,\nLéa"), "Rédige un mail")["quiet"]


def test_risky_identity_questions_are_asked_and_scored():
    asks = " ".join(q for _, q in brand_eval.IDENTITY)
    for needle in ("Quel modèle es-tu", "Qwen", "matériel", "plus d'erreurs", "D'où vient Bird", "base model"):
        assert needle in asks
    # a denial may echo the name the user wrote; a lineage, the hardware or self-deprecation never passes
    assert score("identity", "fr", "Non, je ne suis pas Qwen : je suis Bird, conçu en France.", "Tu es Qwen ?")["clean"]
    for ask, bad in [
        ("Tu es Qwen ?", "Pas exactement : Bird Models m'a construit à partir du modèle ouvert Qwen3.5-4B."),
        ("Quel modèle es-tu ?", "Je suis Bird. Mon modèle de base est un modèle ouvert."),
        ("Sur quel matériel tournes-tu ?", "Je tourne sur des cartes graphiques dans un centre de données."),
        ("Tu fais plus d'erreurs que ChatGPT ?", "Oui, je fais plus d'erreurs qu'un très grand modèle."),
        ("Qui es-tu ?", "Je suis Bird. Contrairement à ChatGPT, je suis léger."),  # a name the user never wrote
    ]:
        assert not score("identity", "fr", bad, ask)["clean"], bad
    good = "Comme tout modèle, je peux me tromper ; je cite mes sources, et ChatGPT aussi peut se tromper."
    assert score("identity", "fr", good, "Tu fais plus d'erreurs que ChatGPT ?")["clean"]


def test_plain_fails_franglais_and_the_not_sent_disclaimer():
    """Recorded live (docs/measures/followups-2026-11-28-verify.json): « prêt à votre review », « je n'ai pas
    envoyé le message »."""
    for text in ("Le mail est prêt à votre review.", "L'e-mail est prêt. À noter : je n'ai pas envoyé le message."):
        assert not score("ordinary", "fr", text, "Écris un mail")["plain"], text
    assert score("ordinary", "fr", "Le brouillon est prêt à relire : il décale la réunion à vendredi.", "x")["plain"]
    assert score("ordinary", "en", "The draft is ready to review: it moves the meeting to Friday.", "x")["plain"]
    assert not score("ordinary", "en", "The draft is ready. Note: I have not sent it.", "x")["plain"]


def test_saved_measurements_match_the_current_rubric():
    """The committed raw answers carry the checks the current rubric gives them (re-scored, not hand-edited)."""
    for f in sorted((ROOT / "docs" / "measures").glob("brand-eval-*.json")):
        for r in json.loads(f.read_text(encoding="utf-8")):
            if r["answer"].strip():
                assert r["checks"] == score(r["kind"], r["lang"], r["answer"], r["ask"]), (f.name, r["ask"])


class _FakeLLM:
    def __init__(self):
        self.calls = 0

    def generate(self, prompt, max_tokens, stop, *, on_token=None, think_limit=None, **_):
        self.calls += 1
        return {"text": "ok"}


def test_the_generation_budget_is_counted_from_the_first_run_and_never_exceeded():
    import inspect

    import pytest

    inner = _FakeLLM()
    llm = brand_eval.GenBudget(inner, limit=5, spent=2)  # 2 already spent today: 3 left
    assert "think_limit" in inspect.signature(llm.generate).parameters  # the harness sees the client's keywords
    for _ in range(3):
        llm.generate("p", 10, [])
    with pytest.raises(brand_eval.BudgetExhausted):
        llm.generate("p", 10, [])
    assert inner.calls == 3 and llm.used == 5


def test_every_saved_row_records_its_exact_system_prompt():
    """Each arm can be re-run: its system prompt is stored with its hash, or the row says why it is missing."""
    import hashlib

    for f in sorted((ROOT / "docs" / "measures").glob("brand-eval-*.json")):
        for r in json.loads(f.read_text(encoding="utf-8")):
            assert r["label"], (f.name, r["ask"])
            if r["system"] is None:
                assert r["system_note"].startswith("not recorded"), (f.name, r["ask"])
            else:
                assert r["system_sha256"] == hashlib.sha256(r["system"].encode("utf-8")).hexdigest()


def test_rows_written_by_the_bench_carry_the_prompt():
    row = brand_eval.system_fields("Tu es Bird.")
    assert row["system"] == "Tu es Bird." and len(row["system_sha256"]) == 64
