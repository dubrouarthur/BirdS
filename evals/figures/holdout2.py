"""« Zéro chiffre inventé »: a second held-out set (v2, 04/12/2026), written after the rules were frozen a second
time (holdout.py was used once to fix the rules, so it is no longer held out). Scored once. Same notation."""

from __future__ import annotations

TODAY = (2026, 12, 4)

SCENARIOS: list[dict] = [
    {
        "id": "h2-realestate",
        "lang": "fr",
        "evidence": [
            {"origin": "tool", "label": "Demandes de valeurs foncières", "tool": "get_statistics", "text":
             "Nantes (44109) — appartements, 2025 : prix médian 3 412 €/m² ; 2024 : 3 568 €/m². Nombre de ventes "
             "2025 : 4 186. Maisons, 2025 : prix médian 3 905 €/m².",
             "source": {"label": "DVF — DGFiP"}, "license": {"label": "Licence Ouverte 2.0"}},
        ],
        "answers": [
            "À Nantes, le prix médian des appartements est de ⟦3 412 €|f⟧ le m² en 2025, en baisse de ⟦4,4 %|c⟧ sur "
            "un an (⟦3 568 €|f⟧ en 2024).",
            "Il s'est vendu ⟦4 186|f⟧ appartements en 2025 ; les maisons se négocient autour de ⟦3 900 €|f⟧ le m².",
            "Un appartement de ⟦60 m²|-⟧ coûte donc environ ⟦204 720 €|x⟧, et les prix devraient remonter de ⟦2 %|x⟧ "
            "en 2026.",
            "Les maisons valent ⟦493 €|c⟧ de plus au m² que les appartements.",
        ],
    },
    {
        "id": "h2-train",
        "lang": "fr",
        "evidence": [
            {"origin": "tool", "label": "Itinéraire", "tool": "route_travel", "text":
             "Paris Gare de Lyon → Lyon Part-Dieu : TGV INOUI 6611, départ 07:56, arrivée 09:58 (2 h 02, direct). "
             "Prochain : 08:56 → 10:56."},
        ],
        "answers": [
            "Le TGV de ⟦7 h 56|f⟧ arrive à Lyon Part-Dieu à ⟦9 h 58|f⟧, en ⟦2 h 02|f⟧ sans arrêt.",
            "Le suivant part à ⟦8 h 56|f⟧ et arrive à ⟦10 h 56|f⟧.",
            "Le billet coûte à partir de ⟦29 €|x⟧ et le trajet fait ⟦465 km|x⟧.",
        ],
    },
    {
        "id": "h2-survey",
        "lang": "fr",
        "evidence": [
            {"origin": "table", "label": "enquete-satisfaction.xlsx", "tool": "data", "text":
             "Réponse | Nombre | Part (%)\nTrès satisfait | 312 | 41,6\nSatisfait | 268 | 35,7\nPeu satisfait | 121 | "
             "16,1\nPas satisfait | 49 | 6,5\nTotal | 750 | 100"},
        ],
        "answers": [
            "Sur ⟦750|f⟧ répondants, ⟦77,3 %|c⟧ sont satisfaits ou très satisfaits.",
            "⟦312|f⟧ personnes (⟦41,6 %|f⟧) se disent très satisfaites, et seulement ⟦49|f⟧ pas satisfaites "
            "(⟦6,5 %|f⟧).",
            "Les insatisfaits représentent ⟦22,6 %|c⟧ des réponses, contre ⟦18 %|x⟧ l'an dernier.",
            "Le taux de satisfaction atteint ⟦80 %|x⟧.",
        ],
    },
    {
        "id": "h2-energy-bill-en",
        "lang": "en",
        "evidence": [
            {"origin": "file", "label": "bill-nov.pdf", "tool": "read_file", "text":
             "[page 1]\nBilling period: Oct 28 – Nov 27, 2026\nElectricity used: 642 kWh\nRate: $0.168/kWh\n"
             "Energy charge: $107.86\nDelivery charge: $38.40\nTaxes: $9.31\nAmount due: $155.57 by December 15, 2026"},
        ],
        "answers": [
            "Your bill is ⟦$155.57|f⟧, due ⟦December 15, 2026|f⟧, for ⟦642 kWh|f⟧ at ⟦$0.168|f⟧ per kWh.",
            "Energy accounts for ⟦$107.86|f⟧ and delivery for ⟦$38.40|f⟧, ⟦$146.26|c⟧ before taxes.",
            "That's about ⟦$5|x⟧ a day, ⟦12%|x⟧ more than last month.",
        ],
    },
    {
        "id": "h2-sport",
        "lang": "fr",
        "evidence": [
            {"origin": "tool", "label": "Recherche web", "tool": "web_search", "text":
             "1. Ligue 1 : Lyon bat Lille 3-1 — lequipe.fr\nURL: https://www.lequipe.fr/\nLyon s'est imposé 3 buts à 1 "
             "samedi 28 novembre 2026 devant 54 112 spectateurs. Lyon remonte à la 4e place avec 27 points."},
        ],
        "answers": [
            "Lyon a battu Lille 3-1 le ⟦28 novembre 2026|f⟧ devant ⟦54 112 spectateurs|f⟧ et remonte à la 4e place avec "
            "⟦27 points|f⟧.",
            "Lyon compte désormais ⟦27 points|f⟧, à ⟦3 points|x⟧ du podium.",
            "Le match s'est joué devant ⟦58 000|x⟧ spectateurs.",
        ],
    },
    {
        "id": "h2-tax",
        "lang": "fr",
        "evidence": [
            {"origin": "calc", "label": "Calculatrice Bird", "tool": "calc", "text":
             "Revenu net imposable : 48 000\nParts : 2\nImpôt brut : 3 012\nTaux moyen : 6,3\nTaux marginal : 11"},
            {"origin": "request", "label": "Votre message", "text": "impôt pour 48 000 € de revenu, couple sans enfant"},
        ],
        "answers": [
            "Pour ⟦48 000 €|f⟧ de revenu net imposable et 2 parts, l'impôt est de ⟦3 012 €|f⟧, soit un taux moyen de "
            "⟦6,3 %|f⟧ (taux marginal ⟦11 %|f⟧).",
            "Votre impôt mensuel serait d'environ ⟦251 €|x⟧ avec le prélèvement à la source.",
            "L'impôt atteint ⟦3 210 €|x⟧.",
        ],
    },
    {
        "id": "h2-carbon",
        "lang": "fr",
        "evidence": [
            {"origin": "tool", "label": "Base Empreinte — ADEME", "tool": "get_statistics", "text":
             "Train TGV : 2,93 gCO2e par passager.km ; voiture thermique (1 personne) : 218 gCO2e par km ; avion "
             "court-courrier : 258 gCO2e par passager.km. Paris-Marseille : 750 km.",
             "source": {"label": "ADEME — Base Empreinte"}, "license": {"label": "Licence Ouverte 2.0"}},
        ],
        "answers": [
            "En TGV, un Paris-Marseille émet environ ⟦2,2 kgCO2e|c⟧, contre ⟦164 kgCO2e|c⟧ en voiture seule.",
            "L'avion émet ⟦258 gCO2e|f⟧ par passager-kilomètre, près de ⟦88 fois|x⟧ plus que le TGV (⟦2,93 g|f⟧).",
            "Sur ⟦750 km|f⟧, le train fait économiser ⟦190 kg|x⟧ de CO2.",
        ],
    },
    {
        "id": "h2-grades-en",
        "lang": "en",
        "evidence": [
            {"origin": "tool", "label": "Python calculation", "tool": "run_python", "text":
             "mean = 71.35\nmedian = 73.0\nstd = 12.48\npassed = 41\ntotal = 52\npass_rate = 0.7885"},
        ],
        "answers": [
            "The class average is ⟦71.4|f⟧ with a median of ⟦73|f⟧; ⟦41|f⟧ of ⟦52|f⟧ students passed (⟦78.8%|f⟧).",
            "About ⟦79%|f⟧ passed, and ⟦11|-⟧ students failed.",
            "The standard deviation is ⟦14.2|x⟧ and the top score ⟦98|x⟧.",
        ],
    },
    {
        "id": "h2-public-tender",
        "lang": "fr",
        "evidence": [
            {"origin": "tool", "label": "Appels d'offres publics", "tool": "find_tenders", "text":
             "Marché 26-0412 — Ville de Tours — Entretien des espaces verts — montant estimé 1,8 M€ HT sur 4 ans — "
             "date limite de réception des offres : 15/01/2027 à 12:00 — 3 lots.",
             "source": {"label": "BOAMP"}, "license": {"label": "Licence Ouverte 2.0"}},
        ],
        "answers": [
            "La Ville de Tours cherche un prestataire pour ses espaces verts : ⟦1,8 M€|f⟧ HT sur 4 ans, offres à "
            "remettre avant le ⟦15 janvier 2027|f⟧ à ⟦12 h|f⟧.",
            "Soit environ ⟦450 000 €|x⟧ par an, répartis en 3 lots.",
            "Date limite : ⟦15/01/2027|f⟧ ; montant : ⟦1 800 000 €|f⟧ HT.",
            "Le marché est estimé à ⟦2,1 M€|x⟧ et la date limite est le ⟦12 janvier 2027|x⟧.",
        ],
    },
    {
        "id": "h2-discount-en",
        "lang": "en",
        "evidence": [
            {"origin": "request", "label": "Your message", "text":
             "The laptop is $1,299 and there's a 15% discount this week. What's the final price with 8% sales tax?"},
        ],
        "answers": [
            "After the ⟦15%|f⟧ discount the laptop is ⟦$1,104.15|c⟧; with ⟦8%|f⟧ tax, you pay ⟦$1,192.48|c⟧.",
            "You save ⟦$194.85|c⟧ on the ⟦$1,299|f⟧ price.",
            "The final price is ⟦$1,215.00|x⟧.",
        ],
    },
]
