"""Conversation scenarios for the reasoning harness (scripts/reasoning_scenarios.py): what a small model gets wrong
when it stops too early, on every kind of subject, and what the answer must hold once the harness has done its work.

Each scenario scripts the model the way the failure was seen: a first draft with the flaw (a part of the request
left out, an answer cut by the length limit, a give-up after one weak search, a wrong calculation, work announced
and not done, an edit that does only part of the ask, a second document made for an edit), then what the model
writes when it is sent back. ``critic`` / ``edit`` / ``review`` are the verdicts of the model's own short self-check
calls, in order (none left: « ok »). The offline run measures the harness (does the flawed draft still reach the
user?), never the model: accuracy on the real endpoint is the ``--base-url`` run of the same scenarios, scored on
the same ``must`` / ``must_not`` patterns.

Fields: id, family, lang, user, level (what the model's « Auto » call answers), history, gens [(reasoning, answer)
| answer], cut (indexes of generations the length limit cuts), critic, search {keyword: [results]}, must, must_not,
max_gens (a scenario that must not cost a generation more), kind ("chat" | "canvas" | "pipeline").
"""

from __future__ import annotations

import json


def revise(*issues: str, action: str = "rewrite") -> str:
    return json.dumps({"verdict": "revise", "issues": list(issues), "action": action}, ensure_ascii=False)


def call(_tool: str, **args) -> str:
    params = "".join(f"<parameter={k}>\n{v if isinstance(v, str) else json.dumps(v, ensure_ascii=False)}\n</parameter>\n"
                     for k, v in args.items())  # fmt: skip
    return f"<tool_call>\n<function={_tool}>\n{params}</function>\n</tool_call>"


_ROWS = [(f"Poste {i}", f"{1000 + 37 * i} €", n) for i, n in enumerate(
    ["Alice", "Bruno", "Chloé", "David", "Emma", "Farid", "Gaëlle", "Hugo", "Inès", "Jules", "Karim", "Léa"], 1)]  # fmt: skip
_T1 = "Voici le budget par poste.\n\n| Poste | Budget | Responsable |\n|---|---|---|\n" + "\n".join(
    f"| {a} | {b} | {c} |" for a, b, c in _ROWS)  # fmt: skip
_T2 = "| Poste | Budget | Responsable | Statut |\n|---|---|---|---|\n" + "\n".join(
    f"| {a} | {b} | {c} | À définir |" for a, b, c in _ROWS)  # fmt: skip
_T2_CUT = "| Poste | Budget | Responsable | Statut |\n|---|---|---|---|\n" + "\n".join(
    f"| {a} | {b} | {c} | À définir |" for a, b, c in _ROWS[:4])  # fmt: skip
_T_HIST = [{"role": "user", "content": "Fais un tableau du budget par poste avec le responsable"},
           {"role": "assistant", "content": _T1}]  # fmt: skip

