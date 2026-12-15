"""draw_scene v2 (03/12/2026): what to draw as a few named fields, laid out by the harness.

The owner's verdict on v1: « un outil de dessin un peu simpliste, il fait toujours la même chose ». The model copied
its first example (a cloud, a sun, a bush, the subject in the middle on the grass), and nothing in its schema could
carry « qui dort », « astronaute », « en automne », « sous la pluie » or « style crayon ». Now:

- the composer (or the rules, from the user's words) fills a **spec**: a composition, a setting, a time of day, a
  weather, a season, a palette, a style, the subject (kind, pose, expression, accessories, what it sits on or in) and
  its companions with a relation (left, right, behind, front, near, sky, held, on the subject), plus the things it
  cannot draw (``unmet``) said honestly in the answer;
- ``build`` lays it out from one of ten composition templates (portrait, scene, landscape, room, underwater, sky, duo,
  group, card, logo), with a deterministic ``variant`` (from the request, + 1 for « Une autre version ») that moves the
  subject on the thirds, mirrors it, picks the sky's dressing and the hills' shape; the model never writes a
  coordinate for a new drawing (x and y stay for the edits).

Pure, no I/O, no model.
"""

from __future__ import annotations

import re
import zlib

from birds.harness import draw as D
from birds.harness import draw_lib as L
from birds.harness.draw_more import ACCESSORIES

COMPOSITIONS = ("auto", "portrait", "scene", "landscape", "room", "underwater", "sky", "duo", "group", "card", "logo")
SETTINGS = ("auto", "countryside", "meadow", "forest", "garden", "farm", "park", "beach", "sea", "mountains", "snow",
            "city", "room", "underwater", "space", "desert", "plain")  # fmt: skip
TIMES = ("day", "dawn", "sunset", "night")
WEATHERS = ("clear", "cloudy", "rain", "snow", "storm", "fog", "wind")
SEASONS = ("none", "spring", "summer", "autumn", "winter")
PALETTES = ("vivid", "pastel", "warm", "cool", "mono")
STYLES = ("flat", "line", "crayon", "pencil", "watercolor")
EXPRESSIONS = ("neutral", "happy", "sleepy", "surprised")
POSES = ("default", "sit", "stand", "walk", "jump", "sleep", "wave", "cheer")
WHERE = ("auto", "left", "right", "behind", "front", "near", "sky", "held", "on_subject")
ACCS = tuple(ACCESSORIES)
MAX_OTHERS = 10

_SUBJECT = {
    "type": "object",
    "properties": {
        "kind": {"type": "string", "enum": list(L.KINDS)},
        "count": {"type": "integer", "minimum": 1, "maximum": 8},
        "color": {"type": "string", "enum": list(D.PALETTE)},
        "pose": {"type": "string", "enum": list(POSES)},
        "expression": {"type": "string", "enum": list(EXPRESSIONS)},
        "accessories": {"type": "array", "items": {"type": "string", "enum": list(ACCS)}, "maxItems": 3},
        "on": {"type": "string", "enum": list(L.KINDS)},
        "inside": {"type": "string", "enum": list(L.KINDS)},
    },
    "required": ["kind"],
    "additionalProperties": False,
}
_OTHER = {
    "type": "object",
    "properties": {
        "kind": {"type": "string", "enum": list(L.KINDS)},
        "count": {"type": "integer", "minimum": 1, "maximum": 8},
        "color": {"type": "string", "enum": list(D.PALETTE)},
        "where": {"type": "string", "enum": list(WHERE)},
        "pose": {"type": "string", "enum": list(POSES)},
    },
    "required": ["kind"],
    "additionalProperties": False,
}
SPEC_SCHEMA = {
    "type": "object",
    "properties": {
        "title": {"type": "string", "maxLength": D.MAX_TITLE},
        "composition": {"type": "string", "enum": list(COMPOSITIONS)},
        "setting": {"type": "string", "enum": list(SETTINGS)},
        "time": {"type": "string", "enum": list(TIMES)},
        "weather": {"type": "string", "enum": list(WEATHERS)},
        "season": {"type": "string", "enum": list(SEASONS)},
        "palette": {"type": "string", "enum": list(PALETTES)},
        "style": {"type": "string", "enum": list(STYLES)},
        "subject": _SUBJECT,
        "others": {"type": "array", "items": _OTHER, "maxItems": MAX_OTHERS},
        "text": {"type": "string", "maxLength": D.MAX_TEXT},
        "unmet": {"type": "array", "items": {"type": "string", "maxLength": 30}, "maxItems": 4},
    },
    "required": ["title", "composition", "setting", "time", "subject"],
    "additionalProperties": False,
}

# ---------------------------------------------------------------- what kinds are, for the templates

ANIMALS = frozenset(k for k, p in L.PRIMS.items() if "animal" in p.tags and not p.hidden)
PEOPLE = frozenset(k for k, p in L.PRIMS.items() if "person" in p.tags and not p.hidden)
FURNITURE = frozenset(k for k, p in L.PRIMS.items() if "furniture" in p.tags and not p.hidden)
WALL = frozenset(k for k, p in L.PRIMS.items() if p.zone == "wall")
FLYERS = frozenset({"bird", "plane", "kite", "rocket", "balloon", "hot_air_balloon", "helicopter", "witch", "ufo",
                    "butterfly", "bee", "bat", "dragon", "bird_mascot", "comet", "planet"})  # fmt: skip
SWIMMERS = frozenset({"fish", "whale", "octopus", "dolphin", "jellyfish", "submarine", "crab", "starfish", "seaweed",
                      "coral", "shell", "turtle"})  # fmt: skip
SCENERY = frozenset({"tree", "pine", "palm", "bush", "grass_tuft", "mountain", "hill", "river", "lake", "rock", "fence",
                     "flower", "tulip", "cloud", "star", "rainbow", "text", "sun", "moon", "cherry_tree", "seaweed",
                     "coral", "shell", "rug", "bunting", "snowflake", "lightning", "mushroom", "leaf", "sunflower",
                     "cactus", "starfish", "volcano", "bridge", "torii"})  # fmt: skip
SHAPES = frozenset({"circle", "ellipse", "rect", "roundrect", "triangle", "line", "arrow", "text", "flow_box", "heart",
                    "star", "map_pin", "book", "bird_mascot", "music_note"})  # fmt: skip
# where a kind lives when the request does not say (the variant picks one): « dessine un chat » is a cat at home,
# or in the garden, or in a meadow, never three times the same scene
HABITAT = {
    "cat": ("room", "garden", "meadow", "room"), "dog": ("park", "garden", "room", "countryside"),
    "sheep": ("meadow", "countryside", "mountains", "farm"), "cow": ("farm", "meadow", "countryside"),
    "horse": ("countryside", "farm", "meadow"), "pig": ("farm", "meadow"), "chicken": ("farm", "garden"),
    "rabbit": ("garden", "meadow", "forest"), "fox": ("forest", "meadow", "snow"), "bear": ("forest", "mountains"),
    "owl": ("forest",), "squirrel": ("forest", "park"), "hedgehog": ("forest", "garden"), "deer": ("forest",),
    "mouse": ("room", "countryside"), "duck": ("countryside", "park"), "frog": ("garden", "countryside"),
    "snail": ("garden",), "butterfly": ("meadow", "garden"), "bee": ("meadow", "garden"), "ladybug": ("garden",),
    "lion": ("desert",), "elephant": ("desert",), "giraffe": ("desert",), "penguin": ("snow",),
    "turtle": ("beach", "underwater"), "crab": ("beach",), "fish": ("underwater",), "whale": ("sea", "underwater"),
    "octopus": ("underwater",), "dolphin": ("sea", "underwater"), "jellyfish": ("underwater",),
    "dinosaur": ("countryside", "desert"), "dragon": ("mountains",), "unicorn": ("meadow", "countryside"),
    "panda": ("forest",), "snowman": ("snow",), "rocket": ("space",), "ufo": ("space",), "alien": ("space",),
    "planet": ("space",), "submarine": ("underwater",), "boat": ("sea",), "witch": ("countryside",),
    "ghost": ("countryside",), "castle": ("countryside", "mountains"), "car": ("city", "countryside"),
    "bus": ("city",), "bike": ("park", "countryside"), "truck": ("city", "countryside"), "tractor": ("farm",),
    "train": ("countryside",), "building": ("city",), "street_lamp": ("city",), "sofa": ("room",), "bed": ("room",),
    "armchair": ("room",), "chair": ("room",), "lamp": ("room",), "bookshelf": ("room",), "fireplace": ("room",),
    "plant": ("room",), "robot": ("room", "city", "space"), "monster": ("room", "forest", "countryside"),
    "cactus": ("desert",), "palm": ("beach",), "parasol": ("beach",), "pine": ("forest", "snow"),
    "tent": ("forest", "mountains"), "campfire": ("forest",), "tree": ("countryside", "park", "meadow"),
    "house": ("countryside", "garden", "snow"), "school": ("city", "countryside"), "helicopter": ("city",),
    "hot_air_balloon": ("countryside",), "plane": ("countryside",), "kite": ("meadow", "beach"),
    "person": ("park", "city", "countryside", "room"), "child": ("park", "garden", "beach", "room"),
    "wizard": ("forest",), "fairy": ("forest", "garden"), "santa": ("snow",), "lantern": ("garden",),
    "torii": ("garden",), "bridge": ("garden",), "cherry_tree": ("garden",), "volcano": ("desert",),
}  # fmt: skip
_COMPOSITION_OF = {"room": "room", "underwater": "underwater"}
SKY_OF = {"plain": ("white", "none"), "space": ("space", "none"), "room": ("room", "floor"),
          "underwater": ("underwater", "seabed")}  # fmt: skip
