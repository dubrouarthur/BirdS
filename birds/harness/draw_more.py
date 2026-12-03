"""More of Bird's drawing primitives (draw_scene, v2 of 03/12/2026): poses of the animals asked most, the new families
(indoor, city, fantasy, food, sea, weather, vehicles, props), the variants of a kind (a bare tree, a log cabin, a carved
pumpkin) and the accessories (hats, a helmet, a scarf, glasses, an umbrella held in the hand).

Same frame and same rules as birds/harness/draw_lib.py: 100 units of height, y down, (0, 0) at the bottom centre
(« base ») or at the centre (« center »); parts are one CSS class each. A pose or a variant is a hidden primitive named
``kind@pose`` (``cat@sleep``): the model names the kind and the pose, never the hidden name. Accessories are drawn in
the frame of an anchor of the primitive (``head``: the top of the head, 40 units wide; ``neck``; ``eyes``: 20 units
between the eyes; ``hand``): a party hat sits on any head, whatever the animal.

Licence: Bird's own work, published under CC0 (docs/DRAW.md). Pure data, no I/O.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from birds.harness.draw_lib import _EYE, _SHINE, P, Part, star_points

# ---------------------------------------------------------------- animals in profile and asleep, from shared parts

# what tells the species apart in a side view (facing right) and asleep
SPECIES = {
    "cat": {"ears": "point", "tail": "thin", "snout": "", "nose": "pink", "whiskers": True},
    "dog": {"ears": "flop", "tail": "short", "snout": "cream", "nose": "ink", "tongue": True},
    "fox": {"ears": "point", "tail": "bush", "snout": "white", "nose": "ink", "chest": "white", "pointy": True},
    "bear": {"ears": "round", "tail": "stub", "snout": "cream", "nose": "ink", "bulky": True},
    "lion": {"ears": "round", "tail": "tuft", "snout": "cream", "nose": "ink", "mane": True},
    "pig": {"ears": "small", "tail": "curl", "snout": "disc", "nose": "", "bulky": True},
    "mouse": {"ears": "big", "tail": "long", "snout": "", "nose": "pink", "whiskers": True},
    "rabbit": {"ears": "long", "tail": "puff", "snout": "", "nose": "pink"},
}


def _ears(sp: dict, hx: float, hy: float, r: float, lying: bool = False) -> tuple[list, list]:
    """(shapes joined to the head's silhouette, parts drawn over it) for the ears of a head at (hx, hy)."""
    e = sp["ears"]
    if e == "point":
        return [("g", [(hx - 12, hy - 8), (hx - 10, hy - r - 14), (hx - 1, hy - r + 1)]),
                ("g", [(hx - 2, hy - r + 2), (hx + 6, hy - r - 14), (hx + 11, hy - 6)])], \
            [P("pink", ("g", [(hx - 9, hy - r - 1), (hx - 9, hy - r - 9), (hx - 4, hy - r + 1)]), o=False)]
    if e == "round":
        return [("c", hx - 9, hy - r + 2, 6.5), ("c", hx + 7, hy - r + 1, 6)], []
    if e == "small":
        return [("g", [(hx - 10, hy - r + 4), (hx - 6, hy - r - 8), (hx + 1, hy - r + 2)])], []
    if e == "big":
        return [("c", hx - 6, hy - r - 2, 9)], [P("pink", ("c", hx - 6, hy - r - 2, 5), o=False)]
    if e == "long":
        if lying:
            return [("e", hx - 16, hy - 10, 5, 16, -70), ("e", hx - 14, hy - 4, 5, 15, -80)], []
        return [("e", hx - 6, hy - r - 13, 5, 16, -10), ("e", hx + 4, hy - r - 12, 5, 16, 12)], \
            [P("pink", ("e", hx - 6, hy - r - 13, 2.2, 11, -10), o=False)]
    return [], [P("brown", ("e", hx - 9, hy + 2, 6, 13, 20)), P("shade", ("e", hx - 9, hy + 2, 6, 13, 20))]  # flop


def _tail(sp: dict, x: float, y: float, lying: bool = False) -> list[Part]:
    t = sp["tail"]
    if t == "thin":
        d = f"M {x} {y} Q {x - 30} {y + 14} {x + 10} {y + 18}" if lying else \
            f"M {x} {y} Q {x - 18} {y - 6} {x - 14} {y - 32}"  # fmt: skip
        return [P("s:main", ("p", d), w=6)]
    if t == "long":
        return [P("s:ink", ("p", f"M {x} {y + 6} Q {x - 26} {y + 16} {x - 30} {y + 34}"), w=2)]
    if t == "bush":
        if lying:
            return [P("main", ("e", x + 22, y + 15, 30, 7)), P("white", ("e", x + 48, y + 15, 7, 5.5))]
        return [P("main", ("e", x - 10, y - 12, 9, 22, -40)), P("white", ("e", x - 22, y - 26, 5.5, 7, -40))]
    if t == "short":
        return [P("s:main", ("p", f"M {x} {y} Q {x - 10} {y - 8} {x - 8} {y - 18}"), w=6)]
    if t == "stub":
        return [P("main", ("c", x, y, 6))]
    if t == "puff":
        return [P("white", ("c", x, y + 4, 8))]
    if t == "curl":
        return [P("s:main", ("p", f"M {x} {y} q -8 -2 -6 -9 q 4 -6 8 0 q 2 6 -6 6"), w=2.6)]
    if t == "tuft":  # the lion's
        return [P("s:main", ("p", f"M {x} {y} Q {x - 20} {y + 6} {x - 22} {y + 26}"), w=4),
                P("brown", ("e", x - 22, y + 30, 5, 7))]
    return []


def side(kind: str, pose: str) -> tuple[tuple[Part, ...], dict]:
    """A four-legged animal in profile, facing right: standing, walking or jumping. (parts, anchors)"""
    sp = SPECIES[kind]
    bulky = sp.get("bulky", False)
    lift = 12 if pose == "jump" else 0
    by = -44 - lift
    brx, bry = (36, 21) if bulky else (32, 17)
    hx, hy, hr = (31, -64 - lift, 17)
    if kind == "mouse":
        brx, bry, hx, hr = 28, 15, 27, 13
    hip = by + 8
    if pose == "walk":
        feet = ((-36, -16), (-12, -24), (34, 12), (8, 20))  # (foot x, hip x): near back, far back, near front, far front
    elif pose == "jump":
        feet = ((-50, -18), (-42, -14), (48, 16), (40, 10))
    else:
        feet = ((-24, -24), (-14, -14), (22, 22), (12, 12))
    fy = -14 if pose == "jump" else -2
    lw = 11 if bulky else 9
    if kind == "mouse":
        lw = 6
    leg = lambda fx, hx_: ("p", f"M {hx_} {hip} L {fx} {fy}")  # noqa: E731
    parts: list[Part] = []
    if pose == "jump":
        parts.append(P("shade", ("e", 0, -1, 34, 3)))
    parts += _tail(sp, -brx + 4, by - 4)
    parts.append(P("s:main", leg(*feet[1]), leg(*feet[3]), w=lw))  # far legs, in the shade of the body
    parts.append(P("shade", ("c", feet[1][0], fy, lw / 2), ("c", feet[3][0], fy, lw / 2)))
    parts.append(P("s:main", leg(*feet[0]), leg(*feet[2]), w=lw))  # near legs, under the body too
    if sp.get("mane"):
        parts.append(P("brown", ("g", star_points(11, hr + 12, hr + 5, hx - 2, hy + 2))))
    ear_shapes, ear_parts = _ears(sp, hx, hy, hr)
    neck = ("e", hx - 12, hy + 12, 11, 15, 35)
    parts.append(P("main", ("e", -4, by, brx, bry), neck, ("c", hx, hy, hr), *ear_shapes))
    parts += ear_parts
    parts.append(P("light", ("e", -2, by + bry * 0.55, brx * 0.6, bry * 0.3)))
    if sp.get("chest"):
        parts.append(P(sp["chest"], ("e", hx - 10, hy + 18, 8, 11, 20), o=False))
    snout = sp["snout"]
    sx = hx + hr - 2
    if snout == "disc":
        parts.append(P("pink", ("e", sx + 3, hy + 3, 5, 7)))
        parts.append(P("ink", ("e", sx + 4, hy + 1, 1, 1.6), ("e", sx + 4, hy + 5, 1, 1.6), o=False))
    elif snout:
        long = sp.get("pointy")
        parts.append(P(snout, ("e", sx + (5 if long else 2), hy + 5, 11 if long else 9, 6 if long else 7)))
    nose = sp["nose"]
    if nose:
        parts.append(P(nose, ("e", sx + (14 if sp.get("pointy") else 9), hy + 2, 3, 2.4), o=False))
    parts += [_EYE(hx + 6, hy - 4, 2.6), _SHINE(hx + 6.8, hy - 4.8)]
    parts.append(P("s:ink", ("p", f"M {sx + 3} {hy + 10} Q {sx + 7} {hy + 12} {sx + 10} {hy + 9}"), w=1.2))
    if sp.get("tongue") and pose != "sleep":
        parts.append(P("red", ("e", sx + 7, hy + 13, 2.5, 3.5)))
    if sp.get("whiskers"):
        parts.append(P("s:ink", ("p", f"M {sx + 4} {hy + 4} L {sx + 18} {hy}"), ("p", f"M {sx + 4} {hy + 6} L {sx + 18} "
                                                                                    f"{hy + 9}"), w=1))  # fmt: skip
    if kind == "rabbit":
        parts.append(P("main", ("e", feet[0][0] - 4, fy - 2, 10, 4)))
    anchors = {"head": (hx, hy - hr - 1, hr * 2), "neck": (hx - 10, hy + 14, 20)}
    return tuple(parts), anchors


def curl(kind: str) -> tuple[tuple[Part, ...], dict]:
    """The same animal asleep, curled up, its eyes closed and a « z z »."""
    sp = SPECIES[kind]
    hx, hy, hr = 27, -22, 15
    parts: list[Part] = []
    if sp["tail"] not in ("bush", "thin"):
        parts += _tail(sp, -36, -24)
    ear_shapes, ear_parts = _ears(sp, hx, hy, hr, lying=True)
    if sp.get("mane"):
        parts.append(P("brown", ("g", star_points(11, hr + 10, hr + 4, hx, hy))))
    parts.append(P("main", ("e", -6, -20, 38, 19), ("c", hx, hy, hr), *ear_shapes))
    parts += ear_parts
    parts.append(P("light", ("e", -10, -28, 20, 6)))
    if sp["tail"] in ("bush", "thin"):
        parts += _tail(sp, -38, -12, lying=True)
    parts.append(P("main", ("e", hx + 6, -4, 9, 4)))
    snout = sp["snout"]
    if snout == "disc":
        parts.append(P("pink", ("e", hx + 15, hy + 3, 4.5, 6)))
    elif snout:
        parts.append(P(snout, ("e", hx + 11, hy + 5, 8, 6)))
    if sp["nose"]:
        parts.append(P(sp["nose"], ("e", hx + 17, hy + 3, 2.6, 2), o=False))
    parts.append(_EYE(hx + 4, hy - 2, 2.6))
    parts.append(P("s:ink", ("p", "M 44 -46 L 51 -46 L 44 -39 L 51 -39 M 54 -60 L 59 -60 L 54 -55 L 59 -55"), w=1.8))
    return tuple(parts), {"head": (hx, hy - hr - 1, hr * 2)}


# ---------------------------------------------------------------- accessories, in the frame of an anchor

@dataclass(frozen=True)
class Acc:
    name: str
    anchor: str  # head | neck | eyes | hand
    parts: tuple[Part, ...]
    fr: str
    en: str
    back: bool = False  # drawn behind the body (a cape)
    feminine: bool = False


ACCESSORIES: dict[str, Acc] = {a.name: a for a in (
    Acc("party_hat", "head", (P("pink", ("g", [(-13, 5), (0, -32), (13, 5)])),
                              P("yellow", ("c", -4, -6, 2.6), ("c", 5, -14, 2.4), ("c", -1, -22, 2), o=False),
                              P("yellow", ("c", 0, -33, 4.5))), "chapeau de fête", "party hat"),
    Acc("crown", "head", (P("gold", ("g", [(-16, 5), (-17, -13), (-8, -4), (0, -17), (8, -4), (17, -13), (16, 5)])),
                          P("red", ("c", 0, -1, 2.6), o=False), P("blue", ("c", -9, 0, 2), ("c", 9, 0, 2), o=False)),
        "couronne", "crown", feminine=True),
    Acc("witch_hat", "head", (P("black", ("e", 0, 3, 27, 5.5)),
                              P("black", ("p", "M -13 3 L 3 -30 Q 7 -38 16 -33 L 10 -30 L 13 3 Z")),
                              P("purple", ("r", -13, -5, 26, 6)), P("gold", ("r", -3, -6, 6, 8, 1), o=False)),
        "chapeau de sorcière", "witch's hat"),
    Acc("santa_hat", "head", (P("red", ("p", "M -17 4 Q -8 -30 24 -20 L 13 4 Z")), P("white", ("r", -19, -2, 38, 9, 4.5)),
                              P("white", ("c", 25, -20, 5.5))), "bonnet de Noël", "Santa hat"),
    Acc("helmet", "head", (P("glass", ("c", 0, 20, 30)), P("light", ("e", -12, 6, 6, 10, 30)),
                           P("white", ("r", -24, 45, 48, 9, 4.5)), P("grey", ("c", -14, 49, 2), ("c", 14, 49, 2),
                                                                     o=False)),
        "casque d'astronaute", "space helmet"),
    Acc("scarf", "neck", (P("red", ("r", 4, 0, 10, 24, 3)), P("red", ("r", -20, -5, 40, 11, 5.5)),
                          P("white", ("r", -8, -5, 4, 11), ("r", 4, -5, 4, 11), ("r", 4, 10, 10, 3), o=False)),
        "écharpe", "scarf", feminine=True),
    Acc("bow", "neck", (P("red", ("g", [(-15, -9), (0, 0), (-15, 9)]), ("g", [(15, -9), (0, 0), (15, 9)])),
                        P("red", ("c", 0, 0, 4.5))), "nœud papillon", "bow tie"),
    Acc("glasses", "eyes", (P("light", ("c", -10, 0, 7), ("c", 10, 0, 7)),
                            P("s:ink", ("c", -10, 0, 7), ("c", 10, 0, 7), ("p", "M -3 -1 Q 0 -3 3 -1"), w=2.2)),
        "lunettes", "glasses", feminine=True),
    Acc("cape", "neck", (P("red", ("p", "M -15 0 L 15 0 L 34 76 Q 0 86 -34 76 Z")),
                         P("shade", ("p", "M 4 0 L 15 0 L 34 76 Q 22 80 12 81 Z"))), "cape", "cape", back=True,
        feminine=True),
    Acc("umbrella", "hand", (P("s:ink", ("p", "M 0 0 L 0 -60 M 0 2 q 0 6 -6 5"), w=2.4),
                             P("blue", ("p", "M -38 -58 Q -36 -94 0 -96 Q 36 -94 38 -58 Q 29 -65 19 -58 Q 10 -65 0 -58 "
                                             "Q -10 -65 -19 -58 Q -29 -65 -38 -58 Z")),
                             P("shade", ("p", "M 0 -96 Q 20 -90 19 -58 Q 10 -65 0 -58 Z"))), "parapluie", "umbrella"),
    Acc("balloon", "hand", (P("s:ink", ("p", "M 0 0 Q -7 -20 0 -40 Q 6 -54 0 -64"), w=1.4),
                            P("red", ("g", [(-4, -62), (4, -62), (0, -67)])), P("red", ("e", 0, -84, 14, 18)),
                            P("light", ("e", -5, -90, 3.5, 6, -20))), "ballon", "balloon"),
    Acc("flower", "hand", (P("s:green", ("p", "M 0 0 L 0 -24"), w=2.6), P("pink", ("c", -5, -28, 5), ("c", 5, -28, 5),
                                                                          ("c", 0, -34, 5), ("c", 0, -23, 5)),
                           P("yellow", ("c", 0, -28, 3.5))), "fleur", "flower", feminine=True),
)}  # fmt: skip


# ---------------------------------------------------------------- the new families

def register(add) -> None:  # noqa: PLR0915 - one entry per primitive, read as a catalogue
    """Adds the primitives of this module through draw_lib's ``add`` (same signature)."""
    # ---- poses of the animals asked most (the default pose is the kind itself, drawn in draw_lib)
    for kind, color, size in (("cat", "orange", 18), ("dog", "brown", 18), ("fox", "orange", 18),
                              ("bear", "brown", 22)):  # fmt: skip
        for pose in ("stand", "walk", "jump"):
            if kind == "bear" and pose == "jump":
                continue
            parts, anchors = side(kind, pose)
            add(f"{kind}@{pose}", "base", color, parts, size=size, width=1.5, tags=("animal",), anchors=anchors)
        parts, anchors = curl(kind)
        add(f"{kind}@sleep", "base", color, parts, size=size, width=1.6, tags=("animal",), anchors=anchors)
    parts, anchors = side("rabbit", "jump")
    add("rabbit@jump", "base", "grey", parts, size=14, width=1.6, tags=("animal",), anchors=anchors)
    parts, anchors = curl("rabbit")
    add("rabbit@sleep", "base", "grey", parts, size=14, width=1.6, tags=("animal",), anchors=anchors)
    for kind, color, size, fr, en, fem in (("lion", "yellow", 24, "lion", "lion", False),
                                           ("pig", "pink", 18, "cochon", "pig", False),
                                           ("mouse", "grey", 10, "souris", "mouse", True)):  # fmt: skip
        parts, anchors = side(kind, "stand")
        add(kind, "base", color, parts, size=size, width=1.5, fr=fr, en=en, fr_plural=fr if kind == "mouse" else "",
            feminine=fem, tags=("animal",), anchors=anchors)  # fmt: skip
        parts, anchors = side(kind, "walk")
        add(f"{kind}@walk", "base", color, parts, size=size, width=1.5, tags=("animal",), anchors=anchors)
        parts, anchors = curl(kind)
        add(f"{kind}@sleep", "base", color, parts, size=size, width=1.6, tags=("animal",), anchors=anchors)
    # the sheep (standing in draw_lib): asleep in the grass, and jumping over a fence
    wool_low = [("c", -22, -18, 13), ("c", -6, -26, 15), ("c", 12, -24, 14), ("c", -30, -10, 10), ("c", 0, -12, 16),
                ("c", 20, -12, 11)]  # fmt: skip
    add("sheep@sleep", "base", "white", [P("main", *wool_low), P("light", ("c", -6, -30, 6)),
                                         P("grey", ("e", 32, -14, 11, 10, 10)), P("grey", ("e", 24, -22, 7, 3.5, -25)),
                                         _EYE(36, -16, 2),
                                         P("s:ink", ("p", "M 46 -44 L 53 -44 L 46 -37 L 53 -37"), w=1.8)],
        size=22, width=1.6, tags=("animal",), anchors={"head": (32, -25, 20)})  # fmt: skip
    add("sheep@jump", "base", "white", [P("shade", ("e", 0, -1, 30, 3)),
                                        P("s:ink", ("p", "M -22 -34 L -36 -22"), ("p", "M -10 -34 L -24 -20"),
                                          ("p", "M 12 -34 L 28 -24"), ("p", "M 22 -34 L 38 -26"), w=6),
                                        P("main", ("c", -24, -56, 14), ("c", -8, -64, 15), ("c", 10, -64, 15),
                                          ("c", 24, -56, 14), ("c", -14, -44, 14), ("c", 12, -44, 14), ("c", 0, -54, 18)),
                                        P("grey", ("e", 36, -60, 11, 14, 15)), P("grey", ("e", 28, -70, 7, 3.5, -25)),
                                        _EYE(40, -63, 1.8), _SHINE(40.6, -63.6, 0.6), P("light", ("c", -6, -66, 6))],
        size=22, width=1.5, tags=("animal",), anchors={"head": (36, -74, 22)})  # fmt: skip
    # ---- more animals
    add("elephant", "base", "grey", [P("s:main", ("p", "M -40 -56 Q -50 -44 -47 -30"), w=2.5),
                                     P("main", ("r", -30, -42, 12, 42, 4), ("r", 12, -42, 12, 42, 4)),
                                     P("shade", ("r", -30, -42, 12, 42, 4), ("r", 12, -42, 12, 42, 4)),
                                     P("main", ("e", -4, -52, 38, 26), ("c", 30, -66, 20)),
                                     P("s:main", ("p", "M 46 -58 Q 58 -40 53 -18 Q 52 -11 58 -12"), w=10),
                                     P("main", ("r", -22, -42, 13, 42, 4), ("r", 20, -42, 13, 42, 4)),
                                     P("cream", ("g", [(40, -50), (52, -42), (42, -46)])),
                                     P("main", ("e", 20, -62, 13, 18, -8)), P("shade", ("e", 22, -60, 8, 12, -8)),
                                     _EYE(37, -72, 2.6), _SHINE(37.8, -72.8)],
        size=30, width=1.5, fr="éléphant", en="elephant", tags=("animal",), anchors={"head": (30, -87, 36)})  # fmt: skip
    add("giraffe", "base", "yellow", [P("s:main", ("p", "M -26 -52 Q -34 -40 -32 -30"), w=2.5),
                                      P("main", ("r", -24, -48, 6, 48, 2), ("r", -16, -48, 6, 48, 2), ("r", 6, -48, 6, 48, 2),
                                        ("r", 14, -48, 6, 48, 2)),
                                      P("main", ("e", -6, -54, 26, 14), ("g", [(6, -58), (18, -62), (31, -92), (23, -95)]),
                                        ("e", 33, -95, 12, 6.5, 18)),
                                      P("s:brown", ("p", "M 9 -60 L 23 -94"), w=2.6),
                                      P("brown", ("c", -16, -56, 4.5), ("c", -2, -60, 4), ("c", 8, -50, 3.5), ("c", 15, -70, 3),
                                        ("c", 22, -82, 2.6), ("c", -6, -48, 3), o=False),
                                      P("s:brown", ("p", "M 28 -99 L 27 -106 M 33 -100 L 34 -107"), w=2.4),
                                      P("brown", ("c", 27, -107, 2), ("c", 34, -108, 2), o=False),
                                      _EYE(34, -98, 2), P("ink", ("c", 43, -93, 1), o=False)],
        size=34, width=0.9, fr="girafe", en="giraffe", feminine=True, tags=("animal",),
        anchors={"head": (32, -103, 18)})  # fmt: skip
    add("penguin", "base", "black", [P("orange", ("e", -9, -3, 9, 4), ("e", 9, -3, 9, 4)),
                                     P("main", ("e", -21, -38, 7, 20, 18), ("e", 21, -38, 7, 20, -18)),
                                     P("main", ("e", 0, -44, 21, 40)), P("white", ("e", 0, -36, 15, 30), o=False),
                                     P("white", ("c", -7, -66, 5), ("c", 7, -66, 5), o=False),
                                     _EYE(-6, -66, 2.4), _EYE(6, -66, 2.4),
                                     P("orange", ("g", [(-5, -59), (5, -59), (0, -52)])),
                                     P("pink", ("c", -12, -57, 2.4), ("c", 12, -57, 2.4), o=False)],
        size=18, width=0.6, fr="pingouin", en="penguin", tags=("animal",),
        anchors={"head": (0, -85, 34), "eyes": (0, -66, 14), "neck": (0, -50, 30)})  # fmt: skip
    add("turtle", "base", "green", [P("leaf", ("e", -24, -5, 8, 6), ("e", 22, -5, 8, 6), ("c", 42, -20, 10),
                                      ("g", [(-34, -12), (-46, -9), (-34, -6)])),
                                    P("main", ("p", "M -34 -12 Q -30 -50 0 -50 Q 30 -50 34 -12 Z")),
                                    P("shade", ("g", [(-8, -44), (8, -44), (14, -30), (0, -20), (-14, -30)]),
                                      ("g", [(-30, -16), (-22, -34), (-16, -18)]), ("g", [(30, -16), (22, -34), (16, -18)])),
                                    P("brown", ("r", -37, -15, 74, 6, 3)),
                                    _EYE(46, -23, 2), P("s:ink", ("p", "M 45 -15 Q 48 -14 50 -17"), w=1.2)],
        size=12, width=1.9, fr="tortue", en="turtle", feminine=True, tags=("animal",),
        anchors={"head": (0, -51, 40)})  # fmt: skip
    add("frog", "base", "green", [P("main", ("e", -26, -5, 12, 6), ("e", 26, -5, 12, 6)),
                                  P("main", ("e", 0, -24, 27, 21), ("c", -13, -44, 9.5), ("c", 13, -44, 9.5)),
                                  P("light", ("e", 0, -16, 16, 10)),
                                  P("white", ("c", -13, -45, 6.5), ("c", 13, -45, 6.5), o=False),
                                  _EYE(-13, -45, 3), _EYE(13, -45, 3), _SHINE(-12, -46), _SHINE(14, -46),
                                  P("s:ink", ("p", "M -14 -30 Q 0 -20 14 -30"), w=1.8),
                                  P("pink", ("c", -19, -32, 3), ("c", 19, -32, 3), o=False)],
        size=10, width=1.4, fr="grenouille", en="frog", feminine=True, tags=("animal",),
        anchors={"head": (0, -54, 40), "eyes": (0, -45, 26)})  # fmt: skip
    add("chicken", "base", "white", [P("s:orange", ("p", "M -4 -16 L -6 0 M 6 -16 L 8 0"), w=2.6),
                                     P("main", ("g", [(-22, -30), (-40, -56), (-30, -26)]), ("e", -4, -32, 25, 19),
                                       ("c", 18, -50, 11)),
                                     P("red", ("c", 13, -62, 4), ("c", 18, -64, 4), ("c", 23, -61, 4)),
                                     P("orange", ("g", [(28, -52), (37, -48), (28, -45)])),
                                     P("red", ("e", 27, -42, 2.6, 4.5)),
                                     P("shade", ("e", -6, -32, 13, 8, -10)),
                                     _EYE(21, -53, 2), _SHINE(21.6, -53.6, 0.6)],
        size=12, width=1.4, fr="poule", en="chicken", feminine=True, tags=("animal",),
        anchors={"head": (18, -62, 22)})  # fmt: skip
    add("whale", "center", "blue", [P("main", ("g", [(-42, 4), (-66, -16), (-58, 4), (-66, 22)])),
                                    P("main", ("p", "M -48 4 Q -44 -30 2 -30 Q 46 -30 50 4 Q 46 24 2 24 Q -30 24 -48 4 Z")),
                                    P("light", ("p", "M -30 12 Q 2 26 44 8 Q 40 20 2 22 Q -20 22 -30 12 Z")),
                                    P("shade", ("e", 0, 6, 10, 5, -20)),
                                    P("s:sky", ("p", "M 22 -32 Q 16 -46 8 -50 M 22 -32 Q 28 -46 36 -50 M 22 -32 L 22 -48"),
                                      w=3.2),
                                    _EYE(32, -4, 2.6), P("s:ink", ("p", "M 38 8 Q 44 10 48 6"), w=1.4)],
        zone="water", size=20, width=2.1, fr="baleine", en="whale", feminine=True, tags=("animal",))  # fmt: skip
    add("octopus", "center", "purple", [P("s:main", *[("p", f"M {x} 6 Q {x + d * 10} 24 {x + d * 2} 38")
                                                      for x, d in ((-20, -1), (-10, 1), (0, -1), (10, 1), (20, -1),
                                                                   (-26, 1), (26, -1))], w=7),
                                        P("main", ("e", 0, -16, 26, 26)), P("light", ("e", -8, -28, 7, 9, -20)),
                                        P("white", ("c", -9, -12, 6), ("c", 9, -12, 6), o=False),
                                        _EYE(-8, -12, 3), _EYE(10, -12, 3),
                                        P("s:ink", ("p", "M -6 0 Q 0 5 6 0"), w=1.6)],
        zone="water", size=16, width=1.2, fr="pieuvre", en="octopus", feminine=True, tags=("animal",),
        anchors={"head": (0, -43, 40), "eyes": (0, -12, 18)})  # fmt: skip
    add("crab", "base", "red", [P("s:main", ("p", "M -20 -12 L -34 -4 M -22 -16 L -38 -12 M -18 -8 L -30 0 M 20 -12 L 34 -4 "
                                                   "M 22 -16 L 38 -12 M 18 -8 L 30 0"), w=3.4),
                                P("s:main", ("p", "M -18 -24 Q -30 -34 -32 -44 M 18 -24 Q 30 -34 32 -44"), w=4),
                                P("main", ("p", "M -40 -40 Q -46 -52 -36 -56 L -32 -48 L -26 -54 Q -22 -44 -40 -40 Z"),
                                  ("p", "M 40 -40 Q 46 -52 36 -56 L 32 -48 L 26 -54 Q 22 -44 40 -40 Z")),
                                P("s:main", ("p", "M -8 -28 L -9 -40 M 8 -28 L 9 -40"), w=2.4),
                                P("main", ("e", 0, -18, 26, 14)),
                                P("white", ("c", -9, -41, 4.5), ("c", 9, -41, 4.5)), _EYE(-9, -41, 2.2), _EYE(9, -41, 2.2),
                                P("s:ink", ("p", "M -6 -14 Q 0 -9 6 -14"), w=1.6)],
        zone="any", size=10, width=2.0, fr="crabe", en="crab", tags=("animal",))  # fmt: skip
    add("snail", "base", "orange", [P("cream", ("p", "M -32 0 L 26 0 Q 38 0 38 -10 L 38 -26 Q 38 -32 33 -32 Q 28 -32 28 -26 "
                                                     "L 28 -12 Q 26 -6 -32 -4 Z")),
                                    P("s:ink", ("p", "M 31 -30 L 27 -44 M 36 -30 L 40 -44"), w=1.6),
                                    P("ink", ("c", 27, -45, 2.2), ("c", 40, -45, 2.2), o=False),
                                    P("main", ("c", -4, -26, 21)),
                                    P("s:ink", ("p", "M -4 -26 m 0 -4 a 4 4 0 1 1 -4 4 a 8 8 0 1 1 8 8 a 13 13 0 1 1 -13 -13"),
                                      w=1.8),
                                    P("s:ink", ("p", "M 30 -20 Q 33 -18 36 -20"), w=1.2)],
        size=9, width=1.6, fr="escargot", en="snail", tags=("animal",))  # fmt: skip
    add("dinosaur", "base", "green", [P("main", ("p", "M -30 -40 Q -60 -34 -70 -12 Q -56 -24 -28 -28 Z")),
                                      P("main", ("r", -26, -36, 9, 36, 3), ("r", 8, -36, 9, 36, 3)),
                                      P("shade", ("r", -26, -36, 9, 36, 3), ("r", 8, -36, 9, 36, 3)),
                                      P("yellow", *[("g", [(x - 5, y + 2), (x, y - 8), (x + 5, y + 2)])
                                                    for x, y in ((-30, -50), (-18, -56), (-6, -58), (6, -56))]),
                                      P("main", ("e", -6, -38, 30, 19), ("g", [(8, -48), (22, -44), (36, -84), (26, -88)]),
                                        ("e", 34, -88, 11, 8)),
                                      P("light", ("e", -6, -30, 18, 7)),
                                      P("main", ("r", -18, -36, 9, 36, 3), ("r", 16, -36, 9, 36, 3)),
                                      _EYE(37, -91, 2.2), _SHINE(37.6, -91.6, 0.7),
                                      P("s:ink", ("p", "M 38 -83 Q 41 -81 44 -84"), w=1.2)],
        size=30, width=1.4, fr="dinosaure", en="dinosaur", tags=("animal",),
        anchors={"head": (34, -96, 20)})  # fmt: skip
    add("panda", "base", "white", [P("black", ("c", -14, -82, 7), ("c", 14, -82, 7)),
                                   P("main", ("e", 0, -30, 24, 30), ("c", 0, -68, 18)),
                                   P("black", ("e", -20, -36, 7, 13, 25), ("e", 20, -36, 7, 13, -25), ("e", -11, -3, 9, 5),
                                     ("e", 11, -3, 9, 5)),
                                   P("black", ("e", -7, -70, 5, 6.5, 30), ("e", 7, -70, 5, 6.5, -30), o=False),
                                   P("white", ("c", -6, -71, 1.8), ("c", 6, -71, 1.8), o=False),
                                   P("ink", ("e", 0, -62, 3.4, 2.6), o=False),
                                   P("s:ink", ("p", "M -3 -57 Q 0 -55 3 -57"), w=1.2)],
        size=22, width=0.9, fr="panda", en="panda", tags=("animal",),
        anchors={"head": (0, -87, 36), "neck": (0, -51, 30), "eyes": (0, -70, 14), "hand": (20, -26, 30)})  # fmt: skip
    add("squirrel", "base", "orange", [P("main", ("p", "M -10 -8 Q -44 -10 -40 -48 Q -38 -74 -14 -70 Q -28 -58 -24 -42 "
                                                       "Q -20 -24 -8 -20 Z")),
                                       P("shade", ("p", "M -26 -58 Q -34 -40 -24 -22 Q -36 -34 -34 -52 Z")),
                                       P("main", ("e", 2, -24, 15, 22), ("c", 10, -50, 12),
                                         ("g", [(2, -58), (4, -72), (12, -60)])),
                                       P("cream", ("e", 6, -22, 8, 14), o=False),
                                       P("brown", ("e", 14, -30, 5, 6)), P("wood", ("r", 11, -38, 6, 3, 1.5)),
                                       P("main", ("e", 4, -3, 9, 4)),
                                       _EYE(14, -52, 2.2), _SHINE(14.7, -52.7, 0.7), P("ink", ("c", 21, -48, 1.6), o=False)],
        size=12, width=1.0, fr="écureuil", en="squirrel", tags=("animal",),
        anchors={"head": (10, -63, 22)})  # fmt: skip
    add("hedgehog", "base", "brown", [P("main", ("g", [(-30, -4)] + [(-30 + 6 * i, -18 - (16 if i % 2 else 4) - 8 *
                                                                     (1 - abs(i - 5) / 5)) for i in range(1, 10)] +
                                               [(26, -6)])),
                                      P("cream", ("p", "M 14 -4 Q 14 -26 30 -22 L 44 -10 Q 30 -2 14 -4 Z")),
                                      P("ink", ("c", 44, -10, 2.6), o=False), _EYE(28, -16, 2),
                                      P("brown", ("e", -14, -2, 7, 3), ("e", 8, -2, 7, 3))],
        size=9, width=1.7, fr="hérisson", en="hedgehog", tags=("animal",))  # fmt: skip
    add("dolphin", "center", "blue", [P("main", ("g", [(-44, 2), (-60, -10), (-56, 2), (-62, 14)])),
                                      P("main", ("g", [(-2, -20), (-12, -36), (12, -20)])),
                                      P("main", ("p", "M -48 4 Q -30 -24 10 -22 Q 34 -20 44 -10 L 58 -8 Q 56 0 44 -1 "
                                                      "Q 20 10 -20 8 Q -36 8 -48 4 Z")),
                                      P("light", ("p", "M -20 6 Q 10 10 40 0 Q 20 12 -20 8 Z")),
                                      P("shade", ("e", 4, 4, 10, 4, 30)),
                                      _EYE(32, -12, 2.2), P("s:ink", ("p", "M 44 -4 Q 50 -2 56 -5"), w=1.2)],
        zone="water", size=12, width=2.0, fr="dauphin", en="dolphin", tags=("animal",))  # fmt: skip
    add("jellyfish", "center", "pink", [P("s:main", *[("p", f"M {x} 2 q 4 8 0 14 q -4 8 0 14 q 4 8 0 12")
                                                      for x in (-16, -6, 4, 14)], w=3),
                                        P("main", ("p", "M -26 2 Q -26 -30 0 -30 Q 26 -30 26 2 Q 20 6 13 2 Q 6 6 0 2 "
                                                        "Q -6 6 -13 2 Q -20 6 -26 2 Z")),
                                        P("light", ("e", -10, -18, 6, 8, -30)),
                                        _EYE(-7, -10, 2.2), _EYE(7, -10, 2.2),
                                        P("s:ink", ("p", "M -4 -4 Q 0 -1 4 -4"), w=1.4)],
        zone="water", size=12, width=0.9, fr="méduse", en="jellyfish", feminine=True, tags=("animal",))  # fmt: skip
    add("bat", "center", "black", [P("main", ("p", "M -6 -4 Q -30 -26 -52 -14 Q -44 -6 -42 4 Q -34 -2 -28 6 Q -20 0 -12 8 Z"),
                                      ("p", "M 6 -4 Q 30 -26 52 -14 Q 44 -6 42 4 Q 34 -2 28 6 Q 20 0 12 8 Z"),
                                      ("e", 0, 2, 11, 14), ("g", [(-9, -8), (-8, -20), (-2, -11)]),
                                      ("g", [(9, -8), (8, -20), (2, -11)])),
                                   P("white", ("c", -4, -2, 3), ("c", 4, -2, 3), o=False),
                                   P("ink", ("c", -4, -2, 1.4), ("c", 4, -2, 1.4), o=False),
                                   P("white", ("g", [(-3, 4), (-1, 4), (-2, 7)]), ("g", [(1, 4), (3, 4), (2, 7)]), o=False)],
        zone="sky", size=8, width=2.4, fr="chauve-souris", en="bat", fr_plural="chauves-souris", feminine=True,
        tags=("animal",))  # fmt: skip
    # ---- fantasy
    add("dragon", "base", "green", [P("main", ("p", "M -30 -36 Q -62 -30 -64 -8 L -76 -12 L -68 0 L -60 -4 "
                                                    "Q -54 -22 -30 -26 Z")),
                                    P("main", ("p", "M -8 -54 L -20 -104 L -2 -88 L 8 -102 L 16 -82 L 30 -92 L 20 -58 Z")),
                                    P("shade", ("p", "M -8 -54 L -20 -104 L -2 -88 L 8 -102 L 16 -82 L 30 -92 L 20 -58 Z")),
                                    P("s:ink", ("p", "M -6 -58 L -2 -88 M 4 -58 L 16 -82"), w=1.4),
                                    P("main", ("r", -24, -36, 10, 36, 4), ("r", 8, -36, 10, 36, 4)),
                                    P("shade", ("r", -24, -36, 10, 36, 4), ("r", 8, -36, 10, 36, 4)),
                                    P("orange", *[("g", [(x - 4, y + 3), (x, y - 7), (x + 4, y + 3)])
                                                  for x, y in ((-26, -52), (-14, -58), (24, -64), (28, -74))]),
                                    P("main", ("e", -4, -40, 30, 20), ("e", 22, -58, 10, 17, 30), ("e", 36, -74, 15, 11),
                                      ("e", 50, -70, 9, 7)),
                                    P("cream", ("g", [(30, -84), (24, -98), (36, -86)]), ("g", [(38, -85), (38, -99), (44, -84)])),
                                    P("cream", ("e", 0, -32, 18, 9), o=False),
                                    P("main", ("r", -16, -36, 10, 36, 4), ("r", 16, -36, 10, 36, 4)),
                                    _EYE(40, -78, 2.6), _SHINE(40.8, -78.8), P("ink", ("c", 55, -72, 1.4), o=False),
                                    P("s:ink", ("p", "M 46 -64 Q 51 -62 56 -65"), w=1.3)],
        size=32, width=1.6, fr="dragon", en="dragon", tags=("animal", "fantasy"),
        anchors={"head": (36, -86, 30)})  # fmt: skip
    add("unicorn", "base", "white", [P("s:pink", ("p", "M -30 -56 Q -44 -46 -40 -26"), w=6),
                                     P("s:purple", ("p", "M -32 -54 Q -40 -44 -36 -30"), w=3),
                                     P("main", ("r", -26, -44, 6, 44, 2), ("r", -15, -44, 6, 44, 2), ("r", 12, -44, 6, 44, 2),
                                       ("r", 22, -44, 6, 44, 2)),
                                     P("purple", ("r", -26, -5, 6, 5, 1), ("r", -15, -5, 6, 5, 1), ("r", 12, -5, 6, 5, 1),
                                       ("r", 22, -5, 6, 5, 1), o=False),
                                     P("main", ("e", -2, -54, 32, 15), ("g", [(16, -60), (26, -88), (40, -84), (30, -50)]),
                                       ("e", 40, -82, 14, 8, 28)),
                                     P("gold", ("g", [(31, -93), (37, -115), (38, -91)])),
                                     P("s:pink", ("p", "M 24 -88 Q 18 -74 16 -58"), w=6),
                                     P("s:purple", ("p", "M 28 -86 Q 22 -72 21 -60"), w=3.5),
                                     P("main", ("g", [(28, -90), (30, -98), (34, -88)])),
                                     _EYE(38, -86, 2), P("ink", ("c", 50, -76, 1.4), o=False),
                                     P("pink", ("c", 44, -78, 2.4), o=False)],
        size=26, width=1.2, fr="licorne", en="unicorn", feminine=True, tags=("animal", "fantasy"),
        anchors={"head": (36, -96, 20)})  # fmt: skip
    add("ghost", "center", "white", [P("main", ("p", "M -26 30 L -26 -6 Q -26 -36 0 -36 Q 26 -36 26 -6 L 26 30 L 17 22 "
                                                     "L 9 30 L 0 22 L -9 30 L -17 22 Z"), ("e", -28, 4, 8, 5, -30),
                                       ("e", 28, 4, 8, 5, 30)),
                                     P("ink", ("e", -9, -10, 4, 6), ("e", 9, -10, 4, 6), ("e", 0, 6, 4, 5), o=False),
                                     P("pink", ("c", -16, -1, 3), ("c", 16, -1, 3), o=False)],
        zone="any", size=18, width=0.9, fr="fantôme", en="ghost", tags=("fantasy",),
        anchors={"head": (0, -37, 44)})  # fmt: skip
    add("witch", "center", "purple", [P("s:wood", ("p", "M -44 22 L 44 -2"), w=4),
                                      P("gold", ("g", [(-42, 16), (-66, 10), (-72, 30), (-44, 28)])),
                                      P("s:ink", ("p", "M -52 14 L -54 26 M -60 13 L -63 27"), w=1.2),
                                      P("s:orange", ("p", "M -8 -36 Q -16 -24 -12 -12 M 8 -36 Q 14 -24 10 -12"), w=4),
                                      P("s:ink", ("p", "M 8 8 L 22 12 L 26 22"), w=5),
                                      P("main", ("p", "M -12 -28 L 10 -28 L 18 12 L -20 16 Z")),
                                      P("s:skin", ("p", "M 8 -22 L 22 -4"), w=4.4),
                                      P("skin", ("c", 0, -38, 10)),
                                      _EYE(-3, -38, 1.6), _EYE(4, -38, 1.6),
                                      P("s:ink", ("p", "M -2 -33 Q 1 -31 4 -33"), w=1.2),
                                      P("black", ("e", 0, -45, 18, 4)),
                                      P("black", ("p", "M -10 -46 L 4 -76 Q 8 -82 14 -76 L 8 -72 L 10 -46 Z")),
                                      P("purple", ("r", -10, -52, 20, 4), o=False)],
        zone="sky", size=26, width=1.6, fr="sorcière", en="witch", feminine=True, tags=("person", "fantasy"))  # fmt: skip
    add("wizard", "base", "blue", [P("s:wood", ("p", "M 26 -72 L 26 0"), w=3.5), P("gold", ("c", 26, -76, 5)),
                                   P("light", ("c", 24, -78, 2), o=False),
                                   P("main", ("p", "M -9 -66 L 9 -66 L 26 0 L -26 0 Z")),
                                   P("s:main", ("p", "M 8 -60 L 24 -48"), ("p", "M -8 -60 L -20 -40"), w=8),
                                   P("yellow", ("g", star_points(5, 5, 2, -10, -24)), ("g", star_points(5, 4, 1.6, 8, -12)),
                                     ("g", star_points(5, 4, 1.6, 2, -40)), o=False),
                                   P("skin", ("c", 0, -76, 11)),
                                   _EYE(-4, -78, 1.8), _EYE(4, -78, 1.8),
                                   P("white", ("p", "M -11 -74 Q -13 -50 0 -42 Q 13 -50 11 -74 Q 0 -66 -11 -74 Z")),
                                   P("main", ("e", 0, -85, 20, 4.5), ("p", "M -14 -86 L 4 -120 L 14 -86 Z")),
                                   P("yellow", ("g", star_points(5, 4, 1.6, 2, -100)), o=False)],
        size=30, width=0.8, fr="magicien", en="wizard", tags=("person", "fantasy"))  # fmt: skip
    from birds.harness import draw_lib as _L

    add("fairy", "base", "pink", [P("glass", ("e", -14, -54, 12, 19, -30), ("e", 14, -54, 12, 19, 30),
                                    ("e", -12, -36, 8, 12, 20), ("e", 12, -36, 8, 12, -20)),
                                  *_L._person(True, "wave", "long"),
                                  P("s:ink", ("p", "M 22 -82 L 25 -94"), w=1.6),
                                  P("yellow", ("g", star_points(5, 6, 2.6, 26, -97)))],
        size=18, width=0.9, fr="fée", en="fairy", feminine=True, tags=("person", "fantasy"),
        anchors=_L._person_anchors(True, "wave"))  # fmt: skip
    add("santa", "base", "red", [*_L._person(False, "stand"),
                                 P("black", ("r", -15, -48, 30, 5)), P("gold", ("r", -3, -49, 6, 7, 1)),
                                 P("white", ("p", "M -11 -79 Q -13 -60 0 -55 Q 13 -60 11 -79 Q 0 -71 -11 -79 Z")),
                                 P("red", ("p", "M -12 -88 Q -6 -110 16 -102 L 12 -88 Z")),
                                 P("white", ("r", -13, -92, 26, 6, 3)), P("white", ("c", 17, -102, 4))],
        size=26, width=0.5, fr="père Noël", en="Santa", fr_plural="pères Noël", tags=("person",),
        anchors={"hand": (20, -37, 20)})  # fmt: skip
    add("snowman", "base", "white", [P("s:wood", ("p", "M -14 -54 L -34 -66 M -26 -61 L -30 -70 M 14 -54 L 34 -66 "
                                                       "M 26 -61 L 31 -70"), w=2.6),
                                     P("main", ("c", 0, -22, 22), ("c", 0, -54, 16), ("c", 0, -80, 12)),
                                     P("light", ("c", -8, -30, 6)),
                                     _EYE(-4, -83, 1.8), _EYE(4, -83, 1.8),
                                     P("orange", ("g", [(0, -80), (15, -77), (0, -76)])),
                                     P("ink", ("c", 0, -58, 2), ("c", 0, -48, 2), ("c", 0, -30, 2.2), o=False),
                                     P("s:ink", ("p", "M -4 -74 Q 0 -72 4 -74"), w=1.2),
                                     P("red", ("r", 4, -68, 8, 18, 3)), P("red", ("r", -13, -70, 26, 7, 3.5)),
                                     P("black", ("r", -15, -91, 30, 4, 1.5)), P("black", ("r", -10, -108, 20, 18, 2)),
                                     P("red", ("r", -10, -95, 20, 3), o=False)],
        size=24, width=0.8, fr="bonhomme de neige", en="snowman", fr_plural="bonshommes de neige",
        anchors={"eyes": (0, -83, 8), "hand": (32, -68, 22)})  # fmt: skip
    pumpkin_body = [P("main", ("e", -15, -22, 14, 21), ("e", 15, -22, 14, 21), ("e", 0, -23, 15, 23)),
                    P("shade", ("e", -15, -22, 6, 19), ("e", 15, -22, 6, 19)),
                    P("leaf", ("p", "M -3 -44 Q -4 -52 2 -56 L 5 -53 Q 1 -50 3 -44 Z"))]  # fmt: skip
    add("pumpkin", "base", "orange", [*pumpkin_body, P("light", ("e", -2, -32, 6, 8))],
        size=12, width=1.4, fr="citrouille", en="pumpkin", feminine=True)
    add("pumpkin@carved", "base", "orange", [*pumpkin_body,
                                             P("glow", ("g", [(-14, -30), (-6, -30), (-10, -38)]),
                                               ("g", [(6, -30), (14, -30), (10, -38)]),
                                               ("p", "M -16 -18 L -10 -14 L -6 -18 L 0 -14 L 6 -18 L 10 -14 L 16 -18 "
                                                     "Q 12 -6 0 -6 Q -12 -6 -16 -18 Z"))],
        size=12, width=1.4)  # fmt: skip
    robot_legs = [P("grey", ("r", -14, -22, 9, 22, 2), ("r", 5, -22, 9, 22, 2)),
                  P("ink", ("r", -17, -5, 15, 5, 2), ("r", 2, -5, 15, 5, 2))]  # fmt: skip
    add("robot", "base", "teal", [*robot_legs,
                                  P("s:grey", ("p", "M -20 -50 L -32 -32 L -30 -24"), ("p", "M 20 -50 L 32 -32 L 30 -24"),
                                    w=5),
                                  P("ink", ("c", -30, -22, 3.5), ("c", 30, -22, 3.5)),
                                  P("main", ("r", -20, -58, 40, 38, 5)),
                                  P("sky", ("r", -12, -52, 24, 12, 2)),
                                  P("red", ("c", -8, -32, 3)), P("yellow", ("c", 2, -32, 3)), P("green", ("c", 11, -32, 3)),
                                  P("grey", ("r", -5, -64, 10, 7)),
                                  P("s:ink", ("p", "M 0 -88 L 0 -98"), w=2), P("red", ("c", 0, -100, 4)),
                                  P("main", ("r", -17, -88, 34, 25, 6)),
                                  P("white", ("c", -7, -78, 5.5), ("c", 7, -78, 5.5)), _EYE(-7, -78, 2.6), _EYE(7, -78, 2.6),
                                  P("s:ink", ("p", "M -7 -69 L 7 -69 M -4 -71 L -4 -67 M 0 -71 L 0 -67 M 4 -71 L 4 -67"),
                                    w=1.4),
                                  P("shade", ("r", 10, -88, 7, 25, 3))],
        size=24, width=0.9, fr="robot", en="robot", tags=("fantasy",),
        anchors={"head": (0, -89, 34), "eyes": (0, -78, 14), "neck": (0, -60, 30), "hand": (30, -22, 24)})  # fmt: skip
    add("robot@round", "base", "teal", [*robot_legs,
                                        P("s:grey", ("p", "M -22 -42 Q -36 -36 -34 -24"), ("p", "M 22 -42 Q 36 -50 34 -64"),
                                          w=5),
                                        P("ink", ("c", -34, -22, 3.5), ("c", 34, -66, 3.5)),
                                        P("main", ("e", 0, -40, 24, 22)), P("light", ("e", -8, -48, 7, 5)),
                                        P("main", ("p", "M -18 -62 Q -18 -92 0 -92 Q 18 -92 18 -62 Z")),
                                        P("white", ("c", 0, -74, 9)), _EYE(0, -74, 4.5), _SHINE(1.6, -75.6, 1.4),
                                        P("s:ink", ("p", "M -10 -92 L -14 -100 M 10 -92 L 14 -100"), w=2),
                                        P("yellow", ("c", -14, -101, 3), ("c", 14, -101, 3)),
                                        P("yellow", ("c", -6, -38, 3)), P("red", ("c", 6, -38, 3))],
        size=24, width=0.9, anchors={"head": (0, -93, 36), "eyes": (0, -74, 10)})  # fmt: skip
    add("monster", "base", "purple", [P("main", ("e", -10, -4, 10, 5), ("e", 10, -4, 10, 5)),
                                      P("cream", ("g", [(-18, -58), (-26, -78), (-10, -62)]),
                                        ("g", [(18, -58), (26, -78), (10, -62)])),
                                      P("main", ("e", -30, -32, 8, 13, -30), ("e", 30, -32, 8, 13, 30)),
                                      P("main", ("g", star_points(14, 34, 28, 0, -34, -90))),
                                      P("light", ("e", 0, -22, 16, 9)),
                                      P("white", ("c", 0, -42, 12)), _EYE(0, -42, 5.5), _SHINE(2, -44, 1.6),
                                      P("ink", ("p", "M -14 -20 Q 0 -6 14 -20 Z")),
                                      P("white", ("g", [(-9, -19), (-4, -19), (-6.5, -14)]),
                                        ("g", [(4, -19), (9, -19), (6.5, -14)]), o=False)],
        size=20, width=1.1, fr="monstre", en="monster", tags=("fantasy",),
        anchors={"head": (0, -70, 40), "eyes": (0, -42, 14), "hand": (32, -22, 26)})  # fmt: skip
    add("monster@two", "base", "green", [P("main", ("e", -10, -4, 10, 5), ("e", 10, -4, 10, 5)),
                                         P("main", ("e", -26, -40, 7, 14, 30), ("e", 26, -40, 7, 14, -30)),
                                         P("main", ("e", 0, -40, 24, 36), ("g", [(-14, -70), (-10, -86), (-4, -74)]),
                                           ("g", [(14, -70), (10, -86), (4, -74)])),
                                         P("shade", ("c", -10, -24, 4), ("c", 12, -14, 3), ("c", 14, -32, 3.5)),
                                         P("white", ("c", -8, -56, 7), ("c", 9, -58, 8)),
                                         _EYE(-7, -56, 3.4), _EYE(10, -58, 3.8), _SHINE(-6, -57), _SHINE(11, -59),
                                         P("ink", ("p", "M -13 -42 Q 0 -30 13 -42 Q 0 -38 -13 -42 Z")),
                                         P("white", ("r", -5, -41, 4, 4), ("r", 1, -41, 4, 4), o=False)],
        size=20, width=0.9, anchors={"head": (0, -77, 36), "eyes": (0, -57, 17)})  # fmt: skip
    add("alien", "base", "green", [P("s:main", ("p", "M -8 -66 L -16 -82 M 8 -66 L 16 -82"), w=2.4),
                                   P("yellow", ("c", -16, -84, 3.5), ("c", 16, -84, 3.5)),
                                   P("s:main", ("p", "M -6 -6 L -8 0 M 6 -6 L 8 0"), w=4),
                                   P("s:main", ("p", "M -10 -30 L -20 -18 M 10 -30 L 20 -18"), w=4),
                                   P("main", ("e", 0, -20, 12, 16), ("e", 0, -52, 18, 16)),
                                   P("ink", ("e", -7, -52, 5, 7.5, 25), ("e", 7, -52, 5, 7.5, -25), o=False),
                                   P("white", ("c", -6, -55, 1.6), ("c", 8, -55, 1.6), o=False),
                                   P("s:ink", ("p", "M -4 -42 Q 0 -40 4 -42"), w=1.2)],
        size=16, width=0.8, fr="extraterrestre", en="alien", tags=("fantasy",),
        anchors={"head": (0, -69, 34), "eyes": (0, -52, 14)})  # fmt: skip
    add("ufo", "center", "grey", [P("glass", ("e", 0, -10, 20, 18)), P("light", ("e", -7, -16, 5, 6, -20)),
                                  P("main", ("e", 0, 4, 48, 13)), P("shade", ("e", 0, 10, 40, 5)),
                                  P("yellow", ("c", -30, 4, 3.4), ("c", -15, 7, 3.4), ("c", 0, 8, 3.4), ("c", 15, 7, 3.4),
                                    ("c", 30, 4, 3.4))],
        zone="sky", size=14, width=2.4, fr="soucoupe volante", en="UFO", feminine=True)  # fmt: skip
    # ---- indoors (the room backdrop puts the furniture on its floor and the frames on its wall)
    add("sofa", "base", "blue", [P("wood", ("r", -46, -6, 6, 6), ("r", 40, -6, 6, 6)),
                                 P("main", ("r", -50, -58, 100, 36, 9)),
                                 P("main", ("r", -42, -32, 41, 16, 4), ("r", 1, -32, 41, 16, 4)),
                                 P("main", ("r", -56, -44, 15, 40, 7), ("r", 41, -44, 15, 40, 7)),
                                 P("shade", ("r", -50, -18, 100, 8)), P("light", ("r", -44, -52, 88, 6, 3)),
                                 P("yellow", ("r", -38, -50, 18, 16, 5)), P("shade", ("r", -38, -38, 18, 4))],
        size=22, width=2.3, fr="canapé", en="sofa", tags=("furniture",), anchors={"seat": (6, -32, 70)})  # fmt: skip
    add("armchair", "base", "red", [P("wood", ("r", -30, -6, 5, 6), ("r", 25, -6, 5, 6)),
                                    P("main", ("r", -30, -64, 60, 40, 10)), P("main", ("r", -24, -32, 48, 16, 4)),
                                    P("main", ("r", -38, -44, 14, 40, 7), ("r", 24, -44, 14, 40, 7)),
                                    P("shade", ("r", -30, -18, 60, 8))],
        size=20, width=1.4, fr="fauteuil", en="armchair", tags=("furniture",), anchors={"seat": (0, -32, 44)})  # fmt: skip
    add("bed", "base", "blue", [P("wood", ("r", -54, -72, 14, 72, 4), ("r", 44, -42, 10, 42, 3)),
                                P("white", ("r", -42, -38, 90, 16, 4)),
                                P("white", ("e", -30, -42, 11, 6)),
                                P("main", ("p", "M -18 -42 L 46 -42 Q 50 -42 50 -36 L 50 -14 L -18 -14 Z")),
                                P("light", ("r", -10, -36, 6, 22), ("r", 6, -36, 6, 22), ("r", 22, -36, 6, 22),
                                  ("r", 38, -36, 6, 22)),
                                P("shade", ("r", -42, -18, 90, 4)),
                                P("wood", ("r", -40, -14, 88, 6))],
        size=22, width=2.4, fr="lit", en="bed", tags=("furniture",), anchors={"seat": (-26, -44, 40)})  # fmt: skip
    add("chair", "base", "brown", [P("main", ("r", -16, -86, 6, 86, 2), ("r", 10, -86, 6, 86, 2)),
                                   P("main", ("r", -16, -86, 32, 8, 2), ("r", -16, -72, 32, 6, 2)),
                                   P("main", ("r", -20, -46, 40, 8, 2)),
                                   P("main", ("r", -18, -40, 5, 40, 1)), P("shade", ("r", -20, -40, 40, 3))],
        size=18, width=0.6, fr="chaise", en="chair", feminine=True, tags=("furniture",),
        anchors={"seat": (0, -46, 34)})  # fmt: skip
    add("lamp", "base", "yellow", [P("ink", ("e", 0, -3, 14, 3.5)), P("s:ink", ("p", "M 0 -3 L 0 -78"), w=3),
                                   P("glow", ("e", 0, -78, 16, 4), o=False),
                                   P("main", ("p", "M -17 -78 L 17 -78 L 10 -102 L -10 -102 Z")),
                                   P("shade", ("p", "M 4 -78 L 17 -78 L 10 -102 L 4 -102 Z"))],
        size=24, width=0.4, fr="lampe", en="lamp", feminine=True, tags=("furniture",))  # fmt: skip
    add("window", "center", "pink", [P("white", ("r", -38, -30, 76, 60, 3)),
                                     P("pane", ("r", -33, -25, 31, 23), ("r", 2, -25, 31, 23), ("r", -33, 2, 31, 23),
                                       ("r", 2, 2, 31, 23)),
                                     P("light", ("g", [(-30, -22), (-20, -22), (-30, -10)]), o=False),
                                     P("s:wood", ("p", "M -52 -38 L 52 -38"), w=3),
                                     P("main", ("p", "M -50 -38 L -32 -38 Q -40 0 -30 38 L -50 38 Z"),
                                       ("p", "M 50 -38 L 32 -38 Q 40 0 30 38 L 50 38 Z")),
                                     P("shade", ("p", "M -42 -38 L -36 -38 Q -42 0 -36 38 L -42 38 Z"),
                                       ("p", "M 42 -38 L 36 -38 Q 42 0 36 38 L 42 38 Z"))],
        zone="wall", size=24, width=1.4, fr="fenêtre", en="window", feminine=True, tags=("furniture",))  # fmt: skip
    add("frame", "center", "yellow", [P("main", ("r", -36, -28, 72, 56, 2)), P("sky", ("r", -29, -21, 58, 42)),
                                      P("green", ("p", "M -29 21 L -29 4 Q -10 -10 6 2 Q 18 -6 29 2 L 29 21 Z"), o=False),
                                      P("yellow", ("c", 14, -10, 5), o=False)],
        zone="wall", size=14, width=1.3, fr="tableau", en="picture frame", tags=("furniture",))  # fmt: skip
    add("clock", "center", "red", [P("main", ("c", 0, 0, 44)), P("white", ("c", 0, 0, 36)),
                                   P("s:ink", ("p", "M 0 -26 L 0 -30 M 26 0 L 30 0 M 0 26 L 0 30 M -26 0 L -30 0"), w=3),
                                   P("s:ink", ("p", "M 0 0 L 0 -22 M 0 0 L 14 6"), w=4), P("ink", ("c", 0, 0, 3.5))],
        zone="wall", size=10, width=1.0, fr="horloge", en="clock", feminine=True, tags=("furniture",))  # fmt: skip
    add("rug", "base", "red", [P("main", ("e", 0, -6, 50, 7)), P("s:yellow", ("p", "M -40 -6 A 40 4.5 0 1 0 40 -6 A 40 4.5 "
                                                                              "0 1 0 -40 -6"), w=1.6)],
        size=6, width=7.0, fr="tapis", en="rug", fr_plural="tapis", tags=("furniture",))  # fmt: skip
    add("bookshelf", "base", "brown", [P("main", ("r", -30, -100, 60, 100, 3)),
                                       P("cream", ("r", -24, -94, 48, 26), ("r", -24, -62, 48, 26), ("r", -24, -30, 48, 26),
                                         o=False),
                                       P("red", ("r", -22, -88, 7, 20)), P("blue", ("r", -14, -90, 6, 22)),
                                       P("green", ("r", -7, -86, 8, 18)), P("yellow", ("r", 3, -89, 6, 21)),
                                       P("teal", ("r", -22, -56, 8, 20)), P("orange", ("r", -13, -58, 6, 22)),
                                       P("purple", ("g", [(4, -36), (12, -36), (24, -54), (18, -57)])),
                                       P("blue", ("r", 6, -24, 16, 20, 2)), P("pink", ("r", -22, -22, 6, 18)),
                                       P("green", ("r", -15, -24, 7, 20))],
        size=30, width=0.6, fr="bibliothèque", en="bookshelf", feminine=True, tags=("furniture",))  # fmt: skip
    add("plant", "base", "orange", [P("green", ("e", -12, -42, 7, 18, -30), ("e", 12, -42, 7, 18, 30), ("e", 0, -50, 7, 20),
                                      ("e", -18, -30, 6, 14, -60), ("e", 18, -30, 6, 14, 60)),
                                    P("shade", ("e", 3, -48, 3, 14)),
                                    P("main", ("p", "M -15 0 L -19 -24 L 19 -24 L 15 0 Z")),
                                    P("main", ("r", -21, -28, 42, 7, 2)), P("shade", ("r", -19, -21, 38, 3))],
        size=14, width=0.8, fr="plante", en="potted plant", feminine=True, tags=("furniture",))  # fmt: skip
    add("fireplace", "base", "grey", [P("stone", ("r", -44, -70, 88, 70, 3)),
                                      P("ink", ("p", "M -26 0 L -26 -36 Q 0 -54 26 -36 L 26 0 Z")),
                                      P("wood", ("r", -18, -8, 36, 6, 3)),
                                      P("orange", ("p", "M -16 -8 Q -18 -26 -8 -34 Q -6 -24 0 -40 Q 8 -28 10 -34 "
                                                        "Q 20 -22 16 -8 Z")),
                                      P("yellow", ("p", "M -8 -8 Q -8 -20 -2 -26 Q 2 -18 6 -22 Q 10 -14 8 -8 Z"), o=False),
                                      P("wood", ("r", -52, -78, 104, 9, 2))],
        size=24, width=1.5, fr="cheminée", en="fireplace", feminine=True, tags=("furniture",))  # fmt: skip
    add("door", "base", "brown", [P("main", ("r", -20, -90, 40, 90, 3)),
                                  P("shade", ("r", -14, -82, 28, 32, 2), ("r", -14, -42, 28, 34, 2)),
                                  P("gold", ("c", 12, -44, 3))],
        size=30, width=0.45, fr="porte d'entrée", en="door", fr_plural="portes d'entrée", feminine=True, tags=("furniture",))  # fmt: skip
    # ---- city
    rows = [("r", x, y, 9, 10, 1) for y in (-88, -70, -52) for x in (-22, -5, 12)]
    add("building", "base", "orange", [P("main", ("r", -30, -100, 60, 100, 2)), P("shade", ("r", -30, -100, 60, 6)),
                                       P("pane", *rows, ("r", -22, -34, 9, 10, 1), ("r", 12, -34, 9, 10, 1)),
                                       P("wood", ("r", -6, -22, 12, 22, 2)), P("shade", ("r", 18, -94, 12, 94))],
        size=36, width=0.6, fr="immeuble", en="building", tags=("building",))  # fmt: skip
    add("building@tall", "base", "grey", [P("s:ink", ("p", "M 0 -100 L 0 -112"), w=2),
                                          P("main", ("r", -20, -100, 40, 100, 2)),
                                          P("pane", *[("r", x, y, 6, 8) for y in range(-92, -14, 12) for x in (-14, -3, 8)]),
                                          P("ink", ("r", -6, -12, 12, 12)), P("shade", ("r", 10, -100, 10, 100))],
        size=44, width=0.4)  # fmt: skip
    add("building@shop", "base", "yellow", [P("main", ("r", -36, -64, 72, 64, 2)),
                                            P("red", *[("g", [(x, -48), (x + 9, -48), (x + 9, -40), (x + 4.5, -36),
                                                              (x, -40)]) for x in range(-36, 36, 18)]),
                                            P("white", *[("g", [(x, -48), (x + 9, -48), (x + 9, -40), (x + 4.5, -36),
                                                                (x, -40)]) for x in range(-27, 36, 18)]),
                                            P("pane", ("r", -30, -30, 34, 24, 2)), P("wood", ("r", 10, -32, 16, 32, 2)),
                                            P("pane", ("r", -26, -60, 16, 8, 1), ("r", 10, -60, 16, 8, 1))],
        size=26, width=1.1)  # fmt: skip
    add("street_lamp", "base", "black", [P("s:main", ("p", "M 0 0 L 0 -86 Q 0 -96 12 -96"), w=4),
                                         P("main", ("g", [(6, -98), (20, -98), (24, -90), (2, -90)])),
                                         P("glow", ("e", 13, -88, 8, 3.5), o=False),
                                         P("main", ("r", -6, -6, 12, 6, 2))],
        size=30, width=0.4, fr="lampadaire", en="street lamp")  # fmt: skip
    add("bench", "base", "brown", [P("s:ink", ("p", "M -34 0 L -34 -24 M 34 0 L 34 -24 M -30 -24 L -30 -44 M 30 -24 L 30 -44"),
                                     w=4),
                                   P("main", ("r", -42, -28, 84, 7, 2), ("r", -40, -46, 80, 6, 2), ("r", -40, -38, 80, 6, 2))],
        size=12, width=2.0, fr="banc", en="bench", anchors={"seat": (0, -28, 60)})  # fmt: skip
    # ---- food
    add("pizza", "center", "yellow", [P("orange", ("c", 0, 0, 48)), P("main", ("c", 0, 0, 40)),
                                      P("red", ("c", -16, -14, 7), ("c", 14, -18, 7), ("c", 18, 12, 7), ("c", -10, 16, 7),
                                        ("c", 2, 0, 6)),
                                      P("green", ("e", -2, -22, 3, 5, 30), ("e", -24, 4, 3, 5, -20), ("e", 26, -2, 3, 5, 60),
                                        o=False),
                                      P("s:orange", ("p", "M -40 0 L 40 0 M 0 -40 L 0 40"), w=1.4)],
        zone="any", size=16, width=1.0, fr="pizza", en="pizza", feminine=True)  # fmt: skip
    add("ice_cream", "base", "pink", [P("wood", ("g", [(-14, -46), (14, -46), (0, 0)])),
                                      P("s:ink", ("p", "M -8 -40 L 4 -14 M 0 -44 L 9 -28 M 8 -40 L -4 -14 M 0 -44 L -9 -28"),
                                        w=1),
                                      P("brown", ("c", 0, -78, 13)),
                                      P("main", ("c", 0, -56, 16)), P("main", ("c", -12, -48, 6), ("c", 12, -48, 6)),
                                      P("light", ("c", -6, -62, 4)), P("red", ("c", 2, -93, 4.5))],
        size=14, width=0.6, fr="glace", en="ice cream", fr_plural="glaces", feminine=True)  # fmt: skip
    add("apple", "base", "red", [P("s:wood", ("p", "M 0 -38 Q 0 -46 4 -50"), w=3),
                                 P("green", ("e", 10, -46, 8, 4, -25)),
                                 P("main", ("c", -10, -22, 19), ("c", 10, -22, 19)),
                                 P("light", ("e", -12, -30, 5, 8, 20))],
        size=8, width=1.0, fr="pomme", en="apple", feminine=True)  # fmt: skip
    add("carrot", "base", "orange", [P("green", ("g", [(-2, -40), (-12, -60), (-4, -42)]), ("g", [(0, -40), (2, -64), (4, -40)]),
                                       ("g", [(2, -40), (12, -58), (6, -42)])),
                                     P("main", ("p", "M -9 -40 Q 0 -44 9 -40 L 1 -2 Q 0 0 -1 -2 Z")),
                                     P("s:ink", ("p", "M -6 -30 L -2 -30 M 2 -22 L 5 -22 M -4 -14 L -1 -14"), w=1.2)],
        size=8, width=0.4, fr="carotte", en="carrot", feminine=True)  # fmt: skip
    add("honey", "base", "orange", [P("main", ("p", "M -22 -6 Q -28 -30 -18 -42 L 18 -42 Q 28 -30 22 -6 Q 20 0 14 0 L -14 0 "
                                                    "Q -20 0 -22 -6 Z")),
                                    P("gold", ("p", "M -20 -42 L 20 -42 L 20 -34 Q 16 -30 14 -36 Q 10 -24 6 -36 "
                                                    "Q 0 -30 -4 -36 Q -10 -22 -14 -36 Q -18 -30 -20 -34 Z")),
                                    P("cream", ("r", -22, -50, 44, 9, 3)), P("cream", ("r", -11, -22, 22, 12, 2)),
                                    P("s:wood", ("p", "M 8 -50 L 20 -64"), w=3)],
        size=10, width=1.0, fr="pot de miel", en="honey pot", fr_plural="pots de miel")  # fmt: skip
    add("croissant", "center", "orange", [P("main", ("p", "M -44 6 Q -40 -22 0 -26 Q 40 -22 44 6 Q 34 -2 24 0 Q 12 -12 0 -12 "
                                                            "Q -12 -12 -24 0 Q -34 -2 -44 6 Z")),
                                          P("s:brown", ("p", "M -24 0 Q -22 -14 -12 -24 M 24 0 Q 22 -14 12 -24 "
                                                             "M 0 -12 L 0 -26"), w=1.8),
                                          P("light", ("e", -4, -20, 8, 3))],
        zone="any", size=10, width=2.2, fr="croissant", en="croissant")  # fmt: skip
    add("cupcake", "base", "pink", [P("teal", ("p", "M -18 -28 L 18 -28 L 13 0 L -13 0 Z")),
                                    P("s:white", ("p", "M -9 -26 L -7 -2 M 0 -26 L 0 -2 M 9 -26 L 7 -2"), w=1.6),
                                    P("main", ("c", -12, -32, 9), ("c", 12, -32, 9), ("c", 0, -38, 12), ("c", 0, -52, 9)),
                                    P("light", ("c", -4, -44, 3)), P("red", ("c", 0, -63, 4.5)),
                                    P("yellow", ("r", -8, -36, 4, 1.6), ("r", 6, -44, 4, 1.6), ("r", 2, -32, 4, 1.6),
                                      o=False)],
        size=10, width=0.7, fr="cupcake", en="cupcake")  # fmt: skip
    add("strawberry", "center", "red", [P("main", ("p", "M -22 -14 Q -22 -24 0 -22 Q 22 -24 22 -14 Q 20 10 0 30 "
                                                         "Q -20 10 -22 -14 Z")),
                                        P("yellow", *[("e", x, y, 1.2, 2) for x, y in ((-10, -10), (2, -12), (12, -6),
                                                                                       (-6, 2), (6, 6), (0, 16), (-14, -2))],
                                          o=False),
                                        P("green", ("g", star_points(5, 14, 5, 0, -24)))],
        zone="any", size=8, width=0.9, fr="fraise", en="strawberry", feminine=True)  # fmt: skip
    # ---- props
    add("crate", "base", "brown", [P("main", ("r", -34, -56, 68, 56, 2)),
                                   P("s:ink", ("p", "M -34 -38 L 34 -38 M -34 -19 L 34 -19"), w=1.4),
                                   P("shade", ("g", [(-30, -52), (-22, -52), (30, -4), (22, -4)])),
                                   P("ink", ("c", -18, -47, 2.6), ("c", 0, -47, 2.6), ("c", 18, -47, 2.6), o=False)],
        size=14, width=1.2, fr="caisse", en="crate", feminine=True, anchors={"seat": (0, -56, 60), "in": (0, -40, 56)})  # fmt: skip
    add("basket", "base", "brown", [P("s:main", ("p", "M -26 -28 Q 0 -70 26 -28"), w=5),
                                    P("main", ("p", "M -34 -30 L 34 -30 L 26 0 L -26 0 Z")),
                                    P("shade", ("r", -32, -24, 64, 4), ("r", -30, -14, 60, 4), ("r", -28, -5, 56, 3)),
                                    P("red", ("c", -10, -32, 7), ("c", 6, -33, 7), o=False)],
        size=10, width=1.2, fr="panier", en="basket", anchors={"in": (0, -30, 52)})  # fmt: skip
    add("blanket", "base", "red", [P("main", ("g", [(-50, 0), (50, 0), (40, -14), (-40, -14)])),
                                   P("white", ("g", [(-30, 0), (-18, 0), (-14, -14), (-24, -14)]),
                                     ("g", [(6, 0), (18, 0), (16, -14), (6, -14)]), ("g", [(-46, -5), (46, -5), (44, -9), (-44, -9)]),
                                     o=False)],
        size=6, width=7.0, fr="nappe de pique-nique", en="picnic blanket", fr_plural="nappes de pique-nique",
        feminine=True)  # fmt: skip
    add("lantern", "base", "black", [P("s:ink", ("p", "M -6 -56 Q 0 -66 6 -56"), w=2),
                                     P("main", ("g", [(-12, -50), (12, -50), (8, -56), (-8, -56)])),
                                     P("glow", ("r", -10, -48, 20, 36)), P("light", ("r", -7, -45, 5, 30), o=False),
                                     P("s:ink", ("p", "M -10 -48 L -10 -12 M 10 -48 L 10 -12 M 0 -48 L 0 -12"), w=1.6),
                                     P("main", ("r", -13, -12, 26, 6, 2)), P("main", ("r", -8, -6, 16, 6, 2))],
        size=14, width=0.5, fr="lanterne", en="lantern", feminine=True)  # fmt: skip
    add("torii", "base", "red", [P("main", ("r", -34, -82, 8, 82), ("r", 26, -82, 8, 82)),
                                 P("main", ("r", -44, -74, 88, 7)), P("main", ("r", -4, -84, 8, 12)),
                                 P("ink", ("p", "M -54 -100 Q 0 -88 54 -100 L 52 -90 Q 0 -80 -52 -90 Z")),
                                 P("ink", ("r", -36, -6, 12, 6), ("r", 24, -6, 12, 6))],
        size=34, width=1.1, fr="torii", en="torii gate")  # fmt: skip
    add("bridge", "base", "red", [P("main", ("p", "M -60 0 Q 0 -56 60 0 L 50 0 Q 0 -40 -50 0 Z")),
                                  P("s:main", ("p", "M -52 -14 Q 0 -66 52 -14"), w=3),
                                  P("s:main", *[("p", f"M {x} {y} L {x} {y - 12}") for x, y in ((-40, -12), (-20, -30),
                                                                                                 (0, -36), (20, -30), (40, -12))],
                                    w=3)],
        size=16, width=3.4, fr="pont", en="bridge")  # fmt: skip
    add("parasol", "base", "red", [P("s:ink", ("p", "M 0 0 L 0 -66"), w=3),
                                   P("main", ("p", "M -46 -60 Q 0 -100 46 -60 Z")),
                                   P("white", ("p", "M -15 -60 Q -10 -88 0 -84 Q -4 -70 -15 -60 Z"),
                                     ("p", "M 15 -60 Q 22 -80 34 -72 Q 26 -64 15 -60 Z"), o=False)],
        size=22, width=1.4, fr="parasol", en="beach umbrella")  # fmt: skip
    add("campfire", "base", "orange", [P("stone", ("e", -26, -5, 8, 5), ("e", 26, -5, 8, 5), ("e", -12, -3, 7, 4),
                                         ("e", 12, -3, 7, 4)),
                                       P("wood", ("g", [(-26, -4), (22, -18), (26, -12), (-22, 2)]),
                                         ("g", [(26, -4), (-22, -18), (-26, -12), (22, 2)])),
                                       P("main", ("p", "M -18 -12 Q -22 -36 -8 -46 Q -6 -32 2 -58 Q 12 -40 12 -46 "
                                                       "Q 24 -30 18 -12 Z")),
                                       P("yellow", ("p", "M -8 -12 Q -10 -26 -2 -32 Q 2 -24 6 -30 Q 12 -20 8 -12 Z"),
                                         o=False)],
        size=10, width=1.2, fr="feu de camp", en="campfire", fr_plural="feux de camp")  # fmt: skip
    add("candle", "base", "white", [P("main", ("r", -6, -40, 12, 40, 2)),
                                    P("glow", ("p", "M 0 -60 Q 7 -50 0 -44 Q -7 -50 0 -60 Z")),
                                    P("s:ink", ("p", "M 0 -40 L 0 -44"), w=1.4)],
        size=8, width=0.3, fr="bougie", en="candle", feminine=True)  # fmt: skip
    add("bunting", "center", "red", [P("s:ink", ("p", "M -50 -12 Q 0 12 50 -12"), w=1.4),
                                      *[P(c, ("g", [(x - 7, y), (x + 7, y + 0.5), (x, y + 16)]))
                                        for c, x, y in (("red", -40, -7), ("yellow", -24, -2), ("blue", -8, 0),
                                                        ("green", 8, 0), ("pink", 24, -2), ("orange", 40, -7))]],
        zone="sky", size=13, width=5.0, fr="guirlande", en="bunting", feminine=True)  # fmt: skip
    add("candy_cane", "base", "red", [P("s:main", ("p", "M 0 0 L 0 -50 Q 0 -66 12 -66 Q 24 -66 24 -54"), w=9),
                                      P("s:white", ("p", "M 0 -8 L 0 -14 M 0 -24 L 0 -30 M 0 -40 L 0 -46 M 6 -64 L 10 -66 "
                                                         "M 20 -64 L 23 -58"), w=9)],
        size=10, width=0.4, fr="sucre d'orge", en="candy cane", fr_plural="sucres d'orge")  # fmt: skip
    add("ball", "center", "red", [P("main", ("c", 0, 0, 40)),
                                  P("white", ("p", "M -40 0 Q 0 -14 40 0 Q 0 14 -40 0 Z"), o=False),
                                  P("blue", ("p", "M 0 -40 Q -14 0 0 40 Q 14 0 0 -40 Z"), o=False),
                                  P("light", ("c", -14, -16, 7))],
        zone="any", size=8, width=1.0, fr="ballon de plage", en="beach ball", fr_plural="ballons de plage")  # fmt: skip
    add("music_note", "center", "black", [P("main", ("e", -12, 24, 12, 9, -20), ("r", -2, -34, 5, 58)),
                                          P("main", ("p", "M -2 -36 Q 18 -30 22 -12 Q 14 -22 3 -24 Z"))],
        zone="sky", size=8, width=0.7, fr="note de musique", en="music note", fr_plural="notes de musique",
        feminine=True)  # fmt: skip
    # ---- sky and weather
    add("snowflake", "center", "white", [P("s:main", *[("p", f"M 0 0 L {x} {y} M {x * .6:.1f} {y * .6:.1f} L "
                                                             f"{x * .6 + y * .25:.1f} {y * .6 - x * .25:.1f} M {x * .6:.1f} "
                                                             f"{y * .6:.1f} L {x * .6 - y * .25:.1f} {y * .6 + x * .25:.1f}")
                                                       for x, y in ((0, -46), (40, -23), (40, 23), (0, 46), (-40, 23),
                                                                    (-40, -23))], w=5)],
        zone="sky", size=7, width=0.9, fr="flocon", en="snowflake")  # fmt: skip
    add("lightning", "center", "yellow", [P("main", ("g", [(6, -50), (-20, 6), (-2, 6), (-10, 50), (22, -10), (4, -10),
                                                         (14, -50)]))],
        zone="sky", size=16, width=0.7, fr="éclair", en="lightning bolt")  # fmt: skip
    add("cloud@rain", "center", "grey", [P("s:blue", *[("p", f"M {x} 30 l -4 12") for x in (-30, -14, 2, 18, 34)], w=3),
                                         P("main", ("c", -28, 6, 20), ("c", 0, -8, 28), ("c", 28, 4, 22),
                                           ("r", -48, 4, 96, 22, 11)), P("shade", ("r", -46, 16, 92, 8, 4))],
        zone="sky", size=14, width=1.7)  # fmt: skip
    add("planet", "center", "purple", [P("s:yellow", ("p", "M -52 6 Q 0 -22 52 -6"), w=6),
                                       P("main", ("c", 0, 0, 30)), P("shade", ("p", "M 10 -28 Q 34 0 10 28 Q 30 0 10 -28 Z")),
                                       P("light", ("c", -10, -10, 7)),
                                       P("s:yellow", ("p", "M -52 6 Q 0 28 52 -6"), w=6)],
        zone="sky", size=16, width=1.7, fr="planète", en="planet", feminine=True)  # fmt: skip
    add("comet", "center", "yellow", [P("light", ("p", "M 10 -12 L -50 -30 L 12 12 Z"), o=False),
                                      P("main", ("p", "M 10 -10 L -40 -22 L -24 -8 L -46 0 L -22 4 L -36 18 L 10 10 Z")),
                                      P("main", ("c", 14, 0, 14)), P("light", ("c", 10, -4, 4))],
        zone="sky", size=12, width=1.6, fr="comète", en="comet", feminine=True)  # fmt: skip
    add("hot_air_balloon", "center", "red", [P("s:ink", ("p", "M -16 22 L -8 40 M 16 22 L 8 40"), w=1.4),
                                             P("wood", ("r", -10, 38, 20, 14, 2)),
                                             P("main", ("p", "M -16 22 Q -40 0 -38 -22 Q -36 -50 0 -50 Q 36 -50 38 -22 "
                                                             "Q 40 0 16 22 Z")),
                                             P("yellow", ("p", "M -6 22 Q -18 -10 -12 -50 L 12 -50 Q 18 -10 6 22 Z")),
                                             P("light", ("e", -22, -28, 5, 10, 20))],
        zone="sky", size=24, width=0.8, fr="montgolfière", en="hot-air balloon", feminine=True,
        tags=("vehicle",))  # fmt: skip
    # ---- vehicles
    add("helicopter", "center", "red", [P("s:ink", ("p", "M -48 -26 L 40 -26 M -4 -26 L -4 -18"), w=3),
                                        P("s:ink", ("p", "M -22 22 L 22 22 M -12 14 L -14 22 M 12 14 L 14 22"), w=2.6),
                                        P("main", ("g", [(-20, -4), (-60, -8), (-60, 2), (-20, 8)])),
                                        P("s:ink", ("c", -60, -3, 8), w=1.6),
                                        P("main", ("e", 2, 0, 28, 17)),
                                        P("sky", ("p", "M 8 -14 Q 28 -14 29 2 L 8 2 Z")),
                                        P("shade", ("e", 2, 9, 24, 6))],
        zone="sky", size=16, width=2.0, fr="hélicoptère", en="helicopter", tags=("vehicle",))  # fmt: skip
    add("truck", "base", "blue", [P("main", ("r", -50, -50, 64, 38, 3)),
                                  P("red", ("p", "M 16 -12 L 16 -40 L 34 -40 L 46 -26 L 48 -12 Z")),
                                  P("sky", ("g", [(21, -36), (32, -36), (40, -26), (21, -26)])),
                                  P("shade", ("r", -50, -20, 98, 8)),
                                  P("ink", ("c", -34, -10, 9), ("c", -14, -10, 9), ("c", 32, -10, 9)),
                                  P("grey", ("c", -34, -10, 4), ("c", -14, -10, 4), ("c", 32, -10, 4), o=False),
                                  P("yellow", ("e", 46, -20, 2.5, 2))],
        size=18, width=2.2, fr="camion", en="truck", tags=("vehicle",))  # fmt: skip
    add("tractor", "base", "green", [P("s:ink", ("p", "M 16 -40 L 16 -56"), w=3),
                                     P("main", ("r", -10, -38, 50, 20, 3)),
                                     P("main", ("r", -30, -66, 26, 44, 3)), P("sky", ("r", -25, -60, 16, 18, 2)),
                                     P("ink", ("c", -18, -20, 20)), P("grey", ("c", -18, -20, 9), o=False),
                                     P("ink", ("c", 30, -12, 12)), P("grey", ("c", 30, -12, 5), o=False),
                                     P("shade", ("r", -10, -24, 50, 6))],
        size=20, width=1.5, fr="tracteur", en="tractor", tags=("vehicle",))  # fmt: skip
    add("submarine", "center", "yellow", [P("s:ink", ("p", "M 6 -30 L 6 -44 L 16 -44"), w=3),
                                          P("main", ("r", -6, -32, 22, 16, 4)),
                                          P("ink", ("g", [(-48, -10), (-58, -18), (-58, 16), (-48, 10)])),
                                          P("main", ("e", 0, 0, 48, 20)),
                                          P("sky", ("c", -18, 0, 6), ("c", 2, 0, 6), ("c", 22, 0, 6)),
                                          P("light", ("e", -10, -10, 26, 4)), P("shade", ("e", 0, 12, 42, 6))],
        zone="water", size=16, width=2.4, fr="sous-marin", en="submarine", tags=("vehicle",))  # fmt: skip
    # ---- nature and sea
    add("cactus", "base", "green", [P("s:main", ("p", "M -8 -40 L -22 -40 L -22 -58"), ("p", "M 8 -30 L 22 -30 L 22 -52"),
                                      w=11),
                                    P("main", ("r", -10, -76, 20, 76, 10)),
                                    P("shade", ("r", 3, -70, 4, 64, 2)),
                                    P("s:ink", ("p", "M -14 -62 l -3 -2 M 13 -46 l 3 -2 M -13 -20 l -3 -1 M 13 -14 l 3 -2"),
                                      w=1),
                                    P("pink", ("c", -3, -78, 4), ("c", 4, -79, 4))],
        size=24, width=0.6, fr="cactus", en="cactus", fr_plural="cactus")  # fmt: skip
    add("sunflower", "base", "yellow", [P("s:green", ("p", "M 0 0 L 0 -62"), w=4),
                                        P("green", ("e", -10, -26, 11, 5, 30), ("e", 10, -38, 11, 5, -30)),
                                        P("main", *[("e", round(16 * math.cos(math.radians(a)), 1), round(-76 + 16 * math.sin(math.radians(a)), 1),
                                                     8, 4, a) for a in range(0, 360, 30)]),
                                        P("brown", ("c", 0, -76, 11)),
                                        P("shade", ("c", -3, -79, 2), ("c", 4, -74, 2), ("c", -2, -71, 2), ("c", 4, -81, 2))],
        size=22, width=0.5, fr="tournesol", en="sunflower")  # fmt: skip
    add("seaweed", "base", "green", [P("s:main", ("p", "M -8 0 Q -18 -18 -8 -34 Q 0 -50 -10 -66"),
                                       ("p", "M 6 0 Q 16 -20 6 -40 Q -2 -56 8 -74"), ("p", "M 0 0 Q 4 -12 0 -26"), w=6)],
        zone="water", size=16, width=0.5, fr="algue", en="seaweed", feminine=True)  # fmt: skip
    add("coral", "base", "pink", [P("s:main", ("p", "M 0 0 L 0 -30 L -14 -48 M 0 -30 L 12 -52 M -7 -39 L -16 -36 "
                                                    "M 6 -41 L 18 -38 M 0 -14 L -18 -26 M 0 -18 L 16 -24"), w=7)],
        zone="water", size=12, width=0.9, fr="corail", en="coral", fr_plural="coraux")  # fmt: skip
    add("starfish", "center", "orange", [P("main", ("g", star_points(5, 48, 22))),
                                         P("light", *[("c", x, y, 2.6) for x, y in star_points(5, 26, 26)[::2]], o=False)],
        zone="any", size=8, width=1.0, fr="étoile de mer", en="starfish", fr_plural="étoiles de mer",
        feminine=True)  # fmt: skip
    add("shell", "base", "pink", [P("main", ("p", "M -30 -6 Q -30 -46 0 -48 Q 30 -46 30 -6 L 6 -2 L 0 2 L -6 -2 Z")),
                                  P("s:ink", ("p", "M 0 0 L 0 -46 M -4 0 L -18 -42 M 4 0 L 18 -42 M -6 -2 L -28 -24 "
                                                   "M 6 -2 L 28 -24"), w=1.2)],
        size=6, width=1.3, fr="coquillage", en="seashell")  # fmt: skip
    add("volcano", "base", "brown", [P("grey", ("c", -4, -110, 10), ("c", 8, -118, 12), ("c", 22, -126, 9)),
                                     P("main", ("p", "M -70 0 L -14 -92 L 14 -92 L 70 0 Z")),
                                     P("shade", ("p", "M 0 -92 L 14 -92 L 70 0 L 24 0 Z")),
                                     P("red", ("p", "M -14 -92 L 14 -92 L 10 -76 Q 6 -60 2 -70 Q -2 -54 -6 -72 "
                                                    "Q -10 -64 -12 -80 Z"))],
        size=40, width=1.4, fr="volcan", en="volcano")  # fmt: skip
    # ---- variants of the trees and the houses
    trunk = [P("wood", ("r", -7, -46, 14, 46, 2)), P("shade", ("r", 1, -46, 6, 46))]
    crown = ("c", 0, -70, 27), ("c", -22, -54, 20), ("c", 22, -54, 20), ("c", 0, -48, 20)
    add("tree@blossom", "base", "green", [*trunk, P("main", *crown),
                                          P("pink", *[("c", x, y, 3.4) for x, y in ((-14, -72), (6, -82), (16, -62), (-24, -52),
                                                                                   (2, -58), (24, -50), (-8, -44), (12, -42),
                                                                                   (-2, -88))], o=False),
                                          P("white", *[("c", x, y, 1.6) for x, y in ((-13, -73), (7, -83), (17, -63), (3, -59))],
                                            o=False)],
        size=30, width=0.8)  # fmt: skip
    add("tree@bare", "base", "brown", [P("s:wood", ("p", "M 0 0 L 0 -50 L -20 -72 L -28 -90 M 0 -50 L 18 -70 L 22 -92 "
                                                         "M -20 -72 L -34 -74 M 18 -70 L 32 -74 M 0 -56 L 2 -86"), w=4),
                                       P("wood", ("p", "M -7 0 L -4 -50 L 4 -50 L 7 0 Z"))],
        size=30, width=0.8)  # fmt: skip
    add("tree@birch", "base", "green", [P("white", ("r", -5, -54, 10, 54, 2)),
                                        P("ink", ("r", -5, -40, 5, 2), ("r", 0, -26, 5, 2), ("r", -5, -12, 4, 2), o=False),
                                        P("main", ("e", 0, -74, 22, 30)), P("light", ("e", -8, -84, 6, 10))],
        size=32, width=0.6)  # fmt: skip
    add("cherry_tree", "base", "pink", [P("ink", ("r", -6, -46, 12, 46, 2)),
                                        P("s:ink", ("p", "M 0 -40 L -18 -56 M 0 -44 L 16 -60"), w=4),
                                        P("main", *crown),
                                        P("white", *[("c", x, y, 2.6) for x, y in ((-14, -72), (6, -82), (16, -62), (-24, -52),
                                                                                  (2, -58), (24, -50), (-8, -44), (12, -42))],
                                          o=False)],
        size=30, width=0.8, fr="cerisier en fleurs", en="cherry tree", fr_plural="cerisiers en fleurs")  # fmt: skip
    add("house@cabin", "base", "brown", [P("stone", ("r", 14, -84, 10, 26)),
                                         P("main", ("r", -34, -50, 68, 50)),
                                         P("s:ink", *[("p", f"M -34 {y} L 34 {y}") for y in (-40, -30, -20, -10)], w=1.2),
                                         P("ink", ("g", [(-44, -46), (0, -82), (44, -46), (38, -46), (0, -74), (-38, -46)])),
                                         P("wood", ("g", [(-38, -46), (0, -74), (38, -46)])),
                                         P("pane", ("r", -26, -36, 14, 14, 1)), P("ink", ("r", 6, -30, 14, 30, 2))],
        size=30, width=1.1)  # fmt: skip
    add("house@modern", "base", "white", [P("main", ("r", -40, -44, 80, 44)), P("main", ("r", -24, -72, 52, 28)),
                                          P("ink", ("r", -42, -48, 84, 5), ("r", -26, -76, 56, 5)),
                                          P("pane", ("r", -34, -36, 30, 24), ("r", -16, -66, 36, 16)),
                                          P("wood", ("r", 12, -30, 14, 30)), P("shade", ("r", 28, -40, 12, 40))],
        size=30, width=1.3)  # fmt: skip
    for k, w in (("person", False), ("child", True)):
        for pose in ("stand", "wave", "cheer", "walk"):
            if k == "child" and pose == "stand":
                name = "child@long"
            elif pose == "stand":
                name = "person@long"
            else:
                name = f"{k}@{pose}"
            add(name, "base", "red" if w else "blue", _L._person(w, pose, "long" if pose == "stand" else "short"),
                size=18 if w else 26, width=0.6, tags=("person",), anchors=_L._person_anchors(w, pose))  # fmt: skip
