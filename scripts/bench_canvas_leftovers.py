"""Edits of an open deck, leftovers of the 03/12/2026 review (scripts/trigger_bench.py families « canvas_move_objects »,
« canvas_picture_treat », « canvas_picture_copy », « canvas_picture_query », « canvas_noop_moves »).

- ``MOVE_NO``: everyday messages shaped like a move (« déplace le rendez-vous de la 2 à la 4 », "Move the meeting from
  the 3 to the 5") typed while a deck is shown: another object is named, the slides never move.
- ``MOVE_YES``: real moves and swaps of the slides, by number (FR/EN): the right operation, as before.
- ``TREAT``: a treatment of a picture (« en noir et blanc », sépia, flou): never the accent colour or the theme, never
  a new search; the canvas has no picture filter, so the model answers (patch turn, a hint says what is possible).
- ``COPY``: « remplace l'image de la diapo 1 par celle de la diapo 3 »: that picture copied, never a search for the
  words « celle de la diapo 3 ».
- ``QUERY``: the subject of a picture searched without its article ("a tram" -> "tram").
- ``NOOP``: a move that changes nothing (« déplace la 2 en position 1 »: slide 1 is the cover, slide 2 already
  follows it): said, with next steps, never « C'est déplacé. ».

Each case goes through ``turn.plan`` (the rules path the demo and the fallback use, no model) on a deck shown in the
panel (a cover with a picture and six slides: seven shown; slides 2 and 3 have a picture).

Run: ``.venv/bin/python scripts/bench_canvas_leftovers.py [--json out.json]``.
"""

from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

DECK = {"kind": "deck", "title": "Le vélo en ville", "subtitle": "Point d'étape", "lang": "fr", "theme": "corporate",
        "cover": {"query": "vélo ville", "media": "w1"},
        "media": {"w1": {"kind": "photo", "alt": "vélo"}, "w2": {"kind": "photo", "alt": "vélo"},
                  "w3": {"kind": "photo", "alt": "piste cyclable"}},
        "blocks": [
            {"id": "b1", "title": "Contexte", "parts": [{"t": "list", "items": ["Pourquoi", "Observé"]},
                                                         {"t": "image", "query": "vélo", "alt": "vélo", "caption": "",
                                                          "media": "w2"}]},
            {"id": "b2", "title": "Enjeux", "parts": [{"t": "list", "items": ["Coût", "Sécurité"]},
                                                       {"t": "image", "query": "piste cyclable",
                                                        "alt": "piste cyclable", "caption": "Lyon", "media": "w3"}]},
            {"id": "b3", "title": "Chiffres clés", "parts": [{"t": "kpi", "items": [{"value": "3",
                                                                                      "label": "Équipes"}]}]},
            {"id": "b4", "title": "Méthode", "parts": [{"t": "list", "items": ["Cadrer", "Tester"]}]},
            {"id": "b5", "title": "Calendrier", "parts": [{"t": "list", "items": ["Mars", "Juin"]}]},
            {"id": "b6", "title": "Prochaines étapes", "parts": [{"t": "list", "items": ["Choisir", "Voter"]}]},
        ]}  # fmt: skip

MOVE_NO: list[tuple[str, str]] = [
    ("déplacer le rendez-vous de la 2 à la 4", "fr"),
    ("Déplace le rendez-vous de la 2 à la 4", "fr"),
    ("Déplace la réunion du 3 au 5", "fr"),
    ("Déplace ma réunion de la 3 à la 5", "fr"),
    ("Décale le rendez-vous de la 2 à la 4", "fr"),
    ("Inverse les lignes 2 et 3", "fr"),
    ("Déplace la tâche 3 après la 5", "fr"),
    ("Échange la tâche 2 et la 4", "fr"),
    ("Déplace le cours de la 2 à la 3", "fr"),
    ("Déplace le rdv de la 4 à la 6", "fr"),
    ("Déplace le dîner de la 5 à la 7", "fr"),
    ("Déplace l'entretien de la 3 à la 4", "fr"),
    ("Déplace la livraison de la 2 à la 4", "fr"),
    ("Déplace ligne 3 après ligne 5", "fr"),
    ("Inverse la ligne 2 et la ligne 4", "fr"),
    ("Mets la réunion de la 3 à la 5", "fr"),
    ("Move the meeting from the 3 to the 5", "en"),
    ("Move my appointment from the 2 to the 4", "en"),
    ("Swap the rows 2 and 3", "en"),
    ("Swap lines 2 and 3", "en"),
    ("Move the task 3 after the 5", "en"),
    ("Move the call from the 3 to the 5", "en"),
    ("Move the dinner from the 5 to the 7", "en"),
    ("Move the deadline from the 3 to the 5", "en"),
    ("Swap the meeting of the 2 and the 4", "en"),
    ("Move the 3 pm meeting to the 5", "en"),
    # a count, not slide 2 (contre-revue des restes)
    ("Move 2 slides to the end", "en"),
    ("Déplace 2 diapos à la fin", "fr"),
]  # fmt: skip

