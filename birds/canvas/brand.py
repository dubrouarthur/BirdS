"""Bird's own visuals for a deck or a document about Bird (Bird Models, Bird S 4B, its founder).

Live on askbird.io (02/12/2026): « Prépare une présentation sur bird models » got a cartoon bird from the image
search as its cover. A picture search on « Bird Models » finds birds, a scooter company or a film, never Bird: for
Bird itself the harness places Bird's own drawn visuals instead (``birds/canvas/brand/``, made from the official logos
by ``press/src/deck_visuals.py``): the mark on the design system's obsidian or paper, the stacked logo, the « à
l'échelle » figure of the site (only the press kit's figure: about 100 times smaller). Local files, sent with the
deck like any picture (no third party contacted), credited « Bird Models », linked to the press page.

When: the deck's research is Bird's own sheet (``grounding.Sheet.own``, from the ``about_bird`` card: tool data,
never a guess on the words). Then the cover and every picture whose query names Bird (or the brand, its logo, its
team) get Bird's visuals, each one once; any other picture (« Paris », « énergie solaire ») is searched as usual,
and a stock result that shows a bird is refused (a placeholder rather than another bird standing for Bird).
Pure functions apart from reading the files.
"""

from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path

from birds.harness import office_media as om

DIR = Path(__file__).resolve().parent / "brand"
CREDIT = {"fr": "Visuel officiel de Bird Models", "en": "Bird Models official visual"}
LICENCE = "© Bird Models"
# (file, alt fr, alt en, never cut): the cover first, then the order slides receive them
ASSETS = (
    ("cover-dark.jpg", "Logo de Bird, l'oiseau à deux ailes, sur fond obsidienne",
     "Bird's logo, the two-winged bird, on obsidian", False),
    ("scale-{lang}.png", "Un grand modèle et Bird S 4B à la même échelle : environ 100 fois plus petit",
     "A large model and Bird S 4B at the same scale: about 100 times smaller", True),
    ("logo.png", "Logo Bird S 4B", "Bird S 4B logo", True),
    ("cover-light.jpg", "Logo de Bird, l'oiseau à deux ailes, sur fond clair",
     "Bird's logo, the two-winged bird, on a light background", False),
)  # fmt: skip
# a picture query about Bird itself (in a deck whose subject is Bird): its names, the brand, its people
_ABOUT_BIRD = re.compile(
    r"\b(?:bird|birds|askbird|oiseau|oiseaux|logo|logos|brand|branding|marque|identit[ée] visuelle|mascotte|"
    r"mascot|dubrou|fondateur|fondatrice|founder|co-?founder|cofondateur|[ée]quipe|team|portrait|startup|"
    r"entreprise|company|soci[ée]t[ée]|si[èe]ge|headquarters|bureaux?|office)\b",
    re.I,
)
# what a stock picture of « a bird » is titled: never standing for Bird
_A_BIRD = re.compile(r"\b(?:birds?|oiseaux?|bird's|parrot|perroquet|sparrow|moineau|eagle|aigle|swallow|"
                     r"hirondelle|pigeon|robin|owl|hibou|chouette|toucan|hummingbird|colibri|twitter)\b", re.I)  # fmt: skip


def source(lang: str) -> str:
    from birds.harness.tools.opendata import about

    return about.PAGE["en" if lang == "en" else "fr"]


@lru_cache(maxsize=8)
def _bytes(name: str) -> bytes:
    return (DIR / name).read_bytes()


def media(index: int, mid: str, lang: str) -> om.Media:
    """The ``index``-th visual (0: the cover) as a picture ready to be placed."""
    name, alt_fr, alt_en, whole = ASSETS[index]
    lg = "en" if lang == "en" else "fr"
    m = om.prepare(_bytes(name.format(lang=lg)), mid, "web", alt=alt_en if lg == "en" else alt_fr,
                   title=f"Bird Models — {name.split('.')[0].replace('-{lang}', '')}")  # fmt: skip
    m.credit = CREDIT[lg]  # the link is the source (canvas « source »), never a URL written in the credit
    m.licence = LICENCE
    m.source = f"{source(lg)}#visuel-{index + 1}"  # one source per visual: « never the same picture twice »
    m.logo = whole
    return m


