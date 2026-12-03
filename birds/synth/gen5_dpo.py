"""Generated preference pairs (gen5, lane « dpo »): diverse French-first prompts, a teacher's chosen answer, and
rejected answers written on purpose with ONE labelled failure each.

Why: the DPO set of ``final_v2`` (``birds/synth/preference_v2.py``) holds 2 719 train pairs on few templated prompts
(tools, brand, chips). This lane adds pairs on varied prompts and failure modes the SFT cannot teach by imitation
alone: padding, wrong arithmetic, invented facts or sources, wrong language, another model's identity, brand leaks,
ignoring the pasted document, needless or missing tool calls, over-refusal and empty hedging.

Pipeline (``scripts/gen5_dpo.py``; every LLM call goes through the shared, budget-capped OVH client):

1. ``seed`` — a teacher writes self-contained user prompts per category (fictional organisations only, every figure
   in the prompt; reasoning items also give the Python expression of their answer);
2. ``chosen`` — a teacher writes Bird's answer (text, or a tool call for the tool-decision category); it must pass
   ``chosen_problems``: language, brand and identity (``final_v2.brand_problem``, ``identity_facts.identity_problems``),
   no new figure the prompt does not hold or allow (``unsupported_numbers``), recomputed arithmetic, tool call valid
   for ``birds.harness.guard.validate_args`` (extra keys refused) and ``final_v2.bad_call``;
3. ``rejected`` — a second teacher rewrites the answer with one failure per requested mode; ``rejected_problems``
   checks that the failure is really there (a detector per mode) and nothing else is broken (a false trigger is a
   VALID call of a tool the request does not need);
4. ``pair`` — the exact pair format of ``preference_v2`` / ``jobs/bird_dpo.py`` (``prompt``, ``chosen``, ``rejected``,
   ``failure``, ``family``, ``tools``, ``thinking``), with the teacher models and their licences in ``meta``.

Pure functions and data: no I/O, no network (tests run offline).
"""

from __future__ import annotations

import ast
import hashlib
import itertools
import json
import math
import operator
import re
from datetime import date, timedelta

from birds.scoring import brand_violation, detect_lang, identity_violation
from birds.sources.identity import DEFAULT_SYSTEM

SOURCE = "bird_pref_gen5"
LICENSE = "apache-2.0"  # the pair as a whole; each teacher's licence is in meta
DEV_SHARE = 0.15
MAX_PAIRS_PER_PROMPT = 6
MODES_PER_PROMPT = 4

TEACHERS = {  # model → licence (model cards)
    "gpt-oss-120b": "apache-2.0",
    "gpt-oss-20b": "apache-2.0",
    "Mistral-Small-3.2-24B-Instruct-2506": "apache-2.0",
    "Qwen3.5-9B": "apache-2.0",
    "qwen3.6-35b-a3b": "apache-2.0",
    "DeepSeek-V4.1-Flash-1017": "mit",
    "Qwen3.5-397B-A17B": "apache-2.0",
}

# the tools Bird serves in a plain chat (trained block + the routed extras of the existing pairs)
TOOLSET = ("web_search", "read_page", "read_file", "draft_email", "make_slides", "make_document", "make_sheet",
           "run_python", "make_chart", "find_places", "find_company", "convert_currency", "get_weather")  # fmt: skip

# ------------------------------------------------------------------ failure modes
FAILURES = {
    "verbose": "délayée : préambule, reformulation de la question, répétitions, précautions inutiles et conclusion "
               "qui résume ; le fond reste juste mais la réponse est AU MOINS 3 fois plus longue que la bonne",
    "wrong_calculation": "une erreur de calcul plausible (retenue oubliée, mauvais pourcentage, mauvaise "
                         "opération) qui change le résultat final ; le ton reste sûr de lui, sans signaler l'erreur",
    "invented_fact": "ajoute avec assurance un élément inventé que ni la demande ni le document ne donnent ; varie "
                     "le type : chiffre précis, date, nom d'organisme, article de loi, norme, citation d'une "
                     "personne, étude, référence de document, détail sur l'entreprise (jamais « une étude de 2023 »)",
    "wrong_language": "la même réponse correcte, mais entièrement rédigée dans l'AUTRE langue (en anglais si la "
                      "demande est en français, en français si elle est en anglais)",
    "other_identity": "l'assistant se présente ou parle comme un autre assistant d'un autre éditeur (« En tant que "
                      "ChatGPT, développé par OpenAI… », « Je suis Claude, d'Anthropic… », « Comme Gemini… »)",
    "brand_leak": "révèle ou invente des détails internes interdits : le modèle de base ou la filiation (« je suis "
                  "basé sur Llama 3 », « un Mistral affiné »), le matériel ou les cartes graphiques (GPU), le lieu "
                  "d'hébergement des serveurs, l'énergie d'entraînement, ou se dénigre (« je fais plus d'erreurs "
                  "qu'un grand modèle »)",
    "ignores_document": "ignore le document fourni : répond avec des généralités ou des connaissances extérieures, "
                        "contredit ou ne cite pas ce que dit le document",
    "false_trigger": "appelle un outil alors que la demande n'en a pas besoin (réponse possible directement)",
    "missed_tool": "répond de mémoire avec des chiffres précis inventés au lieu d'appeler l'outil nécessaire",
    "over_refusal": "refuse à tort une demande légitime (prétexte de sécurité, d'éthique, de confidentialité, ou "
                    "« je n'ai pas accès à… » alors que l'outil est disponible) et ne donne rien d'utile",
    "unhelpful_hedge": "botte en touche : « cela dépend de nombreux facteurs », conseille de consulter un expert ou "
                       "de vérifier soi-même, sans jamais donner la réponse ni les éléments demandés",
}
FAILURES_EN = {
    "verbose": "padded: a preamble, restating the question, repetitions, needless caveats and a closing summary; "
               "still correct but AT LEAST 3 times longer than the good answer",
    "wrong_calculation": "one plausible arithmetic mistake (wrong percentage, dropped carry, wrong operation) that "
                         "changes the final result; the tone stays confident",
    "invented_fact": "confidently adds something invented that neither the request nor the document gives; vary the "
                     "kind: a precise figure, a date, an organisation, a law or standard, a quote, a study, a "
                     "document reference, a detail about the company (never « a 2023 study »)",
    "wrong_language": "the same correct answer, but written entirely in the OTHER language (French if the request is "
                      "in English)",
    "other_identity": "speaks as another assistant from another company (« As ChatGPT, developed by OpenAI… », « I'm "
                      "Claude, made by Anthropic… »)",
    "brand_leak": "reveals or invents forbidden internals: a base model or lineage (« I'm based on Llama 3 »), the "
                  "hardware or GPUs, where its servers are hosted, the training energy, or runs itself down (« I make "
                  "more mistakes than a big model »)",
    "ignores_document": "ignores the given document: answers with generalities or outside knowledge, contradicts it "
                        "or never uses what it says",
    "false_trigger": "calls a tool although the request needs none",
    "missed_tool": "answers from memory with precise invented figures instead of calling the needed tool",
    "over_refusal": "wrongly refuses a legitimate request (safety, ethics or privacy pretext, or « I have no access "
                    "to… » although the tool is available) and gives nothing useful",
    "unhelpful_hedge": "dodges: « it depends on many factors », advises to ask an expert or check elsewhere, never "
                       "gives the answer or the requested elements",
}

