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


def is_press(url: str) -> bool:
    """A source that is Bird's own press page (the ``about_bird`` card's link)."""
    from birds.harness.tools.opendata import about

    u = str(url or "").split("#", 1)[0].rstrip("/")
    return u in {p.rstrip("/") for p in about.PAGE.values()}

