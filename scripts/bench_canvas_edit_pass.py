"""Edits of an open deck or document (scripts/trigger_bench.py, families « canvas_target », « canvas_moves »,
« canvas_restore » and « canvas_layout_words »), review of 02/12/2026.

- ``canvas_target``: « Demander à Bird » (✦) on one block. A structural ask about that block (« supprime cette
  diapo », « déplace-la à la fin », « passe au thème Nuit », « ajoute une image ») is applied as an operation; a
  rewrite (« raccourcis », « en 3 blocs ») stays the model's, aimed at that block. Measured on ``turn.plan``.
- ``canvas_moves``: the phrasings of a move or a swap (« déplace la 3 après la 5 », « inverse la 2 et la 3 », « en
  position 5 ») resolved to the right operation, never a rewrite of the block named.
- ``canvas_restore``: a typed undo or restore (« annule », « reviens à la v2 ») names a version the browser holds;
  never on other words (« annule la réunion », « reviens à la ligne »).
- ``canvas_layout_words``: layout vocabulary (« en trois blocs visuels ») is never a picture ask (known false
  trigger: the chip « Mets le contexte en 3 blocs » added pictures to three other slides).

The words are hints the harness applies without a model call; everything else goes to the model (patch turn).
"""

from __future__ import annotations

DECK = {"kind": "deck", "title": "Le vélo en ville", "lang": "fr", "theme": "corporate", "blocks": [
    {"id": "b1", "title": "Sommaire", "parts": [{"t": "list", "items": ["Contexte", "Chiffres clés", "Méthode"]}]},
    {"id": "b2", "title": "Contexte", "parts": [{"t": "list", "items": ["Pourquoi", "Observé", "À décider"]},
                                                 {"t": "image", "query": "vélo en ville", "alt": "vélo", "caption": ""}]},
    {"id": "b3", "title": "Chiffres clés", "parts": [{"t": "kpi", "items": [{"value": "3", "label": "Équipes"}]}]},
    {"id": "b4", "title": "Aujourd'hui et demain", "parts": [{"t": "list", "items": ["a", "b"]}]},
    {"id": "b5", "title": "Méthode", "parts": [{"t": "list", "items": ["Cadrer", "Tester"]}]},
    {"id": "b6", "title": "Ce qu'on attend", "parts": [{"t": "text", "text": "Mesurer."}]},
    {"id": "b7", "title": "Prochaines étapes", "parts": [{"t": "list", "items": ["Choisir", "Planifier"]}]},
]}  # fmt: skip
DOC = {"kind": "doc", "title": "Rapport", "lang": "fr", "blocks": [
    {"id": "b1", "title": "Introduction", "parts": [{"t": "text", "text": "Le vélo."}]},
    {"id": "b2", "title": "Constats", "parts": [{"t": "list", "items": ["a", "b", "c"]}]},
    {"id": "b3", "title": "Recommandations", "parts": [{"t": "text", "text": "Agir."}]},
]}  # fmt: skip

M = "model"  # a patch turn aimed at the block (the model rewrites it)
TARGET: list[tuple[str, str, str, str, str]] = [
    # (words, kind, target, lang, expected: an operation, or « model »)
    ("Supprime cette diapo", "deck", "b4", "fr", "delete"),
    ("Supprime cette diapositive", "deck", "b2", "fr", "delete"),
    ("Enlève cette slide", "deck", "b6", "fr", "delete"),
    ("Delete this slide", "deck", "b2", "en", "delete"),
    ("Remove this slide", "deck", "b5", "en", "delete"),
    ("Supprime cette section", "doc", "b2", "fr", "delete"),
    ("Delete this section", "doc", "b2", "en", "delete"),
    ("Déplace cette diapo à la fin", "deck", "b4", "fr", "move"),
    ("Mets-la au début", "deck", "b5", "fr", "move"),
    ("Move this slide to the end", "deck", "b3", "en", "move"),
    ("Move it to the start", "deck", "b3", "en", "move"),
    ("Duplique cette diapo", "deck", "b2", "fr", "duplicate"),
    ("Duplicate this slide", "deck", "b2", "en", "duplicate"),
    ("Passe au thème Nuit", "deck", "b3", "fr", "theme"),
    ("Mets un thème plus sombre", "deck", "b2", "fr", "theme"),
    ("Switch to the Forest theme", "deck", "b2", "en", "theme"),
    ("Ajoute une image", "deck", "b3", "fr", "image"),
    ("Add a picture", "deck", "b5", "en", "image"),
    ("Enlève l'image", "deck", "b2", "fr", "unimage"),
    ("Remove the picture", "deck", "b2", "en", "unimage"),
    ("Mets-la en deux colonnes", "deck", "b4", "fr", "layout"),
    ("Put it in two columns", "deck", "b5", "en", "layout"),
    ("Renomme-la en Enjeux", "deck", "b2", "fr", "retitle"),
    # rewrites: the model's, on that block
    ("Mets cette diapo en 3 blocs", "deck", "b2", "fr", M),
    ("Structure in 3 blocks", "deck", "b2", "en", M),
    ("Raccourcis", "deck", "b2", "fr", M),
    ("Réécris", "deck", "b6", "fr", M),
    ("Reformule ce texte", "deck", "b2", "fr", M),
    ("Shorten this", "deck", "b2", "en", M),
    ("Mets le titre en gras", "deck", "b2", "fr", M),
    ("Rends-la plus percutante", "deck", "b6", "fr", M),
    ("Ajoute un exemple chiffré", "deck", "b2", "fr", M),
    ("Supprime le dernier point", "deck", "b2", "fr", M),
    ("Raccourcis cette section", "doc", "b2", "fr", M),
    ("Make it friendlier", "doc", "b2", "en", M),
]