def about_bird(query: str) -> bool:
    """A picture query about Bird itself (its names, its brand, its people), in a deck about Bird."""
    return bool(_ABOUT_BIRD.search(query or ""))


def a_bird(m: om.Media | None) -> bool:
    """A stock picture that shows a bird (its title or alt text says so): never placed in a deck about Bird."""
    return m is not None and bool(_A_BIRD.search(f"{m.title} {m.alt} {m.source}"))


def pick(exclude, mid: str, lang: str, cover: bool = False) -> om.Media | None:
    """The first of Bird's visuals not yet placed (``exclude``: the sources already used); the cover gets the first
    one. None when all are placed (the slide then keeps a placeholder, never a stock bird)."""
    used = {str(x) for x in exclude or []}
    order = range(len(ASSETS)) if cover else (*range(1, len(ASSETS)), 0)
    for i in order:
        if f"{source(lang)}#visuel-{i + 1}" not in used:
            return media(i, mid, lang)
    return None


def finder(inner, lang: str, cover_query: str = "", placed=()):
    """``find(query, exclude, mid)`` for a deck about Bird (``images.resolve``): Bird's visuals for the cover and for
    queries about Bird (each once: ``placed``, the sources already in the deck, then this finder's own picks), the
    usual search for the rest, a stock bird refused."""
    import threading

    taken, lock = {str(x) for x in placed or ()}, threading.Lock()

    def find(q, exclude, mid):
        cover = mid == "w0" or bool(cover_query and q == cover_query)
        if cover or about_bird(q):
            with lock:
                m = pick([*taken, *(exclude or [])], mid, lang, cover=cover)
                if m is not None:
                    taken.add(m.source)
            return m
        m = inner(q, exclude, mid)
        return None if a_bird(m) else m

    return find


# the press kit's one size figure is « environ 100 fois plus petit » / « about 100 times smaller »: a bare « 100 fois »
# (seen live on 02/12/2026 in 13 of 16 decks about Bird, mostly as a KPI) states more than the kit does
_BARE_100 = re.compile(r"(?<![\w.,])(?<!\d )(?<!\d\u00a0)(?<!\d\u202f)(?<!environ )(?<!about )(?<!around )(?<!roughly )(?<!≈ )(?<!~)"
                       r"(100\s*(?:x|×|fois|times)(?![\w]))", re.I)  # fmt: skip
_SKIP_KEYS = {"t", "media", "src", "url", "source", "id", "query", "chart"}


def approx(block: dict, lang: str) -> int:
    """In a deck or a document about Bird: « 100 fois » becomes « environ 100 fois » (« about 100 times »), as the
    press kit says it. Every string of the block's parts (points, text, KPI values), its title and notes. Returns how many were fixed."""
    word = "about" if lang == "en" else "environ"
    n = 0

    def fix(text: str) -> str:
        nonlocal n

        def sub(m: re.Match) -> str:
            nonlocal n
            n += 1
            return f"{word.capitalize() if m.start() == 0 else word} {m.group(1)}"

        return _BARE_100.sub(sub, text)

    def walk(v):
        if isinstance(v, str):
            return fix(v)
        if isinstance(v, list):
            return [walk(x) for x in v]
        if isinstance(v, dict):
            return {k: (x if k in _SKIP_KEYS else walk(x)) for k, x in v.items()}
        return v

    block["parts"] = walk(block.get("parts") or [])
    for key in ("title", "subtitle", "notes"):  # the slide's title says it too (« 100 fois plus petit »)
        if isinstance(block.get(key), str):
            block[key] = fix(block[key])
    return n


