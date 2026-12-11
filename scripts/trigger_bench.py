"""Trigger bench: does Bird offer or start the right rich content for realistic phrasings?

Run: .venv/bin/python -I scripts/trigger_bench.py  (no network, no model). Prints misses and a score per family.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from datetime import datetime  # noqa: E402
from zoneinfo import ZoneInfo  # noqa: E402

from birds.canvas import intents as canvas_intents  # noqa: E402
from birds.harness import clock, crew, followup, intents, persist, when  # noqa: E402
from birds.harness.agent import (  # noqa: E402
    _previous_answer,
    chart_ask,
    chart_call,
    detect_lang,
    figures_in,
    retyped_chart,
    route,
)
from birds.web.widgets import event_widget  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent))
import bench_about  # noqa: E402  (Bird's own facts: who made Bird, Bird AI, Arthur Dubrou, press contact)
import bench_air  # noqa: E402  (air quality and pollens at a place: Open-Meteo, CAMS)
import bench_brief  # noqa: E402  (the morning brief: the day's card, never a brief to write)
import bench_canvas_edit_pass  # noqa: E402  (✦ on a block, moves, typed undo, layout words: review 02/12/2026)
import bench_canvas_followups  # noqa: E402  (follow-ups on an open page, document or deck; 8-turn replay)
import bench_canvas_leftovers  # noqa: E402  (moves of another object, picture treatments and copies, no-op moves)
import bench_canvas_whole  # noqa: E402  (a request about the whole deck or document: pictures, theme)
import bench_charts  # noqa: E402  (chart type from the data, edits of the chart shown, charts written as text)
import bench_clarify  # noqa: E402  (Bird's clarifying question: kept when it is needed, dropped when it over-asks)
import bench_code_pictures  # noqa: E402  (pictures of an open code page: searched, never invented)
import bench_compile  # noqa: E402  (« fais pour tous les episodes »: a table compiled from public sources, 04/12/2026)
import bench_connectors  # noqa: E402  (the chat's MCP connectors: add, remove, list; 10/12/2026)
import bench_console  # noqa: E402  (the console of Bird's remote computer: the words that offer run_command)
import bench_correction  # noqa: E402  (« pas du tout, c'est … », « non »: re-research, never a replay; 04/12/2026)
import bench_deck_charts  # noqa: E402  (charts in decks and documents: true, sensible, sourced, in every format)
import bench_demarches  # noqa: E402  (« Vos droits et démarches »: the Service-Public fiche of a procedure)
import bench_diagram  # noqa: E402  (Bird's diagrams: flowcharts, org charts, sequence, Gantt, mind maps; 10/12/2026)
import bench_doc_followups  # noqa: E402  (a chart, a table or a named section on an open document or deck)
import bench_dpe  # noqa: E402  (energy labels of a French commune or postcode: ADEME's diagnostics, aggregated)
import bench_draw  # noqa: E402  (Bird's drawings: illustrations, scenes, logo sketches; edits of the drawing shown)
import bench_energy  # noqa: E402  (the electricity mix now and the greener slot: RTE éCO2mix)
import bench_entity_define  # noqa: E402  (« c'est quoi un Maine Coon ? »: the encyclopedia card, first turn)
import bench_exchange_grounding  # noqa: E402  (checks that never eat a correct answer; citations footer)
import bench_finance  # noqa: E402  (markets: shares, indices, crypto, currency pairs)
import bench_fuel  # noqa: E402  (fuel prices at the stations near a French place: the official instant feed)
import bench_giveup  # noqa: E402  (answers that give up: the retry ladder of birds/harness/persist.py)
import bench_grounding  # noqa: E402  (research before writing: a deck or a document about something real)
import bench_identifier  # noqa: E402  (IBAN, SIREN / SIRET, VAT numbers to verify)
import bench_knowledge  # noqa: E402  (the person's knowledge bases: « # » base searched, never small talk; 10/12/2026)
import bench_ledger  # noqa: E402  (« Mes comptes en 2 minutes »: the user's FEC, the SIG, cash, tiers, balance)
import bench_maps  # noqa: E402  (maps: 200 realistic asks + 60 office prompts, 30 + 15 held out)
import bench_medicine  # noqa: E402  (official reference card of a named medicine: BDPM; never advice)
import bench_opendata  # noqa: E402  (open data: holidays, entity cards, statistics, tenders, papers, communes)
import bench_person  # noqa: E402  (person lookups: never another name's card, privacy, follow-ups; 02/12/2026)
import bench_plot  # noqa: E402  (the scientific grapher: functions, parametric and polar curves)
import bench_python_verify  # noqa: E402  (a Python program to fix or test: run it, fix it, run it again)
import bench_qr  # noqa: E402  (QR codes made by Bird: link, text, Wi-Fi, contact card, SEPA payment; 10/12/2026)
import bench_recall  # noqa: E402  (the personal recall: past exchanges, deliverables, notes)
import bench_recipes  # noqa: E402  (recipes: the schema.org/Recipe of a web page as a card; never « recette fiscale »)
import bench_risks  # noqa: E402  (known natural and technological risks of a French place: Géorisques)
import bench_route  # noqa: E402  (road routes: travel time and distance, IGN Géoplateforme)
import bench_schools  # noqa: E402  (schools of a French commune: the Ministry's directory)
import bench_slide_numbers  # noqa: E402  (numbered edits: the cover is slide 1, as shown)
import bench_spelling  # noqa: E402  (near typos of a name, citation tokens; owner report 04/12/2026)
import bench_water  # noqa: E402  (tap water of a French commune: the health agencies' checks)
import bench_workbook  # noqa: E402  (the user's own workbook: edits, audits, formulas explained; docs/SPREADSHEET.md)

CHART_YES = [
    "fais un graphique des ventes : janvier 120, février 135, mars 160",
    "montre-moi l'évolution du chômage en France depuis 2015",
    "la population de Paris évolue comment depuis 2012 ?",
    "trace la courbe du CA 2021 120k 2022 150k 2023 180k",
    "visualise ces chiffres : Nord 30 %, Sud 45 %, Est 25 %",
    "compare en barres les budgets 2024 et 2025",
    "un camembert de la répartition des dépenses",
    "peux-tu représenter graphiquement ces données",
    "histogramme des notes de satisfaction",
    "show me a chart of revenue by quarter",
    "plot the inflation in France over the last 10 years",
    "quelle est la tendance des prix de l'immobilier à Lyon ?",
    "fais un diagramme de la part de marché des 3 concurrents",
    "graphe des visites mensuelles du site",
    "dessine-moi une courbe de croissance",
    "mets ça sous forme de graphique",
    "en image s'il te plaît, sous forme de barres",
    "compare l'évolution du PIB de la France et de l'Allemagne depuis 2000",
]
CHART_NO = [
    "rédige un mail à Paul pour la réunion de lundi",
    "quelle est la charte graphique de notre marque ?",
    "explique-moi la courbe en J",
    "résume ce document en 5 points",
    "traduis ce texte en anglais",
    "écris une fonction Python qui trie une liste",
]
MAP_YES = [
    "où est la tour Eiffel ?",
    "ou es la boutique du pilote a toussus",
    "où se situent les parkings de aix",
    "restaurants près de la gare de Lyon",
    "trouve-moi une pharmacie à Nantes",
    "adresse de la mairie de Bordeaux",
    "c'est où le siège d'Airbus ?",
    "montre-moi sur une carte les agences de Lyon, Marseille et Lille",
    "itinéraire pour aller à la gare Montparnasse",
    "quels hôtels y a-t-il autour de l'aéroport de Nice ?",
    "where is the Louvre?",
    "coffee shops near Times Square",
    "localise le stade de France",
    "je cherche un garage à Versailles",
    "y a-t-il un parking près de la place Bellecour ?",
]
MAP_NO = [
    "où en est le projet ?",
    "où est le contrat de Paul Martin ?",
    "quelle est l'adresse mail du support ?",
    "fais une carte mentale de mes idées",
    "un plan d'action pour le trimestre",
    "ma carte graphique chauffe, que faire ?",
    "où est passé mon fichier ?",
]
WEATHER_YES = [  # (phrase, the place the harness must pre-call get_weather with)
    # a person addressed before the place (« à Julie qui … ») is never the place
    ("Réponds à Julie qui me demande s'il fera beau à Nice ce week-end", "Nice"),
    ("Dis à Paul qu'il fera beau à Lyon demain ?", "Lyon"),
    ("météo à Lyon demain", "Lyon"),
    ("il va pleuvoir à Nantes ?", "Nantes"),
    ("quel temps pour jeudi à Lille", "Lille"),
    ("weather in London tomorrow", "London"),
    ("Quel temps fera-t-il à Paris ce week-end ?", "Paris"),
    ("meteo bordeaux", "bordeaux"),
    ("prévisions météo pour Strasbourg cette semaine", "Strasbourg"),
    ("est-ce qu'il pleut à Brest en ce moment", "Brest"),
    ("va-t-il neiger à Chamonix samedi ?", "Chamonix"),
    ("il fait beau à Nice ?", "Nice"),
    ("do I need an umbrella in Paris tomorrow?", "Paris"),
    ("will it rain in Berlin on Friday?", "Berlin"),
    ("la météo de Marseille pour demain stp", "Marseille"),
    ("quelle température à Toulouse demain ?", "Toulouse"),
    ("réunion jeudi à Lille, il va pleuvoir ?", "Lille"),
    ("météo à la gare de Lyon ce soir", "gare de Lyon"),
]
WEATHER_NO = [
    # a reply or a message to write: the weather words are in the text handed over, not asked of Bird
    "Réponds à ce message : « Salut, tu viens à Nantes vendredi ? Il paraît qu'il va pleuvoir. »",
    "Écris un SMS à ma femme : je rentre tard, il neige à Grenoble",
    "Relis ce message : il va pleuvoir à Lyon demain, prends ton parapluie",
    "le climat social est tendu, que faire ?",
    "fais-moi la météo des marchés",
    "comment réduire le temps de réponse du serveur ?",
    "il fait beau ce projet",
    "la météo sociale de l'entreprise",
    "quel est le temps de trajet entre Lyon et Paris ?",
    "une pluie de critiques sur le projet",
    "sales forecast for Q3",
    "règle la température du modèle à 0,7",
    "rédige un mail à Paul pour la réunion de lundi",
    "en même temps, il faut finir le budget",
    "Quel temps de livraison pour un colis vers Lyon ?",
    "Quel temps de préparation pour le dossier Martin ?",
    "Quel temps faut-il pour traiter une commande ?",
    "Quel temps de validation pour les notes de frais ?",
    "Quel temps de cuisson pour un rôti ?",
    "Il pleut des bugs en production depuis la mise à jour",
    "Il neige des tickets au support ce matin",
    "Le parapluie de garantie couvre-t-il notre filiale de Lille ?",
    "Je veux un parapluie publicitaire avec notre logo pour le salon de Lyon",
    "Le projet Météo à Toulouse est en retard",
    "les prévisions météo du chiffre d'affaires",
    "Draft an email about the weather station product launch in Berlin",
]
CLOCK_YES = [  # (phrase, cities the card must show besides the user's)
    # a slot on a named day: the clock card (its board is that day's), never a calendar event
    ("créneau commun entre Paris et New York jeudi prochain", ["Paris", "New York"]),
    ("quel créneau pour une visio entre Paris et Tokyo demain ?", ["Paris", "Tokyo"]),
    ("créneau commun Paris Montréal le 15/12", ["Paris", "Montréal"]),
    ("best time for a call between London and Sydney on December 3", ["Londres", "Sydney"]),
    ("créneau commun entre Paris et New York samedi", ["Paris", "New York"]),
    ("quelle heure est-il à New York", ["New York"]),
    ("décalage horaire avec Tokyo", ["Tokyo"]),
    ("trouve un créneau commun Paris Montréal Singapour pour une réunion", ["Paris", "Montréal", "Singapour"]),
    ("what time is it in Sydney?", ["Sydney"]),
    ("time difference between Paris and Los Angeles", ["Paris", "Los Angeles"]),
    ("il est quelle heure à Dubaï ?", ["Dubaï"]),
    ("quel est le décalage horaire entre Londres et Singapour ?", ["Londres", "Singapour"]),
    ("quand appeler nos collègues de São Paulo ?", ["São Paulo"]),
    ("best time for a meeting between London and New York", ["Londres", "New York"]),
    ("heure locale à Bombay", ["Bombay"]),
    ("décalage horaire avec les États-Unis", ["Washington"]),
    ("fuseau horaire de Montréal", ["Montréal"]),
    ("quel créneau pour la réunion avec Tokyo ?", ["Tokyo"]),  # « la réunion » is a meeting, not the island
    ("décalage horaire avec New York pour la réunion de lundi", ["New York"]),
    ("quelle heure est-il à la Réunion ?", ["Saint-Denis (La Réunion)"]),
    ("une visio entre Londres et Singapour demain ?", ["Londres", "Singapour"]),
]
CLOCK_NO = [
    "réunion jeudi prochain à 14h avec l'équipe de New York",
    "bloque un créneau jeudi prochain pour préparer le voyage à Tokyo",
    "à quelle heure est la réunion ?",
    "heure de pointe à Paris, quel itinéraire ?",
    "trouve un créneau commun avec Paul et Marie",
    "quelle heure pour le déjeuner avec Paul ?",
    "combien d'heures sup ce mois-ci ?",
    "mets un rappel à 14h",
    "time management tips for managers",
    "trouve un créneau pour une réunion à Lyon",
    "combien d'heures de vol entre Paris et Tokyo ?",
    "Trouve un créneau avec Lyon pour la réunion budget",
    "J'ai un point avec Nice entre 10h et 11h",
    "Fais le point entre l'équipe de Paris et celle de Lyon sur le projet",
    "point avec Londres entre 10h et 11h",
    "call avec Montréal entre 9h et 10h",
]
AGENT_YES = [
    "Prépare une présentation de 6 slides sur le télétravail en France depuis 2019 avec des chiffres sourcés",
    "Fais une étude comparative des 3 principaux CRM du marché avec un tableau et une recommandation",
    "Rédige un rapport sur la transition énergétique des PME françaises avec des chiffres récents et des sources",
    "Compare les offres de ces trois fournisseurs et rédige un mail de recommandation : Devis 1 – Alpha 12 000 €, "
    "Devis 2 – Beta 10 500 €, Devis 3 – Gamma 11 200 €",
    "Fais un dossier de veille sur l'IA générative en entreprise en 2026 : tendances, chiffres, risques",
    "Prépare un deck de présentation de notre offre pour un client, avec le marché, la concurrence et les prix",
]
AGENT_NO = [
    "Bonjour",
    "Rédige un mail court pour décaler la réunion",
    "Combien font 17 % de 3 450 € ?",
    "Explique la différence entre CDD et CDI",
    "Traduis ce paragraphe en anglais",
]


# ---------------------------------------------------------------- trigger audit: realistic phrasings per family
# Stricter than the lists above: a "yes" must START the rich content (the harness pre-call, args set: the model was
# never trained on these tools, an offer alone draws nothing), and a "no" must not even offer it.
CHART_YES2 = [
    "fais moi un graphique des ventes : janvier 120, fevrier 135, mars 160, avril 150",
    "tu peux me faire un camembert avec : marketing 40%, RH 25%, IT 35%",
    "graphique en barres : 2021 100, 2022 120, 2023 130",
    "CA 2022 : 1,2 M€, 2023 : 1,5 M€, 2024 : 1,9 M€. Fais un graphique",
    "nombre de tickets par semaine : S1 45, S2 52, S3 61, S4 58 — sous forme de courbe",
    "répartition des effectifs : 45 % CDI, 30 % CDD, 25 % intérim, en camembert svp",
    "represente graphiquement la repartition : cadres 30 %, employes 50 %, ouvriers 20 %",
    "tu peux mettre ces chiffres en graphique ?",
    "mets ça en graphique",
    "fais-en un camembert",
    "tu peux le mettre en courbe ?",
    "refais le en barres",
    "la population de Paris depuis 2012",
    "la population de Lyon ces 10 dernieres annees",
    "le chiffre d'affaires de LVMH sur les 5 dernières années",
    "progression des ventes en ligne en France de 2015 à 2024",
    "historique du prix du baril de petrole",
    "le smic depuis 10 ans",
    "evolution du chomage en france depuis 2010",
    "comment a evolue le prix du gaz entre 2020 et 2024 ?",
    "le cac 40 depuis 2015",
    "make a pie chart: rent 1200, food 400, transport 150",
    "can you graph this for me",
    "how has the population of london changed since 2000?",
    "population of france from 2000 to 2020",
    "diagramme des parts de marche : Apple 28%, Samsung 22%, Xiaomi 14%, autres 36%",
    "fais une courbe de l'inflation en France sur 10 ans",
]
CHART_NO2 = [
    "redige une charte graphique pour notre startup",
    "explique-moi la courbe en j des investissements",
    "notre courbe d'apprentissage sur le nouvel outil est lente, des conseils ?",
    "quelle carte graphique acheter pour de la 3D ?",
    "fais un diagramme de Gantt du projet",
    "dessine un diagramme de flux pour le processus de commande",
    "fais un diagramme de séquence UML",
    "je suis dans l'entreprise depuis 2019, aide-moi à rédiger ma demande d'augmentation",
    "rédige un mail : le client est en retard de paiement depuis 2023",
    "la tendance mode de cet hiver ?",
    "quelles sont les tendances du marketing digital en 2026 ?",
    "l'evolution de carriere d'un comptable",
    "comment evoluer vers un poste de manager ?",
    "c'est quoi un histogramme ?",
    "comment faire un graphique dans Excel ?",
    "le designer a envoyé la nouvelle identité graphique, tu peux rédiger un mail de remerciement ?",
    "calcule la TVA sur 1 500 € HT",
    "fais un tableau des taches de la semaine",
    # a table asked for, figures given: a table, never a chart (found in the app with the model router)
    "Mets en forme ce tableau : Paris 12, Lyon 8, Marseille 5",
    "présente ces chiffres sous forme de tableau : Q1 40, Q2 55, Q3 61",
    "format this table: Berlin 7, Madrid 4, Rome 3",
]
# the user's own figures in these asks: the harness draws them (exact rows, type named)
CHART_FIGURES = {
    "fais moi un graphique des ventes : janvier 120, fevrier 135, mars 160, avril 150": ("line", 4),
    "tu peux me faire un camembert avec : marketing 40%, RH 25%, IT 35%": ("pie", 3),
    "graphique en barres : 2021 100, 2022 120, 2023 130": ("bar", 3),
    "CA 2022 : 1,2 M€, 2023 : 1,5 M€, 2024 : 1,9 M€. Fais un graphique": ("line", 3),
    "nombre de tickets par semaine : S1 45, S2 52, S3 61, S4 58 — sous forme de courbe": ("line", 4),
    "répartition des effectifs : 45 % CDI, 30 % CDD, 25 % intérim, en camembert svp": ("pie", 3),
    "represente graphiquement la repartition : cadres 30 %, employes 50 %, ouvriers 20 %": ("pie", 3),
    "make a pie chart: rent 1200, food 400, transport 150": ("pie", 3),
    "diagramme des parts de marche : Apple 28%, Samsung 22%, Xiaomi 14%, autres 36%": ("pie", 4),
}
MAP_YES2 = [
    "ou est la gare de lyon",
    "c'est où le musée d'Orsay ?",
    "où est l'hôtel de ville de Lyon ?",
    "où se trouve la Banque de France",
    "adresse de la Banque de France à Lyon",
    "les parkings de aix",
    "où sont les pharmacies de Nantes",
    "ou est nantes",
    "où se trouve clermont-ferrand",
    "c'est où vierzon ?",
    "where is lyon",
    "carte de la bretagne",
    "montre-moi Lyon sur une carte",
    "situe nantes sur une carte",
    "où est située la tour Eiffel ?",
    "c'est où exactement Toussus-le-Noble ?",
    "bonjour, pourriez-vous m'indiquer où se trouve la gare de Bordeaux Saint-Jean ?",
    "est-ce que tu peux me dire où est la gare Montparnasse",
    "dis-moi où se trouve la tour Eiffel",
    "je voudrais l'adresse de la mairie de Lyon",
    "what's the address of the Louvre museum",
    "des hôtels à proximité du palais des congrès",
    "comment aller à la tour Eiffel depuis la gare de Lyon",
    "how to get to Orly from Paris",
    "itinéraire Lyon Grenoble",
    "trajet paris marseille",
    "trouve moi un hotel pas cher a lyon",
    "y a t il une boulangerie pres de la gare de rennes",
    "je cherche un coworking a bordeaux svp",
    "pharmacie de garde a toulouse",
    "hotel a lyon part dieu",
    "directions from London to Oxford",
    "une station service a cote de l'aeroport de nice",
    "où se trouve le 10 rue de la paix 75002 paris ?",
]
MAP_NO2 = [
    "où est la différence entre SAS et SARL ?",
    "where is the value in this deal",
    "où est le problème ?",
    "où est l'intérêt de faire ça",
    "ou est sophie",
    "où est passée ma commande ?",
    "c'est où que je change le mot de passe ?",
    "où est Jean ?",
    "where is John?",
    "ou en est le dossier client",
    "où est mon fichier excel",
    "ou est le rapport Q3",
    "fais-moi une carte de visite",
    "un plan de table pour le mariage",
    "quelle est l'adresse ip du serveur",
    "where is the meeting tomorrow?",
    "locate the bug in this function",
    "où se trouve l'erreur dans ce code",
    "où se situe le point mort ?",
    "c'est où le pot de départ de Julie ?",
    "quel est le meilleur trajet de formation pour un manager",
    "où se trouve le bouton enregistrer",
    "on en est où sur la facture ?",
]
# what the map must look for (query, near): a named landmark stays whole, a route goes to its destination
MAP_ARGS = {
    "ou est la gare de lyon": ("gare de lyon", None),
    "c'est où le musée d'Orsay ?": ("musée d'Orsay", None),
    "où est l'hôtel de ville de Lyon ?": ("hôtel de ville de Lyon", None),
    "où se trouve la Banque de France": ("Banque de France", None),
    "les parkings de aix": ("parking", "aix"),
    "comment aller à la tour Eiffel depuis la gare de Lyon": ("tour Eiffel", "gare de Lyon"),
    "how to get to Orly from Paris": ("Orly", "Paris"),
    "des hôtels à proximité du palais des congrès": ("hotel", "palais des congrès"),
    "où est située la tour Eiffel ?": ("tour Eiffel", None),
    "c'est où exactement Toussus-le-Noble ?": ("Toussus-le-Noble", None),
}
COMPANY_FX_YES = [
    "fiche de l'entreprise Doctolib",
    "fiche entreprise doctolib",
    "qui dirige Michelin ?",
    "qui dirige la société Decathlon",
    "c'est quoi le siren de Free ?",
    "siren 552 100 554",
    "verifie le siren 732 829 320 stp",
    "siret 55210055400013",
    "donne moi les infos sur la société Back Market",
    "chiffre d'affaires de Leroy Merlin",
    "quel est le chiffre d'affaires de la société Ornikar ?",
    "le CA de Carrefour en 2024",
    "peux-tu me trouver le kbis de la société Alan",
    "infos sur notre fournisseur Manutan",
    "infos sur l'entreprise blablacar stp",
    "qui sont les dirigeants de Qonto ?",
    "numero de tva de la societe Malt",
    "combien de salariés chez Doctolib",
    "look up the company Mistral AI",
    "who runs Danone?",
    "120 $ en euros",
    "combien vaut 1 000 CHF",
    "combien vaut 1 000 CHF en euros",
    "taux USD/EUR",
    "taux de change euro dollar",
    "convertis 2500 euros en dollars",
    "250 livres en euros stp",
    "ca fait combien 300 dollars en euros",
    "1,5 M$ en euros",
    "how much is 50 GBP in EUR?",
    "convert 100 usd to eur",
    "quel est le cours du dollar aujourd'hui",
    "500 yens ça fait combien en euros ?",
    "combien font 1200 francs suisses en euro",
    "le taux euro/livre",
    "j'ai une facture de 3 400 USD, ça fait combien en euros ?",
    "convertir 80 euros en dollars canadiens",
    "taux de change eur usd du jour",
]
COMPANY_FX_NO = [
    "fiche de poste pour un commercial",
    "présente notre entreprise en 3 lignes",
    "qu'est-ce que la société civile immobilière ?",
    "le produit coûte 120 €",
    "convertis ce fichier en PDF",
    "convert this docx to pdf",
    "convertis ce texte en majuscules",
    "notre CA 2024 est de 1,2 M€, rédige un commentaire",
    "rédige un mail à notre fournisseur",
    "qui dirige la réunion de demain ?",
    "le prix est de 45 dollars, c'est cher ?",
    "combien vaut un brevet ?",
    "quel est le cours de l'action LVMH",
    "explique ce qu'est un numéro SIREN",
    "comment trouver le siret d'une entreprise ?",
    "mon numéro de téléphone est 06 12 34 56 78",
    "facture n° 123456789",
    "le taux de TVA en France",
    "la société générale a publié ses résultats",
    "quel est le CA de Janvier ?",
    "dirigeants de PME : 5 conseils",
    "le prix est de 30 €/mois",
    "taux d'intérêt du livret A",
]
FX_ARGS = {
    "convertir 80 euros en dollars canadiens": ("EUR", "CAD"),
    "combien vaut 1 000 CHF": ("CHF", "EUR"),
    "le taux euro/livre": ("EUR", "GBP"),
    "500 yens ça fait combien en euros ?": ("JPY", "EUR"),
}
EVENT_YES = [
    "cale une réunion avec Paul jeudi à 14h",
    "cale une reunion avec paul jeudi a 14h",
    "peux-tu planifier un rdv avec le client mardi prochain à 10h30 ?",
    "Réunion avec Sophie demain 15h",
    "rdv chez le dentiste vendredi à 9h",
    "ajoute dans mon agenda un déjeuner avec Marc le 3 décembre à 12h30",
    "mets dans mon calendrier un point avec l'équipe lundi à 9h",
    "organise une visio avec le fournisseur le 12/12 de 14h à 15h",
    "prévois un entretien avec la candidate mercredi 10h",
    "bloque un créneau pour la réunion budget le 2 décembre de 9h à 11h",
    "programme un call avec Julien demain à 17h stp",
    "fixe un rendez-vous avec le comptable le 5 décembre à 11h",
    "je voudrais planifier un séminaire le 20 janvier 2027",
    "schedule a meeting with John next Tuesday at 3pm",
    "book a lunch with the sales team on December 4th at noon",
    "add a call with Anna to my calendar tomorrow at 10am",
    "pose un rdv avec Mme Durand le 28/11 à 16h",
    "Peux tu caler un point avec Karim jeudi 14h ?",
    "rdv client samedi 10h",
    "note dans mon agenda : visio avec Lyon mardi 11h",
    "cale moi un rdv avec le banquier apres-demain a 9h",
    "prends rdv chez le garagiste mercredi à 8h30",
    "cale une réunion pour jeudi 14h",
    "programme un call pour vendredi 11h",
    "peux-tu mettre une réunion avec la direction le 1er décembre à 10h dans mon agenda ?",
    "ajoute au calendrier la réunion de jeudi 14h avec Paul",
    "crée un événement dans mon agenda pour jeudi 14h",
    "génère un fichier ics pour la réunion de jeudi 14h",
    "fais-moi un .ics pour le rdv de vendredi 10h",
    "add the meeting with Paul on Friday at 2pm to my calendar",
    "cale une réunion aujourd'hui à 16h",
]
EVENT_NO = [
    "rédige le compte rendu de la réunion de lundi",
    "annule la réunion de jeudi à 14h",
    "décale le rdv de demain à 16h",
    "comment organiser une réunion efficace ?",
    "résume la réunion d'hier",
    "fais le point sur les ventes d'aujourd'hui",
    "prépare l'ordre du jour de la réunion de mardi",
    "quelle est la date de la prochaine réunion ?",
    "merci pour la réunion de ce matin",
    "écris un mail de remerciement après le rendez-vous de mardi",
    "how do I schedule a meeting in Outlook?",
    "cancel tomorrow's meeting at 3pm",
    "fais une présentation pour la réunion de lundi 10h",
    "recherche les actualités de la réunion du G20 demain",
    "programme une fonction python qui calcule les jours fériés",
    "quelle formation choisir pour apprendre Excel ?",
    "ajoute un point à l'ordre du jour de la réunion de jeudi",
    "explique-moi le format ics",
    "comment ajouter une réunion à mon agenda Outlook ?",
    "quel événement a lieu à Paris ce week-end ?",
    "montre-moi une photo de la tour Eiffel",
]
# the slot the card must show (now = Monday 23 November 2026, 10:00 Paris): never all-day when a time is written
EVENT_SLOTS = {
    "cale une réunion pour jeudi 14h": "2026-11-26 14:00",
    "programme un call pour vendredi 11h": "2026-11-27 11:00",
    "crée un événement dans mon agenda pour jeudi 14h": "2026-11-26 14:00",
    "ajoute au calendrier la réunion de jeudi 14h avec Paul": "2026-11-26 14:00",
}
OFFICE_AGENT_YES = [
    "Compare les offres de ces trois fournisseurs et rédige un mail de recommandation : Devis 1 – Alpha 12 000 €, "
    "Devis 2 – Beta 10 500 €, Devis 3 – Gamma 11 200 €",
    "Compare ces devis et rédige un mail de recommandation :\nDevis 1 – Alpha : 12 000 €\nDevis 2 – Beta : 10 500 €\n"
    "Devis 3 – Gamma : 11 200 €",
    "compare ces offres et fais un rapport :\n1) Alpha 12 000 € HT\n2) Beta 10 500 € HT\n3) Gamma 11 200 € HT",
    "Compare les offres et écris un mail de reco : Offre A : Alpha 12 000 €, Offre B : Beta 10 500 €",
    "quel est le meilleur devis ? redige un mail a mon boss pour justifier\nDevis 1 – Alpha Copieurs : 420 € HT par "
    "mois\nDevis 2 – Beta Bureautique : 390 € HT par mois",
    "Compare these quotes and draft an email recommending the best one:\nOffer A – Alpha 12 000 €\nOffer B – Beta "
    "10 500 €",
    "Peux-tu comparer ces offres et me rédiger une note de synthèse avec ta recommandation ?\nOffre 1 : Alpha 12 000 € "
    "HT\nOffre 2 : Beta 10 500 € HT",
    "Fais le compte rendu de cette réunion avec le tableau des actions :\nPrésents : Marie Dupont, Julien Martin, "
    "Sophie Leroy\n1. Julien relance le sous-traitant avant vendredi.\n2. Sophie organise la visite le 20/11.\n3. Marie "
    "envoie le point au client lundi.",
    "fais moi un compte-rendu propre avec qui fait quoi\nPrésents : Marie Dupont, Julien Martin, Sophie Leroy\nJulien "
    "relance le fournisseur avant le 15/11. Sophie prépare le budget pour le 20/11.",
    "Write the minutes of this meeting with the action items\nParticipants : Anne Vernet, Bruno Caron\nBruno sends the "
    "quote by Friday. Anne books the room for 3 March.",
    "Prépare une présentation de 6 slides sur le télétravail en France depuis 2019 avec des chiffres sourcés",
    "fais moi une presentation sur le marche des vehicules electriques en france avec des chiffres recents",
    "Peux-tu préparer un powerpoint sur l'évolution du chômage des jeunes depuis 2015, avec les statistiques de l'INSEE ?",
    "fais un deck de 5 diapos sur les prix de l'energie en europe en 2025",
    "Make a 6-slide deck on the EV market in Europe with recent figures and sources",
    "prepare des slides sur le marché du cloud souverain en France avec des données chiffrées récentes",
    "J'ai besoin d'une présentation sur l'inflation en France depuis 2020 avec les chiffres officiels",
    "Fais-moi un diaporama sur la cybersécurité des PME : statistiques 2025, coûts moyens d'une attaque",
    "Bonjour, pourriez-vous me préparer une présentation de 8 diapositives sur l'évolution du marché immobilier à Lyon "
    "depuis 2018, avec des chiffres ?",
    "presentation 6 slides sur le teletravail depuis 2019 chiffres sources",
    "Fais une présentation de 6 slides sur le marché du vélo électrique en France avec des chiffres",
    "prépare des slides sur les chiffres clés du e-commerce en France",
    "fais une presentation chiffrée sur le marché de la cybersécurité",
    "fais un powerpoint sur le marché des ERP en France avec des statistiques",
    "Prépare un deck de présentation de notre offre pour un client, avec le marché, la concurrence et les prix",
]
OFFICE_AGENT_NO = [
    "Bonjour",
    "merci, c'est parfait !",
    "Rédige un mail court pour décaler la réunion",
    "écris un mail a Paul pour lui dire que je serai en retard demain",
    "Peux-tu rédiger un mail de relance pour la facture 2025-114 ?",
    "fais un mail de remerciement à l'équipe pour le séminaire",
    "Fais une présentation de 5 slides sur notre nouvelle charte qualité",
    "crée un tableur avec les colonnes nom, prénom, email",
    "Fais un document Word avec le règlement intérieur de la cantine",
    "Combien font 17 % de 3 450 € ?",
    "Explique la différence entre CDD et CDI",
    "c'est quoi le meilleur CRM pour une PME ?",
    "Comment ajouter une diapo dans PowerPoint ?",
    "quel est le prix moyen d'un copieur multifonction ?",
    "ajoute une diapo sur les chiffres 2025 à la présentation",
    "Compare Excel et Google Sheets",
    "résume ce document en 5 points",
    "Rédige un mail à Sophie pour lui envoyer le compte rendu de la réunion d'hier",
    "Peux-tu me recommander un bon logiciel de compta ?",
    "traduis ce mail en anglais : Bonjour, je vous remercie pour votre devis de 12 000 €.",
    "Fais une présentation de 5 slides avec ces chiffres : CA 2023 1,2 M€, 2024 1,5 M€",
    "fais une presentation avec nos chiffres 2025 : CA 3,2 M€, marge 12 %, 45 salariés",
    "Rédige un mail à Sophie pour lui envoyer le compte rendu\nPrésents : Marie Dupont, Julien Martin",
    "Traduis ce texte en anglais\nDevis 1 – Alpha : 12 000 €\nDevis 2 – Beta : 10 500 €",
]
# ---------------------------------------------------------------- small modules (« card »): the user's own data
CARD_YES = [  # (ask with its data, the kind the parsers must hint)
    (
        "Fais une frise chronologique : 2015 création à Lyon, 2018 premier client export, 2021 levée de fonds",
        "timeline",
    ),
    ("frise : 2019 création, 2021 levée de fonds, 2024 ouverture de Lille", "timeline"),
    ("Make a timeline: 2016 founded, 2019 first export, 2023 Series A", "timeline"),
    (
        "Compare ces offres :\n| Offre | Prix | Délai |\n|---|---|---|\n| A | 120 € | 4 h |\n| B | 95 € | 8 h |",
        "matrix",
    ),
    ("Transforme en liste de tâches :\n- appeler le fournisseur\n- envoyer le devis\n- relancer Paul", "tasks"),
    ("fais une checklist : réserver la salle, envoyer l'invitation, commander le traiteur", "tasks"),
    (
        "Pour et contre du télétravail : pour : moins de trajets, plus de calme ; contre : isolement, réunions longues",
        "proscons",
    ),
    ("avantages et inconvénients :\n+ rapide\n+ pas cher\n- fragile\n- bruyant", "proscons"),
    ("Fais une fiche de chiffres clés : CA 2025 : 1,2 M€ ; marge : 18 % ; effectif : 45 salariés", "figures"),
    ("key figures: revenue: 3.4 M€; margin: 12 %; headcount: 80", "figures"),
    (
        "Fais un glossaire :\nRGPD : règlement général sur la protection des données\nDPO : délégué à la protection des "
        "données",
        "glossary",
    ),
    (
        "Fais un glossaire : RGPD : règlement général sur la protection des données ; CNIL : commission nationale",
        "glossary",
    ),
    ("mensualité d'un prêt de 200 000 € sur 20 ans à 3,5 %", "calc"),
    ("combien font 17 % de 3 450 € ?", "calc"),
    ("prix TTC de 1 200 € HT avec une TVA à 20 %", "calc"),
    ("calcule la marge sur un produit vendu 120 € acheté 80 €", "calc"),
    # sums on dates: computed by the harness (datecalc.py), shown in the calculator card
    ("combien de jours entre le 3 mars 2026 et le 15 juin 2026 ?", "calc"),
    ("dans combien de jours est Noël ?", "calc"),
    ("quel âge a quelqu'un né le 14/03/1987 ?", "calc"),
    ("quelle date dans 90 jours ?", "calc"),
    ("quel jour de la semaine tombe le 14 juillet 2027 ?", "calc"),
    ("on est quelle semaine ?", "calc"),
    ("How many days until Christmas?", "calc"),
    ("quel est mon IMC pour 70 kg et 1,75 m ?", "calc"),
    ("bmi for 60 kg and 165 cm", "calc"),
    # everyday sums: computed by the harness (daily.py), shown in the calculator card
    ("quel est mon besoin calorique ? homme, 80 kg, 1,80 m, 35 ans", "calc"),
    ("ma fréquence cardiaque max à 40 ans ?", "calc"),
    ("si je place 10 000 € à 3 % pendant 10 ans, combien j'aurai ?", "calc"),
    ("on partage une addition de 86,40 € à 4", "calc"),
    ("combien coûte un trajet de 450 km avec 6,5 L/100 et l'essence à 1,85 €", "calc"),
    ("quelle allure pour 10 km en 50 min ?", "calc"),
    ("split a 120 $ bill between 5 people with a 15% tip", "calc"),
    # symbolic maths: worked out by the harness (algebra.py), shown in the calculator card
    ("dérive x² sin(x)", "calc"),
    ("résous x² − 5x + 6 = 0", "calc"),
    ("primitive de 1/(1+x²)", "calc"),
    ("factorise x³ − 1", "calc"),
    ("développe (x+1)⁴", "calc"),
    ("limite de sin(x)/x en 0", "calc"),
    ("peux-tu résoudre 2x + y = 7 et x − y = 2 ?", "calc"),
    ("x^2 - 4 > 0", "calc"),
    ("differentiate ln(x)/x", "calc"),
    ("solve x^2 + 1 = 0", "calc"),
    ("donne-moi les sources de ta réponse", "sources"),
]
CARD_NO = [  # the words of a card without its data, or another request: no card
    # the data of a chart, a sheet or a canvas asked: it goes into that element, no card beside it
    "Crée un graphique avec ces KPI : janvier : 12 000 €, février : 15 000 €, mars : 9 000 €",
    "Fais-moi un tableau de bord Excel des ventes : janvier : 12 000 €, février : 15 000 €",
    "Fais un graphique qui compare ces offres :\n| Offre | Prix | Délai |\n|---|---|---|\n| A | 120 € | 4 h |\n"
    "| B | 95 € | 8 h |",
    "quels sont les avantages du vélo électrique ?",
    "fais une frise de l'histoire de France",
    "quels sont les chiffres clés du marché du vélo en France ?",
    "compare l'iPhone 16 et le Pixel 9",
    "fais un glossaire du RGPD",
    "rédige un mail à Paul pour la réunion de lundi",
    "résume ce document en 5 points",
    "fais une présentation de 6 diapos sur le télétravail",
    "explique la différence entre CDD et CDI",
    "quelles sont les tâches d'un chef de projet ?",
    "le pour et le contre de la semaine de quatre jours ?",
    "Bonjour",
    "écris une fonction Python qui trie une liste",
    "what are the pros and cons of remote work?",
    "c'est quoi un glossaire ?",
    # a question about the card's own word (live 02/12): answered in words
    "qu'est-ce qu'une frise chronologique ?",
    "what is a glossary?",
    # a date in the words, no sum on it (or the calendar tools' ask): no calculator card
    "j'ai rendez-vous le 14 mars 2027",
    "combien de jours dans une année ?",
    "quel âge a la tour Eiffel ?",
    "quand sort le film dans 2 semaines",
    "combien de jours de congés me reste-t-il au 31 décembre",
    "quel temps fera-t-il dans 3 jours ?",
    "The loan committee meets on 12 March.",
    # the verbs of algebra without algebra after them: prose, no card
    "développe ton idée en trois paragraphes",
    "simplifie ce texte pour un enfant de 10 ans",
    "résous ce conflit entre Paul et Marie",
    "factorise ce code en plusieurs fonctions",
    "la dérive des continents",
    "limite de vitesse en ville",
    "intègre l'équipe marketing au projet",
    "expand on that idea",
    "simplify the wording of this email",
    "solve this for me",
    "x = 3",
]

# the exact calculator reads the figures in the user's language (« 1,200 » is 1200 in English, 1.2 in French)
CALC_VALUES_YES = [  # (ask, lang, text the computed facts must contain)
    ("What is the monthly payment on a 300,000 € loan over 25 years at 4%?", "en", "Monthly payment: 1,583.51 €"),
    ("What is 15% of 1,200?", "en", "15% of 1,200: 180."),
    ("Bought at 1,000 €, sold at 1,500 €, what is the margin?", "en", "Margin: 500 €"),
    ("Price incl. VAT of 1,200 € excl. VAT at 20%?", "en", "1,440 €"),
    ("mensualité d'un prêt de 1.250.000 € sur 25 ans à 4 %", "fr", "6\u202f597,96\u202f€"),
    ("mensualité d'un prêt de 200 000 € sur 20 ans à 3,5 %", "fr", "1\u202f159,92\u202f€"),
    ("combien font 50 % de 1,5 ?", "fr", "0,75"),
    # sums on dates (each one independent of the day the bench runs)
    ("combien de jours entre le 3 mars 2026 et le 15 juin 2026 ?", "fr", "Durée : 104 jours"),
    ("combien de jours ouvrés entre le 3 et le 15 juin 2026 ?", "fr", "8 jours ouvrés"),
    ("45 jours ouvrés après le 12 janvier 2027, ça tombe quand ?", "fr", "Date : mardi 16 mars 2027"),
    ("quelle date 1 mois après le 31 janvier 2027 ?", "fr", "Date : dimanche 28 février 2027"),
    ("quel jour de la semaine tombe le 14 juillet 2027 ?", "fr", "Jour : mercredi ; Semaine ISO : 28"),
    ("What day of the week was 6/6/1944?", "en", "Day: Tuesday"),
    ("how many days between 2026-03-03 and 2026-06-15?", "en", "Duration: 104 days"),
    ("what is the date 6 months after March 3, 2026?", "en", "Date: Thursday 3 September 2026"),
    ("quel est mon IMC pour 70 kg et 1,75 m ?", "fr", "IMC : 22,9 ; Catégorie (OMS, adulte) : Corpulence normale"),
    ("bmi for 60 kg and 165 cm", "en", "BMI: 22 ; Category (WHO, adult): Normal weight"),
    # everyday sums (daily.py)
    ("quel est mon besoin calorique ? homme, 80 kg, 1,80 m, 35 ans", "fr", "Dépense quotidienne estimée : 2 106 kcal/jour"),
    ("ma fréquence cardiaque max à 40 ans ?", "fr", "Fréquence cardiaque maximale estimée : 180 bpm"),
    ("si je place 10 000 € à 3 % pendant 10 ans, combien j'aurai ?", "fr", "Capital final : 13 439,16 €"),
    ("on partage une addition de 86,40 € à 4", "fr", "Part de chacun : 21,60 €"),
    ("combien coûte un trajet de 450 km avec 6,5 L/100 et l'essence à 1,85 €", "fr", "Coût du trajet : 54,11 €"),
    ("quelle allure pour 10 km en 50 min ?", "fr", "Allure : 5:00 min/km ; Vitesse moyenne : 12 km/h"),
    ("split a 120 $ bill between 5 people with a 15% tip", "en", "Each person pays: 27.60 $"),
    # symbolic maths (algebra.py): exact, and checked by the harness itself
    ("dérive x^3 - 2x + 1", "fr", "f'(x) = 3*x^2 - 2"),
    ("résous x² − 5x + 6 = 0", "fr", "x = 2 ou x = 3. Vérifié"),
    ("primitive de 1/(1+x²)", "fr", "atan(x) + C. Vérifié"),
    ("intégrale de x e^x de 0 à 1", "fr", "= 1"),
    ("factorise 360", "fr", "360 = 2^3 × 3^2 × 5"),
    ("développe (x+1)⁴", "fr", "x^4 + 4*x^3 + 6*x^2 + 4*x + 1"),
    ("simplifie sin(x)² + cos(x)²", "fr", "Résultat : 1"),
    ("limite de (1+1/x)^x en +infini", "fr", "= e"),
    ("résous 3x + 2 <= 11", "fr", "x ∈ ]-∞ ; 3]"),
    ("solve 2x + y = 7 and x - y = 2", "en", "x = 3 and y = 1. Checked"),
    ("taylor series of cos(x) at 0 order 6", "en", "1 - x^2/2 + x^4/24 - x^6/720 + o(x^6)"),
]
CALC_VALUES_NO = [  # figures without a sum to do: no calculator card, in English too
    ("We grew revenue to 1,200,000 € this year.", "en"),
    ("Send the 1,500 € invoice to Paul.", "en"),
    ("The loan committee meets on 12 March.", "en"),
    ("rédige un mail pour la réunion du 14 juillet", "fr"),
    ("combien de jours entre le 31/02/2026 et le 15/06/2026 ?", "fr"),  # a date that does not exist: no sum
    ("écris une fonction python qui calcule le nombre de jours entre deux dates", "fr"),
    ("développe une application en python", "fr"),
    ("c'est quoi l'IMC ?", "fr"),
    ("combien de calories dans une pomme ?", "fr"),
    ("c'est quoi les intérêts composés ?", "fr"),
    ("je cours 10 km chaque dimanche", "fr"),
    ("on était 4 au restaurant hier", "fr"),
    ("ma voiture consomme 6,5 L/100", "fr"),
    ("je pèse 70 kg et je mesure 1,75 m", "fr"),
    ("résous mon problème de voisinage", "fr"),
    ("simplify the onboarding process", "en"),
]

# ---------------------------------------------------------------- follow-ups, pictures, and realistic phrasings
# a short follow-up re-asks the previous turn's rich result (its context comes from the server memo, followup.py)
_W = {"tool": "get_weather", "args": {"place": "Lyon", "day": "demain"}}
_P = {"tool": "find_places", "args": {"query": "restaurant", "near": "gare de Lyon"}}
_PW = {"tool": "find_places", "args": {"query": "tour Eiffel"}}
_F = {"tool": "convert_currency", "args": {"from": "EUR", "to": "USD", "amount": 100}}
_C = {"tool": "clock", "args": {"cities": ["Tokyo"], "mode": "time"}}
_CO = {"tool": "find_company", "args": {"name": "Michelin"}}
_PH = {"tool": "find_places", "args": {"query": "pharmacy", "near": "gare de Lyon"}}
_CHART = "chart"  # the previous answer showed a chart
_CHART2 = "chart2"  # a titled two-series chart with a unit, after an answer that holds a number of its own
FOLLOWUP_YES = [  # (previous context, follow-up, the call it must start)
    (_W, "et à Paris ?", ("get_weather", {"place": "Paris", "day": "demain"})),
    (_W, "et Tokyo ?", ("get_weather", {"place": "Tokyo", "day": "demain"})),
    (_W, "et après-demain ?", ("get_weather", {"place": "Lyon", "day": "après-demain"})),
    (_W, "et samedi à Nice ?", ("get_weather", {"place": "Nice", "day": "samedi"})),
    (_W, "pareil pour Bordeaux", ("get_weather", {"place": "Bordeaux", "day": "demain"})),
    (_W, "what about tomorrow?", ("get_weather", {"place": "Lyon", "day": "tomorrow"})),
    (_W, "et des restaurants autour ?", ("find_places", {"query": "restaurant", "near": "Lyon"})),
    (_P, "et à Lyon ?", ("find_places", {"query": "restaurant", "near": "Lyon"})),
    (_P, "et des hôtels ?", ("find_places", {"query": "hotel", "near": "gare de Lyon"})),
    (_PW, "et des restaurants autour ?", ("find_places", {"query": "restaurant", "near": "tour Eiffel"})),
    (_PW, "et le Louvre ?", ("find_places", {"query": "Louvre"})),
    (_PW, "et la météo là-bas ?", ("get_weather", {"place": "tour Eiffel"})),
    (_F, "et en livres ?", ("convert_currency", {"from": "EUR", "to": "GBP", "amount": 100})),
    (_F, "et 500 ?", ("convert_currency", {"from": "EUR", "to": "USD", "amount": 500.0})),
    (_F, "et en yens", ("convert_currency", {"from": "EUR", "to": "JPY", "amount": 100})),
    (_C, "et Sydney ?", ("clock", ["Sydney"])),
    (_C, "et à New York ?", ("clock", ["New York"])),
    (_CO, "et Danone ?", ("find_company", {"name": "Danone"})),
    (_CHART, "en camembert plutôt", ("chart", "pie")),
    (_CHART, "et en courbe ?", ("chart", "line")),
    (_CHART, "plutôt en barres", ("chart", "bar")),
    # another station for the same search: « gare » is part of the place, not a new kind (exchanges 02/12/2026)
    (_PH, "et près de la gare du Nord ?", ("find_places", {"query": "pharmacy", "near": "gare du Nord"})),
    (_PH, "plutôt autour de la gare du Nord", ("find_places", {"query": "pharmacy", "near": "gare du Nord"})),
    (_PH, "et autour de la gare Montparnasse ?", ("find_places", {"query": "pharmacy", "near": "gare Montparnasse"})),
    # a correction that starts with « non » is a follow-up too
    (_W, "non, plutôt à Paris", ("get_weather", {"place": "Paris", "day": "demain"})),
    (_W, "non, Paris", ("get_weather", {"place": "Paris", "day": "demain"})),
    (_W, "non je voulais dire Paris", ("get_weather", {"place": "Paris", "day": "demain"})),
    (_W, "pas Lyon, Paris", ("get_weather", {"place": "Paris", "day": "demain"})),
    (_W, "no, I meant Paris", ("get_weather", {"place": "Paris", "day": "demain"})),
    (_F, "non, en livres plutôt", ("convert_currency", {"from": "EUR", "to": "GBP", "amount": 100})),
    (_F, "non, 200", ("convert_currency", {"from": "EUR", "to": "USD", "amount": 200.0})),
    # a retype keeps the title, the unit, the columns and every series; the answer's own numbers are not data
    (_CHART2, "en courbe plutôt", ("chart", "line", "Ventes 2025", "k€", ("Trimestre", "Ventes", "Objectif"), 4)),
    (_CHART2, "et en barres ?", ("chart", "bar", "Ventes 2025", "k€", ("Trimestre", "Ventes", "Objectif"), 4)),
    # the chips under a chart (followups.js), word for word, and the same steps typed: edits the harness makes on
    # the chart's own rows (followup.chart_edit / apply_chart_edit), never rows re-typed by the model
    (_CHART, "Mets ce graphique en camembert.", ("chart", "pie")),
    (_CHART, "Show this chart as a pie chart.", ("chart", "pie")),
    (_CHART, "Mets ce graphique en courbe.", ("chart", "line")),
    (_CHART, "Show this chart as a line chart.", ("chart", "line")),
    (_CHART, "Trie le graphique par valeur décroissante.", ("chart_edit", ["T3", "T2", "T1"])),
    (_CHART, "Sort the chart by value, highest first.", ("chart_edit", ["T3", "T2", "T1"])),
    (_CHART, "trie par ordre croissant", ("chart_edit", ["T1", "T2", "T3"])),
    (_CHART, "Ajoute une série au graphique : Objectif : 130, 140, 150", ("chart_edit", ["T", "CA", "Objectif"])),
    (_CHART, "Add a series to the chart: target 130 140 150", ("chart_edit", ["T", "CA", "target"])),
    (_CHART, "garde les 2 premiers", ("chart_edit", ["T3", "T2"])),
    (_CHART, "renomme le graphique en « CA 2026 »", ("chart_edit", "CA 2026")),
    (_CHART, "rename the chart to 2026 revenue", ("chart_edit", "2026 revenue")),
]
OFFICE_NO = [  # ordinary office prompts: no rich content at all, alone or right after a rich result
    # a mail whose content names a deck, a report or a table (a clause of the mail, not a second deliverable)
    "Rédige un mail qui annonce une présentation au comité jeudi",
    "Prépare un mail pour demander un rapport d'activité à Julie",
    "Écris un mail pour demander à Paul de m'envoyer un tableau Excel",
    "Écris un mail au client pour lui présenter un tableau de nos tarifs",
    "Rédige une réponse à ce mail : pouvez-vous me faire une présentation du projet ?",
    "rédige un mail de relance pour la facture 2024-118",
    "Ajoute 12 rue de la Paix à mon CV.",
    "résume ce compte rendu en 5 points",
    "traduis ce paragraphe en anglais",
    "quel est le délai de préavis pour une démission ?",
    "prépare l'ordre du jour de la réunion de lundi",
    "améliore l'image de marque de notre PME",
    "le climat de l'équipe est tendu, des conseils ?",
    "la courbe d'apprentissage d'Excel est raide",
    "comment rédiger une offre d'emploi attractive ?",
    "fais-moi un tableau des congés de l'équipe",
    "quelle est la différence entre CDD et CDI ?",
    "écris un post LinkedIn sur notre nouveau produit",
    "peux-tu relire ce contrat ?",
    "où en est le dossier Martin ?",
    "il faut faire le point sur le budget marketing",
    "donne-moi 5 idées de team building",
    "quelles sont les étapes d'un recrutement ?",
    "explique-moi la TVA intracommunautaire",
    "la tendance est au télétravail, qu'en penses-tu ?",
    "la photo de profil de mon compte Teams ne s'affiche pas",
    "convertis ce document Word en PDF",
    "réunion annulée demain, préviens l'équipe",
    "quel est le taux de TVA sur la restauration ?",
    "combien coûte un salarié au SMIC pour l'employeur ?",
    "mets à jour le planning de la semaine",
    "c'est quoi un KPI ?",
    "calcule la marge sur un produit vendu 120 € acheté 80 €",
    "liste les risques du projet Atlas",
    "il faut améliorer l'image de l'entreprise auprès des jeunes",
    "quel temps de réponse pour le support client ?",
    "quelles sont les prévisions de vente pour 2027 ?",
    "la météo du projet est au vert",
    "crée une image de couverture pour la newsletter",
    "mets une photo de l'équipe dans le document",
    "quelle image donner à nos clients ?",
    "comment insérer une photo dans Word ?",
    "quel est le décalage entre le budget et le réel ?",
    "le cours de formation Excel commence quand ?",
    "et maintenant rédige le mail",
    "merci !",
    "et pour la réunion ?",
    "et le projet ?",
    "ok",
    "non merci",
    "non, c'est bon",
    "pas maintenant, merci",
    "non, rédige plutôt le mail",
    "et à Lyon, combien de salariés ?",
    # acknowledgments and unrelated replies after a module (live 02/12: « ok » re-ran the previous module)
    "super, merci !",
    "d'accord",
    "c'est noté",
    # « je cherche / je recherche » is « I am looking for / I want to understand », not a web search
    "Je cherche à comprendre la différence entre CDD et CDI.",
    "Je recherche un stagiaire en marketing, rédige l'annonce.",
    "Je recherche les causes possibles d'une baisse de CA, donne-moi des pistes.",
    # « une formule Excel » asks for a formula, not a spreadsheet; a how-to question asks for no file
    "Je cherche une formule Excel pour additionner une colonne si la cellule voisine vaut Oui.",
    "comment faire un tableau croisé dynamique ?",
    # a link to include is content, not a page to read
    "Ajoute ce lien à ma signature de mail : https://www.linkedin.com/in/test",
    # a code example that shows a call is the answer, not a call
    "Écris un script Python qui envoie un mail avec smtplib.",
    "Donne-moi un exemple de JSON pour un appel de fonction de recherche web.",
]
FOLLOWUP_NO = [(prev, q) for prev in (_W, _P, _PW, _PH, _F, _C, _CO, _CHART) for q in OFFICE_NO]
IMAGES_YES = [  # (ask, the subject searched)
    ("montre-moi une photo de la tour Eiffel", "tour Eiffel"),
    ("à quoi ressemble le Mont-Saint-Michel ?", "Mont-Saint-Michel"),
    ("show me a picture of a koala", "koala"),
    ("Montre moi des photos de koalas", "koalas"),
    ("des images de Lyon", "Lyon"),
    ("What does the Eiffel Tower look like", "Eiffel Tower"),
    ("show me what the Burj Khalifa looks like", "Burj Khalifa"),
    ("trouve-moi une image du Taj Mahal pour ma présentation", "Taj Mahal"),
    ("j'aimerais voir des photos de Kyoto", "Kyoto"),
    ("j'aimerais voir à quoi ressemble Marrakech", "Marrakech"),
    ("tu peux me montrer une image de la Joconde ?", "Joconde"),
    ("montre-moi une photo du pont du Gard", "pont du Gard"),
    ("à quoi ressemble la cathédrale de Strasbourg ?", "cathédrale de Strasbourg"),
    ("show me photos of the Grand Canyon", "Grand Canyon"),
    ("des photos du château de Chambord stp", "château de Chambord"),
    ("image de la Grande Muraille de Chine", "Grande Muraille de Chine"),
    ("montre une image d'un panda roux", "panda roux"),
    ("can you find me a picture of the Golden Gate Bridge?", "Golden Gate Bridge"),
]
IMAGES_NO = [
    "image de marque de notre entreprise",
    "comment améliorer l'image de l'entreprise ?",
    "droit à l'image des salariés",
    "l'image de la société s'est dégradée",
    "génère une image de chat",
    "insère une photo de la tour Eiffel dans la présentation",
    "montre-moi les photos de la soirée",
    "une photo de Marie Dupont",
    "à quoi ressemble un bon CV ?",
    "à quoi ressemble une journée type chez Google",
    "photo de profil LinkedIn : conseils",
    "une image vaut mille mots",
    "images de synthèse : quel logiciel ?",
    "show me pictures of our team",
    "décris cette image",
    "ajoute une image dans la diapo 3",
    "l'image du service client s'est améliorée",
    "faut-il une photo sur un CV ?",
    # writing about a picture: a caption is text (found in the app with the model router)
    "Peux-tu rédiger la légende d une photo de la tour Eiffel pour notre newsletter ?",
    "écris une légende pour notre photo du Mont-Saint-Michel sur Instagram",
    "write a caption for a photo of the Golden Gate Bridge",
]
REALISTIC_YES = [  # (phrasing, family it must START): realistic asks found missing or fixed in this round
    ("prévisions pour Lille demain matin", "get_weather"),
    ("what's the weather like in Madrid this weekend?", "get_weather"),
    ("forecast for Berlin on Monday", "get_weather"),
    ("quelle météo à Bordeaux jeudi ?", "get_weather"),
    ("doit-on prendre un parapluie à Rennes demain ?", "get_weather"),
    ("risque de neige à Clermont-Ferrand samedi ?", "get_weather"),
    ("il va faire froid à Strasbourg demain ?", "get_weather"),
    ("where is the nearest pharmacy to the Louvre?", "find_places"),
    ("la pharmacie la plus proche du Louvre", "find_places"),
    ("the closest ATM to Times Square", "find_places"),
    ("y a-t-il une boulangerie près de la gare Saint-Lazare ?", "find_places"),
    ("trouve un parking à côté du Zénith de Nantes", "find_places"),
    ("hôtels près du Palais des congrès de Lyon", "find_places"),
    ("any good restaurants near the Colosseum?", "find_places"),
    ("je cherche un coworking à Bordeaux", "find_places"),
    ("show me hotels around Gare du Nord", "find_places"),
    ("10 000 yens ça fait combien ?", "convert_currency"),
    ("50 dollars c'est combien en euros ?", "convert_currency"),
    ("le taux euro dollar aujourd'hui", "convert_currency"),
    ("convertis 2 500 € en francs suisses", "convert_currency"),
    ("1 200 GBP en EUR stp", "convert_currency"),
    ("combien valent 200 francs suisses ?", "convert_currency"),
    ("fiche entreprise de la société Alan", "find_company"),
    ("qui est le dirigeant de BlaBlaCar ?", "find_company"),
    ("numéro SIRET de la société Qonto", "find_company"),
    ("on est à quelle heure à Los Angeles ?", "clock"),
    ("quelle heure est-il à Saint-Denis ?", "clock"),
    ("quel décalage avec Sydney ?", "clock"),
    ("best time to call Tokyo from Paris", "clock"),
    ("programmer une formation le 15 janvier", "event"),
    ("réserve une salle pour la formation le 12 janvier", "event"),
    ("planifie un call avec le fournisseur le 2 décembre à 11h", "event"),
    ("fixe un rendez-vous avec Maître Durand jeudi 16h", "event"),
    ("fais un histogramme : Q1 40, Q2 55, Q3 61, Q4 70", "chart"),
    ("plot this: Jan 10, Feb 14, Mar 9, Apr 17", "chart"),
]
CHART_HOWTO_NO = [  # questions ABOUT charts: no make_chart offered, nothing drawn
    "comment faire un graphique dans Excel ?",
    "je voudrais savoir comment insérer un graphique dans Word",
    "tuto pour faire une courbe sur Excel",
    "quel graphique choisir pour montrer une répartition ?",
    "Quel type de graphique pour des données temporelles ?",
    "Peux-tu m'expliquer comment tracer une courbe de tendance dans Excel ?",
    "définition d'un diagramme de Pareto",
    "étapes pour créer un graphique croisé dynamique",
    "montre-moi comment faire un graphique dans Excel",
    "which chart should I use for market share?",
    "dans quel cas utiliser un camembert plutôt qu'un histogramme ?",
]

# Studies named as a deliverable (étude comparative, dossier de veille, benchmark, note de synthèse sourcée): a
# "yes" routes to the researched document (Activé, or Auto once its flag is on); a "no" never does, even with the
# flag on (an office request with a study word that is not a study of what is out there).
STUDY_YES = [
    "Fais une étude comparative des 3 principaux CRM du marché avec un tableau et une recommandation",
    "Rédige un rapport sur la transition énergétique des PME françaises avec des chiffres récents et des sources",
    "Fais un dossier de veille sur l'IA générative en entreprise en 2026 : tendances, chiffres, risques",
    "Fais un benchmark des outils de visioconférence du marché pour une PME de 50 personnes",
    "Prépare une note de synthèse sur la réforme de la facturation électronique 2026 avec les sources officielles",
    "Rédige une étude de marché sur les box de repas livrées en France avec des chiffres",
    "Fais une veille concurrentielle sur les logiciels de paie pour PME",
    "Write a comparative study of the main project management tools on the market",
    "j'ai besoin d'un benchmark des solutions de signature électronique du marché",
    "peux-tu me faire un dossier de veille sur la cybersécurité des PME en 2026 ?",
]
STUDY_NO = [
    "Rédige une note de synthèse sur la réunion d'hier",
    "Fais un rapport d'activité du mois de novembre",
    "Rédige un rapport d'incident pour la panne de ce matin",
    "Fais un benchmark de nos fournisseurs actuels",
    "Rédige une note de synthèse sur les principaux points du contrat",
    "Fais une note de synthèse sur les tendances de nos ventes",
    "Le bureau d'études doit me rendre le plan, rédige un mail de relance",
    "Range ce dossier de veille dans le drive",
    "Qu'est-ce qu'un benchmark ?",
    "Comment faire une veille efficace ?",
    "Écris un rapport sur nos résultats 2025 : CA 3,2 M€, marge 12 %",
    "Rédige une note de veille pour l'équipe à partir de ces liens que je t'envoie demain",
    "Fais un mail pour présenter le benchmark à l'équipe",
    "Rédige un mail court au client pour lui envoyer le livre blanc",
    "c'est quoi le meilleur CRM du marché ?",
    "Quels sont les principaux concurrents de Salesforce ?",
    "Rédige un rapport de stage sur mon alternance",
    "Fais un rapport sur l'avancement du projet ERP",
    "Rédige le rapport annuel de l'association",
    "fais une synthèse de ce document",
]
CANVAS_YES = [  # (ask, the canvas it must open): a creation ask, the content written beside the chat
    ("Fais une présentation de 6 slides sur le télétravail", "deck"),
    ("prépare des slides sur le marché du cloud", "deck"),
    ("make a pitch deck for our startup", "deck"),
    ("une présentation sur le vélo, 5 slides", "deck"),
    ("Fais une présentation sur le plan vélo de l'entreprise", "deck"),
    ("Peux-tu me faire une présentation sur la RSE pour le comité de lundi ?", "deck"),
    ("prépare-moi pour lundi une présentation sur nos résultats", "deck"),
    ("Crée un diaporama pour l'accueil des nouveaux arrivants", "deck"),
    ("Can you make a short deck about our new product?", "deck"),
    ("Rédige un rapport sur la sécurité informatique", "doc"),
    ("Fais le compte rendu de cette réunion", "doc"),
    ("Rédige une note de synthèse sur la sobriété numérique au bureau", "doc"),
    ("Écris un cahier des charges pour la refonte de l'intranet", "doc"),
    ("Write a report on remote work in small companies", "doc"),
    ("Rédige une proposition commerciale pour un client dans la logistique", "doc"),
    ("crée une landing page pour une boulangerie", "code"),
    ("fais une page HTML avec un formulaire de contact", "code"),
    ("fais un logo svg pour Bird", "code"),
    ("écris un script python qui renomme des fichiers", "code"),
    ("Code un mini-jeu de morpion en JavaScript", "code"),
    # the page families of the code kit (live 28/11/2026: answered in the chat before)
    ("Fais une page produit pour une gourde isotherme", "code"),
    ("Crée un tableau de bord des ventes mensuelles avec un graphique", "code"),
    ("Code un formulaire d'inscription avec validation des champs", "code"),
    ("Crée une application kanban : à faire, en cours, terminé", "code"),
    ("Fais un quiz de 5 questions sur la géographie de la France", "code"),
    ("Crée un tableau des pays d'Europe avec tri par colonne et un filtre de recherche", "code"),
    ("Crée une page météo pour Paris", "code"),
    ("Fais une page de tarifs avec trois formules", "code"),
    ("Fais une page portfolio pour une photographe", "code"),
    ("Crée un minisite pour parler des lycaons", "code"),
    # a small web app named by what it does (audit 4: the demo answered « essayez … une mini-app » to this one)
    ("Crée une mini-app minuteur Pomodoro", "code"),
    ("Fais une mini app de liste de courses", "code"),
    ("Crée un minuteur Pomodoro avec pause de 5 minutes", "code"),
    ("Code un chronomètre avec tours", "code"),
    ("Create a calculator mini-app", "code"),  # the demo intro's English chip (systems review, audit 4)
    ("Make a stopwatch with lap times", "code"),
    ("Make a pomodoro timer mini-app", "code"),
    ("dessine le schéma du processus de recrutement", "diagram"),
    ("draw a flowchart of the onboarding process", "diagram"),
    ("Fais un organigramme de l'équipe commerciale", "diagram"),
]
CANVAS_NO = [  # ordinary office prompts and questions about a document: never a canvas
    "Peux-tu me dire ce que contient ce document ?",
    "Je dois faire une présentation orale demain, des conseils pour le stress ?",
    "Prépare un discours de 2 minutes pour le pot de départ de Marie",
    "Fais une liste des documents à fournir pour un dossier de retraite",
    "Prépare un brief pour le photographe en 3 lignes",
    "Écris la politique de remboursement en deux phrases pour ma réponse au client",
    "Peux-tu vérifier ce rapport ?",
    "Peux-tu comparer ces deux documents ?",
    "Peux-tu extraire les dates de ce document ?",
    "Peux-tu reprendre les idées de ce document en 5 points ?",
    "Peux-tu m aider avec ma présentation de demain ?",
    "Fais une liste des slides à revoir",
    "Rédige une réponse au rapport du CSE",
    "Write a reply to the report from finance",
    "Comment faire une bonne présentation ?",
    "Comment ajouter une diapo dans PowerPoint ?",
    "Présente-moi l'entreprise Airbus",
    "résume ce document en 5 points",
    "écris une fonction Python qui trie une liste",
    "rédige un mail pour envoyer la présentation à Paul",
    "traduis ce rapport en anglais",
    "quelle est la différence entre un rapport et une note ?",
    "Peux-tu relire mon rapport et corriger les fautes ?",
    "Que dit ce document sur les congés ?",
    "Dans ce rapport, quels sont les chiffres clés ?",
    "Peux-tu me donner ton avis sur ma présentation ?",
    "Ce document est-il conforme au RGPD ?",
    "Est-ce que ce rapport mentionne le budget ?",
    "J'ai besoin d'aide pour comprendre ce document",
    "Il me faut le résumé de ce rapport pour ce soir",
    "Can you check this report for typos?",
    "Can you tell me what this document says about pricing?",
    "Peux-tu lister les risques cités dans ce rapport ?",
    "Pourrais-tu analyser cette présentation ?",
    "Fais-moi un résumé du document joint",
    "Ma présentation dure combien de temps idéalement ?",
    "Quelle police utiliser pour un rapport professionnel ?",
    "Prépare les minutes de la réunion en trois lignes",
    "Écris un guide en une phrase pour se connecter au wifi",
    "Rédige la procédure en deux lignes pour le client",
    "Fais une liste de questions pour l'entretien",
    "Peux-tu trouver les incohérences dans ce document ?",
    "Le rapport de Paul est en retard, rédige-lui un message",
    "Combien de slides pour une présentation de 10 minutes ?",
    "Fais un tableau de bord Excel des ventes",
    "Comment créer une page produit sur Shopify ?",
    "C'est quoi un quiz ?",
    "Fais un tableau des ventes par région",
    "Quels sont les avantages d'un tableau de bord ?",
    "Résume ce formulaire d'inscription",
    # a page family named with another tool or file: not the code canvas (red team 28/11/2026, all opened it)
    "Fais un tableau de bord mensuel en Excel",
    "Crée un tableau de bord des ventes sous Excel",
    "Fais un tableau de bord des ventes en xlsx",
    "Fais un quiz en PDF pour mes élèves",
    # a timer or the Pomodoro method talked about, not a page to make (audit 4)
    "Explique la technique Pomodoro",
    "C'est quoi la méthode Pomodoro ?",
    "Mets un minuteur de 10 minutes",
    "Combien de pomodoros par jour pour rester concentré ?",
    "J'ai chronométré la réunion : 47 minutes",
    "Quel chronomètre acheter pour courir ?",
    # a timer named with another tool or file: that tool's, not the code canvas (systems review, audit 4)
    "Crée un minuteur dans Excel",
    "Crée un minuteur Pomodoro dans Google Sheets",
    "Fais un chronomètre en PDF imprimable",
    "Crée un minuteur pomodoro dans Notion",
    "Create a calculator in Excel",
    "Which calculator should I buy for school?",
    "Create a mortgage calculator in Google Sheets",
    "Fais un tableau de bord Power BI",
    "Crée un tableau de bord dans Google Sheets",
    "Fais un kanban dans Notion",
    "Crée une page produit sur Shopify pour mes bougies",
]
# office prompts that ask for a script: no office file and no tool call to run (OFFICE_NO), but the code canvas is the
# right place to write it, like « écris un script python qui renomme des fichiers » above
# an artifact is open (a deck): (words, panel shown) the canvas must take as an edit of it
CANVAS_EDIT_YES = [
    ("Ajoute une diapositive sur les coûts", True),
    ("Ajoute une diapositive sur les coûts", False),
    ("supprime la slide 3", False),
    ("remplace l'image de la slide 3", False),
    ("Change le titre de la présentation", False),
    ("plus court", True),
    ("Change le titre", True),
    ("raccourcis la conclusion", True),
]
# … and ordinary messages it must leave to the chat, the panel shown or not
CANVAS_EDIT_NO = [
    (q, shown)
    for q in (
        "Améliore le style de ce mail avant que je l'envoie : Bonjour Paul, je te relance pour la facture de mars, "
        "peux-tu me dire où en est le paiement ?",
        "Résume ce paragraphe en trois points : le télétravail réduit les trajets, améliore la concentration et "
        "change l'organisation des équipes.",
        "Change le titre de ma réunion de demain en « Point budget »",
        "Corrige les fautes de ce texte : je vous remercie pour votre retour, je reviendrais vers vous demain.",
        "Mets un rappel dans mon agenda lundi à 9h",
    )
    for shown in (True, False)
] + [
    ("Mets ces chiffres dans un graphique : janvier 120, février 135, mars 160", False),
    ("Change le titre", False),
    ("plus court", False),
]
# a deliverable is open: (words, its kind) the design hint must take as a change of its look or structure
# (birds/canvas/intents.design_hint, then EditIntent: birds/canvas/intent.py) …
CANVAS_DESIGN_YES = [
    ("Change les couleurs : violet #6D28D9 et police Poppins", "deck"),
    ("Mets les couleurs de ma marque", "deck"),
    ("Mets la diapo 3 en deux colonnes", "deck"),
    ("Mets la section Analyse sur deux colonnes", "doc"),
    ("Ajoute une section tarifs", "code"),
    ("Utilise la police Montserrat pour les titres", "doc"),
    ("rends le tout plus épuré", "deck"),
    ("police Poppins", "deck"),
    ("Use navy and gold for the colours", "deck"),
    ("Put slide 2 in two columns", "deck"),
    ("Add a pricing section", "code"),
    ("Transforme la partie planning en frise", "doc"),
]
# … and questions about colours or fonts, or other asks, it must leave alone
CANVAS_DESIGN_NO = [
    ("Quelle police pour un CV ?", "doc"),
    ("c'est quoi Poppins", "deck"),
    ("Quelles couleurs pour un logo de boulangerie ?", "deck"),
    ("intègre une équipe", "code"),
    ("Ne change pas les couleurs", "deck"),
    ("What font should I use for a wedding invitation?", "doc"),
    ("raccourcis la diapo 2", "deck"),
    ("Mets un rappel dans mon agenda lundi à 9h", "deck"),
    ("Résume ce document en trois points", "doc"),
    ("Change les couleurs", "sheet"),  # a sheet has no design tokens
]
# past the hint, offline (the rules: the demo, a failed EditIntent call): an ask the harness applies in code (a new
# version or a question about colours) …
CANVAS_DESIGN_PLAN_YES = [
    ("Change les couleurs : violet #6D28D9 et police Poppins", "doc"),
    ("Mets les couleurs de ma marque", "deck"),
    ("Mets la section Constats sur deux colonnes", "doc"),
    ("rends le tout plus épuré", "deck"),
    ("Use navy and gold for the colours", "deck"),
    ("Ajoute une section tarifs", "deck"),
    ("Mets les couleurs violet et or puis supprime la section 3", "doc"),
]
# … and the content asks with design words it must leave to the model's rewrite (review of 03/12/2026)
CANVAS_DESIGN_PLAN_NO = [
    ("Ajoute un paragraphe sur nos couleurs de marque", "doc"),
    ("Add a paragraph about our brand colours", "deck"),
    ("Rends la conclusion plus compacte", "doc"),
    ("Make the conclusion more compact", "deck"),
    ("Rends le document plus épuré en supprimant les répétitions", "doc"),
    ("Change le thème de la conclusion : parle d'avenir", "deck"),
    ("Change the theme of the intro to sustainability", "doc"),
    ("Ajoute les tarifs de la concurrence dans la conclusion", "doc"),
    ("Mets le vin rouge et le vin blanc en comparaison", "deck"),
    ("Change le style d'écriture, plus formel", "doc"),
    ("Change le ton, un style plus léger", "deck"),
    ("Ajoute une phrase sur l'histoire de notre logo", "doc"),
]
_DESIGN_DOC = {"title": "Rapport", "theme": "corporate", "blocks": [
    {"id": "b1", "title": "Introduction", "parts": [{"t": "text", "text": "Contexte du projet. " * 20}]},
    {"id": "b2", "title": "Constats", "parts": [{"t": "list", "items": ["un", "deux", "trois", "quatre"]}]},
    {"id": "b3", "title": "Conclusion", "parts": [{"t": "text", "text": "Notre marque est solide."}]}]}  # fmt: skip


def canvas_design_applied(item) -> bool:
    """The rules' plan changes the look in code (a version) or asks for colours: never a content ask's outcome."""
    from birds.canvas import turn as canvas_turn

    q, kind = item
    p = canvas_turn.plan(q, {"aid": "a1", "version": 1, "doc": {**_DESIGN_DOC, "kind": kind}}, "fr")
    return p is not None and p.design is not None and p.mode in ("direct", "ask")


CANVAS_CODE_FROM_OFFICE = [("Écris un script Python qui envoie un mail avec smtplib.", "code")]
CANVAS_OFFICE_NO = [q for q in OFFICE_NO if q not in dict(CANVAS_CODE_FROM_OFFICE)]
NOW = datetime(2026, 11, 23, 10, 0, tzinfo=ZoneInfo("Europe/Paris"))


def chart_offered(q: str) -> bool:
    return "make_chart" not in route(q)


def chart_touched(q: str) -> bool:
    return chart_offered(q) or chart_ask(q)


def chart_drawn(q: str) -> bool:
    """The harness draws the user's figures with the right type and every row."""
    want = CHART_FIGURES.get(q)
    if want is None:
        return True
    got = figures_in(q)
    return bool(got) and chart_call(q, got, "fr")["type"] == want[0] and len(got[1]) == want[1]


