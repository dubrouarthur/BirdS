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
BACKGROUNDS = ("day", "night", "sunset", "sea", "snow", "paper", "white", "space", "dawn", "room", "underwater")
GROUNDS = ("grass", "sand", "snow", "road", "water", "none", "meadow", "field", "path", "forest", "street", "seabed",
           "floor")  # fmt: skip
STYLES = ("flat", "line", "crayon", "pencil", "watercolor")
WEATHERS = ("clear", "cloudy", "rain", "snow", "storm", "fog", "wind")
SEASONS = ("none", "spring", "summer", "autumn", "winter")
PALETTES = ("vivid", "pastel", "warm", "cool", "mono")
TIMES = ("day", "dawn", "sunset", "night")
COMPOSITIONS = ("auto", "portrait", "scene", "landscape", "room", "underwater", "sky", "duo", "group", "card", "logo")
SETTINGS = ("auto", "countryside", "meadow", "forest", "garden", "farm", "park", "beach", "sea", "mountains", "snow",
            "city", "room", "underwater", "space", "desert", "plain")  # fmt: skip
EXPRESSIONS = ("neutral", "happy", "sleepy", "surprised")
SCENE_OPS = ("reroll", "style", "palette", "weather", "season", "setting", "composition", "pose", "expression",
             "accessory")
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
                    "op": {"type": "string", "enum": ["add", "remove", "set", "background", "ground", "title", "reroll",
                                                      "style", "palette", "weather", "season", "setting",
                                                      "composition", "pose", "expression", "accessory"]},
                    "kind": {"type": "string", "enum": list(KINDS)},
                    "target": {"type": "string", "maxLength": 30},
                    "x": {"type": "number", "minimum": 0, "maximum": 100},
                    "y": {"type": "number", "minimum": 0, "maximum": 75},
                    "size": {"type": "number", "minimum": 3, "maximum": 80},
                    "scale": {"type": "number", "minimum": 0.3, "maximum": 3},
                    "color": {"type": "string", "enum": list(PALETTE)},
                    "flip": {"type": "boolean"},
                    "value": {"type": "string", "maxLength": MAX_TITLE},
                    "remove": {"type": "boolean"},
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
    "person": "bonhommes personnage personnages personne personnes homme femme gens man woman people "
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
    "cup": "tasse tasses mug mugs cups cafe coffee tasse de cafe cup of coffee",
    "lion": "lion lions lionne lionceau lioness",
    "pig": "cochon cochons porc porcelet cochonnet pigs piglet",
    "mouse": "souris souriceau mice",
    "elephant": "elephant elephants elephanteau elephants",
    "giraffe": "girafe girafes giraffes",
    "penguin": "pingouin pingouins manchot manchots penguins",
    "turtle": "tortue tortues tortoise turtles",
    "frog": "grenouille grenouilles crapaud frogs toad",
    "chicken": "poule poules poussin poussins coq hen hens chick chicks rooster chickens",
    "whale": "baleine baleines whales",
    "octopus": "pieuvre pieuvres poulpe octopuses",
    "crab": "crabe crabes crabs",
    "snail": "escargot escargots snails",
    "dinosaur": "dinosaure dinosaures dino dinos dinosaurs t-rex",
    "panda": "panda pandas",
    "squirrel": "ecureuil ecureuils squirrels",
    "hedgehog": "herisson herissons hedgehogs",
    "dolphin": "dauphin dauphins dolphins",
    "jellyfish": "meduse meduses jellyfishes",
    "bat": "chauve-souris chauves-souris bats",
    "dragon": "dragon dragons",
    "unicorn": "licorne licornes unicorns",
    "ghost": "fantome fantomes ghosts",
    "witch": "sorciere sorcieres witches",
    "wizard": "magicien magiciens sorcier sorciers enchanteur merlin wizards magician",
    "fairy": "fee fees fairies",
    "santa": "pere noel peres noel santa claus father christmas",
    "snowman": "bonhomme de neige bonshommes de neige snowmen",
    "pumpkin": "citrouille citrouilles potiron potirons pumpkins jack-o-lantern",
    "robot": "robot robots",
    "monster": "monstre monstres monsters",
    "alien": "extraterrestre extraterrestres alien aliens martien martiens",
    "ufo": "soucoupe volante soucoupes volantes ovni ovnis ufos flying saucer",
    "sofa": "canape canapes divan sofas couch couches",
    "armchair": "fauteuil fauteuils armchairs",
    "bed": "lit lits beds",
    "chair": "chaise chaises chairs",
    "lamp": "lampe lampes lampadaire de salon lamps",
    "window": "fenetre fenetres windows",
    "frame": "tableau tableaux cadre picture frame painting",
    "clock": "horloge horloges pendule clocks",
    "rug": "tapis carpet rugs",
    "bookshelf": "bibliotheque etagere bookshelves bookcase",
    "plant": "plante plantes plante verte plante en pot plants potted plant houseplant",
    "fireplace": "cheminee cheminees fireplaces",

    "building": "immeuble immeubles batiment batiments gratte-ciel buildings skyscraper skyscrapers",
    "street_lamp": "lampadaire lampadaires reverbere streetlight street lamp lamppost",
    "bench": "banc bancs benches",
    "pizza": "pizza pizzas",
    "ice_cream": "glace glaces cornet de glace ice cream ice creams",
    "apple": "pomme pommes apples",
    "carrot": "carotte carottes carrots",
    "honey": "miel pot de miel honey pot honey",
    "croissant": "croissant croissants",
    "cupcake": "cupcake cupcakes muffin",
    "strawberry": "fraise fraises strawberries",
    "crate": "caisse caisses boite en bois crate crates",
    "basket": "panier paniers baskets",
    "blanket": "nappe de pique-nique couverture plaid picnic blanket blanket",
    "lantern": "lanterne lanternes lanterns",
    "torii": "torii portique japonais",
    "bridge": "pont ponts passerelle bridges",
    "parasol": "parasol parasols beach umbrella",
    "campfire": "feu de camp feux de camp feu de bois campfire bonfire",
    "candle": "bougie bougies candles",
    "bunting": "guirlande guirlandes fanions bunting garland",
    "candy_cane": "sucre d'orge sucres d'orge candy cane candy canes",
    "ball": "ballon de plage ballons de plage beach ball",
    "music_note": "note de musique notes de musique music note music notes",
    "snowflake": "flocon flocons flocon de neige snowflakes",
    "lightning": "eclair eclairs lightning bolt",
    "planet": "planete planetes saturne planets saturn",
    "comet": "comete cometes comets shooting star etoile filante",
    "hot_air_balloon": "montgolfiere montgolfieres hot-air balloon hot air balloon",
    "helicopter": "helicoptere helicopteres helicopters",
    "truck": "camion camions camion de pompiers trucks lorry fire truck",
    "tractor": "tracteur tracteurs tractors",
    "submarine": "sous-marin sous-marins submarines",
    "cactus": "cactus cactuses cacti",
    "sunflower": "tournesol tournesols sunflowers",
    "seaweed": "algue algues seaweeds",
    "coral": "corail coraux corals",
    "starfish": "etoile de mer etoiles de mer starfishes",
    "shell": "coquillage coquillages seashells shell shells",
    "volcano": "volcan volcans volcanoes",
    "cherry_tree": "cerisier cerisiers cerisier en fleurs cerisiers en fleurs cherry tree cherry blossom sakura",
    "bird_mascot": "mascotte de bird logo de bird",
    "circle": "cercle cercles rond ronds circles",
    "ellipse": "ellipse ellipses ovale",
    "rect": "rectangle rectangles carre carres square squares",
    "roundrect": "rectangle arrondi",
    "triangle": "triangle triangles",
    "line": "ligne lignes lines",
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
        if p.hidden or not p.en:
            continue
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
            "bonhomme qui fait coucou", "personnage qui fait coucou", "logo de bird", "mascotte de bird",
            "tasse de cafe", "cup of coffee", "pere noel", "peres noel", "santa claus", "father christmas",
            "bonhomme de neige", "bonshommes de neige", "soucoupe volante", "soucoupes volantes", "flying saucer",
            "plante verte", "plante en pot", "potted plant", "picture frame", "lampadaire de salon", "street lamp",
            "cornet de glace", "ice cream", "ice creams", "pot de miel", "honey pot", "boite en bois",
            "nappe de pique-nique", "picnic blanket", "portique japonais", "beach umbrella", "feu de camp",
            "feux de camp", "feu de bois", "sucre d'orge", "sucres d'orge", "candy cane", "candy canes",
            "ballon de plage", "ballons de plage", "beach ball", "note de musique", "notes de musique", "music note",
            "music notes", "flocon de neige", "lightning bolt", "etoile filante", "shooting star", "hot air balloon",
            "camion de pompiers", "fire truck", "etoile de mer", "etoiles de mer", "cerisier en fleurs",
            "cerisiers en fleurs", "cherry tree", "cherry blossom", "jack-o-lantern",
            "porte d'entree", "front door")  # fmt: skip


def _split_syn(words: str) -> list[str]:
    """The words of a synonym list: its phrases (« poisson rouge ») read whole, never word by word (« rouge »)."""
    out = []
    for phrase in sorted(_PHRASES, key=len, reverse=True):  # « notes de musique » before « note de musique »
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
    if kind == "witch" and (re.search(r"\bchapeau\s+de\s+$", before) or re.match(r"'?s?\s+hats?\b", after)):
        return True  # « un chapeau de sorcière », « a witch's hat »: an accessory, not a witch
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
    (r"\b(?:halloween)\b", [("pumpkin", 2), ("bat", 2), ("ghost", 1)]),
    (r"\b(?:saint-?valentin|valentine'?s?)\b", [("heart", 3)]),
    (r"\b(?:fete\s+des\s+meres|fete\s+des\s+peres|mother'?s\s+day|father'?s\s+day)\b", [("heart", 2), ("flower", 3)]),
    (r"\b(?:jardin\s+japonais|japanese\s+garden)\b", [("torii", 1), ("bridge", 1), ("cherry_tree", 1)]),
    (r"\b(?:pique-?nique|picnic)\b", [("blanket", 1), ("basket", 1), ("tree", 1)]),
    (r"\b(?:ville|city|skyline)\b", [("building", 3), ("street_lamp", 1)]),
    (r"\b(?:fond\s+de\s+la\s+mer|sous\s+l'eau|underwater|under\s+the\s+sea)\b", [("fish", 2), ("seaweed", 2)]),
    (r"\b(?:potager|vegetable\s+(?:patch|garden))\b", [("carrot", 3)]),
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


