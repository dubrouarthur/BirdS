"""The title read from the request when the model gave none (``convert.subject``): the fixed asks of the canvas
evaluations (scripts/progressive_eval.py, deck_eval.py, code_eval.py, canvas_docs_live.js) and the demo's. A
title is the request's subject, never its count of slides, its deliverable's name alone or its audience.

Measured 02/12/2026 (``scripts/bench_canvas_quality.py``): 17/44 before, 44/44 after."""

import pytest

from birds.canvas import convert

CASES = [
    # progressive_eval.py
    ("Fais une présentation sur l'évolution du chômage en France depuis 2015 pour des lycéens",
     "L'évolution du chômage en France depuis 2015"),
    ("Fais une présentation sur la mobilité douce en ville pour un conseil municipal", "La mobilité douce en ville"),
    ("Prépare un pitch deck pour une startup de livraison de repas à vélo",
     "Une startup de livraison de repas à vélo"),
    ("Crée une présentation sur l'histoire et l'avenir du train de nuit en Europe",
     "L'histoire et l'avenir du train de nuit en Europe"),
    ("Fais une présentation sur l'inflation en zone euro depuis 2019 pour un comité de direction",
     "L'inflation en zone euro depuis 2019"),
    ("Rédige un rapport sur la population des grandes villes françaises depuis 2010",
     "La population des grandes villes françaises depuis 2010"),
    ("Rédige une note de synthèse sur le vélo en ville pour un élu", "Le vélo en ville"),
    ("Rédige un document de cadrage pour un projet de jardin partagé dans un quartier",
     "Un projet de jardin partagé dans un quartier"),
    # deck_eval.py
    ("Prépare un pitch deck de 6 slides pour une startup de livraison de repas à vélo",
     "Une startup de livraison de repas à vélo"),
    ("Fais une présentation pour former les nouveaux arrivants à la cybersécurité au bureau",
     "Les nouveaux arrivants à la cybersécurité au bureau"),
    ("Fais des slides sur le bilan 2025 de notre club de sport : 320 adhérents (+12 %), budget 85 000 €",
     "Le bilan 2025 de notre club de sport"),
    ("Fais une présentation qui compare le télétravail et le travail au bureau pour le comité de direction",
     "Le télétravail et le travail au bureau"),
    # code_eval.py
    ("Crée une landing page pour une boulangerie de quartier", "Une boulangerie de quartier"),
    ("Fais une page produit pour une gourde isotherme : prix, choix de la couleur, quantité", "Une gourde isotherme"),
    ("Crée un tableau de bord des ventes mensuelles avec des cartes de chiffres clés et un graphique",
     "Ventes mensuelles"),
    ("Code un formulaire d'inscription avec validation des champs : nom, e-mail, mot de passe", "Formulaire d'inscription"),
    ("Fais un convertisseur de devises en HTML et JavaScript", "Convertisseur de devises"),
    ("Crée une application kanban : colonnes à faire, en cours, terminé ; ajouter et déplacer des cartes",
     "Application kanban"),
    ("Fais un quiz de 5 questions sur la géographie de la France avec un score", "La géographie de la France"),
    ("Crée un tableau de données des pays d'Europe avec tri par colonne et un filtre de recherche",
     "Pays d'Europe"),
    ("Fais une page de tarifs avec trois formules et un interrupteur mensuel / annuel", "Page de tarifs"),
    ("Crée un minisite pour parler des Lychaons", "Lychaons"),
    ("Code une calculatrice simple en HTML et JavaScript", "Calculatrice"),
    ("Fais une page portfolio pour une photographe, avec ses projets et un contact", "Une photographe"),
    ("Crée une page web pour un festival de jazz : programme, lieu, billetterie", "Un festival de jazz"),
    # canvas_docs_live.js
    ("Rédige un document Word : note de cadrage pour un projet de CRM, avec objectifs, périmètre, planning et risques",
     "Un projet de CRM"),
    ("Rédige le compte rendu de la réunion d'équipe de lundi", "La réunion d'équipe de lundi"),
    ("Rédige un rapport sur la sobriété numérique au bureau", "La sobriété numérique au bureau"),
    ("Prépare une proposition commerciale pour un service de nettoyage de bureaux destiné aux PME",
     "Un service de nettoyage de bureaux destiné aux PME"),
    ("Rédige une lettre en Word pour résilier mon abonnement à la salle de sport",
     "Mon abonnement à la salle de sport"),
    # canvas_eval.py and the demo
    ("Fais une présentation de 5 diapositives sur le télétravail dans une PME", "Le télétravail dans une PME"),
    ("Rédige une note de synthèse sur la sobriété numérique au bureau", "La sobriété numérique au bureau"),
    ("Fais une présentation de 6 diapositives sur le vélo en ville", "Le vélo en ville"),
    ("Rédige un document Word : note de cadrage pour le projet CRM de l'équipe commerciale",
     "Le projet CRM de l'équipe commerciale"),
    ("Fais un deck de 10 diapos pour présenter notre startup", "Notre startup"),
    ("Make a 5-slide deck about remote work", "Remote work"),
    ("Write a two-page report on urban heat islands", "Urban heat islands"),
    ("Rédige un rapport de 3 pages sur les énergies renouvelables en Bretagne",
     "Les énergies renouvelables en Bretagne"),
    ("fais une présentation sur le télétravail en 2026", "Le télétravail en 2026"),
    ("Peux-tu me faire une présentation sur les abeilles ?", "Les abeilles"),
    ("Crée un site web pour mon restaurant italien", "Mon restaurant italien"),
    ("Make a presentation about the history of jazz for students", "The history of jazz"),
    ("Écris un guide sur le compostage en appartement", "Le compostage en appartement"),
    ("Rédige une procédure d'accueil d'un nouvel arrivant dans l'entreprise, étape par étape",
     "Accueil d'un nouvel arrivant dans l'entreprise"),
]  # fmt: skip