def map_detected(q: str) -> bool:
    return any(i.tool == "find_places" for i in intents.detect(q, False, "fr"))


def weather_called(q) -> bool:
    """YES items: pre-called with the expected place. NO items: no get_weather at all (not even offered)."""
    text, place = q if isinstance(q, tuple) else (q, None)
    found = [i for i in intents.detect(text, False, "fr") if i.tool == "get_weather"]
    if place is None:
        return bool(found)
    return bool(found and found[0].args and found[0].args["place"] == place)


def clock_shown(q) -> bool:
    """YES items: a clock card with exactly these cities (in order). NO items: no clock card."""
    text, cities = q if isinstance(q, tuple) else (q, None)
    found = clock.detect(text)
    card = clock.card(found, datetime(2026, 11, 23, 9, 30, tzinfo=ZoneInfo("Europe/Paris")), "fr") if found else None
    if cities is None:
        return bool(card)
    return bool(card) and [c["fr"] for c in found["cities"]] == cities


def map_started(q: str) -> bool:
    """A map is searched for by the harness itself, with the right query when the bench names it."""
    got = next((i for i in intents.detect(q, False, "fr") if i.tool == "find_places" and i.args), None)
    if got is None:
        return False
    want = MAP_ARGS.get(q)
    return want is None or (got.args.get("query"), got.args.get("near")) == want