def layout(wanted: list[dict], background: str, ground: str, occupied: list[dict] | None = None,
           hz: float = HORIZON) -> list[dict]:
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
                    it.update(y=hz + 1, layer=0)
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
                    y, big = hz + 0.5, p.size
                elif k in ("tree", "pine", "palm", "house", "castle", "school") and not front:
                    y = hz + 4
                else:
                    y = 68 if front else hz + 7 + (j % 2) * 3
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


def _item_extras(raw: dict, it: dict, k: str) -> None:
    """The v2 fields of an item, checked: a pose and a variant the kind has, an expression, up to three accessories
    whose anchor the pose has, a skin tone, a role (subject, support, badge)."""
    from birds.harness.draw_more import ACCESSORIES

    pose = str(raw.get("pose") or "").strip().lower()
    if pose and pose in (L.POSES.get(k) or ()) and pose != L.POSES[k][0]:
        it["pose"] = pose
    var = str(raw.get("variant") or "").strip().lower()
    if var and var in (L.VARIANTS.get(k) or ()) and var != L.VARIANTS[k][0]:
        it["variant"] = var
    expr = str(raw.get("expr") or raw.get("expression") or "").strip().lower()
    if expr in EXPRESSIONS and expr != "neutral":
        it["expr"] = expr
    acc = raw.get("acc") if raw.get("acc") is not None else raw.get("accessories")
    if isinstance(acc, list):
        prim = L.prim_for(k, it.get("pose", ""), it.get("variant", ""))
        got = [a for a in acc if isinstance(a, str) and a in ACCESSORIES and ACCESSORIES[a].anchor in prim.anchors]
        if got:
            it["acc"] = list(dict.fromkeys(got))[:3]
    tone = raw.get("tone")
    if isinstance(tone, int) and not isinstance(tone, bool) and 1 <= tone <= 2 and "person" in L.PRIMS[k].tags:
        it["tone"] = tone
    role = raw.get("role")
    if role in ("subject", "support", "badge", "dress"):  # « dress »: what the template added (a lamp, the stars)
        it["role"] = role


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
    hz = _num(scene.get("horizon"), 40, 70, HORIZON)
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
        it: dict = {"kind": k, "x": _num(raw.get("x"), 0, W, 50), "y": _num(raw.get("y"), 0, H, hz),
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
        _item_extras(raw, it, k)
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
                                             "paper": "none", "room": "floor", "underwater": "seabed"}.get(bg, "grass")
    if bg == "space":
        ground = "none" if ground in ("grass", "sand", "road") else ground
    perched = any(i.get("role") == "support" for i in items)
    for it in items:
        if not (perched and it.get("role") == "subject"):
            _place(it, ground, hz)
        else:
            _place(it, "none", hz)
    wall_first = bg == "room"
    items.sort(key=lambda i: (i.get("layer", 1), 0 if L.PRIMS[i["kind"]].zone == "sky" or
                              (wall_first and L.PRIMS[i["kind"]].zone == "wall") else 1, i["y"]))  # fmt: skip
    title = clean_text(scene.get("title"), MAX_TITLE) or clean_text(subject, MAX_TITLE) or \
        (_title_from(items, lang))  # fmt: skip
    out = {"title": title, "background": bg, "ground": ground, "items": items}
    if style in STYLES and style != "flat":
        out["style"] = style
    for key, values, default in (("weather", WEATHERS, "clear"), ("season", SEASONS, "none"),
                                 ("palette", PALETTES, "vivid"), ("time", TIMES, "day"),
                                 ("composition", COMPOSITIONS, "auto"), ("setting", SETTINGS, "auto")):  # fmt: skip
        v = str(scene.get(key) or "").strip().lower()
        if v in values and v != default:
            out[key] = v
    if hz != HORIZON:
        out["horizon"] = hz
    var = scene.get("variant")
    if isinstance(var, int) and not isinstance(var, bool) and 0 <= var <= 99_999:
        out["variant"] = var
    asked = scene.get("asked")
    if isinstance(asked, list):
        got = [a for a in asked if a in ("composition", "setting", "time", "weather", "season", "palette", "style")]
        if got:
            out["asked"] = got
    return out, dropped


_FLYING = {"sun", "moon", "cloud", "bird", "plane", "star", "rainbow", "kite", "butterfly", "bee", "bat", "ufo", "planet",
           "comet", "hot_air_balloon", "helicopter", "witch", "snowflake", "lightning", "bunting", "music_note"}
_SIZE_CAP = {"mountain": 46.0, "hill": 36.0, "rainbow": 40.0, "sun": 26.0, "moon": 24.0, "cloud": 22.0, "star": 14.0,
             "volcano": 46.0, "planet": 30.0}


def _place(it: dict, ground: str, hz: float = HORIZON) -> None:
    """Ground things stand on the ground (never in the sky), sky things stay in the sky (the sun and the moon above
    the horizon), scenery keeps a size that leaves the sky visible, and every shape stays on the canvas (a heart at
    y = 70 is lifted until it is whole; a word is shrunk until it fits). Live 02/12/2026: the model's few misplaced
    shapes were all of these kinds (docs/measures/drawing-2026-12-02.md)."""
    k = it["kind"]
    p = L.prim_for(k, it.get("pose", ""), it.get("variant", ""))
    it["size"] = min(it["size"], _SIZE_CAP.get(k, 80.0))
    if k in ("sun", "moon") and it["y"] > hz - 3 and it.get("layer", 1) != 0:
        it["y"] = 14.0
    elif k in _FLYING and k not in ("rainbow", "sun", "moon") and ground != "none" and it["y"] > hz - 4:
        it["y"] = 22.0
    if k in L.GROUND_KINDS and ground != "none" and it["y"] < hz:
        it["y"] = hz + (0.5 if k in ("mountain", "hill", "volcano") else 6)
    if p.zone == "water" and ground == "water" and it["y"] < hz:
        it["y"] = hz + 7
    if p.zone == "wall" and ground == "floor" and it["y"] > hz - it["size"] * 0.4:
        it["y"] = round(hz - it["size"] * 0.5 - 2, 1)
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
    """The drawing's subject: the item the template placed as such, else the first thing on the ground that is not
    scenery, else the first thing that is not in the sky (« une forêt la nuit »: never the moon), else the first."""
    items = scene.get("items") or []
    for i, it in enumerate(items):
        if it.get("role") == "subject":
            return i
    scenery = {"tree", "pine", "palm", "bush", "grass_tuft", "mountain", "hill", "river", "lake", "rock", "fence",
               "flower", "tulip", "cloud", "star", "rainbow", "text", "sun", "moon", "seaweed", "coral", "rug",
               "window", "frame", "clock", "shell", "starfish", "bird", "lightning", "cherry_tree", "mushroom",
               "building", "street_lamp", "plant", "lamp", "circle"}  # fmt: skip
    best = None
    for i, it in enumerate(items):
        if it["kind"] in scenery:
            continue
        if best is None or (it["y"] > items[best]["y"] and L.PRIMS[it["kind"]].zone != "sky"):
            best = i
    if best is None:
        best = next((i for i, it in enumerate(items) if it["kind"] not in ("sun", "moon", "star", "cloud", "text")),
                    None)  # fmt: skip
    return best if best is not None else 0


# ---------------------------------------------------------------- composition from the user's words (rules)


def compose_rules(text: str, *, lang: str = "fr", title: str = "", style: str = "",
                  variant: int | None = None) -> dict | None:
    """A scene from the user's own words alone: the things named (with their numbers and colours), their pose, their
    accessories, the relations (« sur un canapé »), the setting, the time, the weather, the season, the style; laid
    out by the composition templates (birds/harness/draw_build.py). None when the words name nothing Bird draws."""
    from birds.harness import draw_build as B

    spec = B.spec_from_words(text, lang=lang)
    if spec is None:
        return None
    if style in STYLES and spec["style"] == "flat":
        spec["style"] = style
    v = B.variant_of(text) if variant is None else variant
    scene = B.build(spec, v, lang=lang, request=text)
    if scene is not None and title:
        scene["title"] = clean_text(title, MAX_TITLE)
    return scene


_ASK_HEAD = re.compile(
    r"^\s*(?:(?:peux[- ]tu|pourrais[- ]tu|tu\s+peux|can\s+you|could\s+you|please|s'il\s+te\s+pla[iî]t)\s+)?"
    r"(?:(?:me\s+|nous\s+)?(?:dessine[rz]?|fai[st]|faire|cr[ée]e[rz]?|illustre[rz]?|esquisse[rz]?|croque[rz]?|"
    r"gribouille[rz]?|draw|make|sketch|doodle|illustrate|create)(?:[- ]moi|[- ]nous)?\s+)?"
    r"(?:(?:un|une|le|la|les|a|an|the|mon|ma|me)\s+)?(?:(?:petit|joli|simple|beau|little|small|simple|nice)\s+)?"
    r"(?:(?:dessin|croquis|illustration|esquisse|drawing|sketch|doodle|picture)\s+(?:simple\s+)?(?:de\s+|d'|du\s+|des\s+|of\s+)?)?"
    r"(?:(?:la|le|les|l'|un|une|a|an|the)\s+)?",
    re.I,
)  # fmt: skip


# a style named at the end of the request is the drawing's look, not its title (« …, style crayon », « à l'aquarelle »)
_STYLE_TAIL = re.compile(
    r"[\s,;]+(?:(?:dans\s+le\s+|en\s+|au\s+)?style\s+(?:crayon|coloriage|croquis|aquarelle|dessin\s+d'enfant)|"
    r"(?:[àa]\s+l'|en\s+)aquarelle|au\s+crayon(?:\s+(?:gris|de\s+couleur))?|fa[cç]on\s+(?:crayon|croquis|aquarelle)|"
    r"in\s+(?:watercolou?rs?|crayon|pencil)|(?:in\s+(?:a\s+)?)?(?:crayon|pencil|watercolou?r|colou?ring)\s+style)$",
    re.I)  # fmt: skip