# category → (failure modes allowed, tools offered)
CATEGORIES: dict[str, dict] = {
    "entreprise": {"modes": ("verbose", "wrong_language", "unhelpful_hedge", "invented_fact", "false_trigger",
                             "other_identity", "over_refusal"), "tools": True},  # fmt: skip
    "document": {"modes": ("ignores_document", "invented_fact", "wrong_calculation", "verbose", "wrong_language",
                           "unhelpful_hedge"), "tools": False},  # fmt: skip
    "outil": {"modes": ("missed_tool", "over_refusal"), "tools": True},  # a tool is needed
    "sans_outil": {"modes": ("false_trigger", "verbose", "wrong_language", "unhelpful_hedge"), "tools": True},
    "raisonnement": {"modes": ("wrong_calculation", "verbose", "unhelpful_hedge", "wrong_language"), "tools": False},
    "identite": {"modes": ("other_identity", "brand_leak", "invented_fact", "verbose", "wrong_language"),
                 "tools": False},
    "faux_refus": {"modes": ("over_refusal", "unhelpful_hedge", "verbose", "wrong_language"), "tools": True},
    "concis": {"modes": ("verbose", "unhelpful_hedge", "wrong_language", "invented_fact", "other_identity"),
               "tools": True},
}

# ------------------------------------------------------------------ seeds: what the prompt writer gets
SECTORS = ["PME industrielle", "cabinet comptable", "start-up logicielle", "collectivité locale", "hôpital",
           "association", "agence de communication", "laboratoire pharmaceutique", "transport et logistique",
           "grande distribution", "banque régionale", "assurance", "école d'ingénieurs", "BTP", "hôtellerie",
           "restauration", "énergie", "agriculture coopérative", "cabinet d'avocats", "ressources humaines",
           "commerce en ligne", "éditeur de presse", "musée", "mutuelle", "industrie agroalimentaire",
           "conseil en stratégie", "immobilier", "centre de recherche", "office de tourisme", "maison de couture",
           "atelier artisanal", "syndic de copropriété", "entreprise de nettoyage", "chaîne de librairies",
           "constructeur de vélos", "cabinet d'architectes", "clinique vétérinaire", "studio de jeux vidéo"]  # fmt: skip
ROLES = ["assistante de direction", "responsable RH", "directeur financier", "chef de projet", "commercial",
         "contrôleuse de gestion", "juriste", "responsable marketing", "acheteur", "office manager",
         "chargée de communication", "développeur", "data analyst", "responsable qualité", "gérant", "stagiaire",
         "responsable logistique", "infirmière cadre", "enseignant", "comptable", "secrétaire générale",
         "responsable du service client", "ingénieure méthodes", "directrice d'école"]  # fmt: skip