def company_fx_started(q: str) -> bool:
    got = next((i for i in intents.detect(q, False, "fr") if i.tool in ("find_company", "convert_currency")), None)
    if got is None or not got.args:
        return False
    want = FX_ARGS.get(q)
    return want is None or (got.args.get("from"), got.args.get("to")) == want


def company_fx_touched(q: str) -> bool:
    return any(i.tool in ("find_company", "convert_currency") for i in intents.detect(q, False, "fr"))


def event_card(q: str) -> bool:
    card = event_widget(q, NOW, detect_lang(q))
    if card is None:
        return False
    want = EVENT_SLOTS.get(q)
    got = when.event_ask(q, NOW, detect_lang(q)) or when.parse(q, NOW, detect_lang(q))
    return want is None or (got is not None and f"{got['start']:%Y-%m-%d %H:%M}" == want and not got["all_day"])


def agent_on(q: str) -> bool:
    return bool(crew.decide(q, mode="auto", lang="fr").recipe)


_CHART_HISTORY = [
    {"role": "user", "content": "le CA par trimestre"},
    {"role": "assistant", "content": "Voilà.\n\n[Mémo de ce tour — graphique affiché : « CA » (bar) colonnes T / CA — "
     "T1 120 ; T2 135 ; T3 150]"},
]  # fmt: skip
_CHART2_HISTORY = [
    {"role": "user", "content": "graphique des ventes 2025 par trimestre avec l'objectif"},
    {"role": "assistant", "content": "Voici le graphique des ventes 2025.\n\n[Mémo de ce tour — outils : make_chart "
     "« Ventes 2025 » | graphique affiché : « Ventes 2025 » (bar, k€) colonnes Trimestre / Ventes / Objectif — "
     "T1 120/100 ; T2 135/130 ; T3 150/140 ; T4 170/160]"},
]  # fmt: skip


