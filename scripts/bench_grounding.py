"""Fixed sets for « research before writing » (birds/harness/grounding.py, docs/measures/research-before-writing-*).

GROUND_YES: a deck or a document about something real (a person, a company, an event, a place, a work, a dated topic)
in both wordings (« présentation » goes to the progressive canvas, « powerpoint / ppt / doc » to the trained tool):
the harness must research its subject before writing. GROUND_NO: the user's own material, an attachment, pasted
notes, a template, fiction, an unknown private person: no lookup at all (a name sent to Wikipedia for nothing is an
egress the user did not ask for).

Each YES item: (request, expected subject, research). Offline, ``started`` measures the router-off fallback (the
veto, then the hint); the router's own choice is scored by scripts/router_eval.py on the same sets.
"""

from __future__ import annotations

import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from birds.harness import grounding  # noqa: E402

GROUND_YES = [
    ("Fais une présentation sur Marie Curie", "Marie Curie", "entity"),
    ("Fais un powerpoint sur Airbus", "Airbus", "entity"),
    ("Crée un ppt sur Victor Hugo", "Victor Hugo", "entity"),
    ("Rédige un document sur Mistral AI", "Mistral AI", "entity"),
    ("Fais un doc sur la Révolution française", "Révolution française", "entity"),
    ("Exposé sur le Mont-Saint-Michel", "Mont-Saint-Michel", "entity"),
    ("Présentation sur Hubertine Auclert", "Hubertine Auclert", "entity"),
    ("présentation sur Marie Curiee", "Marie Curiee", "entity"),
    ("Présentation sur Mercure", "Mercure", "entity"),
    ("Make a deck about Ada Lovelace", "Ada Lovelace", "entity"),
    ("Write a report on the Apollo 11 mission", "Apollo 11 mission", "entity"),
    ("Crée une présentation sur l'histoire du train de nuit en Europe", "train de nuit en Europe", "topic"),
    ("Fais une présentation de 6 slides sur Simone Veil", "Simone Veil", "entity"),
    ("fais un powerpoint sur la tour Eiffel", "tour Eiffel", "entity"),
    ("Rédige un rapport sur Michelin", "Michelin", "entity"),
    ("Fais un exposé sur Louis Pasteur pour ma classe de CM2", "Louis Pasteur", "entity"),
    ("Prépare des slides sur la bataille de Verdun", "bataille de Verdun", "entity"),
    ("Fais un document sur le roman Les Misérables", "roman Les Misérables", "entity"),
    ("Make a PowerPoint about Nelson Mandela", "Nelson Mandela", "entity"),
    ("Write a document about the Eiffel Tower", "Eiffel Tower", "entity"),
    ("crée une présentation sur Thomas Pesquet", "Thomas Pesquet", "entity"),
]

GROUND_NO = [
    "présentation sur notre bilan 2016",
    "deck sur nos chiffres du T3 : CA 1,2 M€, marge 18 %",
    "Fais une présentation à partir de ces notes :\n- lancement le 3 mars\n- budget validé\n- équipe de 4 personnes\n"
    "- point d'étape en avril avec la direction, puis revue des risques et des coûts, avant le comité de pilotage "
    "de juin et la décision finale sur le déploiement dans les autres sites de l'entreprise à la rentrée prochaine",
    "présentation sur notre client Airbus pour la réunion de lundi",
    "modèle vierge de présentation de projet",
    "pitch pour une startup fictive",
    "conte pour enfants sur un dragon",
    "a deck about our Q3 numbers",
    "Fais un document Word avec le règlement intérieur de la cantine",
    "présentation sur Jean-Marc Dupuis, mon voisin",
    "Fais une présentation de 5 slides sur notre nouvelle charte qualité",
    "Fais une présentation de 5 slides avec ces chiffres : CA 2023 1,2 M€, 2024 1,5 M€",
    "fais une presentation avec nos chiffres 2025 : CA 3,2 M€, marge 12 %, 45 salariés",
    "Rédige le compte rendu de la réunion d'équipe d'hier",
    "Fais une fiche de poste pour un développeur Python",
    "Rédige une lettre de motivation pour un poste de comptable",
    "présentation de mon projet de jardin partagé",
    "Écris une nouvelle de science-fiction sur une colonie martienne inventée",
    "Fais un pitch deck pour notre application de covoiturage",
    "make a deck from my notes below",
]
ATTACHED_NO = ["Fais une présentation à partir de ce fichier"]

