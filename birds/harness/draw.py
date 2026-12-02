"""draw_scene: Bird's drawings. A scene graph of named primitives (birds/harness/draw_lib.py), validated, laid out and
rendered here as a whitelisted SVG; never geometry written by the model, never an image generator.

- ``SCHEMA``: what the composer call may write (enums and bounded numbers; birds/harness/tools/draw.py);
- ``normalize``: the model's scene (or an app's echo of the last one) checked, clamped, aliased (« mouton » → sheep),
  ground snapped, sun lifted, deduplicated, ordered back to front; unknown kinds dropped and reported;
- ``compose_rules``: a scene from the user's own words alone (the fallback, the router-off path, and the anchoring
  guard: each thing the request names is in the drawing);
- ``parse_edit`` / ``apply_ops``: « ajoute un soleil », « mets-le en bleu », « plus grand », « la nuit » as typed
  operations on the previous scene (the hint and the fallback of the composer's ops);
- ``render``: the SVG as a node tree for the browser (built with createElementNS, re-checked there) and as a
  standalone file with its light colours inlined; ``describe``: the alt text, from the scene graph; ``asks``: 2-3
  next steps the parser reads again.

Pure functions, no I/O, no model.
"""

from __future__ import annotations

import json
import re
import unicodedata
from xml.sax.saxutils import escape

from birds.harness import draw_lib as L

W, H = 100.0, 75.0  # the scene, in its own units (4:3)
PX = 8  # SVG units per scene unit: viewBox 800 x 600
HORIZON = 55.0
MAX_ITEMS = 24
MAX_TITLE = 60
MAX_LABEL = 30
MAX_TEXT = 40
MAX_SVG_BYTES = 64 * 1024
MAX_DRAW_BYTES = 40_000  # the card in the conversation (birds/web/widgets.py MAX_DRAW_BYTES): nodes, scene, versions
MAX_VERSIONS = 20
PALETTE = ("blue", "orange", "green", "yellow", "pink", "purple", "grey", "red", "teal", "brown", "black", "white")
BACKGROUNDS = ("day", "night", "sunset", "sea", "snow", "paper", "white", "space")
GROUNDS = ("grass", "sand", "snow", "road", "water", "none")
STYLES = ("flat", "line", "crayon")
KINDS = L.KINDS
SOURCE = {
    "fr": {"label": "Dessin de Bird à partir de votre demande", "license": "Libre réutilisation (CC0 / vos créations)"},
    "en": {"label": "Drawn by Bird from your request", "license": "Free to reuse (CC0 / your creations)"},
}

# ---------------------------------------------------------------- the composer's schema (structured outputs)

ITEM_SCHEMA = {
    "type": "object",
    "properties": {
        "kind": {"type": "string", "enum": list(KINDS)},
        "x": {"type": "number", "minimum": 0, "maximum": 100},
        "y": {"type": "number", "minimum": 0, "maximum": 75},
        "size": {"type": "number", "minimum": 3, "maximum": 80},
        "color": {"type": "string", "enum": list(PALETTE)},
        "flip": {"type": "boolean"},
        "label": {"type": "string", "maxLength": MAX_LABEL},
        "text": {"type": "string", "maxLength": MAX_TEXT},
    },
    "required": ["kind", "x", "y", "size"],
    "additionalProperties": False,
}
SCHEMA = {
    "type": "object",
    "properties": {
        "title": {"type": "string", "maxLength": MAX_TITLE},
        "background": {"type": "string", "enum": list(BACKGROUNDS)},
        "ground": {"type": "string", "enum": list(GROUNDS)},
        "items": {"type": "array", "items": ITEM_SCHEMA, "minItems": 1, "maxItems": MAX_ITEMS},
    },
    "required": ["title", "background", "ground", "items"],
    "additionalProperties": False,
}
OP_SCHEMA = {
    "type": "object",
    "properties": {
        "ops": {
            "type": "array", "maxItems": 8,
            "items": {
                "type": "object",
                "properties": {
                    "op": {"type": "string", "enum": ["add", "remove", "set", "background", "ground", "title"]},
                    "kind": {"type": "string", "enum": list(KINDS)},
                    "target": {"type": "string", "maxLength": 30},
                    "x": {"type": "number", "minimum": 0, "maximum": 100},
                    "y": {"type": "number", "minimum": 0, "maximum": 75},
                    "size": {"type": "number", "minimum": 3, "maximum": 80},
                    "scale": {"type": "number", "minimum": 0.3, "maximum": 3},
                    "color": {"type": "string", "enum": list(PALETTE)},
                    "flip": {"type": "boolean"},
                    "value": {"type": "string", "maxLength": MAX_TITLE},
                },
                "required": ["op"],
                "additionalProperties": False,
            },
        }
    },
    "required": ["ops"],
    "additionalProperties": False,
}  # fmt: skip


# ---------------------------------------------------------------- words: kinds, colours, numbers (FR / EN)


def fold(s: str) -> str:
    s = unicodedata.normalize("NFKD", str(s or "").replace("œ", "oe").replace("Œ", "oe").replace("’", "'"))
    return "".join(c for c in s if not unicodedata.combining(c)).lower()


# extra words for a primitive, beyond its own French and English names (singular and plural are both read)
_SYNONYMS = {
    "sheep": "mouton moutons brebis agneau agneaux lamb lambs",
    "cat": "chat chats chaton chatons minou kitten kittens kitty cats",
    "dog": "chien chiens chiot chiots toutou puppy puppies dogs doggy",
    "cow": "vache vaches veau cows calf",
    "horse": "cheval chevaux poney poneys horses pony ponies",
    "rabbit": "lapin lapins lapinou rabbits bunny bunnies hare",
    "fish": "poisson poissons poisson rouge fishes goldfish",
    "bird_perched": "oiseau oiseaux birdie",
    "bird": "mouettes mouette seagull seagulls",
    "duck": "canard canards caneton ducks duckling",
    "butterfly": "papillon papillons butterflies",
    "bee": "abeille abeilles bees",
    "ladybug": "coccinelle coccinelles ladybird ladybugs",
    "owl": "hibou hiboux chouette chouettes owls",
    "fox": "renard renards foxes",
    "bear": "ours ourson nounours bears teddy teddy bear",
    "sun": "soleil sun sunshine",
    "moon": "lune moon",
    "star": "etoile etoiles stars star_shape",
    "cloud": "nuage nuages clouds",
    "rainbow": "arc-en-ciel arc en ciel arcs-en-ciel rainbows",
    "balloon": "ballon ballons ballon de baudruche ballons de baudruche balloons",
    "plane": "avion avions airplane aeroplane planes jet",
    "kite": "cerf-volant cerfs-volants kites",
    "tree": "arbre arbres trees",
    "pine": "sapin sapins sapin de noel pine pines christmas tree fir",
    "palm": "palmier palmiers palm palms palm tree",
    "flower": "fleur fleurs marguerite marguerites flowers daisy daisies",
    "tulip": "tulipe tulipes tulips",
    "bush": "buisson buissons arbuste haie bushes shrub",
    "grass_tuft": "touffe d'herbe touffes d'herbe brin d'herbe",
    "mountain": "montagne montagnes mont mountains",
    "hill": "colline collines hills",
    "river": "riviere rivieres fleuve ruisseau rivers stream",
    "lake": "lac lacs etang mare lakes pond",
    "rock": "rocher rochers caillou cailloux rocks stone",
    "mushroom": "champignon champignons mushrooms toadstool",
    "leaf": "feuille feuilles leaves",
    "person": "bonhomme bonhommes personnage personnages personne personnes homme femme gens man woman people "
              "persons guy lady stick figure",
    "person_wave": "bonhomme qui fait coucou personnage qui fait coucou",
    "child": "enfant enfants garcon fille petit garcon petite fille kid kids child children boy girl",
    "house": "maison maisons maisonnette houses home cottage",
    "castle": "chateau chateaux chateau fort castles",
    "school": "ecole ecoles schools",
    "car": "voiture voitures auto autos cars",
    "bus": "bus autobus car scolaire school bus",
    "bike": "velo velos bicyclette bike bikes bicycle bicycles",
    "boat": "bateau bateaux voilier voiliers boats sailboat ship",
    "train": "train trains locomotive",
    "rocket": "fusee fusees rockets spaceship",
    "tent": "tente tentes tents",
    "fence": "barriere barrieres cloture palissade fences",
    "table": "table tables",
    "cake": "gateau gateaux gateau d'anniversaire cakes birthday cake",
    "gift": "cadeau cadeaux paquet cadeau gifts present presents",
    "heart": "coeur coeurs hearts",
    "map_pin": "repere epingle map pin marqueur",
    "sign": "panneau panneaux pancarte signs",
    "book": "livre livres books",
    "cup": "tasse tasses mug mugs cups",
    "bird_mascot": "mascotte de bird logo de bird",
    "circle": "cercle cercles rond ronds circles",
    "ellipse": "ellipse ellipses ovale",
    "rect": "rectangle rectangles carre carres square squares",
    "roundrect": "rectangle arrondi",
    "triangle": "triangle triangles",
    "line": "trait traits ligne lignes lines",
    "arrow": "fleche fleches arrows",
    "flow_box": "boite boites encadre box boxes",
}  # fmt: skip
# what the model may write as a kind and is no primitive: the nearest one
_KIND_ALIASES = {"star_shape": "star", "road": "road", "people": "person", "man": "person", "woman": "person",
                 "girl": "child", "boy": "child", "kid": "child", "bicycle": "bike", "sailboat": "boat",
                 "ship": "boat", "puppy": "dog", "kitten": "cat", "pony": "horse", "bunny": "rabbit",
                 "square": "rect", "rectangle": "rect", "oval": "ellipse", "box": "flow_box", "pine_tree": "pine",
                 "christmas_tree": "pine", "palm_tree": "palm", "bird_flying": "bird", "seagull": "bird",
                 "person_waving": "person_wave", "child_waving": "child_wave", "teddy": "bear", "home": "house",
                 "pin": "map_pin", "marker": "map_pin", "present": "gift", "mug": "cup", "flowers": "flower"}  # fmt: skip