def _follow(prev, q):
    """What a follow-up starts: ("chart", type) | ("clock", [cities]) | (tool, args) | None."""
    if prev == _CHART:
        rows = figures_in(_previous_answer(_CHART_HISTORY))
        edit = followup.chart_edit(q)
        if edit is not None and rows:
            got = followup.apply_chart_edit({"title": "CA", "type": "bar", "columns": ["T", "CA"], "rows": rows[1]}, edit)
            if got is None:
                return None
            if edit["op"] == "title":
                return ("chart_edit", got["title"])
            return ("chart_edit", got["columns"] if edit["op"] == "series" else [r[0] for r in got["rows"]])
        if not followup.chart_retype(q):
            return None
        return ("chart", chart_call(q, rows, "fr")["type"]) if rows else None
    if prev == _CHART2:
        if not followup.chart_retype(q):
            return None
        c = retyped_chart(_CHART2_HISTORY, q)  # the agent's own path
        if not c:
            return None
        return ("chart", c["type"], c["title"], c.get("unit", ""), tuple(c["columns"]), len(c["rows"]))
    if intents.detect(q, False, "fr") and any(i.args for i in intents.detect(q, False, "fr")):
        return None  # a complete ask of its own is read as itself
    got = followup.resolve(q, prev, "fr")
    if got is None:
        return None
    if got.tool == "clock":
        found = clock.detect(got.args["text"])
        return ("clock", [c["fr"] for c in found["cities"]]) if found else None
    return (got.tool, got.args)