# English asks (and their French twins) whose subject is one word after « about » / « on » / « sur »: the
# deliverable's name used to be glued back on (« Report cycling », « Deck cycling »). Revue 03/12/2026:
# 13/36 before, 36/36 after (docs/measures/canvas-review-pass2-2026-12-03.md).
EN_CASES = [
    ("Write a 3-page report on cycling", "Cycling"),
    ("Can you write a report about cycling?", "Cycling"),
    ("Could you draft a report about cycling", "Cycling"),
    ("Write a document on cycling", "Cycling"),
    ("Write a report in Word about cycling", "Cycling"),
    ("Make a deck on cycling", "Cycling"),
    ("Make slides about cycling", "Cycling"),
    ("A report on cycling", "Cycling"),
    ("Make a presentation on climate", "Climate"),
    ("Write me a report on cycling", "Cycling"),
    ("Make me a 5-slide deck about cycling", "Cycling"),
    ("Write up a report on cycling", "Cycling"),
    ("Put together a report on cycling", "Cycling"),
    ("Give me a report on cycling", "Cycling"),
    ("I need a report on cycling in Lyon", "Cycling in Lyon"),
    ("Write a Word report about cycling", "Cycling"),
    ("Write a brief report about cycling in Lyon", "Cycling in Lyon"),
    ("Write a detailed report about cycling", "Cycling"),
    ("Write a new report about cycling", "Cycling"),
    ("Write a full report on cycling in Lyon", "Cycling in Lyon"),
    ("Prepare a summary report on cycling in Lyon", "Cycling in Lyon"),
    ("Write a short report on cycling in Paris", "Cycling in Paris"),
    ("Write a report for the board about cycling", "Cycling"),
    ("Write a report about cycling in the city", "Cycling in the city"),
    ("Write a report on cycling in Lyon", "Cycling in Lyon"),
    ("Please write a report on cycling in Lyon", "Cycling in Lyon"),
    ("Create a report about urban cycling", "Urban cycling"),
    ("Make a presentation about Lyon", "Lyon"),
    ("Rédige un rapport sur cyclisme", "Cyclisme"),
    ("Fais une présentation sur le vélo", "Le vélo"),
    ("Fais-moi une présentation sur le climat", "Le climat"),
    ("Rédige un document de 3 pages sur le compostage", "Le compostage"),
    # the deliverable is the subject: unchanged
    ("Crée une application kanban", "Application kanban"),
    ("Code une calculatrice simple en HTML et JavaScript", "Calculatrice"),
    ("Build a calculator", "Calculator"),
    ("Write a cycling report", "Cycling report"),
]  # fmt: skip


@pytest.mark.parametrize("ask,want", CASES, ids=[c[0][:40] for c in CASES])
def test_the_title_is_the_requests_subject(ask, want):
    assert convert.subject(ask) == want


@pytest.mark.parametrize("ask,want", EN_CASES, ids=[c[0][:40] for c in EN_CASES])
def test_a_one_word_subject_is_never_glued_to_the_deliverable(ask, want):
    assert convert.subject(ask) == want


@pytest.mark.parametrize("words,want", [
    ("Write a word game", "Word game"),  # « word » is a Word document only before a document's name
    ("Give me a quick guide to Python", "Python"),
    ("Je voudrais une présentation complète sur Rome", "Rome"),
    ("Write a report on AI", "AI"),
    ("Fais un document Word sur l'IA", "L'IA"),
])  # fmt: skip
def test_counter_review_titles(words, want):
    assert convert.subject(words) == want