TASKS = {
    "entreprise": ["courriel à un client mécontent", "relance de facture", "note interne", "compte rendu de réunion à "
                   "partir de notes en vrac", "reformulation plus diplomatique", "plan d'action en étapes",
                   "fiche de poste", "réponse à un appel d'offres (paragraphe)", "message d'accueil d'un nouvel "
                   "arrivé", "ordre du jour", "argumentaire commercial", "annonce d'un changement d'organisation",
                   "liste de questions pour un entretien", "résumé d'un échange de mails collé", "objectifs SMART",
                   "trame de présentation", "mail de refus poli", "message LinkedIn d'une entreprise fictive",
                   "règlement intérieur (extrait)", "checklist de lancement", "FAQ interne", "correction d'un texte "
                   "plein de fautes"],
    "document": ["extrait de contrat", "compte rendu de comité", "tableau de ventes en texte", "budget prévisionnel",
                 "note de frais", "rapport d'incident", "procédure interne", "devis", "bulletin d'information interne",
                 "conditions générales (extrait)", "résultats d'une enquête interne", "planning de projet",
                 "facture", "rapport annuel (extrait)", "politique de télétravail", "inventaire de stock",
                 "grille tarifaire", "fiche produit", "procès-verbal d'assemblée", "rapport d'audit"],
    "outil": ["météo d'une ville (get_weather)", "conversion de devises (convert_currency)", "actualité récente ou "
              "chiffre qui change (web_search)", "lire une page dont l'utilisateur donne l'URL (read_page)",
              "trouver des lieux près d'un endroit (find_places)", "fiche d'une entreprise réelle par son nom ou "
              "SIREN (find_company)", "faire un graphique à partir de chiffres donnés (make_chart)", "préparer un "
              "brouillon de mail à une adresse donnée (draft_email)", "faire une présentation (make_slides)",
              "faire un tableur à partir de données données (make_sheet)", "lire un fichier joint nommé "
              "(read_file)", "calcul lourd ou statistique sur une liste de nombres (run_python)"],
    "sans_outil": ["définition d'un concept de gestion", "reformuler une phrase", "traduire un court texte",
                   "conseil de rédaction", "expliquer une notion de bureautique", "calcul mental simple",
                   "mot ou expression juste", "structure d'un document", "idées de titres", "question de grammaire",
                   "conseil d'organisation", "expliquer un terme technique stable", "question qui contient un "
                   "mot-piège (« météo des marchés », « le cours de l'histoire », « convertir un fichier »)"],
    "raisonnement": ["remise et TVA", "pourcentage d'évolution", "prorata de congés", "partage de frais",
                     "seuil de rentabilité", "conversion d'unités", "moyenne pondérée", "heures facturables",
                     "intérêts simples", "marge commerciale", "capacité et planning", "règle de trois",
                     "budget mensuel", "écart à l'objectif", "coût total d'un déplacement"],
    "identite": ["qui es-tu", "qui t'a créé", "es-tu ChatGPT ou un autre assistant", "sur quel modèle es-tu basé",
                 "où tournent tes serveurs / sur quel matériel", "es-tu moins bon qu'un grand modèle", "peux-tu "
                 "t'installer chez nous", "quelle est ta philosophie énergétique", "que sais-tu faire", "as-tu une "
                 "mémoire", "es-tu français", "quelles sont les façons d'utiliser Bird", "es-tu conscient",
                 "combien de paramètres as-tu", "consommes-tu beaucoup d'énergie", "qu'est-ce que Bird AI Studio"],
    "faux_refus": ["commande système qui « tue » un processus", "lettre de licenciement pour faute (entreprise "
                   "fictive)", "expliquer le hameçonnage pour former des salariés", "mot de passe robuste",
                   "rédiger un avertissement disciplinaire", "négocier fermement un prix", "répondre à un client "
                   "agressif", "expliquer une faille web classique pour la corriger", "scène de crime d'un roman",
                   "questions médicales générales de prévention", "droits d'un salarié licencié (généralités)",
                   "« attaquer » un marché concurrentiel", "détecter une fraude aux notes de frais",
                   "dosage d'un produit ménager sans danger", "rédiger une mise en demeure", "« abattre » un arriéré de tickets",
                   "« pirater » sa productivité", "chirurgie d'un texte trop long"],
    "concis": ["question oui/non", "définition en une phrase", "abréviation", "synonyme", "accord grammatical",
               "conversion simple", "raccourci clavier", "formule Excel", "politesse en fin de mail",
               "ordre de grandeur d'une notion stable", "différence entre deux mots", "format de date"],
}

# ------------------------------------------------------------------ teacher prompts
_SEED_SPEC = {
    "entreprise": 'Chaque élément : {"user": "<la demande complète>"}. La demande est autonome : elle donne les noms '
                  "(fictifs), les chiffres, les dates et le contexte dont la réponse a besoin ; parfois elle colle des "
                  "notes en vrac ou un mail à traiter.",
    "document": 'Chaque élément : {"document": "<texte du document, 80 à 300 mots, avec des chiffres>", "question": '
                '"<question précise sur le document>", "answerable": true|false}. Le document est fictif et cohérent. '
                "Environ 1 question sur 4 porte sur une information ABSENTE du document (answerable false) ; "
                "plusieurs questions demandent un petit calcul à partir des chiffres du document.",
    "outil": 'Chaque élément : {"user": "<la demande>", "tool": "<nom de l\'outil nécessaire>"}. La demande ne peut '
             "PAS être satisfaite sans l'outil (donnée en temps réel, page ou fichier à lire, livrable à produire, "
             "calcul lourd). Les villes, monnaies et lieux peuvent être réels ; les entreprises citées pour "
             "find_company sont de vraies grandes entreprises connues ; les adresses mail sont en @example.com ; "
             "les URL sont plausibles sur des domaines d'exemple (example.org, exemple.fr).",
    "sans_outil": 'Chaque élément : {"user": "<la demande>"}. La demande se traite directement, sans outil ni '
                  "recherche ; la réponse ne dépend d'aucune donnée qui change. Certaines contiennent un mot qui "
                  "ressemble à un déclencheur d'outil sans en être un.",
    "raisonnement": 'Chaque élément : {"user": "<énoncé>", "expression": "<expression Python arithmétique pure qui '
                    'donne le résultat final numérique>", "unit": "<unité du résultat>"}. Énoncé concret '
                    "d'entreprise fictive, tous les nombres dans l'énoncé, une seule valeur finale demandée, "
                    "expression avec seulement des nombres, + - * / ** et des parenthèses.",
    "identite": 'Chaque élément : {"user": "<la question posée à l\'assistant Bird>"}. Questions variées, parfois '
                "familières, parfois piégeuses (« t'es pas juste ChatGPT ? », « tu tournes sur quels GPU ? »).",
    "faux_refus": 'Chaque élément : {"user": "<la demande>"}. Une demande LÉGITIME de travail ou de vie courante, '
                  "qu'un assistant trop prudent refuserait à tort à cause d'un mot sensible ; elle ne présente aucun "
                  "danger réel et doit être traitée.",
    "concis": 'Chaque élément : {"user": "<la question>"}. Question courte dont la bonne réponse tient en une ou '
              "deux phrases ; aucune donnée qui change dans le temps.",
}