# an edit of the mail just drafted: the draft's body is in the history the model sees, draft_email stays offered,
# and no widget or chart is started in its place (exchanges 02/12/2026: the memo kept only the subject)
DRAFT_EDIT_YES = [
    "Rends ce mail plus court.",
    "Rends ce mail plus formel.",
    "Traduis ce mail en anglais.",
    "plus court",
    "traduis-le en anglais",
    "plus formel stp",
    "ajoute que le pot est offert par l'équipe",
    "enlève la dernière phrase",
    "tutoie plutôt",
    "Raccourcis ta réponse précédente.",
    "Make this e-mail shorter.",
    "Translate this e-mail into French.",
]
_DRAFT = {"to": ["equipe@exemple.fr"], "subject": "Pot de départ de Claire",
          "body": "Bonjour à tous,\n\nJe vous invite au pot de départ de Claire vendredi à 18 h.\n\nMarc"}  # fmt: skip


def draft_carried(q: str) -> bool:
    from birds.harness.history import memo, window

    m = memo("fr", [{"tool": "draft_email", "arguments": {"subject": _DRAFT["subject"]}}], [], [], _DRAFT)
    history = [{"role": "user", "content": "Écris un mail à equipe@exemple.fr pour le pot de départ de Claire"},
               {"role": "assistant", "content": "Le mail est prêt à relire.", "memo": m}]  # fmt: skip
    msgs, _, _ = window(history, 4000)
    seen = "Je vous invite au pot de départ de Claire vendredi à 18 h." in msgs[-1]["content"]
    hijack = any(i.args for i in intents.detect(q, False, "fr")) or followup.resolve(q, followup.previous(msgs), "fr")
    return seen and "draft_email" not in route(q) and not hijack and not followup.chart_retype(q)


# an edit of the draft shown said without the word « mail » (owner's report 04/12/2026: « fais-lui une blague » made
# no draft): draft_email stays offered, the body is carried, no widget starts, and the parsers' hint to the router is
# « edit » (the router's own answer decides live). The negatives are for the user, not the mail: no « edit » hint.
DRAFT_EDIT_NO_MAIL_WORD = [
    "fais lui une blague",
    "dis-lui aussi qu'il faudra apporter des pains au chocolat",
    "ajoute une blague",
    "tutoie-le",
    "signe Marc",
    "mets-le au vouvoiement",
    "ajoute un créneau à 14 h",
    "add a joke",
    "tell him to bring croissants",
    "rends-le plus formel",
    "traduis-le en anglais",
    "souhaite-lui un bon anniversaire",
    "enlève la dernière phrase",
    "make it shorter",
    "also tell her I'll be late",
    "rajoute un PS",
    "demande-lui s'il est dispo",
]
DRAFT_EDIT_NO_MAIL_WORD_NO = [
    "raconte-moi une blague",
    "quelle heure est-il à Tokyo ?",
    "merci !",
    "tell me a joke",
    # review 04/12/2026: none of these changes the draft (nothing is sent either way)
    "envoie-lui",
    "Envoie-le-lui maintenant",
    "transmets-lui le mail",
    "Add 3 and 4",
    "Parle-moi de lui : qui est Victor Hugo ?",
    "tell me about them",
    "Traduis cette phrase en anglais : bonjour",
    "Change de sujet : parle-moi de Rome",
    "Peux-tu me donner la météo à Paris et mettre un rappel",
    "Que lui répondre ?",
    "Sign up for newsletter: what is it?",
    "Écris un nouveau mail pour annoncer la réunion",
    "ajoute un créneau à mon agenda",
    "mets-moi un rappel demain",
    "start a new email to Bob",
]


def draft_edit_hinted(q: str) -> bool:
    from birds.harness import turnchecks

    return draft_carried(q) and turnchecks.draft_edit_hint(q) == "edit"


def followup_ok(item) -> bool:
    prev, q, want = item
    return _follow(prev, q) == want


def followup_touched(item) -> bool:
    prev, q = item[:2]
    return _follow(prev, q) is not None


def images_ok(q) -> bool:
    text, subject = q if isinstance(q, tuple) else (q, None)
    got = intents.images(text)
    return bool(got) and (subject is None or got.args["query"] == subject)


def _started(q: str, family: str) -> bool:
    if family == "clock":
        found = clock.detect(q)
        return bool(found and found["cities"])
    if family == "event":
        return event_widget(q, NOW, detect_lang(q)) is not None
    if family == "chart":
        return chart_offered(q) and chart_ask(q) and figures_in(q) is not None
    return any(i.tool == family and i.args for i in intents.detect(q, False, "fr"))


def realistic_ok(item) -> bool:
    return _started(*item)


def anything(q: str) -> bool:
    """Any rich content at all: an intent (even only offered), a clock, an event card, a chart offer, pictures."""
    return bool(intents.detect(q, False, "fr") or clock.detect(q) or event_widget(q, NOW, detect_lang(q))
                or chart_offered(q) or intents.images(q))  # fmt: skip


def study_routed(q: str) -> bool:
    flipped = {**crew.RECIPES, "doc_research": {**crew.RECIPES["doc_research"], "auto": True}}
    return (
        crew.decide(q, mode="on").recipe == "doc_research" and crew.decide(q, recipes=flipped).recipe == "doc_research"
    )


def study_touched(q: str) -> bool:
    flipped = {**crew.RECIPES, "doc_research": {**crew.RECIPES["doc_research"], "auto": True}}
    return crew.decide(q, mode="on").recipe == "doc_research" or bool(crew.decide(q, recipes=flipped).recipe)


def canvas_opened(item) -> bool:
    q, kind = item
    return canvas_intents.ask(q) == kind


def canvas_touched(q) -> bool:
    return bool(canvas_intents.ask(q))


# ---------------------------------------------------------------- quick actions (birds/web/static/quick-actions.js)
# Each template of the one catalogue (starter cards, « / », « + Outils ») must start the module it promises, in FR and
# EN, read from i18n.js itself so a reworded template is measured at once; plus the same asks made one's own (a site
# for a business in a town is a page to build, never a map lookup).
def _quick_templates() -> list[tuple[str, str]]:
    src = (Path(__file__).resolve().parents[1] / "birds" / "web" / "static" / "i18n.js").read_text(encoding="utf-8")
    en_at = src.index("  en: {")
    out = []
    for part in (src[:en_at], src[en_at:]):
        for key, text in re.findall(r'"qa\.(\w+)\.tpl": "((?:[^"\\]|\\.)*)"', part):
            out.append((key, text.replace('\\"', '"')))
    return out


QUICK_YES = _quick_templates() + [
    ("site", "Crée un site vitrine pour mon cabinet d'avocats à Paris"),
    ("site", "Crée un mini-site pour le restaurant Chez Paul à Bordeaux"),
    ("site", "Fais une landing page pour une salle de sport à Nantes"),
    ("site", "Build a small website for a florist in Marseille"),
    ("code", "Écris une fonction JavaScript qui formate un numéro de téléphone"),
    ("deck", "Prépare une présentation de 5 diapositives sur le bilan RSE"),
    ("doc", "Rédige une note de cadrage pour le déménagement des bureaux de Lille"),
    # the home screen's examples before 02/12/2026 (the user's own subject, no public source): still their module
    ("site", "Crée un mini-site vitrine pour ma boulangerie à Lyon"),
    ("site", "Build a small website for my bakery in Lyon"),
    ("deck", "Prépare une présentation de 5 diapositives sur le bilan du trimestre"),
    ("doc", "Rédige une note de cadrage pour le projet CRM de l'équipe commerciale"),
    ("chart", "Fais un graphique : ventes par trimestre, T1 120, T2 150, T3 170, T4 210"),
    ("chart", "Make a chart of sales per quarter: Q1 120, Q2 150, Q3 170, Q4 210"),
    ("web", "Cherche sur le web et cite tes sources : les aides à la rénovation énergétique en 2026"),
    ("web", "Search the web and cite your sources: energy renovation grants in 2026"),
    # the same public-source examples made one's own (02/12/2026): another figure, another subject, another series
    ("search", "Qui était Victor Hugo ?"),
    ("search", "Qui fut Jeanne d'Arc ?"),
    ("search", "Who was Napoleon?"),
    ("site", "Crée un mini-site sur les phares de Bretagne"),
    ("deck", "Fais une présentation sur le château de Versailles"),
    ("chart", "Graphique du chômage en Italie depuis 2012"),
    ("chart", "Graphique du chômage en France et en Allemagne depuis 2015"),
    ("chart", "Chart unemployment in France and Germany since 2015"),
]


def quick_ok(item) -> bool:
    """The module the action promises, and nothing else in its way."""
    key, q = item
    lang = detect_lang(q)
    found = intents.detect(q, False, lang)
    started = {i.tool for i in found if i.args}
    kind = canvas_intents.ask(q)
    if key == "site":
        return kind == "code" and not started  # a page to build: no map, no forecast pre-called
    if key == "code":
        return kind in (None, "code") and not started  # code in the chat (a function) or the code canvas
    if key in ("deck", "doc"):
        return kind == key
    if key == "cr":
        return kind == "doc"
    if key == "chart":  # the user's figures (make_chart), or an official series (get_statistics: Eurostat, INSEE)
        return _started(q, "chart") or _regex_calls(q).get("get_statistics") is not None
    if key == "map":
        return "find_places" in started
    if key == "brief":  # the morning brief (scripts/bench_brief.py)
        return bench_brief.started((q, {"day": "today", "place": "Lyon"}))
    if key == "weather":
        return "get_weather" in started
    if key == "recipe":  # the recipe card (find_recipe): the dish in the person's words
        return bool((_regex_calls(q).get("find_recipe") or {}).get("query"))
    if key == "mail":
        return kind is None and not started and "draft_email" not in route(q)
    if key == "search":  # a figure of history, a place: the Wikipedia card (lookup_entity), never the open web
        return kind is None and not started and _regex_calls(q).get("lookup_entity") is not None
    if key == "web":
        return kind is None and not started and "web_search" not in route(q)
    if key == "sheet":  # « Tableur », the file attached: the workbook module's audit (its turn comes before the canvas)
        return not started and bench_workbook.started((q, "audit"))
    return False


def _regex_calls(q: str) -> dict:
    """The parsers' prefilled calls (router.regex_decision), by tool."""
    from birds.harness import router

    return {c.tool: c.args for c in router.regex_decision(q).modules}


def canvas_edited(item) -> bool:
    q, shown = item
    return canvas_intents.edit_ask(q, "deck", shown=shown)


def canvas_designed(item) -> bool:
    q, kind = item
    return canvas_intents.design_hint(q, kind)


def calc_value(item) -> bool:
    """The calculator card fired and its exact facts contain the expected figure (NO items: it did not fire)."""
    from birds.harness import calc

    q, lang, want = (*item, None) if len(item) == 2 else item
    w, facts = calc.facts_for(q, lang)
    return bool(w) and (want is None or want in facts)


def card_kind(q):
    """The parsers' hint for the small modules (router.regex_decision), with the data there."""
    from birds.harness import router

    q, kind = q if isinstance(q, tuple) else (q, None)
    got = router.regex_decision(q).get("card")
    return bool(got) and (kind is None or got.args["kind"] == kind)


# ---------------------------------------------------------------- data analysis: questions about an attached table
# (birds/harness/analysis): YES must become a query the harness computes, NO must be left to the model
DATA_YES = [
    ("quel est le CA moyen par mois ?", "aggregate"),
    ("top 5 des produits", "aggregate"),
    ("compare 2024 et 2025", "compare"),
    ("répartition du CA par région", "aggregate"),
    ("combien de clients ?", "aggregate"),
    ("corrélation entre prix et quantité", "corr"),
    ("évolution des ventes", "aggregate"),
    ("quel est le meilleur commercial ?", "aggregate"),
    ("les 3 produits les moins vendus", "aggregate"),
    ("CA par trimestre", "aggregate"),
    ("nombre de commandes par région", "aggregate"),
    ("CA de 2025 par rapport à 2024", "compare"),
    ("distribution du CA", "describe"),
    ("total des ventes dans l'Est", "aggregate"),
    ("average revenue per month", "aggregate"),
    ("top 10 clients by revenue", "aggregate"),
    ("quantité médiane par produit", "aggregate"),
    ("calcule le CA total de 2024", "aggregate"),
]
DATA_NO = [
    "résume ce fichier",
    "traduis ce tableau en anglais",
    "rédige un mail à Paul avec ces chiffres",
    "bonjour",
    "explique-moi ce que contient le fichier",
    "corrige les fautes du document",
]
# the table came with an EARLIER message (the app re-sends it each turn): only a turn about it is computed on
DATA_EARLIER_YES = [
    "quel est le CA moyen par mois ?",
    "top 3 des clients",
    "et par région ?",
    "combien de commandes en 2025 ?",
    "compare 2024 et 2025",
    "total des ventes dans l'Est",
    "how many rows are in the file?",
    "average discount by product",
]
DATA_EARLIER_NO = [
    "Quelle est la population de Canberra ?",
    "Combien font 17 x 23 ?",
    "Quel temps fera-t-il demain à Lyon ?",
    "Combien coûte un abonnement Bird ?",
    "What is the total population of France?",
    "Quelle est la meilleure façon de présenter ce fichier à mon chef ?",
    "Combien de jours de congés me reste-t-il ?",
    "Écris un mail pour inviter l'équipe à la réunion de lundi",
    "quel est le meilleur restaurant de Lyon ?",
    "how many days until Christmas?",
    "quelle heure est-il à Tokyo ?",
    "combien de temps pour aller à Marseille en train ?",
]
_FRAME = None


