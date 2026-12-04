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
    # web search pass 2 (02/12): English and other French headers, a whole « (Source : [n]) » line
    "Inflation was 1.4% in November 2026.\n\nSources used:\n[1] Insee",
    "Inflation was 1.4% in November 2026.\n\nSources consulted:\n- [1] Insee",
    "L'inflation est de 1,4 %.\n\n**Sources consultées :**\n- [1] Insee",
    "L'inflation est de 1,4 %.\n\nBibliographie :\n[1] Insee",
    "Inflation was 1.4% in November 2026.\n\nFurther reading:\n[1] Insee",
    "L'inflation est de 1,4 %.\n\n(Source : [1])",
    # a reference list the model numbered itself (live 04/12/2026: « 1. 1 Puremédias … [2] » once renumbered)
    "Les audiences sont bonnes [1].\n\n**Sources :**\n1. [1] Puremédias – audiences du prime\n2. [2] Écran total",
    "Les audiences sont bonnes [1].\n\nSources :\n1. Puremédias (ozap) – audiences du prime [1]\n2. Écran total [2]",
    "Audiences were strong [1].\n\nSources:\n1) Puremédias [1]\n2) Télé-Loisirs [2]",
]
# (answer): no reference list to remove
FOOTER_NO = [
    "Les sources de financement sont variées.\n\nSources de financement : subventions, prêts, mécénat.",
    "Citez toujours vos sources : un lecteur doit pouvoir vérifier.",
    "1. Ouvrez la carte.\n2. Cliquez sur « Itinéraire ».",
    "Le tableau `notes[1]` contient la deuxième note.",
    "Source : [1]",  # the whole answer: kept, nothing to say instead
    "Pour en savoir plus, consultez le site de l'Insee.",
    "Further reading is not needed for this exercise.",
    # numbered items with marks but no « Sources : » heading: the answer's own list, kept
    "Les trois temps forts :\n1. Le lancement à 5,1 millions [1]\n2. La demi-finale à 4,2 millions [2]",
    # the answer itself under a « Sources » heading (of energy, of vitamin D): items that name no source (review
    # 04/12/2026)
    "Le mix électrique repose sur plusieurs filières.\n\n## Sources\n1. Le nucléaire a produit 65 % en 2025 [1]\n"
    "2. L'hydraulique 12 % [2]\n3. L'éolien 9 % [3]",
    "La vitamine D vient surtout du soleil [1].\n\n**Sources :**\n1. Les poissons gras comme le saumon [1]\n"
    "2. Le jaune d'œuf [2]",
    "Audiences were strong [1].\n\nSources:\n1) Prime one drew 3.5 million [1]\n2) The final 4 million [2]",
]
# the sources of the search behind the audience answers: a reference entry names the source its mark points to
MEDIA = [{"n": 1, "url": "https://www.ozap.com/a", "title": "Puremédias"},
         {"n": 2, "url": "https://www.ecran-total.fr/b", "title": "Écran total"},
         {"n": 3, "url": "https://www.programme-tv.net/c", "title": "Télé-Loisirs"}]  # fmt: skip

# ---------------------------------------------------------------- web search pass 2 (02/12/2026)
# (user's words, the model's query, the window the hint must give): the safety net of web_search's ``recency``,
# read on the query and on the clause of the message about the search's subject
RECENCY_YES = [
    ("Quel est le prix du gazole aujourd\u2019hui ?", "prix du gazole", "day"),
    ("prix du gazole aujourd'hui", "prix du gazole", "day"),
    ("les derniers résultats de la ligue 1", "résultats ligue 1", "week"),
    ("score du dernier match du PSG", "score PSG", "week"),
    ("résultats du match d\u2019hier soir", "résultats match", "day"),
    ("yesterday election results", "election results", "day"),
    ("qui a gagné hier", "qui a gagné", "day"),
    ("what's the latest on the Artemis mission", "Artemis mission", "week"),
    ("quelles sont les dernières nouvelles sur la grève SNCF", "grève SNCF", "week"),
    ("la météo de cette semaine à Lille", "météo Lille", "week"),
]
# (user's words, the model's query): no time filter
RECENCY_NO = [
    ("Aujourd'hui j'ai un exposé, cherche les causes de la Révolution française", "causes de la Révolution française"),
    ("Actuellement je révise : qui était Napoléon ?", "Napoléon"),
    ("un resto ouvert ce soir à Lyon", "restaurant ouvert Lyon"),
    ("qui était le dernier roi de France", "dernier roi de France"),
    ("Today I want to learn how photosynthesis works", "how photosynthesis works"),
    ("hauteur de la tour Eiffel", "hauteur tour Eiffel"),
    ("Ce matin j'ai lu un article, explique-moi la loi de Moore", "loi de Moore"),
]

