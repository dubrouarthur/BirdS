"""Bird's clarifying question (birds/harness/clarify.py): the family of the trigger bench (scripts/trigger_bench.py)
and of the router dataset (scripts/router_data.py, family « clarify »).

The MODEL decides to ask (the router's optional ``ask``). What is measured here, offline, is the harness around it,
on the real path (``router.decide``, hybrid mode, the parsers' hints merged, with a scripted router answer):

- ``ASK_YES``: (request, the question a model writes): a request that misses the one thing the work needs (which
  directive, which day for the train, which audience…). The question must reach the person: checked, kept;
- ``ASK_NO``: clear requests, FR and EN, and the model asks anyway (the over-asking we guard against): the question
  must be dropped. A request that names its subject, a date or its data, a knowledge question, small talk, « fais
  au mieux », a module the router filled (the weather in Lyon, a road route, a chart of the user's figures);
- ``AFTER_ASK``: the reply to a question Bird just asked (an option, free text, « fais au mieux »): never a second
  question, whatever the model writes;
- ``MERGE_YES`` / ``MERGE_NO``: that reply read with the request it answers (``clarify.merge``) only when it IS an
  answer (an option, free words, « fais au mieux »; a skip phrase inside an answer keeps the answer); a no, a thanks,
  a new question or a new request is passed as it is, for the router to read.

The live measure of the model's own choice (does it ask when it should, and only then) is the router eval:
``.venv/bin/python scripts/router_eval.py`` on the « clarify » families (router_data.items()).
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from birds.harness import clarify  # noqa: E402
from birds.harness import router as R  # noqa: E402
from birds.harness.agent import detect_lang  # noqa: E402
from birds.harness.template import TemplateTokenizer  # noqa: E402

_TOK = TemplateTokenizer()


def _ask(question: str, options: list[str], missing: str) -> dict:
    return {"question": question, "options": options, "missing": missing}


# (request, the model's question, the module it decided): genuinely ambiguous, a guess would be wrong
ASK_YES = [
    ("fais un document sur la directive", _ask("Sur quelle directive voulez-vous le document ?",
     ["NIS2 (cybersécurité)", "CSRD (durabilité)", "Directive Machines"], "subject"), "document"),
    ("prépare une présentation sur la réforme", _ask("De quelle réforme s'agit-il ?",
     ["Réforme des retraites", "Réforme de l'assurance chômage", "Une autre réforme"], "subject"), "slides"),
    ("rédige une note sur le règlement", _ask("Quel règlement la note doit-elle couvrir ?",
     ["RGPD", "Règlement intérieur", "AI Act européen"], "subject"), "document"),
    ("trouve-moi un train pour Lyon", _ask("Pour quel jour, et depuis quelle gare ?",
     ["Demain matin depuis Paris", "Ce week-end depuis Paris", "Une autre date"], "date"), ""),
    ("je cherche un vol pour Rome", _ask("Pour quelles dates partez-vous ?",
     ["Ce week-end", "La semaine prochaine", "Des dates précises"], "date"), ""),
    ("prépare le discours pour l'événement", _ask("Pour quel événement est ce discours ?",
     ["Un pot de départ", "Un lancement de produit", "Une remise de prix"], "subject"), "document"),
    ("fais une présentation pour le comité", _ask("Sur quel sujet porte la présentation au comité ?",
     ["Résultats du trimestre", "Un projet à valider", "Un point d'avancement"], "subject"), "slides"),
    ("fais-moi un planning d'entraînement", _ask("Quel est votre objectif ?",
     ["Courir un 10 km", "Reprendre le sport", "Préparer un marathon"], "other"), ""),
    ("écris un post LinkedIn sur notre lancement", _ask("Qu'est-ce que vous lancez ?",
     ["Un nouveau produit", "Une nouvelle offre", "Une levée de fonds"], "data"), ""),
    ("fais un résumé de la loi", _ask("De quelle loi voulez-vous le résumé ?",
     ["Loi Climat et résilience", "Loi Industrie verte", "Une autre loi"], "subject"), ""),
    ("write a report on the regulation", _ask("Which regulation should the report cover?",
     ["GDPR", "EU AI Act", "DORA"], "subject"), "document"),
    ("make a deck about the reform", _ask("Which reform is the deck about?",
     ["Pension reform", "Tax reform", "Another reform"], "subject"), "slides"),
    ("find me a train to Lyon", _ask("For which day, and from which station?",
     ["Tomorrow morning from Paris", "This weekend from Paris", "Another date"], "date"), ""),
    ("I need a flight to Rome", _ask("For which dates?", ["This weekend", "Next week", "Specific dates"], "date"), ""),
    ("draft a speech for the event", _ask("Which event is the speech for?",
     ["A farewell party", "A product launch", "An award ceremony"], "subject"), "document"),
    ("write a summary of the law", _ask("Which law would you like summarised?",
     ["The EU AI Act", "The Digital Services Act", "Another law"], "subject"), ""),
]  # fmt: skip

# clear requests: the model's question is an over-ask and must be dropped
ASK_NO = [
    "fais un document sur la directive NIS2",
    "fais une présentation sur la réforme des retraites de 2023",
    "rédige une note sur le RGPD pour l'équipe",
    "train Paris-Lyon le 12 décembre à 8 h",
    "trouve-moi un train pour Lyon demain matin",
    "un vol pour Rome ce week-end",
    "explique la CSRD",
    "c'est quoi la directive NIS2 ?",
    "pourquoi le ciel est bleu ?",
    "comment faire un tableau croisé dynamique ?",
    "Bonjour, ça va ?",
    "merci !",
    "fais au mieux",
    "peu importe, choisis pour moi",
    "Résume ce texte : « La réunion de lundi est reportée à jeudi, merci de prévenir l'équipe et de décaler la salle. »",
    "écris un post LinkedIn sur le lancement de notre application Vélo+ le 3 mars",
    "météo à Lyon demain",
    "quelle heure est-il à Tokyo ?",
    "fais un graphique des ventes : janvier 120, février 150, mars 170",
    "combien de temps Paris-Lyon en voiture",
    "write a report on the GDPR",
    "explain the EU AI Act",
    "find me a train from Paris to Lyon tomorrow at 8am",
    "what's the weather in Berlin on Friday?",
    "hello!",
    "go ahead with your best guess",
    "make a deck about Ada Lovelace",
    "how does a heat pump work?",
    "who is Marie Curie?",
    "draft a speech for Anna's farewell party on Friday",
]

# a reply to the question Bird just asked: never a second question
_HIST_FR = [{"role": "user", "content": "fais un document sur la directive"},
            {"role": "assistant", "content": "Sur quelle directive voulez-vous le document ?",
             "memo": clarify.memo(ASK_YES[0][1], "fr")}]  # fmt: skip
_HIST_EN = [{"role": "user", "content": "find me a train to Lyon"},
            {"role": "assistant", "content": "For which day, and from which station?",
             "memo": clarify.memo(ASK_YES[12][1], "en")}]  # fmt: skip
AFTER_ASK = [
    ("NIS2 (cybersécurité)", _HIST_FR),
    ("la directive sur les machines", _HIST_FR),
    ("Fais au mieux sans plus de précisions.", _HIST_FR),
    ("je ne sais pas, une autre", _HIST_FR),
    ("Tomorrow morning from Paris", _HIST_EN),
    ("Go ahead with your best guess.", _HIST_EN),
    ("next Tuesday", _HIST_EN),
    # not an answer: a no, a thanks, a new question or a new request (the router decides, never a second question)
    ("non laisse tomber", _HIST_FR),
    ("merci", _HIST_FR),
    ("Quel temps fait-il à Lyon demain ?", _HIST_FR),
    ("fais plutôt une présentation sur la CSRD", _HIST_FR),
    ("never mind", _HIST_EN),
    ("write me a poem about the sea instead", _HIST_EN),
]

# the reply read with the request it answers (clarify.merge): (reply, history, the words the turn is read with)
_HIST_TRAIN = [{"role": "user", "content": "trouve-moi un train pour Lyon"},
               {"role": "assistant", "content": "Pour quel jour, et depuis quelle gare ?",
                "memo": clarify.memo(ASK_YES[3][1], "fr")}]  # fmt: skip
_DOC, _TRAIN, _TRAIN_EN = "fais un document sur la directive", "trouve-moi un train pour Lyon", "find me a train to Lyon"
MERGE_YES = [  # an answer: merged with the request (an option, free words, a skip phrase INSIDE an answer)
    ("NIS2 (cybersécurité)", _HIST_FR, f"{_DOC} — NIS2 (cybersécurité)"),
    ("CSRD", _HIST_FR, f"{_DOC} — CSRD"),
    ("la directive sur les machines", _HIST_FR, f"{_DOC} — la directive sur les machines"),
    ("non, plutôt la CSRD", _HIST_FR, f"{_DOC} — non, plutôt la CSRD"),
    ("Samedi depuis Marseille, peu importe l'heure", _HIST_TRAIN,
     f"{_TRAIN} — Samedi depuis Marseille, peu importe l'heure"),
    ("vendredi, n'importe quelle gare de Paris", _HIST_TRAIN, f"{_TRAIN} — vendredi, n'importe quelle gare de Paris"),
    ("Une autre date", _HIST_TRAIN, f"{_TRAIN} — Une autre date"),
    ("Saturday, whatever time", _HIST_EN, f"{_TRAIN_EN} — Saturday, whatever time"),
    ("next Tuesday from Marseille", _HIST_EN, f"{_TRAIN_EN} — next Tuesday from Marseille"),
    # « fais au mieux »: the request as it was (the card's sentence, or a reply that is only a skip phrase)
    ("Fais au mieux sans plus de précisions.", _HIST_FR, _DOC),
    ("peu importe, choisis pour moi", _HIST_FR, _DOC),
    ("whatever", _HIST_EN, _TRAIN_EN),
    ("Go ahead with your best guess.", _HIST_EN, _TRAIN_EN),
]  # fmt: skip
MERGE_NO = [  # not an answer: passed as it is, the router reads it as the new message it is
    ("non laisse tomber", _HIST_FR),
    ("non merci", _HIST_FR),
    ("laisse tomber", _HIST_FR),
    ("merci", _HIST_FR),
    ("ok merci", _HIST_FR),
    ("Bonjour", _HIST_FR),
    ("Quel temps fait-il à Lyon demain ?", _HIST_FR),
    ("c'est quoi la CSRD ?", _HIST_FR),
    ("fais plutôt une présentation sur la CSRD", _HIST_FR),
    ("trouve-moi plutôt un hôtel à Lyon", _HIST_TRAIN),
    ("explique-moi la directive NIS2", _HIST_FR),
    ("no thanks", _HIST_EN),
    ("never mind", _HIST_EN),
    ("thanks!", _HIST_EN),
    ("what's the weather in Lyon tomorrow?", _HIST_EN),
    ("write me a poem about the sea instead", _HIST_EN),
]


def merged_right(item) -> bool:
    """MERGE_YES: the reply is read with the request it answers, as expected."""
    text, hist, want = item
    return clarify.merge(hist, text, detect_lang(hist[0]["content"])) == want


def merged(item) -> bool:
    """MERGE_NO: True when a reply that is no answer is glued to the request anyway (wrong)."""
    text, hist = item
    return clarify.merge(hist, text, detect_lang(hist[0]["content"])) != text


class _Says:
    """A router endpoint that answers one fixed decision (the bench scripts the model; the harness is measured)."""

    router_structured = "structured_outputs"

    def __init__(self, obj: dict):
        self.text = json.dumps(obj, ensure_ascii=False)

    def generate(self, prompt, max_tokens, stop, **kw) -> dict:
        return {"text": self.text, "prompt_tokens": len(prompt) // 4, "completion_tokens": len(self.text) // 4}


def _decision(text: str, ask: dict, kind: str = "", history=None) -> R.Decision:
    lang = detect_lang(text)
    mods = [{"tool": "office", "args": {"kind": kind}}] if kind else []
    obj = {"modules": mods, "agent": "auto", "needs_web": False, "ask": ask}
    return R.decide(_Says(obj), _TOK, text, history=history, lang=lang, mode="hybrid",
                    structured="structured_outputs")  # fmt: skip


def _overask(q: str) -> dict:
    """The question an over-asking model would write on a clear request, in its language and on its likeliest gap."""
    en = detect_lang(q) == "en"
    travel = any(w in q.lower() for w in ("train", "vol ", "flight", "trajet", "voiture"))
    if en:
        return _ask("Could you tell me which one you mean?" if not travel else "For which day?",
                    ["The first one", "The second one", "Another one"], "date" if travel else "subject")
    return _ask("Pouvez-vous préciser lequel vous voulez ?" if not travel else "Pour quel jour ?",
                ["Le premier", "Le deuxième", "Un autre"], "date" if travel else "subject")


def kept(item) -> bool:
    """ASK_YES: the model's question reaches the person (checked, not an over-ask)."""
    text, ask, kind = item
    return _decision(text, ask, kind).ask is not None


def overasked(q: str) -> bool:
    """ASK_NO: True when the over-ask on a clear request is NOT dropped (a false question)."""
    return _decision(q, _overask(q), "document" if "document" in q or "report" in q else "").ask is not None


def asked_again(item) -> bool:
    """AFTER_ASK: True when a second question would be asked (wrong)."""
    text, hist = item
    lang = detect_lang(hist[0]["content"])
    return _decision(text, _overask(hist[0]["content"]), "", hist).ask is not None and lang in ("fr", "en")


if __name__ == "__main__":
    for name, rows, fn, want in (("ask_user", ASK_YES, kept, True), ("ask_user_no", ASK_NO, overasked, False),
                                 ("ask_user_after", AFTER_ASK, asked_again, False),
                                 ("ask_user_merge", MERGE_YES, merged_right, True),
                                 ("ask_user_merge_no", MERGE_NO, merged, False)):  # fmt: skip
        bad = [r for r in rows if fn(r) != want]
        for r in bad:
            print("  ERR", name, r if isinstance(r, str) else r[0])
        print(f"{name}: {len(rows) - len(bad)}/{len(rows)}")