def _subject_title(text: str, lang: str) -> str:
    s = _ASK_HEAD.sub("", " ".join((text or "").split()), count=1).strip(" .!?:;")
    s = _STYLE_TAIL.sub("", s).strip(" .!?:;,") or s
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
    extra = layout(want, scene["background"], scene["ground"], occupied=scene["items"],
                   hz=scene.get("horizon", HORIZON))[:room]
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
    if len(t) <= 200 and _scene_clause(" ".join(t.split()).strip(" .!?"), {"items": []}):
        return True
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
            return _scene_clause(rest, scene)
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
    got = _scene_clause(rest, scene)
    if got:
        return got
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
                            s["ground"], occupied=s["items"], hz=s.get("horizon", HORIZON))[0]  # fmt: skip
            for key in ("x", "y", "size"):
                if isinstance(item.get(key), (int, float)) and not isinstance(item.get(key), bool):
                    placed[key] = item[key]
            if "x" in item and "y" not in item and L.PRIMS[k].zone != "sky":
                placed["y"] = s.get("horizon", HORIZON) + 6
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
        elif kind in SCENE_OPS:
            s, ch, more = _apply_scene_op(s, op, lang)
            changed = changed or ch
            notes += more
    if not changed:
        return None, notes
    out, dropped = normalize(s, lang=lang)
    return out, notes + dropped


# ---------------------------------------------------------------- edits of the scene itself (v2): « Une autre version »,
# « passe en style crayon », « sous la pluie », « en automne », « fais-le dormir », « ajoute un chapeau de fête »

_REROLL = (r"\b(?:une?\s+autre\s+version|autre\s+version|un\s+autre\s+dessin|another\s+(?:version|one|drawing|take)|"
           r"une\s+variante|variante|autrement|differemment|refais(?:[- ]le|[- ]la)?|redessine(?:[- ]le|[- ]la)?|"
           r"redraw(?:\s+it)?|try\s+again|a\s+different\s+(?:one|version)|surprends?[- ]moi|surprise\s+me)\b")
_FLAT = r"\b(?:en\s+couleurs?\s+normales?|style\s+normal|normal\s+style|sans\s+style|flat|plain\s+colou?rs?)\b"
_CLEAR = r"\b(?:beau\s+temps|sans\s+(?:la\s+)?pluie|il\s+fait\s+beau|soleil\s+qui\s+brille|sunny|clear\s+sky|no\s+rain)\b"
_ACC_ADD = r"\b(?:ajoute\w*|rajoute\w*|mets?|mettre|donne\w*|porte\w*|habille\w*|add|give|put|wear\w*|with|avec)\b"
_SCENE_FILLER = re.compile(
    r"\b(?:passe\w*|style|mode|ambiance|facon|version|fais|fait|faire|rends|rend|mets|met|transforme|qu'il|qu'elle|"
    r"lui|leur|le|la|les|l'|il|elle|un|une|des|de|du|d'|en|au|aux|a|an|the|it|them|make|turn|set|in|into|to|with|"
    r"avec|et|and|maintenant|now|stp|svp|please|plutot|instead|sous|under|tout|dessin|drawing|scene|image|picture|"
    r"peu|bit|un\s+peu|a\s+bit|plus|more|ajoute\w*|rajoute\w*|donne\w*|porte\w*|add|give|put|wear\w*|on|its|son|sa|"
    r"ses|his|her|their|is|be|soit|y|-y|-le|-la|-lui|moi|me|cette|ce|this|that|meme|same|draw|dessine\w*|enleve\w*|as|"
    r""
    r"retire\w*|remove|sans|without|take|off|le\s+temps|weather|saison|season|couleurs?|colou?rs?|tons?|tones?|"
    r"chapeau|hat|ok|oui|yes|super|top|bien|merci|thanks)\b")


def _scene_clause(c: str, scene: dict) -> list[dict] | None:
    """The scene-level operations a clause asks (style, palette, weather, season, setting, composition, pose,
    expression, accessory, another version), or None when the clause asks none of them or is not fully understood."""
    from birds.harness import draw_build as B

    rest = c
    ops: list[dict] = []
    if re.search(_REROLL, rest):
        ops.append({"op": "reroll"})
        rest = re.sub(_REROLL, " ", rest)
    if re.search(_FLAT, rest):
        ops.append({"op": "style", "value": "flat"})
        rest = re.sub(_FLAT, " ", rest)
    if re.search(_CLEAR, rest):
        ops.append({"op": "weather", "value": "clear"})
        rest = re.sub(_CLEAR, " ", rest)
    removing = bool(re.search(rf"\b{_DEL}\b|\b(?:sans|without)\b", rest))
    for rx, acc in B._ACC_WORDS:
        if re.search(rx, rest) and (removing or re.search(_ACC_ADD, rest) or acc == "helmet"):
            ops.append({"op": "accessory", "target": "main", "value": acc, **({"remove": True} if removing else {})})
            rest = re.sub(rx, " ", rest)
    if removing and not any(o["op"] == "accessory" for o in ops) and \
            re.search(r"\b(?:chapeau|bonnet|casque|hat|helmet|accessoires?|accessor\w*)\b", rest):  # fmt: skip
        ops.append({"op": "accessory", "target": "main", "value": "head", "remove": True})
        rest = re.sub(r"\b(?:chapeau|bonnet|casque|hat|helmet|accessoires?|accessor\w*)\b", " ", rest)
    for kind in ("balloon", "flower", "umbrella"):
        if re.search(r"\b(?:lui\s+)?(?:donne\w*|tient|tenir|holds?|holding|give\s+(?:it|him|her))\b", rest):
            for w in named(rest):
                if w["kind"] == kind:
                    ops.append({"op": "accessory", "target": "main", "value": kind})
                    rest = re.sub(rf"(?<![\w-]){re.escape(w['word'])}(?![\w-])", " ", rest)
    for key, op in (("style", "style"), ("palette", "palette"), ("weather", "weather"), ("season", "season"),
                    ("pose", "pose"), ("expression", "expression"), ("composition", "composition"),
                    ("setting", "setting")):  # fmt: skip
        for rx, value in B._WORDS[key]:
            m = re.search(rx, rest)
            if m:
                if key == "setting" and named(rest):
                    break  # « ajoute un canapé » adds a sofa; « dans le salon » moves the drawing indoors
                o = {"op": op, "value": value}
                if op in ("pose", "expression"):
                    o["target"] = "main"
                ops.append(o)
                rest = rest[: m.start()] + " " + rest[m.end():]
                break
    if not ops:
        return None
    s = _SCENE_FILLER.sub(" ", rest)
    s = re.sub(r"[-'’]", " ", s)
    s = _SCENE_FILLER.sub(" ", s)
    return ops if not re.search(r"\w{2,}", s) else None


def _apply_scene_op(s: dict, op: dict, lang: str) -> tuple[dict, bool, list[str]]:
    """One scene-level operation on ``s`` (a copy); (scene, changed, notes)."""
    from birds.harness import draw_build as B
    from birds.harness.draw_more import ACCESSORIES

    kind, v = op.get("op"), str(op.get("value") or "").strip().lower()
    notes: list[str] = []
    if kind == "reroll":
        out = B.reroll(s, lang=lang)
        return (out, True, notes) if out is not None else (s, False, notes)
    if kind in ("style", "palette"):
        values, default = (STYLES, "flat") if kind == "style" else (PALETTES, "vivid")
        if v not in values or s.get(kind, default) == v:
            return s, False, notes
        if v == default:
            s.pop(kind, None)
        else:
            s[kind] = v
        s["asked"] = sorted(set(s.get("asked") or []) | {kind})
        return s, True, notes
    if kind == "weather":
        if v not in WEATHERS or s.get("weather", "clear") == v:
            return s, False, notes
        items = [i for i in s["items"] if not (i["kind"] == "lightning" or i["kind"] == "cloud" and
                                                 (i.get("variant") == "rain" or i.get("color") == "grey"))]  # fmt: skip
        if v in ("rain", "storm", "snow", "cloudy", "fog"):
            items = [i for i in items if i["kind"] != "sun"]
        if v in ("rain", "storm", "cloudy"):
            items += [{"kind": "cloud", "x": x, "y": y, "size": 16, "color": "grey",
                       **({"variant": "rain"} if v != "cloudy" else {})} for x, y in ((22, 10), (58, 8), (86, 14))]
        if v == "storm":
            items.append({"kind": "lightning", "x": 44, "y": 24, "size": 14})
        if v == "snow" and s["ground"] in ("grass", "meadow", "field", "path", "forest"):
            s["ground"] = "snow"
        s["items"] = items
        if v == "clear":
            s.pop("weather", None)
        else:
            s["weather"] = v
        s["asked"] = sorted(set(s.get("asked") or []) | {"weather"})
        return s, True, notes
    if kind == "season":
        if v not in SEASONS or s.get("season", "none") == v:
            return s, False, notes
        B.season_items(s["items"], v, int(s.get("variant") or 0))
        if v == "winter" and s["ground"] in ("grass", "meadow", "field", "path", "forest"):
            s["ground"] = "snow"
        elif v != "winter" and s.get("season") == "winter" and s["ground"] == "snow":
            s["ground"] = "grass"
        if v == "none":
            s.pop("season", None)
        else:
            s["season"] = v
        s["asked"] = sorted(set(s.get("asked") or []) | {"season"})
        return s, True, notes
    if kind in ("setting", "composition"):
        values = SETTINGS if kind == "setting" else COMPOSITIONS
        if v not in values or s.get(kind) == v:
            return s, False, notes
        spec = B.spec_of_scene(s)
        spec[kind] = v
        if kind == "setting" and "composition" not in (s.get("asked") or []):
            spec["composition"] = "auto"
        out = B.build(spec, int(s.get("variant") or 0), lang=lang)
        if out is None:
            return s, False, notes
        out["title"] = s.get("title") or out["title"]
        out["asked"] = sorted(set(s.get("asked") or []) | {kind})
        return out, True, notes
    idx = _match(s, str(op.get("target") or "main"))
    if not idx:
        return s, False, notes
    it = s["items"][idx[0]]
    if kind == "pose":
        if v not in (L.POSES.get(it["kind"]) or ()):
            notes.append(f"{L.PRIMS[it['kind']].fr if lang != 'en' else L.PRIMS[it['kind']].en} ({v})")
            return s, False, notes
        if it.get("pose", L.POSES[it["kind"]][0]) == v:
            return s, False, notes
        if v == L.POSES[it["kind"]][0]:
            it.pop("pose", None)
        else:
            it["pose"] = v
        prim = L.prim_for(it["kind"], it.get("pose", ""), it.get("variant", ""))
        it["acc"] = [a for a in it.get("acc") or [] if ACCESSORIES[a].anchor in prim.anchors]
        if not it["acc"]:
            it.pop("acc")
        return s, True, notes
    if kind == "expression":
        if v not in EXPRESSIONS or it.get("expr", "neutral") == v:
            return s, False, notes
        if v == "neutral":
            it.pop("expr", None)
        else:
            it["expr"] = v
        return s, True, notes
    if kind == "accessory":
        acc = list(it.get("acc") or [])
        if v == "head" and op.get("remove"):
            keep = [a for a in acc if ACCESSORIES[a].anchor != "head"]
            if keep == acc:
                return s, False, notes
            if keep:
                it["acc"] = keep
            else:
                it.pop("acc", None)
            return s, True, notes
        if v not in ACCESSORIES:
            return s, False, notes
        if op.get("remove"):
            if v not in acc:
                return s, False, notes
            acc.remove(v)
        else:
            if v in acc:
                return s, False, notes
            prim = L.prim_for(it["kind"], it.get("pose", ""), it.get("variant", ""))
            if ACCESSORIES[v].anchor not in prim.anchors:
                if ACCESSORIES[v].anchor in L.PRIMS[it["kind"]].anchors and it.get("pose"):
                    it.pop("pose")  # a hat on a sleeping cat: the cat sits up to wear it
                else:
                    notes.append(ACCESSORIES[v].fr if lang != "en" else ACCESSORIES[v].en)
                    return s, False, notes
            acc = [a for a in acc if ACCESSORIES[a].anchor != ACCESSORIES[v].anchor] + [v]
        if acc:
            it["acc"] = acc[-3:]
        else:
            it.pop("acc", None)
        return s, True, notes
    return s, False, notes