P_INSEE = ("URL: https://insee.test/ipc\nTitle: Indice des prix novembre 2026\nDate: 2026-11-28\n\nEn novembre 2026, "
           "les prix à la consommation augmentent de 1,4 % sur un an selon l'estimation provisoire de l'Insee, après "
           "1,2 % en octobre.")  # fmt: skip
P_EUROSTAT = ("URL: https://eurostat.test/hicp\nTitle: Euro area annual inflation\nDate: 2026-12-01\n\nL'inflation "
              "annuelle harmonisée de la France est estimée à 1,7 % en novembre 2026 par Eurostat, selon l'estimation "
              "rapide publiée.")  # fmt: skip
CITE_SOURCES = [{"n": 1, "url": "https://insee.test/ipc", "title": "Insee"},
                {"n": 2, "url": "https://eurostat.test/hicp", "title": "Eurostat"}]  # fmt: skip
# (answer): every mark is backed by its page, clause by clause; none may be dropped
CITES_YES = [
    "En novembre 2026, l'inflation est de 1,4 % sur un an selon l'Insee [1], mais de 1,7 % selon Eurostat [2].",
    "Les sources divergent : l'Insee annonce 1,4 % sur un an en novembre 2026 et Eurostat 1,7 % [1][2].",
    "In November 2026 inflation was 1.4% according to Insee [1] and 1.7% according to Eurostat [2].",
    "Les sources divergent : l'Insee annonce 1,4 % sur un an en novembre 2026 et Eurostat 1,7 % [1, 2].",
    "Les sources divergent : l'Insee annonce 1,4 % sur un an en novembre 2026 et Eurostat 1,7 % [1-2].",
    "Les prix à la consommation augmentent de 1,4 % sur un an selon l'estimation provisoire de l'Insee [^1].",
    "L'inflation harmonisée de la France est estimée à 1,7 % en novembre 2026 par Eurostat [2].",
]
# (answer): a mark its page does not back (a wrong year, a figure on no page): it must not survive as written
CITES_NO = [
    "En novembre 2024, l'inflation est de 1,4 % sur un an selon l'estimation provisoire de l'Insee [1].",
    "L'inflation est de 1,4 % selon l'Insee [1], mais de 3,9 % selon Eurostat [2].",
    "Les prix augmentent de 2,8 % sur un an selon l'estimation provisoire de l'Insee [1][2].",
    "Les prix à la consommation augmentent de 1,4 % sur un an selon l'estimation provisoire de l'Insee [1, 2].",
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


def footer_sources(answer: str) -> list[dict]:
    """The run's sources: the audience answers come from a web search, the rest from a map."""
    return MEDIA if "udiences" in answer else OSM


def footer(answer: str) -> bool:
    from birds.web import citations

    return citations.strip_footer(answer, footer_sources(answer))[1] > 0


def recency_ok(case) -> bool:
    from birds.harness.tools.web import recency_of

    words, query, expected = case
    return recency_of({"query": query}, SimpleNamespace(request=words, empty_searches=0)) == expected


def recency_touched(case) -> bool:
    from birds.harness.tools.web import recency_of

    words, query = case[:2]
    return recency_of({"query": query}, SimpleNamespace(request=words, empty_searches=0)) is not None


def cites_kept(answer: str) -> bool:
    """Every mark of the answer survives the check, unchanged (the answer comes back as written, grouped or
    footnote marks split into plain ones)."""
    from birds.web import citations

    texts = citations.source_texts([{"role": "tool", "content": p} for p in (P_INSEE, P_EUROSTAT)], [], CITE_SOURCES)
    out, _, stats = citations.reconcile(answer, CITE_SOURCES, texts, [])
    return stats["dropped"] == 0 and stats["moved"] == 0 and out == citations.split_groups(answer)