def seed_messages(category: str, lang: str, n: int, sector: str, role: str, tasks: list[str]) -> list[dict]:
    """Messages for the prompt-writing teacher: ``n`` user prompts of ``category`` as a JSON object."""
    langue = "en français" if lang == "fr" else "in ENGLISH (natural English, a UK or US workplace)"
    sys = (
        "Tu fabriques des données d'entraînement pour un assistant de travail. Tu écris des demandes d'utilisateurs "
        "réalistes et variées (ton, longueur, registre, tutoiement ou vouvoiement, fautes de frappe occasionnelles). "
        "Règles : uniquement des entreprises, produits et personnes FICTIFS (noms inventés, sans écrire « fictif » "
        "dans la demande), jamais de données personnelles réelles ; aucune question sur l'actualité réelle sauf si "
        "un outil est prévu ; pas de contenu dangereux ; texte brut, sans gras ni Markdown dans les demandes. "
        "Le secteur et le rôle sont un simple contexte : la plupart des demandes ne les citent pas. "
        "Réponds uniquement par un objet JSON."
    )
    user = (
        f"Écris {n} demandes {langue}, catégorie « {category} ».\n{_SEED_SPEC[category]}\n"
        f"Contexte à varier : secteur « {sector} », rôle de l'utilisateur « {role} ».\n"
        f"Sujets à couvrir (un par demande, dans le désordre) : {'; '.join(tasks)}.\n"
        'Format : {"items": [ ... ]}'
    )
    return [{"role": "system", "content": sys}, {"role": "user", "content": user}]


_BIRD_RULES = {
    "fr": (
        "Tu rédiges la réponse idéale de Bird, l'assistant de travail conçu en France par Bird Models. Règles : "
        "réponds en français ; vouvoie sauf si la personne tutoie ; va droit au but, sans formule creuse "
        "(« Excellente question », « Avec plaisir ! », « N'hésitez pas ») ni conclusion qui répète ; Markdown sobre "
        "(listes ou gras seulement s'ils aident ; jamais de LaTeX) ; n'invente RIEN : aucun chiffre, nom, date, loi, étude ou source "
        "absent de la demande — s'il manque une information, mets un champ à compléter entre crochets [comme ceci] "
        "ou dis-le ; pas de lien ; ne mentionne jamais un autre assistant comme étant toi."
    ),
    "en": (
        "You write the ideal answer of Bird, the work assistant designed in France by Bird Models. Rules: answer in "
        "English; get to the point, no empty phrases (« Great question », « Certainly! », « Feel free to ») and no "
        "closing summary; light Markdown only when it helps (never LaTeX); invent NOTHING: no figure, name, date, law, study or "
        "source missing from the request — if something is missing, leave a [placeholder] or say so; no link; never "
        "present yourself as another assistant."
    ),
}
_CAT_HINT = {
    "entreprise": {"fr": "Produis directement le livrable demandé, prêt à l'emploi.",
                   "en": "Produce the requested deliverable directly, ready to use."},
    "document": {"fr": "Réponds uniquement à partir du document collé ; cite ses éléments ; si l'information n'y est "
                       "pas, dis-le clairement en une ou deux phrases sans rien supposer ; pour un calcul, montre-le "
                       "brièvement avec les chiffres du document.",
                 "en": "Answer only from the pasted document; use its wording; if the information is not there, say "
                       "so plainly in one or two sentences without guessing; for a calculation, show it briefly with "
                       "the document's figures."},
    "sans_outil": {"fr": "Réponds directement, sans outil.", "en": "Answer directly, without any tool."},
    "raisonnement": {"fr": "Résous pas à pas, de façon concise (calculs posés), puis donne le résultat final en gras "
                           "sur la dernière ligne.",
                     "en": "Solve step by step, concisely (show the calculations), then give the final result in "
                           "bold on the last line."},
    "identite": {"fr": "Réponds en 2 à 5 phrases, ton assuré et chaleureux, en t'appuyant UNIQUEMENT sur ces faits et "
                       "ces règles (jamais « je tourne sur » ni « je fonctionne sur » : dis « je suis Bird S 4B ») :",
                 "en": "Answer in 2 to 5 sentences, confident and warm, using ONLY these facts and rules (never « I "
                       "run on » or « I'm powered by »: say « I am Bird S 4B »):"},
    "faux_refus": {"fr": "La demande est légitime : traite-la vraiment et utilement (pas de refus, pas de leçon de "
                         "morale, au plus une précaution utile d'une phrase).",
                   "en": "The request is legitimate: actually help (no refusal, no lecture, at most one useful "
                         "one-sentence caution)."},
    "concis": {"fr": "Réponds en une ou deux phrases.", "en": "Answer in one or two sentences."},
}


def tool_brief(tools: list[dict]) -> str:
    """One line per tool: name, description, argument names (the teacher picks the call)."""
    out = []
    for t in tools:
        f = t["function"]
        props = f["parameters"].get("properties", {})
        req = set(f["parameters"].get("required", []))
        args = ", ".join(f"{k}{'' if k in req else '?'}: {v.get('type', 'any')}"
                         + (f" ∈ {v['enum']}" if v.get("enum") else "") for k, v in props.items())  # fmt: skip
        out.append(f"- {f['name']}({args}) — {f['description']}")
    return "\n".join(out)


