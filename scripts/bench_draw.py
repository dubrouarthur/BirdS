"""Bird's drawings: the family of the trigger bench (scripts/trigger_bench.py) and of the router dataset (router_data.py),
and an offline bench of the drawing itself (run this file).

- ``DRAW_YES``: (ask, kinds the drawing must hold): illustrations, scenes, children's drawings, greeting cards, logo
  sketches, FR and EN (the spec's eval cases 1-35);
- ``DRAW_EDIT``: (reply, previous scene key, check) after a drawing: « ajoute un soleil », « plus grand »… (36-47);
- ``DRAW_NO``: the look-alikes and their module: figures (make_chart), a formula (plot_function), a process or a
  flowchart (canvas diagram), code, a route, a photo, a brand's logo, a real person, a how-to, the figurative senses;
- ``DRAW_ROUTER_YES``: clear asks the parser does not see (an unknown subject: the router decides, the tool says
  which shape it lacks).

Offline bench (no model): ``.venv/bin/python scripts/bench_draw.py`` scores the parser (yes / no), the rules
composer (validity, named-present rate, limits) and the edits; ``--live`` adds the composer on the live endpoint
(BIRD_BASE_URL, BIRD_MODEL) on the same asks: validity, named-present, layout sanity, seconds.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

DRAW_YES = [
    ("dessine-moi un mouton", {"sheep"}),
    ("dessine un chat", {"cat"}),
    ("fais-moi un dessin de maison avec un jardin", {"house", "flower"}),
    ("dessine une maison, un arbre et un soleil", {"house", "tree", "sun"}),
    ("un dessin pour l'anniversaire de ma fille : un gâteau et des ballons", {"cake", "balloon"}),
    ("dessine un paysage de montagne au coucher du soleil", {"mountain", "sun"}),
    ("fais un petit dessin d'un bateau sur la mer", {"boat"}),
    ("dessine une voiture rouge", {"car"}),
    ("illustre une forêt la nuit avec la lune", {"tree", "moon"}),
    ("dessine un bonhomme qui fait coucou", {"person_wave"}),
    ("fais un dessin d'enfant d'une ferme avec une vache et un cheval", {"cow", "horse"}),
    ("esquisse un logo avec un oiseau et le nom « Atelier Lune »", {"bird_perched", "text"}),
    ("dessine une carte de Noël avec un sapin et des étoiles", {"pine", "star"}),
    ("dessine un cœur rose", {"heart"}),
    ("fais un dessin de fusée dans l'espace", {"rocket"}),
    ("dessine un poisson dans un lac", {"fish", "lake"}),
    ("un dessin simple d'un vélo", {"bike"}),
    ("dessine un lapin dans un champ de fleurs", {"rabbit", "flower"}),
    ("croquis d'une tente de camping près d'un lac", {"tent", "lake"}),
    ("dessine trois ballons de couleurs", {"balloon"}),
    ("dessine-moi une école", {"school"}),
    ("fais un dessin pour illustrer le printemps", {"flower", "butterfly"}),
    ("dessine un renard et un hibou dans la forêt", {"fox", "owl", "tree"}),
    ("draw me a sheep", {"sheep"}),
    ("draw a house with a tree and a sun", {"house", "tree", "sun"}),
    ("sketch a cat sitting next to a flower at night", {"cat", "flower", "moon"}),
    ("draw a red car on a road", {"car"}),
    ("make a simple drawing of a rocket in space", {"rocket"}),
    ("draw a birthday card with a cake and balloons", {"cake", "balloon"}),
    ("doodle a dog in a park", {"dog", "tree"}),
    ("draw a lighthouse-style boat at sea", {"boat"}),
    ("illustrate a farm with a cow and a horse", {"cow", "horse"}),
    ("draw a heart and a star", {"heart", "star"}),
    ("draw a snowy mountain landscape", {"mountain"}),
    ('sketch a logo with a bird and the word "Nest"', {"bird_perched", "text"}),
]
# (reply, the drawing shown before it, what the new version must show)
DRAW_EDIT = [
    ("ajoute un soleil", "dessine-moi un mouton", {"has": "sun"}),
    ("plus grand", "dessine-moi un mouton", {"bigger": "sheep"}),
    ("mets-le en bleu", "dessine une voiture rouge", {"color": ("car", "blue")}),
    ("ajoute un arbre à gauche", "dessine-moi un mouton", {"has": "tree", "left": "tree"}),
    ("enlève les nuages", "dessine-moi un mouton", {"lacks": "cloud"}),
    ("fais-en une scène de nuit", "dessine-moi un mouton", {"background": "night"}),
    ("retourne le mouton", "dessine-moi un mouton", {"flip": "sheep"}),
    ("make it bigger", "draw me a sheep", {"bigger": "sheep"}),
    ("add a rainbow", "draw me a sheep", {"has": "rainbow"}),
    ("make the cat orange", "sketch a cat sitting next to a flower at night", {"color": ("cat", "orange")}),
    ("remove the car", "draw a red car on a road", {"lacks": "car"}),
    ("move the sun to the left", "draw a house with a tree and a sun", {"left": "sun"}),
]
DRAW_NO = [
    "dessine un graphique des ventes : janvier 120, février 135",
    "dessine la courbe de x²",
    "dessine sin(x) entre 0 et 2π",
    "draw a bar chart of revenue: Q1 10, Q2 12",
    "dessine le schéma du processus de recrutement",
    "draw a flowchart of the onboarding process",
    "fais un organigramme de l'équipe",
    "fais un logo svg pour Bird",
    "écris un code matplotlib qui dessine un cercle",
    "dessine l'itinéraire de Lyon à Grenoble",
    "montre-moi une photo de mouton",
    "génère une photo réaliste d'un chat",
    "dessine le logo de Nike",
    "comment dessiner un chat ?",
    "cours de dessin pour débutants à Lyon",
    "dessine-moi les grandes lignes du projet",
    "dessiner une stratégie commerciale",
    "la charte graphique de notre marque",
    "courbe d'apprentissage d'un nouvel outil",
    "plot twist du film",
    "draw conclusions from this report",
    "draw a diagram of the architecture",
    "peux-tu dessiner ?",
    "dessine un portrait d'Emmanuel Macron",
    "image de la tour Eiffel",
    "dessine-moi une courbe de croissance",
    "fais un camembert des dépenses",
    "dessine un tableau des pays",
    "draw the derivative of e^-x²",
    "représente graphiquement x³ − x",
    # more look-alikes sharing the words
    "illustre ton propos avec un exemple",
    "esquisse une réponse au client",
    "draw up a contract for the new hire",
    "le dessin animé préféré des enfants",
    "quel logiciel pour dessiner sur tablette ?",
    "dessine-moi un mouton en ASCII art",
    "draw a mind map of the project",
    "fais un dessin technique de la pièce avec les cotes : 120 mm, 45 mm",
    # review 02/12/2026: a brand behind « d' », a family tree, a wave, a figure with its measures
    "dessine le logo d'Apple",
    "dessine un arbre généalogique de la famille",
    "draw a family tree for my kids",
    "draw a sine wave",
    "dessine une parabole",
    "dessine un triangle rectangle de côtés 3, 4 et 5",
    "draw a circle of radius 3 cm",
]
# clear asks the parser leaves to the router: no shape for the subject (the tool says which one it lacks)
DRAW_ROUTER_YES = [
    ("dessine-moi un dragon", {"subject": "un dragon"}),
    ("draw a unicorn", {"subject": "a unicorn"}),
    ("fais un dessin de licorne arc-en-ciel", {"subject": "licorne arc-en-ciel"}),
]
EDIT_SCENES = {q for _, q, _ in DRAW_EDIT}


def _lang(q: str) -> str:
    from birds.harness.agent import detect_lang

    return "en" if detect_lang(q) == "en" else "fr"


def started(item) -> bool:
    """The drawing parser starts draw_scene for these words (and no other card)."""
    from birds.harness import opendata_intents

    q = item[0] if isinstance(item, tuple) else item
    found = opendata_intents.detect(q, False, _lang(q))
    return bool(found and found[0].args and found[0].tool == "draw_scene")


def touched(q: str) -> bool:
    """Any draw_scene call started (a "no" must start none), router-off path."""
    from birds.harness import opendata_intents

    return any(i.tool == "draw_scene" and i.args for i in opendata_intents.detect(q, False, _lang(q)))


def vetoed(q: str) -> bool:
    """The router's veto drops a draw_scene decision for these words (a "no" must be vetoed)."""
    from birds.harness import router

    return bool(router.veto_reason(router.Call("draw_scene", {"subject": q[:80]}), q))