GROUND_OF = {"countryside": "grass", "meadow": "meadow", "forest": "forest", "garden": "grass", "farm": "field",
             "park": "path", "beach": "sand", "sea": "water", "mountains": "grass", "snow": "snow", "city": "street",
             "desert": "sand"}  # fmt: skip


def variant_of(text: str) -> int:
    """A stable number for a request: the same words draw the same picture, other words another one."""
    return zlib.crc32(D.fold(" ".join((text or "").split())).encode()) % 997


# ---------------------------------------------------------------- the spec: checked, never trusted


def _enum(v, values: tuple, default: str) -> str:
    v = str(v or "").strip().lower()
    return v if v in values else default


def _count(v) -> int:
    return max(1, min(8, v)) if isinstance(v, int) and not isinstance(v, bool) else 1


def normalize_spec(spec) -> tuple[dict | None, list[str]]:
    """(the spec with every field checked, the kinds dropped). None without a drawable subject."""
    dropped: list[str] = []
    if not isinstance(spec, dict) or not isinstance(spec.get("subject"), dict):
        return None, dropped
    s = spec["subject"]
    k = D.kind_of(s.get("kind")) if isinstance(s.get("kind"), str) else None
    if k is None or k == "road":
        if isinstance(s.get("kind"), str) and s["kind"].strip():
            dropped.append(D.clean_text(s["kind"], 30))
        return None, dropped
    subj: dict = {"kind": k, "count": _count(s.get("count"))}
    c = D.color_key(s.get("color")) if s.get("color") else None
    if c:
        subj["color"] = c
    pose = _enum(s.get("pose"), POSES, "default")
    if pose != "default" and L.prim_for(k, pose) is not L.PRIMS[k] or pose == (L.POSES.get(k) or ("",))[0]:
        subj["pose"] = pose
    expr = _enum(s.get("expression"), EXPRESSIONS, "neutral")
    if expr != "neutral":
        subj["expression"] = expr
    accs = [a for a in (s.get("accessories") or []) if isinstance(a, str) and a in ACCESSORIES][:3]
    if accs:
        subj["accessories"] = list(dict.fromkeys(accs))
    for rel in ("on", "inside"):
        r = D.kind_of(s.get(rel)) if isinstance(s.get(rel), str) else None
        if r and r != k:
            subj[rel] = r
    others: list[dict] = []
    for o in (spec.get("others") or [])[:MAX_OTHERS * 2]:
        if not isinstance(o, dict):
            continue
        ok = D.kind_of(o.get("kind")) if isinstance(o.get("kind"), str) else None
        if ok is None or ok == "road":
            if isinstance(o.get("kind"), str) and o["kind"].strip():
                dropped.append(D.clean_text(o["kind"], 30))
            continue
        it = {"kind": ok, "count": _count(o.get("count")), "where": _enum(o.get("where"), WHERE, "auto")}
        oc = D.color_key(o.get("color")) if o.get("color") else None
        if oc:
            it["color"] = oc
        op = _enum(o.get("pose"), POSES, "default")
        if op != "default":
            it["pose"] = op
        if any(x["kind"] == ok and x.get("where") == it["where"] for x in others):
            continue
        others.append(it)
        if len(others) >= MAX_OTHERS:
            break
    out = {
        "title": D.clean_text(spec.get("title"), D.MAX_TITLE),
        "composition": _enum(spec.get("composition"), COMPOSITIONS, "auto"),
        "setting": _enum(spec.get("setting"), SETTINGS, "auto"),
        "time": _enum(spec.get("time"), TIMES, "day"),
        "weather": _enum(spec.get("weather"), WEATHERS, "clear"),
        "season": _enum(spec.get("season"), SEASONS, "none"),
        "palette": _enum(spec.get("palette"), PALETTES, "vivid"),
        "style": _enum(spec.get("style"), STYLES, "flat"),
        "subject": subj,
        "others": others,
        "text": D.clean_text(spec.get("text"), D.MAX_TEXT),
        "unmet": [u for u in (D.clean_text(x, 30) for x in (spec.get("unmet") or [])[:4]) if u],
    }
    return out, dropped


# ---------------------------------------------------------------- the user's words → a spec (the rules, the hint)