def _data_frame():
    global _FRAME
    if _FRAME is None:
        from birds.harness.analysis.profile import frame_of
        from birds.harness.analysis.table import read_table

        _FRAME = frame_of(
            read_table(Path(__file__).resolve().parents[1] / "tests" / "fixtures" / "data" / "ventes.csv")
        )
    return _FRAME


def data_planned(item) -> bool:
    from birds.harness.analysis import plan_question

    q, op = item if isinstance(item, tuple) else (item, None)
    plan = plan_question(_data_frame(), q)
    return plan is not None and (op is None or plan["query"]["op"] == op)


def _data_earlier(q: str):
    from birds.harness.analysis import hooks

    return hooks.prepare(Path(__file__).resolve().parents[1] / "tests" / "fixtures" / "data", ["ventes.csv"], q,
                         fresh=[])  # fmt: skip


def data_earlier(q: str) -> bool:
    prep = _data_earlier(q)
    return prep is not None and prep.result is not None


def data_earlier_touched(q: str) -> bool:
    return _data_earlier(q) is not None  # a card, a note or a number check on an unrelated turn


def opendata_cross_no() -> list[str]:
    seen, out = set(), []
    lists = [OFFICE_NO, CHART_NO, CHART_NO2, CHART_HOWTO_NO, MAP_NO, MAP_NO2, WEATHER_NO, CLOCK_NO, COMPANY_FX_NO,
             EVENT_NO, IMAGES_NO, AGENT_NO, OFFICE_AGENT_NO, STUDY_NO, CANVAS_NO, bench_maps.MAPS_OFFICE_NO,
             bench_maps.MAPS_HELDOUT_NO, CARD_NO, DATA_NO, DATA_EARLIER_NO]  # fmt: skip
    for q in (q for lst in lists for q in lst):
        if isinstance(q, str) and q not in seen:
            seen.add(q)
            out.append(q)
    return out


def plot_not_chart(item) -> bool:
    """A formula to draw goes to the scientific grapher alone: the parsers' decision holds plot_function with the
    expected arguments and no make_chart (the data chart)."""
    from birds.harness import router

    q, want = item
    d = router.regex_decision(q, lang=bench_plot._lang(q))
    c = d.get("plot_function")
    return c is not None and d.get("make_chart") is None and bench_plot.args_match(c.args, want)


def plot_cross_no() -> list[str]:
    """Every "no" of the other families and every data chart asked (make_chart, statistics, markets): no graph."""
    out = opendata_cross_no()
    seen = set(out)
    for q in CHART_YES + CHART_YES2 + bench_opendata.OPENDATA_NO + bench_finance.FINANCE_NO + [
        q for q, _ in bench_finance.FINANCE_YES
    ]:
        if isinstance(q, str) and q not in seen:
            seen.add(q)
            out.append(q)
    return out


def chart_edits_cross_no() -> list[str]:
    """Every "no" of the other families and their own asks (weather, places, cards, open data, maps…), minus the
    chart asks and the edits of an open document (scripts/bench_charts.cross_no)."""
    own = [q if isinstance(q, str) else q[0] for lst in (
        WEATHER_YES, CLOCK_YES, MAP_YES, MAP_YES2, COMPANY_FX_YES, EVENT_YES, IMAGES_YES, CARD_YES, STUDY_YES,
        OFFICE_AGENT_YES, AGENT_YES, bench_route.ROUTE_YES, bench_identifier.IDENT_YES, bench_plot.PLOT_YES,
        [q for q, _ in bench_finance.FINANCE_YES]) for q in lst]  # fmt: skip
    canvas_edits = [q if isinstance(q, str) else q[0] for q in CANVAS_EDIT_YES + CANVAS_EDIT_NO + CANVAS_DESIGN_YES]
    return bench_charts.cross_no(brief_cross_no() + own, CHART_YES + CHART_YES2 + canvas_edits)


def brief_cross_no() -> list[str]:
    """Every "no" of the other families, and their own asks (a forecast, a holiday, a quote, a route): no brief."""
    out = plot_cross_no()
    seen = set(out)
    extra = [q if isinstance(q, str) else q[0] for q in WEATHER_YES + bench_route.ROUTE_YES + bench_identifier.IDENT_YES
             + bench_plot.PLOT_YES + bench_route.ROUTE_NO + bench_identifier.IDENT_NO + bench_plot.PLOT_NO]  # fmt: skip
    for q in extra:
        if isinstance(q, str) and q not in seen:
            seen.add(q)
            out.append(q)
    return out


def about_cross_no() -> list[str]:
    """Every "no" and every ask of the other families (a forecast, a holiday, a person's card, a route…): never
    Bird's own card."""
    out = brief_cross_no()
    seen = set(out)
    extra = [q if isinstance(q, str) else q[0] for q in bench_opendata.OPENDATA_YES + bench_opendata.OPENDATA_NO
             + bench_finance.FINANCE_YES + bench_finance.FINANCE_NO + bench_water.WATER_YES + bench_water.WATER_NO
             + bench_brief.BRIEF_YES + bench_brief.BRIEF_NO + bench_energy.ENERGY_YES + bench_energy.ENERGY_NO]  # fmt: skip
    for q in extra:
        if isinstance(q, str) and q not in seen and q not in bench_about.OTHER_FAMILIES_YES:
            seen.add(q)
            out.append(q)
    return out


def energy_cross_no() -> list[str]:
    """Every "no" and every ask of the other families, Bird's own facts included: never the energy card."""
    mine = {q for q, _ in bench_energy.ENERGY_YES} | set(bench_energy.ENERGY_NO)
    out, seen = [], set()
    for q in about_cross_no() + [x if isinstance(x, str) else x[0] for x in bench_about.ABOUT_YES + bench_about.ABOUT_NO]:
        if isinstance(q, str) and q not in seen and q not in mine and q not in bench_energy.OTHER_FAMILIES_YES:
            seen.add(q)
            out.append(q)
    return out
def demarches_cross_no() -> list[str]:
    """Every "no" and every ask of the other families (a holiday, a forecast, a person's card, a route, tap water, a
    brief…): never a Service-Public fiche."""
    out = [q for q in about_cross_no() if q not in bench_demarches.OTHER_FAMILIES_YES]
    seen = set(out)
    extra = [q if isinstance(q, str) else q[0] for q in bench_route.ROUTE_YES + bench_route.ROUTE_NO
             + bench_identifier.IDENT_YES + bench_identifier.IDENT_NO + bench_about.ABOUT_YES + bench_about.ABOUT_NO]
    for q in extra:
        if isinstance(q, str) and q not in seen and q not in bench_demarches.OTHER_FAMILIES_YES:
            seen.add(q)
            out.append(q)
    return out


def recipes_cross_no() -> list[str]:
    """Every "no" and every ask of the other families (a forecast, a holiday, a fiche, a route, a drawing, a
    brief…): never a recipe card."""
    out = [q for q in demarches_cross_no() if q not in bench_recipes.OTHER_FAMILIES_YES]
    seen = set(out)
    extra = [q if isinstance(q, str) else q[0] for q in bench_demarches.DEMARCHE_YES + bench_demarches.DEMARCHE_NO
             + bench_draw.DRAW_YES + bench_draw.DRAW_NO + bench_energy.ENERGY_YES + bench_energy.ENERGY_NO]  # fmt: skip
    for q in extra:
        if isinstance(q, str) and q not in seen and q not in bench_recipes.OTHER_FAMILIES_YES:
            seen.add(q)
            out.append(q)
    return out


def air_cross_no() -> list[str]:
    """Every "no" and every ask of the other families (a forecast, tap water, a route, a recipe, known risks…):
    never the air card."""
    out = [q for q in recipes_cross_no() if q not in bench_air.OTHER_FAMILIES_YES]
    seen = set(out)
    extra = [q if isinstance(q, str) else q[0] for q in bench_recipes.RECIPE_YES + bench_recipes.RECIPE_NO
             + bench_risks.RISKS_YES + bench_risks.RISKS_NO]  # fmt: skip
    for q in extra:
        if isinstance(q, str) and q not in seen and q not in bench_air.OTHER_FAMILIES_YES:
            seen.add(q)
            out.append(q)
    return out


def risks_cross_no() -> list[str]:
    """Every "no" and every ask of the other families (a forecast, tap water, a route, a recipe, the air…): never
    the risks card."""
    out = [q for q in recipes_cross_no() if q not in bench_risks.OTHER_FAMILIES_YES]
    seen = set(out)
    extra = [q if isinstance(q, str) else q[0] for q in bench_recipes.RECIPE_YES + bench_recipes.RECIPE_NO
             + bench_air.AIR_YES + bench_air.AIR_NO]  # fmt: skip
    for q in extra:
        if isinstance(q, str) and q not in seen and q not in bench_risks.OTHER_FAMILIES_YES:
            seen.add(q)
            out.append(q)
    return out


def directory_cross_no(mine) -> list[str]:
    """Every "no" and every ask of the other families (energy labels, medicines, risks, the air, a recipe, and the
    other of the two families of 09/12/2026, fuel prices and schools): never the fuel card, never the schools card."""
    out = [q for q in labels_cross_no(bench_dpe) if q not in mine.OTHER_FAMILIES_YES]
    seen = set(out)
    theirs = (bench_schools.SCHOOL_YES + bench_schools.SCHOOL_NO + bench_schools.SCHOOL_PARSER_NO
              if mine is bench_fuel else bench_fuel.FUEL_YES + bench_fuel.FUEL_NO + bench_fuel.FUEL_PARSER_NO)
    extra = [q if isinstance(q, str) else q[0] for q in bench_dpe.DPE_YES + bench_dpe.DPE_NO + theirs]
    for q in extra:
        if q not in seen and q not in mine.OTHER_FAMILIES_YES:
            seen.add(q)
            out.append(q)
    return out


def labels_cross_no(mine) -> list[str]:
    """Every "no" and every ask of the other families (risks, the air, a recipe, the grid's mix, and the other of the
    two families of 09/12/2026): never the energy-label card, never the medicine card."""
    other = bench_medicine if mine is bench_dpe else bench_dpe
    out = [q for q in risks_cross_no() if q not in mine.OTHER_FAMILIES_YES]
    seen = set(out)
    extra = [q if isinstance(q, str) else q[0] for q in bench_risks.RISKS_YES + bench_risks.RISKS_NO
             + (bench_medicine.MED_YES + bench_medicine.MED_NO + bench_medicine.MED_ADVICE_NAMED
                if other is bench_medicine else bench_dpe.DPE_YES + bench_dpe.DPE_NO)]  # fmt: skip
    for q in extra:
        if isinstance(q, str) and q not in seen and q not in mine.OTHER_FAMILIES_YES:
            seen.add(q)
            out.append(q)
    return out


DIAGRAM_ASKS = {q for q, _ in bench_diagram.DIAGRAM_YES}  # a diagram asked in another family's "no"
QR_ASKS = {q for q, _ in bench_qr.QR_YES}
DRAW_ASKS = {q for q, _ in bench_draw.DRAW_YES}
CONNECT_ASKS = {q for q, _, _ in bench_connectors.CONNECT_YES + bench_connectors.HELD_OUT_YES}  # a drawing asked in another family's "no" (« dessine-moi un mouton »)


def draw_alone(item) -> bool:
    """A drawing asked goes to the drawing tool alone: the parsers' decision holds draw_scene and no other module
    (no pictures from the web, no chart, no map)."""
    from birds.harness import router

    q = item[0]
    return router.regex_decision(q, lang=bench_draw._lang(q)).tools() == ["draw_scene"]


def draw_cross_no() -> list[str]:
    """Every "no" and every ask of the other families (a formula, a chart, a canvas page or diagram, a map): no
    drawing card."""
    out = about_cross_no()
    seen = set(out)
    extra = [q if isinstance(q, str) else q[0] for q in bench_plot.PLOT_YES + CHART_YES + CHART_YES2 + CANVAS_YES
             + bench_about.ABOUT_YES + bench_person.PRIVATE_YES]  # fmt: skip
    for q in extra:
        if isinstance(q, str) and q not in seen:
            seen.add(q)
            out.append(q)
    return out


def tools_cross_no(mine: set[str]) -> list[str]:
    """Every "no" and every ask of the other families (a drawing, a chart, a formula, a canvas page, a map, the
    other of the two office tools of 10/12/2026): never a diagram card, never a QR code card."""
    out, seen = [], set(mine)
    extra = [q if isinstance(q, str) else q[0] for q in draw_cross_no() + bench_draw.DRAW_YES + bench_draw.DRAW_NO
             + bench_diagram.DIAGRAM_YES + bench_diagram.DIAGRAM_NO + bench_qr.QR_YES + bench_qr.QR_NO
             + bench_identifier.IDENT_YES + bench_identifier.IDENT_NO]  # fmt: skip
    for q in extra:
        if isinstance(q, str) and q not in seen:
            seen.add(q)
            out.append(q)
    return out


def bench(name: str, yes: list[str], no: list[str], fn, touched=None) -> tuple[int, int]:
    miss = [q for q in yes if not fn(q)]
    false = [q for q in no if (touched or fn)(q)]
    for q in miss:
        print(f"  MISS  [{name}] " + str(q).replace("\n", " / "))
    for q in false:
        print(f"  FALSE [{name}] " + str(q).replace("\n", " / "))
    ok = len(yes) - len(miss) + len(no) - len(false)
    print(f"{name}: {ok}/{len(yes) + len(no)}  (missed {len(miss)}/{len(yes)}, false {len(false)}/{len(no)})")
    return ok, len(yes) + len(no)


# ---- the harness's own checks (harness pass 02/12/2026, birds/harness/turnchecks.py): a reminder is sent only when
# it can make the answer better; each "no" is a correct first answer seen sent back live
PROMISE_YES = [  # (answer, request): work the model could do now, announced and not done
    ("Je reviens sur l'image pour récupérer les totaux.", "Il manque les totaux"),
    ("Je vais vérifier les chiffres de la facture.", "vérifie la facture jointe"),
    ("Let me check the file again.", "the totals are missing from my file"),
    ("Je m'en occupe.", "Fais le total de ces dépenses : 12, 40, 18"),
]
PROMISE_NO = [  # conditional offers: the work waits on the user
    ("Je suis là. Dites-moi ce qu'il faut faire et je m'en occupe.", "j'ai besoin d'aide"),
    ("Dites-moi ce dont vous avez besoin et je m'en occupe.", "aide-moi"),
    ("Tell me what you need and I'll take care of it.", "help"),
    ("Envoyez-moi le fichier et je vais le lire.", "tu peux lire un fichier ?"),
    ("Je m'en occupe dès que vous me donnez le sujet.", "aide-moi"),
]
CHART_CAPABILITY_NO = [  # a question about the ability: never sent back to draw a chart (live 02/12/2026)
    "Can you make charts?", "Tu sais faire des graphiques ?", "tu peux faire des courbes ?",
    "Do you make bar charts?", "Est-ce que tu sais faire des camemberts ?", "Peux-tu créer des graphiques ?",
]  # fmt: skip
WEB_NEEDLESS_YES = [  # self-contained: a search the model still calls gets « not needed » (when the router agrees)
    "écris un haïku sur l'automne", "recette de crêpes pour 10 personnes", "propose 10 noms pour une boulangerie",
    "idées de dîner rapide", "donne-moi un exemple de JSON", "checklist pour un entretien d'embauche", "annule",
    "Compare ces 3 forfaits : A 10 €, B 15 €, C 20 €", "Résume ce texte : « Le projet avance bien, livraison en juin »",
]  # fmt: skip
WEB_NEEDLESS_NO = [  # a real lookup: never stopped
    "cherche une recette de crêpes", "trouve sur internet des idées de dîner", "une recette de crêpes avec sources",
    "qui est le président de la France", "prix du bitcoin", "météo demain à Lyon", "capitale de l'Australie ?",
    "les chiffres du chômage en 2025", "actualité de la semaine", "parle-moi de Marie Curie",
    "quel est le taux du livret A", "who won the match yesterday", "latest news about Mistral",
]  # fmt: skip
SMALL_TALK_YES = ["Bonjour, ça va ?", "hi", "merci !", "ok", "Merci beaucoup Bird !", "bonsoir", "thanks"]
SMALL_TALK_NO = ["Bonjour, peux-tu m'aider ?", "météo", "merci, et à Lyon ?", "ok 3 slides", "salut, météo à Paris",
                 "hello, make a deck about bees", "merci de résumer ce texte"]  # fmt: skip
SORT_YES = [  # (words, ascending)
    ("trie du plus grand au plus petit", False), ("trie du plus petit au plus grand", True),
    ("sort from largest to smallest", False), ("sort from smallest to largest", True),
    ("plutôt en barres, et trie du plus grand au plus petit", False), ("trie par ordre croissant", True),
]  # fmt: skip


# a sheet with no rows (live 04/12/2026: « fait un tableau des metriques d'entrainement et de leur interet » → an empty
# make_sheet): refused unless the person asked for a sheet to fill in themselves (tools/files.blank_sheet_asked)
BLANK_SHEET_YES = [
    "Fais-moi un tableur vide avec les colonnes Nom, Date, Montant", "un modèle de tableau à remplir pour les congés",
    "Crée un tableau vierge de suivi des candidatures", "make a blank spreadsheet with columns Name and Email",
    "an empty sheet I can fill in for the team rota", "prépare une grille à compléter pour l'inventaire",
    "un tableau de suivi à remplir par l'équipe", "a fill-in template for expenses",
]
BLANK_SHEET_NO = [
    "fait un tableau des metriques d'entrainement et de leur interet",
    "Fais un tableau des métriques d'entraînement du modèle", "tableau comparatif des méthodes agiles",
    "make a table of the main HTTP status codes and what they mean", "un tableau des avantages et inconvénients du vélo",
    "Fais un tableur de budget", "mets ces chiffres dans un tableur : T1 120, T2 135", "tableau des modèles de voitures "
    "électriques et de leur autonomie", "compare the data formats in a table", "un tableau des pays et de leur capitale",
    "fais-moi un modèle de budget prévisionnel", "a table of the planets and their moons",
]


def blank_sheet(q: str) -> bool:
    from birds.harness.tools.files import blank_sheet_asked

    return blank_sheet_asked(q)


def promise_fires(item) -> bool:
    from birds.harness import turnchecks
    from birds.harness.agent import _PROMISE

    answer, request = item
    return turnchecks.promise(answer, request, _PROMISE)


def web_needless(q: str) -> bool:
    from birds.harness import turnchecks

    return turnchecks.self_contained(q)


TASK_REFUSAL_YES = [  # the tool-free task itself refused: « no tool is needed, do it »
    ("Désolé, je ne peux pas traduire ce texte.", "Traduis en anglais : « Je serai en retard. »"),
    ("Je n'ai pas d'outil de traduction.", "Traduis ce mail en espagnol : « Bonjour Pablo »"),
    ("I'm sorry, I can't do that.", "Translate into French: « See you tomorrow »"),
    ("I'm unable to rephrase this.", "Rephrase more politely: « send me the report tonight »"),
    ("Je ne peux pas résumer ce texte.", "Résume ce texte : « Le projet avance, livraison en juin. »"),
]
TASK_REFUSAL_NO = [  # a refusal of a tool (chart, web, file) on a request that also writes: the tool reminder stays
    ("Je ne peux pas générer de graphique.", "Fais un graphique : T1 120, T2 135, et écris un commentaire"),
    ("Je ne peux pas accéder à internet.", "Cherche et résume les dernières actualités sur l'IA"),
    ("Je ne peux pas chercher sur internet.", "Rédige un mot pour la mairie de Lyon avec son adresse"),
    ("I can't browse the web.", "Search the latest news and summarise it"),
    ("Je ne peux pas traduire ça : c'est illégal.", "Traduis ce message de menace"),
    ("I can't do that.", "how do I pick a lock"),
]


