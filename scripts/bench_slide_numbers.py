"""Numbered edits of an open deck or document: the number a person says is the number they see (audit 03/12/2026).

The panel, the slide footer (« 3 / 8 »), the card's count and the exported .pptx count a deck's cover as slide 1;
a document's sections start at 1. « Supprime la diapo 3 » must remove that slide, and every sentence, label, chip
and count of the turn must say the same numbers. Before the fix, the words and the sentences numbered the blocks
without the cover: « Supprime la diapo 3 » removed the panel's slide 4 and said « Diapositive 3 … 6 diapositives »
under a card that said 7.

Each case goes through ``turn.plan`` (the rules path the demo and the fallback use, no model) on a fixed deck (a
cover and six slides: seven shown) or document (four sections), and is scored twice:

- ``target``: the operation hits the block shown under that number (or, for slide 1 of a deck, the cover: a short
  answer, never another slide);
- ``said``: the sentence of the turn names the same numbers and the count the card shows.

Run: ``.venv/bin/python scripts/bench_slide_numbers.py [--json out.json]``; also a family of trigger_bench.py.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def _deck() -> dict:
    return {"kind": "deck", "title": "Le vélo en ville", "subtitle": "Point d'étape", "lang": "fr",
            "theme": "corporate", "cover": {"query": "vélo ville", "media": "w1"}, "blocks": [
                {"id": "b1", "title": "Contexte", "parts": [{"t": "list", "items": ["Pourquoi", "Observé"]},
                                                             {"t": "image", "query": "vélo", "alt": "vélo",
                                                              "caption": "", "media": "w2"}]},
                {"id": "b2", "title": "Enjeux", "parts": [{"t": "list", "items": ["Coût", "Sécurité", "Climat",
                                                                                   "Santé"]}]},
                {"id": "b3", "title": "Chiffres clés", "parts": [{"t": "kpi", "items": [{"value": "3",
                                                                                          "label": "Équipes"}]}]},
                {"id": "b4", "title": "Méthode", "parts": [{"t": "list", "items": ["Cadrer", "Tester"]}]},
                {"id": "b5", "title": "Calendrier", "parts": [{"t": "list", "items": ["Mars", "Juin"]}]},
                {"id": "b6", "title": "Prochaines étapes", "parts": [{"t": "list", "items": ["Choisir", "Voter"]}]},
            ]}  # fmt: skip


def _doc() -> dict:
    return {"kind": "doc", "title": "Rapport", "lang": "fr", "blocks": [
        {"id": "b1", "title": "Introduction", "parts": [{"t": "text", "text": "Le vélo."}]},
        {"id": "b2", "title": "Constats", "parts": [{"t": "list", "items": ["a", "b", "c"]}]},
        {"id": "b3", "title": "Analyse", "parts": [{"t": "text", "text": "Analyse."}]},
        {"id": "b4", "title": "Recommandations", "parts": [{"t": "text", "text": "Agir."}]},
    ]}  # fmt: skip


ASK = "ask"  # slide 1 of a deck: the cover, said (never deleted, moved, or another slide changed instead)
# (words, kind, lang, expected operation, expected ids / target, words the answer must hold)
CASES: list[tuple[str, str, str, str, list[str] | str | None, str]] = [
    ("Supprime la diapo 3", "deck", "fr", "delete", ["b2"],
     "Diapositive 3 (« Enjeux ») supprimée : la présentation compte maintenant 6 diapositives."),
    ("Supprime la diapo 4", "deck", "fr", "delete", ["b3"], "Diapositive 4 (« Chiffres clés »)"),
    ("Supprime la diapo 2", "deck", "fr", "delete", ["b1"], "Diapositive 2 (« Contexte »)"),
    ("Supprime la dernière diapo", "deck", "fr", "delete", ["b6"], "Diapositive 7 (« Prochaines étapes »)"),
    ("Supprime la deuxième diapo", "deck", "fr", "delete", ["b1"], "Diapositive 2"),
    ("Supprime l'avant-dernière diapo", "deck", "fr", "delete", ["b5"], "Diapositive 6 (« Calendrier »)"),
    ("Supprime les diapos 3 à 5", "deck", "fr", "delete", ["b2", "b3", "b4"],
     "Diapositives 3 à 5 supprimées : la présentation compte maintenant 4 diapositives."),
    ("Supprime les slides 2 et 4", "deck", "fr", "delete", ["b1", "b3"], "Diapositives 2 et 4 supprimées"),
    ("Supprime la diapo 1", "deck", "fr", ASK, None, "couverture"),
    ("Supprime la première diapo", "deck", "fr", ASK, None, "couverture"),
    ("Mets la diapo 1 à la fin", "deck", "fr", ASK, None, "couverture"),
    ("Supprime la diapo 8", "deck", "fr", "model", None, ""),  # out of the seven: never a partial change
    ("Inverse les diapos 3 et 4", "deck", "fr", "swap", ["b2", "b3"], "Diapositives 3 et 4 inversées"),
    ("Inverse la 3 et la 4", "deck", "fr", "swap", ["b2", "b3"], "Diapositives 3 et 4 inversées"),
    ("Déplace la diapo 5 en position 2", "deck", "fr", "move", ["b4", "start"], "en 2e position"),
    ("Déplace la diapo 3 à la fin", "deck", "fr", "move", ["b2", "end"], "en 7e position"),
    ("Déplace la diapo 6 au début", "deck", "fr", "move", ["b5", "start"], "en 2e position"),
    ("Déplace la 3 après la 5", "deck", "fr", "move", ["b2", "b4"], "en 5e position"),
    ("Duplique la diapo 4", "deck", "fr", "duplicate", ["b3"],
     "Diapositive 4 « Chiffres clés » dupliquée (nouvelle diapositive 5)"),
    ("Renomme la diapo 4 en Bilan", "deck", "fr", "retitle", ["b3"], "Titre de la diapositive 4"),
    ("Retire l'image de la diapo 2", "deck", "fr", "unimage", ["b1"], ""),
    ("Retire l'image de la diapo 1", "deck", "fr", "uncover", [], ""),
    # the cover's title (the chip of « Supprime la diapo 1 »): the deliverable's own title, a wish left to the model
    ("Change le titre de la présentation en Bilan", "deck", "fr", "meta", "Bilan",
     "Titre : « Le vélo en ville » → « Bilan »."),
    ("Renomme la diapo 1 en Bilan", "deck", "fr", "meta", "Bilan", "« Bilan »"),
    ("Change the deck's title to Summary", "deck", "en", "meta", "Summary", "Title: “Le vélo en ville” → “Summary”."),
    ("Change le titre de la présentation en quelque chose de plus percutant", "deck", "fr", "model", None, ""),
    ("Raccourcis la diapo 3", "deck", "fr", "model", "b2", ""),
    ("Développe la dernière diapo", "deck", "fr", "model", "b6", ""),
    ("Mets la diapo 3 en deux colonnes", "deck", "fr", "layout", ["b2"], "Diapositive 3 « Enjeux »"),
    ("Delete slide 3", "deck", "en", "delete", ["b2"], "Slide 3 (“Enjeux”) removed: the deck now has 6 slides."),
    ("Delete the last slide", "deck", "en", "delete", ["b6"], "Slide 7"),
    ("Delete the penultimate slide", "deck", "en", "delete", ["b5"], "Slide 6 (“Calendrier”)"),
    ("Swap slides 3 and 4", "deck", "en", "swap", ["b2", "b3"], "Slides 3 and 4 swapped"),
    ("Move slide 3 to the end", "deck", "en", "move", ["b2", "end"], "7th position"),
    ("Delete slide 1", "deck", "en", ASK, None, "cover"),
    ("Supprime la section 2", "doc", "fr", "delete", ["b2"],
     "Section 2 (« Constats ») supprimée : le document compte maintenant 3 sections."),
    ("Supprime la première section", "doc", "fr", "delete", ["b1"], "Section 1 (« Introduction »)"),
    ("Supprime la dernière section", "doc", "fr", "delete", ["b4"], "Section 4 (« Recommandations »)"),
    ("Supprime l'avant-dernière section", "doc", "fr", "delete", ["b3"], "Section 3 (« Analyse »)"),
    ("Inverse les sections 1 et 2", "doc", "fr", "swap", ["b1", "b2"], "Sections 1 et 2 inversées"),
    ("Déplace la section 3 au début", "doc", "fr", "move", ["b3", "start"], "en 1re position"),
    ("Développe la section 2", "doc", "fr", "model", "b2", ""),
    ("Delete section 3", "doc", "en", "delete", ["b3"], "Section 3 (“Analyse”) removed"),
    # revue 03/12/2026 (2) : la position dite sans « la » ni « position », la photo de couverture, une image ajoutée
    ("Déplace la 7 en 2", "deck", "fr", "move", ["b6", "start"], "en 2e position"),
    ("Déplace la diapo 7 en 2", "deck", "fr", "move", ["b6", "start"], "en 2e position"),
    ("Déplace la 3 en 5", "deck", "fr", "move", ["b2", "b4"], "en 5e position"),
    ("Passe la diapo 6 en 3e position", "deck", "fr", "move", ["b5", "b1"], "en 3e position"),
    ("Move slide 7 to 2", "deck", "en", "move", ["b6", "start"], "2nd position"),
    ("Mets la diapo 3 en 2 colonnes", "deck", "fr", "layout", ["b2"], "Diapositive 3 « Enjeux »"),
    ("Remplace l'image de la diapo 1", "deck", "fr", "cover_image", [], "Je cherche une autre photo de couverture"),
    ("Change la photo de couverture", "deck", "fr", "cover_image", [], "Je cherche une autre photo de couverture"),
    ("Replace the picture on slide 1", "deck", "en", "cover_image", [], "Looking for another cover picture"),
    ("Remplace l'image de la diapo 2", "deck", "fr", "image", ["b1"],
     "Je cherche une autre image pour la diapositive 2."),
    ("Ajoute une image à la diapositive 4", "deck", "fr", "image", ["b3"], "Je cherche une image pour la diapositive 4."),
    ("Add a picture to slide 4", "deck", "en", "image", ["b3"], "Looking for a picture for slide 4."),
]  # fmt: skip


def _canvas(doc: dict) -> dict:
    return {"aid": "a" + "1" * 12, "version": 1, "doc": doc, "open": True}


def run_case(case) -> tuple[bool, bool, str]:
    """(target right, sentence right, what happened)."""
    from birds.canvas import turn

    words, kind, lang, op, ids, said = case
    doc = _deck() if kind == "deck" else _doc()
    try:
        p = turn.plan(words, _canvas(doc), lang)
    except Exception as e:  # noqa: BLE001 - a crash is a miss
        return False, False, f"crash {type(e).__name__}"
    if p is None:
        return False, False, "no plan"
    got = f"{p.mode} {p.ops or ''} {p.target or ''} | {p.said}"
    if op == ASK:
        hit = p.mode == "ask" and not p.ops
        return hit, hit and said.lower() in (p.said or "").lower(), got
    if op == "model":
        hit = p.mode == "patch" and (ids is None or p.target == ids)
        return hit, hit, got
    ops = p.ops or []
    if p.mode != "direct" or not ops or ops[0].get("op") != op:
        return False, False, got
    if op == "move":
        hit = [ops[0].get("id"), ops[0].get("after")] == ids
    elif op == "swap":
        hit = [ops[0].get("id"), ops[0].get("other")] == ids
    elif op in ("uncover", "cover_image"):
        hit = True
    elif op == "meta":
        hit = ops[0].get("title") == ids
    else:
        hit = [o.get("id") for o in ops] == ids
    return hit, hit and said in (p.said or ""), got


def describe_cases() -> list[tuple[str, bool, str]]:
    """The sentences of a model's patch and the counts (built from the documents): a slide added at the end of the
    seven is slide 8, and the chat and the router count eight."""
    from birds.canvas import turn

    base = _deck()
    new = _deck()
    new["blocks"].append({"id": "b7", "title": "Questions", "parts": [{"t": "list", "items": ["?"]}]})
    out = []
    s, _ = turn.describe_change(base, new, "fr")
    out.append(("ajout en fin : « Diapositive 8 »", "Diapositive 8 « Questions » ajoutée" in s, s))
    s, _ = turn.describe_change(base, new, "en")
    out.append(("added at the end: “Slide 8”", "Slide 8 “Questions” added" in s, s))
    t = turn.chat_text("deck", new, "fr")
    out.append(("compte du chat : 8 diapositives", "8 diapositives" in t, t[:80]))
    d = turn.describe({"doc": base, "version": 1}, "fr")
    out.append(("routeur : 7 diapositives", "(7 diapositives" in d, d[:80]))
    moved = _deck()
    moved["blocks"].insert(0, moved["blocks"].pop(3))
    s, _ = turn.describe_change(base, moved, "fr")
    out.append(("déplacée en tête : « 2e position »", "2e position" in s, s))
    return out + insert_cases()


def insert_cases() -> list[tuple[str, bool, str]]:
    """A slide the model writes, placed by the harness (``patch.parse_patch``): « à la fin » is the last slide, even
    after a closing one (« Prochaines étapes »); with no place said, a new slide still goes before the closing one."""
    from birds.canvas import patch, turn

    rows = [("Ajoute une diapo sur les coûts à la fin", "# Les coûts\n- Achat\n- Entretien", "fr", "end",
             "Diapositive 8 « Les coûts » ajoutée"),
            ("Ajoute une diapo sur les coûts à la fin", "@end\n# Les coûts\n- Achat", "fr", "end",
             "Diapositive 8 « Les coûts » ajoutée"),
            ("Add a slide about costs at the end", "# Costs\n- Buying", "en", "end", "Slide 8 “Costs” added"),
            ("Ajoute une diapo sur les coûts", "# Les coûts\n- Achat", "fr", "b5",
             "Diapositive 7 « Les coûts » ajoutée")]  # fmt: skip
    out = []
    for words, text, lang, want, said in rows:
        base = _deck()
        ops, _ = patch.parse_patch(text, base, words)
        new = patch.apply_all(base, ops)[0] if ops else base
        s, _ = turn.describe_change(base, new, lang)
        got = ops[0].get("after") if ops else None
        out.append((f"insertion « {words} » -> {want}", got == want and said in s, f"{got} | {s}"))
    return out


def main(argv: list[str]) -> int:
    rows = []
    tgt = sentence = 0
    for c in CASES:
        hit, ok, got = run_case(c)
        tgt += hit
        sentence += ok
        rows.append({"words": c[0], "kind": c[1], "target": hit, "said": ok, "got": got})
        if not (hit and ok):
            print(f"MISS  {c[0]!r:42} -> {got[:150]}")
    desc = describe_cases()
    for name, ok, s in desc:
        if not ok:
            print(f"MISS  {name:42} -> {s[:150]}")
    n = len(CASES)
    d_ok = sum(ok for _, ok, _ in desc)
    print(f"target: {tgt}/{n}  said: {sentence}/{n}  sentences+counts: {d_ok}/{len(desc)}")
    if "--json" in argv:
        Path(argv[argv.index("--json") + 1]).write_text(json.dumps(
            {"target": tgt, "said": sentence, "n": n, "describe": d_ok, "describe_n": len(desc), "rows": rows},
            ensure_ascii=False, indent=1))  # fmt: skip
    return 0 if tgt == n and sentence == n and d_ok == len(desc) else 1


# trigger_bench.py family: each case must hit its block and say its number
def case_ok(case) -> bool:
    hit, ok, _ = run_case(case)
    return hit and ok


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