# ---------------------------------------------------------------- rendering: whitelisted SVG nodes

TAGS = ("svg", "g", "path", "circle", "ellipse", "rect", "line", "polygon", "text", "title", "desc",
        # the styles' paper and pencil (static filters of fixed values, referenced from the stylesheet only)
        "defs", "filter", "feTurbulence", "feDisplacementMap", "feColorMatrix", "feComposite", "feGaussianBlur")
ATTRS = ("class", "d", "cx", "cy", "r", "rx", "ry", "x", "y", "width", "height", "x1", "y1", "x2", "y2", "points",
         "transform", "stroke-width", "font-size", "text-anchor", "viewBox", "role", "focusable",
         "xmlns", "id", "type", "baseFrequency", "numOctaves", "seed", "in", "in2", "result", "scale",
         "xChannelSelector", "yChannelSelector", "values", "operator", "stdDeviation")  # fmt: skip
_UNDERLAY = {"s:main", "s:skin", "s:green", "s:black", "s:orange", "s:grey", "s:wood", "s:pink", "s:purple",
             "s:white"}  # fmt: skip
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


def _cls(c: str, tone: int = 0) -> str:
    if c == "main":
        return "m"
    if c == "skin" and tone:
        return f"skin{tone + 1}"
    return c


def _eye_nodes(part: L.Part, expr: str) -> list:
    """The eyes as the expression asks: open (a dot), closed (sleepy, asleep), smiling (^ ^) or wide (surprised)."""
    out = []
    for sh in part.shapes:
        if sh[0] != "c":
            out.append(_shape(sh))
            continue
        x, y, r = sh[1], sh[2], sh[3]
        if expr == "sleepy":
            out.append(["path", {"class": "dr-s-ink", "stroke-width": _f(max(1.2, r * 0.75)),
                                 "d": f"M {_f(x - r * 1.2)} {_f(y)} Q {_f(x)} {_f(y + r * 1.3)} {_f(x + r * 1.2)} {_f(y)}"}])
        elif expr == "happy":
            out.append(["path", {"class": "dr-s-ink", "stroke-width": _f(max(1.2, r * 0.75)),
                                 "d": f"M {_f(x - r * 1.2)} {_f(y + r * 0.4)} Q {_f(x)} {_f(y - r * 1.4)} "
                                      f"{_f(x + r * 1.2)} {_f(y + r * 0.4)}"}])  # fmt: skip
        elif expr == "surprised":
            out.append(["circle", {"class": "dr-f-ink", "cx": _f(x), "cy": _f(y), "r": _f(r * 1.4)}])
        else:
            out.append(["circle", {"class": "dr-f-ink", "cx": _f(x), "cy": _f(y), "r": _f(r)}])
    return out


def _part_nodes(part: L.Part, scale: float, expr: str = "", tone: int = 0) -> list:
    if part.cls == "eye":
        return _eye_nodes(part, expr)
    if part.cls == "shine":
        if expr in ("sleepy", "happy"):
            return []
        part = L.Part("white", part.shapes, part.width, False)
    shapes = [_shape(s) for s in part.shapes]
    if part.cls.startswith("s:"):
        color = _cls(part.cls[2:], tone)
        out = []
        if part.cls in _UNDERLAY:
            w = part.width + OUTLINE_PX / max(scale, 0.01)
            out.append(["g", {"class": "dr-su", "stroke-width": _f(w)}, *[list(x) for x in shapes]])
        out.append(["g", {"class": f"dr-s-{color}", "stroke-width": _f(part.width)}, *shapes])
        return out
    if part.cls in L.OVERLAYS or part.cls == "pane":
        cls = "dr-pane" if part.cls == "pane" else f"dr-{part.cls}"
        if part.cls in ("glass", "pane"):
            cls += " dr-o"
        return [["g", {"class": cls}, *shapes]] if len(shapes) > 1 else [[shapes[0][0], {**shapes[0][1], "class": cls}]]
    color = _cls(part.cls, tone)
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
# the far hills' outlines (three, the variant picks one): drawn on the horizon, in a hazy tint
_HILLS = (
    "M0 {h} C 90 {a} 210 {a} 300 {h} C 390 {b} 520 {b} 620 {h} C 690 {c} 760 {c} 800 {h}",
    "M0 {h} C 60 {c} 180 {b} 260 {h} C 360 {a} 520 {a} 600 {h} C 680 {b} 760 {c} 800 {h}",
    "M0 {h} C 120 {b} 230 {b} 330 {h} C 410 {c} 470 {c} 540 {h} C 620 {a} 760 {a} 800 {h}",
)
_FAR = {"countryside", "meadow", "farm", "garden", "park", "snow", "mountains", "forest", "desert", "beach", "city"}


def _far_layers(setting: str, hz: float, v: int, bg: str) -> list:
    """What stands far away on the horizon: hills, a tree line, a mountain range, a skyline, dunes, the sea."""
    hzp = hz * PX
    out: list = []
    if setting in ("countryside", "meadow", "farm", "garden", "park", "snow"):
        d = _HILLS[v % 3].format(h=_f(hzp + 4), a=_f(hzp - 70), b=_f(hzp - 46), c=_f(hzp - 28))
        out.append(["path", {"class": "dr-far" + ("-snow" if setting == "snow" else ""),
                             "d": d + f" L 800 {_f(hzp + 10)} L 0 {_f(hzp + 10)} Z"}])  # fmt: skip
    elif setting == "forest":
        trees = []
        for i in range(17):
            x = i * 50 + (v * 13) % 30 - 10
            hh = 50 + (i * 37 + v * 11) % 40
            if (i + v) % 3:
                trees.append(["polygon", {"points": f"{_f(x - 24)},{_f(hzp + 4)} {_f(x)},{_f(hzp - hh)} {_f(x + 24)},"
                                                    f"{_f(hzp + 4)}"}])  # fmt: skip
            else:
                trees.append(["circle", {"cx": _f(x), "cy": _f(hzp - hh * 0.55), "r": _f(hh * 0.45)}])
                trees.append(["rect", {"x": _f(x - 4), "y": _f(hzp - hh * 0.3), "width": "8", "height": _f(hh * 0.3 + 4)}])
        out.append(["g", {"class": "dr-far-trees"}, *trees])
    elif setting == "mountains":
        pts = [(0, hzp + 4), (90, hzp - 120 - 20 * (v % 2)), (200, hzp - 40), (330, hzp - 170), (470, hzp - 50),
               (600, hzp - 140 + 20 * (v % 3)), (720, hzp - 60), (800, hzp - 90), (800, hzp + 4)]  # fmt: skip
        out.append(["polygon", {"class": "dr-far-mtn", "points": " ".join(f"{_f(x)},{_f(y)}" for x, y in pts)}])
        caps = []
        for (_x0, y0), (x1, y1), (_x2, y2) in zip(pts, pts[1:], pts[2:], strict=False):
            if y1 < y0 and y1 < y2 and y1 < hzp - 100:
                caps.append(["polygon", {"points": f"{_f(x1)},{_f(y1)} {_f(x1 - 24)},{_f(y1 + 26)} {_f(x1 - 8)},"
                                                   f"{_f(y1 + 20)} {_f(x1)},{_f(y1 + 30)} {_f(x1 + 10)},{_f(y1 + 20)} "
                                                   f"{_f(x1 + 26)},{_f(y1 + 28)}"}])  # fmt: skip
        out.append(["g", {"class": "dr-far-caps"}, *caps])
    elif setting == "city":
        blocks, lights = [], []
        x = -10
        i = 0
        while x < 810:
            w = 50 + (i * 29 + v * 17) % 50
            hh = 90 + (i * 53 + v * 23) % 140
            blocks.append(["rect", {"x": _f(x), "y": _f(hzp - hh), "width": _f(w), "height": _f(hh + 6)}])
            for wy in range(int(hzp - hh + 14), int(hzp - 10), 26):
                for wx in range(int(x + 8), int(x + w - 12), 18):
                    if (wx * 7 + wy * 3 + v) % 5 < 2:
                        lights.append(["rect", {"x": str(wx), "y": str(wy), "width": "8", "height": "10"}])
            x += w + 4
            i += 1
        out.append(["g", {"class": "dr-far-city"}, *blocks])
        out.append(["g", {"class": "dr-far-lights"}, *lights[:60]])
    elif setting == "desert":
        d = _HILLS[(v + 1) % 3].format(h=_f(hzp + 4), a=_f(hzp - 40), b=_f(hzp - 22), c=_f(hzp - 14))
        out.append(["path", {"class": "dr-far-sand", "d": d + f" L 800 {_f(hzp + 10)} L 0 {_f(hzp + 10)} Z"}])
    elif setting == "beach":
        out.append(["rect", {"class": "dr-gr-water", "x": "0", "y": _f(hzp - 2), "width": "800", "height": "60"}])
        out.append(["path", {"class": "dr-gr-wave", "d": f"M 80 {_f(hzp + 14)} q 15 -6 30 0 q 15 6 30 0 M 420 "
                                                         f"{_f(hzp + 26)} q 15 -6 30 0 q 15 6 30 0"}])  # fmt: skip
    return out