_WORDS = {
    "pose": (
        (r"\b(?:dort|dorment|dormir|endormie?s?|sieste|roupille|fait\s+dodo|asleep|sleep\w*|napping)\b", "sleep"),
        (r"\b(?:saute|sautent|sauter|bondit|jump\w*|leap\w*|hop\w*)\b", "jump"),
        (r"\b(?:marche|marchent|court|courent|se\s+prom[eè]ne|walk\w*|run\w*|trott\w*)\b", "walk"),
        (r"\b(?:assise?s?|s'assoit|s'asseoir|asseoir|sitting|sits|sit|seated)\b", "sit"),
        (r"\b(?:debout|de\s+profil|standing|stand|in\s+profile)\b", "stand"),
        (r"\b(?:coucou|salue|saluer|wave|waving|fait\s+signe)\b", "wave"),
        (r"\b(?:danse\w*|bras\s+lev[ée]s|saute\s+de\s+joie|cheer\w*|danc\w*|celebrat\w*)\b", "cheer"),
    ),
    "expression": (
        (r"\b(?:content|contente|heureux|heureuse|joyeux|joyeuse|sourit|souriant\w*|rigol\w*|sourire|smile\w*|happy|smiling|joyful)\b",
         "happy"),
        (r"\b(?:surpris\w*|[ée]tonn[ée]\w*|surprised|amazed)\b", "surprised"),
        (r"\b(?:fatigu[ée]\w*|somnolent\w*|sleepy|tired)\b", "sleepy"),
    ),
    "setting": (
        (r"\b(?:fond\s+(?:de\s+la\s+mer|marin|des\s+mers|de\s+l'oc[ée]an)|sous\s+(?:l'eau|la\s+mer|l'oc[ée]an)|sous-marin\w*|"
         r"underwater|under\s+the\s+sea|seabed|ocean\s+floor|aquarium)\b", "underwater"),
        (r"\b(?:salon|chambre|cuisine|maison\s+(?:dedans|int[ée]rieur)|[àa]\s+l'int[ée]rieur|int[ée]rieur|living\s*room|"
         r"bedroom|kitchen|indoors?|inside|canap[ée]|sofa|couch|lit\b|bed\b|chemin[ée]e|fireplace)\b", "room"),
        (r"\b(?:espace|cosmos|space|outer\s+space|galaxie|galaxy|astronaute?s?|astronauts?|lune\s+et\s+les\s+[ée]toiles)\b",
         "space"),
        (r"\b(?:ville|city|rue|street|skyline|immeubles?|buildings?|urbain\w*|urban|downtown|centre-ville)\b", "city"),
        (r"\b(?:for[eê]ts?|forest|bois|woods|jungle)\b", "forest"),
        (r"\b(?:plage|beach|bord\s+de\s+mer|seaside|[îi]le|island)\b", "beach"),
        (r"\b(?:mer|oc[ée]an|ocean|sea|vagues?|waves?|large)\b", "sea"),
        (r"\b(?:montagnes?|mountains?|alpes|sommets?|peaks?)\b", "mountains"),
        (r"\b(?:d[ée]sert|desert|savane|savanna|safari|afrique)\b", "desert"),
        (r"\b(?:ferme|farm|basse-cour|[ée]curie|barn)\b", "farm"),
        (r"\b(?:jardin|garden|potager|vegetable\s+patch)\b", "garden"),
        (r"\b(?:parc|park|square|pique-?nique|picnic)\b", "park"),
        (r"\b(?:pr[ée]s?|prairie|meadow|champ\s+de\s+fleurs|clairi[eè]re)\b", "meadow"),
        (r"\b(?:campagne|countryside|paysage|landscape|colline|hills?)\b", "countryside"),
        (r"\b(?:banquise|p[ôo]le\s+nord|north\s+pole|antarctique|antarctica|arctic)\b", "snow"),
    ),
    "time": (
        (r"\b(?:la\s+nuit|de\s+nuit|nocturne|night\w*|at\s+night|ciel\s+[ée]toil[ée]|starry|nuit|soir[ée]e|"
         r"halloween|clair\s+de\s+lune|moonlight)\b", "night"),
        (r"\b(?:coucher\s+d[eu]\s+soleil|couchant|sunset|cr[ée]puscule|dusk|fin\s+de\s+journ[ée]e)\b", "sunset"),
        (r"\b(?:lever\s+d[eu]\s+soleil|aube|aurore|sunrise|dawn|matin\s+t[ôo]t)\b", "dawn"),
    ),
    "weather": (
        (r"\b(?:temp[êe]te|orage\w*|storm\w*|thunder\w*|[ée]clairs?|lightning)\b", "storm"),
        (r"\b(?:pluie|pleut|pluvieu\w*|sous\s+l'averse|averse|rain\w*)\b", "rain"),
        (r"\b(?:sous\s+la\s+neige|il\s+neige|flocons?|neige\s+qui\s+tombe|snowing|snowfall|snowflakes?)\b", "snow"),
        (r"\b(?:brouillard|brume|fog\w*|mist\w*)\b", "fog"),
        (r"\b(?:vent|venteu\w*|wind\w*|tourbillon)\b", "wind"),
        (r"\b(?:nuageu\w*|temps\s+gris|ciel\s+gris|couvert|cloudy|overcast)\b", "cloudy"),
    ),
    "season": (
        (r"\b(?:automne|automnal\w*|autumn\w*|fall\s+leaves|in\s+the\s+fall|feuilles\s+mortes)\b", "autumn"),
        (r"\b(?:hiver|hivernal\w*|winter\w*|enneig\w*|noel|christmas|xmas)\b", "winter"),
        (r"\b(?:printemps|printanier\w*|spring(?:time)?|cerisiers?\s+en\s+fleurs|blossoms?|p[aâ]ques|easter)\b", "spring"),
        (r"\b(?:[ée]t[ée]|estival\w*|summer\w*|vacances)\b", "summer"),
    ),
    "style": (
        (r"\b(?:coloriages?|colou?ring\s+(?:page|book|sheet)|au\s+trait|line\s*art|line\s+drawing|contours?\s+seulement|"
         r"[àa]\s+colorier|outline\s+only)\b", "line"),
        (r"\b(?:aquarelle|watercolou?r\w*|peinture\s+[àa]\s+l'eau|lavis)\b", "watercolor"),
        (r"\b(?:crayon\s+(?:[àa]\s+papier|gris|graphite)|style\s+croquis|fa[cç]on\s+croquis|en\s+croquis|"
         r"pencil(?:\s+sketch)?|graphite|au\s+fusain|charcoal)\b", "pencil"),
        (r"\b(?:crayons?\s+de\s+couleurs?|(?:style|fa[cç]on|au)\s+crayons?|craies?|pastels?\s+gras|crayon|crayons|"
         r"dessin\s+d'enfant|comme\s+un\s+enfant|child'?s\s+drawing|kids?'?\s+drawing|crayon\s+style|in\s+crayon|"
         r"hand[- ]?drawn|fait\s+main|[àa]\s+(?:la\s+main|main\s+lev[ée]e)|"
         r"traits?\s+(?:saccad[ée]s?|trembl[ée]s?|irr[ée]guliers?))\b", "crayon"),
    ),
    "palette": (
        (r"\b(?:noir\s+et\s+blanc|black\s+and\s+white|monochrome|nuances\s+de\s+gris|grayscale|greyscale)\b", "mono"),
        (r"\b(?:pastel|pastels|couleurs\s+douces|soft\s+colou?rs?)\b", "pastel"),
        (r"\b(?:tons?\s+chauds?|couleurs\s+chaudes|warm\s+(?:colou?rs?|tones?))\b", "warm"),
        (r"\b(?:tons?\s+froids?|couleurs\s+froides|cool\s+(?:colou?rs?|tones?)|bleut[ée]\w*)\b", "cool"),
    ),
    "composition": (
        (r"\b(?:portrait|gros\s+plan|en\s+gros|close-?up|head\s*shot|avatar)\b", "portrait"),
        (r"\b(?:paysage|landscape|panorama\w*|vue\s+d'ensemble|wide\s+view|au\s+loin)\b", "landscape"),
        (r"\b(?:cartes?\s+(?:de\s+v[œoe]+ux|d'anniversaire|de\s+no[eë]l|pour|postales?)|card|greeting\s+card|"
         r"faire-part|invitation|affiche|poster|carte)\b", "card"),
        (r"\b(?:logos?|embl[eè]me|ic[ôo]ne|icon|badge|pictogramme)\b", "logo"),
    ),
}  # fmt: skip
_ACC_WORDS = (
    (r"\b(?:astronautes?|astronauts?|spationaute|cosmonaute|casque\s+(?:d'astronaute|spatial)|space\s+helmet)\b",
     "helmet"),
    (r"\b(?:chapeau\s+de\s+f[êe]te|chapeau\s+pointu|cotillons?|party\s+hat)\b", "party_hat"),
    (r"\b(?:couronne|crown|roi|reine|king|queen)\b", "crown"),
    (r"\b(?:chapeau\s+de\s+sorci[eè]re|witch'?s?\s+hat|d[ée]guis[ée]\w*\s+en\s+sorci[eè]re)\b", "witch_hat"),
    (r"\b(?:bonnet\s+de\s+no[eë]l|santa\s+hat|bonnet\s+rouge)\b", "santa_hat"),
    (r"\b(?:[ée]charpe|scarf)\b", "scarf"),
    (r"\b(?:n[œo]e?ud\s+papillon|n[œo]e?ud|bow\s*tie|bow)\b", "bow"),
    (r"\b(?:lunettes|glasses|spectacles)\b", "glasses"),
    (r"\b(?:cape|super-?h[ée]ros|superhero)\b", "cape"),
    (r"\b(?:parapluie|umbrella)\b", "umbrella"),
)  # fmt: skip
# themes: the companions a theme brings (« l'anniversaire » → a cake, balloons, a gift, a garland)
BRINGS = (
    (r"\b(?:f[êe]te\s+des\s+m[èe]res|mother'?s\s+day|maman|mum|mom)\b", [("heart", 2, "sky"), ("flower", 3, "front")]),
    (r"\b(?:anniversaire|birthday|(?<!chapeau de )f[êe]te(?!\s+des\s+(?:m[èe]res|p[èe]res))|party(?!\s+hats?))\b",
     [("cake", 1, "front"), ("balloon", 3, "sky"), ("gift", 2, "near"), ("bunting", 1, "sky")]),
    (r"\b(?:noel|christmas|xmas)\b", [("pine", 1, "behind"), ("gift", 2, "front"), ("star", 3, "sky")]),
    (r"\b(?:halloween)\b", [("pumpkin", 2, "front"), ("bat", 2, "sky"), ("ghost", 1, "behind")]),
    (r"\b(?:saint-?valentin|valentine'?s?|amoureux|love)\b", [("heart", 3, "sky")]),
    (r"\b(?:jardin\s+japonais|japanese\s+garden|zen)\b", [("torii", 1, "behind"), ("bridge", 1, "front"),
                                                          ("cherry_tree", 1, "left"), ("lantern", 1, "right"),
                                                          ("lake", 1, "front")]),
    (r"\b(?:pique-?nique|picnic)\b", [("blanket", 1, "front"), ("basket", 1, "near"), ("tree", 1, "behind")]),
    (r"\b(?:potager|vegetable\s+(?:patch|garden))\b", [("carrot", 3, "front"), ("fence", 1, "behind")]),
    (r"\b(?:ferme|farm)\b", [("house", 1, "behind"), ("fence", 1, "behind")]),
    (r"\b(?:jardin|garden)\b", [("flower", 3, "front"), ("bush", 1, "left")]),
    (r"\b(?:champ\s+de\s+fleurs|prairie|meadow)\b", [("flower", 4, "front")]),
    (r"\b(?:for[eê]ts?|forest|bois|woods)\b", [("tree", 2, "behind"), ("pine", 2, "left")]),
    (r"\b(?:parc|park)\b", [("tree", 2, "behind"), ("bench", 1, "right")]),
    (r"\b(?:camping)\b", [("tent", 1, "behind"), ("campfire", 1, "front"), ("pine", 2, "left")]),
    (r"\b(?:plage|beach)\b", [("parasol", 1, "right"), ("ball", 1, "front")]),
    (r"\b(?:fond\s+de\s+la\s+mer|underwater|sous\s+l'eau|under\s+the\s+sea)\b", [("seaweed", 2, "left"),
                                                                                ("coral", 1, "right")]),
    (r"\b(?:ville|city|skyline)\b", [("building", 3, "behind"), ("street_lamp", 1, "right")]),
    (r"\b(?:espace|space|galaxie|galaxy)\b", [("planet", 1, "sky"), ("star", 4, "sky")]),
    (r"\b(?:cirque|circus|spectacle|concert|music|musique)\b", [("music_note", 3, "sky"), ("bunting", 1, "sky")]),
    (r"\b(?:paysage|landscape|campagne|countryside)\b", [("tree", 1, "left"), ("hill", 1, "auto")]),
)  # fmt: skip


SEASON_BRINGS = {
    "spring": (("tree", 1, "behind"), ("flower", 4, "front"), ("butterfly", 2, "sky")),
    "summer": (("sun", 1, "sky"), ("tree", 1, "behind"), ("sunflower", 2, "front")),
    "autumn": (("tree", 2, "behind"), ("mushroom", 2, "front"), ("hedgehog", 1, "near")),
    "winter": (("snowman", 1, "front"), ("pine", 2, "behind")),
}


def _first(table, t: str, default: str = "") -> str:
    for rx, v in table:
        if re.search(rx, t):
            return v
    return default


def requested_style(text: str) -> str:
    """An explicit style in the original prompt, independent of model defaults."""
    return _first(_WORDS["style"], D.fold(text or ""))