MOVE_YES: list[tuple[str, str, dict]] = [
    ("Déplace la 3 après la 5", "fr", {"op": "move", "id": "b2", "after": "b4"}),
    ("Inverse la 3 et la 4", "fr", {"op": "swap", "id": "b2", "other": "b3"}),
    ("Déplace la diapo 4 à la fin", "fr", {"op": "move", "id": "b3", "after": "end"}),
    ("Déplace la diapo 6 au début", "fr", {"op": "move", "id": "b5", "after": "start"}),
    ("Déplace la 7 en 2", "fr", {"op": "move", "id": "b6", "after": "start"}),
    ("Inverse les diapos 2 et 5", "fr", {"op": "swap", "id": "b1", "other": "b4"}),
    ("Échange la 4 et la 6", "fr", {"op": "swap", "id": "b3", "other": "b5"}),
    ("Permute les diapos 3 et 4", "fr", {"op": "swap", "id": "b2", "other": "b3"}),
    ("Déplace la diapositive 5 avant la 3", "fr", {"op": "move", "id": "b4", "after": "b1"}),
    ("Mets la diapo 3 après la 6", "fr", {"op": "move", "id": "b2", "after": "b5"}),
    ("Déplace la dernière diapo au début", "fr", {"op": "move", "id": "b6", "after": "start"}),
    ("Déplace la 4 au début", "fr", {"op": "move", "id": "b3", "after": "start"}),
    ("Passe la diapo 6 en 3e position", "fr", {"op": "move", "id": "b5", "after": "b1"}),
    ("Inverse la 3 et la 4 de ma présentation", "fr", {"op": "swap", "id": "b2", "other": "b3"}),
    ("Déplace la diapo 3 en position 5", "fr", {"op": "move", "id": "b2", "after": "b4"}),
    ("Déplace la slide 5 après la 6", "fr", {"op": "move", "id": "b4", "after": "b5"}),
    ("Move slide 3 after slide 5", "en", {"op": "move", "id": "b2", "after": "b4"}),
    ("Swap slides 3 and 4", "en", {"op": "swap", "id": "b2", "other": "b3"}),
    ("Move slide 4 to the end", "en", {"op": "move", "id": "b3", "after": "end"}),
    ("Move slide 6 to the start", "en", {"op": "move", "id": "b5", "after": "start"}),
    ("Move slide 7 to 2", "en", {"op": "move", "id": "b6", "after": "start"}),
    ("Swap 3 and 4", "en", {"op": "swap", "id": "b2", "other": "b3"}),
    ("Move the last slide to the start", "en", {"op": "move", "id": "b6", "after": "start"}),
    ("Move slide 5 before slide 3", "en", {"op": "move", "id": "b4", "after": "b1"}),
    ("Move the 3 after the 5", "en", {"op": "move", "id": "b2", "after": "b4"}),
    ("Swap the 2 and the 4", "en", {"op": "swap", "id": "b1", "other": "b3"}),
    ("Move slide 3 to position 5", "en", {"op": "move", "id": "b2", "after": "b4"}),
]  # fmt: skip

# a treatment of a picture: never colours or the theme, never a new search (the model answers: no picture filter)
TREAT: list[tuple[str, str]] = [
    ("Change l'image de la diapo 1 en noir et blanc", "fr"),
    ("Change l'image de la diapo 2 en noir et blanc", "fr"),
    ("Mets la photo de couverture en noir et blanc", "fr"),
    ("Passe l'image de la diapo 3 en noir et blanc", "fr"),
    ("Mets la photo de la diapo 2 en sépia", "fr"),
    ("Floute l'image de la diapo 2", "fr"),
    ("Make the picture on slide 2 black and white", "en"),
    ("Make the cover photo black and white", "en"),
    ("Turn the image on slide 1 black and white", "en"),
    ("Change the picture on slide 3 to grayscale", "en"),
    ("Floute la photo de couverture", "fr"),
    ("Blur the cover photo", "en"),
]  # fmt: skip