def _ground(ground: str, hz: float, v: int, setting: str) -> list:
    hzp = hz * PX
    out: list = []
    if setting == "beach" and ground == "sand":
        hzp += 52
    if ground in ("grass", "meadow", "field", "path", "forest"):
        cls = "dr-gr-forest" if ground == "forest" else "dr-gr-grass"
        bump = (16, 10, 22)[v % 3]
        out.append(["path", {"class": cls, "d": f"M0 {_f(hzp)} Q 200 {_f(hzp - bump)} 400 {_f(hzp - 2)} T 800 "
                                                f"{_f(hzp - 6)} L 800 600 L 0 600 Z"}])  # fmt: skip
        out.append(["path", {"class": cls + "2", "d": f"M0 {_f(hzp + 60)} Q 250 {_f(hzp + 40)} 520 {_f(hzp + 58)} "
                                                     f"T 800 {_f(hzp + 50)} L 800 600 L 0 600 Z"}])  # fmt: skip
        room = max(20.0, 600 - hzp - 20)
        if ground == "meadow":
            dots = [["circle", {"cx": str((i * 131 + v * 37) % 790 + 5), "cy": _f(hzp + 14 + (i * 47) % room),
                                "r": "3.2"}] for i in range(26)]  # fmt: skip
            out.append(["g", {"class": "dr-gr-dots"}, *dots])
        elif ground == "field":
            rows = " ".join(f"M {_f(400 + (x - 400) * 0.25)} {_f(hzp + 6)} L {_f(x)} 600" for x in range(-400, 1240, 110))
            out.append(["path", {"class": "dr-gr-rows", "d": rows}])
        elif ground == "path":
            sx = (420, 360, 460)[v % 3]
            out.append(["path", {"class": "dr-gr-path", "d": f"M {sx - 10} {_f(hzp + 2)} Q {sx - 120} {_f(hzp + 80)} "
                                                             f"{sx + 40} {_f(hzp + 120)} T {sx - 60} 600 L {sx + 120} 600 "
                                                             f"Q {sx + 160} {_f(hzp + 120)} {sx + 30} {_f(hzp + 70)} Q "
                                                             f"{sx - 30} {_f(hzp + 30)} {sx + 10} {_f(hzp + 2)} Z"}])  # fmt: skip
        elif ground == "forest":
            dots = [["ellipse", {"cx": str((i * 113 + v * 41) % 790 + 5), "cy": _f(hzp + 16 + (i * 59) % room),
                                 "rx": "6", "ry": "3"}] for i in range(18)]  # fmt: skip
            out.append(["g", {"class": "dr-gr-leaves"}, *dots])
    elif ground == "sand":
        out.append(["path", {"class": "dr-gr-sand", "d": f"M0 {_f(hzp)} Q 300 {_f(hzp - 12)} 800 {_f(hzp - 2)} L 800 600 "
                                                         "L 0 600 Z"}])  # fmt: skip
        out.append(["path", {"class": "dr-gr-ripple", "d": f"M 60 {_f(hzp + 60)} q 40 -10 80 0 M 520 {_f(hzp + 90)} "
                                                           f"q 40 -10 80 0 M 280 {_f(hzp + 130)} q 40 -10 80 0"}])  # fmt: skip
    elif ground == "snow":
        out.append(["path", {"class": "dr-gr-snow", "d": f"M0 {_f(hzp)} Q 220 {_f(hzp - 18)} 430 {_f(hzp - 4)} T 800 "
                                                         f"{_f(hzp - 8)} L 800 600 L 0 600 Z"}])  # fmt: skip
        out.append(["path", {"class": "dr-gr-snowshade", "d": f"M0 {_f(hzp + 70)} Q 300 {_f(hzp + 50)} 800 "
                                                              f"{_f(hzp + 80)} L 800 600 L 0 600 Z"}])  # fmt: skip
    elif ground == "road":
        out.append(["rect", {"class": "dr-gr-grass", "x": "0", "y": _f(hzp), "width": "800", "height": _f(600 - hzp)}])
        out.append(["rect", {"class": "dr-gr-road", "x": "0", "y": _f(hzp + 40), "width": "800", "height": "90"}])
        out.append(["path", {"class": "dr-gr-dash", "d": f"M0 {_f(hzp + 85)} L 800 {_f(hzp + 85)}"}])
    elif ground == "street":
        out.append(["rect", {"class": "dr-gr-walk", "x": "0", "y": _f(hzp), "width": "800", "height": _f(600 - hzp)}])
        out.append(["rect", {"class": "dr-gr-road", "x": "0", "y": _f(hzp + 70), "width": "800", "height": "96"}])
        out.append(["path", {"class": "dr-gr-dash", "d": f"M0 {_f(hzp + 118)} L 800 {_f(hzp + 118)}"}])
    elif ground == "water":
        out.append(["rect", {"class": "dr-gr-water", "x": "0", "y": _f(hzp), "width": "800", "height": _f(600 - hzp)}])
        out.append(["path", {"class": "dr-gr-wave", "d": " ".join(
            f"M{x} {_f(hzp + y)} q 15 -8 30 0 q 15 8 30 0" for x, y in ((60, 30), (300, 60), (560, 26), (180, 110),
                                                                        (460, 130), (680, 90)))}])  # fmt: skip
    elif ground == "seabed":
        out.append(["path", {"class": "dr-gr-sand", "d": f"M0 {_f(hzp)} Q 200 {_f(hzp - 20)} 420 {_f(hzp - 4)} T 800 "
                                                         f"{_f(hzp - 10)} L 800 600 L 0 600 Z"}])  # fmt: skip
        out.append(["path", {"class": "dr-gr-ripple", "d": f"M 90 {_f(hzp + 30)} q 40 -10 80 0 M 560 {_f(hzp + 40)} "
                                                           f"q 40 -10 80 0"}])  # fmt: skip
    elif ground == "floor":
        out.append(["rect", {"class": "dr-floor", "x": "0", "y": _f(hzp), "width": "800", "height": _f(600 - hzp)}])
        out.append(["path", {"class": "dr-floor-line", "d": " ".join(f"M 0 {_f(hzp + y)} L 800 {_f(hzp + y)}"
                                                                     for y in (34, 76, 126))}])  # fmt: skip
        out.append(["rect", {"class": "dr-baseboard", "x": "0", "y": _f(hzp - 8), "width": "800", "height": "10"}])
    return out


def _background(bg: str, ground: str, scene: dict | None = None) -> list:
    scene = scene or {}
    hz = scene.get("horizon", HORIZON)
    hzp = hz * PX
    v = scene.get("variant", 0) or 0
    setting = scene.get("setting", "")
    weather = scene.get("weather", "")
    out: list = [["rect", {"class": f"dr-sky-{bg}", "x": "0", "y": "0", "width": "800", "height": "600"}]]
    if bg == "sunset":
        out.append(["rect", {"class": "dr-sky-sunset2", "x": "0", "y": _f(hzp - 190), "width": "800", "height": "200"}])
        out.append(["circle", {"class": "dr-glow", "cx": "400", "cy": _f(hzp - 6), "r": "130"}])
    elif bg == "dawn":
        out.append(["rect", {"class": "dr-sky-dawn2", "x": "0", "y": _f(hzp - 150), "width": "800", "height": "160"}])
    elif bg in ("night", "space"):
        out.append(["g", {"class": "dr-twinkle"}, *[["circle", {"cx": str(x), "cy": str(y), "r": "2.2" if i % 3 else "3"}]
                                                    for i, (x, y) in enumerate(_STARS_BG) if y < hzp - 20]])  # fmt: skip
    elif bg == "room":
        out.append(["rect", {"class": f"dr-wall dr-wall-{v % 3}", "x": "0", "y": "0", "width": "800", "height": _f(hzp)}])
        if v % 2 == 0:
            out.append(["path", {"class": "dr-wallpaper", "d": " ".join(f"M {x} 0 L {x} {_f(hzp)}"
                                                                        for x in range(40, 800, 80))}])  # fmt: skip
    elif bg == "underwater":
        out.append(["rect", {"class": "dr-deep", "x": "0", "y": "220", "width": "800", "height": "380"}])
        out.append(["g", {"class": "dr-rays"}, *[["polygon", {"points": f"{x},0 {x + 60},0 {x - 60 + 30 * (i % 2)},"
                                                                        f"{_f(hzp)} {x - 140},{_f(hzp)}"}]
                                                 for i, x in enumerate((120 + v % 4 * 30, 420 - v % 4 * 20, 680))]])
        out.append(["g", {"class": "dr-bubble"}, *[["circle", {"cx": str((i * 167 + v * 53) % 760 + 20),
                                                               "cy": str((i * 89) % 380 + 40), "r": str(4 + i % 4)}]
                                                   for i in range(9)]])  # fmt: skip
    elif bg in ("day", "sea", "snow"):
        out.append(["rect", {"class": "dr-sky-haze", "x": "0", "y": _f(hzp - 140), "width": "800", "height": "140"}])
    if scene.get("style") == "crayon" and bg in ("day", "sea", "snow", "dawn", "sunset"):
        # a child's drawing: the paper left white, the sky a band of colour at the top (the stylesheet whitens the sky)
        out.insert(1, ["path", {"class": f"dr-sky-{bg} dr-cr-band", "d": "M 0 0 L 800 0 L 800 70 Q 600 92 400 74 "
                                                                       "Q 200 58 0 86 Z"}])  # fmt: skip
    if weather in ("cloudy", "rain", "storm", "fog") and bg not in ("room", "underwater", "space", "white", "paper"):
        out.append(["rect", {"class": f"dr-overcast dr-overcast-{weather}", "x": "0", "y": "0", "width": "800",
                             "height": _f(hzp + 10)}])  # fmt: skip
    if setting in _FAR and ground != "none":
        out += _far_layers(setting, hz, v, bg)
    out += _ground(ground, hz, v, setting)
    if bg == "night" and ground not in ("none", "floor"):
        out.append(["rect", {"class": "dr-veil", "x": "0", "y": _f(hzp - 120), "width": "800", "height": _f(720 - hzp)}])
    return out