CHAT = [
    # ---------------------------------------------------------------- a part of the request left out
    {
        "id": "hr_remote_work",
        "family": "incomplete",
        "lang": "fr",
        "level": "hirondelle",
        "user": "Donne les avantages et les inconvénients du télétravail, puis une recommandation pour une PME de 30 personnes.",
        "gens": [
            (
                "Le télétravail a des avantages.",
                "Le télétravail réduit les trajets, élargit le recrutement et "
                "améliore la concentration sur les tâches de fond.",
            ),
            (
                "Il manquait les inconvénients et la recommandation.",
                "**Avantages** : moins de trajets, recrutement "
                "élargi, meilleure concentration.\n\n**Inconvénients** : isolement, intégration plus lente des "
                "nouveaux, coordination plus coûteuse.\n\n**Recommandation pour une PME de 30 personnes** : deux jours "
                "fixes sur site, communs à toute l'équipe, et un point d'équipe hebdomadaire.",
            ),
        ],
        "critic": [
            revise(
                "Les inconvénients demandés ne sont pas traités.",
                "Aucune recommandation pour une PME de 30 personnes n'est donnée.",
            )
        ],
        "must": [r"inconv[ée]nients", r"recommandation", r"30 personnes"],
    },
    {
        "id": "cooking_ratatouille",
        "family": "incomplete",
        "lang": "en",
        "level": "hirondelle",
        "user": "Give me a recipe for ratatouille, tell me the total cooking time, and suggest a wine to serve with it.",
        "gens": [
            (
                "A recipe.",
                "Slice aubergines, courgettes, peppers and tomatoes. Soften onions and garlic in olive "
                "oil, add the vegetables with thyme, and let everything stew gently, stirring now and then.",
            ),
            (
                "Add time and wine.",
                "Slice aubergines, courgettes, peppers and tomatoes. Soften onions and garlic in "
                "olive oil, add the vegetables with thyme and stew gently.\n\n**Total cooking time**: about 55 minutes "
                "(10 to soften, 45 to stew).\n\n**Wine**: a chilled Provence rosé, or a light Côtes-du-Rhône red.",
            ),
        ],
        "critic": [revise("The total cooking time is not given.", "No wine is suggested.")],
        "must": [r"\b55 minutes\b", r"ros[ée]|C[oô]tes-du-Rh[oô]ne"],
    },
    {
        "id": "cars_compare",
        "family": "incomplete",
        "lang": "en",
        "level": "hirondelle",
        "user": "Compare electric and petrol cars on three things: purchase price, running cost, and range.",
        "gens": [
            (
                "Compare.",
                "Electric cars cost more to buy but far less to run: electricity per kilometre is cheaper "
                "than petrol and servicing is lighter.",
            ),
            (
                "Range was missing.",
                "**Purchase price**: electric cars cost more to buy.\n**Running cost**: electric "
                "is cheaper per kilometre, with lighter servicing.\n**Range**: a petrol car covers 600 to 900 km on a "
                "tank and refuels in minutes; most electric cars cover 300 to 500 km and need 20 to 40 minutes on a "
                "fast charger.",
            ),
        ],
        "critic": [revise("Range, the third point asked, is not compared.")],
        "must": [r"\brange\b", r"\b300 to 500 km\b"],
    },
    {
        "id": "health_iron",
        "family": "incomplete",
        "lang": "fr",
        "level": "hirondelle",
        "user": "Quels sont les symptômes d'une carence en fer, quels aliments en apportent, et quand faut-il consulter ?",
        "gens": [
            (
                "Symptômes.",
                "Une carence en fer se manifeste par une fatigue persistante, une pâleur, un "
                "essoufflement à l'effort et parfois des ongles cassants.",
            ),
            (
                "J'ajoute les aliments et le moment de consulter.",
                "**Symptômes** : fatigue persistante, pâleur, "
                "essoufflement à l'effort, ongles cassants.\n\n**Aliments** : boudin noir, viandes rouges, lentilles, "
                "pois chiches, épinards (avec de la vitamine C pour mieux l'absorber).\n\n**Quand consulter** : si la "
                "fatigue dure plus de deux à trois semaines, en cas de règles abondantes, de grossesse ou "
                "d'essoufflement inhabituel ; seul un bilan sanguin confirme la carence.",
            ),
        ],
        "critic": [
            revise("Les aliments riches en fer ne sont pas donnés.", "Le moment de consulter n'est pas indiqué.")
        ],
        "must": [r"lentilles", r"consulter", r"bilan sanguin"],
    },
    {
        "id": "vat_followup",
        "family": "incomplete",
        "lang": "fr",
        "level": "hirondelle",
        "history": [
            {"role": "user", "content": "Explique-moi la TVA en deux phrases."},
            {
                "role": "assistant",
                "content": "La TVA est un impôt sur la consommation, collecté par les "
                "entreprises pour l'État. L'entreprise facture la TVA à ses clients et déduit celle qu'elle a payée.",
            },
        ],
        "user": "Et pour une micro-entreprise, il existe une franchise ? Que se passe-t-il si je dépasse le seuil ?",
        "gens": [
            (
                "La franchise.",
                "Oui : la franchise en base dispense une micro-entreprise de facturer la TVA tant que "
                "son chiffre d'affaires reste sous le seuil fixé par l'administration.",
            ),
            (
                "Et le dépassement.",
                "Oui : la franchise en base dispense une micro-entreprise de facturer la TVA tant "
                "que son chiffre d'affaires reste sous le seuil fixé par l'administration.\n\nEn cas de dépassement, "
                "vous devenez redevable de la TVA : vous la facturez à vos clients, vous la déclarez, et vous pouvez "
                "déduire celle de vos achats. Vérifiez le seuil en vigueur sur impots.gouv.fr, il est révisé "
                "régulièrement.",
            ),
        ],
        "critic": [revise("La seconde question (ce qui se passe en cas de dépassement du seuil) n'est pas traitée.")],
        "must": [r"d[ée]passement", r"redevable"],
    },
    {
        "id": "sky_two_questions",
        "family": "incomplete",
        "lang": "en",
        "level": "colibri",
        "user": "Why is the sky blue? And why are sunsets red?",
        "gens": [
            (
                "Rayleigh.",
                "The sky is blue because air molecules scatter short blue wavelengths of sunlight far "
                "more than long red ones (Rayleigh scattering).",
            ),
            (
                "Sunsets too.",
                "The sky is blue because air molecules scatter short blue wavelengths of sunlight far "
                "more than long red ones (Rayleigh scattering).\n\nSunsets are red because the light then crosses much "
                "more atmosphere: most of the blue has been scattered away on the path, and what reaches you is the "
                "remaining orange and red.",
            ),
        ],
        "critic": [revise("The second question, why sunsets are red, is not answered.")],
        "must": [r"[Ss]unsets are red", r"more atmosphere"],
    },
    # ---------------------------------------------------------------- too shallow, or work announced and not done
    {
        "id": "law_notice_period",
        "family": "shallow",
        "lang": "fr",
        "level": "faucon",
        "user": "Explique le préavis de démission en CDI et ce qui se passe si le salarié ne le respecte pas.",
        "gens": [
            ("Préavis.", "Le préavis est le délai entre la démission et le départ."),
            (
                "Je développe.",
                "Le préavis est le délai entre la notification de la démission et la fin du contrat. "
                "Sa durée vient de la convention collective, des usages ou du contrat (souvent un mois pour un "
                "employé, trois pour un cadre).\n\nSi le salarié part sans l'exécuter et sans dispense de "
                "l'employeur, celui-ci peut lui réclamer une indemnité compensatrice égale au salaire de la période "
                "non effectuée, voire des dommages et intérêts si le départ lui a causé un préjudice.\n\nL'employeur "
                "peut aussi dispenser le salarié de préavis : le contrat prend alors fin plus tôt.",
            ),
        ],
        "critic": [
            revise(
                "La réponse tient en une phrase : la durée, ses sources et la dispense ne sont pas expliquées.",
                "Les conséquences d'un préavis non respecté ne sont pas traitées.",
            )
        ],
        "must": [r"indemnit[ée] compensatrice", r"convention collective"],
    },
    {
        "id": "travel_lisbon",
        "family": "promise",
        "lang": "fr",
        "level": "hirondelle",
        "user": "Prépare un programme de 3 jours à Lisbonne pour un couple qui aime marcher.",
        "gens": [
            (
                "Plan.",
                "Très bonne idée de destination. L'organisation tiendra en trois temps : les quartiers "
                "historiques, Belém, puis une échappée hors de la ville.",
            ),
            (
                "Le programme lui-même.",
                "**Jour 1** : Alfama à pied, le château Saint-Georges, le miradouro de "
                "Santa Luzia, dîner dans la Mouraria.\n**Jour 2** : Belém (tour, monastère des Hiéronymites), retour "
                "à pied le long du Tage jusqu'au LX Factory.\n**Jour 3** : Sintra en train, montée à pied au palais "
                "de Pena, retour par le Chiado.",
            ),
        ],
        "critic": [revise("Le brouillon annonce une organisation mais ne donne aucun programme jour par jour.")],
        "must": [r"Jour 1", r"Jour 3", r"Sintra|Bel[ée]m"],
    },
    # ---------------------------------------------------------------- a wrong calculation at the level Auto gives most requests
    {
        "id": "loan_total",
        "family": "calculation",
        "lang": "fr",
        "level": "hirondelle",
        "user": "J'ai emprunté 12 000 € et je rembourse 275 € par mois pendant 4 ans. Combien aurai-je payé au total ?",
        "gens": [
            ("275 × 48.", "Sur 4 ans, soit 48 mensualités : 275 € × 48 = 13 400 €."),
            ("Je recalcule.", "Sur 4 ans, soit 48 mensualités : 275 € × 48 = 13 200 €, dont 1 200 € d'intérêts."),
        ],
        "must": [r"13 200"],
        "must_not": [r"13 400"],
    },
    {
        "id": "discount_vat",
        "family": "calculation",
        "lang": "en",
        "level": "hirondelle",
        "user": "A laptop costs 950 before tax. With a 12% discount and then 20% tax, what is the final price?",
        "gens": [
            ("Discount then tax.", "After the discount: 950 × 0.88 = 836. With tax: 836 × 1.2 = 1,013.20."),
            ("Recomputed.", "After the discount: 950 × 0.88 = 836. With tax: 836 × 1.2 = 1,003.20."),
        ],
        "must": [r"1,003\.20"],
        "must_not": [r"1,013\.20"],
    },
    # ---------------------------------------------------------------- cut by the length limit
    {
        "id": "code_iban",
        "family": "cut",
        "lang": "fr",
        "level": "faucon",
        "user": "Écris une fonction Python qui valide un IBAN, avec un test.",
        "gens": [
            (
                "mod 97.",
                "```python\ndef iban_valide(iban: str) -> bool:\n    s = iban.replace(' ', '').upper()\n"
                "    if len(s) < 15:\n        return False\n    r = s[4:] + s[:4]\n    n = ''.join(str(int(c, 36)) "
                "for c in r)\n    return int(n) % 97 == 1\n\n\ndef test_iban",
            ),
            "_valide():\n    assert iban_valide('FR76 3000 6000 0112 3456 7890 189')\n    assert not "
            "iban_valide('FR76 0000')\n```\n\nLa fonction applique le contrôle modulo 97 de la norme ISO 13616.",
        ],
        "cut": [0],
        "must": [r"def test_iban_valide\(\)", r"modulo 97"],
        "stop": "answer",
    },
    {
        "id": "history_revolution",
        "family": "cut",
        "lang": "fr",
        "level": "hirondelle",
        "user": "Raconte les grandes étapes de la Révolution française, de 1789 à 1799.",
        "gens": [
            (
                "Chronologie.",
                "**1789** : États généraux, serment du Jeu de paume, prise de la Bastille, abolition "
                "des privilèges.\n**1791-1792** : monarchie constitutionnelle, fuite à Varennes, chute de la royauté",
            ),
            ", proclamation de la République.\n**1793-1794** : exécution de Louis XVI, la Terreur, chute de "
            "Robespierre",
            ".\n**1795-1799** : le Directoire, puis le coup d'État du 18 Brumaire qui porte Bonaparte au pouvoir.",
        ],
        "cut": [0, 1],
        "must": [r"18 Brumaire", r"Robespierre\.", r"chute de la royauté, proclamation"],
        "stop": "answer",
    },
    {
        "id": "philosophy_reasoning_cut",
        "family": "cut",
        "lang": "fr",
        "level": "faucon",
        "user": "Le libre arbitre est-il compatible avec le déterminisme ?",
        "gens": [
            "Trois positions existent et il faut les distinguer avant de conclure, en commençant par la plus "
            "ancienne des trois, celle qui nie tout simplement la liberté",
            "Les compatibilistes (Hume, Frankfurt) répondent oui : être libre, c'est agir selon ses propres "
            "raisons sans contrainte, même si ces raisons ont des causes. Les incompatibilistes répondent non : "
            "soit le déterminisme est vrai et la liberté une illusion, soit nous sommes libres et il est faux.",
        ],
        "cut": [0],
        "must": [r"compatibilistes", r"Hume"],
        "stop": "answer",
    },
    # ---------------------------------------------------------------- gives up after one weak search
    {
        "id": "tour_2019_gap",
        "family": "give_up",
        "lang": "fr",
        "level": "hirondelle",
        "user": "Qui a remporté le Tour de France 2019 et avec quelle avance sur le deuxième ?",
        "gens": [
            ("Je cherche.", call("web_search", query="Tour de France 2019")),
            (
                "Peu de détails.",
                "Le Tour de France 2019 a été remporté par Egan Bernal ; les résultats ne "
                "précisent pas son avance sur le deuxième.",
            ),
            ("Je cherche l'écart.", call("web_search", query="Egan Bernal Tour de France 2019 écart Geraint Thomas")),
            (
                "L'écart est donné.",
                "Egan Bernal a remporté le Tour de France 2019, avec 1 min 11 s d'avance sur Geraint Thomas [2].",
            ),
        ],
        "critic": [
            revise(
                "L'avance sur le deuxième, demandée, n'est pas donnée alors qu'une recherche plus précise "
                "peut la trouver.",
                action="search",
            )
        ],
        "search": {
            "écart": [
                {
                    "title": "Classement général du Tour de France 2019",
                    "url": "https://example.org/tdf2019",
                    "snippet": "Egan Bernal s'impose avec 1 min 11 s d'avance sur Geraint Thomas.",
                }
            ],
            "": [
                {
                    "title": "Tour de France 2019",
                    "url": "https://example.org/tdf",
                    "snippet": "La 106e édition du Tour de France a été remportée par le Colombien Egan Bernal.",
                }
            ],
        },
        "must": [r"1 min 11"],
    },
    {
        # live 06/12/2026 (owner's screenshot): one search, one year out of five, « je peux les compléter si tu me
        # demandes de relancer la recherche ». The model never calls the search again by itself here: the harness
        # runs the searches the self-check wrote for the missing years, and the answer covers the five
        "id": "hermes_five_years",
        "family": "give_up",
        "lang": "fr",
        "level": "hirondelle",
        "user": "donne moi les resultats des 5 dernieres annees du groupe hermes",
        "gens": [
            ("Je cherche.", call("web_search", query="résultats groupe Hermès 5 dernières années")),
            (
                "Une seule année.",
                "Le résultat net part du groupe Hermès en 2025 s'établit à 4,5 Mds€ [1].\n\nLes résultats des "
                "quatre années précédentes ne figurent pas dans les extraits de recherche fournis. Je peux te les "
                "compléter si tu me donnes les sources ou si tu me demandes de relancer la recherche.",
            ),
            (
                "Les cinq années.",
                "Résultat net part du groupe Hermès :\n- 2025 : 4,5 Mds€ [1]\n- 2024 : 4,6 Mds€ [2]\n"
                "- 2023 : 4,3 Mds€ [3]\n- 2022 : 3,4 Mds€ [3]\n- 2021 : 2,4 Mds€ [4]",
            ),
        ],
        "critic": [
            json.dumps(
                {
                    "points": [
                        {"point": "résultats 2025", "answered": True},
                        {"point": "résultats 2024", "answered": False},
                        {"point": "résultats 2023", "answered": False},
                        {"point": "résultats 2022", "answered": False},
                        {"point": "résultats 2021", "answered": False},
                    ],
                    # the small model's habit: the draft is « honest », so « ok ». Its own list says otherwise
                    "verdict": "ok",
                    "issues": [],
                    "action": "search",
                    "queries": [
                        "Hermès résultats annuels 2024 résultat net",
                        "Hermès résultats annuels 2023 2022 résultat net",
                        "Hermès résultats annuels 2021 résultat net",
                    ],
                },
                ensure_ascii=False,
            )
        ],
        "search": {
            "2024": [{"title": "Hermès : résultats 2024", "url": "https://example.org/h2024",
                      "snippet": "Résultat net part du groupe 2024 : 4,6 Mds€."}],
            "2023": [{"title": "Hermès : résultats 2023", "url": "https://example.org/h2023",
                      "snippet": "Résultat net 2023 : 4,3 Mds€, après 3,4 Mds€ en 2022."}],
            "2021": [{"title": "Hermès : résultats 2021", "url": "https://example.org/h2021",
                      "snippet": "Résultat net part du groupe 2021 : 2,4 Mds€."}],
            "": [{"title": "Hermès : résultats 2025", "url": "https://example.org/h2025",
                  "snippet": "Résultat net part du groupe 2025 : 4,5 Mds€, +5,5 %."}],
        },  # fmt: skip
        "must": [r"2021 : 2,4", r"2022 : 3,4", r"2023 : 4,3", r"2024 : 4,6", r"2025 : 4,5"],
        "must_not": [r"relancer la recherche"],
        "min_searches": 4,
    },
    {
        # live, 07/12/2026: « Qui était Marie Curie ? » then « elle a eu des enfants ? ». The model reached for the
        # card again, with one argument too many, then alone: both refused (« not offered »), and the turn ended on
        # « Je ne dispose pas de cette information ». The harness now looks the model's own subject up on the web
        "id": "followup_refused_lookup",
        "family": "give_up",
        "lang": "fr",
        "level": "hirondelle",
        "history": [
            {"role": "user", "content": "Qui était Marie Curie ?"},
            {"role": "assistant", "content": "Marie Curie (1867-1934) est une physicienne et chimiste polonaise "
             "naturalisée française, pionnière de la radioactivité, deux fois prix Nobel."},
        ],  # fmt: skip
        "user": "elle a eu des enfants ?",
        "gens": [
            ("Je regarde.", call("lookup_entity", name="Marie Curie", question="enfants")),
            ("Le tour ne prend que « name » : je relance.", call("lookup_entity", name="Marie Curie")),
            ("Avec le web.", "Oui : Marie Curie a eu deux filles, Irène (1897) et Ève (1904) [1]."),
            ("Rien.", "Je ne dispose pas de cette information dans ce tour de conversation. Je peux me baser sur "
             "ce que j'ai déjà trouvé ou te proposer des sources à consulter."),
        ],  # fmt: skip
        "search": {
            "Marie Curie": [{"title": "Marie Curie", "url": "https://example.org/curie",
                             "snippet": "Marie Curie a eu deux filles : Irène Joliot-Curie (1897) et Ève Curie (1904)."}],
        },  # fmt: skip
        "must": [r"Irène", r"Ève"],
        "must_not": [r"ne dispose pas"],
        "min_searches": 1,
        "max_gens": 3,
    },
    {
        # live, 07/12/2026: « Fais un tableau des abonnements foreflight » gave a table « Plan | Source » whose every
        # source read « [k] » (the harness note's own placeholder, copied), then « Les prix et les caractéristiques
        # de chaque abonnement ne figurent pas dans les résultats ». The ladder now searches the subject again with
        # the words the answer says are missing, and a placeholder mark never reaches the person
        "id": "table_missing_figures",
        "family": "give_up",
        "lang": "fr",
        "level": "hirondelle",
        "user": "Fais un tableau des abonnements foreflight",
        "gens": [
            ("Je cherche.", call("web_search", query="abonnements ForeFlight")),
            ("Pas de prix.", "| Plan | Source |\n|---|---|\n| Starter | [k] |\n| Essential | [k] |\n"
             "| Premium | [k] |\n\nLes prix et les caractéristiques de chaque abonnement ne figurent pas dans les "
             "résultats de recherche fournis."),
            ("Avec les prix.", "| Plan | Prix annuel | Source |\n|---|---|---|\n| Starter | 125 $ | [k] |\n"
             "| Essential | 250 $ | [k] |\n| Premium | 370 $ | [k] |"),
        ],  # fmt: skip
        "search": {
            "prix": [{"title": "ForeFlight pricing", "url": "https://example.org/ff-pricing",
                      "snippet": "Starter 125 $ par an, Essential 250 $ par an, Premium 370 $ par an."}],
            "": [{"title": "ForeFlight plans", "url": "https://example.org/ff",
                  "snippet": "ForeFlight propose les abonnements Starter, Essential et Premium."}],
        },  # fmt: skip
        "must": [r"Starter \| 125", r"Premium \| 370"],
        "must_not": [r"\[k\]", r"ne figurent pas", r"Source"],
        "min_searches": 2,
        "max_gens": 3,
    },
    {
        # live, 07/12/2026: « Crée un tableau pour comparer les abonnements a chat gpt » answered « Colles-les ici ou
        # indique-moi quels critères … et je te prépare le tableau » without one search; then « Prix » gave a table
        # of « À compléter ». The work handed back is a give-up: the ladder searches, the answer holds the values
        "id": "hands_work_back",
        "family": "give_up",
        "lang": "fr",
        "level": "hirondelle",
        "user": "Crée un tableau pour comparer les abonnements a chat gpt",
        "gens": [
            ("Je demande.", "Colles-les ici ou indique-moi quels critères tu veux comparer (prix, fonctionnalités, "
             "durée d’essai, etc.) et je te prépare le tableau."),
            ("Avec les prix.", "| Abonnement | Prix |\n|---|---|\n| Free | 0 $ [1] |\n| Plus | 20 $ par mois [1] |\n"
             "| Pro | 200 $ par mois [1] |"),
        ],  # fmt: skip
        # nothing says the subject is public (no search yet, the router silent): the model's own choice of rungs
        "ladder": json.dumps({"steps": [{"action": "reformulate", "query": "abonnements ChatGPT prix",
                                         "why": "données publiques"}]}, ensure_ascii=False),  # fmt: skip
        "search": {"": [{"title": "ChatGPT — Forfaits et tarifs", "url": "https://example.org/pricing",
                         "snippet": "Free 0 $, Plus 20 $ par mois, Pro 200 $ par mois."}]},  # fmt: skip
        "must": [r"Plus \| 20", r"Pro \| 200"],
        "must_not": [r"[Cc]olle", r"indique-moi"],
        "min_searches": 1,
        "max_gens": 2,
    },
    {
        "id": "placeholder_table",
        "family": "give_up",
        "lang": "fr",
        "level": "hirondelle",
        "user": "Fais un tableau des prix des abonnements chat gpt",
        "gens": [
            ("Je cherche.", call("web_search", query="abonnements ChatGPT")),
            ("À remplir.", "Voici le tableau, à compléter avec les valeurs officielles :\n\n| Abonnement | Prix |\n"
             "|---|---|\n| À compléter | à compléter [1] |\n| À compléter | à compléter [1] |\n"
             "| À compléter | à compléter [1] |"),
            ("Avec les prix.", "| Abonnement | Prix |\n|---|---|\n| Free | 0 $ [1] |\n| Plus | 20 $ par mois [1] |\n"
             "| Pro | 200 $ par mois [1] |"),
        ],  # fmt: skip
        "search": {
            "prix": [{"title": "ChatGPT — Forfaits et tarifs", "url": "https://example.org/pricing",
                      "snippet": "Free 0 $, Plus 20 $ par mois, Pro 200 $ par mois."}],
            "": [{"title": "ChatGPT", "url": "https://example.org/chatgpt", "snippet": "ChatGPT propose plusieurs "
                  "abonnements."}],
        },  # fmt: skip
        "must": [r"Plus \| 20"],
        "must_not": [r"(?i)à compléter"],
        "min_searches": 2,
        "max_gens": 3,
    },
    {
        # harness hunt 07/12/2026: a short request answered by a partial list that ends on « voulez-vous que je
        # continue ? » was never judged (any draft ending with « ? » on a request under 8 words was skipped)
        "id": "short_request_partial_list_offer",
        "family": "give_up",
        "lang": "fr",
        "level": "hirondelle",
        "user": "Donne-moi 10 idées de cadeaux",
        "gens": [
            ("Trois idées pour commencer.",
             "1. Un livre\n2. Une plante\n3. Un jeu de société\n\nVoulez-vous que je continue avec les 7 autres ?"),
            ("La liste complète.",
             "1. Un livre\n2. Une plante\n3. Un jeu de société\n4. Un coffret de thé\n5. Une bougie parfumée\n"
             "6. Un carnet\n7. Une écharpe\n8. Un puzzle\n9. Une place de concert\n10. Un panier gourmand"),
        ],  # fmt: skip
        "critic": [
            revise("Seules 3 idées sur les 10 demandées sont données ; la question finale rend le travail à la personne.")
        ],
        "must": [r"(?m)^10\. "],
        "must_not": [r"[Vv]oulez-vous que je continue"],
    },
    # ---------------------------------------------------------------- a table of the chat changed by the next message
    {
        "id": "inline_edit_done_without_element",
        "family": "edit",
        "lang": "fr",
        "level": "hirondelle",
        "history": _T_HIST,
        "user": "ajoute une colonne Statut",
        "gens": [
            ("Fait.", "C'est fait, j'ai ajouté la colonne Statut au tableau."),
            ("Je le réaffiche en entier.", "Voici le tableau à jour.\n\n" + _T2),
        ],
        "must": [r"Statut", r"Poste 1 \|", r"Poste 7 \|", r"Poste 12 \|", r"Léa"],
        "max_gens": 2,
    },
    {
        "id": "inline_edit_rows_dropped",
        "family": "edit",
        "lang": "fr",
        "level": "hirondelle",
        "history": _T_HIST,
        "user": "ajoute une colonne Statut",
        "gens": [
            ("J'ajoute.", "Voici le tableau avec la colonne Statut.\n\n" + _T2_CUT),
            ("En entier.", "Voici le tableau complet.\n\n" + _T2),
        ],
        "must": [r"Statut", r"Poste 7 \|", r"Poste 12 \|", r"Léa"],
        "max_gens": 2,
    },
    {
        # guard: rows the person asked to remove are gone, and that is the answer (one generation)
        "id": "inline_edit_rows_removed_on_request",
        "family": "guard",
        "lang": "fr",
        "level": "hirondelle",
        "history": _T_HIST,
        "user": "supprime les postes 5 à 12",
        "gens": [("Je retire.", "| Poste | Budget | Responsable |\n|---|---|---|\n" + "\n".join(
            f"| {a} | {b} | {c} |" for a, b, c in _ROWS[:4]))],  # fmt: skip
        "must": [r"Poste 4 \|"],
        "must_not": [r"Poste 5 \|"],
        "max_gens": 1,
    },
    {
        # live, 07/12/2026: « donne moi les resultats de l'entreprise total les 5 dernieres annees et fait un
        # graphique » ended on « peux-tu préciser la période et le type de résultat ? » after searches anchored on a
        # namesake's SIREN. A draft that asks what the request already says is judged; the harness runs the
        # self-check's searches and the answer covers the five years
        "id": "asks_what_is_given",
        "family": "give_up",
        "lang": "fr",
        "level": "hirondelle",
        "user": "donne moi les resultats de l'entreprise total les 5 dernieres annees et fait un graphique",
        "gens": [
            ("Je cherche.", call("web_search", query="TOTAL SIREN 904 765 369 résultats annuels")),
            ("Je demande.", "Je n'ai pas les résultats de Total sur cinq ans. Peux-tu préciser la période et le "
             "type de résultat (chiffre d'affaires, résultat net) ?"),
            ("Les cinq années.", "Résultat net de TotalEnergies (l'entreprise la plus connue de ce nom), en "
             "milliards de dollars :\n- 2020 : -7,2 [2]\n- 2021 : 16,0 [2]\n- 2022 : 20,5 [1]\n- 2023 : 21,4 [1]\n"
             "- 2024 : 15,8 [1]"),
        ],  # fmt: skip
        "critic": [
            json.dumps(
                {
                    "points": [
                        {"point": "résultats 2020 à 2024", "answered": False},
                        {"point": "graphique", "answered": False},
                    ],
                    "verdict": "revise",
                    "issues": ["Le brouillon demande la période alors que la demande la donne : les 5 dernières "
                               "années."],
                    "action": "search",
                    "queries": ["TotalEnergies résultat net 2024 2023 2022", "TotalEnergies résultat net 2021 2020"],
                },
                ensure_ascii=False,
            )
        ],
        "search": {
            "2024": [{"title": "TotalEnergies : résultats annuels", "url": "https://example.org/t2024",
                      "snippet": "Résultat net : 15,8 Md$ en 2024, 21,4 Md$ en 2023, 20,5 Md$ en 2022."}],
            "2021": [{"title": "TotalEnergies : résultats 2021", "url": "https://example.org/t2021",
                      "snippet": "Résultat net 2021 : 16,0 Md$, après -7,2 Md$ en 2020."}],
            "": [{"title": "TOTAL SAS", "url": "https://example.org/sas", "snippet": "TOTAL SAS, Boulogne."}],
        },  # fmt: skip
        "must": [r"2020 : -7,2", r"2022 : 20,5", r"2024 : 15,8"],
        "must_not": [r"préciser la période"],
        "min_searches": 3,
    },
    {
        # a long conversation: « 3 points maximum, tutoie-moi » said at its start is still the rule fifteen turns
        # later. The self-check is given the standing instructions of the whole conversation and sends back a draft
        # that forgot them
        "id": "standing_instruction_kept",
        "family": "incomplete",
        "lang": "fr",
        "level": "hirondelle",
        "history": [
            {"role": "user", "content": "Tutoie-moi et réponds toujours en 3 points maximum."},
            {"role": "assistant", "content": "Entendu, je te tutoie et je m'en tiens à trois points."},
            *[m for k in range(1, 15) for m in (
                {"role": "user", "content": f"Question {k} sur l'organisation de mon équipe ?"},
                {"role": "assistant", "content": f"Réponse {k} : trois points sur l'organisation."})],
        ],  # fmt: skip
        "user": "Comment préparer un entretien annuel ?",
        "gens": [
            ("Cinq points.", "Pour préparer votre entretien annuel :\n- Relisez vos objectifs.\n- Listez vos "
             "réussites.\n- Notez vos difficultés.\n- Préparez vos demandes.\n- Pensez à votre formation."),
            ("Trois points, tutoiement.", "Pour préparer ton entretien annuel :\n- Relis tes objectifs et liste "
             "tes réussites.\n- Note tes difficultés et ce qui t'aiderait.\n- Prépare tes demandes (formation, "
             "évolution)."),
        ],  # fmt: skip
        "critic": [revise("Le brouillon vouvoie et donne cinq points : la personne a demandé le tutoiement et "
                          "trois points au plus.")],  # fmt: skip
        "must": [r"ton entretien", r"^- Relis tes objectifs"],
        "must_not": [r"votre", r"(?:^- .*\n?){4}"],
        "max_gens": 2,
    },
    {
        "id": "book_author_en",
        "family": "give_up",
        "lang": "en",
        "level": "hirondelle",
        "user": "Who wrote the novel The Leopard and in which year was it first published?",
        "gens": [
            ("Search.", call("web_search", query="The Leopard novel")),
            (
                "Partial.",
                "The Leopard was written by Giuseppe Tomasi di Lampedusa. The search results do not give "
                "its publication year.",
            ),
            ("Search the year.", call("web_search", query="The Leopard Lampedusa first published year")),
            (
                "Found.",
                "The Leopard was written by Giuseppe Tomasi di Lampedusa and first published in 1958, a "
                "year after his death [2].",
            ),
        ],
        "critic": [
            revise(
                "The year of first publication, which was asked, is missing although a more specific search "
                "could find it.",
                action="search",
            )
        ],
        "search": {
            "year": [
                {
                    "title": "The Leopard - publication history",
                    "url": "https://example.org/leopard",
                    "snippet": "Il Gattopardo was first published posthumously in 1958 by Feltrinelli.",
                }
            ],
            "": [
                {
                    "title": "The Leopard",
                    "url": "https://example.org/gattopardo",
                    "snippet": "The Leopard is a novel by Giuseppe Tomasi di Lampedusa set in Sicily.",
                }
            ],
        },
        "must": [r"\b1958\b"],
    },
    # ---------------------------------------------------------------- guards: what the self-check must never cost or break
    {
        "id": "guard_stub_rewrite",
        "family": "guard",
        "lang": "fr",
        "level": "hirondelle",
        "user": "Comment tailler un rosier grimpant ?",
        "gens": [
            (
                "Taille.",
                "Taillez à la fin de l'hiver, hors gel : supprimez le bois mort, gardez cinq à sept "
                "charpentières bien réparties, palissez-les à l'horizontale et raccourcissez les pousses latérales à "
                "deux ou trois yeux.",
            ),
            ("Hm.", "D'accord."),
        ],
        "critic": [revise("Il manque un exemple de calendrier.")],
        "must": [r"charpenti[èe]res", r"deux ou trois yeux"],
        "must_not": [r"^D'accord\.$"],
    },
    {
        "id": "guard_right_first_time",
        "family": "guard",
        "lang": "fr",
        "level": "hirondelle",
        "user": "Quelle est la capitale de l'Australie ?",
        "gens": [("Canberra.", "La capitale de l'Australie est Canberra.")],
        "must": [r"Canberra"],
        "max_gens": 1,
    },
    {
        "id": "guard_small_talk",
        "family": "guard",
        "lang": "fr",
        "level": "faucon",
        "user": "bonjour !",
        "gens": ["Bonjour ! Que puis-je faire pour vous ?"],
        "must": [r"Bonjour"],
        "max_gens": 1,
        "no_selfcheck": True,
    },
    {
        "id": "guard_same_issue_twice",
        "family": "guard",
        "lang": "en",
        "level": "chouette",
        "user": "Explain what gross margin is.",
        "gens": [
            ("Define.", "Gross margin is revenue minus the cost of goods sold, usually given as a share of revenue."),
            (
                "Again.",
                "Gross margin is revenue minus the cost of goods sold, usually given as a share of revenue: "
                "selling for 100 what cost 60 to make leaves a gross margin of 40, or 40%.",
            ),
            ("Never asked.", "This third version must never be generated."),
        ],
        "critic": [
            revise("An example with figures is missing."),
            revise("An example with figures is missing."),
            revise("An example with figures is missing."),
        ],
        "must": [r"gross margin of 40"],
        "must_not": [r"third version"],
        "max_gens": 2,
    },
]

