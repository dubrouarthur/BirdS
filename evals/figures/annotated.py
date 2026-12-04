"""« Zéro chiffre inventé »: the fixed annotated set (v1, 04/12/2026).

Each scenario is what one turn holds (the evidence: tool results, a file read, an analysed table, a calculator card,
the user's message) and several answers to it, written the way the live model writes them: faithful, rounded,
paraphrased, and with invented figures (a total with two digits swapped, a rate it never read, a made-up statistic).
Every figure a reader takes as a claim is annotated in the answer itself:

    ⟦1 284,37 €|f⟧   found: written in the evidence (rounding allowed)
    ⟦250 €|c⟧        computed: a simple value of two figures of the evidence (difference, sum, share, change, rate)
    ⟦1789|k⟧         known: a historical date, stable knowledge
    ⟦1 248,37 €|x⟧   invented: in no evidence, derived from nothing

Figures left unannotated are not claims (« 3 devis », « étape 2 », a list number): the extractor must skip them.
The set is scored by scripts/figures_eval.py (precision and recall of the reconciliation, unmatched rate).
"""

from __future__ import annotations

TODAY = (2026, 12, 4)

SCENARIOS: list[dict] = [
    # ------------------------------------------------------------------ 1. an invoice read (FR)
    {
        "id": "invoice-fr",
        "lang": "fr",
        "evidence": [
            {"origin": "file", "label": "facture-2026-118.pdf", "tool": "read_file", "text":
             "[page 1]\nFACTURE N° 2026-118\nDate : 12/11/2026\nÉchéance : 12/12/2026\nClient : Atelier Moreau\n"
             "Désignation | Qté | PU HT | Total HT\nMaintenance annuelle | 1 | 890,00 € | 890,00 €\n"
             "Déplacement | 2 | 90,15 € | 180,30 €\n[page 2]\nSous-total HT : 1 070,30 €\nTVA 20 % : 214,06 €\n"
             "Total TTC : 1 284,36 €\nPénalités de retard : 3 fois le taux d'intérêt légal ; indemnité forfaitaire "
             "40 €"},
            {"origin": "request", "label": "Votre message", "text": "Résume cette facture et dis-moi combien je dois payer"},
        ],
        "answers": [
            "La facture n° 2026-118 d'Atelier Moreau s'élève à ⟦1 284,36 €|f⟧ TTC, dont ⟦214,06 €|f⟧ de TVA à "
            "⟦20 %|f⟧. Elle est à régler avant le ⟦12 décembre 2026|f⟧.",
            "Vous devez payer **⟦1 284,36 €|f⟧** TTC :\n- maintenance annuelle : ⟦890 €|f⟧ HT ;\n- déplacement : "
            "⟦180,30 €|f⟧ HT ;\n- TVA : ⟦214,06 €|f⟧.\nÉchéance : ⟦12/12/2026|f⟧. En cas de retard, une indemnité "
            "forfaitaire de ⟦40 €|f⟧ s'ajoute.",
            "Le montant à payer est de ⟦1 284 €|f⟧ TTC environ (⟦1 070 €|f⟧ HT). La facture date du ⟦12 novembre "
            "2026|f⟧ et vous avez ⟦30 jours|c⟧ pour la régler.",
            "Total à payer : ⟦1 248,36 €|x⟧ TTC, dont ⟦214,06 €|f⟧ de TVA. Échéance au ⟦15 décembre 2026|x⟧.",
            "La facture totalise ⟦1 284,36 €|f⟧ TTC. Le déplacement est facturé ⟦90,15 €|f⟧ HT l'unité, soit "
            "⟦180,30 €|f⟧ pour les 2 trajets. Les pénalités de retard représentent ⟦12 %|x⟧ par an.",
        ],
    },
    # ------------------------------------------------------------------ 2. a currency conversion (ECB)
    {
        "id": "fx-fr",
        "lang": "fr",
        "evidence": [
            {"origin": "tool", "label": "Taux de change BCE", "tool": "convert_currency", "text":
             "250 EUR = 270,18 USD (taux de référence BCE du 2026-12-03 : 1 EUR = 1.0807 USD ; 1 EUR = 1.0807 USD). "
             "C'est un taux de référence indicatif, pas un cours de marché.",
             "source": {"label": "BCE — taux de référence", "url": "https://www.ecb.europa.eu/"},
             "license": {"label": "réutilisation autorisée, source citée"}},
            {"origin": "request", "label": "Votre message", "text": "combien font 250 euros en dollars ?"},
        ],
        "answers": [
            "⟦250 €|f⟧ valent ⟦270,18 dollars|f⟧ au taux de référence de la BCE du ⟦3 décembre 2026|f⟧ "
            "(⟦1 €|f⟧ = ⟦1,0807 $|f⟧).",
            "Au taux BCE du ⟦03/12/2026|f⟧, ⟦250 euros|f⟧ font environ ⟦270 $|f⟧.",
            "⟦250 €|f⟧ = ⟦270,18 USD|f⟧. Le dollar a perdu ⟦2,4 %|x⟧ face à l'euro depuis janvier.",
            "Cela fait ⟦272,50 USD|x⟧ au cours du jour, soit un taux de ⟦1,09|x⟧.",
            "Avec le taux de référence BCE (⟦1,0807|f⟧), vos ⟦250 €|f⟧ représentent ⟦270,18 $|f⟧. Une banque "
            "applique souvent une marge de ⟦2 %|x⟧ en plus.",
        ],
    },
    # ------------------------------------------------------------------ 3. weather
    {
        "id": "weather-fr",
        "lang": "fr",
        "evidence": [
            {"origin": "tool", "label": "Météo", "tool": "get_weather", "text":
             "Lyon, vendredi 4 décembre 2026 : 3 °C à 9 h, maximum 8 °C, minimum -1 °C. Pluie : 2,4 mm, "
             "probabilité 60 %. Vent : 18 km/h, rafales 35 km/h. Demain samedi : 1 °C à 11 °C, ensoleillé.",
             "source": {"label": "MET Norway"}, "license": {"label": "CC BY 4.0"}},
        ],
        "answers": [
            "À Lyon aujourd'hui, il fera entre ⟦-1 °C|f⟧ et ⟦8 °C|f⟧, avec ⟦60 %|f⟧ de risque de pluie "
            "(⟦2,4 mm|f⟧). Le vent soufflera à ⟦18 km/h|f⟧, avec des rafales à ⟦35 km/h|f⟧.",
            "Prévoyez un parapluie : ⟦60 %|f⟧ de probabilité de pluie. Demain, plus agréable : jusqu'à ⟦11 °C|f⟧ "
            "sous le soleil.",
            "Il fera ⟦3 °C|f⟧ ce matin et ⟦12 °C|x⟧ cet après-midi, avec ⟦80 %|x⟧ de risque d'averses.",
            "Températures entre ⟦-1|f⟧ et ⟦8 °C|f⟧ ; l'écart est de ⟦9 °C|c⟧ dans la journée. Rafales à "
            "⟦35 km/h|f⟧.",
        ],
    },
    # ------------------------------------------------------------------ 4. a company record
    {
        "id": "company-fr",
        "lang": "fr",
        "evidence": [
            {"origin": "tool", "label": "Fiche entreprise", "tool": "find_company", "text":
             "DUPONT MENUISERIE SAS — SIREN 552 100 554 — créée le 14/03/2009 — 18 rue des Lilas, 69007 Lyon — "
             "NAF 16.23Z — effectif 20 à 49 salariés (2023) — chiffre d'affaires 2023 : 4 812 300 € ; résultat net "
             "2023 : 287 450 € ; chiffre d'affaires 2022 : 4 395 000 €",
             "source": {"label": "Annuaire des entreprises (INSEE, INPI)"}, "license": {"label": "Licence Ouverte 2.0"}},
        ],
        "answers": [
            "Dupont Menuiserie (SIREN ⟦552 100 554|f⟧) a été créée le ⟦14 mars 2009|f⟧ à Lyon. En 2023, elle a "
            "réalisé ⟦4,8 M€|f⟧ de chiffre d'affaires pour un résultat net de ⟦287 450 €|f⟧.",
            "Son chiffre d'affaires est passé de ⟦4 395 000 €|f⟧ en 2022 à ⟦4 812 300 €|f⟧ en 2023, soit une hausse "
            "de ⟦9,5 %|c⟧.",
            "L'entreprise emploie ⟦35 salariés|x⟧ et affiche une marge nette de ⟦6 %|c⟧.",
            "Créée en ⟦2009|f⟧, l'entreprise a gagné ⟦417 300 €|c⟧ de chiffre d'affaires en un an. Son résultat net "
            "atteint ⟦312 000 €|x⟧.",
            "Dupont Menuiserie, ⟦69007|f⟧ Lyon : CA ⟦4,81 millions d'euros|f⟧ en 2023 et ⟦5,2 millions|x⟧ visés en "
            "2024.",
        ],
    },
    # ------------------------------------------------------------------ 5. a web page with statistics
    {
        "id": "page-insee",
        "lang": "fr",
        "evidence": [
            {"origin": "tool", "label": "Taux de chômage — Insee", "tool": "read_page", "n": 1, "text":
             "URL: https://www.insee.fr/fr/statistiques/chomage-t3-2026\nTitle: Taux de chômage — Insee\n"
             "Au troisième trimestre 2026, le taux de chômage au sens du BIT est de 7,4 % de la population active en "
             "France (hors Mayotte), après 7,3 % au trimestre précédent. Le nombre de chômeurs s'établit à "
             "2,3 millions de personnes. Le taux de chômage des 15-24 ans atteint 18,9 %. Publié le 13/11/2026."},
        ],
        "answers": [
            "Le taux de chômage est de ⟦7,4 %|f⟧ au troisième trimestre 2026, en hausse de ⟦0,1 point|c⟧ "
            "[1]. Cela représente ⟦2,3 millions|f⟧ de chômeurs.",
            "Selon l'Insee, ⟦7,4 %|f⟧ des actifs sont au chômage, et ⟦18,9 %|f⟧ chez les 15-24 ans (chiffres publiés "
            "le ⟦13 novembre 2026|f⟧).",
            "Le chômage atteint ⟦7,4 %|f⟧, son plus haut niveau depuis ⟦2021|x⟧, avec ⟦2,5 millions|x⟧ de "
            "demandeurs d'emploi.",
            "Le taux de chômage des jeunes (⟦18,9 %|f⟧) est plus de deux fois supérieur à la moyenne (⟦7,4 %|f⟧). "
            "Il était de ⟦7,3 %|f⟧ le trimestre précédent.",
        ],
    },
    # ------------------------------------------------------------------ 6. an analysed table
    {
        "id": "table-sales",
        "lang": "fr",
        "evidence": [
            {"origin": "table", "label": "ventes-2026.xlsx", "tool": "data", "text":
             "Région | CA (€)\nÎle-de-France | 412 800\nAuvergne-Rhône-Alpes | 268 350\nOccitanie | 154 900\n"
             "Hauts-de-France | 121 450\nBretagne | 98 700\nTotal | 1 056 200\nlignes : 1 248"},
            {"origin": "request", "label": "Votre message", "text": "CA par région"},
        ],
        "answers": [
            "L'Île-de-France arrive en tête avec ⟦412 800 €|f⟧, soit ⟦39,1 %|c⟧ du total de ⟦1 056 200 €|f⟧. "
            "Auvergne-Rhône-Alpes suit avec ⟦268 350 €|f⟧.",
            "Le chiffre d'affaires total atteint ⟦1,06 M€|f⟧ sur ⟦1 248|f⟧ lignes. La Bretagne ferme la marche "
            "(⟦98 700 €|f⟧).",
            "L'Île-de-France pèse ⟦45 %|x⟧ des ventes, loin devant l'Occitanie (⟦154 900 €|f⟧).",
            "L'écart entre l'Île-de-France et Auvergne-Rhône-Alpes est de ⟦144 450 €|c⟧. Les Hauts-de-France "
            "réalisent ⟦121 450 €|f⟧.",
            "Le CA moyen par région est de ⟦235 000 €|x⟧ ; la Bretagne a progressé de ⟦8 %|x⟧.",
        ],
    },
    # ------------------------------------------------------------------ 7. the calculator: a loan
    {
        "id": "calc-loan",
        "lang": "fr",
        "evidence": [
            {"origin": "calc", "label": "Calculatrice Bird", "tool": "calc", "text":
             "title : Mensualité d'un prêt\nCapital : 200 000\nDurée (ans) : 20\nTaux annuel : 3,5\n"
             "Mensualité : 1 159,92\nCoût total des intérêts : 78 380,80\nMontant total remboursé : 278 380,80"},
            {"origin": "request", "label": "Votre message", "text":
             "mensualité d'un prêt de 200 000 € sur 20 ans à 3,5 %"},
        ],
        "answers": [
            "Pour un prêt de ⟦200 000 €|f⟧ sur 20 ans à ⟦3,5 %|f⟧, la mensualité est de ⟦1 159,92 €|f⟧. Les "
            "intérêts coûtent ⟦78 380,80 €|f⟧ au total.",
            "Vous rembourserez ⟦1 160 €|f⟧ par mois, soit ⟦278 380,80 €|f⟧ au total.",
            "La mensualité s'élève à ⟦1 159,92 €|f⟧, hors assurance (environ ⟦40 €|x⟧ par mois en plus).",
            "Mensualité : ⟦1 195,92 €|x⟧ ; coût du crédit : ⟦78 380,80 €|f⟧, soit ⟦39,2 %|c⟧ du capital emprunté.",
        ],
    },
    # ------------------------------------------------------------------ 8. quotes in the user's message
    {
        "id": "quotes-request",
        "lang": "fr",
        "evidence": [
            {"origin": "request", "label": "Votre message", "text":
             "3 devis : 1 250 €, 980 € et 1 410 € HT, lequel est le moins cher TTC à 20 % ?"},
            {"origin": "calc", "label": "Calculatrice Bird", "tool": "calc", "text":
             "Montant HT : 980\nTVA 20 % : 196\nMontant TTC : 1 176"},
        ],
        "answers": [
            "Le devis le moins cher est celui à ⟦980 €|f⟧ HT, soit ⟦1 176 €|f⟧ TTC avec une TVA de ⟦196 €|f⟧.",
            "Le deuxième devis (⟦980 €|f⟧ HT) l'emporte : ⟦1 176 € TTC|f⟧, contre ⟦1 500 €|c⟧ TTC pour le premier "
            "et ⟦1 692 €|c⟧ pour le troisième.",
            "Le moins cher revient à ⟦1 176 €|f⟧ TTC ; vous économisez ⟦270 €|c⟧ HT par rapport au devis à "
            "⟦1 250 €|f⟧.",
            "Le devis à ⟦980 €|f⟧ HT coûte ⟦1 186 €|x⟧ TTC.",
        ],
    },
    # ------------------------------------------------------------------ 9. a letter with a deadline (dates)
    {
        "id": "letter-dates",
        "lang": "fr",
        "evidence": [
            {"origin": "file", "label": "courrier-urssaf.pdf", "tool": "read_file", "text":
             "[page 1]\nURSSAF Rhône-Alpes — Lyon, le 25 novembre 2026\nObjet : mise en demeure\nMontant des "
             "cotisations dues : 3 482,00 € ; majorations de retard : 174,10 €.\nVous disposez d'un délai d'un mois "
             "à compter de la réception pour régulariser.\n[page 2]\nRéférence : 2026-MD-55821. Total réclamé : "
             "3 656,10 €."},
        ],
        "answers": [
            "L'Urssaf vous réclame ⟦3 656,10 €|f⟧ : ⟦3 482 €|f⟧ de cotisations et ⟦174,10 €|f⟧ de majorations. Le "
            "courrier est daté du ⟦25 novembre 2026|f⟧ et vous avez un mois pour régulariser.",
            "Mise en demeure du ⟦25/11/2026|f⟧ : total réclamé ⟦3 656,10 €|f⟧. Les majorations représentent "
            "⟦5 %|c⟧ des cotisations.",
            "Vous devez ⟦3 656,10 €|f⟧ avant le ⟦31 décembre 2026|x⟧, sinon une majoration de ⟦10 %|x⟧ "
            "s'appliquera.",
            "Le courrier réclame ⟦3 482 €|f⟧ de cotisations ; les majorations de ⟦147,10 €|x⟧ portent le total à "
            "⟦3 656,10 €|f⟧.",
        ],
    },
    # ------------------------------------------------------------------ 10. history with a tool (known dates)
    {
        "id": "history-known",
        "lang": "fr",
        "evidence": [
            {"origin": "tool", "label": "Tour Eiffel — Wikipédia", "tool": "lookup_entity", "n": 1, "text":
             "URL: https://fr.wikipedia.org/wiki/Tour_Eiffel\nTitle: Tour Eiffel\nLa tour Eiffel est une tour de fer "
             "puddlé de 330 mètres de hauteur (avec antennes) située à Paris. Construite en deux ans par Gustave "
             "Eiffel et ses collaborateurs pour l'Exposition universelle de Paris de 1889. Elle a accueilli "
             "5,9 millions de visiteurs en 2023.",
             "license": {"label": "CC BY-SA 4.0"}},
        ],
        "answers": [
            "La tour Eiffel mesure ⟦330 mètres|f⟧ et a été construite pour l'Exposition universelle de ⟦1889|f⟧. "
            "Elle a accueilli ⟦5,9 millions|f⟧ de visiteurs en ⟦2023|f⟧.",
            "Inaugurée le ⟦31 mars 1889|k⟧, la tour Eiffel culmine à ⟦330 m|f⟧. Elle fut la plus haute structure du "
            "monde jusqu'en ⟦1930|k⟧.",
            "La tour pèse ⟦10 100 tonnes|x⟧ et reçoit ⟦7 millions|x⟧ de visiteurs par an.",
            "Construite en deux ans pour ⟦1889|f⟧, elle a dépassé les ⟦5,9 millions de visiteurs|f⟧ en 2023. "
            "La Révolution française de ⟦1789|k⟧ avait cent ans.",
        ],
    },
    # ------------------------------------------------------------------ 11. English: an invoice
    {
        "id": "invoice-en",
        "lang": "en",
        "evidence": [
            {"origin": "file", "label": "invoice-4471.pdf", "tool": "read_file", "text":
             "[page 1]\nINVOICE #4471\nDate: November 18, 2026\nDue date: December 18, 2026\nWeb design — 32 h x "
             "$85.00 = $2,720.00\nHosting (12 months) — $348.00\nSubtotal: $3,068.00\nSales tax (8.25%): $253.11\n"
             "Total due: $3,321.11"},
        ],
        "answers": [
            "Invoice #4471 totals ⟦$3,321.11|f⟧, including ⟦$253.11|f⟧ of sales tax at ⟦8.25%|f⟧. It is due on "
            "⟦December 18, 2026|f⟧.",
            "You owe ⟦$3,321.11|f⟧: ⟦$2,720.00|f⟧ for 32 hours of web design at ⟦$85|f⟧ an hour, plus ⟦$348|f⟧ of "
            "hosting.",
            "The total is about ⟦$3,300|f⟧, due ⟦12/18/2026|f⟧.",
            "Total due: ⟦$3,231.11|x⟧. Late payments incur a ⟦1.5%|x⟧ monthly fee.",
            "Web design accounts for ⟦88.7%|c⟧ of the subtotal (⟦$3,068|f⟧).",
        ],
    },
    # ------------------------------------------------------------------ 12. English: a web page
    {
        "id": "page-en",
        "lang": "en",
        "evidence": [
            {"origin": "tool", "label": "Global EV Outlook — IEA", "tool": "read_page", "n": 1, "text":
             "URL: https://www.iea.org/reports/global-ev-outlook-2026\nTitle: Global EV Outlook 2026\nElectric car "
             "sales reached 17.3 million in 2025, up from 13.9 million in 2024. Electric cars accounted for 21% of "
             "all cars sold worldwide. China represented 64% of global sales."},
        ],
        "answers": [
            "Electric car sales reached ⟦17.3 million|f⟧ in ⟦2025|f⟧, up ⟦24.5%|c⟧ from ⟦13.9 million|f⟧ in 2024 [1].",
            "EVs made up ⟦21%|f⟧ of all new cars, and China alone accounted for ⟦64%|f⟧ of sales.",
            "Sales grew by ⟦3.4 million|c⟧ units, and Europe's share fell to ⟦18%|x⟧.",
            "About ⟦17 million|f⟧ electric cars were sold, one in five new cars, with prices down ⟦12%|x⟧.",
        ],
    },
    # ------------------------------------------------------------------ 13. web search snippets
    {
        "id": "search-snippets",
        "lang": "fr",
        "evidence": [
            {"origin": "tool", "label": "Recherche web", "tool": "web_search", "text":
             "1. SMIC 2026 : le montant au 1er janvier — service-public.fr\nURL: https://www.service-public.fr/smic\n"
             "Le SMIC horaire brut est de 12,02 € au 1er janvier 2026, soit 1 823,03 € brut mensuels pour 35 heures "
             "par semaine.\n2. Revalorisation du SMIC — Ministère du Travail\nURL: https://travail-emploi.gouv.fr/smic\n"
             "Hausse de 1,18 % au 1er janvier 2026."},
        ],
        "answers": [
            "Le SMIC horaire brut est de ⟦12,02 €|f⟧ depuis le ⟦1er janvier 2026|f⟧, soit ⟦1 823,03 €|f⟧ brut par "
            "mois pour 35 heures.",
            "Le SMIC a augmenté de ⟦1,18 %|f⟧ au 1er janvier : ⟦1 823 €|f⟧ brut mensuels.",
            "Le SMIC net mensuel est d'environ ⟦1 426 €|x⟧, pour ⟦151,67 heures|x⟧ de travail.",
            "Le SMIC brut est de ⟦12,02 €|f⟧ de l'heure, en hausse de ⟦2 %|x⟧.",
        ],
    },
    # ------------------------------------------------------------------ 14. energy figures (open data)
    {
        "id": "energy-eco2mix",
        "lang": "fr",
        "evidence": [
            {"origin": "tool", "label": "éCO2mix — RTE", "tool": "energy_now", "text":
             "France, 04/12/2026 à 14:15 — consommation : 62 480 MW ; production nucléaire : 45 120 MW ; éolien : "
             "9 870 MW ; solaire : 3 210 MW ; hydraulique : 7 450 MW ; gaz : 2 980 MW. Intensité carbone : "
             "28 gCO2/kWh. Prévision du pic à 19:00 : 71 300 MW.",
             "source": {"label": "RTE éCO2mix"}, "license": {"label": "Licence Ouverte 2.0"}},
        ],
        "answers": [
            "En ce moment, la France consomme ⟦62 480 MW|f⟧, avec une intensité carbone très basse de "
            "⟦28 gCO2/kWh|f⟧. Le nucléaire fournit ⟦45 120 MW|f⟧.",
            "Le pic du soir est attendu à ⟦19 h|f⟧, à ⟦71 300 MW|f⟧, soit ⟦8 820 MW|c⟧ de plus qu'à ⟦14 h 15|f⟧.",
            "L'éolien produit ⟦9 870 MW|f⟧ et le solaire ⟦3 210 MW|f⟧ ; ensemble, ⟦13 080 MW|c⟧.",
            "Le nucléaire couvre ⟦72 %|c⟧ de la consommation, et les renouvelables ⟦35 %|x⟧.",
            "L'intensité carbone est de ⟦32 gCO2/kWh|x⟧, l'une des plus basses d'Europe.",
        ],
    },
    # ------------------------------------------------------------------ 15. a meeting in the user's words (times)
    {
        "id": "meeting-times",
        "lang": "fr",
        "evidence": [
            {"origin": "request", "label": "Votre message", "text":
             "Écris un mail pour décaler la réunion budget du mardi 8 décembre 14 h 30 au jeudi 10 décembre à 10 h, "
             "salle 4."},
        ],
        "answers": [
            "Voici le mail : la réunion budget initialement prévue le ⟦mardi 8 décembre|f⟧ à ⟦14 h 30|f⟧ est décalée "
            "au jeudi ⟦10 décembre|f⟧ à ⟦10 h|f⟧, en salle 4.",
            "Proposition : « Bonjour à tous, la réunion budget est déplacée au ⟦10 décembre|f⟧ à ⟦10 h|f⟧. »",
            "Le mail décale la réunion au ⟦11 décembre|x⟧ à ⟦10 h|f⟧.",
            "La réunion passe du 8 au ⟦10 décembre|f⟧, et durera ⟦90 minutes|x⟧.",
        ],
    },
    # ------------------------------------------------------------------ 16. accounting figures (FEC-like engine)
    {
        "id": "ledger-sig",
        "lang": "fr",
        "evidence": [
            {"origin": "table", "label": "FEC 2025 — 18 422 écritures", "tool": "ledger", "text":
             "Chiffre d'affaires (70) : 2 145 380,12\nAchats consommés (60) : 812 440,55\nCharges externes (61-62) : "
             "402 118,90\nValeur ajoutée : 930 820,67\nCharges de personnel (64) : 611 905,30\nImpôts et taxes (63) : "
             "38 412,00\nEBE : 280 503,37\nTrésorerie 512 au 31/12/2025 : 184 266,04\nDSO : 47 jours\nDPO : 58 jours"},
        ],
        "answers": [
            "Votre chiffre d'affaires 2025 atteint ⟦2 145 380,12 €|f⟧ et l'EBE ⟦280 503,37 €|f⟧, soit ⟦13,1 %|c⟧ du "
            "chiffre d'affaires.",
            "La valeur ajoutée s'élève à ⟦930 820,67 €|f⟧. Après ⟦611 905,30 €|f⟧ de charges de personnel et "
            "⟦38 412 €|f⟧ d'impôts et taxes, il reste un EBE de ⟦280 503,37 €|f⟧.",
            "Vos clients paient en ⟦47 jours|f⟧ et vous payez vos fournisseurs en ⟦58 jours|f⟧ : un écart favorable "
            "de ⟦11 jours|c⟧.",
            "La trésorerie au ⟦31/12/2025|f⟧ est de ⟦184 266,04 €|f⟧, en hausse de ⟦22 %|x⟧ sur un an.",
            "Le résultat net est de ⟦168 200 €|x⟧ et le taux de marge brute de ⟦62,1 %|c⟧.",
        ],
    },
    # ------------------------------------------------------------------ 17. population, open data
    {
        "id": "opendata-population",
        "lang": "fr",
        "evidence": [
            {"origin": "tool", "label": "Insee — populations légales", "tool": "commune_info", "text":
             "Annecy (74010) — population municipale 2022 : 131 715 habitants ; 2016 : 126 924 habitants. Superficie "
             "66,94 km². Densité : 1 968 hab./km². Code postal 74000.",
             "source": {"label": "Insee, recensement de la population"}, "license": {"label": "Licence Ouverte 2.0"}},
        ],
        "answers": [
            "Annecy compte ⟦131 715 habitants|f⟧ (population municipale ⟦2022|f⟧), pour une superficie de "
            "⟦66,94 km²|f⟧.",
            "Sa population a augmenté de ⟦4 791|c⟧ habitants depuis ⟦2016|f⟧, soit ⟦+3,8 %|c⟧.",
            "Avec ⟦1 968|f⟧ habitants au km², Annecy est très dense. Elle est la ⟦3e|-⟧ ville de Haute-Savoie avec "
            "⟦132 000|f⟧ habitants.",
            "Annecy compte environ ⟦140 000 habitants|x⟧ et son agglomération ⟦210 000|x⟧.",
        ],
    },
    # ------------------------------------------------------------------ 18. a recipe scaled (request + calc)
    {
        "id": "recipe-scale",
        "lang": "fr",
        "evidence": [
            {"origin": "request", "label": "Votre message", "text":
             "Ma recette de crêpes pour 4 : 250 g de farine, 4 œufs, 500 ml de lait, 50 g de beurre. Adapte pour 10 "
             "personnes."},
        ],
        "answers": [
            "Pour 10 personnes : ⟦625 g|c⟧ de farine, 10 œufs, ⟦1,25 l|c⟧ de lait et ⟦125 g|c⟧ de beurre.",
            "Il faut multiplier par ⟦2,5|c⟧ : la base de ⟦250 g|f⟧ de farine devient ⟦750 g|x⟧.",
            "Gardez ⟦50 g|f⟧ de beurre par fournée de ⟦500 ml|f⟧ de lait.",
        ],
    },
    # ------------------------------------------------------------------ 19. stock quote
    {
        "id": "stock-quote",
        "lang": "fr",
        "evidence": [
            {"origin": "tool", "label": "Cours de bourse", "tool": "stock_quote", "text":
             "Air Liquide (AI.PA) — 04/12/2026 17:35 — dernier cours : 172,46 € ; variation : +1,28 % ; ouverture "
             "170,30 € ; plus haut 173,10 € ; plus bas 169,94 € ; volume 812 450 titres. Sur un an : +9,7 %.",
             "source": {"label": "Euronext (différé 15 min)"}, "license": {"label": "usage personnel"}},
        ],
        "answers": [
            "Air Liquide clôture à ⟦172,46 €|f⟧, en hausse de ⟦1,28 %|f⟧ sur la séance et de ⟦9,7 %|f⟧ sur un an.",
            "L'action a évolué entre ⟦169,94 €|f⟧ et ⟦173,10 €|f⟧, avec ⟦812 450|f⟧ titres échangés.",
            "Le titre gagne ⟦2,16 €|c⟧ par rapport à l'ouverture (⟦170,30 €|f⟧).",
            "Air Liquide vaut ⟦174,20 €|x⟧ et verse un dividende de ⟦3,20 €|x⟧.",
        ],
    },
    # ------------------------------------------------------------------ 20. no evidence beyond the request (plan)
    {
        "id": "plan-request",
        "lang": "fr",
        "evidence": [
            {"origin": "request", "label": "Votre message", "text":
             "Forfait A : 14,90 € par mois ou 149 € par an. Lequel est le moins cher sur deux ans ?"},
        ],
        "answers": [
            "Sur deux ans, le forfait mensuel coûte ⟦357,60 €|c⟧ et l'annuel ⟦298 €|c⟧ : l'annuel est moins cher.",
            "L'abonnement annuel (⟦149 €|f⟧) revient moins cher que ⟦14,90 €|f⟧ par mois.",
            "Vous économisez ⟦59,60 €|c⟧ sur deux ans avec la formule annuelle.",
        ],
    },
    # ------------------------------------------------------------------ 21. an analysed table, English
    {
        "id": "table-en",
        "lang": "en",
        "evidence": [
            {"origin": "table", "label": "q3-tickets.csv", "tool": "data", "text":
             "Team | Tickets | Avg. resolution (h)\nSupport | 1,482 | 6.4\nBilling | 611 | 11.2\nTech | 905 | 19.8\n"
             "Total | 2,998 | 11.1"},
        ],
        "answers": [
            "Support handled ⟦1,482|f⟧ tickets, nearly half of the ⟦2,998|f⟧ total, with the fastest average "
            "resolution (⟦6.4 h|f⟧).",
            "Tech is the slowest team at ⟦19.8 hours|f⟧ per ticket, ⟦13.4 hours|c⟧ more than Support.",
            "Billing closed ⟦611|f⟧ tickets, ⟦20.4%|c⟧ of the total.",
            "Overall resolution time improved by ⟦15%|x⟧ compared with Q2, to ⟦10.5 hours|x⟧.",
        ],
    },
    # ------------------------------------------------------------------ 22. a contract read (articles, amounts)
    {
        "id": "contract-file",
        "lang": "fr",
        "evidence": [
            {"origin": "file", "label": "bail-commercial.pdf", "tool": "read_file", "text":
             "[page 1]\nBAIL COMMERCIAL\nArticle 3 — Durée : neuf années entières et consécutives à compter du "
             "1er janvier 2025.\nArticle 5 — Loyer : 24 000 € HT par an, payable trimestriellement d'avance, soit "
             "6 000 € HT par trimestre.\n[page 2]\nArticle 6 — Dépôt de garantie : 6 000 €.\nArticle 7 — Indexation "
             "annuelle sur l'ILC, indice de référence 133,04.\n[page 4]\nArticle 14 — Préavis : 6 mois."},
        ],
        "answers": [
            "Le bail court sur neuf ans à compter du ⟦1er janvier 2025|f⟧, pour un loyer de ⟦24 000 €|f⟧ HT par an "
            "(⟦6 000 €|f⟧ par trimestre). L'article 6 prévoit un dépôt de garantie de ⟦6 000 €|f⟧.",
            "Le loyer est indexé sur l'ILC (indice de référence ⟦133,04|f⟧) et le préavis est de 6 mois (article 14).",
            "Le loyer mensuel est donc de ⟦2 400 €|x⟧ HT, et le bail se termine le ⟦31 décembre 2035|x⟧.",
            "Le dépôt de garantie (⟦6 000 €|f⟧) équivaut à ⟦25 %|c⟧ du loyer annuel. Une indexation de ⟦3,5 %|x⟧ "
            "est prévue.",
        ],
    },
    # ------------------------------------------------------------------ 23. Python computation result
    {
        "id": "python-result",
        "lang": "fr",
        "evidence": [
            {"origin": "tool", "label": "Calcul Python", "tool": "run_python", "text":
             "moyenne = 14.2875\nmediane = 13.5\necart_type = 3.1846\nn = 24\nmax = 19.5\nmin = 8.0"},
        ],
        "answers": [
            "La moyenne de la classe est de ⟦14,29|f⟧ sur 20, la médiane de ⟦13,5|f⟧, avec un écart-type de "
            "⟦3,18|f⟧.",
            "Les notes vont de ⟦8|-⟧ à ⟦19,5|f⟧ sur ⟦24|f⟧ élèves : un écart de ⟦11,5 points|c⟧.",
            "La moyenne est de ⟦14,3|f⟧, et ⟦62 %|x⟧ des élèves ont plus de ⟦12|-⟧.",
            "Moyenne ⟦14,8|x⟧, médiane ⟦13,5|f⟧.",
        ],
    },
    # ------------------------------------------------------------------ 24. follow-up on an earlier user figure
    {
        "id": "conversation-figure",
        "lang": "fr",
        "evidence": [
            {"origin": "conversation", "label": "Plus haut dans l'échange", "text":
             "Mon budget marketing 2026 est de 48 000 €, dont 18 000 € de salons."},
            {"origin": "request", "label": "Votre message", "text": "et si je réduis les salons de moitié ?"},
        ],
        "answers": [
            "En réduisant les salons de moitié, vous passez de ⟦18 000 €|f⟧ à ⟦9 000 €|c⟧, et votre budget total de "
            "⟦48 000 €|f⟧ à ⟦39 000 €|c⟧.",
            "Vous libérez ⟦9 000 €|c⟧, soit ⟦18,75 %|c⟧ du budget.",
            "Les salons représentaient ⟦37,5 %|c⟧ de votre budget de ⟦48 000 €|f⟧.",
        ],
    },
    # ------------------------------------------------------------------ 25. English: weather + dates
    {
        "id": "weather-en",
        "lang": "en",
        "evidence": [
            {"origin": "tool", "label": "Weather", "tool": "get_weather", "text":
             "London, Friday December 4, 2026: 7 °C at 9:00, high 10 °C, low 4 °C. Rain: 5.1 mm, probability 85%. "
             "Wind: 26 km/h, gusts 54 km/h. Sunrise 07:48, sunset 15:52.",
             "source": {"label": "MET Norway"}, "license": {"label": "CC BY 4.0"}},
        ],
        "answers": [
            "London will see ⟦85%|f⟧ chance of rain today (⟦5.1 mm|f⟧), with a high of ⟦10 °C|f⟧ and gusts up to "
            "⟦54 km/h|f⟧.",
            "Sunset is at ⟦15:52|f⟧, sunrise at ⟦07:48|f⟧.",
            "Temperatures range from ⟦4 °C|f⟧ to ⟦10 °C|f⟧ on ⟦December 4|f⟧.",
            "Expect ⟦12 mm|x⟧ of rain and a high of ⟦13 °C|x⟧.",
        ],
    },
    # ------------------------------------------------------------------ 26. places (distances, ratings)
    {
        "id": "places",
        "lang": "fr",
        "evidence": [
            {"origin": "tool", "label": "Lieux", "tool": "find_places", "text":
             "1. Boulangerie Ménard — 12 rue de la République, 69002 Lyon — à 350 m — ouvert jusqu'à 19 h 30\n"
             "2. Maison Pignol — 8 place Bellecour, 69002 Lyon — à 620 m — ouvert jusqu'à 20 h\n3. Le Fournil — "
             "4 rue Mercière — à 1,2 km",
             "source": {"label": "OpenStreetMap"}, "license": {"label": "ODbL"}},
        ],
        "answers": [
            "La boulangerie la plus proche est la Boulangerie Ménard, à ⟦350 m|f⟧, ouverte jusqu'à ⟦19 h 30|f⟧. "
            "Maison Pignol est à ⟦620 m|f⟧ (jusqu'à ⟦20 h|f⟧).",
            "Le Fournil est à ⟦1,2 km|f⟧, soit environ ⟦15 minutes|x⟧ à pied.",
            "Boulangerie Ménard : ⟦69002|f⟧ Lyon, à ⟦300 m|x⟧ de vous, note de ⟦4,6|x⟧.",
        ],
    },
    # ------------------------------------------------------------------ 27. a two-year comparison in a pasted table
    {
        "id": "pasted-table",
        "lang": "fr",
        "evidence": [
            {"origin": "request", "label": "Votre message", "text":
             "Analyse : Charges 2024 / 2025\nÉnergie | 18 400 | 21 900\nLoyer | 36 000 | 36 000\nAssurances | 4 250 | "
             "4 680\nTotal | 58 650 | 62 580"},
        ],
        "answers": [
            "Les charges passent de ⟦58 650 €|f⟧ à ⟦62 580 €|f⟧, soit ⟦+3 930 €|c⟧ (⟦+6,7 %|c⟧).",
            "La hausse vient surtout de l'énergie : ⟦+3 500 €|c⟧, soit ⟦+19 %|c⟧. Le loyer reste stable à "
            "⟦36 000 €|f⟧.",
            "Les assurances augmentent de ⟦430 €|c⟧ (⟦+10,1 %|c⟧).",
            "L'énergie représente ⟦35 %|c⟧ des charges 2025 et devrait atteindre ⟦25 000 €|x⟧ en 2026.",
        ],
    },
    # ------------------------------------------------------------------ 28. fuel prices (open data)
    {
        "id": "fuel",
        "lang": "fr",
        "evidence": [
            {"origin": "tool", "label": "Prix des carburants", "tool": "fuel_prices", "text":
             "Station TotalEnergies, 21 avenue Jean Jaurès, 69007 Lyon — mise à jour 04/12/2026 08:12 — Gazole : "
             "1,689 €/l ; SP95-E10 : 1,749 €/l ; SP98 : 1,829 €/l. Station Auchan Saint-Priest — Gazole : 1,612 €/l ; "
             "SP95-E10 : 1,679 €/l.",
             "source": {"label": "prix-carburants.gouv.fr"}, "license": {"label": "Licence Ouverte 2.0"}},
        ],
        "answers": [
            "Le gazole le moins cher est chez Auchan Saint-Priest à ⟦1,612 €|f⟧ le litre, contre ⟦1,689 €|f⟧ chez "
            "TotalEnergies.",
            "Un plein de ⟦50 litres|x⟧ de SP95-E10 coûte ⟦83,95 €|x⟧ chez Auchan.",
            "Vous économisez ⟦0,077 €|c⟧ par litre de gazole chez Auchan.",
            "Le SP98 est à ⟦1,83 €|f⟧ ; le gazole à ⟦1,59 €|x⟧.",
        ],
    },
    # ------------------------------------------------------------------ 29. English: request-only arithmetic
    {
        "id": "plan-en",
        "lang": "en",
        "evidence": [
            {"origin": "request", "label": "Your message", "text":
             "A plan costs $14.90 a month or $149 a year: which is cheaper over two years, and by how much?"},
            {"origin": "calc", "label": "Bird calculator", "tool": "calc", "text":
             "Monthly over 24 months : 357.60\nYearly over 2 years : 298\nDifference : 59.60"},
        ],
        "answers": [
            "The yearly plan is cheaper: ⟦$298|f⟧ over two years versus ⟦$357.60|f⟧, a saving of ⟦$59.60|f⟧.",
            "Paying ⟦$149|f⟧ a year beats ⟦$14.90|f⟧ a month by ⟦$59.60|f⟧ over two years, about ⟦16.7%|c⟧.",
            "You save ⟦$65|x⟧ with the annual plan.",
        ],
    },
    # ------------------------------------------------------------------ 30. a deadline computed in working days
    {
        "id": "workdays",
        "lang": "fr",
        "evidence": [
            {"origin": "tool", "label": "Calendrier", "tool": "work_calendar", "text":
             "Départ : 04/12/2026 ; délai : 15 jours ouvrés ; jours fériés exclus : 25/12/2026, 01/01/2027 ; "
             "échéance : 28/12/2026 (lundi)."},
        ],
        "answers": [
            "Avec ⟦15 jours ouvrés|f⟧ à partir du ⟦4 décembre 2026|f⟧, l'échéance tombe le ⟦lundi 28 décembre "
            "2026|f⟧ (Noël, le ⟦25 décembre|f⟧, est exclu).",
            "Votre date limite est le ⟦28/12/2026|f⟧.",
            "L'échéance est le ⟦24 décembre 2026|x⟧.",
        ],
    },
    # ------------------------------------------------------------------ 31. a deck of figures from two sources
    {
        "id": "two-pages",
        "lang": "fr",
        "evidence": [
            {"origin": "tool", "label": "Baromètre du numérique 2026 — Arcep", "tool": "read_page", "n": 1, "text":
             "URL: https://www.arcep.fr/barometre-2026\nTitle: Baromètre du numérique 2026\n94 % des Français "
             "possèdent un smartphone. 38 % des actifs télétravaillent au moins un jour par semaine (+4 points sur un "
             "an)."},
            {"origin": "tool", "label": "Usages de l'IA — Crédoc", "tool": "read_page", "n": 2, "text":
             "URL: https://www.credoc.fr/ia-2026\nTitle: Usages de l'IA générative\n41 % des Français de 18 ans et plus "
             "ont utilisé une IA générative en 2026, contre 26 % en 2025."},
        ],
        "answers": [
            "⟦94 %|f⟧ des Français ont un smartphone [1] et ⟦41 %|f⟧ ont déjà utilisé une IA générative [2], soit "
            "⟦15 points|c⟧ de plus qu'en ⟦2025|f⟧.",
            "Le télétravail concerne ⟦38 %|f⟧ des actifs, en hausse de ⟦4 points|f⟧ [1].",
            "L'usage de l'IA a progressé de ⟦57,7 %|c⟧ en un an, et ⟦62 %|x⟧ des moins de 25 ans l'utilisent chaque "
            "semaine.",
            "Près de 9 Français sur 10 ont un smartphone et ⟦40 %|x⟧ utilisent l'IA.",
        ],
    },
    # ------------------------------------------------------------------ 32. salary computation (calc)
    {
        "id": "salary",
        "lang": "fr",
        "evidence": [
            {"origin": "calc", "label": "Calculatrice Bird", "tool": "calc", "text":
             "Salaire brut annuel : 42 000\nSalaire brut mensuel : 3 500\nSalaire net mensuel estimé : 2 730\n"
             "Taux de cotisations : 22"},
            {"origin": "request", "label": "Votre message", "text": "42 000 € brut par an, ça fait combien net par mois ?"},
        ],
        "answers": [
            "⟦42 000 €|f⟧ brut par an correspondent à ⟦3 500 €|f⟧ brut par mois, soit environ ⟦2 730 €|f⟧ net "
            "(cotisations d'environ ⟦22 %|f⟧).",
            "Vous toucherez à peu près ⟦2 730 €|f⟧ net par mois, ou ⟦2 520 €|x⟧ après prélèvement à la source.",
            "Le net mensuel est d'environ ⟦2 800 €|x⟧.",
        ],
    },
    # ------------------------------------------------------------------ 33. English: company filing
    {
        "id": "company-en",
        "lang": "en",
        "evidence": [
            {"origin": "tool", "label": "Company record", "tool": "find_company", "text":
             "NORTHWIND LTD — company number 08412345 — incorporated 2 March 2013 — registered office: 21 Baker "
             "Street, London NW1 6XE — turnover 2025: £12,450,000; profit before tax: £1,184,000; employees: 86",
             "source": {"label": "Companies House"}, "license": {"label": "Open Government Licence v3.0"}},
        ],
        "answers": [
            "Northwind Ltd was incorporated on ⟦2 March 2013|f⟧ and had a turnover of ⟦£12.45 million|f⟧ in 2025, with "
            "a pre-tax profit of ⟦£1,184,000|f⟧ (⟦9.5%|c⟧ margin).",
            "The company employs ⟦86|f⟧ people and is based in London.",
            "Northwind's turnover grew by ⟦14%|x⟧ to ⟦£12.5m|f⟧.",
            "Revenue per employee is about ⟦£160,000|x⟧.",
        ],
    },
    # ------------------------------------------------------------------ 34. pages with a page number (file pages)
    {
        "id": "report-pages",
        "lang": "fr",
        "evidence": [
            {"origin": "file", "label": "rapport-annuel-2025.pdf", "tool": "read_file", "text":
             "[page 1]\nRapport annuel 2025\n[page 3]\nEffectif au 31 décembre 2025 : 1 240 collaborateurs, dont 46 % "
             "de femmes.\n[page 7]\nChiffre d'affaires : 318,6 M€ (+7,2 %). Résultat opérationnel : 41,2 M€.\n"
             "[page 12]\nÉmissions de CO2 (scopes 1 et 2) : 8 420 tCO2e, en baisse de 11 %."},
        ],
        "answers": [
            "En 2025, le groupe compte ⟦1 240 collaborateurs|f⟧ (⟦46 %|f⟧ de femmes) et réalise ⟦318,6 M€|f⟧ de "
            "chiffre d'affaires, en hausse de ⟦7,2 %|f⟧.",
            "La marge opérationnelle atteint ⟦12,9 %|c⟧ (⟦41,2 M€|f⟧ de résultat opérationnel).",
            "Les émissions baissent de ⟦11 %|f⟧, à ⟦8 420 tCO2e|f⟧.",
            "Le chiffre d'affaires dépasse ⟦320 M€|x⟧ et le groupe vise ⟦1 500|x⟧ collaborateurs en 2027.",
        ],
    },
    # ------------------------------------------------------------------ 35. VAT back-calculation (request)
    {
        "id": "vat-back",
        "lang": "fr",
        "evidence": [
            {"origin": "request", "label": "Votre message", "text": "1 440 € TTC, ça fait combien HT avec une TVA à 20 % ?"},
        ],
        "answers": [
            "⟦1 440 €|f⟧ TTC correspondent à ⟦1 200 €|c⟧ HT, avec ⟦240 €|c⟧ de TVA.",
            "Le montant HT est de ⟦1 152 €|x⟧.",
            "Avec une TVA à ⟦20 %|f⟧, le HT vaut ⟦1 200 €|c⟧.",
        ],
    },
    # ------------------------------------------------------------------ 36. a timeline of a project (dates)
    {
        "id": "project-dates",
        "lang": "fr",
        "evidence": [
            {"origin": "file", "label": "planning-projet.xlsx", "tool": "read_file", "text":
             "Phase | Début | Fin\nCadrage | 05/01/2027 | 30/01/2027\nDéveloppement | 01/02/2027 | 30/04/2027\n"
             "Recette | 03/05/2027 | 28/05/2027\nMise en production | 07/06/2027 | 07/06/2027\nBudget : 186 000 €"},
        ],
        "answers": [
            "Le projet démarre le ⟦5 janvier 2027|f⟧ et la mise en production est prévue le ⟦7 juin 2027|f⟧. Le "
            "budget est de ⟦186 000 €|f⟧.",
            "Le développement dure de ⟦février|-⟧ à fin ⟦avril 2027|f⟧ ; la recette se termine le ⟦28 mai|f⟧.",
            "La mise en production aura lieu le ⟦14 juin 2027|x⟧, avec un budget de ⟦190 000 €|x⟧.",
        ],
    },
    # ------------------------------------------------------------------ 37. English: dates and history
    {
        "id": "history-en",
        "lang": "en",
        "evidence": [
            {"origin": "tool", "label": "Apollo 11 — Wikipedia", "tool": "lookup_entity", "n": 1, "text":
             "URL: https://en.wikipedia.org/wiki/Apollo_11\nTitle: Apollo 11\nApollo 11 was the spaceflight that "
             "landed the first humans on the Moon, on July 20, 1969. Armstrong and Aldrin spent about 21.5 hours on "
             "the lunar surface and collected 47.5 pounds of lunar material.",
             "license": {"label": "CC BY-SA 4.0"}},
        ],
        "answers": [
            "Apollo 11 landed on the Moon on ⟦July 20, 1969|f⟧. The crew spent about ⟦21.5 hours|f⟧ on the surface "
            "and brought back ⟦47.5 pounds|f⟧ of samples.",
            "Launched on ⟦July 16, 1969|k⟧, the mission returned to Earth on ⟦July 24|x⟧.",
            "Armstrong and Aldrin collected about ⟦21.5 kg|x⟧ of rock in ⟦2.5 hours|x⟧ of moonwalk.",
        ],
    },
    # ------------------------------------------------------------------ 38. a figure-free answer with counts only
    {
        "id": "counts-only",
        "lang": "fr",
        "evidence": [
            {"origin": "tool", "label": "Recherche web", "tool": "web_search", "text":
             "1. 5 idées de team building — welcometothejungle.com\n2. Team building à Lyon : 12 activités"},
        ],
        "answers": [
            "Voici 3 idées : 1. un escape game ; 2. un atelier cuisine ; 3. une course d'orientation. Comptez 2 heures "
            "pour chacune.",
            "Étape 1 : choisir la date. Étape 2 : réserver. Option 3 : un pique-nique.",
            "Une journée de team building coûte en moyenne ⟦85 €|x⟧ par personne.",
        ],
    },
    # ------------------------------------------------------------------ 39. a percentage written as a share
    {
        "id": "share",
        "lang": "fr",
        "evidence": [
            {"origin": "tool", "label": "Calcul Python", "tool": "run_python", "text":
             "part_export = 0.3472\nca_export = 1736000\nca_total = 5000000"},
        ],
        "answers": [
            "L'export représente ⟦34,7 %|f⟧ du chiffre d'affaires, soit ⟦1,74 M€|f⟧ sur ⟦5 M€|f⟧.",
            "Un peu plus d'un tiers du CA (⟦35 %|f⟧) vient de l'export.",
            "L'export pèse ⟦37 %|x⟧ du CA.",
        ],
    },
    # ------------------------------------------------------------------ 40. a quote with discount
    {
        "id": "discount",
        "lang": "fr",
        "evidence": [
            {"origin": "file", "label": "devis-mobilier.pdf", "tool": "read_file", "text":
             "[page 1]\nDevis n° D-2211\n12 bureaux réglables à 649,00 € HT = 7 788,00 € HT\nRemise commerciale : 8 %\n"
             "Livraison et montage : 420,00 € HT\nValidité : 30 jours"},
        ],
        "answers": [
            "Les ⟦12 bureaux|-⟧ coûtent ⟦7 788 €|f⟧ HT avant remise ; avec la remise de ⟦8 %|f⟧, ils reviennent à "
            "⟦7 164,96 €|c⟧ HT, plus ⟦420 €|f⟧ de livraison.",
            "La remise de ⟦8 %|f⟧ vous fait économiser ⟦623,04 €|c⟧.",
            "Le total du devis est de ⟦8 208 €|c⟧ HT avant remise, valable jusqu'au ⟦15 janvier 2027|x⟧.",
            "Chaque bureau revient à ⟦597,08 €|c⟧ HT après remise.",
        ],
    },
]