_NO_SHADOW = {"hill", "mountain", "river", "lake", "rug", "blanket", "grass_tuft", "volcano", "rainbow", "fence",
              "flower", "tulip", "seaweed", "coral", "bridge", "torii", "building", "house", "castle", "school",
              "sunflower", "shell", "starfish", "mushroom", "text", "bookshelf", "door", "fireplace", "street_lamp",
              "carrot", "tree", "pine", "palm", "cherry_tree", "cactus"}  # fmt: skip


def _acc_nodes(acc, prim: L.Prim, s: float) -> list:
    anc = prim.anchors.get(acc.anchor)
    if not anc:
        return []
    ax, ay, aw = anc
    f = aw / (20.0 if acc.anchor == "eyes" else 40.0)
    g: list = ["g", {"transform": f"translate({_f(ax)} {_f(ay)}) scale({_f4(f)})"}]
    for part in acc.parts:
        g += _part_nodes(part, s * f)
    return [g]


def _item_nodes(it: dict, ground: str = "grass") -> list:
    from birds.harness.draw_more import ACCESSORIES

    k = it["kind"]
    p = L.prim_for(k, it.get("pose", ""), it.get("variant", ""))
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
    grounded = p.anchor == "base" and ground not in ("none", "water") and p.zone not in ("sky", "wall")
    if grounded and k not in _NO_SHADOW and it.get("layer", 1) != 0 and it.get("role") != "subject" or \
            grounded and it.get("role") == "subject":  # fmt: skip
        rx = max(6.0, it["size"] * min(p.width, 2.2) * PX * 0.36)
        out.append(["ellipse", {"class": "dr-shadow", "cx": _f(x), "cy": _f(y - 1), "rx": _f(rx),
                                "ry": _f(max(3, rx * 0.13))}])  # fmt: skip
    tf += f" scale({_f4(sx)} {_f4(s)})"
    g: list = ["g", {"class": f"dr-it dr-c-{color}", "transform": tf}]
    expr = it.get("expr") or ("sleepy" if it.get("pose") == "sleep" else "")
    tone = int(it.get("tone") or 0)
    accs = [ACCESSORIES[a] for a in it.get("acc") or [] if a in ACCESSORIES]
    for acc in accs:
        if acc.back:
            g += _acc_nodes(acc, p, s)
    for part in p.parts:
        g += _part_nodes(part, s, expr, tone)
    for acc in accs:
        if not acc.back:
            g += _acc_nodes(acc, p, s)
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


def _weather_nodes(scene: dict) -> list:
    """Rain, snow, fog, wind and autumn leaves over the drawing (a few hundred bytes, one class each)."""
    w, v = scene.get("weather", ""), scene.get("variant", 0) or 0
    out: list = []
    if scene["background"] in ("room", "underwater", "white", "paper"):
        return out
    if w in ("rain", "storm"):
        d = " ".join(f"M {(i * 97 + v * 31) % 830 - 10} {(i * 53 + v * 7) % 580 + 6} l -9 24" for i in range(54))
        out.append(["path", {"class": "dr-rain", "d": d}])
    elif w == "snow":
        out.append(["g", {"class": "dr-flake"}, *[["circle", {"cx": str((i * 113 + v * 29) % 790 + 5),
                                                             "cy": str((i * 71 + v * 13) % 590 + 5),
                                                             "r": str(3 + i % 3)}] for i in range(46)]])  # fmt: skip
    elif w == "fog":
        hz = scene.get("horizon", HORIZON) * PX
        out.append(["g", {"class": "dr-fog"}, *[["rect", {"x": str(x), "y": _f(hz + dy), "width": str(wd),
                                                          "height": "34", "rx": "17"}]
                                                for x, dy, wd in ((-40, -60, 520), (300, -20, 560), (-60, 30, 600),
                                                                  (380, 80, 480))]])  # fmt: skip
    elif w == "wind":
        out.append(["path", {"class": "dr-wind", "d": " ".join(f"M {x} {y} q 40 -16 80 0 t 80 0 q 20 -14 4 -24"
                                                               for x, y in ((60 + v % 5 * 20, 120), (420, 70),
                                                                            (300, 210)))}])  # fmt: skip
    if scene.get("season") == "autumn" and w != "snow" and scene.get("ground") not in ("none", "water", "floor"):
        leaves = []
        for i in range(9):
            cx, cy = (i * 157 + v * 41) % 760 + 20, (i * 83 + v * 17) % 360 + 60
            leaves.append(["ellipse", {"class": f"dr-f-{('orange', 'red', 'yellow')[i % 3]}", "cx": str(cx),
                                       "cy": str(cy), "rx": "7", "ry": "4",
                                       "transform": f"rotate({(i * 47) % 180} {cx} {cy})"}])  # fmt: skip
        out.append(["g", {"class": "dr-falling"}, *leaves])
    return out


# the styles' filters: fixed values, no reference out of the drawing (no href, no image); the stylesheet applies them
_FILTERS = {
    "crayon": ["filter", {"id": "dr-fx-crayon", "x": "-2%", "y": "-2%", "width": "104%", "height": "104%"},
               ["feTurbulence", {"type": "fractalNoise", "baseFrequency": "0.011", "numOctaves": "2",
                                 "seed": "19", "result": "gesture"}],
               ["feDisplacementMap", {"in": "SourceGraphic", "in2": "gesture", "scale": "5", "xChannelSelector": "R",
                                      "yChannelSelector": "G", "result": "stroke"}],
               ["feTurbulence", {"type": "fractalNoise", "baseFrequency": "0.035", "numOctaves": "2", "seed": "7",
                                 "result": "w"}],
               ["feDisplacementMap", {"in": "stroke", "in2": "w", "scale": "8", "xChannelSelector": "R",
                                      "yChannelSelector": "G", "result": "d"}],
               ["feTurbulence", {"type": "fractalNoise", "baseFrequency": "0.7", "numOctaves": "2", "seed": "3",
                                 "result": "g"}],
               ["feColorMatrix", {"in": "g", "type": "matrix",
                                  "values": "0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 -1.8 2.05", "result": "m"}],
               ["feComposite", {"in": "d", "in2": "m", "operator": "in"}]],
    "pencil": ["filter", {"id": "dr-fx-pencil", "x": "-2%", "y": "-2%", "width": "104%", "height": "104%"},
               ["feTurbulence", {"type": "fractalNoise", "baseFrequency": "0.011", "numOctaves": "2",
                                 "seed": "23", "result": "gesture"}],
               ["feDisplacementMap", {"in": "SourceGraphic", "in2": "gesture", "scale": "4", "xChannelSelector": "R",
                                      "yChannelSelector": "G", "result": "stroke"}],
               ["feTurbulence", {"type": "fractalNoise", "baseFrequency": "0.05", "numOctaves": "2", "seed": "11",
                                 "result": "w"}],
               ["feDisplacementMap", {"in": "stroke", "in2": "w", "scale": "4", "xChannelSelector": "R",
                                      "yChannelSelector": "G", "result": "d"}],
               ["feTurbulence", {"type": "fractalNoise", "baseFrequency": "1.2", "numOctaves": "1", "seed": "5",
                                 "result": "g"}],
               ["feColorMatrix", {"in": "g", "type": "matrix",
                                  "values": "0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 -3 2.7", "result": "m"}],
               ["feComposite", {"in": "d", "in2": "m", "operator": "in"}]],
    "watercolor": ["filter", {"id": "dr-fx-watercolor", "x": "-3%", "y": "-3%", "width": "106%", "height": "106%"},
                   ["feTurbulence", {"type": "fractalNoise", "baseFrequency": "0.018", "numOctaves": "3", "seed": "4",
                                     "result": "w"}],
                   ["feDisplacementMap", {"in": "SourceGraphic", "in2": "w", "scale": "10", "xChannelSelector": "R",
                                          "yChannelSelector": "B", "result": "d"}],
                   ["feGaussianBlur", {"in": "d", "stdDeviation": "1.3"}]],
}  # fmt: skip


def render(scene: dict, *, title: str = "", alt: str = "") -> list:
    """The drawing as a node tree [tag, {attrs}, *children] (strings are text), every tag and attribute from the
    whitelist above; the browser builds it with createElementNS and checks it again (static/draw.js)."""
    style = scene.get("style") or "flat"
    cls = f"dr-svg dr-bg-{scene['background']} dr-style-{style} dr-t-{scene.get('time') or 'day'}"
    for key in ("palette", "season", "weather"):
        if scene.get(key):
            cls += f" dr-{key[:3]}-{scene[key]}"
    root: list = ["svg", {"viewBox": "0 0 800 600", "class": cls, "role": "img", "focusable": "false"}]
    root.append(["title", {}, title or scene.get("title", "")])
    if alt:
        root.append(["desc", {}, alt])
    if style in _FILTERS:
        root.append(["defs", {}, _FILTERS[style]])
    items = ["g", {"class": "dr-items"}]
    for it in scene["items"]:
        items += _item_nodes(it, scene["ground"])
    back = ["g", {"class": "dr-back"}, *_background(scene["background"], scene["ground"], scene)]
    tone = ["g", {"class": "dr-tone"}, back, items]
    wx = _weather_nodes(scene)
    if wx:
        tone.append(["g", {"class": "dr-wx"}, *wx])
    if style in _FILTERS:  # the paper under a style's wobbly edges (never the page's own background)
        root.append(["rect", {"class": "dr-paper", "x": "0", "y": "0", "width": "800", "height": "600"}])
    root.append(["g", {"class": "dr-scene"}, tone])
    return root


_ID = re.compile(r"^dr-fx-[a-z]+$")


