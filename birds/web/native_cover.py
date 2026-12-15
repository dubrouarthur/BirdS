"""Offer a new first page only when the old one is a reproducible, unmodified Bird cover."""

from __future__ import annotations

import json
from copy import deepcopy

from lxml import etree as ET
from pptx.util import Inches

from birds.canvas import birddeck

from .native_slides import SOURCE, A, P, R, _bytes, _xml

_MARK = "{urn:bird:cover:1}cover"
_URI = "{43F6A9D6-6D29-4D7E-B7D8-0617B39DF323}"
_DC = "{http://purl.org/dc/elements/1.1/}"
_STYLES = ("auto", "editorial", "poster", "gallery")


class _Cover(birddeck.Deck):
    """Use only in-memory parameters, with no local images or citation files."""

    legacy = 0

    def _load(self):
        pass

    def _city_cover(self, *args, **kwargs):
        return self.legacy not in (9, 10) and super()._city_cover(*args, legacy_city=self.legacy == 11, **kwargs)

    def _automatic_cover(self, *args, **kwargs):
        return self.legacy != 9 and super()._automatic_cover(*args, **kwargs)


def _candidate(params, layout, kicker, *, legacy=False):
    deck = _Cover(**params)
    deck.legacy = legacy
    deck.cover(kicker=kicker, layout=layout)
    if deck.problems:
        return None
    return deck.prs.slides[0].element


def _manifest(z, data, names, title, subtitle, theme):
    from birds.harness.deckcode import NS, fingerprint

    descriptor = _xml(z, SOURCE)
    if (descriptor.tag != f"{{{NS}}}deck" or [child.tag for child in descriptor] != [f"{{{NS}}}script", f"{{{NS}}}manifest"]
            or len(descriptor[1]) or not descriptor[1].text or len(descriptor[1].text) > 1_000_000):
        return None
    meta = json.loads(descriptor[1].text)
    if (not isinstance(meta, dict) or meta.get("art_version") not in (9, 10, 11, 12)
            or meta.get("theme") != theme or meta.get("title") != title or meta.get("subtitle") != subtitle
            or meta.get("lang") not in ("fr", "en") or meta.get("motif") not in birddeck.MOTIF_CHOICES
            or not isinstance(meta.get("slides"), list) or len(meta["slides"]) != len(names)
            or meta.get("fp") != fingerprint(data)):
        return None
    first = meta["slides"][0]
    if (not isinstance(first, dict) or first.get("n") != 1 or first.get("layout") != "cover"
            or first.get("title") != title or first.get("images") != []
            or first.get("tables") != 0 or first.get("charts") != 0):
        return None
    boxes = first["boxes"]
    if not isinstance(boxes, list) or not 1 <= len(boxes) <= 32 or not all(isinstance(b, dict) for b in boxes):
        return None
    labels = [b["text"] for b in boxes if b.get("role") == "kicker"]
    if len(labels) > 1:
        return None
    return meta["lang"], meta["motif"], labels[0] if labels else "", boxes, meta["art_version"]


def _matches(original, candidate, boxes):
    if candidate is None:
        return False
    if ET.tostring(original) == ET.tostring(candidate):
        return True
    if not boxes:
        return False
    # Pillow BASIC and RAQM can balance the same heading a fraction of a
    # millimetre apart. Only a title width recorded in the original manifest
    # may differ on a host with fonts. Positions, artwork and all other XML
    # must still match. Fontless hosts keep the existing manifest fallback.
    measured = birddeck._font(16, False) is not None
    candidate = deepcopy(candidate)
    old_shapes, new_shapes = list(original.iter(P + "sp")), list(candidate.iter(P + "sp"))
    if len(old_shapes) != len(new_shapes):
        return False
    for role in ("title", "subtitle", "kicker"):
        for box in (b for b in boxes if b.get("role") == role):
            for before, after in zip(old_shapes, new_shapes, strict=True):
                if before.findtext(".//" + A + "t") != box["text"]:
                    continue
                for tag, attrs, keys in (("off", ("x", "y"), "xy"), ("ext", ("cx", "cy"), "wh")):
                    path = f"{P}spPr/{A}xfrm/{A}{tag}"
                    old, new = before.find(path), after.find(path)
                    for attr, key in zip(attrs, keys, strict=True):
                        if round(int(old.get(attr)) / 914400, 3) != box[key]:
                            return False
                        if measured and old.get(attr) != new.get(attr):
                            if role != "title" or attr != "cx" or abs(int(old.get(attr)) - int(new.get(attr))) > Inches(.01):
                                return False
                        new.set(attr, old.get(attr))
    return ET.tostring(original) == ET.tostring(candidate)