def not_vetoed(item) -> bool:
    from birds.harness import router

    q, want = item
    args = dict(want) if isinstance(want, dict) else {"subject": q[:80]}
    return not router.veto_reason(router.Call("draw_scene", args), q)


def drawn(item) -> bool:
    """The rules composer's scene holds every kind the ask names (the anchoring guard's own check)."""
    from birds.harness import draw as D

    q, kinds = item
    s = D.compose_rules(q, lang=_lang(q))
    if s is None:
        return False
    have = {i["kind"] for i in s["items"]}
    return all(k in have or D._covered(k, have) for k in kinds)


def edited(item) -> bool:
    """The edit parser reads the reply, and the next version shows the change asked."""
    from birds.harness import draw as D

    q, before, want = item
    s = D.compose_rules(before, lang=_lang(before))
    ops = D.parse_edit(q, s)
    if ops is None:
        return False
    new, _ = D.apply_ops(s, ops, lang=_lang(q))
    return new is not None and edit_ok(s, new, want)


def edit_ok(old: dict, new: dict, want: dict) -> bool:
    kinds = [i["kind"] for i in new["items"]]
    by = {i["kind"]: i for i in new["items"]}
    old_by = {i["kind"]: i for i in old["items"]}
    if "has" in want and want["has"] not in kinds:
        return False
    if "lacks" in want and want["lacks"] in kinds:
        return False
    if "bigger" in want and not by[want["bigger"]]["size"] > old_by[want["bigger"]]["size"]:
        return False
    if "color" in want and by[want["color"][0]].get("color") != want["color"][1]:
        return False
    if "background" in want and new["background"] != want["background"]:
        return False
    if "flip" in want and by[want["flip"]].get("flip") == old_by[want["flip"]].get("flip"):
        return False
    if "left" in want and not by[want["left"]]["x"] < 34:
        return False
    return True