def check_nodes(node) -> bool:
    """Every tag, attribute and value in the whitelist (no url(), no href, no script, no event handler)."""
    if isinstance(node, str):
        return True
    if not isinstance(node, list) or not node or node[0] not in TAGS or not isinstance(node[1], dict):
        return False
    for k, v in node[1].items():
        if k not in ATTRS or not isinstance(v, str) or re.search(r"url\s*\(|javascript:|[<>\"]", v, re.I):
            return False
        if k == "id" and not _ID.match(v):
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
    "sky": "#bfe3fb", "leaf": "#3e9d4f", "wood": "#a8693a", "gold": "#e9b524", "skin2": "#d9a072",
    "skin3": "#8f5c3c", "stone": "#a9a49b", "glow": "#ffd35c",
}  # fmt: skip
SKY = {"day": "#cfeafd", "night": "#1b2445", "sunset": "#f6b37f", "sea": "#cfeafd", "snow": "#e6eef6",
       "paper": "#fbf6ea", "white": "#ffffff", "space": "#10142b", "dawn": "#f8d6c8", "room": "#f1e4d0",
       "underwater": "#6fbde6"}  # fmt: skip
# the backdrop's colours (grounds, far layers, rooms, weather), light theme; scripts/draw_css.py holds the dark set
SCENE = {
    "grass": "#7cc66b", "grass2": "#5fae55", "sand": "#efd59a", "snow": "#fbfdff", "snowshade": "#e4edf6",
    "road": "#6b7180", "walk": "#c9cdd4", "water": "#4f9fe0", "wave": "#e8f4ff", "forest": "#5aa25c",
    "forest2": "#47904d", "leaves": "#c48a43", "path": "#e9d4a3", "rows": "#4f9a4b", "dots": "#fff3a6",
    "ripple": "#d8bc7c", "far": "#a8d79c", "far-snow": "#e4edf6", "far-trees": "#79b487", "far-mtn": "#a3b6cf",
    "far-city": "#b8c3d4", "far-sand": "#f4ddab", "wall0": "#f4e4cd", "wall1": "#dde9da", "wall2": "#dce5f3",
    "floor": "#c99a6a", "floor-line": "#a97a4c", "deep": "#2b7fba", "pane": "#bfe3fb",
}  # fmt: skip


def css_rules(c) -> list[str]:
    """The drawing's stylesheet, one rule per string; ``c(name)`` gives a colour (a value for the downloaded file,
    a ``var(--dr-name)`` for the page: scripts/draw_css.py). Only local references: the styles' filters live in the
    drawing itself (``url(#dr-fx-…)``)."""
    ink = c("ink")
    r = [
        f".dr-o{{stroke:{ink};stroke-width:2.6;paint-order:stroke;stroke-linejoin:round;vector-effect:non-scaling-stroke}}",
        f".dr-ou{{fill:{ink};stroke:{ink};stroke-width:2.6;stroke-linejoin:round;vector-effect:non-scaling-stroke}}",
        f".dr-su{{fill:none;stroke:{ink};stroke-linecap:round;stroke-linejoin:round}}",
        ".dr-shade{fill:#000;fill-opacity:.14}", ".dr-light{fill:#fff;fill-opacity:.38}",
        ".dr-shadow{fill:#000;fill-opacity:.13}",
        f".dr-glass{{fill:{c('sky')};fill-opacity:.32}}", f".dr-pane{{fill:{c('pane')}}}",
        "[class^=dr-s-],[class*=' dr-s-']{fill:none;stroke-linecap:round;stroke-linejoin:round}",
        f".dr-txt{{font-family:Inter,Arial,sans-serif;font-weight:700;fill:{ink}}}",
        f".dr-lab{{font-family:Inter,Arial,sans-serif;font-weight:600;fill:{ink};stroke:#fff;stroke-width:4;"
        "paint-order:stroke}",
        f".dr-txt-in{{fill:{ink};font-weight:600}}",
        ".dr-twinkle{fill:#fff;fill-opacity:.85}", ".dr-sky-haze{fill:#fff;fill-opacity:.25}",
        ".dr-sky-sunset2{fill:#f48fa0;fill-opacity:.55}", ".dr-glow{fill:#ffe08a;fill-opacity:.55}",
        ".dr-sky-dawn2{fill:#ffe9a8;fill-opacity:.6}",
        ".dr-gr-dash{stroke:#fff;stroke-width:5;stroke-dasharray:36 26}",
        f".dr-gr-wave{{fill:none;stroke:{c('wave')};stroke-width:3;stroke-linecap:round}}",
        f".dr-gr-rows{{fill:none;stroke:{c('rows')};stroke-width:7;stroke-opacity:.55}}",
        f".dr-gr-ripple{{fill:none;stroke:{c('ripple')};stroke-width:3;stroke-linecap:round}}",
        f".dr-gr-dots{{fill:{c('dots')}}}", f".dr-gr-leaves{{fill:{c('leaves')};fill-opacity:.7}}",
        f".dr-far-caps{{fill:{c('snow')}}}", ".dr-far-lights{fill:#fff;fill-opacity:.45}",
        f".dr-wall-0{{fill:{c('wall0')}}}", f".dr-wall-1{{fill:{c('wall1')}}}", f".dr-wall-2{{fill:{c('wall2')}}}",
        ".dr-wallpaper{fill:none;stroke:#fff;stroke-width:12;stroke-opacity:.35}",
        f".dr-floor{{fill:{c('floor')}}}", f".dr-floor-line{{fill:none;stroke:{c('floor-line')};stroke-width:2.5}}",
        f".dr-baseboard{{fill:#fff;stroke:{c('floor-line')};stroke-width:1.5}}",
        f".dr-deep{{fill:{c('deep')};fill-opacity:.55}}", ".dr-rays{fill:#fff;fill-opacity:.13}",
        ".dr-bubble{fill:#fff;fill-opacity:.15;stroke:#eaf7ff;stroke-width:2.5}",
        ".dr-overcast{fill:#7d8799;fill-opacity:.28}", ".dr-overcast-storm{fill:#283046;fill-opacity:.5}",
        ".dr-overcast-fog{fill:#fff;fill-opacity:.35}", ".dr-veil{fill:#141b36;fill-opacity:.38}",
        ".dr-rain{fill:none;stroke:#6f93c4;stroke-width:3;stroke-linecap:round;stroke-opacity:.75}",
        ".dr-flake{fill:#fff;stroke:#c9d6e4;stroke-width:1}", ".dr-fog{fill:#fff;fill-opacity:.5}",
        ".dr-wind{fill:none;stroke:#fff;stroke-width:4;stroke-linecap:round;stroke-opacity:.85}",
        # the time of day through the windows; the city's windows lit at night
        f".dr-t-night .dr-pane,.dr-bg-night .dr-pane{{fill:{c('glow')}}}",
        f".dr-t-sunset .dr-pane{{fill:{c('sky-sunset')}}}",
        f".dr-t-night .dr-far-lights{{fill:{c('glow')};fill-opacity:.95}}",
        ".dr-t-night .dr-wall,.dr-t-night .dr-floor{filter:brightness(.72)}",
        # the seasons on the ground
        ".dr-sea-autumn .dr-gr-grass,.dr-sea-autumn .dr-far{fill:#c4b25a}",
        ".dr-sea-autumn .dr-gr-grass2{fill:#ad9b49}", ".dr-sea-autumn .dr-far-trees{fill:#c98a4b}",
        ".dr-sea-spring .dr-gr-grass{fill:#8fd877}",
        # the palettes
        ".dr-pal-pastel .dr-tone{filter:saturate(.55) brightness(1.12)}",
        ".dr-pal-warm .dr-tone{filter:sepia(.28) saturate(1.3) hue-rotate(-10deg)}",
        ".dr-pal-cool .dr-tone{filter:hue-rotate(14deg) saturate(.8) brightness(1.03)}",
        ".dr-pal-mono .dr-tone{filter:grayscale(1) contrast(1.05)}",
    ]  # fmt: skip
    r += [f".dr-sky-{k}{{fill:{c('sky-' + k)}}}" for k in SKY]
    r += [f".dr-gr-{k}{{fill:{c(k)}}}" for k in ("grass", "grass2", "sand", "snow", "snowshade", "road", "walk",
                                                  "water", "path", "forest", "forest2")]  # fmt: skip
    r += [f".dr-{k}{{fill:{c(k)}}}" for k in ("far", "far-snow", "far-trees", "far-mtn", "far-city", "far-sand")]
    r += [f".dr-f-{k}{{fill:{c(k)}}}.dr-s-{k}{{stroke:{c(k)}}}" for k in LIGHT]
    r += [f".dr-c-{k} .dr-f-m{{fill:{c(k)}}}.dr-c-{k} .dr-s-m{{stroke:{c(k)}}}" for k in PALETTE]
    r += [f".dr-c-{k} .dr-txt{{fill:{c(k)}}}" for k in PALETTE if k != "white"]
    r.append(".dr-t-night .dr-far,.dr-t-night .dr-far-trees,.dr-t-night .dr-far-city,.dr-t-night .dr-far-mtn,"
             ".dr-t-night .dr-far-sand{filter:brightness(.55)}")
    r += [
        # the styles: a colouring page (everything white, the ink only), crayons, a pencil sketch, a watercolour
        ".dr-style-line .dr-tone [class*=dr-f-],.dr-style-line .dr-pane,.dr-style-line .dr-back *{fill:#fff}",
        f".dr-style-line .dr-back *{{stroke:{ink};stroke-width:2.5;fill-opacity:1}}",
        ".dr-style-line .dr-back > rect:first-child{stroke:none}",
        ".dr-style-line .dr-shade,.dr-style-line .dr-light,.dr-style-line .dr-shadow,.dr-style-line .dr-glass,"
        ".dr-style-line .dr-overcast,.dr-style-line .dr-falling{fill:none}",
        ".dr-style-line .dr-s-m,.dr-style-line .dr-s-skin,.dr-style-line .dr-s-green,.dr-style-line .dr-s-orange,"
        ".dr-style-line .dr-s-grey,.dr-style-line .dr-s-wood,.dr-style-line .dr-s-pink,.dr-style-line .dr-s-purple,"
        ".dr-style-line .dr-s-white,.dr-style-line .dr-s-black{stroke:#fff}",
        f".dr-style-line .dr-s-blue,.dr-style-line .dr-s-yellow,.dr-style-line .dr-s-sky,.dr-style-line .dr-s-red,"
        f".dr-style-line .dr-s-brown,.dr-style-line .dr-s-gold{{stroke:{ink}}}",
        f".dr-style-line .dr-f-ink,.dr-style-line .dr-txt{{fill:{ink}}}",
        ".dr-style-line .dr-o,.dr-style-line .dr-ou{stroke-width:3}",
        ".dr-paper{fill:#fffdf7}",
        ".dr-style-crayon .dr-scene{filter:url(#dr-fx-crayon)}",
        ".dr-style-crayon .dr-o,.dr-style-crayon .dr-ou{stroke-width:3.6}",
        ".dr-style-crayon .dr-back > rect:first-child,.dr-style-crayon .dr-sky-haze{fill:#fffdf7}",
        ".dr-style-crayon .dr-tone{filter:saturate(1.25)}",
        ".dr-style-pencil .dr-scene{filter:url(#dr-fx-pencil)}",
        ".dr-style-pencil .dr-tone{filter:grayscale(1) contrast(.8) brightness(1.22)}",
        ".dr-style-pencil .dr-o,.dr-style-pencil .dr-ou{stroke:#3d3f45;stroke-width:2}",
        ".dr-style-pencil .dr-shade{fill-opacity:.3}",
        ".dr-style-watercolor .dr-scene{filter:url(#dr-fx-watercolor)}",
        ".dr-style-watercolor .dr-tone{filter:saturate(.8) brightness(1.1)}",
        ".dr-style-watercolor .dr-o{stroke-opacity:.3}",
        ".dr-style-watercolor .dr-ou{fill-opacity:.22;stroke-opacity:.22}",
        ".dr-style-watercolor .dr-items{opacity:.9}",
    ]  # fmt: skip
    return r


