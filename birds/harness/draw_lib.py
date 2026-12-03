"""Bird's library of drawing primitives (draw_scene): each one drawn once by hand, reviewed, and themed by CSS classes.

The model never writes geometry: it names a primitive (« sheep », « house », « sun »), a place, a size and a colour, and
the harness draws the vetted shapes below (birds/harness/draw.py). A 4B model cannot author recognisable paths; it can
compose named pieces reliably, and every drawing keeps the same quality floor.

Each primitive is drawn in a local frame of 100 units of height: ``anchor`` « base » puts (0, 0) at the bottom centre
(what stands on the ground), « center » puts it at the centre (what floats in the sky). y grows downwards, as in SVG.
A primitive is a list of parts; a part is one CSS class and its shapes:

- a fill part (``main`` = the item's colour, or a fixed colour of the palette) gets an ink outline; a part of several
  shapes is outlined as one silhouette (its shapes are drawn twice: outline under, fill over, no seams inside);
- a stroke part (``s:<colour>``) is a line of a fixed width in local units (a string, a stem, a rainbow band);
- ``shade`` / ``light`` parts are flat overlays without outline (volume, highlights).

Licence: the primitives are Bird's own work, published under CC0 (docs/DRAW.md). Pure data, no I/O.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

# the fixed colours a part may use; ``main`` is the item's colour (draw.PALETTE)
FIXED = ("red", "orange", "yellow", "green", "blue", "purple", "pink", "grey", "teal", "brown", "black", "white",
         "skin", "ink", "cream", "sky", "leaf", "wood", "gold", "skin2", "skin3", "hair2", "stone", "glow")  # fmt: skip
OVERLAYS = ("shade", "light", "glass")
# classes the renderer maps per item or per scene: the eyes and their shine follow the expression (a sleepy cat closes
# its eyes), the skin follows the person's tone, a window's pane shows the scene's time of day
SPECIAL = ("eye", "shine", "pane")


@dataclass(frozen=True)
class Part:
    cls: str  # "main" | a FIXED colour | "shade" | "light" | "s:<colour or main or ink>"
    shapes: tuple  # ("c", cx, cy, r) | ("e", cx, cy, rx, ry[, rot]) | ("r", x, y, w, h[, rx]) | ("p", d) | ("g", pts)
    #               | ("pt", d, transform): a path drawn in its own frame (the mascot)
    width: float = 0.0  # stroke parts: line width in local units
    outline: bool = True  # fill parts: an ink outline (overlays never have one)


@dataclass(frozen=True)
class Prim:
    name: str
    anchor: str  # "base" | "center"
    color: str  # default colour of the ``main`` parts ("" when the primitive has none)
    parts: tuple[Part, ...]
    zone: str = "ground"  # ground | sky | water | any: where the layout puts it by default
    size: float = 24.0  # default size in scene units (the canvas is 100 x 75)
    width: float = 1.0  # width / height ratio, for layout (overlaps, spreading)
    fr: str = ""
    en: str = ""
    fr_plural: str = ""
    feminine: bool = False
    tags: tuple[str, ...] = field(default_factory=tuple)
    # named points in the local frame, (x, y, w): « head » (top of the head, its width: hats), « eyes » (the eyes'
    # centre, their spacing: glasses), « neck » (scarf, bow, cape), « hand » (what is held), « seat » (what sits on it)
    anchors: dict = field(default_factory=dict)
    hidden: bool = False  # a pose or a variant (« cat@sleep »): drawn for its kind, never named by the model


def P(cls: str, *shapes, w: float = 0.0, o: bool = True) -> Part:
    return Part(cls, tuple(shapes), w, o and not cls.startswith("s:") and cls not in OVERLAYS)


def star_points(n: int, ro: float, ri: float, cx: float = 0, cy: float = 0, rot: float = -90) -> list:
    out = []
    for k in range(2 * n):
        r = ro if k % 2 == 0 else ri
        a = math.radians(rot + k * 180 / n)
        out.append((round(cx + r * math.cos(a), 1), round(cy + r * math.sin(a), 1)))
    return out


def _rays(n: int, r1: float, r2: float, half: float) -> list:
    out = []
    for k in range(n):
        a = 2 * math.pi * k / n
        b1, b2 = a - math.radians(half), a + math.radians(half)
        out.append(("g", [(round(r1 * math.cos(b1), 1), round(r1 * math.sin(b1), 1)),
                          (round(r2 * math.cos(a), 1), round(r2 * math.sin(a), 1)),
                          (round(r1 * math.cos(b2), 1), round(r1 * math.sin(b2), 1))]))  # fmt: skip
    return out


def _petals(n: int, cx: float, cy: float, d: float, r: float) -> list:
    return [("c", round(cx + d * math.cos(2 * math.pi * k / n), 1), round(cy + d * math.sin(2 * math.pi * k / n), 1),
             r) for k in range(n)]  # fmt: skip


_EYE = lambda x, y, r=2.6: P("eye", ("c", x, y, r), o=False)  # noqa: E731
_SHINE = lambda x, y, r=0.9: P("shine", ("c", x, y, r), o=False)  # noqa: E731


def _person(child: bool, pose: str, hair: str = "short") -> tuple[Part, ...]:
    k = 0.82 if child else 1.0
    head_r = 14 if child else 11
    head_y = -70 if child else -80
    legs = (-30 if child else -36)
    body_top = (-56 if child else -68)
    arm_y = body_top + 5
    if pose == "wave":
        arms = (("p", f"M -12 {arm_y} L -22 {arm_y + 24}"), ("p", f"M 12 {arm_y} L 24 {arm_y - 18} L 22 {arm_y - 30}"))
    elif pose == "cheer":
        arms = (("p", f"M -12 {arm_y} L -24 {arm_y - 16} L -26 {arm_y - 30}"),
                ("p", f"M 12 {arm_y} L 24 {arm_y - 16} L 26 {arm_y - 30}"))
    elif pose == "sit":
        arms = (("p", f"M -12 {arm_y} L -18 {arm_y + 20}"), ("p", f"M 12 {arm_y} L 18 {arm_y + 20}"))
    elif pose == "walk":
        arms = (("p", f"M -12 {arm_y} L -24 {arm_y + 20}"), ("p", f"M 12 {arm_y} L 18 {arm_y + 12} L 26 {arm_y + 22}"))
    else:
        arms = (("p", f"M -12 {arm_y} L -20 {arm_y + 26}"), ("p", f"M 12 {arm_y} L 20 {arm_y + 26}"))
    if pose == "sit":
        leg_parts = (P("s:ink", ("p", f"M -6 {legs} L -6 -14 L 4 -14 L 4 0"), ("p", f"M 6 {legs} L 6 -14 L 16 -14 L 16 0"),
                       w=7 * k),)  # fmt: skip
    elif pose in ("walk", "cheer"):
        spread = 12 if pose == "walk" else 9
        leg_parts = (P("s:ink", ("p", f"M -6 {legs} L {-spread - 2} -2"), ("p", f"M 6 {legs} L {spread + 2} -2"), w=7 * k),
                     P("ink", ("e", -spread - 5, -2, 6, 3), ("e", spread + 5, -2, 6, 3)))  # fmt: skip
    else:
        leg_parts = (P("s:ink", ("p", f"M -6 {legs} L -7 -2"), ("p", f"M 6 {legs} L 7 -2"), w=7 * k),
                     P("ink", ("e", -9, -2, 6, 3), ("e", 9, -2, 6, 3)))  # fmt: skip
    body = ("p", f"M -13 {body_top + 2} Q -13 {body_top} -10 {body_top} L 10 {body_top} Q 13 {body_top} 13 "
                 f"{body_top + 2} L 16 {legs + 2} L -16 {legs + 2} Z")  # fmt: skip
    back_hair = ()
    if hair == "long":
        back_hair = (P("brown", ("p", f"M {-head_r - 2} {head_y} Q {-head_r - 3} {head_y + head_r + 10} {-head_r + 2} "
                                      f"{head_y + head_r + 12} L {head_r - 2} {head_y + head_r + 12} Q {head_r + 3} "
                                      f"{head_y + head_r + 10} {head_r + 2} {head_y} Z")),)  # fmt: skip
    return (
        *back_hair,
        *leg_parts,
        P("s:skin", *arms, w=6 * k),
        P("main", body),
        P("shade", ("r", -16, legs - 4, 32, 6)),
        P("skin", ("c", 0, head_y, head_r)),
        P("brown", ("p", f"M {-head_r} {head_y} Q {-head_r} {head_y - head_r - 2} 0 {head_y - head_r - 1} Q {head_r} "
                         f"{head_y - head_r - 2} {head_r} {head_y} Q {head_r * 0.4} {head_y - head_r * 0.6} 0 "
                         f"{head_y - head_r * 0.55} Q {-head_r * 0.5} {head_y - head_r * 0.6} {-head_r} {head_y} Z")),
        _EYE(-head_r * 0.38, head_y + 1, 1.8 * k + 0.4), _EYE(head_r * 0.38, head_y + 1, 1.8 * k + 0.4),
        P("s:ink", ("p", f"M -4 {head_y + head_r * 0.45} Q 0 {head_y + head_r * 0.7} 4 {head_y + head_r * 0.45}"), w=1.6),
        P("pink", ("c", -head_r * 0.62, head_y + head_r * 0.35, 2.2), ("c", head_r * 0.62, head_y + head_r * 0.35, 2.2),
          o=False),
    )  # fmt: skip


def _person_anchors(child: bool, pose: str) -> dict:
    head_r = 14 if child else 11
    head_y = -70 if child else -80
    body_top = (-56 if child else -68)
    arm_y = body_top + 5
    hand = {"wave": (22, arm_y - 30), "cheer": (26, arm_y - 30), "sit": (18, arm_y + 20),
            "walk": (26, arm_y + 22)}.get(pose, (20, arm_y + 26))  # fmt: skip
    return {"head": (0, head_y - head_r - 1, head_r * 2.1), "eyes": (0, head_y + 1, head_r * 0.76),
            "neck": (0, body_top + 1, 26 if not child else 24), "hand": (*hand, 20 if not child else 22),
            "back": (0, body_top + 1, 26)}  # fmt: skip


_BIRD_MARK = (  # Bird's own mark (static/brand/mark.svg, 64 x 56), the mascot
    "M5 49C15 45.5 26 40.5 36 34.5c3-1.8 5.2-5.1 8.4-7.1 3.9-2.4 8.6-1.5 10.8 1.9L61.5 30.4l-5.6 2.3c-1 3.1-3.4 5.7-6.9 "
    "7.4C38 45.2 22 49.5 5 49z",
    "M40.5 31.5C38.5 21 30 10.5 14.5 5.5c4.2 6.8 6.2 14.2 8.2 20.9 1.3 4.3 3.3 8.2 6.8 11.3z",
    "M43.5 28.5c.5-7.8 3.8-15.8 10.8-22.3-1 5.9-.3 10.7-.8 15.3-.3 3.2-1.7 5.8-4.6 7.6z",
)


def _prims() -> list[Prim]:
    out: list[Prim] = []

    def add(name, anchor, color, parts, zone="ground", size=24.0, width=1.0, fr="", en="", fr_plural="",
            feminine=False, tags=(), anchors=None):  # fmt: skip
        out.append(Prim(name, anchor, color, tuple(parts), zone, size, width, fr, en, fr_plural or fr + "s",
                        feminine, tuple(tags), dict(anchors or {}), "@" in name))  # fmt: skip

    # ---------------------------------------------------------------- sky
    add("sun", "center", "yellow", [P("main", *_rays(12, 34, 50, 9)), P("main", ("c", 0, 0, 30)),
                                    P("light", ("c", -9, -9, 9))],
        zone="sky", size=18, fr="soleil", en="sun")  # fmt: skip
    add("moon", "center", "yellow", [P("main", ("p", "M 8 -40 A 40 40 0 1 0 40 8 A 32 32 0 1 1 8 -40 Z")),
                                     P("shade", ("c", -14, 10, 5), ("c", -4, 24, 3))],
        zone="sky", size=16, fr="lune", en="moon", feminine=True)  # fmt: skip
    add("star", "center", "yellow", [P("main", ("g", star_points(5, 50, 21)))], zone="sky", size=7,
        fr="étoile", en="star", feminine=True)
    add("cloud", "center", "white", [P("main", ("c", -28, 6, 20), ("c", 0, -8, 28), ("c", 28, 4, 22),
                                       ("r", -48, 4, 96, 22, 11))],
        zone="sky", size=14, width=1.7, fr="nuage", en="cloud")  # fmt: skip
    add("rainbow", "base", "", [P(f"s:{c}", ("p", f"M {-r} 0 A {r} {r} 0 0 1 {r} 0"), w=12.5)
                                for c, r in (("red", 90), ("orange", 78), ("yellow", 66), ("green", 54), ("blue", 42),
                                             ("purple", 30))],
        zone="sky", size=34, width=2.0, fr="arc-en-ciel", en="rainbow", fr_plural="arcs-en-ciel")  # fmt: skip
    add("balloon", "base", "red", [P("s:ink", ("p", "M 0 0 Q -7 -14 0 -28 Q 7 -42 0 -58"), w=1.6),
                                   P("main", ("g", [(-5, -55), (5, -55), (0, -62)])),
                                   P("main", ("e", 0, -82, 18, 22)), P("light", ("e", -7, -90, 4, 7, -20))],
        zone="sky", size=22, width=0.4, fr="ballon", en="balloon")  # fmt: skip
    add("plane", "center", "white", [P("main", ("g", [(-40, -2), (-50, -30), (-38, -30), (-24, -4)])),
                                     P("main", ("e", 0, 0, 48, 12)),
                                     P("sky", *[("c", x, -3, 3.2) for x in (-18, -8, 2, 12)]),
                                     P("sky", ("p", "M 30 -8 Q 42 -8 46 -1 L 30 -1 Z")),
                                     P("blue", ("g", [(-10, 3), (14, 3), (-4, 30), (-16, 30)])),
                                     P("shade", ("r", -46, 4, 92, 4, 2))],
        zone="sky", size=12, width=2.0, fr="avion", en="plane")  # fmt: skip
    add("bird", "center", "black", [P("s:main", ("p", "M -40 0 Q -20 -24 0 0 Q 20 -24 40 0"), w=7)],
        zone="sky", size=6, width=2.0, fr="oiseau", en="bird", fr_plural="oiseaux")
    add("kite", "center", "red", [P("s:ink", ("p", "M 0 40 Q -12 52 0 62 Q 12 72 -2 84"), w=1.6),
                                  P("main", ("g", [(0, -50), (30, -8), (0, 40), (-30, -8)])),
                                  P("shade", ("g", [(0, -50), (30, -8), (0, -8)]), ("g", [(0, -8), (-30, -8), (0, 40)])),
                                  P("s:ink", ("p", "M 0 -50 L 0 40 M -30 -8 L 30 -8"), w=1.6),
                                  P("yellow", ("g", [(-6, 58), (0, 62), (-6, 66)]), ("g", [(6, 58), (0, 62), (6, 66)]),
                                    ("g", [(-8, 76), (-2, 80), (-8, 84)]), ("g", [(4, 76), (-2, 80), (4, 84)]))],
        zone="sky", size=20, width=0.5, fr="cerf-volant", en="kite", fr_plural="cerfs-volants")  # fmt: skip
    # ---------------------------------------------------------------- nature
    add("tree", "base", "green", [P("wood", ("r", -7, -46, 14, 46, 2)), P("shade", ("r", 1, -46, 6, 46)),
                                  P("main", ("c", 0, -70, 27), ("c", -22, -54, 20), ("c", 22, -54, 20),
                                    ("c", 0, -48, 20)),
                                  P("light", ("c", -10, -78, 8))],
        size=30, width=0.8, fr="arbre", en="tree")  # fmt: skip
    add("pine", "base", "green", [P("wood", ("r", -6, -18, 12, 18, 2)),
                                  P("main", ("g", [(0, -100), (-22, -66), (22, -66)]),
                                    ("g", [(0, -84), (-30, -42), (30, -42)]), ("g", [(0, -64), (-38, -16), (38, -16)])),
                                  P("shade", ("g", [(0, -64), (38, -16), (8, -16)]))],
        size=30, width=0.76, fr="sapin", en="pine tree")  # fmt: skip
    add("palm", "base", "green", [P("wood", ("p", "M -5 0 Q 6 -40 1 -78 L 9 -78 Q 15 -40 7 0 Z")),
                                  P("main", ("e", -16, -82, 24, 7, -25), ("e", 24, -82, 24, 7, 25),
                                    ("e", -12, -90, 22, 6, 30), ("e", 18, -92, 22, 6, -35), ("e", 4, -94, 6, 20)),
                                  P("brown", ("c", 2, -76, 5), ("c", 10, -74, 5))],
        size=32, width=0.8, fr="palmier", en="palm tree")  # fmt: skip
    add("flower", "base", "pink", [P("s:green", ("p", "M 0 0 L 0 -48"), w=4),
                                   P("green", ("e", 8, -22, 9, 4, -30)),
                                   P("main", *_petals(6, 0, -58, 11, 9)), P("yellow", ("c", 0, -58, 7))],
        size=12, width=0.5, fr="fleur", en="flower", feminine=True)  # fmt: skip
    add("tulip", "base", "red", [P("s:green", ("p", "M 0 0 L 0 -46"), w=4), P("green", ("e", -8, -18, 9, 4, 30)),
                                 P("main", ("p", "M -13 -50 L -13 -70 L -6 -62 L 0 -74 L 6 -62 L 13 -70 L 13 -50 "
                                                 "Q 0 -38 -13 -50 Z"))],
        size=12, width=0.4, fr="tulipe", en="tulip", feminine=True)  # fmt: skip
    add("bush", "base", "green", [P("main", ("c", -22, -16, 16), ("c", 0, -24, 22), ("c", 22, -16, 16),
                                    ("r", -38, -16, 76, 16, 4)),
                                  P("light", ("c", -6, -32, 6))],
        size=12, width=2.0, fr="buisson", en="bush")  # fmt: skip
    add("grass_tuft", "base", "green", [P("main", ("g", [(-16, 0), (-11, -20), (-7, 0), (-3, -28), (1, 0), (6, -24),
                                                         (9, 0), (14, -18), (17, 0)]))],
        size=5, width=1.3, fr="touffe d'herbe", en="grass tuft", fr_plural="touffes d'herbe", feminine=True)  # fmt: skip
    add("mountain", "base", "grey", [P("main", ("g", [(-70, 0), (0, -100), (70, 0)])),
                                     P("shade", ("g", [(0, -100), (70, 0), (18, 0)])),
                                     P("white", ("g", [(0, -100), (-18, -74), (-8, -78), (0, -70), (8, -78), (18, -74)]))],
        size=40, width=1.4, fr="montagne", en="mountain", feminine=True)  # fmt: skip
    add("hill", "base", "green", [P("main", ("p", "M -80 0 C -50 -70 50 -70 80 0 Z")),
                                  P("light", ("e", -20, -36, 18, 5, -14))],
        size=30, width=1.6, fr="colline", en="hill", feminine=True)  # fmt: skip
    add("river", "base", "blue", [P("main", ("p", "M -100 -12 C -50 -34 -20 8 30 -14 C 60 -26 80 -18 100 -24 L 100 -6 "
                                                  "C 80 0 60 -8 30 4 C -20 26 -50 -14 -100 6 Z")),
                                  P("s:white", ("p", "M -60 -6 q 8 -4 16 0 M 40 -10 q 8 -4 16 0"), w=2.5)],
        zone="ground", size=14, width=7.0, fr="rivière", en="river", feminine=True)  # fmt: skip
    add("lake", "base", "blue", [P("main", ("e", 0, -14, 60, 14)),
                                 P("s:white", ("p", "M -30 -16 q 8 -4 16 0 M 10 -10 q 8 -4 16 0"), w=2.5)],
        size=14, width=4.3, fr="lac", en="lake")  # fmt: skip
    add("rock", "base", "grey", [P("main", ("p", "M -30 0 Q -32 -20 -12 -28 Q 8 -36 22 -22 Q 32 -12 30 0 Z")),
                                 P("shade", ("p", "M 8 -30 Q 22 -24 28 -10 L 30 0 L 10 0 Z"))],
        size=8, width=1.8, fr="rocher", en="rock")  # fmt: skip
    add("mushroom", "base", "red", [P("cream", ("p", "M -10 0 Q -12 -20 -8 -30 L 8 -30 Q 12 -20 10 0 Z")),
                                    P("main", ("p", "M -34 -28 Q -30 -70 0 -70 Q 30 -70 34 -28 Z")),
                                    P("white", ("c", -16, -44, 5), ("c", 4, -56, 5), ("c", 18, -40, 4), o=False)],
        size=10, width=1.0, fr="champignon", en="mushroom")  # fmt: skip
    add("leaf", "center", "green", [P("main", ("p", "M -40 20 Q -30 -40 40 -20 Q 20 40 -40 20 Z")),
                                    P("s:ink", ("p", "M -40 20 Q 0 0 30 -14"), w=1.6)],
        zone="any", size=10, width=1.0, fr="feuille", en="leaf", feminine=True)  # fmt: skip
    # ---------------------------------------------------------------- animals (side or front view, facing right)
    add("sheep", "base", "white", [P("ink", ("r", -24, -24, 6, 24, 2), ("r", -12, -24, 6, 24, 2), ("r", 8, -24, 6, 24, 2),
                                             ("r", 20, -24, 6, 24, 2)),
                                   P("main", ("c", -24, -44, 14), ("c", -8, -52, 15), ("c", 10, -52, 15),
                                     ("c", 24, -44, 14), ("c", -14, -32, 14), ("c", 12, -32, 14), ("c", 0, -42, 18)),
                                   P("grey", ("e", 36, -48, 11, 14, 15)), P("grey", ("e", 28, -58, 7, 3.5, -25)),
                                   P("white", ("c", 39, -51, 3.4), o=False), _EYE(40, -51, 1.8),
                                   P("light", ("c", -6, -54, 6))],
        size=22, width=1.4, fr="mouton", en="sheep", fr_plural="moutons", tags=("animal",))  # fmt: skip
    add("cat", "base", "orange", [P("s:main", ("p", "M 16 -8 Q 44 -8 38 -40"), w=8),
                                  P("main", ("e", 0, -28, 22, 28)),
                                  P("main", ("g", [(-17, -70), (-14, -96), (-2, -80)]), ("g", [(17, -70), (14, -96), (2, -80)]),
                                    ("c", 0, -66, 19)),
                                  P("pink", ("g", [(-13, -76), (-12, -90), (-6, -80)]), ("g", [(13, -76), (12, -90), (6, -80)]),
                                    o=False),
                                  P("light", ("e", 0, -24, 10, 16)),
                                  P("main", ("e", -9, -3, 8, 5), ("e", 9, -3, 8, 5)),
                                  _EYE(-7, -68, 2.8), _EYE(7, -68, 2.8), _SHINE(-6, -69), _SHINE(8, -69),
                                  P("pink", ("g", [(-3, -60), (3, -60), (0, -57)]), o=False),
                                  P("s:ink", ("p", "M -5 -54 Q -2 -52 0 -56 Q 2 -52 5 -54"), ("p", "M -8 -59 L -24 -62"),
                                    ("p", "M -8 -57 L -24 -55"), ("p", "M 8 -59 L 24 -62"), ("p", "M 8 -57 L 24 -55"),
                                    w=1.2)],
        size=18, width=0.9, fr="chat", en="cat", tags=("animal",))  # fmt: skip
    add("dog", "base", "brown", [P("s:main", ("p", "M 18 -10 Q 36 -14 34 -34"), w=7),
                                 P("main", ("e", 0, -28, 22, 28)),
                                 P("main", ("c", 0, -66, 20)),
                                 P("brown", ("e", -19, -64, 7, 15, 15), ("e", 19, -64, 7, 15, -15)),
                                 P("shade", ("e", -19, -64, 7, 15, 15), ("e", 19, -64, 7, 15, -15)),
                                 P("cream", ("e", 0, -56, 11, 8)), P("cream", ("e", 0, -24, 11, 16), o=False),
                                 P("main", ("e", -9, -3, 8, 5), ("e", 9, -3, 8, 5)),
                                 _EYE(-7, -70, 2.8), _EYE(7, -70, 2.8), _SHINE(-6, -71), _SHINE(8, -71),
                                 P("ink", ("e", 0, -60, 4, 3)),
                                 P("s:ink", ("p", "M -4 -53 Q 0 -50 4 -53"), w=1.4),
                                 P("red", ("e", 0, -49, 3, 4))],
        size=18, width=0.9, fr="chien", en="dog", tags=("animal",))  # fmt: skip
    add("cow", "base", "white", [P("main", ("r", -30, -28, 7, 28, 2), ("r", -18, -28, 7, 28, 2), ("r", 10, -28, 7, 28, 2),
                                            ("r", 22, -28, 7, 28, 2)),
                                 P("ink", ("r", -30, -5, 7, 5, 1), ("r", -18, -5, 7, 5, 1), ("r", 10, -5, 7, 5, 1),
                                   ("r", 22, -5, 7, 5, 1), o=False),
                                 P("s:ink", ("p", "M -34 -50 Q -42 -40 -40 -26"), w=2),
                                 P("main", ("r", -36, -58, 68, 32, 13)),
                                 P("ink", ("e", -18, -46, 8, 6, 20), ("e", 4, -50, 6, 5), ("e", 18, -38, 6, 4), o=False),
                                 P("cream", ("g", [(30, -70), (26, -80), (34, -72)]), ("g", [(44, -70), (48, -80), (40, -72)])),
                                 P("main", ("r", 26, -72, 22, 26, 9)),
                                 P("main", ("e", 22, -66, 7, 3.5, -20)),
                                 P("pink", ("e", 38, -48, 12, 8)),
                                 P("ink", ("c", 34, -48, 1.6), ("c", 42, -48, 1.6), o=False),
                                 _EYE(33, -62, 2.2), _EYE(43, -62, 2.2)],
        size=24, width=1.3, fr="vache", en="cow", feminine=True, tags=("animal",))  # fmt: skip
    add("horse", "base", "brown", [P("s:black", ("p", "M -30 -56 Q -44 -46 -40 -26"), w=6),
                                   P("main", ("r", -26, -44, 6, 44, 2), ("r", -15, -44, 6, 44, 2), ("r", 12, -44, 6, 44, 2),
                                     ("r", 22, -44, 6, 44, 2)),
                                   P("ink", ("r", -26, -5, 6, 5, 1), ("r", -15, -5, 6, 5, 1), ("r", 12, -5, 6, 5, 1),
                                     ("r", 22, -5, 6, 5, 1), o=False),
                                   P("main", ("e", -2, -54, 32, 15), ("g", [(16, -60), (26, -88), (40, -84), (30, -50)]),
                                     ("e", 40, -82, 14, 8, 28)),
                                   P("black", ("p", "M 24 -88 Q 18 -74 16 -58 L 21 -60 Q 24 -74 30 -86 Z")),
                                   P("main", ("g", [(28, -90), (30, -98), (34, -88)])),
                                   _EYE(38, -86, 2), P("ink", ("c", 50, -76, 1.4), o=False)],
        size=26, width=1.2, fr="cheval", en="horse", fr_plural="chevaux", tags=("animal",))  # fmt: skip
    add("rabbit", "base", "grey", [P("main", ("e", 8, -66, 5, 17, -8), ("e", 20, -64, 5, 17, 14)),
                                   P("pink", ("e", 8, -66, 2.2, 12, -8), ("e", 20, -64, 2.2, 12, 14), o=False),
                                   P("white", ("c", -26, -22, 7)),
                                   P("main", ("e", -4, -22, 22, 20), ("c", 16, -42, 13), ("e", 6, -3, 13, 4)),
                                   P("light", ("e", 2, -16, 10, 10)),
                                   _EYE(20, -45, 2.2), _SHINE(21, -46, 0.7), P("pink", ("c", 28, -40, 2.2), o=False)],
        size=14, width=1.0, fr="lapin", en="rabbit", tags=("animal",))  # fmt: skip
    add("fish", "center", "orange", [P("main", ("g", [(-28, 0), (-50, -18), (-46, 0), (-50, 18)])),
                                     P("main", ("e", 0, 0, 34, 20)),
                                     P("main", ("g", [(-6, -18), (8, -30), (12, -16)])),
                                     P("shade", ("p", "M -4 -18 Q 4 0 -4 18 L -10 17 Q -2 0 -10 -17 Z")),
                                     P("white", ("c", 18, -5, 6)), _EYE(19, -5, 3), _SHINE(20, -6),
                                     P("s:ink", ("p", "M 24 8 Q 28 6 30 2"), w=1.4)],
        zone="water", size=10, width=1.7, fr="poisson", en="fish", tags=("animal",))  # fmt: skip
    add("bird_perched", "base", "blue", [P("s:orange", ("p", "M -4 -10 L -4 0 M 4 -10 L 4 0"), w=2.2),
                                         P("main", ("g", [(-14, -22), (-36, -32), (-32, -14)])),
                                         P("main", ("e", 0, -24, 18, 15), ("c", 14, -38, 10)),
                                         P("orange", ("g", [(22, -41), (32, -37), (22, -33)])),
                                         P("shade", ("e", -4, -24, 10, 7, -15)),
                                         P("light", ("e", 4, -18, 8, 6), o=False),
                                         _EYE(17, -40, 2), _SHINE(17.6, -40.6, 0.6)],
        size=8, width=1.4, fr="oiseau", en="bird", fr_plural="oiseaux", tags=("animal",))  # fmt: skip
    add("duck", "base", "yellow", [P("main", ("g", [(-22, -18), (-36, -28), (-28, -10)])),
                                   P("main", ("e", -2, -14, 26, 14), ("c", 18, -38, 11)),
                                   P("orange", ("e", 31, -36, 9, 4)),
                                   P("shade", ("p", "M -14 -18 Q 0 -26 10 -16 Q 0 -8 -14 -18 Z")),
                                   _EYE(21, -41, 2.2), _SHINE(21.6, -41.6, 0.7)],
        zone="any", size=10, width=1.5, fr="canard", en="duck", tags=("animal",))  # fmt: skip
    add("butterfly", "center", "purple", [P("main", ("e", -18, -14, 18, 15, -20), ("e", 18, -14, 18, 15, 20),
                                            ("e", -13, 14, 12, 11, 25), ("e", 13, 14, 12, 11, -25)),
                                          P("yellow", ("c", -20, -14, 5), ("c", 20, -14, 5), o=False),
                                          P("ink", ("e", 0, 0, 4, 22)),
                                          P("s:ink", ("p", "M -2 -20 Q -8 -34 -14 -36 M 2 -20 Q 8 -34 14 -36"), w=1.6)],
        zone="sky", size=9, width=1.1, fr="papillon", en="butterfly", tags=("animal",))  # fmt: skip
    add("bee", "center", "yellow", [P("white", ("e", -6, -20, 9, 13, -20), ("e", 8, -20, 9, 13, 20)),
                                    P("ink", ("g", [(-26, 0), (-36, -3), (-36, 3)])),
                                    P("main", ("e", 0, 0, 26, 18)),
                                    P("ink", ("e", -7, 0, 4, 17.2), ("e", 7, 0, 4, 17.2), o=False),
                                    _EYE(18, -4, 2.6), P("s:ink", ("p", "M 20 -15 Q 24 -26 30 -28"), w=1.6)],
        zone="sky", size=7, width=1.4, fr="abeille", en="bee", feminine=True, tags=("animal",))  # fmt: skip
    add("ladybug", "center", "red", [P("ink", ("c", 24, 0, 13)),
                                     P("main", ("c", 0, 0, 26)),
                                     P("s:ink", ("p", "M 24 -24 L 24 24"), w=1.6),
                                     P("ink", ("c", -10, -12, 5), ("c", -12, 10, 5), ("c", 6, -16, 4), ("c", 6, 14, 4),
                                       o=False),
                                     P("white", ("c", 30, -5, 2.5), ("c", 30, 5, 2.5), o=False)],
        zone="any", size=6, width=1.3, fr="coccinelle", en="ladybug", feminine=True, tags=("animal",))  # fmt: skip
    add("owl", "base", "brown", [P("main", ("g", [(-22, -60), (-18, -78), (-8, -66)]), ("g", [(22, -60), (18, -78), (8, -66)]),
                                   ("e", 0, -38, 24, 36)),
                                 P("shade", ("e", -20, -32, 7, 18, 10), ("e", 20, -32, 7, 18, -10)),
                                 P("cream", ("e", 0, -28, 14, 20), o=False),
                                 P("white", ("c", -9, -56, 9), ("c", 9, -56, 9)),
                                 _EYE(-8, -56, 4), _EYE(8, -56, 4), _SHINE(-7, -57, 1.2), _SHINE(9, -57, 1.2),
                                 P("orange", ("g", [(-4, -48), (4, -48), (0, -40)])),
                                 P("orange", ("e", -7, -2, 6, 3), ("e", 7, -2, 6, 3))],
        size=16, width=0.7, fr="hibou", en="owl", fr_plural="hiboux", tags=("animal",))  # fmt: skip
    add("fox", "base", "orange", [P("main", ("e", 22, -14, 20, 10, -30)), P("white", ("e", 36, -24, 7, 5, -30)),
                                  P("main", ("e", 0, -26, 18, 26)),
                                  P("white", ("e", 0, -20, 9, 16), o=False),
                                  P("main", ("g", [(-22, -76), (-16, -98), (-4, -80)]), ("g", [(22, -76), (16, -98), (4, -80)]),
                                    ("g", [(-24, -74), (24, -74), (0, -44)])),
                                  P("ink", ("g", [(-17, -94), (-16, -98), (-13, -92)]), ("g", [(17, -94), (16, -98), (13, -92)]),
                                    o=False),
                                  P("white", ("g", [(-24, -74), (-8, -64), (0, -44)]), ("g", [(24, -74), (8, -64), (0, -44)]),
                                    o=False),
                                  _EYE(-8, -68, 2.6), _EYE(8, -68, 2.6), P("ink", ("c", 0, -47, 3), o=False),
                                  P("main", ("e", -8, -2, 7, 4), ("e", 8, -2, 7, 4))],
        size=18, width=1.0, fr="renard", en="fox", tags=("animal",))  # fmt: skip
    add("bear", "base", "brown", [P("main", ("c", -14, -82, 7), ("c", 14, -82, 7)),
                                  P("shade", ("c", -14, -82, 3.5), ("c", 14, -82, 3.5)),
                                  P("main", ("e", 0, -30, 24, 30), ("c", 0, -68, 18)),
                                  P("cream", ("e", 0, -26, 14, 18), o=False),
                                  P("cream", ("e", 0, -61, 8, 6)),
                                  P("main", ("e", -20, -36, 7, 13, 25), ("e", 20, -36, 7, 13, -25), ("e", -11, -3, 9, 5),
                                    ("e", 11, -3, 9, 5)),
                                  _EYE(-7, -71, 2.4), _EYE(7, -71, 2.4), P("ink", ("e", 0, -63, 3.4, 2.6), o=False),
                                  P("s:ink", ("p", "M -3 -58 Q 0 -56 3 -58"), w=1.2)],
        size=22, width=0.9, fr="ours", en="bear", fr_plural="ours", tags=("animal",))  # fmt: skip
    # ---------------------------------------------------------------- people (colour = clothes)
    add("person", "base", "blue", _person(False, "stand"), size=26, width=0.45, fr="personnage", en="person",
        tags=("person",), anchors=_person_anchors(False, "stand"))
    add("person_wave", "base", "blue", _person(False, "wave"), size=26, width=0.5, fr="personnage qui fait coucou",
        en="person waving", fr_plural="personnages qui font coucou", tags=("person",),
        anchors=_person_anchors(False, "wave"))
    add("person_sit", "base", "blue", _person(False, "sit"), size=22, width=0.5, fr="personnage assis",
        en="person sitting", fr_plural="personnages assis", tags=("person",), anchors=_person_anchors(False, "sit"))
    add("child", "base", "red", _person(True, "stand"), size=18, width=0.5, fr="enfant", en="child",
        tags=("person",), anchors=_person_anchors(True, "stand"))
    add("child_wave", "base", "red", _person(True, "wave"), size=18, width=0.55, fr="enfant qui fait coucou",
        en="child waving", fr_plural="enfants qui font coucou", tags=("person",), anchors=_person_anchors(True, "wave"))
    # ---------------------------------------------------------------- objects and buildings
    add("house", "base", "yellow", [P("brown", ("r", 16, -88, 9, 22)),
                                    P("main", ("r", -32, -54, 64, 54)),
                                    P("red", ("g", [(-42, -50), (0, -92), (42, -50)])),
                                    P("shade", ("g", [(0, -92), (42, -50), (20, -50)])),
                                    P("wood", ("r", -7, -28, 14, 28, 2)), P("gold", ("c", 4, -14, 1.6), o=False),
                                    P("sky", ("r", -26, -44, 13, 13), ("r", 13, -44, 13, 13)),
                                    P("s:ink", ("p", "M -19.5 -44 L -19.5 -31 M -26 -37.5 L -13 -37.5 M 19.5 -44 L 19.5 -31 "
                                                     "M 13 -37.5 L 26 -37.5"), w=1.4)],
        size=34, width=1.0, fr="maison", en="house", feminine=True, tags=("building",))  # fmt: skip
    add("castle", "base", "grey", [P("red", ("g", [(-30, -110), (-30, -100), (-20, -105)]), ("g", [(36, -110), (36, -100), (46, -105)])),
                                   P("s:ink", ("p", "M -30 -110 L -30 -92 M 36 -110 L 36 -92"), w=1.6),
                                   P("main", ("p", "M -44 0 L -44 -92 L -38 -92 L -38 -86 L -33 -86 L -33 -92 L -27 -92 "
                                                   "L -27 -86 L -22 -86 L -22 -92 L -16 -92 L -16 -60 L 22 -60 L 22 -92 "
                                                   "L 28 -92 L 28 -86 L 33 -86 L 33 -92 L 39 -92 L 39 -86 L 44 -86 L 44 -92 "
                                                   "L 50 -92 L 50 0 Z")),
                                   P("shade", ("r", 22, -86, 28, 86)),
                                   P("ink", ("p", "M -10 0 L -10 -24 Q 3 -38 16 -24 L 16 0 Z")),
                                   P("sky", ("r", -34, -72, 8, 12, 4), ("r", 32, -72, 8, 12, 4))],
        size=36, width=1.0, fr="château", en="castle", fr_plural="châteaux", tags=("building",))  # fmt: skip
    add("school", "base", "orange", [P("main", ("r", -46, -50, 92, 50)), P("red", ("g", [(-52, -48), (0, -70), (52, -48)])),
                                     P("main", ("r", -12, -86, 24, 24)), P("red", ("g", [(-16, -84), (0, -100), (16, -84)])),
                                     P("white", ("c", 0, -74, 7)),
                                     P("s:ink", ("p", "M 0 -74 L 0 -78 M 0 -74 L 3 -74"), w=1.4),
                                     P("sky", ("r", -38, -40, 12, 12), ("r", -20, -40, 12, 12), ("r", 8, -40, 12, 12),
                                       ("r", 26, -40, 12, 12)),
                                     P("wood", ("r", -7, -24, 14, 24, 2)),
                                     P("shade", ("r", -46, -50, 92, 4))],
        size=34, width=1.4, fr="école", en="school", feminine=True, tags=("building",))  # fmt: skip
    add("car", "base", "red", [P("main", ("p", "M -46 -10 L -46 -26 Q -45 -32 -37 -33 L -25 -34 L -14 -48 L 16 -48 "
                                              "L 29 -34 L 40 -33 Q 47 -31 47 -22 L 47 -10 Z")),
                               P("sky", ("g", [(-20, -35), (-11, -45), (-1, -45), (-1, -35)]),
                                 ("g", [(3, -35), (3, -45), (14, -45), (23, -35)])),
                               P("shade", ("r", -46, -18, 93, 6)),
                               P("yellow", ("e", 44, -26, 3, 2.4)),
                               P("ink", ("c", -26, -10, 10), ("c", 28, -10, 10)),
                               P("grey", ("c", -26, -10, 4.5), ("c", 28, -10, 4.5), o=False)],
        size=16, width=2.4, fr="voiture", en="car", feminine=True, tags=("vehicle",))  # fmt: skip
    add("bus", "base", "yellow", [P("main", ("r", -50, -56, 100, 46, 8)),
                                  P("sky", ("r", -42, -48, 16, 14, 2), ("r", -22, -48, 16, 14, 2), ("r", -2, -48, 16, 14, 2),
                                    ("r", 18, -48, 12, 14, 2), ("r", 34, -48, 12, 20, 2)),
                                  P("shade", ("r", -50, -22, 100, 6)),
                                  P("ink", ("c", -30, -10, 10), ("c", 30, -10, 10)),
                                  P("grey", ("c", -30, -10, 4.5), ("c", 30, -10, 4.5), o=False)],
        size=22, width=2.0, fr="bus", en="bus", fr_plural="bus", tags=("vehicle",))  # fmt: skip
    add("bike", "base", "blue", [P("s:ink", ("c", -26, -18, 16), ("c", 26, -18, 16), w=4),
                                 P("s:main", ("p", "M -26 -18 L -2 -18 L -10 -44 Z M -10 -44 L 18 -44 L -2 -18 "
                                                    "M 18 -44 L 26 -18 M 18 -44 L 16 -52 L 24 -54"), w=3.5),
                                 P("ink", ("r", -18, -50, 14, 4, 2)), P("ink", ("c", -2, -18, 3))],
        size=14, width=1.9, fr="vélo", en="bike", tags=("vehicle",))  # fmt: skip
    add("boat", "base", "red", [P("s:ink", ("p", "M 0 -16 L 0 -92"), w=2.4),
                                P("red", ("g", [(0, -92), (14, -88), (0, -84)])),
                                P("white", ("g", [(3, -84), (3, -22), (38, -22)]), ("g", [(-3, -76), (-3, -22), (-28, -22)])),
                                P("main", ("p", "M -46 -18 L 46 -18 L 34 0 L -34 0 Z")),
                                P("shade", ("p", "M -40 -9 L 40 -9 L 34 0 L -34 0 Z"))],
        zone="water", size=22, width=1.0, fr="bateau", en="boat", fr_plural="bateaux", tags=("vehicle",))  # fmt: skip
    add("train", "base", "green", [P("main", ("r", -50, -40, 34, 28, 3)),
                                   P("main", ("r", -10, -34, 40, 22, 3), ("r", 18, -60, 22, 48, 3)),
                                   P("ink", ("r", 2, -50, 8, 16)), P("red", ("r", 14, -64, 30, 6, 2)),
                                   P("sky", ("r", -44, -34, 9, 10, 1), ("r", -30, -34, 9, 10, 1), ("r", 23, -54, 12, 12, 1)),
                                   P("grey", ("g", [(40, -14), (50, -2), (40, -2)])),
                                   P("ink", ("c", -42, -8, 7), ("c", -24, -8, 7), ("c", -2, -8, 7), ("c", 16, -8, 7),
                                     ("c", 32, -8, 7))],
        size=20, width=2.0, fr="train", en="train", tags=("vehicle",))  # fmt: skip
    add("rocket", "center", "white", [P("orange", ("p", "M -12 28 Q 0 62 12 28 Z")), P("yellow", ("p", "M -6 28 Q 0 46 6 28 Z"), o=False),
                                      P("red", ("g", [(-17, 0), (-30, 26), (-12, 22)]), ("g", [(17, 0), (30, 26), (12, 22)])),
                                      P("main", ("p", "M 0 -60 Q 24 -30 18 22 L -18 22 Q -24 -30 0 -60 Z")),
                                      P("red", ("p", "M 0 -60 Q 12 -46 16 -34 L -16 -34 Q -12 -46 0 -60 Z")),
                                      P("sky", ("c", 0, -12, 8)), P("light", ("c", -3, -15, 3), o=False),
                                      P("shade", ("p", "M 6 -40 Q 18 -20 14 22 L 18 22 Q 24 -30 8 -52 Z"))],
        zone="sky", size=26, width=0.6, fr="fusée", en="rocket", feminine=True, tags=("vehicle",))  # fmt: skip
    add("tent", "base", "orange", [P("main", ("g", [(-42, 0), (0, -62), (42, 0)])),
                                   P("shade", ("g", [(0, -62), (42, 0), (14, 0)])),
                                   P("ink", ("g", [(-11, 0), (0, -32), (11, 0)])),
                                   P("s:ink", ("p", "M 0 -62 L 0 -70"), w=2)],
        size=18, width=1.4, fr="tente", en="tent", feminine=True)  # fmt: skip
    add("fence", "base", "brown", [P("main", *[("g", [(x - 6, 0), (x - 6, -36), (x, -44), (x + 6, -36), (x + 6, 0)])
                                              for x in (-42, -21, 0, 21, 42)]),
                                  P("main", ("r", -50, -30, 100, 6), ("r", -50, -14, 100, 6))],
        size=10, width=2.2, fr="barrière", en="fence", feminine=True)  # fmt: skip
    add("table", "base", "brown", [P("main", ("r", -40, -44, 6, 44), ("r", 34, -44, 6, 44)),
                                  P("main", ("r", -48, -50, 96, 8, 2)), P("shade", ("r", -48, -44, 96, 2))],
        size=14, width=2.0, fr="table", en="table", feminine=True)  # fmt: skip
    add("cake", "base", "pink", [P("grey", ("e", 0, -3, 46, 5)),
                                 P("main", ("r", -36, -40, 72, 36, 4)),
                                 P("cream", ("p", "M -36 -40 L 36 -40 L 36 -30 Q 30 -24 24 -30 Q 18 -24 12 -30 Q 6 -24 0 -30 "
                                                  "Q -6 -24 -12 -30 Q -18 -24 -24 -30 Q -30 -24 -36 -30 Z")),
                                 P("red", ("c", -20, -16, 3), ("c", 0, -16, 3), ("c", 20, -16, 3), o=False),
                                 P("blue", ("r", -22, -60, 6, 20, 2)), P("yellow", ("r", -3, -62, 6, 22, 2)),
                                 P("green", ("r", 16, -60, 6, 20, 2)),
                                 P("orange", ("e", -19, -66, 3.4, 5.5), ("e", 0, -68, 3.4, 5.5), ("e", 19, -66, 3.4, 5.5))],
        size=16, width=1.6, fr="gâteau", en="cake", fr_plural="gâteaux")  # fmt: skip
    add("gift", "base", "red", [P("main", ("r", -30, -46, 60, 46)), P("main", ("r", -34, -56, 68, 12, 2)),
                                P("yellow", ("e", -10, -62, 10, 6, 20), ("e", 10, -62, 10, 6, -20)),
                                P("yellow", ("r", -5, -56, 10, 56), o=False), P("shade", ("r", -30, -44, 60, 4))],
        size=12, width=1.2, fr="cadeau", en="gift", fr_plural="cadeaux")  # fmt: skip
    add("heart", "center", "red", [P("main", ("p", "M 0 34 C -60 -4 -40 -44 -16 -44 C -6 -44 0 -36 0 -28 C 0 -36 6 -44 16 "
                                                   "-44 C 40 -44 60 -4 0 34 Z")),
                                   P("light", ("e", -20, -24, 6, 9, 30))],
        zone="any", size=16, width=1.2, fr="cœur", en="heart")  # fmt: skip
    add("map_pin", "base", "red", [P("main", ("p", "M 0 0 C -6 -20 -24 -34 -24 -56 A 24 24 0 0 1 24 -56 C 24 -34 6 -20 0 0 Z")),
                                   P("white", ("c", 0, -57, 9))],
        size=10, width=0.6, fr="repère", en="map pin")  # fmt: skip
    add("sign", "base", "brown", [P("main", ("r", -4, -50, 8, 50)), P("cream", ("r", -40, -86, 80, 40, 4))],
        size=22, width=1.0, fr="panneau", en="sign", fr_plural="panneaux")  # fmt: skip
    add("book", "center", "blue", [P("white", ("r", -36, -28, 74, 56, 3)), P("main", ("r", -40, -30, 76, 56, 4)),
                                   P("shade", ("r", -40, -30, 10, 56)),
                                   P("s:white", ("p", "M -22 -16 L 24 -16 M -22 -8 L 16 -8"), w=2)],
        zone="any", size=10, width=1.4, fr="livre", en="book")  # fmt: skip
    add("cup", "base", "teal", [P("s:main", ("p", "M 22 -34 Q 40 -34 36 -20 Q 32 -10 20 -12"), w=6),
                                P("main", ("p", "M -24 -46 L 24 -46 L 20 -4 Q 19 0 14 0 L -14 0 Q -19 0 -20 -4 Z")),
                                P("light", ("r", -18, -40, 5, 30, 2)),
                                P("s:grey", ("p", "M -8 -54 q -6 -8 0 -16 M 6 -54 q -6 -8 0 -16"), w=2.5)],
        size=10, width=1.2, fr="tasse", en="cup", feminine=True)  # fmt: skip
    add("bird_mascot", "center", "blue", [P("main", *[("pt", d, "translate(-51.2 -44.8) scale(1.6)") for d in _BIRD_MARK],
                                            o=False)],
        zone="sky", size=18, width=1.15, fr="oiseau Bird", en="Bird's bird", fr_plural="oiseaux Bird")
    # ---------------------------------------------------------------- basic shapes (logos, schemas)
    add("circle", "center", "blue", [P("main", ("c", 0, 0, 50))], zone="any", size=20, fr="cercle", en="circle")
    add("ellipse", "center", "blue", [P("main", ("e", 0, 0, 50, 32))], zone="any", size=16, width=1.5,
        fr="ellipse", en="ellipse", feminine=True)
    add("rect", "center", "blue", [P("main", ("r", -50, -35, 100, 70))], zone="any", size=16, width=1.4,
        fr="rectangle", en="rectangle")
    add("roundrect", "center", "blue", [P("main", ("r", -50, -35, 100, 70, 14))], zone="any", size=16, width=1.4,
        fr="rectangle arrondi", en="rounded rectangle", fr_plural="rectangles arrondis")
    add("triangle", "center", "blue", [P("main", ("g", [(0, -50), (52, 40), (-52, 40)]))], zone="any", size=18,
        width=1.1, fr="triangle", en="triangle")
    add("line", "center", "black", [P("s:main", ("p", "M -50 0 L 50 0"), w=6)], zone="any", size=20, width=4.0,
        fr="ligne", en="line", feminine=True)  # never « trait »: « au trait » is a style (a colouring page)
    add("arrow", "center", "black", [P("s:main", ("p", "M -50 0 L 34 0"), w=7),
                                     P("main", ("g", [(30, -16), (52, 0), (30, 16)]))],
        zone="any", size=16, width=4.0, fr="flèche", en="arrow", feminine=True)  # fmt: skip
    add("flow_box", "center", "blue", [P("main", ("r", -50, -26, 100, 52, 10)), P("light", ("r", -46, -22, 92, 18, 8))],
        zone="any", size=12, width=1.9, fr="boîte", en="box", feminine=True)
    add("text", "center", "black", [], zone="any", size=8, width=4.0, fr="texte", en="text")
    from birds.harness import draw_more

    draw_more.register(add)
    return [p if p.anchors or p.name not in _ANCHORS else Prim(**{**p.__dict__, "anchors": _ANCHORS[p.name]})
            for p in out]  # fmt: skip


# the anchors of the primitives drawn above (hats, glasses, a scarf, what the hand holds, what sits on it)
_ANCHORS = {
    "cat": {"head": (0, -86, 38), "eyes": (0, -68, 14), "neck": (0, -49, 28), "hand": (10, -10, 26)},
    "dog": {"head": (0, -87, 34), "eyes": (0, -70, 14), "neck": (0, -48, 28), "hand": (10, -10, 26)},
    "fox": {"head": (0, -82, 36), "eyes": (0, -68, 16), "neck": (0, -46, 26), "hand": (9, -10, 24)},
    "bear": {"head": (0, -87, 36), "eyes": (0, -71, 14), "neck": (0, -51, 30), "hand": (20, -26, 30)},
    "owl": {"head": (0, -70, 40), "eyes": (0, -56, 18), "neck": (0, -42, 30)},
    "sheep": {"head": (36, -63, 22)},
    "rabbit": {"head": (16, -56, 26)},
    "cow": {"head": (37, -73, 24)},
    "horse": {"head": (38, -93, 18)},
    "duck": {"head": (18, -50, 22)},
    "bird_perched": {"head": (14, -48, 20)},
    "penguin": {"head": (0, -85, 34)},
    "table": {"seat": (0, -50, 80)},
    "house": {"seat": (0, -92, 30)},
    "rock": {"seat": (0, -30, 40)},
    "hill": {"seat": (0, -52, 60)},
}  # fmt: skip
# the poses a kind can take (the first is the kind itself) and its variants: hidden primitives « kind@name »
POSES = {
    "cat": ("sit", "stand", "walk", "jump", "sleep"), "dog": ("sit", "stand", "walk", "jump", "sleep"),
    "fox": ("sit", "stand", "walk", "jump", "sleep"), "bear": ("sit", "stand", "walk", "sleep"),
    "rabbit": ("sit", "jump", "sleep"), "sheep": ("stand", "jump", "sleep"), "lion": ("stand", "walk", "sleep"),
    "pig": ("stand", "walk", "sleep"), "mouse": ("stand", "walk", "sleep"),
    "person": ("stand", "wave", "sit", "cheer", "walk"), "child": ("stand", "wave", "cheer", "walk"),
}  # fmt: skip
VARIANTS = {
    "tree": ("round", "blossom", "bare", "birch"), "house": ("cottage", "cabin", "modern"),
    "building": ("block", "tall", "shop"), "robot": ("square", "round"), "monster": ("furry", "two"),
    "pumpkin": ("plain", "carved"), "cloud": ("white", "rain"), "person": ("short", "long"), "child": ("short", "long"),
}  # fmt: skip
POSE_ALIAS = {("person", "wave"): "person_wave", ("person", "sit"): "person_sit", ("child", "wave"): "child_wave"}


def prim_for(kind: str, pose: str = "", variant: str = "") -> Prim:
    """The primitive drawn for a kind in a pose or a variant (« cat », « sleep » → cat@sleep); the kind itself when it
    has no such pose or variant."""
    if pose and pose != (POSES.get(kind) or ("",))[0]:
        name = POSE_ALIAS.get((kind, pose)) or f"{kind}@{pose}"
        if name in PRIMS:
            return PRIMS[name]
    if variant and variant != (VARIANTS.get(kind) or ("",))[0]:
        name = f"{kind}@{variant}"
        if name in PRIMS:
            return PRIMS[name]
    return PRIMS[kind]


PRIMS: dict[str, Prim] = {p.name: p for p in _prims()}
KINDS: tuple[str, ...] = tuple(k for k, p in PRIMS.items() if not p.hidden)
GROUND_KINDS = frozenset(k for k, p in PRIMS.items() if p.anchor == "base" and p.zone == "ground")
SKY_KINDS = frozenset(k for k, p in PRIMS.items() if p.zone == "sky")
LICENSE = {"fr": "Formes de Bird, CC0 (libre réutilisation)", "en": "Bird's shapes, CC0 (free to reuse)"}