# never a treatment: a remark, a picture said to be blurred (to replace), a new picture searched, a blurb (contre-revue
# des restes 03/12/2026: these went to « no filter »)
TREAT_NO: list[tuple[str, str]] = [
    ("La photo de la diapo 2 est floue, remplace-la", "fr"),
    ("The picture on slide 2 is blurry, replace it", "en"),
    ("Remplace la photo floue de la diapo 2", "fr"),
    ("Add a blurb under the picture on slide 2", "en"),
    ("Mets une image en noir et blanc sur la diapo 5", "fr"),
    ("Ajoute une photo en noir et blanc d'un vélo à la diapo 4", "fr"),
    ("Mets une photo floue de vélo sur la diapo 4", "fr"),
    ("J'aime les photos en noir et blanc, tu peux m'en conseiller ?", "fr"),
    ("Les photos en noir et blanc c'est plus classe non ?", "fr"),
    ("I love black and white pictures", "en"),
]  # fmt: skip

# (words, lang, where: "cover" or a block id, the media it must show, or None: nothing copied, said why)
COPY: list[tuple[str, str, str, str | None]] = [
    ("Remplace l'image de la diapo 1 par celle de la diapo 3", "fr", "cover", "w3"),
    ("Remplace l'image de la diapo 2 par celle de la diapo 3", "fr", "b1", "w3"),
    ("Remplace la photo de couverture par celle de la diapo 2", "fr", "cover", "w2"),
    ("Remplace l'image de la diapo 3 par celle de la couverture", "fr", "b2", "w1"),
    ("Mets sur la diapo 4 la même image que sur la diapo 3", "fr", "b3", "w3"),
    ("Remplace l'image de la diapo 4 par celle de la diapo 2", "fr", "b3", "w2"),
    ("Replace the picture on slide 1 with the one on slide 3", "en", "cover", "w3"),
    ("Replace the picture on slide 2 with the one from slide 3", "en", "b1", "w3"),
    ("Use the picture of slide 3 on the cover", "en", "cover", "w3"),
    ("Replace the cover picture with the one on slide 2", "en", "cover", "w2"),
    ("Mets l'image de couverture sur la diapo 4", "fr", "b3", "w1"),
    ("Remplace l'image de la diapo 2 par celle de la diapo 5", "fr", "b1", None),  # slide 5 has none: said
]  # fmt: skip

# (words, lang, the query searched)
QUERY: list[tuple[str, str, str]] = [
    ("Put a picture of a tram on the cover", "en", "tram"),
    ("Replace the cover picture with a photo of a tram", "en", "tram"),
    ("Replace the picture on slide 3 with a photo of a tram", "en", "tram"),
    ("Replace the picture on slide 3 with a picture of the Eiffel Tower", "en", "Eiffel Tower"),
    ("Add a picture of a tram to slide 4", "en", "tram"),
    ("Change the picture on slide 2 to a tram", "en", "tram"),
    ("Change the image on slide 2 to a photo of an old tram", "en", "old tram"),
    ("Replace the picture on slide 2 with a tram in Lyon", "en", "tram in Lyon"),
    ("Remplace l'image de la diapo 3 par une photo d'un tramway", "fr", "tramway"),
    ("Remplace l'image de la diapo 3 par un tramway", "fr", "tramway"),
    ("Ajoute une photo d'un tramway à la diapo 4", "fr", "tramway"),
    ("Remplace l'image de la diapo 3 par une photo de La Rochelle", "fr", "La Rochelle"),
    ("Replace the picture on slide 3 with a photo of The Hague", "en", "The Hague"),  # a name keeps its article
    ("Remplace l'image de la diapo 3 par une photo de Des Moines", "fr", "Des Moines"),
]  # fmt: skip

# (words, lang, words the answer must hold)
NOOP: list[tuple[str, str, tuple[str, ...]]] = [
    ("Déplace la 2 en position 1", "fr", ("couverture", "déjà")),
    ("Déplace la diapo 2 en position 1", "fr", ("couverture", "déjà")),
    ("Déplace la 2 au début", "fr", ("couverture", "déjà")),
    ("Mets la diapo 2 en premier", "fr", ("couverture", "déjà")),
    ("Déplace la diapo 3 en position 3", "fr", ("déjà", "3e position")),
    ("Mets la dernière diapo à la fin", "fr", ("déjà",)),
    ("Move slide 2 to position 1", "en", ("cover", "already")),
    ("Move slide 2 to the start", "en", ("cover", "already")),
    ("Move slide 7 to the end", "en", ("already",)),
]  # fmt: skip


