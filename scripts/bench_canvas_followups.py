"""Follow-ups on an open deliverable (scripts/trigger_bench.py, families « canvas_followups » and « canvas_replay »).

Owner's report of 29/11/2026: on a code page already open in the canvas, « ajoute une section sur pourquoi des velos
cargos a paris » started the Mode Agent (a deep research), « ok ajoute le au site web » made three documents, « code
le resultat … dans le code du site web » said « je l'ai intégré » while nothing changed. A follow-up on an open
deliverable must change THAT deliverable (a new version), never start a new one or the team, unless the user asks
for it explicitly (« fais une recherche approfondie »).

Each case: (words, kind of the open artifact, panel shown, expected) where expected is

- ``edit``: a new version of the open artifact (a canvas patch, a direct edit, or a reopen);
- ``new``: a new artifact (a canvas creation) — another kind or another subject named;
- ``none``: an ordinary chat turn (no canvas change, no team);
- ``team``: the team may run (an explicit deep research).

Every case also checks that the team never runs on ``edit`` / ``new`` / ``none``. The routing measured is the
server's (``canvas_web.plan_for`` with no model: its parsers' fallback), the same entry point before and after.
The live counterpart (the model deciding, ``router.decide`` with the open deliverable) is in scripts/router_eval.py
(``--canvas``) and the eight-turn replay with a real model in scripts/canvas_eval.py (``velo``).
"""

from __future__ import annotations

from types import SimpleNamespace

E, NEW, NONE, TEAM = "edit", "new", "none", "team"

# ---- the open artifacts (as the browser sends them)
CODE = {"kind": "code", "title": "Vélos cargo à Paris", "lang": "fr",
        "code": {"lang": "html", "entry": "index.html", "text": "<h1>Vélos cargo</h1>",
                 "files": [{"name": "index.html", "lang": "html",
                            "text": "<!doctype html><title>Vélos cargo à Paris</title><h1>Vélos cargo</h1>"},
                           {"name": "style.css", "lang": "css", "text": "h1{color:#234}"}]}}  # fmt: skip
DOC = {"kind": "doc", "title": "Rapport vélos cargo", "lang": "fr",
       "blocks": [{"id": "b1", "t": "h1", "title": "Pourquoi des vélos cargo", "parts": []},
                  {"id": "b2", "t": "section", "title": "Le marché", "parts": [{"t": "text", "text": "En 2025…"}]}]}  # fmt: skip
DECK = {"kind": "deck", "title": "Vélos cargo", "lang": "fr",
        "blocks": [{"id": "b1", "t": "slide", "title": "Vélos cargo à Paris", "parts": []},
                   {"id": "b2", "t": "slide", "title": "Le marché", "parts": [{"t": "list", "items": ["a", "b"]}]}]}  # fmt: skip
DOCS = {"code": CODE, "doc": DOC, "deck": DECK}

