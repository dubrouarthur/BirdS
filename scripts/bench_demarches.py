"""« Vos droits et démarches » family of the trigger bench (scripts/trigger_bench.py) and of the router dataset
(router_data.py): the evaluation cases of ``find_demarche``, worded apart from the training templates
(scripts/build_tools_mix.py « demarches »).

- ``DEMARCHE_YES``: (ask, words the query must keep): a procedure or a right in France, FR and EN, short and long,
  with the person's situation or not (leaves, identity papers, civil status, benefits, work, housing, taxes,
  elections, a car, a business of one's own);
- ``DEMARCHE_NO``: the look-alikes: writing about a procedure (an article, a letter, a lesson, slides), code (an
  RSA key, a contact form), an opinion or a debate on a reform, figures (« taux de chômage »: the statistics card),
  history, another country's rules, a map (« carte de France »), a « déclaration » or an « acte » that is no
  procedure, a chat about one's leave, a holiday calendar (work_calendar's);
- ``DEMARCHE_ROUTER_YES``: clear asks the parser does not read (router-only).

The query is compared on its content words: the model may shorten the need (« congé paternité »), never change it.
"""

from __future__ import annotations

DEMARCHE_YES = [
    ("congé paternité salarié", ["patern"]),
    ("combien de jours de congé paternité pour un salarié ?", ["patern"]),
    ("comment refaire ma carte d'identité ?", ["carte", "identit"]),
    ("j'ai perdu ma carte grise, que faire ?", ["carte grise"]),
    ("comment déclarer un accident du travail ?", ["accident"]),
    ("comment obtenir un extrait de casier judiciaire ?", ["casier"]),
    ("je suis né à l'étranger, comment demander un extrait de casier judiciaire ?", ["casier"]),
    ("quelles démarches pour se pacser ?", ["pacs"]),
    ("comment s'inscrire sur les listes électorales ?", ["electoral"]),
    ("faire une procuration pour voter", ["procuration"]),
    ("ai-je droit à l'APL en tant qu'étudiant ?", ["apl"]),
    ("comment demander le RSA ?", ["rsa"]),
    ("démission en CDD : quel préavis ?", ["demission"]),
    ("quel est le délai de préavis pour une démission ?", ["preavis", "demission"]),
    ("rupture conventionnelle : comment ça se passe ?", ["rupture"]),
    ("comment s'inscrire au chômage après une rupture conventionnelle ?", ["chomage"]),
    ("arrêt maladie : combien je touche d'indemnités journalières ?", ["arret maladie"]),
    ("déclaration de naissance : quel délai ?", ["naissance"]),
    ("comment obtenir une copie d'acte de naissance ?", ["acte de naissance"]),
    ("demande de logement social : quel formulaire ?", ["logement social"]),
    ("date limite de la déclaration de revenus", ["declaration de revenus"]),
    ("congé maternité : quelle durée ?", ["maternit"]),
    ("droit de rétractation pour un crédit à la consommation ?", ["retractation"]),
    ("immatriculer une voiture d'occasion, quels papiers ?", ["occasion"]),
    ("how do I get paternity leave in France as an employee?", ["paternity"]),
    ("how do I renew my French ID card?", ["id card"]),
    ("how can I get a criminal record extract in France?", ["criminal record"]),
    ("how do I register to vote in France?", ["register to vote"]),
    ("on veut se marier à la mairie l'été prochain, par quoi on commence ?", ["marier"]),
    ("I lost my French driving licence, what should I do?", ["driving licence"]),
    # real procedures the first veto blocked (review of 2026-12-04): « le document », a neighbour country, « carte du »
    ("quel est le document à fournir pour une carte d'identité ?", ["carte", "identit"]),
    ("je suis frontalier suisse, comment toucher le chômage en France ?", ["chomage"]),
    ("comment obtenir la carte du combattant ?", ["combattant"]),
]  # fmt: skip

DEMARCHE_NO = [
    # writing about a procedure: the procedure is a subject
    "rédige un article sur le congé paternité",
    "écris un mail à mon manager pour poser mon congé paternité",
    "fais une présentation sur la rupture conventionnelle",
    "prépare un quiz sur les listes électorales",
    "write an essay on parental leave in Europe",
    "traduis en anglais : demande d'extrait de casier judiciaire",
    # code
    "génère une clé RSA 2048 en Python",
    "explain RSA encryption",
    "crée un formulaire de contact HTML",
    # opinions, debates, the news
    "que penses-tu de la réforme des retraites ?",
    "le congé paternité est-il une bonne idée pour l'égalité ?",
    "grève à la CAF de Lille aujourd'hui ?",
    # figures: the statistics card
    "taux de chômage en France depuis 2015",
    "nombre de mariages en France par an",
    # another country's rules
    "congé paternité en Belgique",
    "how long is maternity leave in the UK?",
    "how do I renew my US passport?",
    # not a procedure
    "carte de France des régions",
    "la déclaration des droits de l'homme",
    "résume l'acte II de Phèdre",
    "mon congé paternité commence lundi, on va fêter ça avec toute la famille ce week-end",
    "jours fériés de mai 2027",
    # the person's own document: read it, never a fiche
    "quel est le préavis prévu dans ce contrat ?",
    "résume les conditions de rupture du fichier joint",
    "météo à Lyon demain",
    "restaurants près de la gare de Lille",
]

# clear asks the parser leaves to the model (router-only): the need is said without the family's set phrases
DEMARCHE_ROUTER_YES = [
    ("ma femme accouche en mars, j'ai droit à combien de jours pour rester avec le bébé ?", ["accouche", "jours"]),
    ("mon patron peut-il refuser que je parte si je lui donne ma lettre de départ demain ?", ["depart"]),
    ("je viens d'avoir un bébé, je dois aller où pour le reconnaître et lui donner un nom ?", ["bebe"]),
    ("mon employeur ne m'a pas déclaré ma chute dans l'escalier du bureau, je fais comment ?", ["chute"]),
]  # fmt: skip

# asks of this family that sit in another family's "no" list: the office prompts (trigger_bench OFFICE_NO) held this
# one when no card answered it; since « Vos droits et démarches », the official fiche is the answer
OTHER_FAMILIES_YES: set[str] = {"quel est le délai de préavis pour une démission ?"}


def _fold(s: str) -> str:
    from birds.harness.demarches_index import fold

    return " ".join(fold(s).replace("'", " ").replace("-", " ").split())


def args_match(got: dict, want) -> bool:
    """Every expected word in the query (folded); a list of words or a {"query": …} dict."""
    words = want if isinstance(want, list) else [w for w in _fold(str(want.get("query", ""))).split() if len(w) > 3][:2]
    q = _fold(str(got.get("query", "")) + " " + str(got.get("situation", "")))
    return all(_fold(w) in q for w in words)


def _lang(q: str) -> str:
    from birds.harness.agent import detect_lang

    return "en" if detect_lang(q) == "en" else "fr"


def _found(q: str):
    """What the harness starts for these words (the agent's parsers, then the open-data merge, as Agent.run)."""
    from birds.harness import intents, opendata_intents

    lang = _lang(q)
    return opendata_intents.merge(intents.detect(q, False, lang), q, False, lang)


def started(item) -> bool:
    """The parser starts the expected find_demarche call, and no other card before it."""
    q, want = item
    pre = [i for i in _found(q) if i.args]
    return bool(pre and pre[0].tool == "find_demarche" and args_match(pre[0].args, want))


def touched(q: str) -> bool:
    """Any find_demarche call started (a "no" must start none)."""
    return any(i.tool == "find_demarche" and i.args for i in _found(q))
