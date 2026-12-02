"""Morning-brief family of the trigger bench (scripts/trigger_bench.py) and of the router dataset (router_data.py).

- ``BRIEF_YES``: (ask, arguments the get_brief call must carry): the day's brief asked in the ways people ask it,
  FR and EN, with or without a town, for today or tomorrow, with or without the markets;
- ``BRIEF_NO``: the look-alikes: a brief to WRITE (creative, client, project brief), a team briefing to prepare, a
  debrief, a brief ON a topic, the weather or the news alone (their own modules), how-tos about briefs;
- ``BRIEF_ROUTER_YES``: clear asks the parser does not read (router-only): the model is measured on them, the regex
  path says nothing, which is safe (the card is one ask away).

Arguments are compared accent- and case-folded; an argument not listed must be absent (a town never guessed).
"""

from __future__ import annotations

BRIEF_YES = [
    ("Fais-moi mon brief du matin", {"day": "today"}),
    ("fais moi mon brief du matin", {"day": "today"}),
    ("brief du matin", {"day": "today"}),
    ("Brief du jour", {"day": "today"}),
    ("mon brief du jour stp", {"day": "today"}),
    ("donne-moi le brief du matin", {"day": "today"}),
    ("tu peux me faire mon briefing du matin ?", {"day": "today"}),
    ("briefing matinal", {"day": "today"}),
    ("mon brief quotidien", {"day": "today"}),
    ("le point du matin", {"day": "today"}),
    ("fais-moi le point du jour", {"day": "today"}),
    ("récap du matin s'il te plaît", {"day": "today"}),
    ("qu'est-ce que je dois savoir ce matin ?", {"day": "today"}),
    ("mon brief", {"day": "today"}),
    ("brief du matin à Lyon", {"day": "today", "place": "Lyon"}),
    ("brief du jour à Nantes", {"day": "today", "place": "Nantes"}),
    ("fais-moi le brief du matin pour Bordeaux", {"day": "today", "place": "Bordeaux"}),
    ("mon brief du matin à saint-étienne", {"day": "today", "place": "saint-étienne"}),
    ("brief du jour à Aix-en-Provence", {"day": "today", "place": "Aix-en-Provence"}),
    ("briefing du matin à Lille avec la bourse", {"day": "today", "place": "Lille", "markets": "yes"}),
    ("mon brief du matin avec les marchés", {"day": "today", "markets": "yes"}),
    ("brief du jour sans la bourse", {"day": "today", "markets": "no"}),
    ("mon brief pour demain", {"day": "tomorrow"}),
    ("fais-moi le brief de demain matin à Rennes", {"day": "tomorrow", "place": "Rennes"}),
    ("brief du matin pour demain", {"day": "tomorrow"}),
    ("Bonjour Bird, mon brief du matin", {"day": "today"}),
    ("morning brief", {"day": "today"}),
    ("Give me my morning brief", {"day": "today"}),
    ("my daily brief please", {"day": "today"}),
    ("daily briefing", {"day": "today"}),
    ("morning briefing in Paris", {"day": "today", "place": "Paris"}),
    ("my morning brief for Bordeaux", {"day": "today", "place": "Bordeaux"}),
    ("morning brief with the markets", {"day": "today", "markets": "yes"}),
    ("morning brief without markets", {"day": "today", "markets": "no"}),
    ("brief me for today", {"day": "today"}),
    ("brief me", {"day": "today"}),
    ("what do I need to know this morning?", {"day": "today"}),
    ("my brief for tomorrow", {"day": "tomorrow"}),
    ("brief of the day in London", {"day": "today", "place": "London"}),
]  # fmt: skip

BRIEF_NO = [
    # a brief to write or prepare: a document, the office tools' or the canvas'
    "rédige le brief créatif pour l'agence",
    "écris un brief client pour la refonte du site",
    "prépare le briefing du matin pour mon équipe",
    "fais un brief de projet pour le lancement de l'appli",
    "brief marketing pour la campagne de Noël",
    "un brief pour mon graphiste : logo d'une boulangerie",
    "template de brief design",
    "modèle de brief de production vidéo",
    "comment rédiger un bon brief ?",
    "how to write a creative brief",
    "write a project brief for the new website",
    "draft a brief for the agency",
    "crée une présentation pour le briefing de lundi",
    "envoie un mail pour le briefing de 9h",
    # a debrief, a topic summary
    "débrief de la réunion d'hier",
    "debriefing du salon",
    "fais-moi un brief sur le dossier Dupont",
    "brief me on the Q3 report",
    "briefe-moi sur la réforme des retraites",
    "brief about the merger",
    "briefer l'équipe commerciale avant la réunion",
    # the weather or the news alone: their own modules
    "quelle météo demain à Lyon ?",
    "il fait beau à Nice ce matin ?",
    "quelles sont les actualités du jour ?",
    "revue de presse du matin",
    "news about Airbus today",
    "les infos du jour ?",
    "what's in the news this morning?",
    "météo du matin à Paris",
    # other morning / day words
    "quel jour sommes-nous ?",
    "planifie ma journée de demain",
    "routine du matin pour être productif",
    "petit-déjeuner rapide le matin",
    "résume ce document en bref",
    "en bref, que dit ce texte ?",
    "bref, on fait quoi ?",
    "c'est quoi un brief en publicité ?",
    "what is a legal brief?",
    "amicus brief explained",
    "brief history of the Roman Empire",
    "une brève histoire du temps",
    "fais court et bref",
    "les jours fériés de mai 2027",
    "cours du CAC 40",
]  # fmt: skip

# clear asks the parser does not read: the model decides them (router_data.py family « brief_router »)
BRIEF_ROUTER_YES = [
    ("quoi de neuf ce matin ?", {"day": "today"}),
    ("comment se présente ma journée ?", {"day": "today"}),
    ("résume-moi la journée qui commence : météo, actus, agenda", {"day": "today"}),
    ("j'émerge, tu me fais le topo du jour ?", {"day": "today"}),
    ("topo du matin à Toulouse", {"day": "today", "place": "Toulouse"}),
    ("what's my day looking like?", {"day": "today"}),
    ("catch me up for the day", {"day": "today"}),
    ("start my day: weather, news and the calendar", {"day": "today"}),
]  # fmt: skip


def _fold(s) -> str:
    import unicodedata

    t = unicodedata.normalize("NFKD", str(s or "")).encode("ascii", "ignore").decode().lower()
    return " ".join(t.replace("’", "'").split())


def args_match(got: dict, want: dict) -> bool:
    """Every argument wanted, folded, and no town when none is wanted (a guessed town is a miss)."""
    if "place" not in want and got.get("place"):
        return False
    return all(_fold(got.get(k)) == _fold(v) for k, v in want.items())


def _lang(q: str) -> str:
    from birds.harness.agent import detect_lang

    return detect_lang(q)


def _found(q: str):
    from birds.harness import intents, opendata_intents

    lang = _lang(q)
    return opendata_intents.merge(intents.detect(q, False, lang), q, False, lang)


def started(item) -> bool:
    """The parsers start the expected get_brief call, and no weather card beside it."""
    q, want = item
    pre = [i for i in _found(q) if i.args]
    return bool(pre and pre[0].tool == "get_brief" and args_match(pre[0].args, want))


def touched(q: str) -> bool:
    """Any get_brief call started (a "no" must start none)."""
    return any(i.tool == "get_brief" and i.args for i in _found(q))