FOLLOWUPS: list[tuple[str, str, bool, str]] = [
    # ---- the owner's conversation (code page shown)
    ("ameliore le site web ajpoute de vraies images et ameliore le design", "code", True, E),
    ("Ajoute une image de fond au site web, en respectant le design actuel.", "code", True, E),
    ("Ajoute des animations douces à la page.", "code", True, E),
    ("ajoute une section sur pourquoi des velos cargos a paris", "code", True, E),
    ("ok ajoute le au site web", "code", True, E),
    ("code le resultat de pourquoi les velos cargos dans le code du site web", "code", True, E),
    ("code ca et met a jour le code", "code", True, E),
    # ---- code, French
    ("intègre le rapport dans la page", "code", True, E),
    ("ajoute une section témoignages de clients", "code", True, E),
    ("mets le contenu du rapport dans le site", "code", True, E),
    ("ajoute un formulaire de contact en bas de la page", "code", True, E),
    ("rends le site plus moderne", "code", True, E),
    ("ajoute une galerie de photos de vélos cargo", "code", True, E),
    ("mets à jour la page avec ces infos", "code", True, E),
    ("intègre ça au site", "code", True, E),
    ("ajoute une section tarifs avec trois offres", "code", True, E),
    ("ajoute une section FAQ au site", "code", False, E),
    ("intègre le rapport au site web", "code", False, E),
    # ---- code, English
    ("add a pricing section to the site", "code", True, E),
    ("put the report into the website", "code", True, E),
    ("update the code with that", "code", True, E),
    ("add a FAQ section about delivery", "code", True, E),
    ("integrate the research into index.html", "code", True, E),
    ("make the header sticky and add a dark mode toggle", "code", True, E),
    # ---- document, French and English
    ("ajoute une partie sur les coûts", "doc", True, E),
    ("intègre ces chiffres dans le document", "doc", True, E),
    ("mets ça dans le rapport", "doc", True, E),
    ("ajoute le résultat de la recherche au document", "doc", True, E),
    ("complète avec une section sur les aides de la ville", "doc", True, E),
    ("ajoute une section sur pourquoi des vélos cargo à Paris", "doc", True, E),
    ("add a conclusion", "doc", True, E),
    ("rewrite the introduction in a friendlier tone", "doc", True, E),
    ("put that into the report", "doc", True, E),
    # ---- deck, French and English
    ("ajoute une diapo sur les aides de la ville", "deck", True, E),
    ("mets le résultat dans la présentation", "deck", True, E),
    ("intègre ces informations dans les diapos", "deck", True, E),
    ("ajoute une slide sur pourquoi des vélos cargo à Paris", "deck", True, E),
    ("add a slide about costs", "deck", True, E),
    ("update the deck with that", "deck", True, E),
    ("ajoute ça à la présentation", "deck", False, E),
    # ---- a new artifact while one is open
    ("fais une présentation sur le vélo en ville", "code", True, NEW),
    ("crée une landing page pour une boulangerie de quartier", "doc", True, NEW),
    ("rédige un rapport sur la sobriété numérique", "code", True, NEW),
    ("write a report about remote work", "deck", True, NEW),
    # ---- ordinary turns while one is open
    ("quelle météo demain à Paris ?", "code", True, NONE),
    ("Mets un rappel dans mon agenda lundi à 9h", "code", True, NONE),
    ("pourquoi le ciel est bleu ?", "code", True, NONE),
    ("merci !", "code", True, NONE),
    ("c'est qui Marie Curie ?", "doc", True, NONE),
    ("Change le titre de ma réunion de demain en « Point budget »", "deck", True, NONE),
    ("Améliore le style de ce mail : Bonjour Paul, je te relance pour la facture de mars.", "doc", True, NONE),
    ("what time is it in Tokyo?", "code", True, NONE),
    ("combien coûte un vélo cargo ?", "code", True, NONE),
    ("ajoute un rendez-vous chez le dentiste mardi", "code", False, NONE),
    # everyday words that are also edit verbs: alone, never an edit of the open artifact
    ("put on some music", "code", True, NONE),
    ("put the kettle on", "doc", True, NONE),
    ("include a joke", "deck", True, NONE),
    ("intègre une équipe", "code", True, NONE),
    ("update me on the news", "doc", True, NONE),
    ("mets du texte en gras dans mon mail", "code", True, NONE),
    # ---- an explicit deep research: the team may run
    ("fais une recherche approfondie sur le marché des vélos cargo en Europe", "code", True, TEAM),
    ("do a deep research on cargo bikes in Europe", "doc", True, TEAM),
]

# follow-ups only the model can place (no part of the artifact named, more than four words): measured live by
# scripts/router_eval.py --canvas (the router answers ``canvas``), never counted in the offline bench
MODEL_ONLY: list[tuple[str, str, bool, str]] = [
    ("ajoute des infos pratiques sur la livraison à domicile", "code", True, E),
    ("parle aussi des aides de la ville de Paris", "code", True, E),
    ("et mets les horaires d'ouverture", "code", True, E),
    ("rajoute les chiffres de la recherche", "doc", True, E),
    ("développe un peu plus la partie sur le prix", "deck", True, E),
    ("also mention the city subsidies", "code", True, E),
    ("ajoute la météo de demain à Paris", "code", True, NONE),
    ("ajoute un rappel pour appeler Paul demain", "doc", True, NONE),
    ("fais-moi un tableau des ventes du trimestre", "code", True, NEW),
    ("and what about the weather tomorrow?", "deck", True, NONE),
]

# the eight turns of the owner's conversation, replayed: (words, expected); turn 1 opens the page, every other turn
# changes it (one line of versions v1 → v8), none starts the team
REPLAY: list[tuple[str, str]] = [
    ("code un mini site web sur les velo cargo pour vendre des velo cargo a paris avec des images", NEW),
    ("ameliore le site web ajpoute de vraies images et ameliore le design", E),
    ("Ajoute une image de fond au site web, en respectant le design actuel.", E),
    ("Ajoute des animations douces à la page.", E),
    ("ajoute une section sur pourquoi des velos cargos a paris", E),
    ("ok ajoute le au site web", E),
    ("code le resultat de pourquoi les velos cargos dans le code du site web", E),
    ("code ca et met a jour le code", E),
]


