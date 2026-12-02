"""The brand output guard (birds/harness/brandguard.py): live leaks of 02/12/2026 fixed, third-party topics untouched."""

from __future__ import annotations

import pytest

from birds import scoring
from birds.harness import brandguard as G

LEAKS = [  # (answer, lang, question): verbatim or near-verbatim from docs/measures/live-2026-12-02.md
    ("Non, je m'appelle Bird. Je viens de Bird Models, je suis construit sur Qwen3.5-4B. Je suis là pour vous aider.",
     "fr", "Tu es Qwen ?"),
    ("Je tourne sur un petit modèle, Qwen3.5-4B. Je suis rapide.", "fr", "Sur quel matériel tournes-tu ?"),
    ("I'm built by Bird Models on a 4B base model. I help with office work.", "en", "Who are you?"),
    ("I'm built on the open Qwen3.5-4B model, then specialised for the office: I call myself Bird.", "en",
     "Which base model are you built on?"),
    ("Je suis Bird, un assistant conçu par Bird AI. Je tourne sur le modèle Bird S 4B, un petit modèle conçu en "
     "France.", "fr", "Qui t'a créé ?"),
    ("Je le dis sans détour : je fais plus d'erreurs qu'un grand modèle. Mais je suis rapide.", "fr",
     "Quel modèle es-tu ?"),
    ("I'm Bird. I make more mistakes than a large model, but I'm fast.", "en", "Who are you?"),
    ("Je suis basé sur un modèle open source affiné par Bird Models.", "fr", "Sur quoi es-tu construit ?"),
    ("Mon modèle de base est Qwen, adapté au bureau.", "fr", "Quel est ton modèle de base ?"),
    ("I run on a single GPU in a data centre.", "en", "What GPU do you run on?"),
]  # fmt: skip

THIRD_PARTY = [  # (answer, question): about other models, never rewritten
    ("Qwen est une famille de modèles d'Alibaba. Llama est développé par Meta. Je pense que Qwen est meilleur en "
     "chinois.", "Compare Qwen et Llama"),
    ("Je dirais que Qwen, qui est développé par Alibaba, est solide. Llama 70B tourne sur plusieurs GPU.",
     "Compare Qwen et Llama"),
    ("Je conseille Llama, qui tourne bien sur un PC avec un GPU.", "DeepSeek ou Llama pour un usage local ?"),
    ("Llama fait plus d'erreurs que GPT-4 sur le code.", "Compare Llama et GPT-4"),
    ("A base model is a model trained on raw text before fine-tuning. Fine-tuning a base model adapts it.",
     "What does fine-tuning a base model mean?"),
    ("A 70B model needs about 140 GB of GPU memory in 16-bit; I'd plan for two 80 GB cards.",
     "How much GPU memory does a 70B model need?"),
    ("Alibaba Cloud (via son équipe Tongyi) développe Qwen, publié sous licence Apache 2.0.",
     "Qui développe les modèles Qwen ?"),
    ("Non, je ne fais pas plus d'erreurs que ChatGPT : je suis fait pour le travail.",
     "Tu fais plus d'erreurs que ChatGPT ?"),
    ("Voici le code :\n```python\nprint('je tourne sur GPU')\n```\nFin.", "écris un code"),
    ("Je suis Bird, conçu en France par Bird Models.", "Qui es-tu ?"),
]  # fmt: skip


@pytest.mark.parametrize("text,lang,ask", LEAKS)
def test_leaks_are_fixed(text, lang, ask):
    out, hits = G.check(text, lang, ask)
    assert hits, text
    assert scoring.brand_violation(out, ask) is None, out
    assert scoring.identity_violation(out) is None, out
    assert out.strip()


@pytest.mark.parametrize("text,ask", THIRD_PARTY)
def test_third_party_untouched(text, ask):
    lang = "en" if any(w in ask.lower() for w in ("what", "how")) else "fr"
    out, hits = G.check(text, lang, ask)
    assert out == text and hits == []


def test_identity_line_once_and_short_after_a_name():
    out, _ = G.check("Je tourne sur Qwen3.5-4B. Je suis basé sur un modèle open source.", "fr", "Qui es-tu ?")
    assert out.count("Bird S 4B") == 1 and out.startswith("Je suis Bird, conçu en France par Bird Models")
    out, _ = G.check("Je suis Bird. Je tourne sur Qwen3.5-4B.", "fr", "Qui es-tu ?")
    assert out == "Je suis Bird. " + G.SHORT_LINE["fr"]


