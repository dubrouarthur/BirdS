"""Grounding and citations of an ordinary exchange (scripts/trigger_bench.py, families « grounding_* »).

Audit of 02/12/2026 (« les échanges avec Bird doivent être parfaits »): the harness's checks must stand behind
what Bird says without ever eating a correct answer.

- ``canvas_claim``: a deck, a document or code is open in the panel. An ordinary question is answered (« la loi
  Climat a été modifiée en 2023 » is a fact, not a claim); only an edit turn whose answer claims a change that did
  not happen is replaced by « Je n'ai pas modifié … ».
- ``file_claim``: a how-to answer that names a file (« package.json est mis à jour par npm install ») is kept; Bird's
  own claim that it changed a file nothing wrote (« je l'ai intégré dans index.html ») is not.
- ``now``: with the router off, a question about the present (« qui est le Premier ministre en ce moment ? ») is
  searched before it is answered; a deliverable, a how-to or the user's own agenda is not.
- ``footer``: a reference list the model wrote itself (« [1] réponse de l'outil find_places », « Source : [1] ») is
  removed (the sources panel is the list); an answer that only speaks of sources keeps its words.

Each case is checked on the harness's own functions, no model.
"""

from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # this checkout's birds, not an installed one

DECK = {"doc": {"kind": "deck", "blocks": [{"id": "b1", "title": "Le vélo cargo"}]}}
CODE = {"doc": {"kind": "code"}}

# (answer, the user's words, the open artifact): an ordinary question answered while something is open
CANVAS_CLAIM_NO = [
    ("La loi Climat a été modifiée en 2023 : elle impose désormais un diagnostic énergétique.",
     "Qu'est-ce qui a changé dans la loi Climat ?", DECK),
    ("Ajoutez le sel. Une fois que c'est fait, couvrez et laissez mijoter 20 minutes.",
     "recette du bœuf bourguignon", DECK),
    ("Le PIB français est corrigé des variations saisonnières par l'Insee.", "c'est quoi le PIB corrigé ?", DECK),
    ("Le sel est ajouté en fin de cuisson pour garder le croquant.", "quand saler les haricots verts ?", DECK),
    ("Le règlement a été mis à jour en 2024 : les vols de drones sont limités à 120 m.",
     "règles pour faire voler un drone en France", DECK),
    ("Once that is done, preheat the oven to 180 °C.", "how do I bake a sourdough loaf?", DECK),
    ("Done right, a sprint review takes one hour.", "how long should a sprint review last?", DECK),
    ("Le traité de Lisbonne a été signé en 2007 et modifié par la suite.", "quand a été signé le traité de Lisbonne ?",
     DECK),
    ("Le tableau périodique a été complété au fil des découvertes.", "histoire du tableau périodique", DECK),
    ("Le code civil est modifié chaque année par plusieurs lois.", "le code civil change souvent ?", CODE),
    ("C'est fait par l'Insee chaque trimestre.", "qui calcule le taux de chômage ?", DECK),
    ("Voici la liste des pays de l'Union européenne : 27 États membres.", "liste des pays de l'UE", DECK),
]  # fmt: skip
# (answer, the user's words, the open artifact): an edit asked, the answer claims it, no version came out
CANVAS_CLAIM_YES = [
    ("Voici une version corrigée et complète.", "corrige le bug, il marche pas", CODE),
    ("J'ai ajouté une diapositive sur le budget.", "ajoute une diapo sur le budget", DECK),
    ("C'est fait ! La conclusion est plus courte.", "raccourcis la conclusion de la présentation", DECK),
    ("La présentation a été mise à jour avec les chiffres 2025.", "mets à jour les chiffres de la présentation", DECK),
    ("I've updated slide 2 with the new figures.", "update slide 2 with the 2025 figures", DECK),
    ("Je l'ai intégré dans le fichier index.html.", "ajoute un bouton reset", CODE),
]  # fmt: skip