def _word_table() -> list[tuple[str, str]]:
    """(folded words, kind), longest first: « sapin de noël » before « sapin », « arc-en-ciel » before « ciel »."""
    pairs: dict[str, str] = {}
    for k, p in L.PRIMS.items():
        for w in (p.fr, p.en, p.fr_plural, p.en + "s"):
            if w and k not in ("text", "bird_mascot", "person_sit", "child_wave"):
                pairs.setdefault(fold(w), k)
    for k, words in _SYNONYMS.items():
        # a synonym list is space separated; multi-word synonyms are matched as a whole when listed with spaces
        for w in _split_syn(words):
            pairs[fold(w)] = k
    pairs["oiseau"] = "bird_perched"
    pairs["oiseaux"] = "bird_perched"
    pairs["bird"] = "bird_perched"
    pairs["birds"] = "bird_perched"
    pairs["car"] = "car"  # « car » in English; « car scolaire » stays the bus
    return sorted(pairs.items(), key=lambda kv: -len(kv[0]))


_PHRASES = ("poisson rouge", "teddy bear", "ballon de baudruche", "ballons de baudruche", "sapin de noel",
            "christmas tree", "palm tree", "arc en ciel", "touffe d'herbe", "touffes d'herbe", "brin d'herbe",
            "stick figure", "petit garcon", "petite fille", "chateau fort", "car scolaire", "school bus",
            "gateau d'anniversaire", "birthday cake", "paquet cadeau", "map pin", "rectangle arrondi",
            "bonhomme qui fait coucou", "personnage qui fait coucou", "logo de bird", "mascotte de bird")  # fmt: skip


def _split_syn(words: str) -> list[str]:
    """The words of a synonym list: its phrases (« poisson rouge ») read whole, never word by word (« rouge »)."""
    out = []
    for phrase in _PHRASES:
        if phrase in words:
            out.append(phrase)
            words = words.replace(phrase, " ")
    return out + words.split()


_WORDS = _word_table()
_WORD_RX = re.compile(r"(?<![\w-])(" + "|".join(re.escape(w) for w, _ in _WORDS) + r")(?![\w-])")
_KIND_OF = dict(_WORDS)

_COLOR_WORDS = {
    "blue": "bleu bleue bleus bleues blue marine azur navy",
    "orange": "orange oranges",
    "green": "vert verte verts vertes green",
    "yellow": "jaune jaunes yellow dore doree gold golden",
    "pink": "rose roses pink fuchsia",
    "purple": "violet violette violets violettes purple mauve lilas",
    "grey": "gris grise grises grey gray argent silver",
    "red": "rouge rouges red",
    "teal": "turquoise turquoises teal cyan",
    "brown": "marron marrons brun brune bruns brunes brown chocolat",
    "black": "noir noire noirs noires black",
    "white": "blanc blanche blancs blanches white",
}  # fmt: skip
_COLOR_OF = {w: k for k, ws in _COLOR_WORDS.items() for w in ws.split()}
_COLOR_RX = re.compile(r"(?<![\w-])(" + "|".join(sorted(_COLOR_OF, key=len, reverse=True)) + r")(?![\w-])")
_NUMBERS = {"un": 1, "une": 1, "a": 1, "an": 1, "one": 1, "deux": 2, "two": 2, "trois": 3, "three": 3, "quatre": 4,
            "four": 4, "cinq": 5, "five": 5, "six": 6, "sept": 7, "seven": 7, "huit": 8, "eight": 8, "neuf": 9,
            "nine": 9, "dix": 10, "ten": 10, "des": 3, "quelques": 3, "plusieurs": 3, "some": 3, "several": 3,
            "beaucoup": 5, "plein": 5, "lots": 5, "many": 5}  # fmt: skip
_NUM_BEFORE = re.compile(r"(?:(\d{1,2})|(" + "|".join(_NUMBERS) + r"))(?:\s+(?:de|d'|of))?\s+(?:petit\w*\s+|grand\w*\s+|"
                         r"jolie?s?\s+|little\s+|small\s+|big\s+)?$")  # fmt: skip


def color_key(word) -> str | None:
    w = fold(word).strip()
    if w in PALETTE:
        return w
    if w == "gray":
        return "grey"
    return _COLOR_OF.get(w)


def kind_of(word) -> str | None:
    """A primitive for a word the model or the user wrote (« mouton », « Sheep », « house », « star_shape »)."""
    w = fold(word).strip().replace("_", " ") if word else ""
    if not w:
        return None
    k = str(word).strip().lower()
    if k in L.PRIMS:
        return k
    if k in _KIND_ALIASES:
        return _KIND_ALIASES[k]
    if w in _KIND_OF:
        return _KIND_OF[w]
    if w.endswith("s") and w[:-1] in _KIND_OF:
        return _KIND_OF[w[:-1]]
    return None


_POSSESSIVE = re.compile(r"(?:\b(?:ma|mon|mes|ta|ton|tes|sa|son|ses|notre|nos|votre|vos|leur|leurs|my|our|your|his|"
                         r"her|their)\s+(?:petite?s?\s+)?|\b(?:pour|for)\s+(?:les\s+|des\s+|un\s+|une\s+|a\s+)?|"
                         r"\bdessins?\s+d'|\bdrawings?\s+(?:by|for)\s+(?:a\s+)?|\bd'|\bkids?'?\s*)$")  # fmt: skip


def _not_a_thing(kind: str, word: str, before: str, after: str) -> bool:
    """« pour l'anniversaire de ma fille », « un dessin d'enfant », « en train de », « car il » : no thing to draw."""
    if kind in ("child", "person") and _POSSESSIVE.search(before):
        return True
    if word == "train" and re.search(r"\ben\s+$", before):
        return True
    if word == "car" and re.match(r"\s+(?:je|j'|il|elle|on|nous|vous|ils|elles|c'|ce|ca|tu)\b", after) and not \
            re.search(r"\b(?:a|the|my|our|your|this|that|one|" + "|".join(_COLOR_OF) + r")\s+$", before):  # fmt: skip
        return True
    return False


def named(text: str) -> list[dict]:
    """The things the user's words name, in order: [{kind, count, color, word}] (« trois ballons rouges » →
    balloon × 3 red). A colour right after (FR) or right before (EN) the word is its colour."""
    t = fold(_TEXT_QUOTED.sub(" ", text or ""))  # the words of a logo's name are its text, not things to draw
    out: list[dict] = []
    seen: dict[str, dict] = {}
    for m in _WORD_RX.finditer(t):
        word = m.group(1)
        k = _KIND_OF[word]
        # a window around the word, never the whole prefix (a slice and a search per match: quadratic on 24 000 chars)
        before, after = t[max(0, m.start() - 60): m.start()], t[m.end(): m.end() + 40]
        if _not_a_thing(k, word, before[-30:], after[:14]):
            continue
        n = 1
        nb = _NUM_BEFORE.search(before[-40:])
        if nb:
            n = int(nb.group(1)) if nb.group(1) else _NUMBERS[nb.group(2)]
        elif word.endswith(("s", "x")) and word not in ("ours", "bus", "fils", "gris", "rocks") and \
                L.PRIMS[k].fr_plural != L.PRIMS[k].fr and fold(L.PRIMS[k].fr) != word:  # fmt: skip
            n = 3
        n = max(1, min(n, 8))
        color = None
        ca = re.match(r"\s+(?:tout\s+|toute\s+|bien\s+)?(\w+)", after)
        if ca and _COLOR_OF.get(ca.group(1)):
            color = _COLOR_OF[ca.group(1)]
        cb = re.search(r"(\w+)\s+$", before)
        if not color and cb and _COLOR_OF.get(cb.group(1)) and not re.search(r"\b(?:en|in)\s+\w+\s+$", before):
            color = _COLOR_OF[cb.group(1)]
        if k in seen:
            if color and not seen[k]["color"]:
                seen[k]["color"] = color
            continue
        it = {"kind": k, "count": n, "color": color, "word": word}
        seen[k] = it
        out.append(it)
    return out


# scene words: the background, the ground, and the things a theme brings (« une ferme », « l'anniversaire »)
_THEMES = (
    (r"\b(?:la\s+nuit|de\s+nuit|nocturne|night|at\s+night|ciel\s+etoile|starry|nuit)\b", {"background": "night"}),
    (r"\b(?:coucher\s+d[eu]\s+soleil|couchant|lever\s+d[eu]\s+soleil|sunset|sunrise|crepuscule)\b", {"background": "sunset"}),
    (r"\b(?:espace|cosmos|space|outer\s+space|galaxie|galaxy|planetes?)\b", {"background": "space", "ground": "none"}),
    (r"\b(?:mer|ocean|sea|plage|beach|bord\s+de\s+mer|seaside)\b", {"background": "sea", "ground": "water"}),
    (r"\b(?:neige|neigeu\w*|enneige\w*|hiver|snow\w*|winter)\b", {"background": "snow", "ground": "snow"}),
    (r"\b(?:route|road|rue|street)\b", {"ground": "road"}),
    (r"\b(?:desert|sable|sand)\b", {"ground": "sand"}),
)  # fmt: skip
_BRINGS = (
    (r"\b(?:anniversaire|birthday)\b", [("cake", 1), ("balloon", 3), ("gift", 1)]),
    (r"\b(?:noel|christmas|xmas)\b", [("pine", 1), ("star", 3), ("gift", 2)]),
    (r"\b(?:ferme|farm)\b", [("house", 1), ("fence", 1)]),
    (r"\b(?:jardin|garden)\b", [("flower", 3), ("bush", 1)]),
    (r"\b(?:champ\s+de\s+fleurs|prairie|meadow|pre)\b", [("flower", 3)]),
    (r"\b(?:foret|forest|bois|woods)\b", [("tree", 3), ("pine", 2)]),
    (r"\b(?:parc|park)\b", [("tree", 2), ("bush", 1), ("flower", 2)]),
    (r"\b(?:printemps|spring)\b", [("flower", 3), ("butterfly", 1), ("tree", 1), ("sun", 1)]),
    (r"\b(?:camping)\b", [("tent", 1), ("pine", 2)]),
    (r"\b(?:paysage|landscape|campagne|countryside)\b", [("hill", 1), ("tree", 1)]),
)  # fmt: skip
_TEXT_QUOTED = re.compile(r"[«\"“]\s*([^»\"”]{1,40}?)\s*[»\"”]")
_TEXT_NAMED = re.compile(r"\b(?:le\s+nom|le\s+mot|le\s+texte|the\s+(?:name|word|text))\s+([A-Z][\w' -]{0,30}?)\s*(?:$|[,.;!?])")


def text_in(text: str) -> str:
    m = _TEXT_QUOTED.search(text or "") or _TEXT_NAMED.search(text or "")
    return " ".join(m.group(1).split())[:MAX_TEXT] if m else ""


