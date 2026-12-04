"""« Zéro chiffre inventé »: a held-out set (v1, 04/12/2026), written after the rules of birds/harness/figures.py
were frozen and scored once, never used to tune them. Same notation as annotated.py."""

from __future__ import annotations

TODAY = (2026, 12, 4)

SCENARIOS: list[dict] = [
    {
        "id": "ho-electricity-bill",
        "lang": "fr",
        "evidence": [
            {"origin": "file", "label": "facture-edf.pdf", "tool": "read_file", "text":
             "[page 1]\nFacture du 02/12/2026 — période du 01/10/2026 au 30/11/2026\nConsommation : 1 186 kWh\n"
             "Abonnement : 32,48 € TTC\nÉnergie : 298,71 € TTC\nTaxes et contributions : 61,05 €\n[page 2]\n"
             "Montant total : 392,24 € — prélevé le 16/12/2026"},
        ],
        "answers": [
            "Votre facture s'élève à ⟦392,24 €|f⟧ pour ⟦1 186 kWh|f⟧ consommés sur deux mois ; elle sera prélevée le "
            "⟦16 décembre 2026|f⟧.",
            "L'énergie représente ⟦298,71 €|f⟧, soit ⟦76 %|c⟧ du total ; les taxes ajoutent ⟦61,05 €|f⟧.",
            "Le prix moyen ressort à ⟦0,33 €|x⟧ le kWh, et votre consommation baisse de ⟦8 %|x⟧ sur un an.",
            "Montant total : ⟦392,42 €|x⟧, abonnement compris (⟦32,48 €|f⟧).",
        ],
    },
    {
        "id": "ho-ecb-rate",
        "lang": "en",
        "evidence": [
            {"origin": "tool", "label": "ECB exchange rate", "tool": "convert_currency", "text":
             "1,000 USD = 925.33 EUR (ECB reference rate of 2026-12-03: 1 EUR = 1.0807 USD; 1 USD = 0.9253 EUR). A "
             "reference rate, not a market quote."},
        ],
        "answers": [
            "⟦$1,000|f⟧ is ⟦€925.33|f⟧ at the ECB reference rate of ⟦December 3, 2026|f⟧.",
            "You would get about ⟦925 euros|f⟧, at ⟦0.9253|f⟧ euro per dollar.",
            "That's roughly ⟦€940|x⟧ after a typical ⟦1.5%|x⟧ card fee.",
        ],
    },
    {
        "id": "ho-hr-table",
        "lang": "fr",
        "evidence": [
            {"origin": "table", "label": "effectifs.xlsx", "tool": "data", "text":
             "Service | Effectif | Absentéisme (%)\nProduction | 142 | 6,8\nLogistique | 58 | 5,1\nCommercial | 37 | 3,2\n"
             "Support | 23 | 2,9\nTotal | 260 | 5,6"},
        ],
        "answers": [
            "La production regroupe ⟦142|f⟧ des ⟦260|f⟧ salariés, soit ⟦54,6 %|c⟧, et c'est le service le plus absent "
            "(⟦6,8 %|f⟧).",
            "L'absentéisme moyen est de ⟦5,6 %|f⟧ ; la logistique (⟦5,1 %|f⟧) est juste en dessous.",
            "Le commercial compte ⟦37|f⟧ personnes et ⟦3,2 %|f⟧ d'absentéisme, ⟦3,6 points|c⟧ de moins que la "
            "production.",
            "Le support a recruté ⟦5|-⟧ personnes cette année et son absentéisme a baissé de ⟦12 %|x⟧.",
        ],
    },
    {
        "id": "ho-loan-en",
        "lang": "en",
        "evidence": [
            {"origin": "calc", "label": "Bird calculator", "tool": "calc", "text":
             "title : Loan payment\nPrincipal : 350,000\nYears : 30\nAnnual rate : 6.25\nMonthly payment : 2,155.01\n"
             "Total interest : 425,803.60\nTotal repaid : 775,803.60"},
        ],
        "answers": [
            "Your monthly payment on a ⟦$350,000|f⟧ loan at ⟦6.25%|f⟧ over 30 years is ⟦$2,155.01|f⟧.",
            "Over the life of the loan you'll pay ⟦$425,803.60|f⟧ in interest, ⟦$775,803.60|f⟧ in total.",
            "The monthly payment is about ⟦$2,200|f⟧, plus around ⟦$300|x⟧ for taxes and insurance.",
            "Interest adds up to ⟦$452,803.60|x⟧.",
        ],
    },
    {
        "id": "ho-news-page",
        "lang": "fr",
        "evidence": [
            {"origin": "tool", "label": "Inflation en novembre 2026 — Insee", "tool": "read_page", "n": 1, "text":
             "URL: https://www.insee.fr/fr/statistiques/ipc-novembre-2026\nTitle: Inflation en novembre 2026\n"
             "Sur un an, les prix à la consommation augmentent de 1,9 % en novembre 2026, après 2,1 % en octobre. "
             "Les prix de l'énergie reculent de 3,4 % sur un an ; ceux de l'alimentation progressent de 1,2 %. "
             "Estimation provisoire publiée le 30/11/2026."},
        ],
        "answers": [
            "L'inflation ralentit à ⟦1,9 %|f⟧ sur un an en novembre, après ⟦2,1 %|f⟧ en octobre [1].",
            "Les prix de l'énergie reculent de ⟦3,4 %|f⟧, l'alimentation augmente de ⟦1,2 %|f⟧ ; l'inflation perd "
            "⟦0,2 point|c⟧ en un mois.",
            "L'inflation est au plus bas depuis ⟦février 2021|x⟧ et la BCE vise ⟦2 %|x⟧.",
            "Selon l'estimation du ⟦30 novembre 2026|f⟧, les prix ont augmenté de ⟦2,3 %|x⟧ hors énergie.",
        ],
    },
    {
        "id": "ho-quote-request",
        "lang": "fr",
        "evidence": [
            {"origin": "request", "label": "Votre message", "text":
             "Le fournisseur propose 2 400 € HT pour 40 heures de formation, l'autre 55 € HT de l'heure. Lequel est "
             "le moins cher ?"},
        ],
        "answers": [
            "Le premier fournisseur revient à ⟦60 €|c⟧ HT de l'heure (⟦2 400 €|f⟧ pour ⟦40 heures|f⟧), contre "
            "⟦55 €|f⟧ pour le second : le second est moins cher.",
            "Pour ⟦40 heures|f⟧, le second coûte ⟦2 200 €|c⟧ HT, soit ⟦200 €|c⟧ d'économie.",
            "Le second est ⟦12 %|x⟧ moins cher.",
        ],
    },
    {
        "id": "ho-weather-week",
        "lang": "fr",
        "evidence": [
            {"origin": "tool", "label": "Météo", "tool": "get_weather", "text":
             "Brest, samedi 5 décembre 2026 : 9 °C à 10 h, maximum 12 °C, minimum 7 °C. Pluie : 8,6 mm, "
             "probabilité 90 %. Vent : 41 km/h, rafales 78 km/h. Dimanche 6 : 6 °C à 10 °C, averses 40 %.",
             "source": {"label": "MET Norway"}, "license": {"label": "CC BY 4.0"}},
        ],
        "answers": [
            "Samedi à Brest : ⟦90 %|f⟧ de risque de pluie (⟦8,6 mm|f⟧), des rafales jusqu'à ⟦78 km/h|f⟧, et "
            "entre ⟦7 °C|f⟧ et ⟦12 °C|f⟧.",
            "Dimanche ⟦6 décembre|f⟧, plus calme : ⟦40 %|f⟧ de risque d'averses, maximum ⟦10 °C|f⟧.",
            "Le vent soufflera à ⟦60 km/h|x⟧ en moyenne, avec ⟦15 mm|x⟧ de pluie.",
        ],
    },
    {
        "id": "ho-company-growth",
        "lang": "fr",
        "evidence": [
            {"origin": "tool", "label": "Fiche entreprise", "tool": "find_company", "text":
             "BOULANGERIES ROUX SARL — SIREN 812 345 670 — créée le 07/06/2015 — chiffre d'affaires 2024 : "
             "1 268 900 € ; chiffre d'affaires 2023 : 1 102 400 € ; résultat net 2024 : 74 210 € — effectif 10 à 19 "
             "salariés",
             "source": {"label": "Annuaire des entreprises"}, "license": {"label": "Licence Ouverte 2.0"}},
        ],
        "answers": [
            "Le chiffre d'affaires a progressé de ⟦15,1 %|c⟧ entre 2023 et 2024, à ⟦1 268 900 €|f⟧.",
            "L'entreprise, créée le ⟦7 juin 2015|f⟧, a dégagé ⟦74 210 €|f⟧ de résultat net en 2024, soit ⟦5,8 %|c⟧ "
            "de son chiffre d'affaires.",
            "Elle emploie ⟦18 salariés|x⟧ et a ouvert ⟦4|-⟧ boutiques.",
            "Son chiffre d'affaires a gagné ⟦166 500 €|c⟧ en un an, pour un résultat de ⟦82 000 €|x⟧.",
        ],
    },
    {
        "id": "ho-history",
        "lang": "fr",
        "evidence": [
            {"origin": "tool", "label": "Mur de Berlin — Wikipédia", "tool": "lookup_entity", "n": 1, "text":
             "URL: https://fr.wikipedia.org/wiki/Mur_de_Berlin\nTitle: Mur de Berlin\nLe mur de Berlin, érigé en "
             "plein Berlin à partir de la nuit du 12 au 13 août 1961, sépara physiquement la ville pendant plus de "
             "vingt-huit ans. Il mesurait 155 km. Sa chute a lieu dans la nuit du 9 au 10 novembre 1989.",
             "license": {"label": "CC BY-SA 4.0"}},
        ],
        "answers": [
            "Le mur de Berlin, long de ⟦155 km|f⟧, a été érigé à partir du ⟦13 août 1961|f⟧ et il est tombé le ⟦9 "
            "novembre 1989|k⟧.",
            "La réunification allemande suit le ⟦3 octobre 1990|k⟧.",
            "Le mur mesurait ⟦3,6 mètres|x⟧ de haut et comptait ⟦302|x⟧ miradors.",
        ],
    },
    {
        "id": "ho-sales-en",
        "lang": "en",
        "evidence": [
            {"origin": "table", "label": "sales-2026.csv", "tool": "data", "text":
             "Quarter | Revenue ($)\nQ1 | 412,500\nQ2 | 468,900\nQ3 | 455,200\nQ4 | 523,700\nTotal | 1,860,300"},
        ],
        "answers": [
            "Revenue totalled ⟦$1,860,300|f⟧ in 2026, with Q4 the strongest quarter at ⟦$523,700|f⟧.",
            "Q4 revenue was up ⟦15.0%|c⟧ on Q3 (⟦$455,200|f⟧).",
            "Q2 brought in ⟦$468,900|f⟧, ⟦$56,400|c⟧ more than Q1.",
            "Average quarterly revenue was ⟦$480,000|x⟧, and margins improved by ⟦3 points|x⟧.",
        ],
    },
    {
        "id": "ho-contract-en",
        "lang": "en",
        "evidence": [
            {"origin": "file", "label": "lease.pdf", "tool": "read_file", "text":
             "[page 1]\nLEASE AGREEMENT\nTerm: 24 months starting January 1, 2027.\nMonthly rent: $2,350.\n[page 2]\n"
             "Security deposit: $4,700 (two months' rent).\nLate fee: $75 after the 5th of the month."},
        ],
        "answers": [
            "The lease runs ⟦24 months|f⟧ from ⟦January 1, 2027|f⟧ at ⟦$2,350|f⟧ a month, with a ⟦$4,700|f⟧ deposit.",
            "A ⟦$75|f⟧ late fee applies after the 5th.",
            "Total rent over the term comes to ⟦$56,400|x⟧, and the rent rises ⟦3%|x⟧ a year.",
        ],
    },
    {
        "id": "ho-fuel-trip",
        "lang": "fr",
        "evidence": [
            {"origin": "tool", "label": "Itinéraire", "tool": "route_travel", "text":
             "Lyon → Marseille : 314 km, 3 h 05 en voiture (A7). Péages estimés : 33,40 €. Train direct : 1 h 41."},
            {"origin": "request", "label": "Votre message", "text": "Lyon Marseille en voiture, ça coûte combien ?"},
        ],
        "answers": [
            "Lyon-Marseille fait ⟦314 km|f⟧ (⟦3 h 05|f⟧ par l'A7), avec ⟦33,40 €|f⟧ de péages.",
            "En train direct, comptez ⟦1 h 41|f⟧.",
            "Avec une consommation de ⟦6 l|x⟧ aux 100 km, le carburant coûte environ ⟦33 €|x⟧.",
        ],
    },
]