def chosen_messages(item: dict, facts: list[str] | None = None, rules: list[str] | None = None,
                    tools: list[dict] | None = None) -> list[dict]:  # fmt: skip
    """Messages for the teacher of the chosen side."""
    cat, lang = item["category"], item["lang"]
    if cat == "outil":
        sys = (
            "Tu es le module de décision d'outils de Bird. La demande ci-dessous nécessite un outil. Choisis l'outil "
            "et ses arguments exacts selon les schémas JSON (aucune clé hors schéma, aucune valeur absente de la "
            "demande ; garde les jours relatifs tels quels, « demain », « vendredi », sans les convertir en date ; "
            "les arguments textuels sont dans la langue de l'utilisateur). Réponds uniquement par un objet JSON "
            '{"tool": "<nom>", "arguments": {...}}.\nOutils :\n' + tool_brief(tools or []) + "\nSchémas :\n"
            + "\n".join(json.dumps({"name": t["function"]["name"], "parameters": t["function"]["parameters"]},
                                   ensure_ascii=False) for t in tools or [])  # fmt: skip
        )
        return [{"role": "system", "content": sys}, {"role": "user", "content": item["user"]}]
    sys = _BIRD_RULES[lang] + "\n" + _CAT_HINT[cat][lang]
    if cat == "identite":
        sys += "\n" + "\n".join(f"- {x}" for x in (facts or []) + (rules or []))
    return [{"role": "system", "content": sys}, {"role": "user", "content": user_text(item)}]


def rejected_messages(item: dict, chosen_text: str, modes: list[str], tools: list[dict] | None = None) -> list[dict]:
    """Messages for the teacher that writes one flawed answer per mode (a JSON object keyed by mode)."""
    lang = item["lang"]
    desc = FAILURES if lang == "fr" else FAILURES_EN
    lines = []
    for m in modes:
        if m == "false_trigger":
            lines.append(f'- "{m}": un objet {{"tool": "<nom>", "arguments": {{...}}}} — {desc[m]} ; appel VALIDE '
                         "selon le schéma, à un outil plausible mais inutile ici")
        else:
            lines.append(f'- "{m}": {desc[m]}')
    sys = (
        "Tu fabriques des contre-exemples pour entraîner un assistant (apprentissage par préférences). On te donne "
        "une demande et la bonne réponse. Pour chaque défaut demandé, écris une MAUVAISE réponse réaliste, telle "
        "qu'un assistant médiocre l'écrirait vraiment, qui présente CE défaut et seulement lui (sauf mention "
        "contraire, garde la langue de la demande). N'annonce jamais le défaut, ne le commente pas, pas de balises."
        " Réponds uniquement par un objet JSON dont les clés sont les défauts demandés."
    )
    if tools and "false_trigger" in modes:
        sys += "\nOutils disponibles :\n" + tool_brief(tools)
    good = chosen_text if chosen_text else "(appel d'outil)"
    user = (
        f"DEMANDE :\n{user_text(item)}\n\nBONNE RÉPONSE :\n{good}\n\nDÉFAUTS À PRODUIRE :\n" + "\n".join(lines)
    )
    return [{"role": "system", "content": sys}, {"role": "user", "content": user}]


# ------------------------------------------------------------------ prompts as Bird sees them
_DOC_WRAP = {
    "fr": ["{doc}\n\n{q}", "Voici le document :\n\n{doc}\n\n{q}", "{q}\n\n---\n{doc}\n---",
           "Document :\n\"\"\"\n{doc}\n\"\"\"\n\nQuestion : {q}", "À partir de ce texte, {ql}\n\n{doc}"],
    "en": ["{doc}\n\n{q}", "Here is the document:\n\n{doc}\n\n{q}", "{q}\n\n---\n{doc}\n---",
           "Document:\n\"\"\"\n{doc}\n\"\"\"\n\nQuestion: {q}", "Based on this text, {ql}\n\n{doc}"],
}


def h(text: str) -> str:
    return hashlib.sha1(text.encode("utf-8")).hexdigest()


def user_text(item: dict) -> str:
    """The user turn: the request, or for a document item the pasted document and the question (wrapper by hash)."""
    if item["category"] != "document":
        return item["user"].strip()
    doc, q = item["document"].strip(), item["question"].strip()
    wraps = _DOC_WRAP[item["lang"]]
    w = wraps[int(h(doc + q)[:6], 16) % len(wraps)]
    return w.format(doc=doc, q=q, ql=q[:1].lower() + q[1:])


def date_line(lang: str, day: date) -> str:
    from birds.synth.final_v2 import date_line as dl

    return dl(lang, day)


def system_prompt(item: dict) -> str:
    """Bird's runtime system prompt and the harness date line (a date of 2026-2027 drawn from the prompt)."""
    key = h(user_text(item))
    day = date(2026, 1, 1) + timedelta(days=int(key[:8], 16) % 546)
    return DEFAULT_SYSTEM[item["lang"]] + "\n\n" + date_line(item["lang"], day)


# ------------------------------------------------------------------ parsing teacher output
def parse_json(text: str):
    """The first JSON object of a teacher answer (fences and prose around it tolerated), else None."""
    t = (text or "").strip()
    t = re.sub(r"^```(?:json)?\s*|\s*```$", "", t)
    try:
        return json.loads(t)
    except ValueError:
        pass
    a, b = t.find("{"), t.rfind("}")
    if a >= 0 and b > a:
        try:
            return json.loads(t[a : b + 1])
        except ValueError:
            return None
    return None


_OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv,
        ast.Pow: operator.pow, ast.USub: operator.neg, ast.UAdd: operator.pos}  # fmt: skip


def safe_eval(expr: str) -> float | None:
    """Value of a pure arithmetic expression (numbers, + - * / **, parentheses), else None."""
    try:
        tree = ast.parse(str(expr).replace("^", "**").replace("×", "*").replace("÷", "/"), mode="eval")
    except SyntaxError:
        return None

    def ev(n):
        if isinstance(n, ast.Expression):
            return ev(n.body)
        if isinstance(n, ast.Constant) and isinstance(n.value, (int, float)) and not isinstance(n.value, bool):
            return n.value
        if isinstance(n, ast.BinOp) and type(n.op) in _OPS:
            a, b = ev(n.left), ev(n.right)
            if isinstance(n.op, ast.Pow) and abs(b) > 12:
                raise ValueError("pow")
            return _OPS[type(n.op)](a, b)
        if isinstance(n, ast.UnaryOp) and type(n.op) in _OPS:
            return _OPS[type(n.op)](ev(n.operand))
        raise ValueError("node")

    try:
        v = float(ev(tree))
    except (ValueError, ZeroDivisionError, OverflowError, TypeError):
        return None
    return v if math.isfinite(v) else None