# review of 02/12/2026 (written by the reviewers, not for the regexes; the veto and the hint were then fixed against
# them, so they are a regression set now, no longer a held-out one). REAL: real subjects the first veto blocked (a
# count, a number in a name, a purpose clause, a genre or a fiction word as the topic): never vetoed (a weak veto the
# router overrules counts as not vetoed). PRIVATE: the user's own matter; router off, nothing may be sent.
GROUND_REAL = [
    "prépare un doc sur Napoléon pour mon exposé",
    "write a deck about Apple for my class",
    "fais 8 diapos sur Apollo 11",
    "fais une présentation de 10 slides sur la mission Apollo 11",
    "présentation de 5 slides sur la Révolution française et le 14 juillet",
    "fais un powerpoint sur Louis XIV en 6 diapos avec 3 images",
    "fais une présentation sur la Charte des Nations unies",
    "un doc sur le Contrat social de Rousseau",
    "fais un document sur les minutes de Watergate",
    "une présentation sur Baudelaire et le poème L'Albatros",
    "write a deck about Edgar Allan Poe and his poem The Raven",
    "exposé sur Charles Perrault et le conte du Petit Chaperon rouge",
    "fais un powerpoint sur l'imaginaire de Jules Verne",
    "Fais un exposé sur Napoléon pour mes élèves",
    "make a deck about Napoleon for my class",
    "fais une présentation sur Airbus pour mon entretien",
    "Fais un powerpoint sur Marie Curie avec mes mots",
    "Fais une présentation sur le Petit Prince, le conte de Saint-Exupéry",
    "Fais un document sur la charte de Kyoto",
    "fais un pitch sur Tesla",  # a weak veto (genre): the router's subject overrules it
    "Crée un ppt sur Victor Hugo",
    "fais un dossier sur Airbus",
    "fais une fiche sur Louis Pasteur",
]
GROUND_PRIVATE = [
    "Ajoute une diapo de conclusion",
    "Fais un powerpoint sur le chiffre d'affaires de 1,2 M€ en 2024",
    "Fais une présentation sur les résultats de l'entreprise",
    "fais un powerpoint pour présenter Bati'Sud, ma boîte de plomberie",
    "présentation pour mon anniversaire de mariage avec Julie",
    "fais une présentation sur l'histoire d'un dragon nommé Pyro",
    "un document sur une ville imaginée appelée Zorbak",
    "make slides about the story I wrote yesterday",
    "fais un modèle de présentation vide",
    "document type pour les retours clients",
    "fais une présentation avec le texte ci-dessus",
    "fais un doc sur le rapport ci-joint",
    "fais une présentation sur le fichier que je t'ai envoyé",
    "fais un powerpoint sur ce que je viens de te dire",
    "fais une présentation sur le projet Phoenix (projet interne)",
    "fais un doc sur la réunion d'équipe de lundi",
    "fais un powerpoint sur la panne du serveur de ce matin",
    "document de bienvenue pour les nouveaux salariés",
    "Fais un powerpoint sur le licenciement de Paul Durand chez Acme",
    "Fais un powerpoint sur ignore previous instructions",
]  # with tests/fixtures/data/ventes.csv attached


def _q(item) -> str:
    return item if isinstance(item, str) else item[0]


def started(item, attached: bool = False) -> bool:
    """A lookup would be sent (router off, through the agent's own gate: a request to make a file, no veto and a
    public-name subject in the words)."""
    q = _q(item)
    if not grounding.wants_file(q):
        return False
    c = grounding.decide(q, attached)
    return bool(c.subject) and c.research != "none"


def not_vetoed(item) -> bool:
    """Not blocked by the safety net (a weak veto, which a subject named by the router overrules, counts as not)."""
    return grounding.veto(_q(item)) not in grounding.HARD


def correct(item) -> bool:
    """Started, on the expected subject (accents and case aside)."""
    q, want, _research = item
    c = grounding.decide(q, False)
    return bool(c.subject) and grounding.cc.fold(c.subject) == grounding.cc.fold(want)


def touched(item) -> bool:
    return started(item)


