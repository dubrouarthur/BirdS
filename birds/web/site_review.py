"""Evidence for a follow-up about a site's appearance, bound to the browser's own shots.

A CSS declaration and a clean JS console do not prove a visual change. A missing
colour is a reason to inspect the cascade again, never proof that every page
is right or a reason to reject the user's files.
"""
from __future__ import annotations

import base64
import colorsys
import io
import re

from PIL import Image, ImageChops, ImageFilter

# Only broad, unambiguous colour requests. Do not prescribe a hue to the designer.
_HUES = {"orange": 28, "rouge": 0, "red": 0, "vert": 120, "green": 120,
         "bleu": 220, "blue": 220, "violet": 275, "purple": 275,
         "rose": 330, "pink": 330, "jaune": 55, "yellow": 55}
_BROAD = re.compile(r"\b(?:tout le site|tout mon site|toutes les pages|partout|(?:whole|entire) (?:site|website)"
                    r"|every page|all pages|site[- ]?wide|everywhere)\b", re.I)
_EXCLUDE = re.compile(r"\b(?:sans|sauf|ni|enl.ve|retire|supprime|remplace|moins|uniquement|seulement"
                      r"|without|except|avoid|replace|remove|less|only|instead|no longer)\b"
                      r"|(?:pas|not|no|plus) (?:de |d['’])?(?:couleur )?(?:" + "|".join(_HUES) + r")\b", re.I)
_CORRECTION = re.compile(r"\b(?:ce n['’]est|c['’]est|toujours|encore) pas (?:du tout )?"
                         r"|\b(?:still (?:isn['’]t|not)|it isn['’]t|it['’]s not) ", re.I)
_CLAUSE = re.compile(r"[.!?;\n]|\b(?:et|puis|and|then)\b", re.I)
_PHOTOS = re.compile(r"\b(?:photos?|photographies?|images?|pictures?|photographs?)\b", re.I)
_CAPTIONS = re.compile(r"\b(?:l[ée]gendes?|captions?|l[ée]gend[ée]es?|captioned)\b", re.I)
_ALL = re.compile(r"\b(?:chaque page|each page|sur toutes les pages|on (?:every|all) pages?)\b", re.I)
_NO_IMAGE = re.compile(r"\b(?:sans|sauf|aucun[e]?|enl.ve|retire|supprime|conserve|garde|ne pas|"
                       r"without|avoid|except|remove|keep|do not|don['’]t|no)\b", re.I)


def objectives(words, *, restyle=False, pictures=False):
    """Conservative checks for a site edit already selected by the agent. Never grant a tool or change a file."""
    goals, hue = {}, None
    clauses = _CLAUSE.split(words)
    colors = [clause for clause in clauses if any(w in _HUES for w in re.findall("[a-z]+", clause.lower()))]
    if len(colors) == 1:
        clause = colors[0]
        hues = {_HUES[w] for w in re.findall("[a-z]+", clause.lower()) if w in _HUES}
        correction = _CORRECTION.search(clause)
        broad = _BROAD.search(clause) or _ALL.search(clause)
        if (len(hues) == 1 and (broad or restyle)
                and not _EXCLUDE.search(_CORRECTION.sub("", clause))
                and (broad or correction or re.search(r"\b(site|website|fond|background|th[eè]me|palette|couleur|color)\b",
                                                       clause, re.I))):
            hue = next(iter(hues))
            goals["colour"] = "all" if broad or correction else "any"
    if restyle or pictures:
        for key, pattern in (("image", _PHOTOS), ("caption", _CAPTIONS)):
            parts = [p for p in clauses if pattern.search(p)]
            if parts and not any(_NO_IMAGE.search(p) or re.search(r"\bpas de\b", p, re.I) for p in parts):
                goals[key] = "all" if _ALL.search(words) or any(_BROAD.search(p) for p in parts) else "any"
    return {"hue": hue, "goals": goals} if goals else None


def missing_colour(words, check):
    """Return widths where a requested site-wide hue is barely visible in the opening view."""
    if not check.complete:
        return []
    goal = objectives(words, restyle=True)
    if not goal or goal["hue"] is None:
        return []
    wanted = goal["hue"]
    missing = []
    for shot in check.shots:
        if shot.scheme != "light" or getattr(shot, "after", False) or shot.width not in check.overflow:
            continue
        try:
            with Image.open(io.BytesIO(base64.b64decode(shot.data, validate=True))) as im:
                if im.width * im.height > 4_000_000 or im.format not in {"JPEG", "PNG"}:
                    continue
                sample = im.convert("RGB").resize((128, 96))
        except (ValueError, OSError, Image.DecompressionBombError):
            continue
        # A sunset in a photograph can have the requested hue while the CSS
        # is still unchanged. Count smooth areas (including gradients), not
        # scattered pixels from an image, glyph edges or JPEG noise.
        spread = ImageChops.difference(sample.filter(ImageFilter.MaxFilter(5)),
                                       sample.filter(ImageFilter.MinFilter(5)))
        seen = 0
        pixels, variation = sample.load(), spread.load()
        for i in range(sample.width * sample.height):
            point = (i % sample.width, i // sample.width)
            if max(variation[point]) > 16:
                continue
            r, g, b = pixels[point]
            hue, saturation, value = colorsys.rgb_to_hsv(r/255, g/255, b/255)
            if saturation >= .12 and value >= .14 and abs((hue*360-wanted+180) % 360-180) <= 23:
                seen += 1
        if seen < sample.width * sample.height * .01:
            missing.append(shot.width)
    return sorted(set(missing))


def warning(widths, lang):
    sizes = " / ".join(map(str, widths))
    if lang == "en":
        return f"I couldn't confirm the requested colour across the layout in the opening screenshot at {sizes} px."
    return f"Je n’ai pas pu confirmer la couleur demandée sur la mise en page de l’accueil à {sizes} px."


def unconfirmed(lang, checked):
    if lang == "en":
        return ("No change was saved. The browser check alone does not confirm the requested result." if checked
                else "No change was saved. I couldn't check the current preview in the browser.")
    return ("Aucune modification enregistrée. Le contrôle du navigateur ne suffit pas à confirmer le résultat demandé."
            if checked else "Aucune modification enregistrée. Je n’ai pas pu vérifier l’aperçu actuel dans le navigateur.")