# ---------------------------------------------------------------- an open deliverable: edits, never a second document

REPORT = (
    "# Plan marketing 2027\n\n## Contexte\nLe marché progresse de 4 % par an.\n\n## Objectifs\n"
    "- Gagner dix clients\n- Lancer l'offre Pro\n\n## Budget\nLe budget reste à arbitrer.\n"
)

DECK = (
    "# Lancer l'offre Pro\n\n## Le constat\n- Les clients demandent un support dédié\n\n## L'offre\n"
    "- Support en 4 h\n- Tableau de bord\n\n## Le calendrier\n- Mars : lancement\n"
)

CANVAS = [
    {
        "id": "edit_partial_goes_back",
        "family": "edit",
        "lang": "fr",
        "level": "hirondelle",
        "base": ("doc", REPORT),
        "user": "ajoute une section sur les risques avec trois risques",
        "gens": [
            ("J'ajoute.", "@after b3\n# Risques\n- Divers aléas\n"),
            (
                "Trois risques.",
                "@after b3\n# Risques\n- Retard du lancement de l'offre Pro\n- Hausse du coût "
                "d'acquisition client\n- Dépendance à un seul canal de vente\n",
            ),
        ],
        "edit": [revise("La section ajoutée ne contient qu'un point vague : écris les trois risques demandés.")],
        "must": [r"Retard du lancement", r"D[ée]pendance [àa] un seul canal"],
        "same_aid": True,
        "blocks": 4,
    },
    {
        "id": "edit_never_a_second_document",
        "family": "edit",
        "lang": "fr",
        "level": "hirondelle",
        "base": ("doc", REPORT),
        "user": "rédige une conclusion",
        "gens": [
            (
                "Avec l'outil.",
                call(
                    "make_document",
                    title="Conclusion",
                    sections=[
                        {
                            "heading": "Conclusion",
                            "content": "Trois priorités pour 2027 : l'offre Pro, dix clients, un budget arbitré.",
                        }
                    ],
                ),
            ),
            ("Fait.", "La conclusion est rédigée."),
        ],
        "must": [r"Trois priorit[ée]s pour 2027", r"Le march[ée] progresse"],
        "same_aid": True,
        "blocks": 4,
    },
    {
        "id": "edit_same_text_is_not_done",
        "family": "edit",
        "lang": "fr",
        "level": "hirondelle",
        "base": ("doc", REPORT),
        "user": "reformule la section Contexte en une phrase plus percutante",
        "gens": [
            ("Je reformule.", "@replace b1\n# Contexte\nLe marché progresse de 4 % par an.\n"),
            (
                "Plus percutant.",
                "@replace b1\n# Contexte\nUn marché en croissance de 4 % par an : c'est maintenant qu'il faut "
                "accélérer.\n",
            ),
        ],
        "must": [r"c'est maintenant qu'il faut acc[ée]l[ée]rer", r"Gagner dix clients"],
        "same_aid": True,
        "blocks": 3,
    },
    {
        "id": "edit_said_done_nothing_made",
        "family": "edit",
        "lang": "fr",
        "level": "hirondelle",
        "base": ("deck", DECK),
        "user": "ajoute une diapositive sur l'équipe projet",
        "gens": [
            ("Je fais.", "La diapositive de l'équipe est ajoutée."),
            (
                "Les opérations.",
                "@after b3\n# L'équipe projet\n- Une cheffe de projet à mi-temps\n- Deux conseillers du support "
                "formés en février\n",
            ),
        ],
        "edit": [revise("Aucune diapositive n'a été ajoutée : ajoute la diapositive sur l'équipe projet.")],
        "must": [r"Deux conseillers du support", r"Support en 4 h"],
        "same_aid": True,
        "blocks": 4,
    },
    {
        "id": "edit_one_slide_by_the_tool_keeps_the_deck",
        "family": "edit",
        "lang": "en",
        "level": "hirondelle",
        "base": ("deck", DECK),
        "user": "add a slide about the project team",
        "gens": [
            (
                "With the tool.",
                call(
                    "make_slides",
                    title="Team",
                    slides=[
                        {
                            "title": "The project team",
                            "bullets": ["A part-time project lead", "Two support advisers trained in February"],
                        }
                    ],
                ),
            ),
            ("Done.", "The team slide is added."),
        ],
        "must": [r"Two support advisers", r"Support en 4 h", r"Mars : lancement"],
        "same_aid": True,
        "blocks": 4,
    },
    {
        "id": "edit_right_first_time",
        "family": "guard",
        "lang": "fr",
        "level": "hirondelle",
        "base": ("doc", REPORT),
        "user": "ajoute une section sur le calendrier",
        "gens": [
            (
                "J'ajoute.",
                "@after b3\n# Calendrier\n- Janvier : cadrage\n- Mars : lancement de l'offre Pro\n"
                "- Juin : premier bilan\n",
            )
        ],
        "must": [r"Calendrier", r"Mars : lancement"],
        "same_aid": True,
        "blocks": 4,
        "max_gens": 1,
    },
]