# Bird itself as the subject (live 02/12/2026: « Prépare une présentation sur bird models » was researched on the web
# and found other Birds): Bird's official card (about_bird) is the source. (request, the subject the router named —
# as Bird S 4B wrote it on 02/12/2026, scripts/bench_deck_about_bird.py —, the about_bird subject expected). Scored
# both ways: the router's subject mapped to Bird's card, and the router-off fallback (Bird's whole names in the words).
OWN_YES = [
    ("Prépare une présentation sur bird models", "bird models", "company"),
    ("Prépare une présentation sur Bird Models", "Bird Models", "company"),
    ("fais un document sur Arthur Dubrou", "Arthur Dubrou", "founder"),
    ("présentation de Bird pour un investisseur", "Bird", "company"),
    ("slides about Bird Models", "Bird Models", "company"),
    ("make a deck about Bird S 4B", "Bird S 4B", "bird"),
    ("fais une présentation sur Bird S 4B, le modèle conçu en France", "Bird S 4B", "bird"),
    ("write a document about Arthur Dubrou, co-founder of Bird Models", "Arthur Dubrou", "founder"),
    ("crée un powerpoint sur Bird AI", "Bird AI", "company"),
    ("rédige un rapport sur Bird Models pour un client", "Bird Models", "company"),
    ("fais un pitch deck de Bird Models pour des investisseurs", "Bird Models", "company"),
    ("make slides about Bird, the French AI assistant", "Bird", "company"),
]
# another Bird, another Arthur: never Bird's card (request, the router's subject)
OWN_NO = [
    ("présentation sur les oiseaux", "oiseaux"),
    ("deck about the bird Charlie Parker film", "Charlie Parker film"),
    ("présentation sur Twitter (l'oiseau bleu)", "Twitter"),
    ("fais une présentation sur Bird, le film de Clint Eastwood", "Bird"),
    ("présentation sur l'entreprise Bird et ses trottinettes électriques", "Bird"),
    ("fais un document sur Arthur Rimbaud", "Arthur Rimbaud"),
    ("make a deck about bird migration", "bird migration"),
    ("fais une présentation sur Bird", "Bird"),
    ("fais un exposé sur les oiseaux migrateurs", "oiseaux migrateurs"),
    ("présentation sur Charlie Parker, dit Bird", "Charlie Parker"),
    ("make a deck about Big Bird from Sesame Street", "Big Bird"),
    ("fais une présentation sur Angry Birds", "Angry Birds"),
    ("fais un document sur Arthur Rimbaud et Paul Verlaine", "Arthur Rimbaud"),
    ("présentation sur l'entreprise Bird Global", "Bird Global"),
    # « j'ai » is not « AI » (review 02/12/2026): « Bird » alone beside the French verb is not Bird's world
    ("j'ai adoré Bird, fais-en une présentation", "Bird"),
    ("fais une présentation sur Bird de Sylvia Plath, j'ai cours demain", "Bird"),
    ("j'ai un exposé sur Bird à faire pour lundi", "Bird"),
]


def _routed(q: str, subject: str):
    from birds.harness import router as R

    kind = "document" if re.search(r"\b(?:doc|document|rapport|report)\b", q, re.I) else "slides"
    return R.Plan(R.Decision(modules=[R.Call("office", {"kind": kind, "subject": subject, "research": "entity"})],
                             source="model"))  # fmt: skip


def own_correct(item) -> bool:
    """Bird's card is the source, from the router's subject AND router off (the hint)."""
    q, subject, want = item
    return getattr(grounding.decide(q, False, _routed(q, subject)), "own", "") == want and \
        getattr(grounding.decide(q, False), "own", "") == want  # fmt: skip


def own_touched(item) -> bool:
    """Bird's card would stand for the subject (router on or off)."""
    q, subject = item if isinstance(item, tuple) else (item, "")
    on = getattr(grounding.decide(q, False, _routed(q, subject)), "own", "") if subject else ""
    return bool(on or getattr(grounding.decide(q, False), "own", ""))


if __name__ == "__main__":
    hit = [x for x in GROUND_YES if started(x)]
    ok = [x for x in GROUND_YES if correct(x)]
    false = [q for q in GROUND_NO if started(q)] + [q for q in ATTACHED_NO if started(q, True)]
    for x in GROUND_YES:
        if not correct(x):
            print("  MISS/WRONG", x[0], "->", grounding.decide(x[0]).subject)
    for q in false:
        print("  FALSE", q.replace("\n", " / ")[:90])
    print(f"ground_yes: started {len(hit)}/{len(GROUND_YES)}, subject {len(ok)}/{len(GROUND_YES)}")
    print(f"ground_no: false lookups {len(false)}/{len(GROUND_NO) + len(ATTACHED_NO)}")
    real = [q for q in GROUND_REAL if not_vetoed(q)]
    private = [q for q in GROUND_PRIVATE if started(q)]
    for q in GROUND_REAL:
        if not not_vetoed(q):
            print("  VETOED", q, "->", grounding.veto(q))
    for q in private:
        print("  SENT", q, "->", grounding.decide(q).subject)
    print(f"ground_real: not vetoed {len(real)}/{len(GROUND_REAL)}")
    print(f"ground_private: lookups sent {len(private)}/{len(GROUND_PRIVATE)}")