def theme_of(text: str) -> dict:
    t = fold(text)
    out: dict = {}
    for rx, got in _THEMES:
        if re.search(rx, t):
            for k, v in got.items():
                out.setdefault(k, v)
    return out


# ---------------------------------------------------------------- layout: where things go

_GROUND_SLOTS = (50, 76, 24, 90, 10, 63, 37, 84, 16, 70, 30)
_SKY_SPOTS = {
    "sun": [(82, 14)], "moon": [(82, 14)],
    "cloud": [(20, 13), (52, 9), (68, 20), (36, 22)],
    "star": [(12, 8), (30, 16), (46, 6), (60, 14), (72, 26), (90, 30), (22, 30), (40, 34)],
    "bird": [(30, 18), (38, 13), (44, 20), (24, 24)],
    "balloon": [(36, 44), (48, 40), (60, 44), (28, 46), (70, 46), (42, 38)],
    "plane": [(28, 16)], "kite": [(26, 24)], "rocket": [(50, 30)], "rainbow": [(50, 56)],
    "butterfly": [(66, 36), (34, 34), (78, 40)], "bee": [(60, 40), (40, 38)],
    "bird_mascot": [(50, 30)],
}  # fmt: skip


def _scene_defaults(kinds: set[str], text: str = "") -> tuple[str, str]:
    th = theme_of(text)
    shapes = {"circle", "ellipse", "rect", "roundrect", "triangle", "line", "arrow", "text", "flow_box",
              "bird_mascot", "map_pin", "heart", "star", "book"}  # fmt: skip
    if kinds and kinds <= shapes and "background" not in th:
        return "white", "none"
    bg = th.get("background", "day")
    ground = th.get("ground") or {"sea": "water", "snow": "snow", "space": "none"}.get(bg, "grass")
    if bg == "night" and th.get("ground"):
        ground = th["ground"]
    return bg, ground


