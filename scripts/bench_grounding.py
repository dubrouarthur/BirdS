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
ATTACHED_NO = ["Fais une présentation à partir de ce fichier"]  # with tests/fixtures/data/ventes.csv attached


def _q(item) -> str:
    return item if isinstance(item, str) else item[0]


def started(item, attached: bool = False) -> bool:
    """A lookup would be sent (router off: no veto and a subject in the words)."""
    q = _q(item)
    c = grounding.decide(q, attached)
    return bool(c.subject) and c.research != "none"


def correct(item) -> bool:
    """Started, on the expected subject (accents and case aside)."""
    q, want, _research = item
    c = grounding.decide(q, False)
    return bool(c.subject) and grounding.cc.fold(c.subject) == grounding.cc.fold(want)


def touched(item) -> bool:
    return started(item)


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