def is_press(url: str) -> bool:
    """A source that is Bird's own press page (the ``about_bird`` card's link)."""
    from birds.harness.tools.opendata import about

    u = str(url or "").split("#", 1)[0].rstrip("/")
    return u in {p.rstrip("/") for p in about.PAGE.values()}


# ------------------------------------------------------------------ a person's brand: colours and fonts they NAMED
# « Change les couleurs : violet #6D28D9 et police Poppins »: the colours and fonts of a restyle come from the words
# only (a hex written, a colour named, a font named), never from the model's taste. The model's EditIntent may emit a
# hex: ``intent.check`` keeps it only when ``extract`` found it in the words.
NAMED: tuple[tuple[str, str], ...] = (
    (r"bleu (?:marine|nuit)|navy(?: blue)?", "#1E3A5F"), (r"bordeaux|burgundy|maroon", "#7F1D1D"),
    (r"turquoise|teal|sarcelle", "#0D9488"), (r"violet|violette|mauve|purple|pourpre", "#6D28D9"),
    (r"or|dor[ée]e?|gold|golden", "#C9A227"), (r"rouge|red", "#C62828"), (r"vert|verte|green", "#2E7D32"),
    (r"orange", "#E8590C"), (r"bleu|bleue|blue", "#1D4ED8"), (r"rose|pink", "#DB2777"),
    (r"noir|noire|black", "#111827"), (r"gris|grise|grey|gray", "#4B5563"),
)  # fmt: skip
_NAMED_RX = [(re.compile(rf"(?<![\w#-])(?:{rx})(?![\w-])", re.I), hx) for rx, hx in NAMED]
_ANY_NAMED = "(?:" + "|".join(rx for rx, _ in NAMED) + ")"
# a colour word means a colour only near a colour context (« en violet », « couleur or », « violet #… »): « or » is
# also a French conjunction, « rose » a flower, « orange » a fruit or a company
_COLOR_CTX = re.compile(r"\b(?:couleurs?|colou?rs?|teintes?|tons?|palette|charte|accent|fond|background|th[èe]me|"
                        r"en|in|du|de|le|la|un|une|plus|more|sobre|marque|brand|primary|principale?|secondaire|"
                        r"secondary|titres?|headings?|use|utilise|mets?|put|make it)\s*:?\s*$", re.I)  # fmt: skip
# the stricter context of the ambiguous words (« une rose » is a flower, « l'or » a metal): a colour word before them
_STRICT_CTX = re.compile(r"\b(?:couleurs?|colou?rs?|teintes?|tons?|palette|charte|accent|fond|background|en|in|"
                         r"du|de l['’]|plus|more|titres?|headings?|et|and)\s*:?\s*$", re.I)  # fmt: skip
_HEX_RX = re.compile(r"(?<![\w&])#([0-9A-Fa-f]{6}|[0-9A-Fa-f]{3})(?![\w])")
# fonts people name: the bundled ones, then well-known ones mapped to the nearest bundled one of the same category
_KNOWN_FONTS = {
    "inter": "sans", "poppins": "geometric", "source serif": "serif", "georgia": "serif", "carlito": "sans",
    "calibri": "sans", "montserrat": "geometric", "roboto": "sans", "open sans": "sans", "lato": "sans",
    "helvetica": "sans", "arial": "sans", "futura": "geometric", "avenir": "geometric", "raleway": "geometric",
    "nunito": "geometric", "garamond": "serif", "times": "serif", "times new roman": "serif", "merriweather": "serif",
    "playfair": "serif", "playfair display": "serif", "baskerville": "serif", "comic sans": "sans",
    "segoe": "sans", "verdana": "sans", "dm sans": "sans", "work sans": "sans", "libre baskerville": "serif",
}  # fmt: skip
_NEAREST = {"sans": "Inter", "geometric": "Poppins", "serif": "Source Serif 4"}
_FONT_CTX = re.compile(r"\b(?:police|polices|font|fonts|typo|typographie|typography|typeface|caract[èe]res?)\b",
                       re.I)  # fmt: skip