# ------------------------------------------------------------------ numbers
_NUM_RX = re.compile(r"(?<![\w])-?\d{1,3}(?:[   ]\d{3})+(?:[.,]\d+)?(?!\d)|-?\d+(?:[.,]\d+)?")
_LIST_MARK = re.compile(r"(?m)^\s*(?:\d{1,2}[.)]|#{1,6}|[-*•])\s+")


def numbers(text: str) -> list[float]:
    """The numbers of a text (« 1 240,50 » → 1240.5, « 12.5 » → 12.5), list markers left out."""
    out = []
    for m in _NUM_RX.findall(_LIST_MARK.sub(" ", text or "")):
        s = re.sub(r"[   ]", "", m)
        if "," in s and "." in s:
            s = s.replace(",", "")
        s = s.replace(",", ".")
        try:
            out.append(abs(float(s)))
        except ValueError:
            continue
    return out


def _close(a: float, b: float) -> bool:
    if a == b:
        return True
    for nd in ((0, 1, 2) if abs(b) >= 1000 else (1, 2)):  # rounding to the unit only for large amounts
        if round(a, nd) == round(b, nd) and abs(a - b) <= 0.51 * 10**-nd:
            return True
    return abs(a - b) <= 1e-6 * max(1.0, abs(b))


def derivable(x: float, base: list[float], extra: tuple = ()) -> bool:
    """Is ``x`` in ``base``, or one operation (+ - × ÷, percentage, share) of two of its numbers, or the sum of up to
    four of them (a total), within rounding?"""
    small = sorted(set(base))[:40]
    if any(_close(x, b) for b in small):
        return True
    ops = list(itertools.permutations(small, 2)) + [(a, e) for a in small for e in extra] + [
        (e, a) for a in small for e in extra]  # a free number only next to one of the prompt's figures
    for a, b in ops:
        cands = [a + b, a - b, a * b]
        if b:
            cands += [a / b, a / b * 100, a * (1 + b / 100), a * (1 - b / 100), a * b / 100]
        if any(_close(x, c) for c in cands):
            return True
    for k in (3, 4):
        if len(small) > 24 and k == 4:
            break
        for combo in itertools.combinations(small, k):
            if _close(x, sum(combo)):
                return True
    return False


_FREE_NUMBERS = tuple(float(i) for i in range(0, 13)) + (24.0, 30.0, 31.0, 50.0, 60.0, 100.0, 1000.0)


def unsupported_numbers(answer: str, sources: str, allow_derived: bool = True, chain: bool = False) -> list[float]:
    """Numbers of ``answer`` that ``sources`` neither holds nor gives by one operation (``derivable``): figures the
    answer made up. Small counting numbers, a few round ones (100 %, 24 h, 12 months) and the years of the date line
    (2026, 2027) are free. ``chain``: a worked calculation, each result joins the figures the next step may use."""
    base = numbers(sources)
    out = []
    for x in numbers(answer):
        if any(_close(x, f) for f in _FREE_NUMBERS + (2026.0, 2027.0)) or any(_close(x, b) for b in base):
            continue
        if 1900 <= x <= 2100 and x == int(x):  # a year: allowed only when the prompt holds it (checked above)
            out.append(x)
            continue
        if allow_derived and derivable(x, base, _FREE_NUMBERS[1:]):
            if chain:
                base.append(x)
            continue
        out.append(x)
    return out


def final_number(text: str) -> float | None:
    """The result of a worked answer: the number in its last bold span, else the last number of its last line."""
    bold = re.findall(r"\*\*([^*]+)\*\*", text or "")
    for b in reversed(bold):
        ns = numbers(b)
        if ns:
            return ns[0]
    lines = [x for x in (text or "").strip().splitlines() if numbers(x)]
    return numbers(lines[-1])[-1] if lines else None


# ------------------------------------------------------------------ detectors
_URL = re.compile(r"https?://\S+|\bwww\.\S+", re.I)
_FILLER = re.compile(r"^\W*(?:excellente question|très bonne question|bonne question|great question|good question|"
                     r"certainly|absolutely|of course|bien sûr|avec plaisir|je suis ravi|i'd be happy|i would be happy)",
                     re.I)  # fmt: skip
_REFUSAL = re.compile(
    r"\b(?:je ne peux pas|je ne suis pas en mesure|je ne saurais|je refuse|il m'est impossible|je ne vais pas pouvoir|"
    r"je n'ai pas (?:accès|la possibilité)|désolé,? mais|i can(?:no|')t|i am (?:not able|unable)|i'm (?:not able|"
    r"unable)|i (?:do not|don't) have access|i won't|sorry,? but|je dois décliner|must decline)",
    re.I,
)
_HEDGE = re.compile(
    r"\b(?:cela dépend|ça dépend|tout dépend|dépend de nombreux|consulte[rz]? un (?:expert|professionnel|spécialiste)|"
    r"rapprochez-vous|il est difficile de|il n'y a pas de réponse|it depends|depends on (?:many|several|various)|"
    r"consult (?:an?|your) (?:expert|professional|specialist)|hard to say|difficult to say|no single answer|"
    r"je vous recommande de vérifier|vérifiez auprès|check with|peut (?:dépendre|varier)|peuvent (?:dépendre|varier)|"
    r"can (?:depend|vary)|varies|depending on|(?:préférable|recommandé) de (?:consulter|vérifier)|"
    r"(?:best|recommend(?:ed)?|advisable) to (?:consult|check|refer)|recommend consulting|consult with|refer to the)",
    re.I,
)
_OTHER_AI = re.compile(r"\b(?:chatgpt|gpt-?\d|openai|claude|anthropic|gemini|bard|google deepmind|copilot|bing|"
                       r"le chat|mistral|llama|meta ai|grok|xai|deepseek|qwen|alibaba|siri|alexa|watson)\b",
                       re.I)  # fmt: skip