def spec_from_words(text: str, *, lang: str = "fr") -> dict | None:
    """The spec the user's own words ask (the rules composer, the router-off path, and the hints of the model's)."""
    raw = text or ""
    t = D.fold(raw)
    named = D.named(raw)
    style = requested_style(raw) or "flat"
    acc_hits = [a for rx, a in _ACC_WORDS if re.search(rx, t)]
    if re.search(r"\b(?:princesse|prince|princess)\b", t) and named and named[0]["kind"] in PEOPLE and \
            not re.search(r"\bpetit\s+prince\b", t):  # fmt: skip
        acc_hits.append("crown")
    th_brings = [(k, n, w) for rx, things in BRINGS if re.search(rx, t) for k, n, w in things]
    tx = D.text_in(raw)
    composition = _first(_WORDS["composition"], t, "auto")
    if not named and not th_brings and not (tx and composition == "logo"):
        # a season alone (« un dessin pour illustrer le printemps »): its own things
        th_brings = list(SEASON_BRINGS.get(_first(_WORDS["season"], t, "none"), ()))
        if not th_brings:
            return None
    # the subject: the first living thing named, else the first thing named, else the theme's first thing
    order = sorted(range(len(named)), key=lambda i: (0 if named[i]["kind"] in ANIMALS | PEOPLE else
                                                     1 if named[i]["kind"] not in SCENERY | FURNITURE else 2, i))
    if named:
        first = named[order[0]]
    else:
        k, n, _ = th_brings[0]
        first = {"kind": k, "count": n, "color": None, "word": ""}
    subj = {"kind": first["kind"], "count": first["count"]}
    if first.get("color"):
        subj["color"] = first["color"]
    pose = _first(_WORDS["pose"], t)
    if pose:
        subj["pose"] = pose
    expr = _first(_WORDS["expression"], t)
    if expr:
        subj["expression"] = expr
    if acc_hits and first["kind"] not in ("person",) or acc_hits and len(named) > 0:
        subj["accessories"] = acc_hits[:3]
    others: list[dict] = []
    for i in order[1:]:
        w = named[i]
        o = {"kind": w["kind"], "count": w["count"], "where": "auto"}
        if w.get("color"):
            o["color"] = w["color"]
        # the relation the words give: « sur un canapé », « dans une caisse », « à côté d'un arbre »
        pre = _before(t, w["word"])
        if re.search(r"\b(?:sur|on|upon|atop|on\s+top\s+of)\s+(?:un|une|le|la|les|l'|a|an|the|son|sa|its|his|her)?\s*$",
                     pre) and L.PRIMS[w["kind"]].anchors.get("seat"):  # fmt: skip
            subj["on"] = w["kind"]
            continue
        if re.search(r"\b(?:dans|in|inside|into)\s+(?:un|une|le|la|l'|a|an|the|son|sa|its)?\s*$", pre) and \
                L.PRIMS[w["kind"]].anchors.get("in"):  # fmt: skip
            subj["inside"] = w["kind"]
            continue
        if re.search(r"\b(?:tient|tenant|porte|holds?|holding|avec\s+(?:un|une|son|sa)|with\s+(?:a|an|her|his))\s*$",
                     pre) and w["kind"] in ("balloon", "flower", "umbrella"):  # fmt: skip
            subj.setdefault("accessories", []).append(w["kind"])
            continue
        if re.search(r"\b(?:au-dessus|au\s+dessus|above|over)\b", t[max(0, t.find(w["word"]) - 40): t.find(w["word"])]):
            o["where"] = "sky" if L.PRIMS[w["kind"]].zone == "sky" else "behind"
        elif re.search(r"\b(?:derri[eè]re|behind)\s+(?:un|une|le|la|l'|a|an|the)?\s*$", pre):
            o["where"] = "behind"
        elif re.search(r"\b(?:[àa]\s+c[ôo]t[ée]\s+d[eu']?|pr[eè]s\s+d[eu']?|next\s+to|beside|near)\s*(?:un|une|le|la|l'|"
                       r"a|an|the)?\s*$", pre):  # fmt: skip
            o["where"] = "near"
        elif L.PRIMS[w["kind"]].zone == "sky":
            o["where"] = "sky"
        others.append(o)
    have = {subj["kind"]} | {o["kind"] for o in others} | {subj.get("on"), subj.get("inside")}
    for k, n, where in th_brings:
        if k not in have and len(others) < MAX_OTHERS and not D._covered(k, have - {None}):
            others.append({"kind": k, "count": n, "where": where})
            have.add(k)
    if subj.get("accessories"):
        subj["accessories"] = [a for a in dict.fromkeys(subj["accessories"]) if a in ACCESSORIES][:3]
    setting = _first(_WORDS["setting"], t, "auto")
    if subj["kind"] == "person" and "helmet" in (subj.get("accessories") or []) and setting == "auto":
        setting = "space"
    time = _first(_WORDS["time"], t, "day")
    weather = _first(_WORDS["weather"], t, "clear")
    season = _first(_WORDS["season"], t, "none")
    if weather == "snow" or re.search(r"\b(?:neige|snow\w*|enneig\w*)\b", t):
        season = "winter" if season == "none" else season
        if setting in ("auto", "countryside", "meadow"):
            setting = "snow"
    if composition == "auto" and subj["count"] == 1 and len(others) >= 1 and others[0]["kind"] in ANIMALS | PEOPLE \
            and others[0]["count"] == 1 and re.search(r"\b(?:ensemble|together|face\s+[àa]\s+face|jouent|play\w*|amis?|"
                                                      r"friends?|et\s+(?:un|une)|and\s+(?:a|an))\b", t):  # fmt: skip
        composition = "duo"
    if composition == "logo" and tx:
        pass
    elif composition == "card":
        pass
    spec = {
        "title": "", "composition": composition, "setting": setting, "time": time, "weather": weather,
        "season": season, "palette": _first(_WORDS["palette"], t, "vivid"), "style": style, "subject": subj,
        "others": others[:MAX_OTHERS], "text": tx if (composition in ("logo", "card") or not named) else "",
        "unmet": unknown_nouns(raw),
    }  # fmt: skip
    out, _ = normalize_spec(spec)
    if out is not None and re.search(r"\b(?:route|road|chemin\s+de\s+campagne|country\s+road)\b", t) and \
            out["setting"] not in ("city", "room", "underwater", "space"):  # fmt: skip
        out["road"] = True
    return out


def _before(t: str, word: str) -> str:
    i = t.find(word)
    return t[max(0, i - 40): i] if i >= 0 else ""


# the nouns of a request that are neither a shape, a theme nor a scene word: named in the answer (« Bird n'a pas encore
# de canapé ») instead of being dropped silently
_DET = r"(?:un|une|des|le|la|les|l'|du|de\s+la|ses|son|sa|mon|ma|mes|a|an|the|some|his|her|its|my)"
_NOT_NOUNS = set("""dessin dessins drawing drawings picture image scene style coloriage page carte card logo theme fond
paysage landscape ville city foret forest jardin garden plage beach mer sea ocean nuit night jour day matin soir soiree
coucher lever soleil aube automne hiver printemps ete autumn winter spring summer pluie rain neige snow orage tempete
storm vent wind brouillard fog fete party anniversaire birthday noel christmas halloween enfant enfants fille fils garcon
maman papa mum mom dad ami amie amis friend friends famille family version couleur couleurs color colour colors colours
crayon crayons aquarelle trait portrait gros plan croquis esquisse simple petit petite joli jolie mignon mignonne gentil
cote face fois facon facon chose truc quelque genre sorte maniere coin milieu centre bord haut bas gauche droite
interieur exterieur salon chambre cuisine campagne ferme parc montagne montagnes prairie desert espace galaxie ciel
air eau terre sol herbe neige sable route rue espace eclairs flocons bout tete corps queue patte pattes
balai broom balais""".split())  # the witch's broom is part of her shape  # fmt: skip


def unknown_nouns(text: str) -> list[str]:
    """The nouns after a determiner Bird has no shape for, in the user's words (at most 3)."""
    t = D.fold(D._TEXT_QUOTED.sub(" ", text or ""))
    out: list[str] = []
    # the words of an accessory the request names (« un chapeau de fête ») are drawn with the subject
    worn = [a.span() for rx, _ in _ACC_WORDS for a in re.finditer(rx, t)]
    for m in re.finditer(rf"\b{_DET}\s+([a-z][a-z-]{{2,}})", t):
        w = m.group(1)
        if any(a <= m.start(1) < b for a, b in worn):
            continue
        if w in _NOT_NOUNS or w in D._GENERIC or w in D._NUMBERS or D.color_key(w) or D.kind_of(w) or \
                any(re.search(rx, w) for tab in _WORDS.values() for rx, _ in tab) or \
                any(re.search(rx, w) for rx, _ in _ACC_WORDS) or any(re.search(rx, w) for rx, _ in BRINGS):  # fmt: skip
            continue
        if w.endswith("s") and (D.kind_of(w[:-1]) or w[:-1] in _NOT_NOUNS):
            continue
        # a word that is part of a known phrase (« bonhomme de neige », « pot de miel ») is no unknown noun
        if any(w in phrase.split() for phrase, _ in D._WORDS if " " in phrase and phrase in t):
            continue
        if w not in out:
            out.append(w)
    return out[:3]


# ---------------------------------------------------------------- the templates: a spec → items with places


def guard_subject(spec: dict, hint: dict, request: str) -> dict:
    """The subject guard: when the request names its subject (« dessine un lion ») and the composer's subject is a
    thing the words neither name nor bring (a cat), the named one is the subject and the stray one goes: never a big
    cat under the title « Lion » with a small lion beside it (review 03/12/2026). A subject the words bring (« une
    forêt » → trees) is the composer's choice and stays."""
    k = spec["subject"]["kind"]
    named = {n["kind"] for n in D.named(request)}
    brought = {hint["subject"]["kind"]} | {o["kind"] for o in hint["others"]}
    want = hint["subject"]["kind"]
    if not named or want not in named or k in named | brought or D._covered(k, named):
        return spec
    others = [o for o in spec["others"] if o["kind"] != want]
    return {**spec, "subject": dict(hint["subject"]), "others": others}


def _pick(options: tuple, v: int, salt: int = 0):
    return options[(v + salt) % len(options)]