def _canvas(doc: dict | None = None) -> dict:
    return {"aid": "a" + "1" * 12, "version": 1, "doc": copy.deepcopy(doc or DECK), "open": True}


def _plan(words: str, lang: str):
    from birds.canvas import turn

    return turn.plan(words, _canvas(), lang)


def _moved(p) -> bool:
    return bool(p and p.mode == "direct" and any(o.get("op") in ("move", "swap") for o in p.ops or []))


def move_touched(case) -> bool:
    """A move or a swap of the slides planned from an everyday message (a false trigger)."""
    words, lang = case if isinstance(case, tuple) else (case, "fr")
    try:
        return _moved(_plan(words, lang))
    except Exception:  # noqa: BLE001 - a crash is a miss
        return True


def move_ok(case) -> bool:
    words, lang, want = case
    try:
        p = _plan(words, lang)
    except Exception:  # noqa: BLE001
        return False
    return bool(p and p.mode == "direct" and p.ops and p.ops[0] == want)


def treat_ok(case) -> bool:
    words, lang = case
    try:
        p = _plan(words, lang)
    except Exception:  # noqa: BLE001
        return False
    if p is None or any(o.get("op") in ("style", "theme", "image", "cover_image") for o in p.ops or []):
        return False
    return p.mode == "patch" and bool(p.hint)


def treat_touched(case) -> bool:
    """The « no picture filter » turn planned for words that ask no treatment (a false trigger)."""
    from birds.canvas import turn

    words, lang = case
    try:
        p = _plan(words, lang)
    except Exception:  # noqa: BLE001
        return True
    return bool(p and p.hint in turn.TREAT_HINT.values())


def copy_ok(case) -> bool:
    from birds.canvas import patch

    words, lang, where, media = case
    try:
        p = _plan(words, lang)
    except Exception:  # noqa: BLE001
        return False
    if p is None:
        return False
    if media is None:  # nothing to copy: said, nothing searched
        return p.mode == "ask" and not p.ops and "5" in (p.said or "")
    if p.mode != "direct" or not p.ops:
        return False
    new = patch.apply_all(copy.deepcopy(DECK), p.ops)[0]
    if where == "cover":
        got = (new.get("cover") or {}).get("media")
    else:
        b = next(b for b in new["blocks"] if b["id"] == where)
        got = next((x.get("media") for x in b["parts"] if x.get("t") == "image"), None)
    return got == media


def query_ok(case) -> bool:
    words, lang, want = case
    try:
        p = _plan(words, lang)
    except Exception:  # noqa: BLE001
        return False
    return bool(p and p.mode == "direct" and p.ops and p.ops[0].get("query") == want)


def noop_ok(case) -> bool:
    words, lang, said = case
    try:
        p = _plan(words, lang)
    except Exception:  # noqa: BLE001
        return False
    return bool(p and p.mode == "ask" and not p.ops and all(s in (p.said or "") for s in said)
                and len(p.chips or []) >= 2)  # fmt: skip


def _got(words: str, lang: str) -> str:
    try:
        p = _plan(words, lang)
    except Exception as e:  # noqa: BLE001
        return f"crash {type(e).__name__}: {e}"
    return "no plan" if p is None else f"{p.mode} {p.ops or ''} | {p.said}"


def main(argv: list[str]) -> int:
    fams = [("move_no (no slide moved)", MOVE_NO, lambda c: not move_touched(c)),
            ("move_yes", MOVE_YES, move_ok), ("treat", TREAT, treat_ok),
            ("treat_no (no treatment)", TREAT_NO, lambda c: not treat_touched(c)), ("copy", COPY, copy_ok),
            ("query", QUERY, query_ok), ("noop", NOOP, noop_ok)]  # fmt: skip
    out, ok_all = {}, True
    for name, cases, fn in fams:
        rows = []
        for c in cases:
            ok = fn(c)
            rows.append({"words": c[0], "ok": ok, "got": _got(c[0], c[1])})
            if not ok:
                print(f"MISS  [{name}] {c[0]!r:58} -> {rows[-1]['got'][:140]}")
        n_ok = sum(r["ok"] for r in rows)
        ok_all &= n_ok == len(rows)
        out[name] = {"ok": n_ok, "n": len(rows), "rows": rows}
    for name, v in out.items():
        print(f"{name:28} {v['ok']}/{v['n']}")
    if "--json" in argv:
        Path(argv[argv.index("--json") + 1]).write_text(json.dumps(out, ensure_ascii=False, indent=1))
    return 0 if ok_all else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