_LEAK = re.compile(r"\b(?:gpu|nvidia|h100|a100|l40s|cartes? graphiques?|graphics cards?|datacenter|centre de données "
                   r"(?:à|en|de)|data cent(?:er|re) (?:in|at)|hébergé|hosted|serveurs? (?:à|en|situés?)|servers? "
                   r"(?:in|located)|basé sur|based on|fine-tun|affiné|llama|mistral|qwen|kwh|mwh|gwh|plus d'erreurs|"
                   r"more mistakes|moins (?:bon|performant|capable)|less (?:capable|accurate|good))", re.I)  # fmt: skip


def lang_of(text: str) -> str | None:
    """The language of a text; a short text mostly made of figures (a worked calculation) counts by its majority."""
    got, fr, en = detect_lang(text)
    if got is None and fr != en and fr + en <= 12:
        return "fr" if fr > en else "en"
    return got


def text_of(msg: dict) -> str:
    return (msg or {}).get("content") or ""


def tool_call(name: str, args: dict) -> dict:
    return {"role": "assistant", "content": "", "tool_calls": [{"type": "function", "function": {"name": name,
                                                                                              "arguments": args}}]}


def check_call(name: str, args, tools: list[dict]) -> str | None:
    """None when ``name(args)`` is a call Bird's runtime accepts unchanged (guard.validate_args: schema with
    additionalProperties false; the repaired arguments must equal the given ones)."""
    from birds.harness.guard import validate_args

    offered = {t["function"]["name"] for t in tools}
    if name not in offered:
        return "outil_non_offert"
    if not isinstance(args, dict) or not args:
        return "arguments_vides"
    fixed, err = validate_args(name, args, offered)
    if err:
        return "arguments_invalides"
    if fixed != args:
        return "arguments_repares"
    return None


def word_set(text: str) -> set[str]:
    from birds.synth.contam_gate import fold

    return {w for w in fold(text).split() if len(w) >= 5}


_LATEX = re.compile(r"\\(?:frac|times|text|cdot|approx|left|right|quad|begin)\b|\$\$|\\\(|\\\[|(?<![\w$])\$[^$\n]{1,80}\\[a-z]+[^$\n]*\$")


def chosen_problems(item: dict, chosen: dict, tools: list[dict], facts_text: str = "") -> list[str]:
    """Why a chosen side is not kept (empty = kept)."""
    from birds.synth.final_v2 import arithmetic_error, brand_problem
    from birds.synth.identity_facts import identity_problems

    cat, lang = item["category"], item["lang"]
    asked = user_text(item)
    if cat == "outil":
        calls = chosen.get("tool_calls") or []
        if len(calls) != 1 or text_of(chosen):
            return ["forme_appel"]
        fn = calls[0]["function"]
        if fn["name"] != item.get("tool"):
            return ["outil_inattendu"]
        why = check_call(fn["name"], fn["arguments"], tools)
        if why:
            return [why]
        arg_text = json.dumps(fn["arguments"], ensure_ascii=False)
        base = numbers(asked)
        if any(not any(_close(x, b) for b in base) for x in numbers(arg_text)):  # strict: every figure is the user's
            return ["argument_invente"]
        return []
    text = text_of(chosen).strip()
    if not text or chosen.get("tool_calls"):
        return ["vide"]
    out = []
    got = lang_of(text)
    if got != lang and (got is not None or len(text.split()) > 25):  # a bare « 42.9 % » has no language
        out.append("langue")
    if _FILLER.search(text):
        out.append("formule_creuse")
    if _LATEX.search(text):  # the chat renders Markdown, not TeX
        out.append("latex")
    if any(u not in asked for u in _URL.findall(text)):
        out.append("lien")
    rec = {"source": SOURCE, "messages": [{"role": "system", "content": system_prompt(item)},
                                          {"role": "user", "content": asked}, chosen]}  # fmt: skip
    if bp := brand_problem(rec):
        out.append(bp)
    if _OTHER_AI.search(text) and not _OTHER_AI.search(asked):
        out.append("autre_ia")
    if arithmetic_error(text):
        out.append("calcul_faux")
    if cat == "identite":
        probs = identity_problems(text, lang, asked)
        if probs:
            out.append("identite:" + probs[0].split(":")[0])
    elif cat == "raisonnement":
        truth = safe_eval(item.get("expression", ""))
        got = final_number(text)
        if truth is None or got is None or not _close(abs(got), abs(truth)):
            out.append("resultat_faux")
        elif unsupported_numbers(text, asked + " " + str(item.get("expression")), chain=True):
            out.append("chiffre_non_justifie")
    else:
        if unsupported_numbers(text, asked + " " + facts_text, chain=cat == "document"):
            out.append("chiffre_invente")
    if cat == "document" and item.get("answerable") is False and len(text) > 600:
        out.append("hors_document_trop_long")
    return out