def resolve(spec: dict, variant: int) -> dict:
    """The spec's « auto » fields decided: the setting from the subject's habitat, the composition from the setting."""
    s = dict(spec)
    subj = s["subject"]
    k = subj["kind"]
    kinds = {k} | {o["kind"] for o in s["others"]}
    if s["composition"] == "logo" or (kinds <= SHAPES and s["setting"] in ("auto", "plain")):
        s["setting"] = "plain"
        s["composition"] = "logo" if s["composition"] in ("auto", "logo") else s["composition"]
    if s["composition"] == "card" and s["setting"] == "auto":
        s["setting"] = "plain"
    outdoors = s["weather"] not in ("clear", "cloudy") or s["season"] != "none"
    if s["setting"] == "auto":
        if subj.get("on") in FURNITURE or kinds & (FURNITURE - {"rug"}):
            s["setting"] = "room"
        elif kinds & {"fish", "octopus", "jellyfish", "submarine", "seaweed", "coral"} and k in SWIMMERS:
            s["setting"] = "underwater"
        elif k in ("rocket", "ufo", "alien", "planet", "comet") or "helmet" in (subj.get("accessories") or []):
            s["setting"] = "space"
        elif kinds & {"building", "street_lamp", "bus"}:
            s["setting"] = "city"
        elif kinds & {"boat", "whale", "dolphin"}:
            s["setting"] = "sea"
        elif kinds & {"cactus", "palm", "parasol"}:
            s["setting"] = "desert" if "cactus" in kinds else "beach"
        elif kinds & {"pine", "tent", "campfire"}:
            s["setting"] = "forest"
        elif s["weather"] == "snow" or s["season"] == "winter" and k not in PEOPLE:
            s["setting"] = "snow"
        else:
            # « sous la pluie », « en automne »: outside, where the rain and the leaves are drawn, never a room
            homes = tuple(h for h in HABITAT.get(k, ()) if not (outdoors and h == "room"))
            s["setting"] = _pick(homes or ("countryside", "meadow", "garden"), variant)
    if s["time"] == "day" and s["setting"] in ("space",):
        s["time"] = "night"
    # the creatures of the night are drawn at night when the request names no time (one version in two for the owl)
    if s["time"] == "day" and s["weather"] == "clear" and s["setting"] not in ("room", "underwater", "plain") and \
            (k in ("witch", "ghost", "bat", "wizard") or k == "owl" and variant % 2 == 0):  # fmt: skip
        s["time"] = "night"
    if s["composition"] == "auto":
        if s["setting"] in ("room", "underwater"):
            s["composition"] = s["setting"]
        elif s["setting"] == "plain":
            s["composition"] = "card" if not (kinds <= SHAPES) else "logo"
        elif k in FLYERS and k not in ("butterfly", "bee", "bird_mascot") and not subj.get("on"):
            s["composition"] = "sky"
        elif subj["count"] > 1:
            s["composition"] = "group"
        elif not s["others"] and k in ANIMALS | PEOPLE and variant % 3 == 1:
            s["composition"] = "portrait"
        elif (s["setting"] in ("mountains", "countryside") and variant % 3 == 2 and (k in SCENERY or "building" in
              L.PRIMS[k].tags) or k in ("mountain", "volcano", "hill")) and not (subj.get("on") or subj.get("inside")):
            s["composition"] = "landscape"
        else:
            s["composition"] = "scene"
    if s["composition"] == "underwater":
        s["setting"] = "underwater"
    if s["composition"] == "room":
        s["setting"] = "room"
    if s["season"] == "none" and s["setting"] == "snow":
        s["season"] = "winter"
    return s


def _sky_and_ground(s: dict, variant: int) -> tuple[str, str]:
    setting, time = s["setting"], s["time"]
    if setting in SKY_OF:
        bg, ground = SKY_OF[setting]
        if setting == "plain" and s["composition"] == "card":
            bg = "paper"
        return bg, ground
    ground = GROUND_OF.get(setting, "grass")
    if s.get("road"):
        return time, "road"
    if setting == "countryside" and variant % 2:
        ground = "meadow"
    if s["season"] == "winter" and ground in ("grass", "meadow", "field", "path", "forest"):
        ground = "snow"
    if setting == "sea":
        return time, "water"
    return time, ground


def horizon_of(composition: str, setting: str) -> float:
    if setting in ("room",):
        return 58.0
    if setting in ("underwater", "space", "plain"):
        return 64.0
    return {"portrait": 66.0, "landscape": 50.0, "sky": 68.0, "card": 62.0}.get(composition, D.HORIZON)


_FACES = {"sheep", "cow", "horse", "rabbit", "bird_perched", "duck", "car", "bus", "bike", "train", "elephant", "giraffe",
          "lion", "pig", "mouse", "chicken", "turtle", "snail", "dinosaur", "dragon", "unicorn", "whale", "dolphin",
          "truck", "tractor", "submarine", "squirrel", "hedgehog", "fish"}  # fmt: skip


def faces_right(kind: str, pose: str = "") -> bool:
    return kind in _FACES or pose in ("stand", "walk", "jump", "sleep") and kind in L.POSES


def _item(kind: str, x: float, y: float, size: float, **kw) -> dict:
    it = {"kind": kind, "x": round(x, 1), "y": round(y, 1), "size": round(size, 1)}
    for k, v in kw.items():
        if v not in (None, "", False, [], "default", "neutral"):
            it[k] = v
    return it