def _choices(z, data, names, theme, slide):
    core = _xml(z, "docProps/core.xml")
    title, subtitle = core.findtext(_DC + "title"), core.findtext(_DC + "subject", "")
    if not title or len(title) > 200 or len(subtitle) > 200:
        return {}
    if SOURCE in z.NameToInfo:
        info = _manifest(z, data, names, title, subtitle, theme)
        if not info:
            return {}
        lang, motif, kicker, boxes, legacy = info
    else:
        # After a save the executable source is gone. A small, inert extension
        # lets us regenerate this exact slide and check it again on every edit.
        outer = slide.find(P + "extLst")
        if (outer is None or outer.attrib or len(outer) != 1 or outer[0].tag != P + "ext"
                or outer[0].attrib != {"uri": _URI} or any(outer.itertext())
                or len(outer[0]) != 1 or outer[0][0].tag != _MARK):
            return {}
        node = outer[0][0]
        lang, motif, kicker = (node.get(key) for key in ("lang", "motif", "kicker"))
        if (lang not in ("fr", "en") or motif not in birddeck.MOTIF_CHOICES
                or len(node) or set(node.attrib) != {"lang", "motif", "kicker"}):
            return {}
        slide.remove(outer)
        boxes, legacy = None, False

    if not isinstance(kicker, str) or len(kicker) > 200:
        return {}
    variants = [motif]
    if boxes and motif == birddeck.MOTIFS[theme]:
        variants.insert(0, "auto")
    for art in variants:
        params = dict(title=title, subtitle=subtitle, lang=lang, motif=art, theme=theme)
        if any(_matches(slide, _candidate(params, style, kicker, legacy=legacy), boxes) for style in _STYLES):
            break
    else:
        return {}
    choices = {}
    seen = {ET.tostring(slide)}
    for style in _STYLES:
        candidate = _candidate(params, style, kicker)
        if candidate is None or ET.tostring(candidate) in seen or _matches(slide, candidate, boxes):
            continue
        if [t.text for t in candidate.iter(A + "t")] != [t.text for t in slide.iter(A + "t")]:
            continue
        seen.add(ET.tostring(candidate))
        ext = ET.SubElement(ET.SubElement(candidate, P + "extLst"), P + "ext", uri=_URI)
        ET.SubElement(ext, _MARK, nsmap={"bird": "urn:bird:cover:1"}, lang=lang, motif=art, kicker=kicker)
        choices[style] = _bytes(candidate)
    return choices


def options(z, data, dims, names, theme):
    """An unsupported cover must not prevent normal native edits elsewhere."""
    try:
        if (theme not in birddeck.THEMES or names[0] != "ppt/slides/slide1.xml"
                or dims != (Inches(birddeck.W), Inches(birddeck.H))):
            return {}
        slide = _xml(z, names[0])
        if SOURCE not in z.NameToInfo and slide.find(P + "extLst") is None:
            return {}
        rels = _xml(z, "ppt/slides/_rels/slide1.xml.rels")
        if (len(rels) != 2 or {r.get("Type") for r in rels} != {R[1:-1] + "/slideLayout", R[1:-1] + "/notesSlide"}
                or any(r.get("TargetMode", "Internal") != "Internal" for r in rels)):
            return {}
        return _choices(z, data, names, theme, slide)
    except (AttributeError, KeyError, TypeError, ValueError, RecursionError, OverflowError, birddeck.DeckError):
        return {}