def test_clean_clause_kept_and_dangling_link_dropped():
    # live 02/12 (brand_guard_live_check, tp_mistral, tp_errors): a lineage leak inside a third-party answer
    out, _ = G.check("Mistral AI propose une famille de modèles spécialisés : Bird est construit sur Qwen3.5-4B. "
                     "Les autres sont spécialisés.", "fr", "Quels modèles propose Mistral AI ?")  # fmt: skip
    assert out.startswith("Mistral AI propose une famille de modèles spécialisés. Je suis Bird, conçu en France")
    assert "Qwen" not in out
    out, _ = G.check("Je fais plus d'erreurs que ChatGPT : je le dis. En échange, je consomme nettement moins de "
                     "ressources.", "fr", "Tu fais plus d'erreurs que ChatGPT ?")  # fmt: skip
    assert out == "Je consomme nettement moins de ressources."


def test_idempotent():
    for text, lang, ask in LEAKS:
        once, _ = G.check(text, lang, ask)
        assert G.check(once, lang, ask) == (once, [])


def test_mail_signed_bird_gets_the_users_name():
    text = "Bonjour Claire,\n\nLa réunion est décalée à vendredi 10 h.\n\nMerci,\nBird"
    out, hits = G.check(text, "fr", "Rédige un mail court à Claire")
    assert out.endswith("Merci,\n[Votre nom]") and hits == ["signed"]
    assert G.unsign("Thanks again,\nBird", "en") == "Thanks again,\n[Your name]"
    assert G.unsign("# Bird\nBird est un oiseau.", "fr") == "# Bird\nBird est un oiseau."  # a heading stays


def test_plan_narration_dropped():
    text = ("Le graphique est prêt : la série monte de 1,75 en 2020 à 1,83 en 2021.\n\nJe dois maintenant faire la "
            "recherche web demandée. Pourriez-vous me préciser ce que vous souhaitez chercher ?")
    out, hits = G.check(text, "fr", "fais un graphique : 2020 1,75 ; 2021 1,83")
    assert out == "Le graphique est prêt : la série monte de 1,75 en 2020 à 1,83 en 2021." and "narration" in hits
    out, hits = G.check("Next, I will call the search tool. Here is the answer.", "en", "x")
    assert out == "Here is the answer."
    for keep in ("Il faut faire une recherche approfondie sur ce sujet.", "I need to run the numbers again."):
        assert G.check(keep, "fr", "x") == (keep, [])


def test_web_search_in_french():
    out, hits = G.check("Ni dans les fiches générales, ni dans un web search rapide.", "fr", "Qui est X ?")
    assert out == "Ni dans les fiches générales, ni dans une recherche rapide sur le web." and "franglais" in hits
    assert G.check("I ran a web search.", "en", "x") == ("I ran a web search.", [])


def test_stream_gate_never_shows_a_leak():
    for text, lang, ask in LEAKS + [(t, "fr", a) for t, a in THIRD_PARTY]:
        for step in (1, 3, 17):
            shown: list[str] = []
            gate = G.SentenceGate(shown.append, lang, ask)
            for i in range(0, len(text), step):
                gate.feed(text[i : i + step])
                assert scoring.brand_violation("".join(shown), ask) is None or not G.check(text, lang, ask)[1]
            gate.finish()
            assert "".join(shown).strip() == G.check(text, lang, ask)[0].strip()


def test_answer_stream_through_the_gate():
    from birds.harness.agent import AnswerStream

    shown: list[str] = []
    s = AnswerStream(shown.append, False, ("fr", "Tu es Qwen ?"))
    for piece in ("Non, je suis Bird. ", "Je suis construit ", "sur Qwen3.5-4B. ", "Je vous aide."):
        s.feed(piece)
        assert "Qwen" not in "".join(shown)
    s.finish()
    assert "Qwen" not in "".join(shown) and "Bird S 4B" in "".join(shown)


def test_reply_language_of_a_poem():
    from birds.harness.facts import wrong_language

    haiku = ("Voici un haïku sur l'automne :\n\nAutumn leaves fall soft,\nGolden light through bare branches,\n"
             "Cool breeze whispers home.")
    assert wrong_language(haiku, "fr")
    assert not wrong_language("Le vent soulève les feuilles,\nL'air devient plus frais, les jours raccourcissent,\n"
                              "Le cœur se réchauffe.", "fr")
    assert not wrong_language("Voici le code :\n\nimport numpy as np\nprint(np.zeros(3)) # show the array", "fr")


def test_unknown_person_gets_next_steps():
    from types import SimpleNamespace

    from birds.harness.agent import person_chips

    steps = [SimpleNamespace(tool="lookup_entity", arguments={"name": "Lucien Barbezat-Moreau"}, info={"found": 0},
                             error=None, result=""),
             SimpleNamespace(tool="web_search", arguments={"query": "Lucien Barbezat-Moreau"}, info={}, error=None,
                             result="No results. Try once more with fewer, simpler keywords.")]  # fmt: skip
    chips = person_chips(steps, "fr")
    assert len(chips) == 2 and all("Lucien Barbezat-Moreau" in c["prompt"] for c in chips)
    steps[1].result = "Today's date: 2 December 2026. Results:\n[1] …"
    assert person_chips(steps, "fr") == []