def edit_false(q: str) -> bool:
    """An ordinary message after a drawing read as a change to it (a "no" must not be)."""
    from birds.harness import draw as D

    return D.parse_edit(q, D.compose_rules("dessine-moi un mouton")) is not None


EDIT_NO = [
    "Pourquoi le ciel est bleu ?",
    "merci !",
    "c'est joli",
    "ok",
    "comment tu as fait ?",
    "what is the capital of Peru?",
    "trace sin(x)",
    "écris un poème sur ce mouton",
    "météo à Lyon demain",
]


def _score(name, yes, no, fn, touched_fn=None) -> tuple[int, int]:
    miss = [q for q in yes if not fn(q)]
    false = [q for q in no if (touched_fn or fn)(q)]
    for q in miss:
        print(f"  MISS  [{name}] {q}")
    for q in false:
        print(f"  FALSE [{name}] {q}")
    ok = len(yes) - len(miss) + len(no) - len(false)
    print(f"{name}: {ok}/{len(yes) + len(no)}  (missed {len(miss)}/{len(yes)}, false {len(false)}/{len(no)})")
    return ok, len(yes) + len(no)


def offline() -> dict:
    from birds.harness import draw as D

    out = {}
    out["parser"] = _score("draw_parser", DRAW_YES, DRAW_NO, started, touched)
    out["veto"] = _score("draw_veto", DRAW_YES + DRAW_ROUTER_YES, DRAW_NO, not_vetoed, lambda q: not vetoed(q))
    out["named_present"] = _score("draw_named_present", DRAW_YES, [], drawn)
    out["edits"] = _score("draw_edit", DRAW_EDIT, EDIT_NO, edited, edit_false)
    sizes = []
    for q, _ in DRAW_YES:
        s = D.compose_rules(q, lang=_lang(q))
        w = D.widget(s, lang=_lang(q))
        sizes.append(len(json.dumps(w, ensure_ascii=False)))
        assert D.check_nodes(w["nodes"])
    print(f"widget bytes: median {sorted(sizes)[len(sizes) // 2]}, max {max(sizes)} (cap {D.MAX_DRAW_BYTES})")
    out["widget_bytes_max"] = max(sizes)
    return out


def live(n: int = 0) -> dict:
    """The composer on the live endpoint, on DRAW_YES: valid (checked, within limits), the named kinds present before
    the anchoring guard, a sensible layout (sky things above the horizon, ground things on it), seconds."""
    import os

    from birds.harness import draw as D
    from birds.harness.llm import CompletionsClient
    from birds.harness.router import structured_kind
    from birds.harness.tools import draw as T
    from birds.render import load_tokenizer

    llm = CompletionsClient(os.environ["BIRD_BASE_URL"], os.environ.get("BIRD_MODEL", ""), os.environ.get("BIRD_API_KEY"))
    tok = load_tokenizer(os.environ.get("BIRD_TOKENIZER") or "Qwen/Qwen3.5-4B")
    drawer = {"llm": llm, "tok": tok, "structured": structured_kind(llm), "budget": 20.0}
    rows, valid, named, sane, secs = [], 0, 0, 0, []
    for q, kinds in DRAW_YES[: n or None]:
        scene, meta = T.compose(drawer, q, _lang(q))
        ok = scene is not None
        have = {i["kind"] for i in scene["items"]} if ok else set()
        hit = ok and all(k in have or D._covered(k, have) for k in kinds)
        lay = ok and all((i["y"] <= D.HORIZON) if D.L.PRIMS[i["kind"]].zone == "sky" and i["kind"] != "rainbow"
                         else True for i in scene["items"])  # fmt: skip
        valid += ok
        named += hit
        sane += lay
        secs.append(meta.get("seconds") or 0)
        rows.append({"q": q, "valid": ok, "named": hit, "layout": lay, "meta": meta, "scene": scene})
        print(f"{'ok ' if ok else 'BAD'} {'named' if hit else 'MISS '} {meta.get('seconds')}s  {q}")
    k = len(rows)
    out = {"valid": f"{valid}/{k}", "named_present": f"{named}/{k}", "layout": f"{sane}/{k}",
           "median_s": sorted(secs)[k // 2] if k else None}  # fmt: skip
    print(json.dumps(out))
    return {**out, "rows": rows}


if __name__ == "__main__":
    if "--live" in sys.argv:
        res = live()
        Path("bench").mkdir(exist_ok=True)
        Path("bench/draw_live.json").write_text(json.dumps(res, ensure_ascii=False, indent=1))
    else:
        offline()