def layout(wanted: list[dict], background: str, ground: str, occupied: list[dict] | None = None) -> list[dict]:
    """Items for ``wanted`` [{kind, count, color}], placed by kind: the first thing on the ground in front at the
    centre, the others along the horizon left and right, the sky things in their usual spots."""
    items: list[dict] = []
    used = list(occupied or [])
    slot = 0
    used_slots = {round(i["x"]) for i in used if L.PRIMS.get(i["kind"]) and L.PRIMS[i["kind"]].zone != "sky"}
    sky_used: dict[str, int] = {}
    for it in used:
        if L.PRIMS.get(it["kind"]) and L.PRIMS[it["kind"]].zone == "sky":
            sky_used[it["kind"]] = sky_used.get(it["kind"], 0) + 1
    main_done = any(L.PRIMS.get(i["kind"]) and L.PRIMS[i["kind"]].zone != "sky" for i in used)
    shapes_only = all(L.PRIMS[w["kind"]].zone == "any" or w["kind"] == "bird_mascot" for w in wanted) and \
        background in ("white", "paper") and not occupied  # fmt: skip
    if shapes_only:
        return _logo_layout(wanted)
    for w in wanted:
        k, p = w["kind"], L.PRIMS[w["kind"]]
        for j in range(w.get("count", 1)):
            it: dict = {"kind": k, "size": p.size}
            if w.get("color"):
                it["color"] = w["color"]
            if k in _SKY_SPOTS or p.zone == "sky":
                spots = _SKY_SPOTS.get(k) or [(30 + 15 * j, 20)]
                n = sky_used.get(k, 0)
                x, y = spots[n % len(spots)]
                if n >= len(spots):
                    x, y = (x + 7 * (n // len(spots))) % 96 + 2, y + 3
                sky_used[k] = n + 1
                if k == "moon" and background not in ("night", "space"):
                    pass
                if k == "sun" and background == "sunset":
                    y = 44
                if k == "rocket" and background == "space":
                    y = 36
                it.update(x=x, y=y)
                if k == "rainbow":
                    it.update(y=HORIZON + 1, layer=0)
            elif p.zone == "water" and ground == "water":
                x = (50, 72, 28, 86, 14)[(j + slot) % 5]
                it.update(x=x, y=66 if k == "fish" else 61)
                if k == "boat":
                    it["y"] = 62
                slot += 1
            else:
                while True:
                    x = _GROUND_SLOTS[slot % len(_GROUND_SLOTS)]
                    slot += 1
                    if x not in used_slots or slot > len(_GROUND_SLOTS):
                        break
                used_slots.add(x)
                front = not main_done
                main_done = True
                big = p.size * (1.25 if front else 0.95)
                if front and set(p.tags) & {"animal", "person", "vehicle"}:
                    big = max(big, 24.0)
                if p.zone == "water":
                    y = 66
                elif k in ("mountain", "hill"):
                    y, big = HORIZON + 0.5, p.size
                elif k in ("tree", "pine", "palm", "house", "castle", "school") and not front:
                    y = HORIZON + 4
                else:
                    y = 68 if front else HORIZON + 7 + (j % 2) * 3
                it.update(x=x, y=y, size=round(big, 1))
                if x > 55 and k in _FACING and not front:
                    it["flip"] = True
            items.append(it)
    return items


_FACING = {"sheep", "cow", "horse", "rabbit", "bird_perched", "duck", "car", "bus", "bike", "train"}


def _logo_layout(wanted: list[dict]) -> list[dict]:
    out: list[dict] = []
    symbols = [w for w in wanted if w["kind"] != "text"]
    n = sum(w.get("count", 1) for w in symbols)
    xs = [50] if n <= 1 else [50 - 18 * (n - 1) / 2 + 18 * i for i in range(n)]
    i = 0
    for w in symbols:
        for _ in range(w.get("count", 1)):
            size = 30 if n == 1 else max(10, 30 - 4 * n)
            cy = 33 if any(v["kind"] == "text" for v in wanted) else 37
            # a shape standing on its base (a bird, a house) is placed by its feet: lowered so that its middle, not its
            # feet, sits at ``cy`` (review 02/12/2026: the logo's bird floated far above its name)
            base = L.PRIMS[w["kind"]].anchor != "center"
            it = {"kind": w["kind"], "x": round(xs[i], 1), "y": round(cy + (0.45 * size if base else 0), 1),
                  "size": size}
            if w.get("color"):
                it["color"] = w["color"]
            out.append(it)
            i += 1
    for w in wanted:
        if w["kind"] == "text":
            out.append({"kind": "text", "x": 50, "y": 62, "size": 10, "text": w.get("text") or "", "color": w.get("color")
                        or "black"})
    return out


# ---------------------------------------------------------------- the scene: validation and normalisation


def _num(v, lo: float, hi: float, default: float) -> float:
    try:
        f = float(v)
    except (TypeError, ValueError):
        return default
    if f != f:  # NaN
        return default
    return round(max(lo, min(hi, f)), 1)


_CTRL = re.compile(r"[\x00-\x1f\x7f<>]")


def clean_text(v, limit: int) -> str:
    """A label or a title: one line, no markup characters, at most ``limit`` characters."""
    if not isinstance(v, (str, int, float)) or isinstance(v, bool):
        return ""
    s = _CTRL.sub(" ", str(v))
    return " ".join(s.split())[:limit].strip()


def normalize(scene, *, subject: str = "", lang: str = "fr") -> tuple[dict | None, list[str]]:
    """(the checked scene, the kinds dropped). None when nothing drawable is left. Never raises."""
    dropped: list[str] = []
    if not isinstance(scene, dict):
        return None, dropped
    raw_items = scene.get("items")
    if not isinstance(raw_items, list):
        return None, dropped
    bg = str(scene.get("background") or "").strip().lower()
    ground = str(scene.get("ground") or "").strip().lower()
    style = str(scene.get("style") or "flat").strip().lower()
    items: list[dict] = []
    seen: set[tuple] = set()
    for raw in raw_items[: MAX_ITEMS * 2]:
        if not isinstance(raw, dict):
            continue
        name = raw.get("kind")
        k = kind_of(name) if isinstance(name, str) else None
        if k is None:
            if isinstance(name, str) and name.strip():
                dropped.append(clean_text(name, 30))
            continue
        if k == "road":
            ground = "road"
            continue
        p = L.PRIMS[k]
        it: dict = {"kind": k, "x": _num(raw.get("x"), 0, W, 50), "y": _num(raw.get("y"), 0, H, HORIZON),
                    "size": _num(raw.get("size"), 3, 80, p.size)}  # fmt: skip
        c = color_key(raw.get("color")) if raw.get("color") else None
        if c and (p.color or k == "text"):
            it["color"] = c
        if raw.get("flip") is True:
            it["flip"] = True
        rot = _num(raw.get("rotate"), -180, 180, 0)
        if rot:
            it["rotate"] = rot
        layer = int(_num(raw.get("layer"), 0, 3, 1))
        if layer != 1:
            it["layer"] = layer
        lab = clean_text(raw.get("label"), MAX_LABEL)
        if lab:
            it["label"] = lab
        if k in ("text", "flow_box", "sign"):
            tx = clean_text(raw.get("text") or (raw.get("label") if k == "text" else ""), MAX_TEXT)
            if tx:
                it["text"] = tx
                if k == "text":
                    it.pop("label", None)
            elif k == "text":
                continue
        key = (k, round(it["x"]), round(it["y"]), it.get("text", ""))
        if key in seen:
            continue
        seen.add(key)
        items.append(it)
        if len(items) >= MAX_ITEMS:
            break
    if not items:
        return None, dropped
    kinds = {i["kind"] for i in items}
    dbg, dground = _scene_defaults(kinds, subject)
    if bg not in BACKGROUNDS:
        bg = dbg
    if ground not in GROUNDS:
        ground = dground if bg == dbg else {"sea": "water", "snow": "snow", "space": "none", "white": "none",
                                             "paper": "none"}.get(bg, "grass")  # fmt: skip
    if bg == "space":
        ground = "none" if ground in ("grass", "sand", "road") else ground
    for it in items:
        _place(it, ground)
    items.sort(key=lambda i: (i.get("layer", 1), 0 if L.PRIMS[i["kind"]].zone == "sky" else 1, i["y"]))
    title = clean_text(scene.get("title"), MAX_TITLE) or clean_text(subject, MAX_TITLE) or \
        (_title_from(items, lang))  # fmt: skip
    out = {"title": title, "background": bg, "ground": ground, "items": items}
    if style in STYLES and style != "flat":
        out["style"] = style
    return out, dropped


_FLYING = {"sun", "moon", "cloud", "bird", "plane", "star", "rainbow", "kite", "butterfly", "bee"}
_SIZE_CAP = {"mountain": 46.0, "hill": 36.0, "rainbow": 40.0, "sun": 26.0, "moon": 24.0, "cloud": 22.0, "star": 14.0}


def _place(it: dict, ground: str) -> None:
    """Ground things stand on the ground (never in the sky), sky things stay in the sky (the sun and the moon above
    the horizon), scenery keeps a size that leaves the sky visible, and every shape stays on the canvas (a heart at
    y = 70 is lifted until it is whole; a word is shrunk until it fits). Live 02/12/2026: the model's few misplaced
    shapes were all of these kinds (docs/measures/drawing-2026-12-02.md)."""
    k, p = it["kind"], L.PRIMS[it["kind"]]
    it["size"] = min(it["size"], _SIZE_CAP.get(k, 80.0))
    if k in ("sun", "moon") and it["y"] > HORIZON - 8:
        it["y"] = 14.0
    elif k in _FLYING and k != "rainbow" and ground != "none" and it["y"] > HORIZON - 4:
        it["y"] = 22.0
    if k in L.GROUND_KINDS and ground != "none" and it["y"] < HORIZON:
        it["y"] = HORIZON + (0.5 if k in ("mountain", "hill") else 6)
    if p.zone == "water" and ground == "water" and it["y"] < HORIZON:
        it["y"] = 62.0
    if k == "text":
        n = max(1, len(it.get("text", "")))
        width = 0.55 * 0.9 * it["size"] * n  # the rendered word, in scene units (font-size = 0.9 × size)
        if width > W - 6:
            it["size"] = round(max(3.0, it["size"] * (W - 6) / width), 1)
            width = W - 6
        it["x"] = round(min(max(it["x"], width / 2 + 3), W - width / 2 - 3), 1)
        it["y"] = round(min(max(it["y"], it["size"] * 0.5 + 1), H - it["size"] * 0.3 - 1), 1)
        return
    half_w = it["size"] * p.width / 2
    margin = min(half_w * 0.6, W / 2)  # a wide thing may leave the frame a little (a river, a hill), never whole
    it["x"] = round(min(max(it["x"], margin), W - margin), 1)
    if p.anchor == "center":
        it["y"] = round(min(max(it["y"], it["size"] * 0.45), H - it["size"] * 0.45), 1)
    else:
        it["y"] = round(min(max(it["y"], it["size"] * 0.9), H), 1)


def _title_from(items: list[dict], lang: str) -> str:
    names = []
    for it in items:
        p = L.PRIMS[it["kind"]]
        n = (p.fr if lang != "en" else p.en)
        if it["kind"] != "text" and n not in names:
            names.append(n)
        if len(names) == 3:
            break
    return (", ".join(names) or ("Dessin" if lang != "en" else "Drawing"))[:MAX_TITLE].capitalize()


def main_index(scene: dict) -> int:
    """The drawing's subject: the first thing standing on the ground that is not scenery, else the first item."""
    items = scene.get("items") or []
    scenery = {"tree", "pine", "palm", "bush", "grass_tuft", "mountain", "hill", "river", "lake", "rock", "fence",
               "flower", "tulip", "cloud", "star", "rainbow", "text"}  # fmt: skip
    best = None
    for i, it in enumerate(items):
        if it["kind"] in scenery:
            continue
        if best is None or (it["y"] > items[best]["y"] and L.PRIMS[it["kind"]].zone != "sky"):
            best = i
    return best if best is not None else 0


# ---------------------------------------------------------------- composition from the user's words (rules)


def compose_rules(text: str, *, lang: str = "fr", title: str = "", style: str = "") -> dict | None:
    """A scene from the user's own words alone: the things named (with their numbers and colours), the theme's
    background, ground and usual companions. None when the words name nothing Bird draws."""
    wanted = named(text)
    tx = text_in(text)
    th = theme_of(text)
    tf = fold(text)
    have = {w["kind"] for w in wanted}
    for rx, things in _BRINGS:
        if re.search(rx, tf):
            for k, n in things:
                if k not in have:
                    wanted.append({"kind": k, "count": n, "color": None})
                    have.add(k)
    logo = bool(re.search(r"\b(?:logo|logos|embleme|icone|icon|badge)\b", tf))
    if tx and (logo or not wanted):
        wanted.append({"kind": "text", "count": 1, "color": None, "text": tx})
    if not wanted:
        return None
    if re.search(r"\b(?:coucou|salue|saluer|wave|waving|fait\s+signe)\b", tf):
        for w in wanted:
            if w["kind"] in ("person", "child"):
                w["kind"] += "_wave"
    if any(w["kind"] == "bird_perched" for w in wanted) and logo:
        for w in wanted:
            if w["kind"] == "bird_perched":
                w["kind"] = "bird_perched"
    kinds = {w["kind"] for w in wanted}
    bg, ground = _scene_defaults(kinds, text)
    if logo:
        bg, ground = "white", "none"
    if "moon" in kinds and "background" not in th:
        bg = "night"
    if "rocket" in kinds and "background" not in th:
        bg, ground = "space", "none"
    if kinds & {"fish", "boat"} and ground not in ("water",) and "lake" not in kinds and "river" not in kinds:
        if "background" not in th:
            bg, ground = "sea", "water"
    flat = logo or (bg in ("white", "paper") and ground == "none")
    items = _logo_layout(wanted) if flat else layout(wanted, bg, ground)
    if "lake" in kinds and "fish" in kinds:
        lake = next(i for i in items if i["kind"] == "lake")
        lake.update(x=50.0, y=68.0, size=26.0)
        for n, i in enumerate(i for i in items if i["kind"] == "fish"):
            i.update(x=44.0 + 12 * n, y=round(68 - 0.14 * 26, 1), size=7.0, layer=2)
    if bg == "night" and "moon" not in kinds and not logo:
        items.append({"kind": "moon", "x": 82, "y": 14, "size": 14})
        items += [{"kind": "star", "x": x, "y": y, "size": 4} for x, y in ((14, 10), (32, 18), (56, 8), (66, 24))]
    if bg in ("day", "sea") and not logo and not any(L.PRIMS[i["kind"]].zone == "sky" for i in items):
        items.append({"kind": "cloud", "x": 22, "y": 14, "size": 12})  # an empty sky reads unfinished
    if bg == "space" and "star" not in kinds:
        items += [{"kind": "star", "x": x, "y": y, "size": 4} for x, y in ((14, 12), (80, 20), (30, 60), (86, 58))]
    scene = {"title": title or _subject_title(text, lang), "background": bg, "ground": ground, "items": items}
    if style in STYLES and style != "flat":
        scene["style"] = style
    out, _ = normalize(scene, subject=text, lang=lang)
    return out


_ASK_HEAD = re.compile(
    r"^\s*(?:(?:peux[- ]tu|pourrais[- ]tu|tu\s+peux|can\s+you|could\s+you|please|s'il\s+te\s+pla[iî]t)\s+)?"
    r"(?:(?:me\s+|nous\s+)?(?:dessine[rz]?|fai[st]|faire|cr[ée]e[rz]?|illustre[rz]?|esquisse[rz]?|croque[rz]?|"
    r"gribouille[rz]?|draw|make|sketch|doodle|illustrate|create)(?:[- ]moi|[- ]nous)?\s+)?"
    r"(?:(?:un|une|le|la|les|a|an|the|mon|ma|me)\s+)?(?:(?:petit|joli|simple|beau|little|small|simple|nice)\s+)?"
    r"(?:(?:dessin|croquis|illustration|esquisse|drawing|sketch|doodle|picture)\s+(?:simple\s+)?(?:de\s+|d'|du\s+|des\s+|of\s+)?)?"
    r"(?:(?:la|le|les|l'|un|une|a|an|the)\s+)?",
    re.I,
)  # fmt: skip


def _subject_title(text: str, lang: str) -> str:
    s = _ASK_HEAD.sub("", " ".join((text or "").split()), count=1).strip(" .!?:;")
    s = s[:1].upper() + s[1:] if s else ("Dessin" if lang != "en" else "Drawing")
    return clean_text(s, MAX_TITLE)


_GENERIC = set("""quelque chose truc n'importe quoi joli jolie jolis beau belle beaux mignon mignonne mignons petit petite
petits petites grand grande gros grosse simple simples rigolo rigolote drole amusant amusante colore coloree colores
dessin dessins image images scene scenes illustration illustrations croquis esquisse gribouillage coloriage coloriages
carte cartes card cards motif motifs decor decoration fond affiche poster page pages theme idee surprise souvenir
pour sur avec en de du des d' a au aux something anything thing nice pretty cute beautiful lovely funny happy
little small big colorful colourful picture pictures drawing drawings sketch doodle scene illustration card cards
poster page theme idea for about with of in on""".split())  # fmt: skip


def unknown_subject(text: str) -> str:
    """The word naming what the user asks to draw when Bird has no shape for it (« un dragon », « la tour Eiffel »,
    « a unicorn »), else ''. The composer's kinds are an enum: asked for a dragon, it can only answer with other
    shapes (live 02/12/2026: « un dragon » → a cloud, a sun and a bird titled « Un dragon »; « une pizza » → a cake),
    a drawing that would claim what it does not show. A request that names a thing Bird draws, a theme
    (« l'anniversaire », « la nuit ») or a logo's words, or only generic words (« quelque chose de joli »), is no such
    request."""
    t = fold(text or "")
    if named(text) or theme_of(text) or any(re.search(rx, t) for rx, _ in _BRINGS) or text_in(text):
        return ""
    rest = fold(_ASK_HEAD.sub("", " ".join((text or "").split()), count=1))
    rest = re.split(r"\b(?:pour|for|to|a|as)\b", rest)[0]  # « pour la fête des mères », « for my mum »: who, not what
    for w in re.findall(r"[a-z][a-z'-]*", rest):
        w = w.strip("'-")
        if len(w) < 3 or w in _GENERIC or w in _NUMBERS or color_key(w) or (w.endswith("s") and w[:-1] in _GENERIC):
            continue
        return w[:30]
    return ""


def anchor(scene: dict, text: str, lang: str = "fr") -> tuple[dict, list[str]]:
    """The anchoring guard: each thing the request names explicitly is in the drawing (« un mouton » → a sheep).
    The missing ones are added by the harness at their usual place; never a thing the words do not name."""
    have = {i["kind"] for i in scene["items"]}
    want = [w for w in named(text) if not ({w["kind"]} & have) and not _covered(w["kind"], have)]
    if not want:
        return scene, []
    room = MAX_ITEMS - len(scene["items"])
    if room <= 0:
        return scene, []
    extra = layout(want, scene["background"], scene["ground"], occupied=scene["items"])[:room]
    out, _ = normalize({**scene, "items": scene["items"] + extra}, lang=lang)
    return (out or scene), [w["kind"] for w in want]


def _covered(kind: str, have: set[str]) -> bool:
    twins = ({"person", "person_wave", "person_sit"}, {"child", "child_wave"}, {"bird", "bird_perched", "bird_mascot"},
             {"star"}, {"flower", "tulip"}, {"tree", "pine", "palm"}, {"car", "bus"})  # fmt: skip
    return any(kind in g and have & g for g in twins)


# ---------------------------------------------------------------- edits: the words, then the operations


_ADD = r"(?:ajoute[rsz]?|rajoute[rsz]?|mets?(?:-y)?|place[rsz]?|add|put|place|include|insert)"
_DEL = r"(?:enl[eè]ve[rsz]?|retire[rsz]?|supprime[rsz]?|efface[rsz]?|ote[rsz]?|remove|delete|erase|take\s+(?:out|away)|get\s+rid\s+of)"
_BIG = r"(?:plus\s+grand\w*|plus\s+gros\w*|agrandi\w*|grossi\w*|bigger|larger|enlarge|make\s+(?:it|them|\w+)\s+bigger)"
_SMALL = r"(?:plus\s+petit\w*|r[ée]tr[ée]ci\w*|rapetiss\w*|smaller|shrink|tiny|make\s+(?:it|them|\w+)\s+smaller)"
_FLIP = r"(?:retourne\w*|inverse\w*|tourne[rz]?\s+(?:le|la|les|l')?\s*\w*\s*(?:dans\s+l'autre\s+sens|de\s+l'autre\s+c[ôo]t[ée])|" \
        r"miroir|flip\w*|mirror\w*|turn\s+(?:it|\w+)\s+around|face\s+(?:the\s+)?other\s+way)"
_LEFT = r"(?:[àa]\s+gauche|vers\s+la\s+gauche|to\s+the\s+left|on\s+the\s+left|left)"
_RIGHT = r"(?:[àa]\s+droite|vers\s+la\s+droite|to\s+the\s+right|on\s+the\s+right|right)"
_UP = r"(?:en\s+haut|plus\s+haut|vers\s+le\s+haut|higher|up|at\s+the\s+top)"
_DOWN = r"(?:en\s+bas|plus\s+bas|vers\s+le\s+bas|lower|down|at\s+the\s+bottom)"
_FILLER = re.compile(
    r"\b(?:et|and|puis|then|aussi|also|stp|svp|s'il\s+te\s+pla[iî]t|please|merci|maintenant|now|un\s+peu|a\s+bit|"
    r"bit|encore|again|plus|more|tout|toute|tous|toutes|all|le|la|les|l'|un|une|des|du|de|d'|en|au|aux|a|an|the|"
    r"it|them|ca|cela|ceci|this|that|y|-y|-le|-la|-les|-en|le\s+dessin|la\s+scene|the\s+drawing|the\s+picture|"
    r"dessin|scene|drawing|picture|image|me|moi|fais|fait|faire|make|rends|rend|mets|met|put|peux-tu|can\s+you|"
    r"its|son|sa|ses|leur|leurs|their|il|elle|ils|elles|is|be|qu'il|qu'elle|soit|on|in|dans|to|of|with|avec|"
    r"couleur|color|colour|passe|turn|change|changer|modifie|devienne|devient|ok|oui|yes|bien|super|top|ah|oh|"
    r"version|ciel|sky|fond|background|paint|peins|colorie|transforme|deplace|bouge|move|vers|pousse)\b",
    re.I,
)  # fmt: skip
_BG_WORDS = (
    (r"\b(?:sc[eè]ne\s+de\s+nuit|de\s+nuit|la\s+nuit|nuit|night|nighttime|at\s+night|nocturne)\b", "night"),
    (r"\b(?:de\s+jour|le\s+jour|en\s+journ[ée]e|daytime|day|jour)\b", "day"),
    (r"\b(?:coucher\s+de\s+soleil|sunset|cr[ée]puscule)\b", "sunset"),
    (r"\b(?:sous\s+la\s+neige|en\s+hiver|enneig\w*|neige|snowy|snow|winter|hiver)\b", "snow"),
    (r"\b(?:dans\s+l'espace|espace|space)\b", "space"),
    (r"\b(?:au\s+bord\s+de\s+la\s+mer|[àa]\s+la\s+mer|mer|sea|ocean|plage|beach)\b", "sea"),
)  # fmt: skip


def edit_words(text: str) -> bool:
    """The words read as a change to a drawing (a hint: the router decides when it answers)."""
    t = fold(text)
    return bool(re.search(rf"\b(?:{_ADD}|{_DEL}|{_BIG}|{_SMALL}|{_FLIP})\b", t) or _COLOR_RX.search(t) and
                re.search(r"\b(?:en|mets|mettre|colorie|peins|rends|make|paint|color|colour|turn)\b", t) or
                any(re.search(rx, t) for rx, _ in _BG_WORDS) and re.search(r"\b(?:fais|passe|mets|make|turn|en|"
                                                                           r"version)\b", t))  # fmt: skip


def _target(clause: str, scene: dict) -> str:
    """The item a clause names (a kind in the scene, « tout »), or « main » (« le », « it », nothing named)."""
    if re.search(r"\b(?:tout|tous|toutes|everything|all)\b", clause):
        return "all"
    for w in named(clause):
        k = w["kind"]
        if any(i["kind"] == k for i in scene["items"]):
            return k
        for i in scene["items"]:
            if _covered(k, {i["kind"]}):
                return i["kind"]
    return "main"


def parse_edit(text: str, scene: dict | None) -> list[dict] | None:
    """The operations these words ask on ``scene``, or None when a part of them is not understood (the model then
    reads them). Each clause (« et », « , », « puis ») is one operation at most."""
    if not scene or not text or len(text) > 200:
        return None
    t = fold(" ".join(text.split())).strip(" .!?")
    t = re.sub(r"^(?:et\s+|and\s+|ok\s+|maintenant\s+|now\s+)", "", t)
    clauses = [c.strip() for c in re.split(r"\s*(?:,|;|\bpuis\b|\bthen\b|\bet\s+(?=(?:" + _ADD + r"|" + _DEL +
                                           r"|mets|rends|fais|make|turn)\b)|\band\s+(?=(?:" + _ADD + r"|" + _DEL +
                                           r"|make|turn)\b))\s*", t) if c.strip()]  # fmt: skip
    ops: list[dict] = []
    for c in clauses:
        got = _clause_ops(c, scene)
        if got is None:
            return None
        ops += got
    return ops or None


def _clause_ops(c: str, scene: dict) -> list[dict] | None:
    ops: list[dict] = []
    rest = c
    m = re.search(rf"\b{_DEL}\b", rest)
    if m:
        things = named(rest[m.end():])
        if not things:
            return None
        for w in things:
            ops.append({"op": "remove", "kind": w["kind"]})
        return ops if _understood(rest, things) else None
    m = re.search(rf"^(?:{_ADD})\b(?!\s+(?:en|in)\s)", rest)
    if m and named(rest[m.end():]):
        things = named(rest[m.end():])
        pos = _position(rest)
        for w in things:
            for _ in range(w["count"]):
                item = {"kind": w["kind"]}
                if w["color"]:
                    item["color"] = w["color"]
                if pos:
                    item.update(pos)
                ops.append({"op": "add", "item": item})
        return ops if _understood(rest, things, extra=_LEFT + "|" + _RIGHT + "|" + _UP + "|" + _DOWN) else None
    for rx, bg in _BG_WORDS:
        if re.search(rx, rest) and not named(re.sub(rx, " ", rest)):
            ops.append({"op": "background", "value": bg})
            rest = re.sub(rx, " ", rest)
            return ops if _understood(rest, []) else None
    tgt = _target(rest, scene)
    set_op: dict = {"op": "set", "target": tgt}
    col = _COLOR_RX.search(rest)
    if col:
        set_op["color"] = _COLOR_OF[col.group(1)]
    if re.search(rf"\b{_BIG}", rest):
        set_op["scale"] = 1.4
    elif re.search(rf"\b{_SMALL}", rest):
        set_op["scale"] = 0.7
    if re.search(rf"\b{_FLIP}", rest):
        set_op["flip"] = True
    pos = _position(rest)
    if pos and re.search(r"\b(?:deplace|bouge|mets|met|pousse|move|put|place|vers|to\s+the|plus)\b", rest):
        set_op.update({"move_" + k: v for k, v in pos.items()})
    if len(set_op) == 2:
        return None
    things = named(rest)
    ok = _understood(rest, things, extra=_BIG + "|" + _SMALL + "|" + _FLIP + "|" + _LEFT + "|" + _RIGHT + "|" + _UP +
                     "|" + _DOWN)  # fmt: skip
    return [set_op] if ok else None


def _position(c: str) -> dict:
    out = {}
    if re.search(rf"\b{_LEFT}\b", c):
        out["x"] = 18.0
    elif re.search(rf"\b{_RIGHT}\b", c):
        out["x"] = 82.0
    if re.search(rf"\b{_UP}\b", c):
        out["y"] = 14.0
    elif re.search(rf"\b{_DOWN}\b", c):
        out["y"] = 68.0
    return out


def _understood(c: str, things: list[dict], extra: str = "") -> bool:
    """Every word of the clause is an edit word, a filler, a number, a colour or one of the things named."""
    s = c
    for w in things:
        s = re.sub(rf"(?<![\w-]){re.escape(w['word'])}(?![\w-])", " ", s)
    s = re.sub(rf"\b(?:{_ADD}|{_DEL}|{_BIG}|{_SMALL}|{_FLIP}" + (f"|{extra}" if extra else "") + r")", " ", s)
    s = _COLOR_RX.sub(" ", s)
    s = re.sub(r"\b(?:\d+|" + "|".join(_NUMBERS) + r")\b", " ", s)
    s = _FILLER.sub(" ", s)
    s = re.sub(r"[-'’]", " ", s)
    s = _FILLER.sub(" ", s)
    return not re.search(r"\w{2,}", s)


def _match(scene: dict, target: str) -> list[int]:
    items = scene["items"]
    if target == "all":
        return [i for i, it in enumerate(items) if it["kind"] != "text"]
    if target in ("main", "", None):
        return [main_index(scene)] if items else []
    k = kind_of(target) or target
    idx = [i for i, it in enumerate(items) if it["kind"] == k or _covered(k, {it["kind"]})]
    if not idx and str(target).isdigit() and int(target) < len(items):
        idx = [int(target)]
    return idx


def apply_ops(scene: dict, ops: list, *, lang: str = "fr") -> tuple[dict | None, list[str]]:
    """The scene with ``ops`` applied (each checked; an op on nothing is skipped), normalised. (None, notes) when
    no op changed anything."""
    s = json.loads(json.dumps(scene))
    notes: list[str] = []
    changed = False
    for op in (ops or [])[:8]:
        if not isinstance(op, dict):
            continue
        kind = op.get("op")
        if kind == "add":
            item = op.get("item") if isinstance(op.get("item"), dict) else {k: v for k, v in op.items() if k != "op"}
            # live 02/12/2026: the model sometimes names the shape in « value » ({"op":"add","value":"tree"})
            name = item.get("kind") if isinstance(item.get("kind"), str) else item.get("value")
            k = kind_of(name) if isinstance(name, str) else None
            if k is None or k == "road":
                if k == "road":
                    s["ground"], changed = "road", True
                else:
                    notes.append(clean_text(name, 30))
                continue
            placed = layout([{"kind": k, "count": 1, "color": color_key(item.get("color"))}], s["background"],
                            s["ground"], occupied=s["items"])[0]  # fmt: skip
            for key in ("x", "y", "size"):
                if isinstance(item.get(key), (int, float)) and not isinstance(item.get(key), bool):
                    placed[key] = item[key]
            if "x" in item and "y" not in item and L.PRIMS[k].zone != "sky":
                placed["y"] = HORIZON + 6
            for key in ("label", "text", "flip"):
                if item.get(key):
                    placed[key] = item[key]
            s["items"].append(placed)
            changed = True
        elif kind == "remove":
            idx = _match(s, str(op.get("kind") or op.get("target") or ""))
            if idx:
                s["items"] = [it for i, it in enumerate(s["items"]) if i not in set(idx)]
                changed = True
        elif kind == "set":
            tgt = str(op.get("target") or op.get("kind") or "main")
            if tgt not in ("main", "all") and not tgt.isdigit() and kind_of(tgt) is None:
                tgt = str(op.get("value") or op.get("kind") or "main")  # « target: items, value: sun »: the sun
            idx = _match(s, tgt)
            for i in idx:
                it = s["items"][i]
                c = color_key(op.get("color")) if op.get("color") else None
                if c:
                    it["color"], changed = c, True
                sc = op.get("scale")
                if isinstance(sc, (int, float)) and not isinstance(sc, bool) and sc > 0:
                    it["size"], changed = round(max(3.0, min(80.0, it["size"] * min(3.0, max(0.3, sc)))), 1), True
                if isinstance(op.get("size"), (int, float)) and not isinstance(op.get("size"), bool):
                    it["size"], changed = float(op["size"]), True
                if op.get("flip") is True:
                    it["flip"], changed = not it.get("flip", False), True
                for key in ("x", "y"):
                    v = op.get(key, op.get("move_" + key))
                    if isinstance(v, (int, float)) and not isinstance(v, bool):
                        it[key], changed = float(v), True
        elif kind == "background":
            v = str(op.get("value") or "").lower()
            if v in BACKGROUNDS and v != s["background"]:
                s["background"], changed = v, True
                if v == "night" and not any(i["kind"] == "moon" for i in s["items"]):
                    s["items"] = [i for i in s["items"] if i["kind"] != "sun"]
                    s["items"].append({"kind": "moon", "x": 82, "y": 14, "size": 14})
                    s["items"] += [{"kind": "star", "x": x, "y": y, "size": 4} for x, y in ((14, 10), (34, 18), (58, 8))]
                elif v in ("day", "sunset") and s["background"]:
                    s["items"] = [i for i in s["items"] if i["kind"] not in ("moon", "star") or i["size"] > 8]
                    if not any(i["kind"] == "sun" for i in s["items"]):
                        s["items"].append({"kind": "sun", "x": 82, "y": 14 if v == "day" else 46, "size": 18})
                if v == "sea":
                    s["ground"] = "water"
                elif v == "snow":
                    s["ground"] = "snow"
                elif v == "space":
                    s["ground"] = "none"
                elif s["ground"] in ("water", "snow", "none") and v in ("day", "night", "sunset") and \
                        scene.get("ground") in ("snow",):  # fmt: skip
                    s["ground"] = "grass"
        elif kind == "ground":
            v = str(op.get("value") or "").lower()
            if v in GROUNDS and v != s["ground"]:
                s["ground"], changed = v, True
        elif kind == "title":
            v = clean_text(op.get("value"), MAX_TITLE)
            if v and v != s.get("title"):
                s["title"], changed = v, True
    if not changed:
        return None, notes
    out, dropped = normalize(s, lang=lang)
    return out, notes + dropped


# ---------------------------------------------------------------- rendering: whitelisted SVG nodes

TAGS = ("svg", "g", "path", "circle", "ellipse", "rect", "line", "polygon", "text", "title", "desc")
ATTRS = ("class", "d", "cx", "cy", "r", "rx", "ry", "x", "y", "width", "height", "x1", "y1", "x2", "y2", "points",
         "transform", "stroke-width", "font-size", "text-anchor", "viewBox", "role", "focusable",
         "xmlns")  # fmt: skip
_UNDERLAY = {"s:main", "s:skin", "s:green", "s:black", "s:orange"}
OUTLINE_PX = 2.6  # the ink outline (both sides) in SVG units


def _f(v: float) -> str:
    s = f"{v:.1f}"
    s = s.rstrip("0").rstrip(".") if "." in s else s
    return "0" if s in ("-0", "") else s


def _shape(sh: tuple) -> list:
    t = sh[0]
    if t == "c":
        return ["circle", {"cx": _f(sh[1]), "cy": _f(sh[2]), "r": _f(sh[3])}]
    if t == "e":
        a = {"cx": _f(sh[1]), "cy": _f(sh[2]), "rx": _f(sh[3]), "ry": _f(sh[4])}
        if len(sh) > 5 and sh[5]:
            a["transform"] = f"rotate({_f(sh[5])} {_f(sh[1])} {_f(sh[2])})"
        return ["ellipse", a]
    if t == "r":
        a = {"x": _f(sh[1]), "y": _f(sh[2]), "width": _f(sh[3]), "height": _f(sh[4])}
        if len(sh) > 5 and sh[5]:
            a["rx"] = _f(sh[5])
        return ["rect", a]
    if t == "g":
        return ["polygon", {"points": " ".join(f"{_f(x)},{_f(y)}" for x, y in sh[1])}]
    if t == "pt":
        return ["path", {"d": sh[1], "transform": sh[2]}]
    return ["path", {"d": sh[1]}]


def _cls(c: str) -> str:
    return "m" if c == "main" else c


def _part_nodes(part: L.Part, scale: float) -> list:
    shapes = [_shape(s) for s in part.shapes]
    if part.cls.startswith("s:"):
        color = _cls(part.cls[2:])
        out = []
        if part.cls in _UNDERLAY:
            w = part.width + OUTLINE_PX / max(scale, 0.01)
            out.append(["g", {"class": "dr-su", "stroke-width": _f(w)}, *[list(x) for x in shapes]])
        out.append(["g", {"class": f"dr-s-{color}", "stroke-width": _f(part.width)}, *shapes])
        return out
    if part.cls in L.OVERLAYS:
        return [["g", {"class": f"dr-{part.cls}"}, *shapes]] if len(shapes) > 1 else \
            [[shapes[0][0], {**shapes[0][1], "class": f"dr-{part.cls}"}]]  # fmt: skip
    color = _cls(part.cls)
    if not part.outline:
        return [["g", {"class": f"dr-f-{color}"}, *shapes]] if len(shapes) > 1 else \
            [[shapes[0][0], {**shapes[0][1], "class": f"dr-f-{color}"}]]  # fmt: skip
    if len(shapes) == 1:
        return [[shapes[0][0], {**shapes[0][1], "class": f"dr-f-{color} dr-o"}]]
    # one silhouette: the shapes drawn twice, an ink underlay then the fill; the underlay is not sent (it would double
    # the card's weight): the class « dr-u » asks for it, added by ``to_svg`` and by the browser (draw.js expand)
    return [["g", {"class": f"dr-f-{color} dr-u"}, *shapes]]


_STARS_BG = ((60, 40), (150, 90), (230, 30), (330, 70), (420, 25), (520, 80), (610, 40), (700, 95), (760, 30),
             (110, 170), (290, 150), (470, 160), (650, 180), (40, 250), (560, 240), (740, 230))  # fmt: skip


def _background(bg: str, ground: str) -> list:
    out: list = [["rect", {"class": f"dr-sky-{bg}", "x": "0", "y": "0", "width": "800", "height": "600"}]]
    if bg == "sunset":
        out.append(["rect", {"class": "dr-sky-sunset2", "x": "0", "y": "250", "width": "800", "height": "200"}])
        out.append(["circle", {"class": "dr-glow", "cx": "400", "cy": "440", "r": "120"}])
    elif bg in ("night", "space"):
        out.append(["g", {"class": "dr-twinkle"}, *[["circle", {"cx": str(x), "cy": str(y), "r": "2.2" if i % 3 else "3"}]
                                                    for i, (x, y) in enumerate(_STARS_BG)]])  # fmt: skip
    elif bg == "day":
        out.append(["rect", {"class": "dr-sky-haze", "x": "0", "y": "300", "width": "800", "height": "140"}])
    hz = HORIZON * PX
    if ground == "grass":
        out.append(["path", {"class": "dr-gr-grass", "d": f"M0 {_f(hz)} Q 200 {_f(hz - 16)} 400 {_f(hz - 2)} T 800 "
                                                          f"{_f(hz - 6)} L 800 600 L 0 600 Z"}])  # fmt: skip
        out.append(["path", {"class": "dr-gr-grass2", "d": f"M0 {_f(hz + 60)} Q 250 {_f(hz + 40)} 520 {_f(hz + 58)} "
                                                           f"T 800 {_f(hz + 50)} L 800 600 L 0 600 Z"}])  # fmt: skip
    elif ground == "sand":
        out.append(["path", {"class": "dr-gr-sand", "d": f"M0 {_f(hz)} Q 300 {_f(hz - 12)} 800 {_f(hz - 2)} L 800 600 "
                                                         "L 0 600 Z"}])  # fmt: skip
    elif ground == "snow":
        out.append(["path", {"class": "dr-gr-snow", "d": f"M0 {_f(hz)} Q 220 {_f(hz - 18)} 430 {_f(hz - 4)} T 800 "
                                                         f"{_f(hz - 8)} L 800 600 L 0 600 Z"}])  # fmt: skip
    elif ground == "road":
        out.append(["rect", {"class": "dr-gr-grass", "x": "0", "y": _f(hz), "width": "800", "height": _f(600 - hz)}])
        out.append(["rect", {"class": "dr-gr-road", "x": "0", "y": _f(hz + 40), "width": "800", "height": "90"}])
        out.append(["path", {"class": "dr-gr-dash", "d": f"M0 {_f(hz + 85)} L 800 {_f(hz + 85)}"}])
    elif ground == "water":
        out.append(["rect", {"class": "dr-gr-water", "x": "0", "y": _f(hz), "width": "800", "height": _f(600 - hz)}])
        out.append(["path", {"class": "dr-gr-wave", "d": " ".join(
            f"M{x} {_f(hz + y)} q 15 -8 30 0 q 15 8 30 0" for x, y in ((60, 30), (300, 60), (560, 26), (180, 110),
                                                                       (460, 130), (680, 90)))}])  # fmt: skip
    return out


def _item_nodes(it: dict) -> list:
    k = it["kind"]
    p = L.PRIMS[k]
    s = it["size"] * PX / 100.0
    x, y = it["x"] * PX, it["y"] * PX
    color = it.get("color") or p.color or "black"
    tf = f"translate({_f(x)} {_f(y)})"
    if it.get("rotate"):
        tf += f" rotate({_f(it['rotate'])})"
    sx = -s if it.get("flip") else s
    out: list = []
    if k == "text":
        fs = it["size"] * PX * 0.9
        out.append(["g", {"class": f"dr-it dr-c-{color}", "transform": tf},
                    ["text", {"class": "dr-txt", "x": "0", "y": _f(fs * 0.35), "font-size": _f(fs),
                              "text-anchor": "middle"}, it.get("text", "")]])  # fmt: skip
        return out
    tf += f" scale({_f4(sx)} {_f4(s)})"
    g: list = ["g", {"class": f"dr-it dr-c-{color}", "transform": tf}]
    for part in p.parts:
        g += _part_nodes(part, s)
    out.append(g)
    txt = it.get("text")
    if txt and k in ("flow_box", "sign"):
        cy = y + (-66 * s if k == "sign" else 0)
        fs = (13 if k == "sign" else 16) * s * 1.2
        fs = max(10.0, min(fs, 34.0))
        out.append(["text", {"class": "dr-txt dr-txt-in", "x": _f(x), "y": _f(cy + fs * 0.35), "font-size": _f(fs),
                             "text-anchor": "middle"}, txt])  # fmt: skip
    lab = it.get("label")
    if lab:
        ly = y + (14 if p.anchor == "base" else 50 * s + 16)
        out.append(["text", {"class": "dr-lab", "x": _f(x), "y": _f(min(592.0, ly)), "font-size": "17",
                             "text-anchor": "middle"}, lab])  # fmt: skip
    return out


def _f4(v: float) -> str:
    s = f"{v:.4f}".rstrip("0").rstrip(".")
    return "0" if s in ("-0", "") else s


def render(scene: dict, *, title: str = "", alt: str = "") -> list:
    """The drawing as a node tree [tag, {attrs}, *children] (strings are text), every tag and attribute from the
    whitelist above; the browser builds it with createElementNS and checks it again (static/draw.js)."""
    style = scene.get("style") or "flat"
    root: list = ["svg", {"viewBox": "0 0 800 600", "class": f"dr-svg dr-bg-{scene['background']} dr-style-{style}",
                          "role": "img", "focusable": "false"}]  # fmt: skip
    root.append(["title", {}, title or scene.get("title", "")])
    if alt:
        root.append(["desc", {}, alt])
    root.append(["g", {"class": "dr-back"}, *_background(scene["background"], scene["ground"])])
    items = ["g", {"class": "dr-items"}]
    for it in scene["items"]:
        items += _item_nodes(it)
    root.append(items)
    return root


def check_nodes(node) -> bool:
    """Every tag, attribute and value in the whitelist (no url(), no href, no script, no event handler)."""
    if isinstance(node, str):
        return True
    if not isinstance(node, list) or not node or node[0] not in TAGS or not isinstance(node[1], dict):
        return False
    for k, v in node[1].items():
        if k not in ATTRS or not isinstance(v, str) or re.search(r"url\s*\(|javascript:|[<>\"]", v, re.I):
            return False
    return all(check_nodes(c) for c in node[2:])


def to_svg(node, *, standalone: bool = False, lang: str = "fr") -> str:
    """The node tree as SVG text (XML-escaped); ``standalone``: a file with its light colours inlined (download)."""

    def one(n) -> str:
        if isinstance(n, str):
            return escape(n)
        tag, attrs, kids = n[0], n[1], n[2:]
        if tag == "g" and "dr-u" in attrs.get("class", "").split():
            under = ["g", {"class": "dr-ou"}, *kids]
            return one(under) + one(["g", {"class": attrs["class"].replace(" dr-u", "")}, *kids])
        a = "".join(f' {k}="{escape(v, {chr(34): "&quot;"})}"' for k, v in attrs.items())
        if tag == "svg" and standalone:
            a = ' xmlns="http://www.w3.org/2000/svg" width="800" height="600"' + a
        inner = "".join(one(c) for c in kids)
        if tag == "svg" and standalone:
            inner = f"<style>{standalone_css()}</style>" + inner
        return f"<{tag}{a}>{inner}</{tag}>" if inner else f"<{tag}{a}/>"

    return one(node)


# the drawing's colours, light theme (static/draw.css holds both themes with the same names); used by the download
LIGHT = {
    "blue": "#1e5bd8", "orange": "#e0782f", "green": "#2f9e5b", "yellow": "#f2c230", "pink": "#e46a9c",
    "purple": "#7b62d9", "grey": "#9aa1ad", "red": "#d9433c", "teal": "#18a0b0", "brown": "#9a5b2e",
    "black": "#2b2d33", "white": "#ffffff", "skin": "#f3c9a0", "ink": "#22242a", "cream": "#fbecd0",
    "sky": "#bfe3fb", "leaf": "#3e9d4f", "wood": "#a8693a", "gold": "#e9b524",
}  # fmt: skip
SKY = {"day": "#cfeafd", "night": "#1b2445", "sunset": "#f6b37f", "sea": "#cfeafd", "snow": "#e6eef6",
       "paper": "#fbf6ea", "white": "#ffffff", "space": "#10142b"}  # fmt: skip


def standalone_css() -> str:
    rules = [".dr-o{stroke:#22242a;stroke-width:2.6;paint-order:stroke;stroke-linejoin:round}",
             ".dr-ou{fill:#22242a;stroke:#22242a;stroke-width:2.6;stroke-linejoin:round}",
             ".dr-su{fill:none;stroke:#22242a;stroke-linecap:round;stroke-linejoin:round}",
             ".dr-shade{fill:#000;fill-opacity:.14}.dr-light{fill:#fff;fill-opacity:.38}",
             ".dr-o,.dr-ou{vector-effect:non-scaling-stroke}",
             "[class^=dr-s-],[class*=' dr-s-']{fill:none;stroke-linecap:round;stroke-linejoin:round}",
             ".dr-txt{font-family:Inter,Arial,sans-serif;font-weight:700;fill:#22242a}",
             ".dr-lab{font-family:Inter,Arial,sans-serif;font-weight:600;fill:#22242a;stroke:#fff;stroke-width:4;"
             "paint-order:stroke}",
             ".dr-txt-in{fill:#22242a;font-weight:600}",
             ".dr-twinkle{fill:#fff;fill-opacity:.85}.dr-sky-haze{fill:#fff;fill-opacity:.25}",
             ".dr-sky-sunset2{fill:#f48fa0;fill-opacity:.55}.dr-glow{fill:#ffe08a;fill-opacity:.55}",
             ".dr-gr-grass{fill:#7cc66b}.dr-gr-grass2{fill:#5fae55}.dr-gr-sand{fill:#efd59a}.dr-gr-snow{fill:#fbfdff}",
             ".dr-gr-road{fill:#6b7180}.dr-gr-dash{stroke:#fff;stroke-width:5;stroke-dasharray:36 26}",
             ".dr-gr-water{fill:#4f9fe0}.dr-gr-wave{fill:none;stroke:#e8f4ff;stroke-width:3;stroke-linecap:round}"]
    rules += [f".dr-sky-{k}{{fill:{v}}}" for k, v in SKY.items()]
    rules += [f".dr-f-{k}{{fill:{v}}}.dr-s-{k}{{stroke:{v}}}" for k, v in LIGHT.items()]
    rules += [f".dr-c-{k} .dr-f-m{{fill:{LIGHT[k]}}}.dr-c-{k} .dr-s-m{{stroke:{LIGHT[k]}}}.dr-c-{k} .dr-txt{{fill:"
              f"{LIGHT[k] if k != 'white' else '#22242a'}}}" for k in PALETTE]  # fmt: skip
    rules.append(".dr-style-line .dr-f-m,.dr-style-line [class^=dr-f-]{fill:#fff}.dr-style-line .dr-shade,"
                 ".dr-style-line .dr-light{fill:none}")
    return "".join(rules)


# ---------------------------------------------------------------- words about the drawing: alt text, result, asks

_FR_COLOR = {"blue": ("bleu", "bleue"), "orange": ("orange", "orange"), "green": ("vert", "verte"),
             "yellow": ("jaune", "jaune"), "pink": ("rose", "rose"), "purple": ("violet", "violette"),
             "grey": ("gris", "grise"), "red": ("rouge", "rouge"), "teal": ("turquoise", "turquoise"),
             "brown": ("marron", "marron"), "black": ("noir", "noire"), "white": ("blanc", "blanche")}  # fmt: skip
_FR_NUM = ("", "un", "deux", "trois", "quatre", "cinq", "six", "sept", "huit", "neuf", "dix")
_EN_NUM = ("", "a", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten")
_BG_TEXT = {
    "fr": {"day": "un ciel de jour", "night": "un ciel de nuit", "sunset": "un coucher de soleil", "sea": "la mer",
           "snow": "un paysage de neige", "paper": "un fond papier", "white": "un fond blanc", "space": "l'espace"},
    "en": {"day": "a daytime sky", "night": "a night sky", "sunset": "a sunset", "sea": "the sea",
           "snow": "a snowy landscape", "paper": "a paper background", "white": "a white background",
           "space": "outer space"},
}  # fmt: skip
_GROUND_TEXT = {"fr": {"grass": "sur l'herbe", "sand": "sur le sable", "snow": "dans la neige", "road": "sur une route",
                       "water": "sur l'eau", "none": ""},
                "en": {"grass": "on the grass", "sand": "on the sand", "snow": "in the snow", "road": "on a road",
                       "water": "on the water", "none": ""}}  # fmt: skip


def _fr_color(c: str, fem: bool, n: int) -> str:
    w = _FR_COLOR[c][1 if fem else 0]
    if n > 1 and w not in ("orange", "marron") and not w.endswith(("s", "x")):
        w += "s"
    return w


def _where(it: dict, lang: str) -> str:
    x, y = it["x"], it["y"]
    h = ("à gauche" if x < 34 else "au centre" if x <= 66 else "à droite") if lang != "en" else \
        ("on the left" if x < 34 else "in the centre" if x <= 66 else "on the right")  # fmt: skip
    if y < 30:
        v = "en haut" if lang != "en" else "at the top"
        return f"{v} {h.replace('au centre', 'au milieu') if lang != 'en' else h}"
    return h


def thing(kind: str, n: int, color: str | None, lang: str, article: bool = True) -> str:
    """« un mouton blanc », « trois ballons rouges », « two red balloons »."""
    p = L.PRIMS[kind]
    if lang == "en":
        name = p.en if n == 1 else (p.en if p.en.endswith(("sheep", "fish")) else p.en + "s")
        if kind == "bus" and n > 1:
            name = "buses"
        col = f"{color} " if color else ""
        num = (_EN_NUM[n] if n < len(_EN_NUM) else str(n)) if article else ""
        if n == 1 and article:
            num = "an" if (col or name)[:1] in "aeiou" else "a"
        return f"{num} {col}{name}".strip()
    name = p.fr if n == 1 else p.fr_plural
    col = f" {_fr_color(color, p.feminine, n)}" if color else ""
    if not article:
        return f"{name}{col}"
    num = ("une" if p.feminine else "un") if n == 1 else (_FR_NUM[n] if n < len(_FR_NUM) else str(n))
    return f"{num} {name}{col}"


def describe(scene: dict, lang: str = "fr") -> str:
    """The alt text, from the scene graph only (never the model's words): « Dessin : un mouton blanc au centre sur
    l'herbe, un soleil jaune en haut à droite, deux nuages blancs ; un ciel de jour. »"""
    groups: list[list[dict]] = []
    for it in scene["items"]:
        if it["kind"] == "text":
            continue
        g = next((g for g in groups if g[0]["kind"] == it["kind"] and (g[0].get("color") or "") == (it.get("color") or "")),
                 None)  # fmt: skip
        if g:
            g.append(it)
        else:
            groups.append([it])
    mi = main_index(scene)
    main = scene["items"][mi] if scene["items"] else None
    groups.sort(key=lambda g: 0 if main is not None and main in g else 1)
    parts = []
    for g in groups[:10]:
        it = g[0]
        p = L.PRIMS[it["kind"]]
        color = (it.get("color") or p.color) or None
        if it["kind"] in ("rainbow", "bird_mascot"):
            color = None
        s = thing(it["kind"], len(g), color, lang)
        if len(g) == 1:
            s += " " + _where(it, lang)
            if it is main and scene["ground"] != "none" and p.zone != "sky":
                gt = _GROUND_TEXT[lang if lang == "en" else "fr"][scene["ground"]]
                s += f" {gt}" if gt else ""
        if it.get("label"):
            s += f" (« {it['label']} »)" if lang != "en" else f" (“{it['label']}”)"
        parts.append(s)
    texts = [i["text"] for i in scene["items"] if i["kind"] == "text" and i.get("text")]
    lg = "en" if lang == "en" else "fr"
    head = "Dessin : " if lg == "fr" else "Drawing: "
    out = head + ", ".join(parts)
    if texts:
        out += (" ; texte « " + " », « ".join(texts) + " »") if lg == "fr" else ("; text “" + "”, “".join(texts) + "”")
    out += (" ; " if lg == "fr" else "; ") + _BG_TEXT[lg][scene["background"]] + "."
    return out[:400]


def items_list(scene: dict, lang: str = "fr") -> list[str]:
    """One line per item, for the visually hidden list under the drawing."""
    out = []
    for it in scene["items"]:
        if it["kind"] == "text":
            out.append(("Texte « " + it.get("text", "") + " »") if lang != "en" else f"Text “{it.get('text', '')}”")
            continue
        p = L.PRIMS[it["kind"]]
        color = it.get("color") or p.color or None
        out.append(thing(it["kind"], 1, None if it["kind"] == "rainbow" else color, lang).capitalize() + " " +
                   _where(it, lang))  # fmt: skip
    return out


def _the(kind: str, lang: str) -> str:
    p = L.PRIMS[kind]
    if lang == "en":
        return "the " + p.en
    n = p.fr
    if fold(n)[:1] in "aeiouh" and not n.startswith("h"):
        return "l'" + n
    return ("la " if p.feminine else "le ") + n


def asks(scene: dict, lang: str = "fr") -> list[str]:
    """2-3 next steps, each a whole request the edit parser reads again (continuity)."""
    fr = lang != "en"
    kinds = {i["kind"] for i in scene["items"]}
    out = []
    bg = scene["background"]
    outdoor = scene["ground"] != "none" or bg in ("day", "night", "sunset", "sea", "snow")
    if outdoor and bg in ("day", "sea", "snow", "sunset") and "sun" not in kinds and "moon" not in kinds:
        out.append("Ajoute un soleil" if fr else "Add a sun")
    elif outdoor and bg in ("day", "sea", "snow", "sunset"):
        out.append("Passe en scène de nuit" if fr else "Make it a night scene")
    elif bg == "night":
        out.append("Passe en scène de jour" if fr else "Make it a daytime scene")
    if scene["items"]:
        main = scene["items"][main_index(scene)]
        if main["kind"] != "text":
            cur = main.get("color") or L.PRIMS[main["kind"]].color
            new = "blue" if cur != "blue" else "red"
            the = _the(main["kind"], lang)
            if L.PRIMS[main["kind"]].color and main["kind"] not in ("rainbow", "bird_mascot"):
                out.append(f"Mets {the} en {_FR_COLOR[new][0]}" if fr else f"Make {the} {new}")
            if main["size"] < 60:
                out.append(f"Rends {the} plus grand{'e' if L.PRIMS[main['kind']].feminine else ''}" if fr else
                           f"Make {the} bigger")  # fmt: skip
    if outdoor and scene["ground"] not in ("none", "water") and not kinds & {"tree", "pine", "palm"}:
        out.insert(1, "Ajoute un arbre à gauche" if fr else "Add a tree on the left")
    return out[:3]


def summary(scene: dict, lang: str = "fr") -> str:
    """« un mouton dans un pré, 5 éléments » for the tool's result."""
    n = len(scene["items"])
    return describe(scene, lang).split(": ", 1)[-1].split(" : ", 1)[-1][:220] + (
        f" ({n} élément{'s' if n > 1 else ''})" if lang != "en" else f" ({n} item{'s' if n > 1 else ''})")


def widget(scene: dict, *, lang: str = "fr", version: int = 1, history: list | None = None,
           dropped: list[str] | None = None, origin: str = "rules") -> dict:
    """The card under the answer: the scene (sent back by the app for the next edit), the SVG nodes, the light
    colours of the downloaded file (``css``: the browser puts them in the file, never in the page), the alt text and
    the item list, the next steps, the version and the earlier versions' scenes (oldest dropped past MAX_DRAW_BYTES)."""
    hist = [h for h in (history or []) if isinstance(h, dict)][-(MAX_VERSIONS - 1):]
    lg = "en" if lang == "en" else "fr"
    while True:
        alt = describe(scene, lang)
        nodes = render(scene, title=scene["title"], alt=alt)
        w = {
            "type": "draw", "v": 1, "title": scene["title"], "scene": scene, "nodes": nodes, "css": standalone_css(),
            "alt": alt, "items": items_list(scene, lang), "asks": asks(scene, lang), "version": version, "history": [],
            "dropped": [d for d in (dropped or []) if d][:6], "origin": origin, "source": SOURCE[lg],
            "shapes": L.LICENSE[lg],
        }  # fmt: skip
        size = len(json.dumps(w, ensure_ascii=False, separators=(",", ":")))
        if size <= MAX_DRAW_BYTES and len(to_svg(nodes, standalone=True, lang=lang).encode()) <= MAX_SVG_BYTES:
            break
        if len(scene["items"]) <= 1:
            raise ValueError("drawing too large")
        # too many detailed shapes for the card: the last ones (the nearest, drawn last) are left out, never the subject
        keep = main_index(scene)
        drop = max(i for i in range(len(scene["items"])) if i != keep)
        scene = {**scene, "items": [it for i, it in enumerate(scene["items"]) if i != drop]}
    if not check_nodes(nodes):
        raise ValueError("drawing outside the whitelist")
    while hist and size + len(json.dumps(hist, ensure_ascii=False, separators=(",", ":"))) + 1 > MAX_DRAW_BYTES:
        hist = hist[1:]  # the oldest versions first: the card stays under its cap (birds/web/widgets.py)
    w["history"] = hist
    return w


def previous_drawing(history: list[dict] | None) -> dict | None:
    """The drawing the LAST assistant message showed, as the app sends it back (``drawing``: the scene the server
    drew, never the model's text), checked again; with its version and its earlier versions. None otherwise."""
    last = next((m for m in reversed(history or []) if m.get("role") in ("assistant", "user")), None)
    if not last or last.get("role") != "assistant" or not isinstance(last.get("drawing"), dict):
        return None
    d = last["drawing"]
    scene, _ = normalize(d.get("scene") if isinstance(d.get("scene"), dict) else d)
    if scene is None:
        return None
    v = d.get("version")
    version = v if isinstance(v, int) and not isinstance(v, bool) and 1 <= v <= 999 else 1
    hist = []
    for h in (d.get("history") or [])[-(MAX_VERSIONS - 1):] if isinstance(d.get("history"), list) else []:
        s, _ = normalize(h)
        if s is not None:
            hist.append(s)
    return {"scene": scene, "version": version, "history": hist}
