"""Whole-deliverable requests on an open deck or document (scripts/trigger_bench.py, family « canvas_whole »).

Owner's report of 02/12/2026 (production, real model): a deck « Gérard Larcher : biographie et carrière politique »
(5 slides), then « ajoute des images » → « I left the deck as it was: say which block to change ». The patch format
has no operation for a picture: whatever the model wrote, nothing could be applied. A request about the whole
deliverable (pictures everywhere, none, a theme, shorter, a translation, a conclusion) must end in a real change.

Each case: (words, kind of the open artifact, expected) where expected is

- ``illustrate``: pictures added by the harness on the slides / sections that show something (direct, no patch);
- ``unillustrate``: every picture removed (direct);
- ``theme``: the theme changed (direct);
- ``rewrite``: a model rewrite of the whole deliverable (a patch turn with no single block targeted);
- ``none``: not a change of the open deliverable (an ordinary turn).

The point measured is the server's (``canvas_web.plan_for``, no model: the parsers' plan, which is also the
router's hint and fallback); for ``illustrate`` the operations are applied and the pictures planned by the titles
(the stand-in when the model cannot answer), and the case passes only when slides or sections get an image search.
"""

from __future__ import annotations

import copy
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # this checkout's birds, not an installed one

from bench_canvas_followups import _request  # noqa: E402

LARCHER = {
    "kind": "deck", "title": "Gérard Larcher : biographie et carrière politique", "lang": "fr", "theme": "corporate",
    "blocks": [
        {"id": "b1", "title": "Jeunesse et formation", "parts": [
            {"t": "list", "items": ["Né le 14 septembre 1949 à Flers", "Vétérinaire de formation"]}]},
        {"id": "b2", "title": "Maire de Rambouillet", "parts": [
            {"t": "list", "items": ["Maire de 1983 à 2004", "Développement de la ville"]}]},
        {"id": "b3", "title": "Au Sénat", "parts": [
            {"t": "list", "items": ["Sénateur des Yvelines depuis 1986", "Président du Sénat"]}]},
        {"id": "b4", "title": "Chiffres clés", "parts": [
            {"t": "kpi", "items": [{"value": "1986", "label": "entrée au Sénat"}]}]},
        {"id": "b5", "title": "Conclusion", "parts": [{"t": "text", "text": "Une longue carrière."}]},
    ],
}  # fmt: skip
REPORT = {
    "kind": "doc", "title": "Le Mont-Saint-Michel", "lang": "fr", "template": "rapport",
    "blocks": [
        {"id": "b1", "title": "Introduction", "parts": [{"t": "text", "text": "Un site classé."}]},
        {"id": "b2", "title": "L'abbaye", "parts": [{"t": "text", "text": "Construite à partir du Xe siècle."}]},
        {"id": "b3", "title": "Les marées", "parts": [{"t": "text", "text": "Parmi les plus fortes d'Europe."}]},
    ],
}  # fmt: skip
WITH_PICTURES = copy.deepcopy(LARCHER)
WITH_PICTURES["blocks"][1]["parts"].append({"t": "image", "query": "Rambouillet town hall", "media": "w1"})
WITH_PICTURES["cover"] = {"query": "Gerard Larcher", "media": "w2"}
DOCS = {"deck": LARCHER, "doc": REPORT, "deck+": WITH_PICTURES}