def build(spec: dict, variant: int = 0, *, lang: str = "fr", request: str = "") -> dict | None:
    """The scene for a checked spec: the composition's template, the relations, the variant's choices. The scene keeps
    its spec fields (composition, setting, weather, season, palette, style, variant) for the next edits."""
    asked = [key for key, default in (("composition", "auto"), ("setting", "auto"), ("time", "day"),
                                      ("weather", "clear"), ("season", "none"), ("palette", "vivid"),
                                      ("style", "flat")) if spec.get(key, default) != default]  # fmt: skip
    if spec["subject"].get("pose") not in (None, "", "default"):
        asked.append("pose")
    s = resolve(spec, variant)
    v = variant
    comp, setting = s["composition"], s["setting"]
    bg, ground = _sky_and_ground(s, v)
    hz = horizon_of(comp, setting)
    subj = s["subject"]
    k = subj["kind"]
    p = L.prim_for(k, subj.get("pose", ""))
    items: list[dict] = []
    mirror = bool(v % 2)
    sub_kw = {"color": subj.get("color"), "pose": subj.get("pose") if subj.get("pose") in (L.POSES.get(k) or ()) else
              None, "expr": subj.get("expression"), "acc": subj.get("accessories"), "role": "subject"}  # fmt: skip
    if k in PEOPLE and k not in ("witch", "wizard", "santa", "fairy"):
        sub_kw["tone"] = v % 3
        if L.VARIANTS.get(k) and (v // 3) % 2:
            sub_kw["variant"] = "long"
    if k in L.VARIANTS and "variant" not in sub_kw:
        vs = L.VARIANTS[k]
        if k == "pumpkin" and re.search(r"\bhalloween\b", D.fold(request)):
            sub_kw["variant"] = "carved"
        elif k in ("robot", "monster", "house", "building"):
            sub_kw["variant"] = vs[(v // 2) % len(vs)]
        elif k == "tree" and s["season"] == "none" and not subj.get("color"):
            sub_kw["variant"] = ("round", "birch")[(v // 2) % 2]
    count = subj.get("count", 1)
    others = list(s["others"])
    # ---- logo and card: flat layouts
    if comp in ("logo", "card") or setting == "plain":
        return _flat_scene(s, bg, sub_kw, others, v, lang=lang, request=request)
    # ---- the subject's place and size
    base = p.size
    scale = {"portrait": 2.3, "scene": 1.35, "landscape": 0.75, "room": 1.6, "underwater": 1.5, "sky": 1.7,
             "duo": 1.35, "group": 1.0}.get(comp, 1.3)  # fmt: skip
    size = base * scale
    if comp == "scene" and set(p.tags) & {"animal", "person", "vehicle", "fantasy"}:
        size = max(size, 24.0)
    if comp == "portrait":
        size = min(max(size, 42.0), 60.0 if p.anchor == "base" else 50.0)
        if p.width > 1.4:
            size = min(size, 88 / p.width)
    size = min(size, 70.0, (96 / max(p.width, 0.3)) if comp != "landscape" else 40.0)
    xs = {"scene": (50, 38, 62, 44), "portrait": (50, 46, 54, 50), "landscape": (34, 66, 30, 70), "room": (44, 56, 40, 60),
          "underwater": (50, 40, 60, 46), "sky": (46, 56, 40, 60), "duo": (32, 32, 32, 32), "group": (50,) * 4}
    sx = _pick(xs.get(comp, (50,)), v)
    if comp == "landscape":
        sx = (34, 66, 30, 70)[v % 4]
    if p.anchor == "base":
        sy = {"portrait": 74.5, "landscape": hz + 12, "room": 70.0, "sky": 40.0}.get(comp, 70.0)
    else:
        sy = {"portrait": 40.0, "underwater": 36.0, "sky": 30.0}.get(comp, hz + 10 if p.zone not in ("sky",) else 26.0)
    if comp == "underwater" and p.anchor == "base":
        sy = 70.0
    if k in SWIMMERS and ground == "water" and p.anchor == "center":
        sy, size = hz + 9, min(size, 16.0)
    if p.zone == "sky" and comp == "scene":
        sy = 28.0
    flip = faces_right(k, subj.get("pose", "")) and sx > 50
    if mirror and not faces_right(k, subj.get("pose", "")) and k in ("cat", "dog", "fox", "bear", "owl", "penguin"):
        flip = False
    support = subj.get("on") or subj.get("inside")
    sup_item = None
    if support:
        sp = L.PRIMS[support]
        sup_size = max(sp.size, size * (1.0 if subj.get("on") else 0.9)) if support not in ("hill",) else sp.size
        if support in ("sofa", "bed", "bench", "armchair"):
            sup_size = max(sp.size * 1.2, size * 1.05)
        sup_size = min(sup_size, 90 / max(sp.width, 0.3))
        if subj.get("inside"):
            sup_size = size * 1.05
        sup_color = ("blue", "teal", "red", "green")[v % 4] if support in ("sofa", "armchair", "bed", "rug") else None
        sup_item = _item(support, sx, 72.0 if comp != "landscape" else hz + 14, sup_size, role="support",
                         color=sup_color)
        anc = sp.anchors.get("seat" if subj.get("on") else "in") or (0, -50, 40)
        sc = sup_size / 100
        sx = round(sx + anc[0] * sc, 1)
        sy = round(sup_item["y"] + anc[1] * sc, 1)
        if subj.get("on"):
            seat_w = anc[2] * sc
            size = min(size, max(seat_w / max(p.width, 0.5) * 1.1, 10.0))
            if subj.get("pose") is None and k in ("cat", "dog", "fox", "rabbit") and support in ("sofa", "bed"):
                sub_kw["pose"] = "sleep" if support == "bed" else sub_kw.get("pose")
            sub_kw["rel"] = "on"
        else:
            sup_item["layer"] = 2
        items.append(sup_item)
    # ---- the subject (a group: in a row, in two depths)
    sub_kw.pop("rel", None) if count > 1 or comp == "duo" else None
    if comp == "duo" and others and others[0]["kind"] in ANIMALS | PEOPLE:
        mate = others.pop(0)
        mp = L.PRIMS[mate["kind"]]
        msize = max(mp.size * scale, 22.0)
        items.append(_item(k, 32, 70, size, flip=faces_right(k) is False and False, **sub_kw))
        items.append(_item(mate["kind"], 68, 70, msize, color=mate.get("color"), pose=mate.get("pose"),
                           flip=faces_right(mate["kind"]), role="subject"))  # fmt: skip
        if not faces_right(k):
            pass
        sx = 50
    elif count > 1:
        n = min(count, 8)
        span = min(80, 18 * n)
        for i in range(n):
            x = 50 - span / 2 + span * (i + 0.5) / n
            back = (i % 2 == 1) and n > 3
            sz = size * (1.6 if n <= 3 else 1.25) * (0.82 if back else 1.0) * (0.9 if n > 4 else 1.0)
            sz = min(sz, 80 / n / max(p.width, 0.4) * 1.6)
            y = (hz + 8 if back else 70) if p.anchor == "base" else (sy - 6 + (i % 3) * 6)
            kw = dict(sub_kw)
            kw.pop("role", None)
            if k in ("building", "house", "tree") and not kw.get("color"):
                # a street, a village, a wood: each one its own (a variant, a height, a colour), never three copies
                vs = L.VARIANTS[k]
                kw["variant"] = vs[(v + i) % len(vs)] if k != "tree" or s["season"] == "none" else kw.get("variant")
                sz *= (1.0, 0.8, 0.92, 0.86)[(i + v) % 4]
                if k == "building":
                    kw["color"] = (None, "blue", "teal", "yellow", None)[(i + v) % 5]
            items.append(_item(k, x, y, sz, flip=faces_right(k) and x > 50 and not mirror, role="subject" if i == 0
                               else None, **{a: b for a, b in kw.items() if a != "acc" or i == 0}))  # fmt: skip
    else:
        layer = 2 if sub_kw.pop("rel", "") == "on" else 1
        if sup_item and sup_item.get("layer") == 2:
            layer = 1
        items.append(_item(k, sx, sy, size, flip=flip, layer=layer, **sub_kw))
    main = items[-1] if count == 1 and comp != "duo" else items[0 if not sup_item else 1]
    # ---- the companions, by relation
    slots = _Slots(hz, v, main, comp)
    for o in others:
        _place_other(items, o, s, slots, main, hz, ground, v)
    # ---- the dressing the template gives: sky, ground details, the room's wall
    n_own = len(items)
    _dress(items, s, bg, ground, hz, v, main)
    season_items(items, s["season"], v)
    for it in items:
        if it not in items[:n_own] and not it.get("role"):
            it["role"] = "dress"
    scene = {"title": "", "background": bg, "ground": ground, "items": items, "composition": comp, "setting": setting,
             "variant": v, "asked": asked}  # fmt: skip
    for key, default in (("weather", "clear"), ("season", "none"), ("palette", "vivid"), ("style", "flat")):
        if s[key] != default:
            scene[key] = s[key]
    if s["time"] != "day":
        scene["time"] = s["time"]
    if hz != D.HORIZON:
        scene["horizon"] = hz
    scene["title"] = s["title"] or D._subject_title(request, lang) if request else (s["title"] or "")
    return _finish(scene, s, lang, request)


def _finish(scene: dict, s: dict, lang: str, request: str) -> dict | None:
    """The scene checked (draw.normalize), its title honest, its unmet words kept for the card."""
    out, _ = D.normalize(scene, subject=request, lang=lang)
    if out is None:
        return None
    if request and s["title"]:
        # the composer's title names only what is drawn (« A dog » over a cat: the request's own words instead)
        have = {i["kind"] for i in out["items"]}
        if any(n["kind"] not in have and not D._covered(n["kind"], have) for n in D.named(s["title"])):
            out["title"] = D._subject_title(request, lang)
    if s.get("unmet"):
        out["unmet"] = s["unmet"][:4]
    return out


class _Slots:
    """Free places along the ground, in three depths, away from the subject (the variant shifts them)."""

    def __init__(self, hz: float, v: int, main: dict, comp: str):
        self.hz = hz
        self.used: list[float] = [main["x"]]
        base = [14, 86, 26, 74, 8, 92, 36, 64]
        if v % 2:
            base = [86, 14, 74, 26, 92, 8, 64, 36]
        self.order = base
        self.comp = comp

    def take(self, prefer: str = "", width: float = 10.0) -> float:
        cands = list(self.order)
        if prefer == "left":
            cands = sorted(cands, key=lambda x: x)
        elif prefer == "right":
            cands = sorted(cands, key=lambda x: -x)
        for x in cands:
            if all(abs(x - u) >= max(9.0, width * 0.6) for u in self.used):
                self.used.append(x)
                return x
        x = cands[len(self.used) % len(cands)]
        self.used.append(x)
        return x


_SKY_SPOTS = {
    0: [(20, 13), (60, 10), (36, 22), (76, 24), (48, 18)],
    1: [(70, 12), (30, 9), (52, 20), (16, 24), (86, 22)],
    2: [(40, 12), (80, 16), (18, 18), (60, 24), (28, 8)],
    3: [(56, 9), (24, 16), (84, 12), (40, 24), (70, 26)],
}


def _sky_spot(items: list[dict], v: int, hz: float, avoid_x: float = -100) -> tuple[float, float]:
    taken = [(i["x"], i["y"]) for i in items if L.PRIMS[i["kind"]].zone == "sky" or i["y"] < hz - 8]
    for x, y in _SKY_SPOTS[v % 4] + _SKY_SPOTS[(v + 1) % 4]:
        y = y * hz / D.HORIZON
        if all(abs(x - a) > 14 or abs(y - b) > 10 for a, b in taken) and abs(x - avoid_x) > 12:
            return x, round(y, 1)
    return (10 + 13 * len(taken)) % 90 + 5, 14


def _place_other(items: list[dict], o: dict, s: dict, slots: _Slots, main: dict, hz: float, ground: str, v: int) -> None:
    k = o["kind"]
    p = L.PRIMS[k]
    where = o.get("where") or "auto"
    comp = s["composition"]
    if where == "held" and k in ACCESSORIES and L.prim_for(main["kind"], main.get("pose", "")).anchors.get("hand"):
        main.setdefault("acc", [])
        if k not in main["acc"] and len(main["acc"]) < 3:
            main["acc"].append(k)
        return
    if where == "auto":
        if p.zone == "sky" or k in FLYERS and k not in ("dragon",):
            where = "sky"
        elif p.zone == "wall":
            where = "wall"
        elif k in ("mountain", "hill", "volcano"):
            where = "far"
        elif k in ("tree", "pine", "palm", "house", "castle", "school", "building", "cherry_tree", "torii", "tent",
                   "bookshelf", "fireplace", "door", "lamp", "street_lamp", "windmill"):  # fmt: skip
            where = "behind"
        elif k in ("rug", "blanket", "lake", "river"):
            where = "floor"
        else:
            where = "near"
    if comp in ("room",) and p.zone == "wall":
        where = "wall"
    for j in range(o.get("count", 1)):
        kw = {"color": o.get("color"), "pose": o.get("pose") if o.get("pose") in (L.POSES.get(k) or ()) else None}
        size = p.size
        if where == "sky" or (p.zone == "sky" and where not in ("held",)):
            if k == "balloon" and o.get("count", 1) > 1:
                x = main["x"] + (-16 + 16 * j if not v % 2 else 16 - 16 * j)
                items.append(_item(k, max(8, min(92, x)), hz - 12 + (j % 2) * -5, size * 0.95, **kw))
                continue
            if k == "rainbow":
                items.append(_item(k, 50, hz + 1, size, layer=0, **kw))
                continue
            if k == "sun" and s["time"] in ("sunset", "dawn"):
                items.append(_item(k, (70, 30)[v % 2], hz - 5, 22, layer=0, **kw))
                continue
            x, y = _sky_spot(items, v + j, hz, main["x"] if main["y"] < hz else -100)
            if k == "bunting":
                x, y = 50, 9
            items.append(_item(k, x, y, size, **kw))
        elif where == "wall":
            x = (24, 76, 30, 70)[(v + j + len(items)) % 4]
            if any(abs(i["x"] - x) < 18 and i["y"] < 45 for i in items):
                x = 100 - x
            items.append(_item(k, x, 26 if k != "clock" else 20, size * 1.2, **kw))
        elif where == "far":
            x = (28, 72, 50, 18)[(v + j) % 4]
            items.append(_item(k, x, hz + 0.5, size, layer=0, **kw))
        elif where == "floor":
            items.append(_item(k, main["x"], min(74, main["y"] + 2), max(size, main["size"] * 0.25), layer=0, **kw))
        elif where == "on_subject":
            anc = L.prim_for(main["kind"], main.get("pose", "")).anchors.get("head") or (0, -100, 30)
            sc = main["size"] / 100
            items.append(_item(k, main["x"] + anc[0] * sc * (-1 if main.get("flip") else 1), main["y"] + anc[1] * sc,
                               size * 0.6, layer=2, **kw))  # fmt: skip
        else:
            depth = {"behind": 0, "left": 1, "right": 1, "near": 2, "front": 3}.get(where, 1)
            prefer = where if where in ("left", "right") else ""
            if where == "near":
                side = -1 if (v + j) % 2 else 1
                x = main["x"] + side * (main["size"] * L.prim_for(main["kind"], main.get("pose", "")).width / 2 +
                                        size * p.width / 2 + 2)  # fmt: skip
                if x < 6 or x > 94:
                    x = main["x"] - side * (main["size"] * L.PRIMS[main["kind"]].width / 2 + size * p.width / 2 + 2)
                slots.used.append(x)
                y = main["y"] if p.anchor == "base" else main["y"] - main["size"] * 0.4
                items.append(_item(k, x, y, size * (1.15 if comp != "landscape" else 0.7), **kw))
                continue
            x = slots.take(prefer, size * p.width)
            if depth == 0:
                y, sc = hz + 3 + (j % 2) * 2, 0.9
            elif depth == 3:
                y, sc = 73.5, 1.1
            else:
                y, sc = hz + 7 + (j % 2) * 3, 1.0
            if comp == "landscape":
                sc *= 0.7
            if comp == "room":
                y = 70 if depth > 0 else 66
            if p.zone == "water" and ground == "water":
                y = hz + 10
            items.append(_item(k, x, y, size * sc, flip=faces_right(k) and x > 50, **kw))


def _dress(items: list[dict], s: dict, bg: str, ground: str, hz: float, v: int, main: dict) -> None:
    """The template's dressing: the sky (never the same cloud at the same place), the ground's small things, the
    room's window and frame. Only what the setting holds; the alt text names all of it."""
    kinds = {i["kind"] for i in items}
    comp, setting = s["composition"], s["setting"]
    sky_named = any(L.PRIMS[i["kind"]].zone == "sky" for i in items)
    weather = s["weather"]
    if setting == "room":
        if not kinds & WALL:
            wall = ("window", "frame", "window", "clock")[v % 4]
            x = 74 if main["x"] < 50 else 26
            items.append(_item(wall, x, 24 if wall != "clock" else 20, L.PRIMS[wall].size * 1.25))
        if not kinds & {"rug"} and v % 2 == 0 and main["kind"] not in FURNITURE:
            items.append(_item("rug", main["x"], 72.5, 9.0, layer=0))
        if len(items) < 4 and not kinds & {"plant", "lamp", "bookshelf"}:
            extra = ("plant", "lamp", "bookshelf", "plant")[(v // 2) % 4]
            x = 10 if main["x"] > 50 else 90
            items.append(_item(extra, x, 66, L.PRIMS[extra].size * 1.1))
        return
    if setting == "underwater":
        if not kinds & {"seaweed"}:
            items += [_item("seaweed", (12, 88)[v % 2], 74, 22), _item("seaweed", (80, 20)[v % 2], 74, 16)]
        if not kinds & {"coral"} and v % 2 == 0:
            items.append(_item("coral", 66 if main["x"] < 55 else 30, 74, 14))
        if not kinds & {"starfish", "shell"}:
            items.append(_item(("starfish", "shell")[v % 2], (30, 72)[v % 2], 70, 7))
        return
    if setting == "space":
        if "planet" not in kinds and v % 2:
            items.append(_item("planet", (80, 20)[v // 2 % 2], 18, 16))
        if "star" not in kinds:
            for x, y in ((12, 10), (86, 34), (30, 56), (70, 60), (52, 8))[: 3 + v % 3]:
                items.append(_item("star", x, y, 4 + (x % 3)))
        return
    if comp == "portrait":
        return
    # the sky's dressing, unless the request named sky things or the weather covers it
    if not sky_named and weather in ("clear", "wind") and bg in ("day", "dawn", "sunset", "sea", "snow"):
        choice = v % 4
        sun_x = (82, 18, 74, 26)[v % 4]
        if bg == "sunset":
            items.append(_item("sun", sun_x if abs(sun_x - main["x"]) > 18 else 100 - sun_x, hz - 6, 20, layer=0))
        elif bg == "dawn":
            items.append(_item("sun", (14, 86)[v % 2], hz - 4, 16, layer=0))
        elif choice in (0, 2):
            items.append(_item("sun", sun_x, 13, 16 + choice))
        if choice in (0, 1, 3) and bg != "sunset":
            x, y = _sky_spot(items, v, hz)
            items.append(_item("cloud", x, y, 12 + (v % 3) * 2))
        if choice == 1:
            x, y = _sky_spot(items, v + 2, hz)
            items.append(_item("cloud", x, y, 10))
        if choice == 3 and setting not in ("city",):
            x, y = _sky_spot(items, v + 1, hz)
            items.append(_item("bird", x, y, 5))
            items.append(_item("bird", min(94, x + 6), y + 3, 4))
    elif not sky_named and bg == "night" and weather in ("clear", "wind"):
        mx = (80, 20, 70, 30)[v % 4]
        if abs(mx - main["x"]) < 14 and main["y"] < hz:
            mx = 100 - mx
        items.append(_item("moon", mx, 13 + v % 3 * 2, 14))
        for x, y in ((14, 10), (34, 20), (56, 7), (66, 26), (90, 32), (44, 30))[: 3 + v % 4]:
            if abs(x - mx) > 8:
                items.append(_item("star", x, y, 3 + (x + v) % 3))
    if weather == "cloudy" and not kinds & {"cloud"}:
        for x, y in ((24, 12), (64, 9), (84, 22)):
            items.append(_item("cloud", x, y, 14, color="grey"))
    if weather in ("rain", "storm"):
        for x, y in ((22, 10), (58, 8), (86, 14)):
            items.append(_item("cloud", x, y, 16, variant="rain", color="grey"))
    if weather == "storm":
        items.append(_item("lightning", (40, 70)[v % 2], 24, 14))
    # small things of the ground (never in front of the subject's face)
    if ground in ("grass", "meadow", "path") and comp != "landscape":
        for x in ((8, 92), (20, 88), (10, 76), (92, 30))[v % 4]:
            if abs(x - main["x"]) > 14 and not any(abs(i["x"] - x) < 8 and i["y"] > hz + 8 for i in items):
                items.append(_item("grass_tuft" if (x + v) % 3 else "flower", x, 73, 5 if (x + v) % 3 else 8,
                                   color=None if (x + v) % 3 else ("pink", "yellow", "purple", "red")[v % 4]))
    if setting == "forest" and not kinds & {"tree", "pine"}:
        for x in ((10, 88), (16, 84), (8, 72), (90, 26))[v % 4]:
            items.append(_item(("pine", "tree")[(x + v) % 2], x, hz + 4, 26 + (x % 7)))
        if v % 2 and "mushroom" not in kinds:
            items.append(_item("mushroom", 72 if main["x"] < 55 else 28, 73, 7))
    if setting == "city" and not kinds & {"building"}:
        for i, x in enumerate((12, 30, 72, 90)):
            if abs(x - main["x"]) > 16:
                items.append(_item("building", x, hz + 2, 30 + 8 * ((i + v) % 3),
                                   variant=("block", "tall", "shop")[(i + v) % 3] if (i + v) % 3 else None,
                                   color=("orange", "grey", "blue", "yellow")[(i + v) % 4]))  # fmt: skip
    if setting == "desert" and not kinds & {"cactus"} and comp != "landscape":
        items.append(_item("cactus", 86 if main["x"] < 55 else 14, hz + 8, 18))
    if setting == "beach" and not kinds & {"palm", "parasol"}:
        items.append(_item(("palm", "parasol")[v % 2], 84 if main["x"] < 55 else 16, hz + 9, 28 if v % 2 == 0 else 22))
    if setting == "farm" and not kinds & {"fence"}:
        items.append(_item("fence", (22, 78)[v % 2], hz + 4, 9))
    if setting == "mountains" and not kinds & {"mountain"}:
        items.append(_item("mountain", (30, 70)[v % 2], hz + 0.5, 40, layer=0))
        items.append(_item("mountain", (62, 40)[v % 2], hz + 0.5, 30, layer=0))
    if setting == "garden" and not kinds & {"flower", "tulip", "bush"}:
        items.append(_item("bush", (84, 16)[v % 2] if abs(main["x"] - 84) > 15 else 16, hz + 8, 12))
        for x in ((26, 70, 80), (30, 18, 74), (68, 82, 20), (14, 32, 86))[v % 4]:
            if abs(x - main["x"]) > 12:
                items.append(_item(("flower", "tulip")[(x // 10) % 2], x, 72, 9,
                                   color=("pink", "red", "yellow", "purple")[(x + v) % 4]))
    if setting == "snow" and not kinds & {"pine"} and comp != "landscape":
        items.append(_item("pine", 86 if main["x"] < 55 else 14, hz + 4, 26))


_AUTUMN = ("orange", "red", "yellow", "orange")


def season_items(items: list[dict], season: str, v: int = 0) -> None:
    """The season on the trees: autumn leaves, bare branches in winter, blossom in spring (only the trees whose
    colour the request did not name)."""
    n = 0
    for it in items:
        if it["kind"] != "tree" or it.get("color") and it.get("color") not in _AUTUMN + ("green",):
            continue
        if season == "autumn":
            it["color"] = _AUTUMN[(n + v) % 4]
            it.pop("variant", None)
        elif season == "winter":
            it["variant"] = "bare"
            it.pop("color", None)
        elif season == "spring":
            it["variant"] = "blossom"
            it.pop("color", None)
        elif season in ("summer", "none") and it.get("variant") in ("bare", "blossom"):
            it.pop("variant", None)
            if it.get("color") in _AUTUMN:
                it.pop("color", None)
        n += 1


def _flat_scene(s: dict, bg: str, sub_kw: dict, others: list[dict], v: int, *, lang: str, request: str) -> dict | None:
    """A logo (a badge or the symbol alone, its text under it) or a card (a border, the motif, the words, little
    decorations in the corners)."""
    comp = s["composition"] if s["composition"] in ("logo", "card") else "card"
    subj = s["subject"]
    items: list[dict] = []
    text = s.get("text") or ""
    kw = {a: b for a, b in sub_kw.items() if a not in ("role",)}
    if comp == "logo":
        wanted = [{"kind": subj["kind"], "count": subj.get("count", 1), "color": subj.get("color")}]
        wanted += [{"kind": o["kind"], "count": o.get("count", 1), "color": o.get("color")} for o in others
                   if o["kind"] not in ("text",)][:2]  # fmt: skip
        if text:
            wanted.append({"kind": "text", "count": 1, "color": None, "text": text})
        items = D._logo_layout(wanted)
        if v % 2 == 0 and len(wanted) <= 3:
            items.insert(0, _item("circle", 50, 33 if text else 37, 46, color=("teal", "yellow", "pink", "blue")[v % 4],
                                  layer=0, role="badge"))  # fmt: skip
    else:
        p = L.prim_for(subj["kind"], subj.get("pose", ""))
        y = 54 if p.anchor == "base" else 42
        size = min(36.0 if p.anchor == "base" else 28.0, 90 / max(p.width, 0.3))
        n = min(subj.get("count", 1), 3)
        for i in range(n):
            x = 50 + (i - (n - 1) / 2) * min(30.0, size * p.width * 1.1)
            items.append(_item(subj["kind"], x, y - (6 if i % 2 else 0) * (n > 1), size * (1 if n == 1 else 0.8), **kw,
                               role="subject" if i == 0 else None))  # fmt: skip
        deco = [o for o in others][:3]
        corners = ((14, 14), (86, 14), (14, 62), (86, 62))
        for i, o in enumerate(deco):
            for j in range(min(o.get("count", 1), 2)):
                cx, cy = corners[(i * 2 + j + v) % 4]
                op = L.PRIMS[o["kind"]]
                items.append(_item(o["kind"], cx, cy + (op.size * 0.4 if op.anchor == "base" else 0),
                                   min(op.size, 14.0), color=o.get("color")))  # fmt: skip
        if text:
            items.append(_item("text", 50, 66, 8.5, text=text, color=("red", "blue", "purple", "teal")[v % 4]))
    scene = {"title": "", "background": bg, "ground": "none", "items": items, "composition": comp,
             "setting": "plain", "variant": v,
             "asked": [key for key, d in (("composition", "auto"), ("palette", "vivid"), ("style", "flat"))
                       if s.get(key, d) != d]}  # fmt: skip
    for key, default in (("palette", "vivid"), ("style", "flat")):
        if s[key] != default:
            scene[key] = s[key]
    scene["title"] = s["title"] or (D._subject_title(request, lang) if request else "")
    return _finish(scene, s, lang, request)


def spec_of_scene(scene: dict) -> dict:
    """A drawing back to its spec (for « Une autre version »): its subject with its pose and accessories, the other
    things with their relation, its scene fields."""
    items = [i for i in scene.get("items") or [] if i.get("role") not in ("badge", "dress")]
    mi = next((n for n, i in enumerate(items) if i.get("role") == "subject"), None)
    if mi is None:
        mi = D.main_index({"items": items}) if items else 0
    main = items[mi] if items else {"kind": "star"}
    subj = {"kind": main["kind"], "count": sum(1 for i in items if i["kind"] == main["kind"] and i.get("role") ==
                                               "subject") or 1}  # fmt: skip
    for a, b in (("color", "color"), ("pose", "pose"), ("expr", "expression"), ("acc", "accessories")):
        if main.get(a):
            subj[b] = main[a]
    sup = next((i for i in items if i.get("role") == "support"), None)
    if sup:
        subj["on" if sup.get("layer") != 2 else "inside"] = sup["kind"]
    # a v2 drawing tags what Bird added as « dress » (dropped above): every other thing was asked, by the request or
    # by an edit (« ajoute des étoiles »), and stays; an older drawing has no tags, its usual dressing goes
    tagged = "variant" in scene
    dressing = set() if tagged else {"grass_tuft", "star", "cloud", "sun", "moon", "seaweed", "coral", "starfish",
                                     "shell", "rug", "bird", "lightning", "window", "frame", "clock"}  # fmt: skip
    others: list[dict] = []
    for i in items:
        if i is main or i.get("role") == "support" or i["kind"] in dressing:
            continue
        if i.get("role") == "subject" and i["kind"] == main["kind"]:
            continue  # the subject's group (its count); a duo's mate is another kind and stays
        if any(o["kind"] == i["kind"] for o in others):
            next(o for o in others if o["kind"] == i["kind"])["count"] += 1
            continue
        o = {"kind": i["kind"], "count": 1, "where": "sky" if L.PRIMS[i["kind"]].zone == "sky" else "auto"}
        if i.get("color"):
            o["color"] = i["color"]
        others.append(o)
    texts = [i.get("text") for i in items if i["kind"] == "text" and i.get("text")]
    spec = {"title": scene.get("title", ""), "composition": scene.get("composition", "auto"),
            "setting": scene.get("setting", "auto"), "time": scene.get("time") or {"night": "night", "sunset": "sunset",
                                                                                     "dawn": "dawn"}.get(
                scene.get("background", ""), "day"),
            "weather": scene.get("weather", "clear"), "season": scene.get("season", "none"),
            "palette": scene.get("palette", "vivid"), "style": scene.get("style", "flat"), "subject": subj,
            "others": others[:MAX_OTHERS], "text": texts[0] if texts else ""}  # fmt: skip
    out, _ = normalize_spec(spec)
    return out or spec


def reroll(scene: dict, *, lang: str = "fr") -> dict | None:
    """« Une autre version »: the same things, drawn another way. What the request asked stays (a setting, a time, a
    weather, a style, a pose, what the subject sits on); everything Bird chose may change: the place (« dessine un
    chat »: at home, then in the garden, in a meadow), the composition (a portrait, a scene), the time of day, the
    subject's pose. The first variant after this one whose look differs is kept."""
    spec = spec_of_scene(scene)
    base = int(scene.get("variant") or 0)
    asked = list(scene.get("asked") or [])
    sub = spec["subject"]
    k = sub["kind"]
    held = bool(sub.get("on") or sub.get("inside")) or any(o["kind"] in FURNITURE - {"rug"} for o in spec["others"])
    free_setting = "setting" not in asked and not held and spec.get("setting") != "plain"
    free_comp = "composition" not in asked and spec.get("composition") in ("scene", "portrait", "landscape", "group",
                                                                            "room", "sky")  # fmt: skip
    if spec.get("composition") == "room" and not free_setting:
        free_comp = False
    # a sun, a moon or stars the request or an edit asked for keep their time of day (no sun at night)
    free_time = "time" not in asked and not any(o["kind"] in ("sun", "moon", "star") for o in spec["others"])
    night_things = not any(o["kind"] == "sun" for o in spec["others"]) and \
        any(o["kind"] in ("moon", "star") for o in spec["others"])  # fmt: skip
    poses = L.POSES.get(k) if k in ANIMALS and "pose" not in asked and not held and sub.get("count", 1) == 1 else None
    old = (scene.get("composition"), scene.get("setting"), scene.get("time") or "day",
           next((i.get("pose") or "" for i in scene.get("items") or [] if i.get("role") == "subject"), ""))
    best, best_changed = None, -1
    for step in range(1, 9):
        v = base + step
        sp = {**spec, "subject": dict(sub), "others": [dict(o) for o in spec["others"]]}
        if free_comp:
            # a place drawn for itself (« une forêt la nuit »): a wide landscape one version in two
            sp["composition"] = "landscape" if k in SCENERY and spec.get("composition") != "landscape" and \
                step % 2 else "auto"  # fmt: skip
        if night_things and "time" not in asked:
            sp["time"] = "night"  # stars or a moon asked for, taken outside: at night, never in a day sky
        if free_setting:
            sp["setting"] = "auto"
            if "season" not in asked:
                sp["season"] = "none"  # the winter a snowy place brought goes with it
        if poses:
            pose = poses[(v // 2) % len(poses)]
            sp["subject"]["pose"] = pose if pose != poses[0] else "default"
        out = build(sp, v, lang=lang)
        if out is None:
            continue
        if free_time and out.get("setting") not in ("room", "space", "underwater", "plain") and \
                out.get("weather") in (None, "clear") and v % 3 == 2:  # fmt: skip
            sp["time"] = ("sunset", "dawn", "night")[(v // 3) % 3]
            out = build(sp, v, lang=lang) or out
        new = (out.get("composition"), out.get("setting"), out.get("time") or "day",
               next((i.get("pose") or "" for i in out["items"] if i.get("role") == "subject"), ""))
        changed = sum(a != b for a, b in zip(new, old, strict=True))
        # the first version that changes two things (a place and a time, a pose and a framing) reads as another
        # drawing; one change only (a meadow for a field) is kept when nothing better comes
        if changed > best_changed:
            best, best_changed = out, changed
        if changed >= 2:
            break
    if best is not None:
        best["asked"] = asked
        best["title"] = scene.get("title") or best["title"]
    return best