def _light(name: str) -> str:
    if name.startswith("sky-"):
        return SKY[name[4:]]
    return LIGHT.get(name) or SCENE.get(name) or SKY.get(name) or "#000"


def standalone_css() -> str:
    return "".join(css_rules(_light))


# ---------------------------------------------------------------- words about the drawing: alt text, result, asks

_FR_COLOR = {"blue": ("bleu", "bleue"), "orange": ("orange", "orange"), "green": ("vert", "verte"),
             "yellow": ("jaune", "jaune"), "pink": ("rose", "rose"), "purple": ("violet", "violette"),
             "grey": ("gris", "grise"), "red": ("rouge", "rouge"), "teal": ("turquoise", "turquoise"),
             "brown": ("marron", "marron"), "black": ("noir", "noire"), "white": ("blanc", "blanche")}  # fmt: skip
_FR_NUM = ("", "un", "deux", "trois", "quatre", "cinq", "six", "sept", "huit", "neuf", "dix")
_EN_NUM = ("", "a", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten")
_BG_TEXT = {
    "fr": {"day": "un ciel de jour", "night": "un ciel de nuit", "sunset": "un coucher de soleil", "sea": "la mer",
           "snow": "un paysage de neige", "paper": "un fond papier", "white": "un fond blanc", "space": "l'espace",
           "dawn": "le lever du jour", "room": "une pièce de la maison", "underwater": "le fond de la mer"},
    "en": {"day": "a daytime sky", "night": "a night sky", "sunset": "a sunset", "sea": "the sea",
           "snow": "a snowy landscape", "paper": "a paper background", "white": "a white background",
           "space": "outer space", "dawn": "dawn", "room": "a room indoors", "underwater": "under the sea"},
}  # fmt: skip
_GROUND_TEXT = {"fr": {"grass": "sur l'herbe", "sand": "sur le sable", "snow": "dans la neige", "road": "sur une route",
                       "water": "sur l'eau", "none": "", "meadow": "dans un pré fleuri", "field": "dans les champs",
                       "path": "près d'un chemin", "forest": "dans la forêt", "street": "dans la rue",
                       "seabed": "", "floor": ""},
                "en": {"grass": "on the grass", "sand": "on the sand", "snow": "in the snow", "road": "on a road",
                       "water": "on the water", "none": "", "meadow": "in a meadow", "field": "in the fields",
                       "path": "by a path", "forest": "in the forest", "street": "in the street", "seabed": "",
                       "floor": ""}}  # fmt: skip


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
        if it.get("pose"):
            s += " " + _POSE_TEXT["en" if lang == "en" else "fr"].get(it["pose"], "")
        if it.get("expr") and it.get("expr") != "sleepy":
            s += " " + _EXPR_TEXT["en" if lang == "en" else "fr"].get(it["expr"], "")
        if it.get("acc"):
            from birds.harness.draw_more import ACCESSORIES

            names = []
            for a in it["acc"]:
                acc = ACCESSORIES[a]
                names.append(acc.en if lang == "en" else ("une " if acc.feminine else "un ") + acc.fr)
            s += (" wearing a " if lang == "en" else " avec ") + (" and a " if lang == "en" else " et ").join(names)
        if len(g) == 1:
            s += " " + _where(it, lang)
            sup = next((i for i in scene["items"] if i.get("role") == "support"), None)
            if it is main and sup is not None:
                s += " " + ("in " if sup.get("layer") == 2 else "on ") + thing(sup["kind"], 1, None, lang) \
                    if lang == "en" else " " + ("dans " if sup.get("layer") == 2 else "sur ") + \
                    thing(sup["kind"], 1, None, lang)  # fmt: skip
            elif it is main and scene["ground"] != "none" and p.zone != "sky":
                gt = _GROUND_TEXT[lang if lang == "en" else "fr"].get(scene["ground"], "")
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
    out += (" ; " if lg == "fr" else "; ") + _BG_TEXT[lg][scene["background"]]
    for key in ("weather", "season", "style", "palette"):
        if scene.get(key) and _SCENE_TEXT[lg].get(scene[key]):
            out += (" ; " if lg == "fr" else "; ") + _SCENE_TEXT[lg][scene[key]]
    return (out + ".")[:400]


_POSE_TEXT = {
    "fr": {"sleep": "qui dort", "sit": "assis", "stand": "debout", "walk": "qui marche", "jump": "qui saute",
           "wave": "qui fait coucou", "cheer": "les bras levés"},
    "en": {"sleep": "sleeping", "sit": "sitting", "stand": "standing", "walk": "walking", "jump": "jumping",
           "wave": "waving", "cheer": "cheering"},
}  # fmt: skip
_EXPR_TEXT = {"fr": {"happy": "tout content", "surprised": "surpris"}, "en": {"happy": "happy", "surprised": "surprised"}}
_SCENE_TEXT = {
    "fr": {"rain": "sous la pluie", "storm": "dans la tempête", "snow": "sous la neige", "fog": "dans le brouillard",
           "wind": "dans le vent", "cloudy": "un ciel nuageux", "autumn": "en automne", "winter": "en hiver",
           "spring": "au printemps", "summer": "en été", "line": "style coloriage", "crayon": "style crayon",
           "pencil": "style croquis au crayon", "watercolor": "style aquarelle", "pastel": "couleurs pastel",
           "warm": "tons chauds", "cool": "tons froids", "mono": "noir et blanc"},
    "en": {"rain": "in the rain", "storm": "in a storm", "snow": "in the snow", "fog": "in the fog",
           "wind": "in the wind", "cloudy": "a cloudy sky", "autumn": "in autumn", "winter": "in winter",
           "spring": "in spring", "summer": "in summer", "line": "colouring-page style", "crayon": "crayon style",
           "pencil": "pencil-sketch style", "watercolor": "watercolour style", "pastel": "pastel colours",
           "warm": "warm tones", "cool": "cool tones", "mono": "black and white"},
}  # fmt: skip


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
    """2-3 next steps, each a whole request the edit parser reads again (continuity): another version first (the
    owner's « il fait toujours la même chose »), then real changes: a pose, a hat, a style, the weather, the time."""
    from birds.harness.draw_more import ACCESSORIES

    fr = lang != "en"
    items = scene["items"]
    v = int(scene.get("variant") or 0)
    out = ["Une autre version" if fr else "Another version"]
    cands: list[str] = []
    main = items[main_index(scene)] if items else None
    flat = scene["background"] in ("white", "paper")
    if main and main["kind"] != "text":
        k = main["kind"]
        fem = L.PRIMS[k].feminine
        pron = "la" if fem else "le"
        poses = L.POSES.get(k) or ()
        cur = main.get("pose") or (poses[0] if poses else "")
        if "sleep" in poses and cur != "sleep":
            cands.append(f"Fais-{pron} dormir" if fr else "Make it sleep")
        elif poses and cur != poses[0]:
            cands.append((f"Fais-{pron} s'asseoir" if poses[0] == "sit" else f"Mets-{pron} debout") if fr else
                         ("Make it sit" if poses[0] == "sit" else "Make it stand"))  # fmt: skip
        prim = L.prim_for(k, main.get("pose", ""), main.get("variant", ""))
        if "head" in prim.anchors and not any(ACCESSORIES[a].anchor == "head" for a in main.get("acc") or []):
            hat = ("party_hat", "crown", "witch_hat")[v % 3]
            cands.append(f"Ajoute {'une' if ACCESSORIES[hat].feminine else 'un'} {ACCESSORIES[hat].fr}" if fr else
                         f"Add a {ACCESSORIES[hat].en}")  # fmt: skip
        if flat and L.PRIMS[k].color and k not in ("rainbow", "bird_mascot"):
            cur_c = main.get("color") or L.PRIMS[k].color
            new = "blue" if cur_c != "blue" else "red"
            cands.append(f"Mets {_the(k, lang)} en {_FR_COLOR[new][0]}" if fr else f"Make {_the(k, lang)} {new}")
    style = scene.get("style") or "flat"
    if style == "flat":
        cands.append((("Passe en style crayon", "En coloriage", "En aquarelle") if fr else
                      ("Crayon style", "As a colouring page", "In watercolour"))[v % 3])  # fmt: skip
    else:
        cands.append("En couleurs normales" if fr else "Normal style")
    outdoor = not flat and scene["background"] not in ("room", "underwater", "space")
    if outdoor and not scene.get("weather"):
        opts = []
        if scene["background"] != "night":
            opts.append("La nuit" if fr else "At night")
        opts.append("Sous la pluie" if fr else "In the rain")
        if not scene.get("season"):
            opts.append("En hiver" if fr else "In winter")
        cands.append(opts[v % len(opts)])
    elif outdoor:
        cands.append("Beau temps" if fr else "Sunny")
    if cands:
        start = v % len(cands)
        cands = cands[start:] + cands[:start]
    return (out + cands)[:3]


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