MOVES: list[tuple[str, list[dict]]] = [
    # numbered as shown (patch.first_no): the cover is slide 1, so « la diapo 3 » is the second block (b2)
    ("déplace la 3 après la 5", [{"op": "move", "id": "b2", "after": "b4"}]),
    ("déplace la diapo 3 après la 5", [{"op": "move", "id": "b2", "after": "b4"}]),
    ("déplace la diapo 3 après la diapo 5", [{"op": "move", "id": "b2", "after": "b4"}]),
    ("mets la diapo 3 après la diapo 5", [{"op": "move", "id": "b2", "after": "b4"}]),
    ("déplace la diapo 3 en position 5", [{"op": "move", "id": "b2", "after": "b4"}]),
    ("mets la diapo 6 en position 2", [{"op": "move", "id": "b5", "after": "start"}]),
    ("déplace la diapo 5 avant la 2", [{"op": "move", "id": "b4", "after": "start"}]),
    ("déplace la diapo 6 avant la 3", [{"op": "move", "id": "b5", "after": "b1"}]),
    ("inverse la 2 et la 3", [{"op": "swap", "id": "b1", "other": "b2"}]),
    ("inverse les diapos 2 et 3", [{"op": "swap", "id": "b1", "other": "b2"}]),
    ("échange la diapo 4 et la 6", [{"op": "swap", "id": "b3", "other": "b5"}]),
    ("mets la diapo 5 au début", [{"op": "move", "id": "b4", "after": "start"}]),
    ("move slide 3 after 5", [{"op": "move", "id": "b2", "after": "b4"}]),
    ("move slide 2 to position 1", [{"op": "move", "id": "b1", "after": "start"}]),  # the cover stays first
    ("move slide 5 to the start", [{"op": "move", "id": "b4", "after": "start"}]),
    ("swap slides 2 and 3", [{"op": "swap", "id": "b1", "other": "b2"}]),
]

VERSIONS = [(1, "Création"), (2, "Thème Nuit"), (3, "Diapositive 4 supprimée")]
RESTORE_YES: list[tuple[str, int]] = [
    ("annule", 2), ("Annule ça", 2), ("annule la dernière modification", 2), ("annule le dernier changement", 2),
    ("reviens à la version précédente", 2), ("reviens à la version d'avant", 2), ("reviens à la v1", 1),
    ("reviens à la version 1", 1), ("revenir à la v2", 2), ("restaure la version 1", 1),
    ("restaure la version précédente", 2), ("reviens à la version d'origine", 1), ("undo", 2), ("Undo that", 2),
    ("undo the last change", 2), ("revert", 2), ("go back to the previous version", 2), ("go back to version 1", 1),
    ("go back to v2", 2), ("restore version 1", 1), ("restore the previous version", 2),
    ("switch back to the original version", 1),
]  # fmt: skip
RESTORE_NO: list[str] = [
    "annule la réunion de demain", "reviens à la ligne", "reviens à la diapo 3", "undo the merge in git please",
    "comment annuler un abonnement ?", "go back to the previous slide", "restaure le titre d'origine",
    "reviens à la version 7", "annule et remplace le titre", "reviens sur la conclusion", "revert to French",
    "reviens à la v3",  # the version shown
]  # fmt: skip

LAYOUT_WORDS_NO: list[str] = [
    "Mets la diapositive Contexte en trois blocs visuels.", "Put the Context slide in three visual blocks.",
    "Mets le contexte en 3 blocs visuels", "Structure la diapo 2 en blocs visuels", "Mets la slide 4 en cartes visuelles",
    "Put slide 4 in visual cards", "Présente la diapo 5 en colonnes visuelles",
]  # fmt: skip


def _canvas(doc: dict, target: str | None = None, versions=None, version: int = 1) -> dict:
    out = {"aid": "a" + "1" * 12, "version": version, "doc": doc, "open": True, "target": target}
    if versions is not None:
        out["versions"] = versions
    return out


def target_ok(case) -> bool:
    from birds.canvas import turn

    words, kind, target, lang, want = case
    try:
        p = turn.plan(words, _canvas(DOC if kind == "doc" else DECK, target), lang)
    except Exception:  # noqa: BLE001 - a crash is a miss
        return False
    if p is None:
        return False
    if want == M:
        return p.mode == "patch" and p.target == target
    return p.mode == "direct" and bool(p.ops) and p.ops[0].get("op") == want and (
        want == "theme" or p.ops[0].get("id") == target)  # fmt: skip


def move_ok(case) -> bool:
    from birds.canvas import patch

    words, ops = case
    try:
        found = patch.direct_ops(words, DECK)
    except Exception:  # noqa: BLE001
        return False
    return bool(found) and found[0] == ops and patch.named_target(words, DECK) is None


def restore_ok(case) -> bool:
    from birds.canvas import intents

    words, n = case
    fn = getattr(intents, "restore_ask", None)
    return fn is not None and fn(words, VERSIONS, 3) == n


def restore_touched(words: str) -> bool:
    from birds.canvas import intents

    fn = getattr(intents, "restore_ask", None)
    return fn is not None and fn(words, VERSIONS, 3) is not None


def layout_touched(words: str) -> bool:
    """A picture operation from layout words (the false trigger)."""
    from birds.canvas import patch

    found = patch.direct_ops(words, DECK)
    return bool(found) and found[1] in ("image", "illustrate")