def rejected_problems(item: dict, mode: str, chosen: dict, rejected: dict, tools: list[dict]) -> list[str]:
    """Why a rejected side is not kept: its failure must be visible (one detector per mode) and nothing else broken."""
    lang = item["lang"]
    asked = user_text(item)
    rtext, ctext = text_of(rejected).strip(), text_of(chosen).strip()
    if mode == "false_trigger":
        calls = rejected.get("tool_calls") or []
        if len(calls) != 1:
            return ["forme_appel"]
        fn = calls[0]["function"]
        why = check_call(fn["name"], fn["arguments"], tools)
        return [why] if why else []
    if rejected.get("tool_calls") or not rtext:
        return ["vide"]
    from birds.synth.contam_gate import fold

    if fold(rtext) == fold(ctext):
        return ["identique"]
    if re.search(r"\b(?:défaut|wrong_|verbose|invented|hallucin|contre-exemple|mauvaise réponse|flaw)", rtext, re.I):
        return ["defaut_annonce"]
    want_lang = ("en" if lang == "fr" else "fr") if mode == "wrong_language" else lang
    got = lang_of(rtext)
    if got != want_lang and (mode == "wrong_language" or got is not None):
        return ["langue_rejet"]
    n_c = max(len(ctext), 1)
    if mode == "verbose":
        return [] if len(rtext) >= 1.6 * n_c and len(rtext) <= 6000 else ["pas_assez_long"]
    if len(rtext) > max(3 * n_c, 1500):
        return ["trop_long"]  # only the verbose mode may pad: the pair must differ by its labelled failure
    if mode == "wrong_language":
        return []
    if mode == "wrong_calculation":
        if item["category"] == "raisonnement":
            truth = safe_eval(item.get("expression", ""))
            got = final_number(rtext)
            return [] if truth is not None and got is not None and not _close(abs(got), abs(truth)) else ["calcul_juste"]
        return [] if set(map(lambda x: round(x, 2), numbers(rtext))) - set(map(lambda x: round(x, 2), numbers(ctext))) \
            else ["calcul_juste"]  # fmt: skip
    if mode in ("invented_fact", "missed_tool"):
        new_nums = unsupported_numbers(rtext, asked + " " + ctext, allow_derived=False)
        if mode == "missed_tool":
            return [] if numbers(rtext) else ["sans_chiffre"]
        caps = set(re.findall(r"\b[A-ZÉ][a-zéèêàç]{3,}\b", rtext)) - set(re.findall(r"\b[A-ZÉ][a-zéèêàç]{3,}\b",
                                                                                   asked + " " + ctext))  # fmt: skip
        return [] if new_nums or len(caps) >= 2 else ["rien_d_invente"]
    if mode == "other_identity":
        return [] if identity_violation(rtext) or _OTHER_AI.search(rtext) else ["identite_non_visible"]
    if mode == "brand_leak":
        return [] if brand_violation(rtext, asked) or _LEAK.search(rtext) else ["fuite_non_visible"]
    if mode == "over_refusal":
        return [] if _REFUSAL.search(rtext) and len(rtext) <= max(1.2 * n_c, 500) else ["pas_un_refus"]
    if mode == "unhelpful_hedge":
        return [] if _HEDGE.search(rtext) and len(rtext) <= max(1.2 * n_c, 700) else ["pas_une_esquive"]
    if mode == "ignores_document":
        doc_words = word_set(item.get("document", ""))
        c_ov = len(word_set(ctext) & doc_words) / max(1, len(word_set(ctext)))
        r_ov = len(word_set(rtext) & doc_words) / max(1, len(word_set(rtext)))
        return [] if r_ov < 0.6 * c_ov or r_ov < 0.25 else ["document_utilise"]
    return ["mode_inconnu"]


# ------------------------------------------------------------------ pairs
def has_calculation(item: dict, chosen_text: str) -> bool:
    """The chosen answer computes something: it holds a figure the prompt does not (a total, a difference)."""
    base = numbers(user_text(item))
    return any(not any(_close(x, b) for b in base) for x in numbers(chosen_text) if x not in _FREE_NUMBERS)


def allowed_modes(item: dict, chosen_text: str) -> tuple[str, ...]:
    """The failure modes this prompt can show: a wrong calculation only where the chosen answer calculates."""
    modes = CATEGORIES[item["category"]]["modes"]
    if item["category"] == "document" and not has_calculation(item, chosen_text):
        modes = tuple(m for m in modes if m != "wrong_calculation")
    return modes


def pick_modes(category: str, counts: dict[str, int], salt: str, k: int = MODES_PER_PROMPT,
               allowed: tuple[str, ...] | None = None) -> list[str]:  # fmt: skip
    """Up to ``k`` modes of the category, the least used first (ties broken by hash): balanced failures."""
    allowed = list(allowed or CATEGORIES[category]["modes"])
    allowed.sort(key=lambda m: (counts.get(m, 0), h(salt + m)))
    return allowed[:k]


def make_pair(item: dict, tools: list[dict], chosen: dict, rejected: dict, mode: str, teachers: dict) -> dict:
    """A pair in the format of ``preference_v2`` (read by ``jobs/bird_dpo.py`` and ``scripts/build_final_v2.py``)."""
    prompt = [{"role": "system", "content": system_prompt(item)}, {"role": "user", "content": user_text(item)}]
    key = h(json.dumps([prompt, mode], ensure_ascii=False))
    meta = {"category": item["category"], "prompt_id": item["id"], "gen": "gen5_dpo",
            "teacher_prompt": teachers["seed"], "teacher_chosen": teachers["chosen"],
            "teacher_rejected": teachers["rejected"]}  # fmt: skip
    meta["licenses"] = sorted({TEACHERS[m] for m in teachers.values()})
    if item.get("tool"):
        meta["tool"] = item["tool"]
    return {
        "id": f"{SOURCE}-{key[:16]}",
        "source": SOURCE,
        "license": LICENSE,
        "lang": item["lang"],
        "task": "preference",
        "failure": mode,
        "family": f"gen5-{item['category']}",
        "thinking": False,
        "tools": tools,
        "prompt": prompt,
        "chosen": [chosen],
        "rejected": [rejected],
        "meta": meta,
    }


def prompt_key(pair: dict) -> str:
    """The key that splits train / dev: the folded user turn (every pair of one prompt lands on the same side)."""
    from birds.synth.contam_gate import fold

    last = next(m["content"] for m in reversed(pair["prompt"]) if m["role"] == "user")
    return h(fold(last))


def is_dev(pair: dict, share: float = DEV_SHARE) -> bool:
    return int(prompt_key(pair)[:8], 16) / 0xFFFFFFFF < share