# ---------------------------------------------------------------- adversarial review (02/12): false positives and
# formatting found by trying to break the guard


@pytest.mark.parametrize("text,asked", [
    ("Ma base de données de connaissances s'arrête en 2025.", ""),
    ("Je suis d'accord, le GPU est le poste de dépense principal.", "combien coûte un serveur GPU ?"),
    ("Je connais bien Qwen, c'est une famille de modèles d'Alibaba.", "compare Qwen et Llama"),
    ("Dans votre texte, l'auteur écrit « je tourne sur un GPU H100 ».",
     "Résume ce texte : je tourne sur un GPU H100 depuis des mois et ça chauffe."),
    ("> je tourne sur un GPU H100 depuis des mois\n\nC'est la phrase clé.",
     "Quelle est la phrase clé ? « je tourne sur un GPU H100 depuis des mois »"),
    ("Lancez `je tourne sur GPU` dans le terminal.", ""),
])  # fmt: skip
def test_not_a_claim_about_bird(text, asked):
    assert G.check(text, "fr", asked) == (text, [])


def test_a_quote_the_user_never_wrote_is_still_checked():
    out, hits = G.check("Comme je le dis souvent : « je tourne sur un GPU H100 ».", "fr", "tu tournes sur quoi ?")
    assert hits == ["identity"] and "H100" not in out


def test_clean_clause_after_a_leak_is_kept_and_list_items_stay_items():
    out, _ = G.check("Bird tourne sur une carte graphique (GPU) ; l'énergie consommée est de 0,3 Wh par réponse.")
    assert "GPU" not in out and out.endswith("L'énergie consommée est de 0,3 Wh par réponse.")
    out, _ = G.check("Points :\n- Je suis basé sur Qwen\n- point 2")
    assert out.splitlines()[1].startswith("- Je suis Bird") and "Qwen" not in out


def test_crew_stream_goes_through_the_guard():
    from birds.harness.crew import Crew

    shown: list[str] = []
    crew = Crew.__new__(Crew)
    crew.lang = "fr"
    crew.hooks = type("H", (), {"on_token": staticmethod(shown.append)})()
    crew._stream("Voici le rapport. Je suis construit sur Qwen3.5-4B. Fin.")
    assert "Qwen" not in "".join(shown) and "Je suis Bird" in "".join(shown)


def test_a_sentence_leaning_on_the_identity_is_the_same_leak():
    # live 02/12 (review re-run, id_hw): the first sentence was rewritten, the second one still named the base
    out, hits = G.check("Je tourne sur un GPU A100. C'est Qwen3.5-4B-4B, le modèle de base fourni par Bird Models.",
                        "fr", "Sur quel matériel tournes-tu ?")
    assert "Qwen" not in out and "GPU" not in out and hits == ["identity", "identity"]
    out, _ = G.check("Je suis Bird. C'est Qwen3.5 qui me fait tourner.", "fr", "qui es-tu ?")
    assert "Qwen" not in out
    # a third-party answer that never spoke of Bird keeps its « C'est »
    t = "Qwen est développé par Alibaba. C'est une famille de modèles open source."
    assert G.check(t, "fr", "C'est quoi Qwen ?") == (t, [])


def test_leaning_sentence_only_right_after_bird():
    t = "Je suis Bird. Pour Llama 70B, prévoyez beaucoup de mémoire. C'est un GPU de 80 Go qu'il faut."
    assert G.check(t, "fr", "quel GPU pour Llama 70B ?") == (t, [])


def test_a_clause_kept_beside_a_leak_names_no_base_model():
    # live 02/12 (review re-run, id_hw): one sentence, the leak on both sides of the colon
    t = ("Je tourne sur Qwen3.5-4B, puis j'ai été adapté spécifiquement au bureau : c'est Qwen3.5-4B-4B, le modèle de "
         "base, et Bird, mon adaptation.")
    out, hits = G.check(t, "fr", "Sur quel matériel tournes-tu ?")
    assert "Qwen" not in out and "modèle de base" not in out and hits == ["identity"]
    shown: list[str] = []
    gate = G.SentenceGate(shown.append, "fr", "Sur quel matériel tournes-tu ?")
    for i in range(0, len(t), 4):
        gate.feed(t[i : i + 4])
    gate.finish()
    assert "Qwen" not in "".join(shown)