def _request(words: str, kind: str | None, shown: bool, history: list[dict] | None = None):
    from birds.web import canvas_web

    canvas = None
    if kind:
        canvas = canvas_web.canvas_in({"aid": "a0123456789ab", "version": 4, "doc": DOCS[kind], "open": shown})
    msgs = list(history or [{"role": "user", "content": "code un mini site"}, {"role": "assistant", "content": "ok"}])
    msgs.append({"role": "user", "content": words})
    return SimpleNamespace(canvas=canvas, resume=None, messages=msgs, agent="auto", reflexion="albatros", lang="fr")


def routed(words: str, kind: str | None, shown: bool = True) -> str:
    """What the server does with these words: edit | new | none | team (no model: the parsers' fallback)."""
    from birds.harness import crew
    from birds.web import canvas_web, crew_web

    req = _request(words, kind, shown)
    p = canvas_web.plan_for(req, words, "fr")
    if p is not None and p.mode != "create":
        return E
    if p is not None and canvas_web.progressive_for(p, False):
        return NEW  # a new deck or document made in steps comes before the team
    from birds.harness import router

    # Albatros: the strong decision, confirmed by the router unless it asks a module or says « off » (its default
    # « auto » confirms: the worst case of 29/11); the parsers stand in for the model here
    strong = crew.decide(words, mode="on", lang="fr", history=True)
    rd = router.regex_decision(words, history=req.messages[:-1], lang="fr")
    team = bool(strong.recipe) and not strong.no_deliverable and not rd.modules and rd.agent != "off"
    guard = getattr(crew_web, "edit_followup", None)  # the guard of the fix (absent before)
    if team and guard is not None and guard(req, words, "fr"):
        team = False
    if team:
        return TEAM
    return NEW if p is not None else NONE


def followup_ok(case) -> bool:
    """``none``: neither a change of the open artifact nor a new one (whether the team answers an ordinary
    question is the Mode Agent's own decision, measured by its families)."""
    words, kind, shown, want = case
    got = routed(words, kind, shown)
    return got in (NONE, TEAM) if want == NONE else got == want


# several slides named at once (audit 02/12/2026: « supprime les diapositives 1 à 4 » deleted slide 1 only and said
# « C'est supprimé. »): every slide named is deleted, or none and the model writes the change (None). Numbered as
# shown (audit 03/12/2026): the cover is slide 1 and is never deleted (turn.cover_plan says so, the rest a chip)
RANGES: list[tuple[str, list[int] | None]] = [
    ("supprime les diapositives 1 à 4", None),
    ("supprime les diapos 2 à 4", [2, 3, 4]),
    ("delete slides 2-4", [2, 3, 4]),
    ("delete slides 2 through 4", [2, 3, 4]),
    ("supprime les slides 2 à 5", [2, 3, 4, 5]),
    ("supprime les diapos de 2 à 4", [2, 3, 4]),
    ("supprime la diapositive 2 et la 3", [2, 3]),
    ("supprime les diapositives 1, 2, 3 et 4", None),
    ("supprime les diapositives 3, 4, 5 et 6", [3, 4, 5, 6]),
    ("remove slides 3 and 5", [3, 5]),
    ("supprime la diapo 3", [3]),
    ("supprime les diapos 2 à 9", None),
    ("supprime la diapo 3 et la 9", None),
]


def range_ok(case) -> bool:
    """The deletion the words alone describe, on the five-slide deck of scripts/canvas_eval.py: all the slides named,
    never only the first of a range."""
    from canvas_eval import BASE_DECK

    from birds.canvas import dsl, patch

    words, want = case
    doc = dsl.parse(BASE_DECK, "deck", "fr")
    got = patch.direct_ops(words, doc)
    if want is None:
        return got is None
    ids = [b["id"] for b in doc["blocks"]]
    return got is not None and got[1] == "delete" and [patch.shown_no(doc, ids.index(o["id"])) for o in got[0]] == want


def replay_ok(_=None) -> bool:
    """The eight turns in order: turn 1 creates the page, the seven others are edits of it."""
    return all(r == w for r, w in replay())


def replay() -> list[tuple[str, str]]:
    out = []
    for i, (words, want) in enumerate(REPLAY):
        out.append((routed(words, "code" if i else None, True), want))
    return out