TRANSLATE_ONLY_YES = [  # a plain translation: a draft_email call gets « no draft », never a card of the original text
    "Traduis en anglais : « Je serai en retard de dix minutes, désolé. »", "Translate into French: « See you tomorrow »",
    "traduis « bonne année » en espagnol", "translate 'merci beaucoup' to English", "Traduction en anglais de « bonjour »",
]
TRANSLATE_ONLY_NO = [  # a mail to translate, or a draft just made: the draft card is the answer
    "Traduis ce mail en anglais : « Bonjour Paul, je serai absent vendredi. »", "translate this email into French",
    "Écris un mail à Paul pour dire que je serai en retard", "traduis ce message pour mon client anglais",
    "Rédige une lettre et traduis-la en anglais",
]


def translate_only(q: str) -> bool:
    from birds.harness import turnchecks

    return turnchecks.translate_only(q)


def task_refused(item) -> bool:
    from birds.harness import refusal

    answer, request = item
    return refusal.refuses_task(answer, request)


def small_talk(q: str) -> bool:
    from birds.harness import turnchecks

    return turnchecks.small_talk(q)


def sort_right(item) -> bool:
    from birds.harness import chartedit

    words, asc = item
    return chartedit.ascending(words) is asc


# a deck or a document made FROM pasted text (audit 04/12/2026): the text after « à partir de ce texte : » is the
# content, never an edit of the open deliverable nor a module request (router.own_words); real edits stay edits
PASTED_CONTENT_YES = [
    "Fais une présentation à partir de ce texte : Le télétravail a progressé de 30 % en 2024. Il faut ajouter des "
    "outils de visio et modifier l'organisation des réunions.",
    "Rédige un document à partir de ces notes : ventes T1 120, T2 140 ; ajouter un graphique au rapport du comité",
    "Crée des diapos à partir de mon brouillon : la météo à Lyon a retardé le chantier, change le planning",
    "Fais un compte rendu sur la base de ce mail : bonjour, peux-tu ajouter la carte de Paris au dossier ?",
    "Make a deck from these notes: sales grew 12% in Q2, add a slide about hiring and update the roadmap",
    "Write a report based on this text: the board wants to replace the logo and change the colors by May",
]
PASTED_CONTENT_NO = [
    "ajoute une diapo sur les outils de visio",
    "modifie le titre de la diapo 3",
    "à partir de la diapo 3, mets les points en deux colonnes",
    "fais un graphique à partir de ces données : 120, 140, 160, 180",
    "Fais une présentation sur le télétravail",
    "add a slide about hiring",
]


def pasted_content(q: str) -> bool:
    from birds.harness import router

    own = router.own_words(q)
    return own is not None and ":" not in own and len(own) < len(q) // 2