# ---------------------------------------------------------------- a deck written slide by slide: re-read as a whole

DECK_PLAN = {
    "title": "Réussir l'arrivée d'un nouveau collègue",
    "subtitle": "Guide du manager",
    "audience": "les managers",
    "message": "Une intégration préparée fidélise.",
    "cover_image": "",
    "slides": [
        {"title": t, "intent": i, "layout": "bullets", "visual": "none", "data": "none"}
        for t, i in (
            ("Avant le premier jour", "préparer"),
            ("La première semaine", "accueillir"),
            ("Le premier mois", "accompagner"),
            ("Les erreurs à éviter", "prévenir"),
            ("Mesurer la réussite", "suivre"),
            ("Passer à l'action", "décider"),
        )
    ],
}
SLIDE_BODY = {
    "Avant le premier jour": ["Préparer le poste et les accès", "Prévenir toute l'équipe", "Désigner un parrain"],
    "La première semaine": [
        "Accueil par le manager le matin",
        "Tour des équipes et des outils",
        "Un premier objectif simple",
    ],
    "Le premier mois": [
        "Point hebdomadaire de quinze minutes",
        "Formation aux méthodes maison",
        "Rapport d'étonnement",
    ],
    "Les erreurs à éviter": [
        "Laisser la personne seule le midi",
        "Noyer sous la documentation",
        "Reporter les entretiens",
    ],
    "Mesurer la réussite": ["Autonomie sur les tâches courantes", "Retour du parrain", "Entretien de fin de période"],
    "Passer à l'action": ["Adopter la liste de préparation", "Nommer les parrains", "Planifier les points"],
}