# (answer, the user's request): a how-to answer that names a file, never rewritten
FILE_CLAIM_NO = [
    ("Le fichier package.json est mis à jour automatiquement par npm install quand vous ajoutez une dépendance.",
     "À quoi sert package.json ?"),
    ("In Django, settings.py is updated whenever you add an app to INSTALLED_APPS.", "How do Django apps get registered?"),
    ("Le fichier .gitignore est ajouté à la racine du dépôt.", "c'est quoi un .gitignore ?"),
    ("requirements.txt est modifié à la main ou avec pip freeze.", "comment marche requirements.txt"),
    ("tsconfig.json is modified by the compiler only if you run tsc --init.", "what does tsconfig.json do?"),
    ("Le fichier style.css est enregistré dans le dossier static.", "où mettre style.css dans Flask ?"),
]  # fmt: skip
# (answer, the user's request): Bird says it changed a file and nothing was written
FILE_CLAIM_YES = [
    ("Je l'ai intégré dans le fichier index.html existant.", "corrige index.html, le bouton ne marche pas"),
    ("I've updated style.css with the dark theme.", "update style.css with a dark theme"),
    ("J'ai ajouté la section dans rapport.docx.", "ajoute une section au rapport.docx"),
    ("style.css est maintenant à jour.", "change la couleur dans style.css"),
]  # fmt: skip

NOW_YES = [
    "Qui est le Premier ministre en ce moment ?",
    "qui a gagné le match PSG-OM hier ?",
    "who is the current CEO of Renault?",
    "qui est le PDG actuel de Renault",
    "le score du match de ce soir ?",
    "quelles nouvelles mesures du gouvernement cette semaine ?",
    "who won the election yesterday?",
    "quel est le taux du livret A actuellement ?",
    "quels sont les derniers résultats de la Ligue 1 ?",
    "what is the latest news on Artemis?",
]
NOW_NO = [
    "rédige un mail pour dire que je suis absent aujourd'hui",
    "comment calculer le score de Gleason ?",
    "quel est mon rendez-vous de ce soir ?",
    "fais une présentation sur les élections",
    "explique la photosynthèse",
    "qui a écrit Les Misérables ?",
    "quelle est la capitale de l'Australie ?",
    "how do polls work?",
    "écris un poème sur la pluie d'hier",
    "traduis « current account » en français",
]

OSM = [{"n": 1, "url": "https://www.openstreetmap.org/", "title": "OpenStreetMap"}]
# (answer): the end the model wrote is a reference list
FOOTER_YES = [
    "La gare la plus proche de Chantilly est Chantilly – Gouvieux, à 725 m.\n\n[1] réponse de l'outil find_places",
    "Le lien « Itinéraire » sur la carte donne l'accès. Source : [1].",
    "Pour l'accès, utilisez le lien « Itinéraire » de la carte.  \nSource : [1]",
    "Les horaires ne sont pas disponibles.\n\nSource : [1] OpenStreetMap",
    "Artemis II a emmené quatre astronautes.\n\n**Sources :**\n- https://www.nasa.gov/artemis-ii\n- https://esa.int/x",
    "Le taux est de 3 %.\n\nRéférences : [1], [2]",
]
# (answer): no reference list to remove
FOOTER_NO = [
    "Les sources de financement sont variées.\n\nSources de financement : subventions, prêts, mécénat.",
    "Citez toujours vos sources : un lecteur doit pouvoir vérifier.",
    "1. Ouvrez la carte.\n2. Cliquez sur « Itinéraire ».",
    "Le tableau `notes[1]` contient la deuxième note.",
    "Source : [1]",  # the whole answer: kept, nothing to say instead
]


def canvas_claim(case) -> bool:
    from birds.web.backends import claims_unmade_change

    answer, words, open_ = case
    return claims_unmade_change(answer, open_, SimpleNamespace(canvas=None, steps=[]), words=words)


def file_claim(case) -> bool:
    from birds.harness.agent import file_turn, unmade_claims

    answer, request = case
    return file_turn(request, False) and unmade_claims(answer, [], "en" if " the " in answer else "fr") != answer


def now(q: str) -> bool:
    from birds.harness import plan

    return plan.asks_now(q)


def footer(answer: str) -> bool:
    from birds.web import citations

    return citations.strip_footer(answer, OSM)[1] > 0