CASES: list[tuple[str, str, str]] = [
    # ---- the owner's report and its family: pictures on the whole deliverable
    ("ajoute des images", "deck", "illustrate"),
    ("Ajoute des images", "deck", "illustrate"),
    ("mets une image sur chaque diapo", "deck", "illustrate"),
    ("illustre la présentation", "deck", "illustrate"),
    ("ajoute des photos", "deck", "illustrate"),
    ("rajoute quelques illustrations", "deck", "illustrate"),
    ("il faudrait des images dans les slides", "deck", "illustrate"),
    ("add pictures", "deck", "illustrate"),
    ("add some images to the slides", "deck", "illustrate"),
    ("illustrate the deck", "deck", "illustrate"),
    ("ajoute des images au document", "doc", "illustrate"),
    ("illustre le rapport", "doc", "illustrate"),
    ("add photos to the document", "doc", "illustrate"),
    # the deck card's own chips (canvas-i18n.js « cv.chip.images.p »): the chip sent the broken request
    ("Ajoute une image sur deux diapositives qui s'y prêtent", "deck", "illustrate"),
    ("Add a picture to two slides that suit one", "deck", "illustrate"),
    ("Remplace l'image de la diapositive 2", "deck+", "direct:image"),
    # ---- none at all
    ("enlève toutes les images", "deck+", "unillustrate"),
    ("sans images", "deck+", "unillustrate"),
    ("remove all the pictures", "deck+", "unillustrate"),
    # ---- other whole-deliverable changes
    ("change le thème", "deck", "ask"),  # no more theme cycle: which style is asked, with theme chips (intent.py)
    ("passe en thème nuit", "deck", "theme"),
    ("traduis tout en anglais", "deck", "rewrite"),
    ("translate the whole deck into French", "deck", "rewrite"),
    ("rends-la plus courte", "deck", "rewrite"),
    ("ajoute une conclusion", "doc", "rewrite"),
    ("rends le document plus formel", "doc", "rewrite"),
    # ---- not an edit of the deliverable: a question about pictures
    ("où trouves-tu les images ?", "deck", "none"),
    ("les images sont-elles libres de droits ?", "deck", "none"),
]


def outcome(words: str, kind: str) -> str:
    """What the server does: illustrate | unillustrate | theme | rewrite | patch-target | patch-none | none."""
    from birds.canvas import patch, pictures
    from birds.web import canvas_web

    doc = copy.deepcopy(DOCS[kind])
    base_kind = doc["kind"]
    import bench_canvas_followups as B

    saved = B.DOCS.get(base_kind)
    B.DOCS[base_kind] = doc
    try:
        p = canvas_web.plan_for(_request(words, base_kind, True), words, "fr")
    finally:
        B.DOCS[base_kind] = saved
    if p is None or p.mode == "create":
        return "none"
    if p.mode == "direct":
        ops = p.ops or []
        names = {o.get("op") for o in ops}
        if names == {"theme"}:
            return "theme"
        if names == {"illustrate"}:
            out, done, _ = patch.apply_all(doc, ops)
            n = pictures.plan(out, "fr", None, None, asked=True)
            return "illustrate" if n >= 2 else "illustrate-empty"
        if names == {"unimage"} or names == {"unimage", "uncover"}:
            out, done, _ = patch.apply_all(doc, ops)
            left = sum(1 for b in out["blocks"] for x in b["parts"] if x.get("t") == "image")
            cover = out.get("cover") or {}
            return "unillustrate" if not left and (not cover.get("media") or cover.get("off")) else "unillustrate-part"
        return "direct:" + ",".join(sorted(n for n in names if n))
    if p.mode == "patch":
        return "patch-target" if p.target else "rewrite"
    return p.mode


def case_ok(case) -> bool:
    words, kind, want = case
    got = outcome(words, kind)
    return got == want if want != "none" else got == "none"


if __name__ == "__main__":
    import json
    import sys

    rows = [(w, k, want, outcome(w, k)) for w, k, want in CASES]
    ok = sum(1 for w, k, want, got in rows if (got == want))
    for w, k, want, got in rows:
        print(("  ok " if got == want else "FAIL ") + f"{k:6} {want:13} {got:16} {w}")
    print(f"{ok}/{len(rows)}")
    if len(sys.argv) > 1:
        json.dump({"ok": ok, "total": len(rows), "rows": rows}, open(sys.argv[1], "w"), ensure_ascii=False, indent=1)