def extract(words: str) -> dict:
    """What the words NAME of a brand: {'hex': ['#6D28D9'], 'named': [('violet', '#6D28D9')], 'fonts': ['Poppins'],
    'unknown_fonts': [('Montserrat', 'Poppins')]}. ``hex``: every colour written or named (written first), upper
    case, at most 4. ``unknown_fonts``: a font named that Bird does not bundle, with the nearest bundled one of its
    category. Pure; never invents a value."""
    from . import tokens

    text = str(words or "")[:600]
    out: dict = {"hex": [], "named": [], "fonts": [], "unknown_fonts": []}
    for m in _HEX_RX.finditer(text):
        h = m.group(1)
        h = "".join(c * 2 for c in h) if len(h) == 3 else h
        h = "#" + h.upper()
        if h not in out["hex"]:
            out["hex"].append(h)
    bare = _HEX_RX.sub(" ", text)
    hits = []
    for rx, hx in _NAMED_RX:
        for m in rx.finditer(bare):
            before = bare[max(0, m.start() - 24):m.start()]
            word = m.group(0).lower()
            if word in ("or", "rose", "orange", "dorée", "doree") and not _STRICT_CTX.search(before):
                continue  # « or » the conjunction, « une rose », « Orange » the company
            nxt = bare[m.end():m.end() + 40]
            # « violet et or », « rouge, #FFF »: a list of colours (« le vin rouge et le vin blanc » is not one)
            listed = re.match(r"\s*#|\s*(?:,|et\b|and\b|/|\+)\s*(?:#|" + _ANY_NAMED + r")(?![\w-])", nxt, re.I)
            if not (_COLOR_CTX.search(before) or listed or
                    re.search(r"(?:couleurs?|colou?rs?|palette|charte)\b", text, re.I)):  # fmt: skip
                continue
            if any(m.start() < e and s < m.end() for s, e, _, _ in hits):
                continue  # « bleu marine » is one colour, not « bleu » too
            hits.append((m.start(), m.end(), word, hx))
    for _, _, word, hx in sorted(hits):
        out["named"].append((word, hx))
        if hx not in out["hex"]:
            out["hex"].append(hx)
    out["hex"] = out["hex"][:4]
    low = text.lower()
    found = []
    for name in sorted(_KNOWN_FONTS, key=len, reverse=True):
        for m in re.finditer(rf"(?<![\w-]){re.escape(name)}(?:\s*4)?(?![\w-])", low):
            if any(m.start() < e and s < m.end() for s, e, _ in found):
                continue
            found.append((m.start(), m.end(), name))
    named_font = bool(_FONT_CTX.search(text))
    for _, _, name in sorted(found):
        safe = next((f for f in tokens.SAFE_FONTS if f.lower().startswith(name)), None)
        if name == "calibri":
            safe = "Carlito"
        capital = text[low.index(name):low.index(name) + 1].isupper()
        if safe and (named_font or name in ("poppins", "source serif") or (name == "inter" and capital)):
            if safe not in out["fonts"]:
                out["fonts"].append(safe)
        elif named_font and not safe:
            nearest = _NEAREST[_KNOWN_FONTS[name]]
            shown = text[low.index(name):low.index(name) + len(name)]
            out["unknown_fonts"].append((shown[:1].upper() + shown[1:], nearest))
    return out


def font_note(unknown: str, nearest: str) -> dict:
    """« Montserrat n'est pas disponible : Poppins, la plus proche, est utilisée » (FR/EN)."""
    return {"fr": f"{unknown} n'est pas disponible : {nearest}, la plus proche, est utilisée",
            "en": f"{unknown} isn't available: using the closest, {nearest}"}  # fmt: skip