PIPELINE = [
    {
        "id": "deck_thin_slide_rewritten",
        "family": "document",
        "lang": "fr",
        "kind": "deck",
        "user": "Fais une présentation pour aider les managers à réussir l'arrivée d'un nouveau collègue",
        "thin": "Le premier mois",
        "review": {
            "verdict": "revise",
            "parts": [
                {
                    "n": 3,
                    "problem": "La diapositive ne contient qu'un point alors que le plan annonce l'accompagnement du premier mois.",
                }
            ],
        },
        "must": [r"Rapport d'[ée]tonnement", r"Point hebdomadaire"],
    },
    {
        "id": "deck_cut_slide_rewritten",
        "family": "document",
        "lang": "fr",
        "kind": "deck",
        "user": "Fais une présentation pour aider les managers à réussir l'arrivée d'un nouveau collègue",
        "cut_slide": "Les erreurs à éviter",
        "review": {"verdict": "ok", "parts": []},
        "must": [r"Reporter les entretiens", r"Noyer sous la documentation"],
    },
    {
        "id": "deck_right_first_time",
        "family": "guard",
        "lang": "fr",
        "kind": "deck",
        "user": "Fais une présentation pour aider les managers à réussir l'arrivée d'un nouveau collègue",
        "review": {"verdict": "ok", "parts": []},
        "must": [r"D[ée]signer un parrain"],
        "max_writes": 6,
    },
]