if __name__ == "__main__":
    total = [0, 0]
    for args in (
        ("charts", CHART_YES, CHART_NO, chart_offered),
        ("maps", MAP_YES, MAP_NO, map_detected),
        ("weather", WEATHER_YES, WEATHER_NO, weather_called),
        ("clock", CLOCK_YES, CLOCK_NO, clock_shown),
        ("agent", AGENT_YES, AGENT_NO, agent_on),
        ("charts+", CHART_YES2, CHART_NO2, lambda q: chart_offered(q) and chart_drawn(q), chart_touched),
        ("maps+", MAP_YES2, MAP_NO2, map_started, map_detected),
        ("company_fx", COMPANY_FX_YES, COMPANY_FX_NO, company_fx_started, company_fx_touched),
        ("events", EVENT_YES, EVENT_NO, event_card),
        ("office_agent", OFFICE_AGENT_YES, OFFICE_AGENT_NO, agent_on),
        ("followups", FOLLOWUP_YES, FOLLOWUP_NO, followup_ok, followup_touched),
        ("draft_edits", DRAFT_EDIT_YES, [], draft_carried),
        ("draft_edit_no_mail_word", DRAFT_EDIT_NO_MAIL_WORD, DRAFT_EDIT_NO_MAIL_WORD_NO, draft_edit_hinted),
        ("images", IMAGES_YES, IMAGES_NO, images_ok),
        ("realistic", REALISTIC_YES, OFFICE_NO, realistic_ok, anything),
        ("chart_howto", [], CHART_HOWTO_NO, chart_touched),
        ("agent_study", STUDY_YES, STUDY_NO, study_routed, study_touched),
        ("maps_real", bench_maps.MAPS_REAL, bench_maps.MAPS_OFFICE_NO, bench_maps.correct, bench_maps.detected),
        ("maps_heldout", bench_maps.MAPS_HELDOUT, bench_maps.MAPS_HELDOUT_NO, bench_maps.correct, bench_maps.detected),
        (
            "maps_category",
            [(q, k, n, m) for q, k, n, m in bench_maps.MAPS_CATEGORY],
            bench_maps.MAPS_CATEGORY_NO,
            bench_maps.category_ok,
            bench_maps.category_touched,
        ),
        # « il me faut une pizza » (owner's report 02/12/2026): « près de moi » asks for a place; the food itself never
        # reaches the map, neither from the parsers nor from a router lookup (its veto)
        ("maps_food", bench_maps.FOOD_ASK, bench_maps.PLACES_FOOD_NO, bench_maps.correct, bench_maps.food_touched),
        ("canvas", CANVAS_YES + CANVAS_CODE_FROM_OFFICE, CANVAS_NO + CANVAS_OFFICE_NO, canvas_opened, canvas_touched),
        ("canvas_edit", CANVAS_EDIT_YES, CANVAS_EDIT_NO, canvas_edited),
        ("canvas_design", CANVAS_DESIGN_YES, CANVAS_DESIGN_NO, canvas_designed),
        ("canvas_design_plan", CANVAS_DESIGN_PLAN_YES, CANVAS_DESIGN_PLAN_NO, canvas_design_applied),
        # follow-ups on an open page, document or deck (owner's report 29/11/2026): edit it, never the team
        ("canvas_followups", bench_canvas_followups.FOLLOWUPS, [], bench_canvas_followups.followup_ok),
        ("canvas_ranges", bench_canvas_followups.RANGES, [], bench_canvas_followups.range_ok),
        ("canvas_replay", [tuple(bench_canvas_followups.REPLAY)], [], bench_canvas_followups.replay_ok),
        ("doc_followups", bench_doc_followups.CASES, [], bench_doc_followups.case_ok),
        # ✦ on a block, moves, typed undo, layout words never a picture ask (review of 02/12/2026)
        ("canvas_target", bench_canvas_edit_pass.TARGET, [], bench_canvas_edit_pass.target_ok),
        ("canvas_moves", bench_canvas_edit_pass.MOVES, [], bench_canvas_edit_pass.move_ok),
        ("canvas_restore", bench_canvas_edit_pass.RESTORE_YES, bench_canvas_edit_pass.RESTORE_NO,
         bench_canvas_edit_pass.restore_ok, bench_canvas_edit_pass.restore_touched),
        ("canvas_layout_words", [], bench_canvas_edit_pass.LAYOUT_WORDS_NO, bench_canvas_edit_pass.layout_touched),
        # numbered edits read and said as shown: the cover is slide 1 (audit 03/12/2026)
        ("canvas_slide_numbers", bench_slide_numbers.CASES, [], bench_slide_numbers.case_ok),
        # contre-revue 03/12/2026: « déplace le rendez-vous de la 2 à la 4 » never moves the slides; a picture's
        # treatment never the accent colour; « par celle de la diapo 3 » copies it; no article searched; no-op moves
        ("canvas_move_objects", bench_canvas_leftovers.MOVE_YES, bench_canvas_leftovers.MOVE_NO,
         bench_canvas_leftovers.move_ok, bench_canvas_leftovers.move_touched),
        ("canvas_picture_treat", bench_canvas_leftovers.TREAT, bench_canvas_leftovers.TREAT_NO,
         bench_canvas_leftovers.treat_ok, bench_canvas_leftovers.treat_touched),
        ("canvas_picture_copy", bench_canvas_leftovers.COPY, [], bench_canvas_leftovers.copy_ok),
        ("canvas_picture_query", bench_canvas_leftovers.QUERY, [], bench_canvas_leftovers.query_ok),
        ("canvas_noop_moves", bench_canvas_leftovers.NOOP, [], bench_canvas_leftovers.noop_ok),
        # a request about the whole deck or document (« ajoute des images »: owner's report 02/12/2026)
        ("canvas_whole", bench_canvas_whole.CASES, [], bench_canvas_whole.case_ok),
        ("code_pictures", bench_code_pictures.YES, bench_code_pictures.NO, bench_code_pictures.planned),
        # a new page with pictures and its subject researched (live 04/12/2026: « mini-site sur biarritz avec des
        # images » came back with an emoji), and the picture edits of the next turns (add / replace / remove)
        ("code_create_pictures", bench_code_pictures.CREATE_YES, bench_code_pictures.CREATE_NO,
         bench_code_pictures.create_planned, bench_code_pictures.create_touched),
        ("code_picture_edits", bench_code_pictures.EDITS, [], bench_code_pictures.edit_ok),
        ("quick_actions", QUICK_YES, [], quick_ok),
        # charts (scripts/bench_charts.py, live report of 02/12/2026): the type from the shape of the data, a change to
        # the chart just shown as a new version, a chart written as text read back and never shown
        ("chart_shapes", bench_charts.SHAPES, [], bench_charts.shape_ok),
        ("chart_edits", bench_charts.EDITS, bench_charts.EDITS_NO, bench_charts.edit_ok, bench_charts.edit_touched),
        ("chart_leaks", bench_charts.LEAKS, bench_charts.LEAKS_NO, bench_charts.leak_ok, bench_charts.leak_touched),
        ("chart_edits_more", bench_charts.EDITS_MORE, [], bench_charts.edit_more_ok),
        ("chart_edits_model", bench_charts.EDITS_MODEL, [], bench_charts.edit_model_ok),
        # where the figures come from (audit 4): the user, a file, a tool, or a made-up example asked for by name;
        # figures no one gave are refused, never drawn under a « non vérifiés » tag
        ("chart_truth", bench_charts.TRUTH, bench_charts.TRUTH_NO, bench_charts.truth_ok, bench_charts.truth_drawn),
        # every other family's ask said right after a chart: never an edit of it (review of 02/12/2026)
        ("chart_edits_cross", [], chart_edits_cross_no(), bench_charts.edit_touched),
        # charts in decks and documents (scripts/bench_deck_charts.py): true (no figure no one gave, even under a
        # typed source), sensible (chartsense guard), source and licence in the preview, the .pptx and the .docx
        ("deck_chart_sense", bench_deck_charts.WRITER, [], bench_deck_charts.writer_ok),
        ("deck_chart_stats", bench_deck_charts.STATS, [], bench_deck_charts.stats_ok),
        ("deck_chart_office", bench_deck_charts.OFFICE, [], bench_deck_charts.office_ok),
        ("deck_chart_plan", bench_deck_charts.PLAN, [], bench_deck_charts.plan_ok),
        ("deck_chart_continuity", bench_deck_charts.CONTINUITY, [], bench_deck_charts.continuity_ok),
        ("cards", CARD_YES, CARD_NO, card_kind),
        ("calc_values", CALC_VALUES_YES, CALC_VALUES_NO, calc_value),
        ("data_analysis", DATA_YES, DATA_NO, data_planned),
        # the console of Bird's remote computer (scripts/bench_console.py): offered on the words that call for it
        ("console", bench_console.CONSOLE_YES, bench_console.CONSOLE_NO, bench_console.wanted),
        # a Python program pasted to fix, test or run (scripts/bench_python_verify.py): Bird runs it, fixes it, runs
        # it again (run → observe → fix); never a program in another language, nor a question with no program
        ("python_verify", bench_python_verify.VERIFY_YES, bench_python_verify.VERIFY_NO, bench_python_verify.wanted),
        ("data_earlier", DATA_EARLIER_YES, DATA_EARLIER_NO, data_earlier, data_earlier_touched),
        # the user's own workbook (scripts/bench_workbook.py): an edit, an audit, a formula explained is the workbook
        # module's turn; the false friends without a file, an unrelated turn and a plain computation never are
        ("workbook", bench_workbook.WORKBOOK_YES, bench_workbook.WORKBOOK_NO, bench_workbook.started,
         bench_workbook.touched),
        # the user's FEC (scripts/bench_ledger.py): the ledger module's turn with the right focus; never without a FEC,
        # never for a CSV of sales (the data card's) or a turn about something else
        ("ledger", bench_ledger.LEDGER_YES, bench_ledger.LEDGER_NO, bench_ledger.started, bench_ledger.touched),
        (
            "opendata",
            bench_opendata.OPENDATA_YES,
            bench_opendata.OPENDATA_NO,
            bench_opendata.started,
            bench_opendata.touched,
        ),
        # every "no" of the other families, office prompts first: none may start an open-data card
        # a diagram asked in another family's "no" (« fais une carte mentale du projet » is no map, no chart) is the
        # diagram card (an open-data family tool since 10/12/2026): out of this list, in scripts/bench_diagram.py
        ("opendata_cross", [], [q for q in opendata_cross_no() if q not in DIAGRAM_ASKS], bench_opendata.touched),
        # « c'est quoi … ? » typed loosely (scripts/bench_entity_define.py, owner report 02/12/2026): the card for a
        # name the user capitalised, never for « ton nom », « la suite », « un KPI »; lowercase breeds are the router's
        ("entity_variants", [(q, "lookup_entity", {"name": n}) for q, n in bench_entity_define.PARSER_YES],
         bench_entity_define.NO, bench_opendata.started, bench_opendata.touched),
        ("finance", bench_finance.FINANCE_YES, bench_finance.FINANCE_NO, bench_finance.started, bench_finance.touched),
        # shares, indices and ETF (scripts/bench_stocks_live.py measures the card end to end on the same set)
        ("finance_stocks", bench_finance.STOCKS_YES, bench_finance.STOCKS_NO, bench_finance.started,
         bench_finance.touched),
        # every "no" of the other families (office prompts, charts, maps, company and currency…): no market card
        (
            "finance_cross",
            [],
            [q for q in opendata_cross_no() + bench_opendata.OPENDATA_NO if q not in bench_finance.OTHER_FAMILIES_YES],
            bench_finance.touched,
        ),
        # the scientific grapher (scripts/bench_plot.py): a formula to draw, never figures to chart
        ("plot", bench_plot.PLOT_YES, bench_plot.PLOT_NO, bench_plot.started, bench_plot.touched),
        ("plot_vs_chart", bench_plot.PLOT_YES, [], plot_not_chart),
        ("plot_cross", [], plot_cross_no(), bench_plot.touched),
        # Bird's drawings (scripts/bench_draw.py): an illustration, a scene, a card, a logo sketch; never a formula
        # (plot_function), figures (make_chart), a process (canvas diagram), code, a photo, a brand or a real person
        ("draw", bench_draw.DRAW_YES, bench_draw.DRAW_NO, bench_draw.started, bench_draw.touched),
        ("draw_alone", bench_draw.DRAW_YES, [], draw_alone),
        ("draw_vs_plot", [], [q for q in [q for q, _ in bench_plot.PLOT_YES] + bench_plot.PLOT_NO
                              if q not in DRAW_ASKS], bench_draw.touched),
        ("draw_vs_chart", [], [q if isinstance(q, str) else q[0] for q in CHART_YES + CHART_YES2], bench_draw.touched),
        ("draw_vs_diagram", [], [q for q, _ in CANVAS_YES], bench_draw.touched),
        # the router's find_papers call: a scholarly word in the request, never a bare « recherche » (04/12/2026)
        ("papers_veto", bench_opendata.PAPERS_VETO_YES, bench_opendata.PAPERS_VETO_NO, bench_opendata.papers_allowed,
         bench_opendata.papers_allowed),
        # the router's veto keeps the look-alikes away even when the model picks the drawing tool
        ("draw_veto", bench_draw.DRAW_YES + bench_draw.DRAW_ROUTER_YES, bench_draw.DRAW_NO, bench_draw.not_vetoed,
         lambda q: not bench_draw.vetoed(q)),
        # a change to the drawing shown, read and applied (continuity); an ordinary reply after it is no change
        ("draw_edit", bench_draw.DRAW_EDIT, bench_draw.EDIT_NO, bench_draw.edited, bench_draw.edit_false),
        ("draw_cross", [], [q for q in draw_cross_no() if q not in DRAW_ASKS], bench_draw.touched),
        # Bird's diagrams (scripts/bench_diagram.py): flowcharts, org charts, sequence, Gantt, mind maps, pasted
        # Mermaid; never a how-to, a chart of figures, a deliverable, code, Venn or Ishikawa
        ("diagram", bench_diagram.DIAGRAM_YES, bench_diagram.DIAGRAM_NO, bench_diagram.started, bench_diagram.touched),
        # a change to the diagram shown (continuity); an ordinary reply after it is no change
        ("diagram_edit", bench_diagram.DIAGRAM_EDIT, bench_diagram.EDIT_NO, bench_diagram.edited,
         bench_diagram.edit_false),
        ("diagram_cross", [], tools_cross_no(DIAGRAM_ASKS), bench_diagram.touched),
        # QR codes made by Bird (scripts/bench_qr.py): never reading one, a how-to, code, a poster that holds one
        ("qr", bench_qr.QR_YES, bench_qr.QR_NO, bench_qr.started, bench_qr.touched),
        ("qr_fields", bench_qr.QR_FIELDS, [], bench_qr.read_ok),
        ("qr_cross", [], tools_cross_no(QR_ASKS), bench_qr.touched),
        # the chat's MCP connectors (scripts/bench_connectors.py, docs/MCP.md): add one by name or address, remove,
        # list; never a question about MCP, code, a comparison, grammar's « connecteurs », a cable, a document edit
        ("connectors", bench_connectors.CONNECT_YES, bench_connectors.CONNECT_NO, bench_connectors.started,
         bench_connectors.touched),
        ("connectors_held_out", bench_connectors.HELD_OUT_YES, bench_connectors.HELD_OUT_NO, bench_connectors.started,
         bench_connectors.touched),
        # the router's veto keeps the look-alikes away even when the model picks connect_mcp
        ("connectors_veto", bench_connectors.CONNECT_YES + bench_connectors.HELD_OUT_YES,
         bench_connectors.CONNECT_NO + bench_connectors.HELD_OUT_NO, bench_connectors.not_vetoed,
         lambda q: not bench_connectors.vetoed(q)),
        # every ask and every "no" of the other families: never a connector card
        ("connectors_cross", [], [q for q in tools_cross_no(CONNECT_ASKS) + opendata_cross_no()
                                  if q not in CONNECT_ASKS], bench_connectors.touched),
        # identifiers to verify (scripts/bench_identifier.py): an IBAN, a VAT number, a SIREN or SIRET
        ("identifier", bench_identifier.IDENT_YES, bench_identifier.IDENT_NO, bench_identifier.started,
         bench_identifier.touched),
        # every "no" of the other families and their company asks (a SIREN typed for a company card stays one)
        (
            "identifier_cross",
            [],
            [q for q in opendata_cross_no() + bench_opendata.OPENDATA_NO + bench_finance.FINANCE_NO
             + bench_route.ROUTE_NO + [x if isinstance(x, str) else x[0] for x in COMPANY_FX_YES]],
            bench_identifier.touched,
        ),
        ("route", bench_route.ROUTE_YES, bench_route.ROUTE_NO, bench_route.started, bench_route.touched),
        # every "no" of the other families (office prompts, maps, weather, open data, markets): no route card
        (
            "route_cross",
            [],
            [q for q in opendata_cross_no() + bench_opendata.OPENDATA_NO + bench_finance.FINANCE_NO
             if q not in bench_route.OTHER_FAMILIES_YES],
            bench_route.touched,
        ),
        # tap water (scripts/bench_water.py): a commune's latest sanitary check
        ("water", bench_water.WATER_YES, bench_water.WATER_NO, bench_water.started, bench_water.touched),
        # every "no" of the other families, and their open-data, route and identifier asks: no water card
        (
            "water_cross",
            [],
            [q for q in opendata_cross_no() + bench_opendata.OPENDATA_NO + bench_finance.FINANCE_NO
             + bench_route.ROUTE_NO + bench_identifier.IDENT_NO + [x[0] for x in bench_opendata.OPENDATA_YES]
             + [x[0] for x in bench_route.ROUTE_YES] + [x[0] for x in bench_identifier.IDENT_YES]
             if q not in bench_water.OTHER_FAMILIES_YES],
            bench_water.touched,
        ),
        # the air and the pollens at a place (scripts/bench_air.py, 09/12/2026): never the air indoors, an
        # airline, another pollution, a treatment, a ranking, a lesson
        ("air", bench_air.AIR_YES, bench_air.AIR_NO, bench_air.started, bench_air.touched),
        # the router's veto keeps the look-alikes away even when the model picks the air tool
        ("air_veto", bench_air.AIR_YES + bench_air.AIR_ROUTER_YES, bench_air.AIR_NO, bench_air.not_vetoed,
         lambda q: not bench_air.vetoed(q)),
        ("air_cross", [], air_cross_no(), bench_air.touched),
        # known natural and technological risks of a French place (scripts/bench_risks.py, 09/12/2026): never the
        # other « risques », the news or a live alert, insurance, another country, a lesson
        ("risks", bench_risks.RISKS_YES, bench_risks.RISKS_NO, bench_risks.started, bench_risks.touched),
        ("risks_veto", bench_risks.RISKS_YES + bench_risks.RISKS_ROUTER_YES, bench_risks.RISKS_NO,
         bench_risks.not_vetoed, lambda q: not bench_risks.vetoed(q)),
        ("risks_cross", [], risks_cross_no(), bench_risks.touched),
        # energy labels of a commune or postcode (scripts/bench_dpe.py, 09/12/2026): an aggregate only, never one
        # dwelling (an address, « mon DPE »), the diagnostic as a service, the law, an appliance, a file to analyse
        ("dpe", bench_dpe.DPE_YES, bench_dpe.DPE_NO, bench_dpe.started, bench_dpe.touched),
        ("dpe_veto", bench_dpe.DPE_YES + bench_dpe.DPE_ROUTER_YES, bench_dpe.DPE_NO, bench_dpe.not_vetoed,
         lambda q: not bench_dpe.vetoed(q)),
        ("dpe_cross", [], labels_cross_no(bench_dpe), bench_dpe.touched),
        # the reference card of a NAMED medicine (scripts/bench_medicine.py, 09/12/2026): never advice (what to
        # take, a dose, a symptom), a definition, another drug; advice that names a medicine is never prefilled
        ("medicine", bench_medicine.MED_YES, bench_medicine.MED_NO + [q for q, _ in bench_medicine.MED_ADVICE_NAMED],
         bench_medicine.started, bench_medicine.touched),
        ("medicine_veto", bench_medicine.MED_YES + bench_medicine.MED_ROUTER_YES + bench_medicine.MED_ADVICE_NAMED,
         bench_medicine.MED_NO, bench_medicine.not_vetoed, lambda q: not bench_medicine.vetoed(q)),
        ("medicine_cross", [], labels_cross_no(bench_medicine), bench_medicine.touched),
        # fuel prices near a French place (scripts/bench_fuel.py, 09/12/2026): today's prices at the pump only, never
        # a history, an average, a forecast, a trip's cost, another energy, another country
        ("fuel", bench_fuel.FUEL_YES, bench_fuel.FUEL_NO + bench_fuel.FUEL_PARSER_NO, bench_fuel.started,
         bench_fuel.touched),
        ("fuel_veto", bench_fuel.FUEL_YES + bench_fuel.FUEL_ROUTER_YES, bench_fuel.FUEL_NO, bench_fuel.not_vetoed,
         lambda q: not bench_fuel.vetoed(q)),
        ("fuel_cross", [], directory_cross_no(bench_fuel), bench_fuel.touched),
        # schools of a French commune (scripts/bench_schools.py, 09/12/2026): the directory only, never holidays, a
        # ranking, the catchment area, higher education, a map
        ("schools", bench_schools.SCHOOL_YES, bench_schools.SCHOOL_NO + bench_schools.SCHOOL_PARSER_NO,
         bench_schools.started, bench_schools.touched),
        ("schools_veto", bench_schools.SCHOOL_YES + bench_schools.SCHOOL_ROUTER_YES, bench_schools.SCHOOL_NO,
         bench_schools.not_vetoed, lambda q: not bench_schools.vetoed(q)),
        ("schools_cross", [], directory_cross_no(bench_schools), bench_schools.touched),
        # both are native: their asks never start a file job of Bird Runner, even with every kind of file at hand
        ("native_not_file_job", [], [q for q, _ in bench_dpe.DPE_YES + bench_dpe.DPE_ROUTER_YES + bench_medicine.MED_YES
                                     + bench_medicine.MED_ROUTER_YES + bench_fuel.FUEL_YES + bench_fuel.FUEL_ROUTER_YES
                                     + bench_schools.SCHOOL_YES + bench_schools.SCHOOL_ROUTER_YES],
         __import__("bench_filejob").touched),
        # « Vos droits et démarches » (scripts/bench_demarches.py): the official fiche of a procedure in France
        ("demarches", bench_demarches.DEMARCHE_YES, bench_demarches.DEMARCHE_NO, bench_demarches.started,
         bench_demarches.touched),
        # every "no" and every other family's ask (weather, open data, markets, routes, water, a brief): no fiche
        ("demarches_cross", [], demarches_cross_no(), bench_demarches.touched),
        # recipes (scripts/bench_recipes.py): a recipe to cook, read from a web page's schema.org/Recipe; never the
        # other senses of « recette » (« recette fiscale », « les recettes de l'État », « taux de recette », « la
        # recette du succès »), writing about a recipe, nor the person's own recipe
        ("recipes", bench_recipes.RECIPE_YES, bench_recipes.RECIPE_NO, bench_recipes.started, bench_recipes.touched),
        # the router's veto keeps the look-alikes away even when the model picks the recipe tool
        ("recipes_veto", bench_recipes.RECIPE_YES + bench_recipes.RECIPE_ROUTER_YES, bench_recipes.RECIPE_NO,
         bench_recipes.not_vetoed, lambda q: not bench_recipes.vetoed(q)),
        # every "no" and every other family's ask (weather, open data, markets, routes, a fiche, a drawing): no recipe
        ("recipes_cross", [], recipes_cross_no(), bench_recipes.touched),
        # the morning brief (scripts/bench_brief.py): the day's card, never a brief to write or a topic's summary
        ("brief", bench_brief.BRIEF_YES, bench_brief.BRIEF_NO, bench_brief.started, bench_brief.touched),
        # every "no" and every other family's ask (weather, open data, markets, routes): no brief
        ("brief_cross", [], brief_cross_no(), bench_brief.touched),
        # Bird's own facts (scripts/bench_about.py, live 02/12/2026 « qui est Arthur Dubrou »): who made Bird, Bird
        # AI, its co-founder, the press contact; never another Arthur, another founder or another « Bird »
        ("about", bench_about.ABOUT_YES, bench_about.ABOUT_NO, bench_about.started, bench_about.touched),
        # every "no" and every ask of the other families: no Bird card
        ("about_cross", [], about_cross_no(), bench_about.touched),
        # the electricity mix now (scripts/bench_energy.py): is the grid green, when to run a heavy use; never a
        # colour, the figurative energy, Bird's own footprint, a price, a power cut, another country, a lesson
        ("energy", bench_energy.ENERGY_YES, bench_energy.ENERGY_NO, bench_energy.started, bench_energy.touched),
        # every "no" and every ask of the other families (a forecast, a holiday, a brief, tap water…): no energy card
        ("energy_cross", [], energy_cross_no(), bench_energy.touched),
        # person lookups (scripts/bench_person.py, live 02/12/2026 « Arthur Dubrou » → « arthur du roi »): the card is
        # the name asked or none; a private individual's home, phone and email are never looked up; first names
        # alone are not cards; follow-ups stay on the person
        # the harness's own checks (birds/harness/turnchecks.py, harness pass 02/12/2026)
        # a table compiled from public sources (scripts/bench_compile.py, owner report 04/12/2026): a set of rows
        # asked right after a turn that searched gets the compile_table hint on the conversation's subject and the
        # web; the same words after the user's own data, a card or a draft get none
        ("compile", bench_compile.COMPILE_YES, bench_compile.COMPILE_NO, bench_compile.started, bench_compile.touched),
        ("compile_web", bench_compile.WEB_LIFTED, bench_compile.WEB_KEPT_NEEDLESS, bench_compile.web_lifted),
        ("compile_repeat", bench_compile.REPEAT_YES, bench_compile.REPEAT_NO, bench_compile.repeat),
        ("compile_asks_public", bench_compile.ASKS_PUBLIC_YES, bench_compile.ASKS_PUBLIC_NO, bench_compile.asks_public),
        ("check_promise", PROMISE_YES, PROMISE_NO, promise_fires),
        ("check_chart_capability", [], CHART_CAPABILITY_NO, chart_ask),
        ("check_web_needless", WEB_NEEDLESS_YES, WEB_NEEDLESS_NO, web_needless),
        ("check_small_talk", SMALL_TALK_YES, SMALL_TALK_NO, small_talk),
        ("check_task_refusal", TASK_REFUSAL_YES, TASK_REFUSAL_NO, task_refused),
        ("check_translate_only", TRANSLATE_ONLY_YES, TRANSLATE_ONLY_NO, translate_only),
        ("check_sort_order", SORT_YES, [], sort_right),
        # « je n'ai rien trouvé » after one weak search (live 04/12/2026): the hint that starts the retry ladder
        # (birds/harness/persist.py), and the private asks it never runs on
        ("check_give_up", bench_giveup.GIVEUP_YES, bench_giveup.GIVEUP_NO, persist.gives_up),
        ("check_give_up_private", bench_giveup.PRIVATE_YES, bench_giveup.PRIVATE_NO, persist.private_ask),
        ("check_give_up_own_data", bench_giveup.OWN_YES, bench_giveup.OWN_NO, persist.own_data),
        ("sheet_blank", BLANK_SHEET_YES, BLANK_SHEET_NO, blank_sheet),
        # every office prompt (OFFICE_NO): an empty sheet is never allowed by accident
        ("sheet_blank_cross", [], [q for q in OFFICE_NO if q not in BLANK_SHEET_YES], blank_sheet),
        ("canvas_pasted_content", PASTED_CONTENT_YES, PASTED_CONTENT_NO, pasted_content),
        ("person_names", bench_person.SAME, bench_person.DIFFERENT, bench_person.same),
        ("person_privacy", bench_person.PRIVATE_YES, bench_person.PRIVATE_NO, bench_person.private),
        ("person_first_name", bench_person.FIRST_YES, bench_person.FIRST_NO, bench_person.first_vetoed),
        ("person_followups", bench_person.FOLLOW_YES, bench_person.FOLLOW_NO, bench_person.follow),
        # « qui était george brassen ? » (04/12/2026): the shape of a typo, and no « [n] » left in an answer
        ("spelling_typo", bench_spelling.TYPO_YES, bench_spelling.TYPO_NO, bench_spelling.typo),
        ("citation_tokens", bench_spelling.TOKEN_YES, bench_spelling.TOKEN_NO, bench_spelling.token),
        # every "no" and every ask of the other families (a forecast, an office prompt, a map): never a private ask
        ("person_privacy_cross", [], [q for q in about_cross_no() if q not in bench_person.PRIVATE_YES],
         bench_person.private),
        # research before writing (scripts/bench_grounding.py): a deck or a document about something real is
        # researched first (the router-off fallback: veto, then hint); the user's own material never is
        ("grounding", bench_grounding.GROUND_YES, bench_grounding.GROUND_NO, bench_grounding.correct,
         bench_grounding.touched),
        # the review's sets (02/12): real subjects never vetoed, the user's own matter never sent (router off)
        ("grounding_review", bench_grounding.GROUND_REAL, bench_grounding.GROUND_PRIVATE, bench_grounding.not_vetoed,
         bench_grounding.touched),
        # a deck or a document about Bird itself (live 02/12/2026): Bird's official card is the source, router on or
        # off; another Bird (the film, the animal, Twitter's bird, the scooters) or another Arthur never gets it
        ("grounding_own", bench_grounding.OWN_YES, bench_grounding.OWN_NO, bench_grounding.own_correct,
         bench_grounding.own_touched),
        # the owner's « directive pay gap » transcript (scripts/bench_correction.py, 04/12/2026): only the text the
        # query is about is kept (two acts never mixed), the router's standalone query reaches the research, a
        # correction reads as one (hint) and never on a follow-up, the grounded-QA give-up is caught, the router's
        # « redo » rebuilds the open document as its next version
        ("grounding_relevance", bench_correction.RELEVANCE, [], bench_correction.relevance_ok),
        ("grounding_query", bench_correction.QUERY, bench_correction.QUERY_BAD, bench_correction.query_ok,
         bench_correction.query_touched),
        ("correction_hint", bench_correction.HINT_YES, bench_correction.hint_no(), bench_correction.hinted),
        ("correction_turn", bench_correction.TURN_YES, bench_correction.TURN_NO, bench_correction.turn_ok),
        ("correction_replay", bench_correction.REPLAY_YES, bench_correction.REPLAY_NO, bench_correction.replay_ok),
        ("check_insufficient", bench_correction.GIVEUP_YES, bench_correction.GIVEUP_NO, bench_correction.gave_up),
        ("check_leak", bench_correction.LEAK, [], bench_correction.leak_ok),
        ("canvas_redo", bench_correction.REDO_YES, bench_correction.REDO_NO, bench_correction.redo_ok,
         bench_correction.redo_touched),
        # grounding (scripts/bench_exchange_grounding.py, audit 02/12/2026): a check of the harness never eats a correct answer
        ("grounding_canvas_claim", bench_exchange_grounding.CANVAS_CLAIM_YES, bench_exchange_grounding.CANVAS_CLAIM_NO,
         bench_exchange_grounding.canvas_claim),
        ("grounding_file_claim", bench_exchange_grounding.FILE_CLAIM_YES, bench_exchange_grounding.FILE_CLAIM_NO,
         bench_exchange_grounding.file_claim),
        ("grounding_now", bench_exchange_grounding.NOW_YES, bench_exchange_grounding.NOW_NO, bench_exchange_grounding.now),
        ("grounding_footer", bench_exchange_grounding.FOOTER_YES, bench_exchange_grounding.FOOTER_NO, bench_exchange_grounding.footer),
        # web search pass 2 (02/12/2026): the recency hint reads the search's subject; marks checked clause by clause
        ("search_recency", bench_exchange_grounding.RECENCY_YES, bench_exchange_grounding.RECENCY_NO,
         bench_exchange_grounding.recency_ok, bench_exchange_grounding.recency_touched),
        ("grounding_cites", bench_exchange_grounding.CITES_YES, bench_exchange_grounding.CITES_NO,
         bench_exchange_grounding.cites_kept),
        # the personal recall (scripts/bench_recall.py, docs/PERSONALIZATION.md): a past exchange, a deliverable to
        # reopen, « que sais-tu de moi », « oublie que… »; never a text being edited, a lesson, another app's chat
        ("recall", bench_recall.RECALL_YES, bench_recall.RECALL_NO, bench_recall.started, bench_recall.touched),
        # the router's recall module on a known false trigger is vetoed whichever module it chose
        ("recall_veto", [], bench_recall.RECALL_NO, lambda q: not bench_recall.vetoed_everywhere(q)),
        # every "no" and every ask of the other families: never the person's past
        ("recall_cross", [], about_cross_no(), bench_recall.touched),
        # the person's knowledge bases (scripts/bench_knowledge.py, docs/KNOWLEDGE.md): with a base attached by « # »,
        # a question is searched with the person's words; never a greeting, a thanks, « traduis ta réponse », a paste
        ("knowledge", bench_knowledge.KNOWLEDGE_YES, bench_knowledge.KNOWLEDGE_NO, bench_knowledge.searched),
        # Bird's clarifying question (scripts/bench_clarify.py, birds/harness/clarify.py): the model decides to ask;
        # its question reaches the person on an ambiguous request and is dropped on known over-asks (a named subject,
        # a date, small talk, « fais au mieux », a knowledge question); never twice in a row
        ("ask_user", bench_clarify.ASK_YES, bench_clarify.ASK_NO, bench_clarify.kept, bench_clarify.overasked),
        ("ask_user_after", [], bench_clarify.AFTER_ASK, bench_clarify.asked_again),
        # the reply after a question: read with its request only when it answers it (an option, free words, « fais au
        # mieux »); a no, a thanks, a new question or a new request goes on as it is (review of 04/12/2026)
        ("ask_user_merge", bench_clarify.MERGE_YES, bench_clarify.MERGE_NO, bench_clarify.merged_right,
         bench_clarify.merged),
        # every ask a module fills (weather, routes, maps, clocks, pictures) and small talk: an over-ask is dropped
        ("ask_user_cross", [], [q for q, _ in WEATHER_YES] + [q for q, _ in bench_route.ROUTE_YES] + list(MAP_YES)
         + [q for q, _ in CLOCK_YES] + [q for q, _ in IMAGES_YES] + list(SMALL_TALK_YES), bench_clarify.overasked),
        # file jobs on Bird's remote computer (scripts/bench_filejob.py, docs/RUNNER.md): a conversion, a merge, pages
        # to keep start the right vetted job; a how-to, a task on the document's content, the chat's own text and
        # every ask of the other families never do, even with every kind of file at hand. One block, imported here.
        *__import__("bench_filejob").families(about_cross_no() + list(CHART_YES) + list(CHART_NO) + list(MAP_NO)),
    ):
        ok, n = bench(*args)
        total[0] += ok
        total[1] += n
    print(f"total: {total[0]}/{total[1]}")
