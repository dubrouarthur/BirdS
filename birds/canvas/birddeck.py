"""birddeck: Bird's native-PowerPoint deck library (docs/CANVAS.md § 26, docs/measures/decks-native-2026-12-11.md).

The model (Bird 35B) writes a SHORT Python script against this library; the harness ships this one file into the
script's folder on the Bird Runner (``runner.put_file``) with ``sources.json``, ``images.json`` and the pictures, runs
the script there (never on Bird's own machine), then renders and checks the result (birds/harness/deckrender.py).
One method per intent, each one slide, designed and measured here:

    from birddeck import Deck
    d = Deck("La tour Eiffel", subtitle="330 m de fer puddlé devenus le symbole de Paris", theme="corporate")
    d.cover(image="img1")
    d.big_number("330 m", "de hauteur, antennes comprises", title="Une tour de records", source=1)
    d.timeline("Deux ans de chantier", [("1887", "Premières fondations"), ("1889", "Inauguration")], source=1)
    d.chart("Un chiffre d'affaires en hausse", "column", ["T1", "T2"], {"CA (M€)": [2.1, 2.4]}, message="+12 %")
    d.closing("Ce qu'il faut retenir", ["…", "…"], call="…")
    d.save()                                   # out.pptx + deck.json (the manifest the harness reads)

Python-pptx and the standard library only (Pillow, when present, measures text with Liberation Sans, Arial's metric
twin installed on the runner). Design tokens: Bird's palettes (birds/canvas/tokens.py, checked equal by the tests),
a fixed type scale, a 0.6-inch margin, Arial. Every text is measured before it is placed: too long, it steps down
the scale, never below the floor; past that, the slide is refused with a message written for the model (``DeckError``
lists every problem of the deck at ``save``, with the slide's number and what to change). The result is a real,
editable PowerPoint: true titles, text boxes, native charts and tables, speaker notes on every slide, sources and
picture credits on the slides and at the end.
"""

from __future__ import annotations

import json
import math
import os
import re

from pptx import Presentation
from pptx.chart.data import BubbleChartData, CategoryChartData, XyChartData
from pptx.dml.color import RGBColor
from pptx.enum.chart import (
    XL_CHART_TYPE,
    XL_LABEL_POSITION,
    XL_LEGEND_POSITION,
    XL_MARKER_STYLE,
    XL_TICK_LABEL_POSITION,
)
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, MSO_AUTO_SIZE, PP_ALIGN
from pptx.oxml import parse_xml
from pptx.oxml.ns import nsdecls
from pptx.util import Emu, Inches, Pt

__all__ = ["Deck", "DeckError", "THEMES", "LAYOUTS"]
ART_VERSION = 12  # replay older native scripts in their original layout (deckcode._runnable)

# ---------------------------------------------------------------- design tokens
# Bird's deck palettes, the same values as birds/canvas/tokens.PRESETS[*]["deck"] + ["office"]["CHART"]
# (tests/test_birddeck.py checks they are equal: one Bird look whatever builds the deck)
THEMES = {
    "corporate": {"bg": "FFFFFF", "ink": "121A2E", "head": "0B1B3F", "accent": "1E5BD8", "muted": "586078",
                  "soft": "E2E9F8", "tint": "F4F6FB", "hair": "D9DEE8", "dark": "0B1B3F", "on-dark": "C9D3EA",
                  "accent2": "5BD69B", "chart": "1E5BD8,0B1B3F,0F9E7A,C27A2C,7C83F2,586078"},
    "modern": {"bg": "FFFFFF", "ink": "0F172A", "head": "111827", "accent": "0D9488", "muted": "64748B",
               "soft": "CCFBF1", "tint": "F1F5F9", "hair": "E2E8F0", "dark": "111827", "on-dark": "CBD5E1",
               "accent2": "6366F1", "chart": "0D9488,6366F1,111827,B3611F,A58418,64748B"},
    "warm": {"bg": "FFFCF8", "ink": "2B1D16", "head": "3B1F14", "accent": "C2410C", "muted": "7C6A5E",
             "soft": "FDE7D7", "tint": "F8EEE4", "hair": "EADFD3", "dark": "3B1F14", "on-dark": "F3E5D8",
             "accent2": "E8A26B", "chart": "C2410C,3B1F14,A58418,9A6B4F,4E8F57,7C6A5E"},
    "forest": {"bg": "FBFCF8", "ink": "14231B", "head": "12301F", "accent": "2E7D52", "muted": "5C6B61",
               "soft": "DDEED6", "tint": "F2F7EF", "hair": "DCE5DA", "dark": "12301F", "on-dark": "D3E6D5",
               "accent2": "C9A227", "chart": "2E7D52,12301F,5B7BB8,A58418,B3611F,5C6B61"},
    "night": {"bg": "0F1424", "ink": "E8ECF5", "head": "FFFFFF", "accent": "7FA4FF", "muted": "9AA4BC",
              "soft": "232B42", "tint": "161C2E", "hair": "2A3350", "dark": "070A14", "on-dark": "C9D3EA",
              "accent2": "A78BFA", "chart": "5B8DEF,A78BFA,5BD69B,F2B25C,7FA4EE,9AA4BC"},
    "atlas": {"bg": "F9FCFA", "ink": "152B2D", "head": "073B40", "accent": "006962", "muted": "4B6261",
              "soft": "CFEDE3", "tint": "EDF6F2", "hair": "CBDDD8", "dark": "073337", "on-dark": "C7E8DE",
              "accent2": "FF9D52", "chart": "006962,DE671C,3457A4,883859,66873E,455459"},
    "iris": {"bg": "FBFAFF", "ink": "231F3B", "head": "292055", "accent": "5D42BD", "muted": "625D76",
             "soft": "E6E1FA", "tint": "F3F0FB", "hair": "DCD6ED", "dark": "251E51", "on-dark": "E1DBFC",
             "accent2": "B5A2FF", "chart": "5D42BD,00766F,BD543D,31497E,AD497F,645D74"},
    "print": {"bg": "FFFCF3", "ink": "21201C", "head": "1B1B1A", "accent": "B6321E", "muted": "645F55",
              "soft": "F7E3D7", "tint": "F7F3E9", "hair": "DDD5C6", "dark": "1B1B1A", "on-dark": "EDE5D2",
              "accent2": "FF6847", "chart": "B6321E,272724,326477,9E7429,50644C,785A8D"},
    "rosewood": {"bg": "FFFAF8", "ink": "311E25", "head": "532237", "accent": "982753", "muted": "705562",
                 "soft": "F6DBE1", "tint": "FBF0EF", "hair": "E8D2D7", "dark": "44192C", "on-dark": "F4DBDF",
                 "accent2": "FFACBB", "chart": "982753,176D6D,B06D36,4A5798,684A65,756257"},
    "tide": {"bg": "FAFCFF", "ink": "162C45", "head": "112F67", "accent": "154FC0", "muted": "516280",
             "soft": "D7E8FE", "tint": "EDF5FB", "hair": "C8DAEB", "dark": "092B61", "on-dark": "CFE3FF",
             "accent2": "61E6C7", "chart": "154FC0,008272,AD483A,6E4BA4,B47B1A,465669"},
    "citron": {"bg": "FBFCF6", "ink": "20251F", "head": "242F24", "accent": "4C6417", "muted": "525E4C",
               "soft": "E6F3C1", "tint": "F2F6E7", "hair": "D4DFBE", "dark": "191F1C", "on-dark": "D8E6CB",
               "accent2": "D4FA58", "chart": "4C6417,275B98,B74D29,723866,0E7573,8C621C"},
    "sienna": {"bg": "FFFBF7", "ink": "35251D", "head": "592F21", "accent": "A04124", "muted": "67554D",
               "soft": "DBEDF6", "tint": "F8F1EB", "hair": "E5D5CA", "dark": "492418", "on-dark": "FFE2D0",
               "accent2": "9CDAFF", "chart": "A04124,1A6895,697732,693D79,167266,99601C"},
    "lagoon": {"bg": "F6FCFB", "ink": "102E34", "head": "073742", "accent": "006C72", "muted": "4C6264",
               "soft": "CEEFEA", "tint": "E9F7F2", "hair": "BDDAD6", "dark": "042F39", "on-dark": "BFEFE9",
               "accent2": "FF9B55", "chart": "006C72,B94916,4D4BAC,926421,994977,30794B"},
    "alpine": {"bg": "F7FAFA", "ink": "162925", "head": "14352D", "accent": "146243", "muted": "485C55",
               "soft": "D8EDE0", "tint": "EDF4EF", "hair": "C5D7D1", "dark": "0D2B26", "on-dark": "DEF1E1",
               "accent2": "9FDBFE", "chart": "146243,2368A0,B4552C,69559F,907015,9C406A"},
    "dune": {"bg": "FFFAF1", "ink": "362411", "head": "442918", "accent": "925110", "muted": "6F5843",
             "soft": "F8E5C5", "tint": "FAF0DE", "hair": "D9CDB6", "dark": "341D10", "on-dark": "F7E6C7",
             "accent2": "FFCF67", "chart": "925110,1B7577,7A4177,A93627,507328,2F5593"},
    "prism": {"bg": "FAF9FF", "ink": "17192E", "head": "211947", "accent": "4332C1", "muted": "555478",
              "soft": "DDDCFF", "tint": "F1F0FC", "hair": "D5D0ED", "dark": "1C123D", "on-dark": "E6DBFF",
              "accent2": "FB82D3", "chart": "4332C1,A72866,05796A,A2580D,0761A7,7D438E"},
    "signal": {"bg": "FFFDFA", "ink": "161920", "head": "101936", "accent": "C03016", "muted": "535866",
               "soft": "FFE1D4", "tint": "F9F0EB", "hair": "DECCC2", "dark": "101936", "on-dark": "DDE7FF",
               "accent2": "FFA06D", "chart": "C03016,1E4685,0F766F,88387C,936218,5A6924"},
    "linen": {"bg": "F8F8EE", "ink": "282A22", "head": "29392A", "accent": "475F3E", "muted": "545B50",
              "soft": "E2EAD7", "tint": "F0F1E5", "hair": "D4D8C6", "dark": "242F26", "on-dark": "DDE8CD",
              "accent2": "C5DA97", "chart": "475F3E,974C32,225D7C,895980,95670E,066F66"},
    "orchid": {"bg": "FFF9FE", "ink": "332133", "head": "401735", "accent": "8E2868", "muted": "6E5266",
               "soft": "F6DEEE", "tint": "F8EFF5", "hair": "E5D2E0", "dark": "321329", "on-dark": "FAE2F1",
               "accent2": "D9ACFF", "chart": "8E2868,1A7874,5848A1,A3541B,587223,226590"},
    "copper": {"bg": "F9FBFB", "ink": "172A2C", "head": "0C343B", "accent": "974525", "muted": "4D6264",
               "soft": "F3DFCF", "tint": "F5F0E9", "hair": "D5DCD9", "dark": "072F35", "on-dark": "CCECE7",
               "accent2": "F6B17A", "chart": "974525,146374,5650A1,8C670B,9C4167,33733D"},
}  # fmt: skip
FONT = "Arial"  # Liberation Sans on the runner is its metric twin: the render there is the render in PowerPoint
MOTIFS = {"corporate": "routes", "modern": "orbit", "forest": "waves", "night": "orbit", "warm": "arches",
          "atlas": "waves", "iris": "orbit", "print": "none", "rosewood": "arches", "tide": "waves",
          "citron": "track", "sienna": "arches", "lagoon": "horizon", "alpine": "horizon",
          "dune": "horizon", "prism": "facets", "signal": "none", "linen": "none",
          "orchid": "rosette", "copper": "engraving"}
# A literal illustration is opt-in. The colour of a deck says nothing about its subject.
MOTIF_CHOICES = ("auto", *dict.fromkeys(MOTIFS.values()), "vessel")
COVER_LAYOUTS = ("auto", "gallery", "editorial", "poster", "right")
_COVER_HELP = ('Keep the title and subtitle in Deck(). For a picture on the right, replace the custom cover '
               'including its d.photo/d.draw/d.label calls with d.cover(image="img1", layout="right"). '
               'Use image="generated" for a requested Bird illustration. Keep the remaining slides unchanged.')
W, H = 13.333, 7.5  # inches, 16:9
M = 0.6  # margin
CONTENT_TOP, CONTENT_BOTTOM = 2.0, 6.75
SCALE = {"display": 44, "title": 32, "lead": 24, "body": 18, "caption": 14}
FLOOR = 14  # body text never below this; sources and credits (meta) at 11-12
LINE = 1.2  # line height, in font sizes
LAYOUTS = ("cover", "section", "bullets", "big_number", "kpis", "two_columns", "compare", "table", "image_text",
           "timeline", "steps", "roadmap", "flow", "heatmap", "dumbbell", "chart", "quote", "closing", "custom",
           "sources")
# Capacity per page, never a limit on the number of records in the source.
PAGE_CAPACITY = {"kpis": 4, "timeline": 6, "steps": 5, "roadmap": 6, "heatmap": 6, "dumbbell": 6,
                 "compare": 6, "table": 8, "closing": 4}
MAX_CONTENT_SLIDES = 30
# A decision to make at a meeting is a real action. A bare « à définir » or a bracketed field still fails.
PLACEHOLDER = re.compile(
    r"(?i)\b(?:[àa]\s+(?:pr[ée]ciser|compl[ée]ter|chiffrer|confirmer|venir|d[ée]terminer|"
    r"d[ée]finir(?!\s+en\s+(?:s[ée]ance|r[ée]union|comit[ée]|conseil|atelier)\b))|tbd|tbc|todo|"
    r"lorem ipsum|xxx+|to be (?:defined|confirmed|completed)|n/?a)\b|\[[^\]]{0,40}\]|\?\?|^\s*(?:…|\.\.\.)\s*$")
CITATION = re.compile(r"\s?\[\d{1,2}\]")  # « … trois filières [1] »: a source number written inside the text
# a label that says nothing (live 11/12/2026, after 2: steps « Étape 1 / Objectif 2027 », « Étape 2 / Objectif 2027 »)
GENERIC = re.compile(r"(?i)^\s*(?:[ée]tape|step|phase|point|partie|part|objectif|objective|item|[ée]l[ée]ment|"
                     r"option|id[ée]e|idea)\s*\d*\s*$")
EMPTY_CELL = re.compile(r"^\s*(?:[-—–?]|n\.?\s?c\.?|nd|\.\.\.|…)?\s*$", re.I)
CHART_KINDS = {"column": XL_CHART_TYPE.COLUMN_CLUSTERED, "bar": XL_CHART_TYPE.BAR_CLUSTERED,
               "line": XL_CHART_TYPE.LINE_MARKERS, "pie": XL_CHART_TYPE.PIE, "doughnut": XL_CHART_TYPE.DOUGHNUT,
               "stacked": XL_CHART_TYPE.COLUMN_STACKED, "stacked_bar": XL_CHART_TYPE.BAR_STACKED,
               "percent_bar": XL_CHART_TYPE.BAR_STACKED_100, "percent_column": XL_CHART_TYPE.COLUMN_STACKED_100,
               "area": XL_CHART_TYPE.AREA, "stacked_area": XL_CHART_TYPE.AREA_STACKED,
               "percent_area": XL_CHART_TYPE.AREA_STACKED_100, "radar": XL_CHART_TYPE.RADAR,
               "radar_filled": XL_CHART_TYPE.RADAR_FILLED, "scatter": XL_CHART_TYPE.XY_SCATTER,
               "bubble": XL_CHART_TYPE.BUBBLE}  # fmt: skip
XY_KINDS = ("scatter", "bubble")
EXTENDED_CHARTS = set(CHART_KINDS) - {"column", "bar", "stacked", "pie", "line", "doughnut"}
WORDS = {"fr": {"source": "Source", "sources": "Sources", "credits": "Crédits des images", "photo": "Photo",
                "slide": "Diapositive", "message": "Message", "points": "Points", "takeaways": "À retenir"},
         "en": {"source": "Source", "sources": "Sources", "credits": "Picture credits", "photo": "Photo",
                "slide": "Slide", "message": "Message", "points": "Points", "takeaways": "Takeaways"}}  # fmt: skip

_FONT_FILES = {
    False: ("/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
            "/usr/share/fonts/truetype/liberation2/LiberationSans-Regular.ttf"),
    True: ("/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
           "/usr/share/fonts/truetype/liberation2/LiberationSans-Bold.ttf"),
}  # fmt: skip
_fonts: dict = {}


class DeckError(Exception):
    """What the deck's script must change, one line per problem, written for the model that wrote it."""


# ---------------------------------------------------------------- text measurement


def _font(size: float, bold: bool, serif: bool = False):
    key = (round(size * 4), bold, serif)
    if key in _fonts:
        return _fonts[key]
    font = None
    try:
        from PIL import ImageFont

        # The hosted editor must measure like the runner. Its base image has no
        # system fonts. The standalone script on a VM uses the system paths only.
        paths = _FONT_FILES[bold]
        if __name__ == "birds.canvas.birddeck":
            face = "LiberationSans-Bold.ttf" if bold else "LiberationSans-Regular.ttf"
            paths = (*paths, os.path.join(os.path.dirname(__file__), "slide_fonts", face))
        for path in paths:
            if serif:
                path = path.replace("LiberationSans", "LiberationSerif")
            if os.path.exists(path):
                font = ImageFont.truetype(path, max(1, round(size * 4)))  # 4 px per point: sub-point precision
                break
    except Exception:  # noqa: BLE001 - no Pillow / no font: the average-width estimate below
        font = None
    _fonts[key] = font
    return font


def text_width(text: str, size: float, bold: bool = False) -> float:
    """Width of ``text`` in inches at ``size`` points (Liberation Sans metrics, else an Arial average)."""
    f = _font(size, bold)
    if f is not None:
        return f.getlength(text) / 4 / 72
    return len(text) * size * (0.56 if bold else 0.52) / 72


def wrap(text: str, width: float, size: float, bold: bool = False) -> list[str]:
    """``text`` broken into lines that fit ``width`` inches (greedy, by words; a word longer than the line is cut)."""
    lines: list[str] = []
    for para in str(text).split("\n"):
        cur = ""
        for word in para.split():
            trial = f"{cur} {word}" if cur else word
            if text_width(trial, size, bold) <= width:
                cur = trial
                continue
            if cur:
                lines.append(cur)
            while text_width(word, size, bold) > width and len(word) > 1:
                cut = len(word)
                while cut > 1 and text_width(word[:cut], size, bold) > width:
                    cut -= 1
                lines.append(word[:cut])
                word = word[cut:]
            cur = word
        lines.append(cur)
    return lines


def text_height(paras: list[str], width: float, size: float, bold: bool = False, gap: float = 0.0) -> float:
    """Height in inches of ``paras`` set at ``size`` in ``width``, ``gap`` points between paragraphs."""
    n = sum(len(wrap(p, width, size, bold)) for p in paras)
    return n * size * LINE / 72 + max(0, len(paras) - 1) * gap / 72


def _balanced_width(text: str, width: float, size: float, bold: bool = True) -> float:
    """Keep short title lines balanced by changing only the box, never the editable text."""
    lines = wrap(text, width, size, bold)
    if len(lines) != 2 or "\n" in text:
        return width
    words = text.split()
    def cost(first, left, right):
        awkward = first.split()[-1].casefold() in {"à", "de", "des", "du", "en", "et", "par", "the", "of", "a", "to"}
        return abs(left - right) + (2 if awkward else 0)

    best = cost(lines[0], text_width(lines[0], size, bold), text_width(lines[1], size, bold))
    result = width
    for i in range(1, len(words)):
        if words[i - 1][-1:].isdigit() and words[i][:1].isdigit():
            continue
        first, second = " ".join(words[:i]), " ".join(words[i:])
        left, right = text_width(first, size, bold), text_width(second, size, bold)
        candidate = max(left, right) + 0.13
        score = cost(first, left, right)
        if candidate < width and score + 0.25 < best and wrap(text, candidate, size, bold) == [first, second]:
            result, best = candidate, score
    return result


def _whole_words(texts, width, height, sizes, *, bold=False):
    """Reserve a little room for differences between Office and the server's font metrics.
    A line count alone can accept a single letter wrapped onto its own line.
    """
    return next((pt for pt in sizes if all(
        all(text_width(word, pt, bold) <= width - .1 for word in text.split())
        and text_height([text], width - .1, pt, bold) <= height for text in texts)), None)


def _headline_size(title, width, height, sizes):
    """Prefer a slightly smaller heading when it saves a line. Keep manual breaks intact."""
    largest = _whole_words([title], width, height, sizes, bold=True)
    if not largest or "\n" in title:
        return largest
    lines = len(wrap(title, width - .1, largest, True))
    if lines < 3:
        return largest
    return min((size for size in sizes if .8 * largest <= size <= largest),
               key=lambda s: len(wrap(title, width - .1, s, True)))


def _words(text) -> int:
    # French spacing gives a colon, currency symbol or percent sign its own
    # token. Let text_height check their actual width instead of counting words.
    return sum(any(c.isalnum() for c in piece) for piece in str(text or "").split())


def _copy_key(text: str) -> str:
    """Compare prose without losing signs, amounts, units or internal punctuation."""
    return " ".join(str(text or "").casefold().split()).rstrip(".")


_GOTHIC = re.compile(
    r"\b(?:(?:patrimoine|art|architecture|cath[ée]drales?|[ée]glises?|rosaces?) gothiques?|"
    r"gothic (?:heritage|art|architecture|cathedrals?|church(?:es)?|rose windows?)|"
    r"vitraux (?:de|des) (?:la )?cath[ée]drales?|cathedral stained glass)\b"
)


def _subject_palette(title: str) -> str:
    """Resolve the opt-in automatic theme from the title, never from a later slide's data."""
    key = _copy_key(title)
    if ART_VERSION >= 12 and _GOTHIC.search(key):
        return "print"
    for name, subjects in (
        ("print", r"tour eiffel|eiffel tower|ch[âa]teaux?|castles?"),
        ("lagoon", r"oc[ée]ans?|mers?|littora\w*|coast\w*|seas?|maritime\w*|plages?"),
        ("orchid", r"fleurs?|flor\w*|flowers?|pollen\w*|pollini\w*|botan\w*|abeilles?|bees?"),
        ("alpine", r"for[êe]ts?|forests?|montagnes?|mountains?|alpes|climat\w*|biodivers\w*|[ée]colog\w*"),
        ("dune", r"ocres?|ochre|sable\w*|dunes?|d[ée]serts?|paysages?|cultures?|gastronom\w*"),
        ("prism", r"verre|vitraux|glass|optique|logiciels?|software|technolog\w*|num[ée]rique|innovation|cloud|ia|ai"),
        ("modern", r"jardins?|gardens?"),
        ("signal", r"affiches?|posters?|festival\w*|concerts?"),
        ("copper", r"gravure\w*|engrav\w*|patrimoine|heritage|museums?|mus[ée]es?|histoire|history|arts?"),
        ("night", r"astronom\w*|[ée]toiles?|stars?|plan[èe]tes?|planets?|cosmos|univers\w*"),
        ("citron", r"sports?|course|marathon|athl\w*|races?"),
        ("tide", r"ventes?|sales|finance\w*|budget\w*|r[ée]sultats?|trimestr\w*|quarter\w*|revenues?|croissance"),
        ("rosewood", r"cin[ée]ma|mode|fashion|couture|musique|music|op[ée]ra|jazz|th[ée][âa]tre"),
    ):
        if re.search(rf"\b(?:{subjects})\b", key):
            return name
    return "atlas"


def _single_metric(items, message):
    """A model sometimes supplies one number as both the only bullet and its takeaway.
    Keep the longer wording when it contains a qualifier. Never merge competing numbers."""
    if len(items) != 1 or not isinstance(items[0], str):
        return None
    item = items[0].strip()
    if message:
        key, other = _copy_key(item), _copy_key(message)
        if other.startswith(key + " "):
            item = message.strip()
        elif key != other and not key.startswith(other + " "):
            return None
    match = re.fullmatch(r"([+−-]?\d+(?:[ \u00a0\u202f]\d{3})*(?:[.,]\d+)?(?:\s*[%€$£])?)\s+([^\d]+)", item)
    if (match and not re.fullmatch(r"(?:19|20)\d{2}", match[1]) and _words(match[1]) <= 4
            and 0 < _words(match[2]) <= 12):
        return match.groups()
    return None


def _measurement(item):
    """Split only at existing spaces. Keep signs, grouped digits, units and scale with the figure."""
    if not isinstance(item, str) or len(item) > 180 or "\n" in item or "\r" in item:
        return None
    item = item.strip()
    match = re.match(
        r"(?:(\D{1,32}?) +)?"
        r"([+−-]?\d+(?:[ \u00a0\u202f]\d{3})*(?:[.,]\d+)?"
        r"([ \u00a0\u202f]*(?:%|[€$£]|k€|M€|m²|m³|km²|km/h|km|cm|mm|m|kg|kgCO₂e|kWh|MWh|GWh|MW|°C|"
        r"millions?|milliards?|billions?))?)(?= |$)", item)
    if not match:
        return None
    lead, value, unit = match.groups()
    detail = item[match.end():].strip()
    # Keep intervals, dates and ratios intact. A number inside prose must have an explicit unit.
    if not detail or re.match(r"(?:[–—-]|(?:à|to|and|et|ou|or|sur|out of) +[+−-]?\d)", detail, re.I):
        return None
    if not unit and (lead or re.fullmatch(r"(?:19|20)\d{2}", value) or re.search(r"\d", detail)):
        return None
    return lead or "", value, detail


def _repeats_metrics(message, items) -> bool:
    """Only collapse an exact reading of all (value, label) pairs in order."""
    if not message or not items or any(len(it) < 2 for it in items):
        return False
    pairs = [re.escape(_copy_key(f"{it[0]} {it[1]}")) for it in items]
    return bool(re.fullmatch(r"(?:, |,? (?:et|and|&) )".join(pairs), _copy_key(message)))


def _decimals(series) -> int:
    """Keep normal amounts concise without rendering distinct small rates as the same number."""
    values = {round(v, 6) for vals in series for v in vals}
    # Include zero even when absent: a nonzero measurement should not be labelled as zero.
    values.add(0)
    for places in range(7):
        if all(round(v, places) == v for v in values):
            return places
        if places >= 2 and len({round(v, places) for v in values}) == len(values):
            return places
    return 6


def _chart_spacing(categories, series, decimals, unit):
    """Approximate each numeric column and the table's equally narrow series key, in inches."""
    size = 12 if len(categories) > 9 else 14
    # Arial's digits have a common width. Measure the longest amount once.
    label = max((f"{v:,.{decimals}f} {unit}".rstrip() for vals in series.values() for v in vals), key=len)
    key = max(text_width(str(name), size) for name in series) + 0.26
    column = (W - 2 * M - 0.35) / (len(categories) + 1)
    return max(key, text_width(label, size) + 0.12) <= column, text_width(label, 14, True)


def _axis_format(kind, series, unit):
    """Show units when the table cannot fit. A tight trend may need decimals even at a high absolute value."""
    values = [value for vals in series.values() for value in vals]
    low, high = min(values), max(values)
    span = high - low if kind == "line" else max(high, 0) - min(low, 0)
    places = max(0, min(6, math.ceil(1 - math.log10(span or abs(high) or 1))))
    return "#,##0" + ("." + "0" * places if places else "") + (f' "{unit}"' if unit else "")


def _rgb(hexa: str) -> RGBColor:
    return RGBColor.from_string(str(hexa).lstrip("#").upper())


def _blend(a: str, b: str, fraction: float) -> str:
    return "".join(f"{round(x + (y - x) * fraction):02X}" for x, y in zip(_rgb(a), _rgb(b), strict=True))


def _contrast(a: str, b: str) -> float:
    """Relative luminance contrast of two sRGB colours."""
    def luminance(rgb):
        linear = [v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4 for v in (x / 255 for x in _rgb(rgb))]
        return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]

    lo, hi = sorted((luminance(a), luminance(b)))
    return (hi + 0.05) / (lo + 0.05)


def _ink_on(fill: str) -> str:
    return max(("FFFFFF", "000000"), key=lambda ink: _contrast(ink, fill))


def _legible(ink: str, background: str, ratio: float = 4.5) -> str:
    """Keep the original hue when possible. A pale brand fill may need a darker text variant."""
    if _contrast(ink, background) >= ratio:
        return ink
    target = _ink_on(background)
    for i in range(1, 21):
        candidate = _blend(ink, target, i / 20)
        if _contrast(candidate, background) >= ratio:
            return candidate
    return target


def _chart_table(chart, categories: int) -> None:
    """PowerPoint's linked data table (not exposed by python-pptx). Impress defaults
    to a white table even on a night slide, so set both background and text colours."""
    size = 1200 if categories > 9 else 1400
    node = parse_xml(
        f'<c:dTable {nsdecls("a", "c")}><c:showHorzBorder val="1"/><c:showVertBorder val="0"/>'
        '<c:showOutline val="0"/><c:showKeys val="1"/><c:spPr><a:solidFill><a:srgbClr val="FFFFFF"/>'
        '</a:solidFill><a:ln w="9000"><a:solidFill><a:srgbClr val="CDD4E1"/></a:solidFill></a:ln></c:spPr>'
        f'<c:txPr><a:bodyPr/><a:lstStyle/><a:p><a:pPr><a:defRPr sz="{size}"><a:solidFill>'
        '<a:srgbClr val="121A2E"/></a:solidFill><a:latin typeface="Arial"/></a:defRPr>'
        '</a:pPr></a:p></c:txPr></c:dTable>'
    )
    chart._chartSpace.xpath(".//c:plotArea")[0].insert_element_before(node, "c:spPr", "c:extLst")


def _slice_colors(colors, count, background):
    """Keep the original palette, then pick the most distinct remaining Bird colours."""
    result = list(dict.fromkeys(colors))
    if count <= len(result):
        return result
    pool = sorted({c for theme in THEMES.values() for c in theme["chart"].split(",")
                   if _contrast(c, background) >= 3})

    def distance(c):
        rgb = bytes.fromhex(c)
        return min(sum((a - b) ** 2 for a, b in zip(rgb, bytes.fromhex(old), strict=True)) for old in result)

    while len(result) < count:
        result.append(max(pool, key=distance))
    return result


def _ring_column(categories, values, decimals, unit):
    """Reserve a separate column when the hole cannot contain all the small values."""
    total = sum(values)
    widths = [text_width(f"{v:,.{decimals}f} {unit}".rstrip(), 14, True) for v in values]
    if sum(v < 0.06 * total for v in values) <= 4 and max(widths) <= 0.95:
        return None
    legend = max(text_width(c, 14) for c in categories)
    start = W - 2 * M - legend - max(widths) - 0.9  # include the keys and gutter
    return start, [start + w / 2 for w in widths]


def _ring_labels(chart, width: float, height: float, ink: str, side=None) -> None:
    """Keep small amounts live in the centre of a doughnut, keyed to their slices.

    Impress ignores OUTSIDE_END for doughnuts. Move only the crowded labels by an
    offset from their segment centre. A 50% hole puts the default label 3/4 of
    the way out. Allow the renderer its outer margin around the plot.
    """
    series = chart.plots[0].series[0]
    values = series.values
    total = sum(values)
    indices = range(len(values)) if side else [i for i, v in enumerate(values) if v < 0.06 * total]
    if (ART_VERSION < 8 and len(values) > 6) or not indices:
        return
    radius = 0.34 * height
    pitch = 0.32
    if side:
        # A long stack would run back over the ring. Put live values beside the
        # plot in legend order, leaving the underlying categories untouched.
        start, positions = side
        left = min(0.12, max(0.02, (start - 0.94 * height - 0.4) / width))
        pitch = 0.256  # 14 pt legend line spacing, in inches
        radius = 0.94 * height * 0.375
        area = chart._chartSpace.xpath(".//c:plotArea/c:layout")[0]
        area.append(parse_xml(
            f'<c:manualLayout {nsdecls("c")}><c:layoutTarget val="inner"/><c:xMode val="edge"/>'
            f'<c:yMode val="edge"/><c:x val="{left:.6f}"/><c:y val="0.03"/><c:w val="{.94*height/width:.6f}"/>'
            '<c:h val="0.94"/></c:manualLayout>'
        ))
        centre = left * width + 0.47 * height
    for row, i in enumerate(indices):
        angle = math.tau * (sum(values[:i]) + values[i] / 2) / total
        offset = positions[i] - centre if side else 0
        x = (offset - radius * math.sin(angle)) / width
        y = (radius * math.cos(angle) + (row - (len(indices) - 1) / 2) * pitch) / height
        label = series.points[i].data_label
        label.font.color.rgb = _rgb(ink)
        node = label._dLbl
        node.xpath("./c:showLegendKey")[0].set("val", "1")
        node.insert(1, parse_xml(
            f'<c:layout {nsdecls("c")}><c:manualLayout><c:xMode val="factor"/><c:yMode val="factor"/>'
            f'<c:x val="{x:.6f}"/><c:y val="{y:.6f}"/></c:manualLayout></c:layout>'
        ))
    for flag in chart._chartSpace.xpath(".//c:showLeaderLines"):
        flag.set("val", "0")


def _amount_columns(rows, ncol):
    """Align monetary and numeric values only when the whole column is quantitative."""
    amount = re.compile(r"[+−–-]?\s*(?:[$£€]\s*)?\d[ \u00a0\u202f\d.,]*(?:[%€$£]|[kKMGT]?(?:€|Wh?|g)|EUR|USD|GBP)?")
    return {j for j in range(1, ncol) if rows and all(amount.fullmatch(r[j].strip()) for r in rows)}


def _cell_rules(cell, row, palette):
    """Override the Office table style's heavy white grid, especially visible on dark slides."""
    props = cell._tc.get_or_add_tcPr()
    for i, edge in enumerate(("L", "R", "T", "B")):
        # Two cells share each horizontal edge. Impress uses the lower cell's top rule.
        color = palette["accent"] if (row, edge) in ((0, "B"), (1, "T")) else palette["hair"]
        fill = (f'<a:solidFill><a:srgbClr val="{color}"/></a:solidFill>'
                if edge == "B" or edge == "T" and row else "<a:noFill/>")
        props.insert(i, parse_xml(f'<a:ln{edge} {nsdecls("a")} w="11000">{fill}</a:ln{edge}>'))


def _curve(shape, points, width, colour):
    """Convert a native rectangle into an open, editable cubic path on its own 1000 × 1000 grid.
    All coordinates come from the layouts below. Only integers enter the geometry XML."""
    coords = [f'<a:pt x="{int(x)}" y="{int(y)}"/>' for x, y in points]
    segments = "".join("<a:cubicBezTo>" + "".join(coords[i:i + 3]) + "</a:cubicBezTo>"
                       for i in range(1, len(coords), 3))
    geom = parse_xml(f'<a:custGeom {nsdecls("a")}><a:avLst/><a:gdLst/><a:ahLst/><a:cxnLst/>'
                     '<a:rect l="l" t="t" r="r" b="b"/><a:pathLst><a:path w="1000" h="1000" fill="none">'
                     f'<a:moveTo>{coords[0]}</a:moveTo>{segments}</a:path></a:pathLst></a:custGeom>')
    props = shape._element.spPr
    props.replace(props.prstGeom, geom)
    shape.fill.background()
    shape.line.color.rgb = _rgb(colour)
    shape.line.width = Pt(width)
    props.ln.set("cap", "flat")


# ---------------------------------------------------------------- the deck


class Deck:
    """One presentation. ``theme``: a palette from THEMES; ``accent``: an RRGGBB colour that
    replaces the theme's accent (the person asked for one); ``lang``: fr | en (the words Bird adds: Source, Sources)."""

    def __init__(self, title: str, subtitle: str = "", theme: str = "corporate", accent: str | None = None,
                 lang: str = "fr", folder: str = ".", motif: str = "auto"):  # fmt: skip
        self.title, self.subtitle = str(title or "").strip(), str(subtitle or "").strip()
        self.lang = "en" if lang == "en" else "fr"
        self.w = WORDS[self.lang]
        self.folder = folder
        self.problems: list[str] = []
        if theme == "auto":
            theme = _subject_palette(self.title)
        if theme not in THEMES:
            self.problems.append(f"Deck: unknown theme {theme!r}; use one of {', '.join(THEMES)}")
            theme = "corporate"
        self.theme = theme
        if motif not in MOTIF_CHOICES:
            self.problems.append(f"Deck: unknown motif {motif!r}; use {', '.join(MOTIF_CHOICES)}")
        self.motif = MOTIFS[theme] if motif == "auto" else motif
        self._automatic_art = motif == "auto"
        self._city = ""
        self.c = dict(THEMES[theme])
        if accent:
            a = str(accent).lstrip("#")
            if re.fullmatch(r"[0-9A-Fa-f]{6}", a):
                self.c["accent"] = a.upper()
                self.c["chart"] = ",".join([a.upper(), *self.c["chart"].split(",")[1:]])
            else:
                self.problems.append(f"Deck: accent {accent!r} is not a colour RRGGBB")
        self.accent_ink = _legible(self.c["accent"], self.c["tint"])
        self.dark_theme = theme == "night"
        self.prs = Presentation()
        self.prs.slide_width, self.prs.slide_height = Inches(W), Inches(H)
        self.slides: list[dict] = []  # the manifest
        self.sources: dict[int, dict] = {}
        self.images: dict[str, dict] = {}
        self.cited: list[int] = []
        self.credited: list[str] = []
        self._load()
        if not self.title:
            self.problems.append("Deck: the deck has no title (Deck(title, …))")
        self._check_text("Deck", "title", self.title)
        self._check_text("Deck", "subtitle", self.subtitle)

    # ------------------------------------------------------------ files the harness put in the folder

    def _load(self) -> None:
        p = os.path.join(self.folder, "sources.json")
        if os.path.exists(p):
            try:
                for s in json.load(open(p, encoding="utf-8")):  # noqa: SIM115
                    self.sources[int(s["n"])] = {"title": str(s.get("title") or ""), "url": str(s.get("url") or "")}
            except (ValueError, KeyError, TypeError):
                pass
        p = os.path.join(self.folder, "images.json")
        if os.path.exists(p):
            try:
                for m in json.load(open(p, encoding="utf-8")):  # noqa: SIM115
                    f = os.path.join(self.folder, os.path.basename(str(m["file"])))
                    if os.path.exists(f):
                        self.images[str(m["id"])] = {**m, "path": f}
            except (ValueError, KeyError, TypeError):
                pass

    def source(self, n: int, title: str, url: str = "") -> int:
        """Add a source the deck cites (a page your tools read: its title and https address); returns its number."""
        n = int(n)
        if url and not str(url).startswith(("https://", "http://")):
            self.problems.append(f"source {n}: {url!r} is not a web address")
            url = ""
        self.sources[n] = {"title": str(title)[:160], "url": str(url)[:300]}
        return n

    # ------------------------------------------------------------ checks

    def _where(self, layout: str) -> str:
        return f"slide {len(self.slides) + 1} ({layout})"

    def _check_text(self, where: str, what: str, text) -> None:
        t = str(text or "")
        # ---- agent vs Qwen Code (live 11/12/2026, J4 after 2): « trois filières [1] » was refused 3 times as a
        # placeholder, with « cite its source » for the fix: a numbered citation is no placeholder, the error says
        # where a citation goes
        cites = [c.strip() for c in CITATION.findall(t)]
        if cites:
            self.problems.append(f"{where}: {what} « {t[:60]} » cites {cites[0]} inside the text: remove it and pass "
                                 f"source={cites[0].strip('[]')} to the slide (its source line)")  # fmt: skip
            t = CITATION.sub("", t)
        # ---- end agent vs Qwen Code
        if missing := PLACEHOLDER.search(t):
            # agent vs Qwen Code (J4, 11/12/2026): « write the real fact » made the model drop « à confirmer » and
            # keep an unchecked « 100 % »: only keep supported facts, otherwise the item or the slide goes.
            # After 1: the same kpis title « À compléter… » sent 3 times, no deck: the way out is said in full
            # The marker can be far beyond the item prefix shown in a tool error.
            self.problems.append(f"{where}: {what} « {t[:42]} » contains a placeholder « {missing.group().strip()} ». "
                                 "Use only facts supported by the user's data or a tool result (cite the source). "
                                 "For a decision, state the action instead of a missing value. Otherwise drop the item "
                                 "or replace the slide. Never turn an unchecked figure into a certain one")  # fmt: skip
        if GENERIC.match(t):
            self.problems.append(f"{where}: {what} « {t.strip()} » says nothing: name the real step, part or goal "
                                 "(or drop the slide if the facts are missing)")  # fmt: skip

    def _distinct(self, where: str, texts) -> None:
        """Items of one slide must differ: the same text twice is padding."""
        seen = [str(t).strip().lower() for t in texts if str(t or "").strip()]
        twice = sorted({t for t in seen if seen.count(t) > 1})
        if twice:
            self.problems.append(f"{where}: « {twice[0][:50]} » is written twice: each item says something of its "
                                 "own; keep fewer items")  # fmt: skip

    def _cite(self, where: str, source) -> list[str]:
        """The source line(s) of a slide: numbers from sources.json / d.source(), or a short text (« Vos chiffres »)."""
        out = []
        for s in source if isinstance(source, (list, tuple)) else [source] if source not in (None, "") else []:
            if isinstance(s, bool):
                continue
            if isinstance(s, int) or (isinstance(s, str) and s.strip().isdigit()):
                n = int(s)
                if n not in self.sources:
                    known = ", ".join(str(k) for k in sorted(self.sources)) or "none"
                    self.problems.append(f"{where}: source {n} is unknown (sources: {known}). Use the number of "
                                         "a page you read that supports this fact, or drop the claim. Never invent a URL.")
                    continue
                if n not in self.cited:
                    self.cited.append(n)
                out.append(f"[{n}] {self.sources[n]['title']}")
            else:
                out.append(str(s)[:120])
        return out

    def _image(self, where: str, image) -> dict | None:
        if image in (None, ""):
            return None
        m = self.images.get(str(image))
        if m is None:
            if image == "generated":
                self.problems.append(f"{where}: no generated picture is available. Use generate_image first "
                                     "or ask for the missing picture. Do not substitute an unrelated image.")
                return None
            known = ", ".join(sorted(self.images)) or "none in this deck"
            self.problems.append(f"{where}: image {image!r} is unknown: use an id of images.json ({known}) or "
                                 "remove image=; never a file name of your own")  # fmt: skip
            return None
        if image not in self.credited:
            self.credited.append(str(image))
        # A revision can replace the file without refreshing dimensions in images.json.
        from PIL import Image

        with Image.open(m["path"]) as actual:
            return {**m, "ratio": actual.width / actual.height}

    # ------------------------------------------------------------ drawing primitives

    def _new(self, layout: str, title: str, notes, source=None, kicker: str = "", bg: str = "") -> dict:
        where = self._where(layout)
        self._check_text(where, "title", title)
        if not str(title or "").strip():
            self.problems.append(f"{where}: the slide needs a title (a short sentence that says its point)")
        slide = self.prs.slides.add_slide(self.prs.slide_layouts[5])  # « Title Only »: a real title (outline)
        entry = {"n": len(self.slides) + 1, "layout": layout, "title": str(title or ""), "boxes": [], "images": [],
                 "sources": [], "charts": 0, "tables": 0, "notes": "", "_slide": slide, "_where": where,
                 "_notes": notes, "_source": source, "_kicker": kicker}  # fmt: skip
        self.slides.append(entry)
        self._fill(slide, 0, 0, W, H, self.c[bg or "bg"], entry, role="background")
        return entry

    def _fill(self, slide, x, y, w, h, color, entry=None, shape=MSO_SHAPE.RECTANGLE, role="panel"):
        sp = slide.shapes.add_shape(shape, Inches(x), Inches(y), Inches(w), Inches(h))
        sp.fill.solid()
        sp.fill.fore_color.rgb = _rgb(color)
        sp.line.fill.background()
        sp.shadow.inherit = False
        style = sp._element.find("{http://schemas.openxmlformats.org/presentationml/2006/main}style")
        if style is not None:  # the default shape style's theme effect (a shadow in LibreOffice): a flat panel
            sp._element.remove(style)
        if role in ("background", "page"):  # behind everything, the slide's title included
            tree = slide.shapes._spTree
            tree.remove(sp._element)
            tree.insert(2 if role == "background" else 3, sp._element)
        if entry is not None:
            entry["boxes"].append({"role": role, "x": x, "y": y, "w": w, "h": h})
        return sp

    def _silhouette(self, group, frame, path, color):
        """A closed PowerPoint path: straight or cubic segments in a local 1000-unit square."""
        sp = self._fill(group, *frame, color)
        parts = []
        for i, segment in enumerate(path):
            kind = "moveTo" if i == 0 else "lnTo" if len(segment) == 2 else "cubicBezTo"
            points = "".join(f'<a:pt x="{int(u)}" y="{int(v)}"/>' for u, v in zip(segment[::2], segment[1::2], strict=True))
            parts.append(f'<a:{kind}>{points}</a:{kind}>')
        geom = parse_xml(f'<a:custGeom {nsdecls("a")}><a:avLst/><a:gdLst/><a:ahLst/><a:cxnLst/>'
                         '<a:rect l="l" t="t" r="r" b="b"/><a:pathLst><a:path w="1000" h="1000">'
                         + "".join(parts) + '<a:close/></a:path></a:pathLst></a:custGeom>')
        sp._element.spPr.replace(sp._element.spPr.prstGeom, geom)

    def _landscape(self, group, x, y, w, h):
        """A low panoramic frieze. All the layers are independently editable, including the sun."""
        frame = x, y, w, h
        c = self.c
        sky = c["bg"]
        size = min(w * .25, h * .7)
        self._fill(group, x + w * .76 - size / 2, y + h * .04, size, size, c["accent2"], shape=MSO_SHAPE.OVAL)
        if self.theme == "alpine":
            profiles = [
                [(0, 620), (143, 305), (183, 368), (294, 170), (498, 470), (636, 120), (861, 550), (1000, 133)],
                [(0, 360), (132, 500), (181, 470), (430, 830), (622, 501), (726, 613), (890, 344), (1000, 458)],
                [(0, 760), (348, 440), (451, 600), (519, 566), (741, 790), (1000, 560)],
                [(0, 587), (268, 794), (317, 770), (510, 990), (742, 844), (1000, 678)],
            ]
        elif self.theme == "dune":
            profiles = [
                [(0, 295), (214, 947, 357, 91, 556, 421), (704, 640, 827, 152, 1000, 329)],
                [(0, 610), (281, 175, 328, 860, 670, 482), (788, 330, 886, 738, 1000, 636)],
                [(0, 691), (283, 1000, 678, 116, 1000, 599)],
                [(0, 477), (176, 530, 463, 1000, 675, 854), (818, 804, 896, 760, 1000, 811)],
            ]
        else:
            profiles = [
                [(0, 240), (227, 611, 392, 171, 610, 398), (841, 640, 902, 374, 1000, 311)],
                [(0, 610), (376, 5, 644, 803, 1000, 452)],
                [(0, 468), (291, 907, 529, 416, 740, 711), (850, 824, 901, 666, 1000, 554)],
                [(0, 831), (316, 542, 441, 1000, 711, 824), (824, 788, 902, 774, 1000, 895)],
            ]
        a = _legible(c["accent"], sky, 3)
        colors = (_blend(a, sky, .63), _blend(a, sky, .31), a, c["dark"])
        for path, color in zip(profiles, colors, strict=True):
            self._silhouette(group, frame, [*path, (1000, 1000), (0, 1000)], color)

    def _plate(self, group, x, y, w, h):
        """Native cut paper, folded petals or line engraving. Keep the work square in any frame."""
        side = min(w, h) * .93
        left, top = x + (w - side) / 2, y + (h - side) / 2
        frame = left, top, side, side
        a, b = self.c["accent"], self.c["accent2"]
        if self.motif == "facets":
            # A folded strip in a hexagonal grid. Every facet can be recoloured.
            for u, v, k in ((500, 48, .1), (306, 385, .45), (694, 385, .8)):
                p, q = (u, v), (u - 190, v + 109)
                r, s = (u, v + 218), (u + 190, v + 109)
                t, z, j = (u - 190, v + 327), (u, v + 436), (u + 190, v + 327)
                light = _blend(b, "FFFFFF", k)
                ink = _blend(a, b, k)
                shade = _blend(self.c["dark"], a, k)
                for geom, fill in (((q, p, s, r), light), ((q, r, z), ink), ((q, z, t), shade),
                                   ((r, s, j), b), ((r, j, z), _blend(ink, b, .4))):
                    self._silhouette(group, frame, geom, fill)
            return
        if self.motif == "rosette":
            for j in range(16):
                angle = math.tau * j / 16
                def point(u, v, angle=angle):
                    return 500 + u * math.cos(angle) - v * math.sin(angle), 500 + u * math.sin(angle) + v * math.cos(angle)
                stem, tip = point(52, 0), point(455, 0)
                color = _blend(a, b, .23 + .38 * (1 + math.cos(angle + 1)))
                self._silhouette(group, frame, [stem, (*point(218, -21), *point(327, -141), *tip),
                                                (*point(328, 105), *point(169, 82), *stem)], color)
            return
        for i in range(23):
            angle = math.pi * i / 23
            path = []
            for j in range(13):
                t = j * math.tau / 12
                u, v = 461 * math.cos(t), 212 * math.sin(t)
                path.append((500 + u * math.cos(angle) - v * math.sin(angle),
                             500 + u * math.sin(angle) + v * math.cos(angle)))
            tone = _blend(a, b, .35 + .65 * i / 22)
            _curve(self._fill(group, *frame, tone), path, 1.4, tone)

    def _motif(self, entry, x, y, w, h):
        """One removable group of native paths. The title and all factual copy stay outside its bounds."""
        group = entry["_slide"].shapes.add_group_shape()
        group.name = f"Bird · {self.motif}"
        entry["boxes"].append({"role": "motif", "x": x, "y": y, "w": w, "h": h})
        a, b = self.c["accent"], self.c["accent2"]
        light = self.c["on-dark"]

        def line(points, stroke, color):
            shape = self._fill(group, x, y, w, h, color)
            _curve(shape, points, stroke * w / 5.5, color)

        if self.motif == "horizon":
            self._landscape(group, x, y, w, h)
        elif self.motif in ("facets", "engraving", "rosette"):
            self._plate(group, x, y, w, h)
        elif self.motif == "track":
            # A bend in a running track, with one continuous lane picked out in lime.
            for i in range(9):
                r = 430 - 39 * i
                v = round(r * w / h)
                u, t = 500 - r, 500 + r
                line([(u, 1000), (u, 850), (u, 640), (u, 460),
                      (u, 460 - v * 0.552), (500 - r * 0.552, 460 - v), (500, 460 - v),
                      (500 + r * 0.552, 460 - v), (t, 460 - v * 0.552), (t, 460),
                      (t, 590), (t, 705), (t, 805 - i * 19)],
                     10 if i == 3 else 3, b if i == 3 else _blend(a, light, i / 12))
        elif self.motif == "vessel":
            # Horizontal sections of a vase. Each ring is a single editable path.
            radii = [210, 192, 175, 167, 162, 166, 190, 245, 308, 351, 379, 395,
                     401, 397, 385, 365, 338, 306, 269, 231, 195, 176, 184]
            for i, r in enumerate(radii):
                cy = 177 + i * 29
                line([(465 - r, cy), (465 - r, cy - 54), (465 + r, cy - 54), (465 + r, cy),
                      (465 + r, cy + 54), (465 - r, cy + 54), (465 - r, cy)],
                     5 if i == 0 else 2.3, _blend(b, a, i / len(radii)))
        elif self.motif == "routes":
            # Continuous ribbons meet at a single interchange, like a schematic transit map.
            line([(690, 0), (690, 410), (170, 270), (170, 615), (170, 805), (555, 830), (555, 1000)], 64, a)
            line([(1000, 175), (830, 175), (660, 240), (660, 420), (660, 650), (280, 610), (280, 1000)], 15, light)
            line([(280, 0), (280, 285), (755, 215), (755, 540), (755, 720), (835, 800), (1000, 800)], 31, b)
            for u, v, color in [(170, 615, a), (755, 540, b)]:
                for radius, ink in ((0.082, color), (0.046, self.c["dark"]), (0.023, "FFFFFF")):
                    r = w * radius
                    self._fill(group, x + w * u / 1000 - r, y + h * v / 1000 - r, r * 2, r * 2, ink,
                               shape=MSO_SHAPE.OVAL)
        elif self.motif == "arches":
            for i in range(7):
                edge, top = 60 + 58 * i, 80 + 71 * i
                line([(edge, 1000), (edge, top + 400), (edge, top), (525, top),
                      (1050 - edge, top), (1050 - edge, top + 400), (1050 - edge, 1000)],
                     13, _blend(a, b, i / 6))
        elif self.motif == "waves":
            for i in range(20):
                line([(100 + 33 * i, 1000), (100 + 33 * i, 640), (990 - 22 * i, 590), (990 - 22 * i, 0)],
                     3.5, _blend(a, b, i / 19))
        elif self.motif == "orbit":
            for i in range(13):
                v = i * 40
                line([(520, 96), (1040 - v, 96), (1040 - v, 910), (520, 910),
                      (v, 910), (v, 96), (520, 96)], 3.5, _blend(a, b, i / 12))

    def _text(self, entry, x, y, w, h, paras, sizes, color=None, bold=False, align="l", anchor="t", role="body",
              italic=False, gap=0.0, floor=None, shape=None):  # fmt: skip
        """A text box sized to its place: the first size of ``sizes`` that fits ``w`` × ``h``; else the slide's
        problem. ``paras``: a string or a list of paragraphs; a paragraph may be [(text, bold), …] runs."""
        paras = [paras] if isinstance(paras, (str, tuple)) else list(paras)
        flat = [p if isinstance(p, str) else " ".join(t for t, _ in p) if isinstance(p, list) else str(p[0])
                for p in paras]  # fmt: skip
        chosen = None
        for s in sizes:
            if text_height(flat, w, s, bold, gap * s) <= h + 0.01:
                chosen = s
                break
        if chosen is None:
            chosen = sizes[-1]
            tip = ("Use a few words for d.cover(kicker=...), keeping the title, image and layout. Move detail to notes=."
                   if role == "kicker" and entry["layout"] == "cover" else
                   "Widen it or continue the text on the next slide.")
            self.problems.append(f"{entry['_where']}: the {role} text in a {w:.2f} × {h:.2f} inch box does not fit even at "
                                 f"{chosen} pt. {tip}")  # fmt: skip
        if floor is not None and chosen < floor:
            chosen = floor
        if bold and align == "l" and (role == "message" or role in ("title", "label") and chosen >= 34):
            w = _balanced_width(flat[0], w, chosen)
        face = FONT
        if (ART_VERSION >= 9 and entry["layout"] in ("cover", "bullets") and role in ("title", "label")
                and (self.theme in ("linen", "print", "orchid", "rosewood", "dune", "sienna")
                     or entry.get("illustration") == "still-life")):
            # Keep each line within the measured Arial envelope. No installed metric
            # twin or wider serif glyphs: retain the original measured face.
            metric = _font(chosen, bold, serif=True)
            if metric and all(metric.getlength(line) / 288 <= w - .05
                              for text in flat for line in wrap(text, w, chosen, bold)):
                face = "Times New Roman"
        if entry.get("_custom") and role in ("text", "credit"):
            color = self._custom_ink(entry, x, y, w, h, color or self.c["ink"], role, bold or chosen >= 18)
        tb = shape or entry["_slide"].shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
        if shape is not None:
            tb.left, tb.top, tb.width, tb.height = Inches(x), Inches(y), Inches(w), Inches(h)
        tf = tb.text_frame
        tf.word_wrap = True
        tf.auto_size = MSO_AUTO_SIZE.NONE
        tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
        tf.vertical_anchor = {"t": MSO_ANCHOR.TOP, "m": MSO_ANCHOR.MIDDLE, "b": MSO_ANCHOR.BOTTOM}[anchor]
        for i, p in enumerate(paras):
            para = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
            para.alignment = {"l": PP_ALIGN.LEFT, "c": PP_ALIGN.CENTER, "r": PP_ALIGN.RIGHT}[align]
            para.line_spacing = Pt(round(chosen * LINE, 1))  # exact: the measured height is the rendered one
            if i and gap:
                para.space_before = Pt(gap * chosen)
            runs = p if isinstance(p, list) else [(p, bold)] if isinstance(p, str) else [(str(p[0]), bool(p[1]))]
            if i == 0 and shape is not None:
                for r in list(para.runs):
                    r._r.getparent().remove(r._r)
            for text, b in runs:
                r = para.add_run()
                r.text = str(text)
                f = r.font
                f.name, f.size, f.bold, f.italic = face, Pt(chosen), bool(b), italic
                f.color.rgb = _rgb(color or self.c["ink"])
        entry["boxes"].append({"role": role, "x": round(x, 3), "y": round(y, 3), "w": round(w, 3), "h": round(h, 3),
                               "pt": chosen, "text": " / ".join(flat) if role == "text" else " / ".join(flat)[:200]})  # fmt: skip
        return tb

    def _title(self, entry, title, x=M, y=0.75, w=W - 2 * M, h=1.0, color=None, sizes=(34, 32, 28), align="l",
               anchor="b"):  # fmt: skip
        """The slide's real title placeholder, moved and styled (screen readers and the outline read it)."""
        ph = entry["_slide"].shapes.title
        self._text(entry, x, y, w, h, str(title), sizes, color or self.c["head"], True, align, anchor, role="title",
                   shape=ph)  # fmt: skip

    def _kicker(self, entry, text, x=M, y=0.45, color=None):
        if text:
            self._text(entry, x, y, W - 2 * M, 0.3, str(text).upper(), (14, 12), color or self.accent_ink, True,
                       role="kicker")  # fmt: skip

    def _picture(self, entry, m, x, y, w, h, *, caption_below=True, crop=None):
        """Fit the entire picture in its slot, including screenshot edges, chart axes and logo lettering.

        Read the embedded file, not just the optional dimensions in images.json. Keep the original media
        and its credit separately editable. Never place a caption over busy or unknown image colours.
        """
        caption = str(m.get("credit") or "")
        if caption and caption_below and w <= M:
            self.problems.append(f"{entry['_where']}: widen the picture slot to fit its credit")
            return None
        caption_h = text_height([caption], w - M, 10) + 0.06 if caption and caption_below else 0
        available = h - (caption_h + 0.12 if caption_h else 0)
        if available <= 0:
            self.problems.append(f"{entry['_where']}: enlarge the picture slot to fit its credit")
            return None
        ph = min(available, w / m["ratio"]) if crop is None else available
        pw = ph * m["ratio"] if crop is None else w
        px = x + (w - pw) / 2
        py = y + (available - ph) / 2
        pic = entry["_slide"].shapes.add_picture(m["path"], Inches(px), Inches(py), Inches(pw), Inches(ph))
        if crop is not None:
            # DrawingML stores fractions of the original media. PowerPoint's
            # crop tool can reveal it again, including after a later edit.
            dx = max(0, 1 - (pw / ph) / m["ratio"])
            dy = max(0, 1 - m["ratio"] / (pw / ph))
            pic.crop_left, pic.crop_right = dx * crop[0], dx * (1 - crop[0])
            pic.crop_top, pic.crop_bottom = dy * crop[1], dy * (1 - crop[1])
        if m.get("alt"):
            pic._element.nvPicPr.cNvPr.set("descr", str(m["alt"])[:250])
        entry["images"].append({"id": m["id"], "credit": caption})
        entry["boxes"].append({"role": "image", "x": px, "y": py, "w": pw, "h": ph})
        if caption_h:
            color = self.c["on-dark"] if entry.get("_dark") else self.c["muted"]
            self._text(entry, x + M / 2, py + ph + 0.12, w - M, caption_h, caption, (10,), color,
                       align="c", role="credit")
        return pic

    def _panorama(self, e, m, kicker, subtitle):
        """A wide photograph can span the whole cover with speaker text in two columns underneath."""
        height = W / m["ratio"]
        if height > 5.45 or height < 3.2:
            return False
        # The credit stays in the dark area, away from the image. Let a long headline use a side layout.
        caption = str(m.get("credit") or "")
        cap_h = text_height([caption], W - 2 * M, 10) + 0.1 if caption else 0
        top = height + 0.22
        room = H - top - cap_h - 0.18
        title_y = top + (0.38 if kicker else 0)
        tw = 7.5 if subtitle else W - 2 * M
        if (text_height([self.title], tw, 36, True) > room - (title_y - top)
                or (subtitle and text_height([subtitle], W - 3 * M - tw, 18) > room)
                or (kicker and text_width(str(kicker).upper(), 14, True) > tw)):
            return False
        self._picture(e, m, 0, 0, W, height, caption_below=False)
        if caption:
            self._text(e, M, H - cap_h - 0.1, W - 2 * M, cap_h, caption, (10,), self.c["on-dark"], role="credit")
        if kicker:
            self._text(e, M, top, tw, 0.32, str(kicker).upper(), (14,), self.c["on-dark"], True, role="kicker")
        self._title(e, self.title, M, title_y, tw, room - (title_y - top), "FFFFFF", (56, 50, 44, 40, 36), anchor="m")
        if subtitle:
            self._text(e, tw + 2 * M, top, W - 3 * M - tw, room, subtitle, (24, 22, 20, 18),
                       self.c["on-dark"], anchor="m", role="subtitle")
        return True

    def _photo_cover(self, e, m, kicker, subtitle, *, right=False):
        """Give a portrait the full height of the page and let a landscape claim more width.
        Fit the copy to the space left by the photograph, including its credit. No crop or overlay."""
        credit = str(m.get("credit") or "")
        kicker = str(kicker or "").upper()
        for minimum in (4.25, 5.2, 6.6):
            pw = min(H * m["ratio"], W - 2 * M - minimum)
            tw = W - 2 * M - pw
            cap_h = text_height([credit], tw, 10) + 0.06 if credit else 0
            # Retain previously successful automatic layouts. A two-line kicker is also
            # allowed on an explicit right-side cover or if even the last template would fail.
            kicker_h, kicker_sizes = .36, (16, 14)
            if kicker and text_width(kicker, 14, True) > tw:
                if not (right or text_width(kicker, 14, True) > 6.6):
                    continue
                kicker_h = .60
                chosen = _whole_words([kicker], tw, kicker_h, kicker_sizes, bold=True)
                if not chosen:
                    continue
                kicker_sizes = (chosen,)
            kh = kicker_h + .19 if kicker else 0
            sh = min(1.7, text_height([subtitle], tw, 25)) if subtitle else 0
            if subtitle and text_height([subtitle], tw, 20) > sh:
                continue
            # Use two or three well-sized lines for a headline. Never divide the name of the subject.
            sizes = (88, 78, 70, 64, 58, 52, 48, 42, 38, 36)
            max_h = min(3.55, H - 2 * M - cap_h - kh - sh - (0.35 if sh else 0))
            pt = next((pt for pt in sizes if text_height([self.title], tw, pt, True) <= max_h
                       and all(text_width(word, pt, True) <= tw for word in self.title.split())), None)
            if not pt:
                continue
            th = text_height([self.title], tw, pt, True)
            top = (H - cap_h - th - kh - sh - (0.35 if sh else 0)) / 2
            self._picture(e, m, W - pw, 0, pw, H, caption_below=False)
            if credit:
                self._text(e, M, H - cap_h - 0.22, tw, cap_h, credit, (10,), self.c["on-dark"], role="credit")
            if kicker:
                self._text(e, M, top, tw, kicker_h, kicker, kicker_sizes, self.c["accent2"], True, role="kicker")
            self._title(e, self.title, M, top + kh, tw, th, "FFFFFF", (pt,), anchor="m")
            if subtitle:
                self._text(e, M, top + kh + th + 0.35, tw, sh, subtitle, (25, 22, 20),
                           self.c["on-dark"], role="subtitle")
            return True
        return False

    def _items(self, entry, items, x, y, w, h, sizes=(22, 20, 18), marker=True, color=None, head_color=None,
               center=False, ruled=False):  # fmt: skip
        """A short list, one shape per item, spread evenly over ``h`` (a few items never crowd the top)."""
        where = entry["_where"]
        rows = []
        for it in items:
            head, text = (it[0], it[1]) if isinstance(it, (tuple, list)) and len(it) == 2 else ("", it)
            self._check_text(where, "item", f"{head} {text}")
            rows.append((str(head or ""), str(text or "")))
        if not rows:
            return
        self._distinct(where, [b for _a, b in rows if b])
        ind = 0.38 if marker else 0
        tw = w - ind

        def para(h_, t_):
            return [(h_ + (" — " if t_ else ""), True), (t_, False)] if h_ else t_

        flat = [f"{a} — {b}" if a else b for a, b in rows]
        size = next((s for s in sizes if text_height(flat, tw, s, False, 0.9 * s) <= h), sizes[-1])
        heights = [text_height([f], tw, size) for f in flat]
        free = h - sum(heights)
        step = min(0.7 if center else 0.5, max(0.12, free / max(1, len(rows))))
        if sum(heights) + step * (len(rows) - 1) > h + 0.01:
            self.problems.append(f"{where}: the items do not fit at {sizes[-1]} pt. Widen the list or continue "
                                 "it on another slide.")  # fmt: skip
        used = sum(heights) + step * (len(rows) - 1)
        cy = y + (max(0.0, (h - used) / 2) if center else 0.0)  # a few points sit in the middle of their place
        for i, ((hd, tx), hh) in enumerate(zip(rows, heights, strict=True)):
            if ruled and i:
                self._fill(entry["_slide"], x, cy - step / 2, w, 0.015, self.c["hair"], entry, role="rule")
            if marker:
                self._fill(entry["_slide"], x, cy + size * 0.38 / 72, 0.14, 0.14, self.c["accent"], entry,
                           role="marker")  # fmt: skip
            self._text(entry, x + ind, cy, tw, hh + 0.02, [para(hd, tx)], (size,), color or self.c["ink"],
                       role="item")  # fmt: skip
            cy += hh + step

    def _source_line(self, cites, width=None):
        prefix = f"{self.w['source']} : " if self.lang == "fr" else f"{self.w['source']}: "
        full = prefix + " · ".join(cites)
        if width is None or ("\n" not in full and text_width(full, 10) <= width - .1):
            return full
        # Keep *all* page numbers when titles compete for one line. The notes retain full attributions.
        tags = [re.sub(r"^(\[\d+\]) .*", r"\1", " ".join(cite.split())) for cite in cites]
        short = prefix + " · ".join(tags)
        if short != full and text_width(short, 10) <= width - .1:
            return short
        if len(tags) > 1:
            return prefix + ("voir les notes" if self.lang == "fr" else "see notes")
        return wrap(short, width - .3, 10)[0].rstrip() + "…"

    def _footer(self, entry) -> None:
        cites = entry.pop("_cites", None)
        if cites is None:
            cites = self._cite(entry["_where"], entry["_source"])
        entry["sources"] = cites
        dark = entry.get("_dark")
        color = self.c["on-dark"] if dark else self.c["muted"]
        if cites:
            fx = entry.get("_fx", M)
            width = W - M - fx - .8
            line = self._source_line(cites, width)
            if line != self._source_line(cites):
                entry["_short_refs"] = True
            self._text(entry, fx, 6.98, width, 0.28, line, (11, 10), color,
                       role="source")  # fmt: skip
        if entry["layout"] != "cover":
            self._text(entry, W - M - 0.6, 6.98, 0.6, 0.28, str(entry["n"]), (11,), color, align="r", role="number")

    # ------------------------------------------------------------ the layouts

    def _catalogue_cover(self, e, m, kicker, subtitle):
        """A plate opposite its caption and title, on paper. Keep full image bounds."""
        if (self.theme not in ("linen", "orchid", "rosewood", "print", "dune", "sienna") or
                m.get("kind") == "chart" or not .55 <= m["ratio"] <= 1.4):
            return False
        label = str(kicker or "").upper()
        image_w = min(6.7, max(4.15, (H - 2 * M) * m["ratio"]))
        x = image_w + 2 * M
        tw = W - M - x
        pt = _headline_size(self.title, tw, 3.24, range(75, 38, -2))
        sub = _whole_words([subtitle], tw, 1.55, (26, 24, 22, 20))
        cap = str(m.get("credit") or "")
        if (not pt or not sub or text_width(label, 15, True) > tw - .1 or
                cap and not _whole_words([cap], image_w - M, .75, (10,))):
            return False
        th = text_height([self.title], tw - .1, pt, True) + .08
        sh = text_height([subtitle], tw - .1, sub) + .08 if subtitle else 0
        y = (H - th - sh - (.42 if subtitle else 0) - (.55 if label else 0)) / 2
        e["_dark"] = False
        self._fill(e["_slide"], 0, 0, W, H, self.c["bg"], e, role="page")
        self._picture(e, m, M, M, image_w, H - 2 * M)
        self._fill(e["_slide"], x - .5 * M, M, .018, H - 2 * M, self.c["hair"], e, role="rule")
        if label:
            self._text(e, x, y, tw, .36, label, (15,), self.accent_ink, True, role="kicker")
            y += .55
        self._title(e, self.title, x, y, tw, th, sizes=(pt,), anchor="m")
        if subtitle:
            self._text(e, x, y + th + .42, tw, sh, subtitle, (sub,), self.c["ink"], role="subtitle")
        return True

    def _place_setting(self, e, x, y, w, h, pasta):
        """An editable table setting, drawn entirely in the slide's own palette."""
        side = min(w, h) * .96
        frame = x + (w - side) / 2, y + (h - side) / 2, side, side
        group = e["_slide"].shapes.add_group_shape()
        group.name = "Bird · still-life"
        e["illustration"] = "still-life"
        e["boxes"].append(dict(zip(("x", "y", "w", "h"), frame, strict=True), role="motif"))
        c = self.c
        paper, edge, clay, glaze = c["bg"], c["accent"], c["accent2"], c["tint"]

        def paint(path, fill):
            self._silhouette(group, frame, path, fill)

        def disc(u, v, r, fill):
            k = .5523 * r
            paint([(u, v-r), (u+k, v-r, u+r, v-k, u+r, v), (u+r, v+k, u+k, v+r, u, v+r),
                   (u-k, v+r, u-r, v+k, u-r, v), (u-r, v-k, u-k, v-r, u, v-r)], fill)

        for radius, color in ((393, paper), (377, edge), (370, paper), (310, clay), (305, glaze)):
            disc(500, 500, radius, color)
        # Cutlery and the inner rim share the same coordinate system as the plate.
        paint([(15, 225), (31, 370), (44, 370), (52, 225), (61, 370), (74, 370),
               (90, 225), (104, 498, 67, 353, 65, 497), (76, 787, 28, 787, 39, 497),
               (37, 353, 0, 498, 15, 225)], clay)
        paint([(954, 228), (915, 238, 901, 442, 916, 498), (945, 500),
               (930, 820, 987, 820, 972, 500), (971, 228)], clay)
        if pasta:
            # Folded sheets. Turn each square independently, keeping its central filling round.
            for u, v, angle in ((388, 398, -.28), (635, 440, .4), (475, 637, .19)):
                def at(dx, dy, u=u, v=v, a=angle):
                    return u + dx * math.cos(a) - dy * math.sin(a), v + dx * math.sin(a) + dy * math.cos(a)
                path = [at(-105, -105)]
                for dx, dy in ((1, 0), (0, 1), (-1, 0), (0, -1)):
                    for step in (0, 105):
                        def point(k, height, dx=dx, dy=dy, s=step, at=at):
                            return at((s+k-105)*dx + height*dy, (s+k-105)*dy - height*dx)
                        path.append((*point(18, 82), *point(87, 128), *point(105, 105)))
                paint(path, clay)
                disc(u, v, 74, _blend(edge, clay, .5))
                disc(u-4, v-5, 71, _blend(clay, "FFFFFF", .45))
        # Leaves on a single stem. Never infer an ingredient list from the decoration.
        def leaf(u, v, a, b):
            paint([(u, v), (u-.4*b, v+.4*a, u+.6*a-.2*b, v+.6*b+.2*a, u+a, v+b),
                   (u+.6*a+.3*b, v+.6*b-.3*a, u+.4*b, v-.4*a, u, v)], c["chart"].split(",")[-2])
        if pasta:
            leaf(504, 515, -135, -22)
            leaf(506, 509, 57, -133)
            leaf(510, 519, 94, 61)
        else:
            for i in range(4):
                u, v = 379 + 65*i, 635 - 80*i
                leaf(u, v, -35, -186)
                leaf(u, v, 177, -10)
            paint([(337, 697), (656, 310), (355, 698)], edge)

    def _rose_window(self, e, x, y, w, h):
        """A symbolic rose window. Twelve lancets and concentric leads, all native shapes."""
        side = min(w, h)
        frame = x + (w - side) / 2, y + (h - side) / 2, side, side
        group = e["_slide"].shapes.add_group_shape()
        group.name = "Bird · rosette"
        e["illustration"] = "rose-window"
        e["boxes"].append(dict(zip(("x", "y", "w", "h"), frame, strict=True), role="motif"))
        c = self.c
        ink, paper = c["dark"], c["bg"]
        blue, amber = c["chart"].split(",")[2:4]
        glass = [_blend(blue, paper, .39), c["accent2"], _blend(amber, paper, .41), _blend(blue, paper, .09)]

        def disc(r, color):
            k = .5523 * r
            self._silhouette(group, frame, [(500, 500-r), (500+k, 500-r, 500+r, 500-k, 500+r, 500),
                                            (500+r, 500+k, 500+k, 500+r, 500, 500+r),
                                            (500-k, 500+r, 500-r, 500+k, 500-r, 500),
                                            (500-r, 500-k, 500-k, 500-r, 500, 500-r)], color)

        for r, color in [(477, glass[2]), (470, ink), (453, glass[0]), (450, ink)]:
            disc(r, color)
        for i in range(12):
            angle = i * math.tau / 12
            def p(u, v, angle=angle):
                return 500 + u * math.cos(angle) - v * math.sin(angle), 500 + u * math.sin(angle) + v * math.cos(angle)
            # Pairs of cusps flank a narrow central mullion, in the dark of the page.
            self._silhouette(group, frame, [
                p(119, -6), p(138, -27), p(282, -60), (*p(335, -101), *p(379, -77), *p(373, -52)),
                (*p(409, -45), *p(421, -22), *p(439, 0)), (*p(421, 22), *p(409, 45), *p(373, 52)),
                (*p(379, 77), *p(335, 101), *p(282, 60)), p(138, 27), p(119, 6), p(367, 0)
            ], glass[i % len(glass)])
        for r, color in [(112, glass[2]), (104, ink), (86, c["accent"]), (52, paper)]:
            disc(r, color)

    def _gallery_cover(self, e, m, kicker, subtitle, *, food=None, tracery=False):
        """A mounted print and a suspended title. Fit the copy before framing the artwork."""
        label = str(kicker or "").upper()
        cap = str(m.get("credit") or "") if m else ""
        if not m and not food and not tracery and self.motif == "none":
            return self._frontispiece(e, kicker, subtitle, layout="editorial")
        for art_w in (5.95, 5.2, 4.55):
            x = art_w + M * 2
            width = W - M - x
            pt = _headline_size(self.title, width, 3.65, range(110 if food else 82, 37, -2))
            sub = _whole_words([subtitle], width, 1.48, (25, 23, 21, 19))
            if (pt and sub and text_width(label, 15, True) <= width - .1 and
                    (not cap or _whole_words([cap], art_w - M, .75, (10,)))):
                break
        else:
            return False
        # Keep an article with its noun when a small reduction avoids a headline
        # split such as “Les” on the first line and “cèdres” on the second.
        if ART_VERSION >= 10 and re.match(r"^(?:le|la|les|une?|des|the|an?) +\S+$", self.title, re.I):
            pt = next((s for s in range(pt, 43, -2) if text_width(self.title, s, True) < width - .1), pt)
        slide, c = e["_slide"], self.c
        e["_dark"] = False
        self._fill(slide, 0, 0, W, H, c["bg"], e, role="page")
        if m:
            self._picture(e, m, M, M, art_w, H - 2 * M)
        else:
            self._fill(slide, M, M, art_w, H - 2 * M, c["dark"], e, role="panel")
            if tracery:
                self._rose_window(e, M, M, art_w, H - 2 * M)
            elif not food or not self._automatic_art:
                self._motif(e, M, M, art_w, H - 2 * M)
            if food:
                self._place_setting(e, M, M, art_w, H - 2 * M, food == "pasta")
        if label:
            self._text(e, x, M, width, .36, label, (15,), self.accent_ink, True, role="kicker")
        # Two fine rules on the caption side leave the artwork and its credit untouched.
        upper = 1.16 if label else M
        lower = H - M - (1.66 if subtitle else 0)
        self._fill(slide, x, upper, width, .018, c["head"], e, role="rule")
        self._title(e, self.title, x, upper + .1, width, lower - upper - .2, sizes=(pt,), anchor="m")
        self._fill(slide, x, lower, width, .018, c["head"], e, role="rule")
        if subtitle:
            self._text(e, x, lower + .18, width, 1.48, subtitle, (sub,), c["ink"], role="subtitle")
        return True

    def _frontispiece(self, e, kicker, subtitle, layout="auto"):
        """Compose to the material rather than resizing one side-by-side master.

        Decide the entire fit before adding a single shape. A long word, a long
        credit or an explicit art choice must always have a safe fallback.
        """
        title, label = self.title, str(kicker or "").upper()
        width = W - 2 * M
        c, slide = self.c, e["_slide"]
        if layout == "auto" and self.motif == "horizon":
            # Make room for a third headline line by lowering the horizon,
            # without changing line spacing or typing manual breaks into the title.
            pt = _headline_size(title, width, 2.64, range(82, 41, -2))
            sub = _whole_words([subtitle], width, 1.05, (28, 26, 24, 22, 20))
            if not pt or not sub or text_width(label, 15, True) > width - .1:
                return False
            th = text_height([title], width - .1, pt, True) + .05
            sh = text_height([subtitle], width - .1, sub) + .05 if subtitle else 0
            start = .95 if label else .52
            horizon = max(3.2, start + th + sh + (.4 if subtitle else .2))
            top = start + (horizon - start - th - sh - (.24 if subtitle else 0)) / 2
            e["_dark"] = False
            self._fill(slide, 0, 0, W, H, c["bg"], e, role="page")
            if label:
                self._text(e, M, .44, width, .32, label, (15,), self.accent_ink, True, align="c", role="kicker")
            self._title(e, title, M, top, width, th, c["head"], (pt,), align="c", anchor="m")
            if subtitle:
                self._text(e, M, top + th + .24, width, sh, subtitle, (sub,), c["ink"], align="c", role="subtitle")
            self._motif(e, 0, horizon, W, H - horizon)
            return True
        if layout in ("editorial", "poster") or self.motif == "none" and self.theme in ("signal", "linen", "print"):
            # Newsprint masthead. A poster uses a solid field instead of a box
            # around each element. The press mark carries no invented issue number.
            poster = layout == "poster" or layout == "auto" and self.theme == "signal"
            page = c["accent"] if poster else c["bg"]
            ink = _ink_on(page) if poster else c["head"]
            accent = ink if poster else self.accent_ink
            sub_width = width * .74 if subtitle else width
            pt = _headline_size(title, width, 3.38 if subtitle else 4.76, range(106, 39, -2))
            sub = _whole_words([subtitle], sub_width, 1.44, (31, 28, 26, 24, 22, 20))
            if not pt or not sub or text_width(label, 16, True) > width - 1.1:
                return False
            self._fill(slide, 0, 0, W, H, page, e, role="page")
            self._fill(slide, M, .54, .33, .33, accent, e, shape=MSO_SHAPE.OVAL, role="rule")
            if label:
                self._text(e, M + .6, .5, width - .6, .38, label, (16,), accent, True, role="kicker")
            self._fill(slide, M, 1.1, width, .05 if poster else .023, ink, e, role="rule")
            baseline = 5.08 if subtitle else 6.7
            self._title(e, title, M, 1.3, width, baseline - 1.53, ink, (pt,), anchor="m")
            self._fill(slide, M, baseline, width, .035, ink, e, role="rule")
            if subtitle:
                self._fill(slide, M, baseline + .33, 1.45, .11, accent, e, role="rule")
                self._text(e, W - M - sub_width, baseline + .23, sub_width, 1.55,
                           subtitle, (sub,), ink, align="r", role="subtitle")
            return True
        if self.motif in ("rosette", "facets", "engraving") or (
                self._automatic_art and self.theme in ("night", "iris")):
            # Frontispiece on the left. Typeset the headline as a block anchored
            # above a short baseline. Preserve negative space around the illustration.
            for tw in (5.95, 6.65, 7.6):
                pt = _headline_size(title, tw, 3.22, range(74, 37, -2))
                sub = _whole_words([subtitle], tw, 1.68, (26, 24, 22, 20))
                if pt and sub and text_width(label, 15, True) <= tw - .1:
                    break
            else:
                return False
            x = W - M - tw
            th = text_height([title], tw - .1, pt, True) + .08
            sh = text_height([subtitle], tw - .1, sub) + .08 if subtitle else 0
            y = (H - th - sh - (.54 if subtitle else 0) - (.54 if label else 0)) / 2
            self._motif(e, .24, .45, x - .68, H - .9)
            if label:
                self._text(e, x, y, tw, .36, label, (15,), _legible(c["accent2"], c["dark"]), True, role="kicker")
                y += .54
            self._title(e, title, x, y, tw, th, "FFFFFF", (pt,), anchor="m")
            if subtitle:
                self._fill(slide, x, y + th + .23, .95, .045, c["accent2"], e, role="rule")
                self._text(e, x, y + th + .54, tw, sh, subtitle, (sub,), c["on-dark"], role="subtitle")
            return True
        return False

    def _quays(self, e, frame):
        """A low bank of roofs, bridge and water, entirely below the text."""
        x, y, w, h = frame
        group = e["_slide"].shapes.add_group_shape()
        group.name = "Bird · quays"
        e["boxes"].append({"role": "motif", "x": x, "y": y, "w": w, "h": h})
        c = self.c
        sky, ink = c["bg"], c["dark"]
        blue = c["chart"].split(",")[2]
        mist = _blend(c["accent2"], sky, .58)
        water, stone = _blend(blue, sky, .24), _blend(blue, ink, .42)
        self._silhouette(group, frame, [(0, 128), (220, 516, 384, 83, 636, 270), (808, 408, 870, 86, 1000, 60),
                                        (1000, 1000), (0, 1000)], mist)
        if self._city == "chateau":
            for j in range(3):
                k = 95 + j * 310
                self._silhouette(group, frame, [(k-95, 520), (k-105, 290, k+28, -32, k+71, 281),
                                                (k+147, 195, k+210, 319, k+240, 508)],
                                 _blend(blue, sky, .48))
        else:
            far, near = [], []
            for i in range(28):
                u, v = 18 + 35 * i, 186 + (i*37 % 97)
                far.append([(u, v), (u, 460)])
                for dx in (0, 15):
                    near.append([(u + dx, v + 122), (u + dx, 500)])
            self._strokes(group, frame, far, _blend(c["accent"], sky, .53), w * 2.29)
            self._strokes(group, frame, near, _blend(c["accent"], sky, .23), w * 1.59)
            self._strokes(group, frame, [[(u+6, v-41), (u+6, v+51)] for (u, v), _ in far[1::3]],
                          _blend(c["accent"], sky, .53), w * .34)
        self._silhouette(group, frame, [(0, 500), (1000, 500), (1000, 1000), (0, 1000)], water)
        self._silhouette(group, frame, [(0, 364), (162, 628, 292, 342, 578, 464),
                                        (760, 572, 956, 268, 1000, 320), (1000, 535), (0, 535)], stone)
        # One continuous bridge with open arches. Perspective is evoked through receding ripples.
        for start in range(0, 1000, 250):
            path = [(start, 477), (start + 250, 477), (start + 250, 748)]
            for j in range(2):
                end = start + 250 - j * 125
                path.extend([(end-7, 748), (end-16, 496, end-109, 496, end-118, 748)])
            self._silhouette(group, frame, [*path, (start, 748)], ink)
        self._strokes(group, frame, [[(0, 444), (1000, 444)]], ink, h * 1.2)
        self._strokes(group, frame, [[(i, 436), (i, 488)] for i in range(5, 1000, 10)], ink, h * .54)
        for tone, start in ((c["on-dark"], 0), (stone, 1)):
            self._strokes(group, frame, [[(j, v), (j + 25 + i % 45, v)]
                                         for i in range(start, 54, 2)
                                         for j, v in [((i*177) % 924, 779 + (i*97) % 213)]], tone, h * 1.46)
        self._silhouette(group, frame, [(0, 617), (58, 768, 155, 813, 251, 833), (384, 1000), (0, 1000)], ink)
        self._silhouette(group, frame, [(554, 1000), (793, 912, 917, 824, 1000, 704), (1000, 1000)], stone)

    def _elevation(self, e, frame):
        """Poster illustration, with no synthetic facts or labels. Each colour is editable."""
        x, y, w, h = frame
        group = e["_slide"].shapes.add_group_shape()
        group.name = f"Bird · {self._city}"
        e["boxes"].append({"role": "motif", "x": x, "y": y, "w": w, "h": h})
        c = self.c
        ink = c["head"]
        size = min(w * .77, h * .67)
        self._fill(group, x + .56*w - size/2, y + h * .215, size, size, c["accent2"], shape=MSO_SHAPE.OVAL)
        if self._city == "chateau":
            self._silhouette(group, frame, [(180, 640), (800, 640), (800, 1000), (180, 1000)], c["hair"])
            self._silhouette(group, frame, [(162, 656), (297, 406), (685, 406), (825, 656)], ink)
            for u, top, r in [(182, 365, 72), (685, 137, 79), (829, 407, 60), (377, 264, 94)]:
                self._silhouette(group, frame, [(u-r, top+255), (u+r, top+255), (u+r, 1000), (u-r, 1000)],
                                 c["on-dark"])
                self._silhouette(group, frame, [(u, top+255), (u+r, top+255), (u+r, 1000), (u+39, 1000)],
                                 c["muted"])
                self._silhouette(group, frame, [(u-r-16, top+255), (u, top), (u+r+16, top+255)], ink)
            self._strokes(group, frame, [[(u, v), (u, v+55)] for u, v0 in
                                         [(157, 684), (342, 568), (659, 476), (809, 730), (532, 705)]
                                         for v in range(v0, 934, 142)], ink, w * 1.35)
            self._strokes(group, frame, [[(685, 155), (685, 88)]], ink, w * .32)
            self._silhouette(group, frame, [(685, 88), (761, 107), (685, 124)], c["accent"])
            return

        # A lattice elevation. Double chords, crossed braces, lower arch and the three decks.
        levels = [(142, 17, 7), (233, 21, 8), (327, 27, 11), (402, 33, 14), (468, 41, 18),
                  (526, 50, 23), (579, 60, 29), (628, 71, 36), (677, 85, 45), (734, 104, 57),
                  (787, 125, 71), (837, 147, 86), (884, 170, 104), (936, 199, 125), (991, 234, 151)]
        edges, braces = [], []
        for sign in (-1, 1):
            for edge in (1, 2):
                edges.append([(500 + sign * row[edge], row[0]) for row in levels])
            for (v, a, b), (z, f, g) in zip(levels[:-1], levels[1:], strict=True):
                braces.extend([[(500 + sign*a, v), (500 + sign*g, z)],
                               [(500 + sign*b, v), (500 + sign*f, z)], [(500 + sign*f, z), (500 + sign*g, z)]])
        for r in (148, 157):
            edges.append([(500 + i, 996 - r * .78 * math.sqrt(1 - (i/160)**2)) for i in range(-150, 151, 6)])
        self._strokes(group, frame, braces, ink, h * .33)
        self._strokes(group, frame, edges, ink, h * .64)
        self._strokes(group, frame, [[(500, 22), (500, 142)], [(481, 114), (519, 114)],
                                     [(462, 143), (538, 143)]], ink, h * .51)
        self._strokes(group, frame, [[(500, 87), (500, 143)]], ink, h * 1.31)
        ledges = [(142, 31), (675, 100), (831, 161)]
        self._strokes(group, frame, [[(500-r, v), (500+r, v)] for v, r in ledges], ink, h * 1.58)
        self._strokes(group, frame, [[(500-r, v-19), (500+r, v-19)] for v, r in ledges], ink, h * .31)
        self._strokes(group, frame, [[(i, v-19), (i, v)] for v, r in ledges
                                     for i in range(503-r, 500+r, 12)], ink, h * .25)

    def _city_cover(self, e, kicker, subtitle, *, legacy_city=False):
        """Full-bleed skyline, with a clear rectangle for live title, kicker and subtitle."""
        if not self._automatic_art or self.theme not in ("print", "linen", "corporate", "modern", "warm", "atlas"):
            return False
        subject = _copy_key(self.title)
        if not legacy_city and ART_VERSION >= 12:
            if _GOTHIC.search(subject):
                return self._gallery_cover(e, None, kicker, subtitle, tracery=True)
            # The headline can be an editorial hook. Only trust a named building at
            # the start of the subtitle, never a comparison or an incidental mention.
            building = r"(?:tour eiffel|eiffel tower|ch[âa]teaux?|castles?)\b"
            if (not re.search(r"\b" + building, subject)
                    and re.match(r"^(?:(?:la|les?|un|une|the) )?" + building, _copy_key(subtitle))):
                subject = _copy_key(subtitle)
            if re.search(r"\b(?:ch[âa]teaux? (?:d['’]eau|de (?:cartes|sable))|sand castles?)\b", subject):
                return False
        if re.search(r"\b(?:tour eiffel|eiffel tower)\b", subject):
            city = "eiffel"
        elif re.search(r"\b(?:ch[âa]teaux?|castles?)\b", subject):
            city = "chateau"
        else:
            return False
        label = str(kicker or "").upper()
        w = 7.18
        pt = _headline_size(self.title, w, 2.83, range(94, 37, -2))
        sub = _whole_words([subtitle], w - .45, 1.52, (28, 26, 24, 22, 20))
        if not legacy_city and ART_VERSION >= 12 and not sub:
            sub = _whole_words([subtitle], w - .45, 1.86, (22, 20, 19, 18))
        if not pt or not sub or text_width(label, 15, True) > w - .10:
            return False
        # A one-line name gives the illustrated poster a wide, quiet margin.
        pt = next((p for p in range(pt, 57, -2) if text_width(self.title, p, True) < w - .12), pt)
        th = text_height([self.title], w - .10, pt, True) + .08
        sh = text_height([subtitle], w - .55, sub) + .08 if subtitle else 0
        room = 5.5 - sh - (.27 if subtitle else 0) - (.54 if label else 0)
        if not legacy_city and ART_VERSION >= 12 and room - th < .52:
            pt = _headline_size(self.title, w, room - .60, range(pt - 2, 37, -2))
            if not pt:
                return False
            th = text_height([self.title], w - .10, pt, True) + .08
        y = (room - th) / 2
        if y < .26:
            return False
        self._city = e["illustration"] = city
        e["_dark"] = False
        self._fill(e["_slide"], 0, 0, W, H, self.c["bg"], e, role="page")
        self._quays(e, (0, 5.30, W, H-5.30))
        self._elevation(e, (7.99, .27, 5.04, 6.08))
        left = .77
        if label:
            self._text(e, left, y, w, .36, label, (15,), self.accent_ink, True, role="kicker")
            y += .54
        self._title(e, self.title, left, y, w, th, sizes=(pt,), anchor="m")
        if subtitle:
            self._text(e, left, y + th + .27, w-.45, sh, subtitle, (sub,), self.c["ink"], role="subtitle")
        return True

    def _automatic_cover(self, e, kicker, subtitle):
        """New files only. Choose an opening by subject and headline scale, without changing the theme."""
        if ART_VERSION >= 11 and self._city_cover(e, kicker, subtitle):
            return True
        brief = _copy_key(f"{self.title} {subtitle} {kicker}")
        if self._automatic_art or self.motif == "arches":
            pasta = re.search(r"\b(?:raviol[io]s?|tortellini|pâtes? farcies?|stuffed pasta)\b", brief)
            if pasta or re.search(r"\b(?:cuisines?|culinaires?|gastronom\w*|culinary|recipes?|cooking)\b", brief):
                return self._gallery_cover(e, None, kicker, subtitle, food="pasta" if pasta else "menu")
        if not self._automatic_art:
            # Preserve a requested drawing even if the model supplied the default layout.
            return self.motif == "arches" and bool(subtitle) and self._gallery_cover(e, None, kicker, subtitle)
        if self.theme not in ("corporate", "modern", "forest", "warm", "atlas", "rosewood", "tide", "sienna", "citron"):
            return False  # panoramas, frontispieces and type specimens have their own compositions
        short = text_width(self.title, 56, True) < 6.3
        if re.search(r"\b(?:festival|concert|exposition d.art|exhibition|vernissage|lancement|launch)\b", brief):
            return self._frontispiece(e, kicker, subtitle, "poster")
        # A short subtitle with no eyebrow belongs directly beneath its title.
        if (_words(self.title) >= 7 and (kicker or not subtitle)) or _words(subtitle) >= 18:
            return self._frontispiece(e, kicker, subtitle, "editorial")
        if short and (self.theme in ("warm", "rosewood", "sienna", "tide", "forest") or (subtitle and kicker) or
                      re.search(r"\b(?:rapport|bilan|report|budget|stratégie|strategy|résultats|results)\b", brief)):
            return self._gallery_cover(e, None, kicker, subtitle)
        return False

    def _opening(self, e, kicker, subtitle):
        """Fit type first, lending the art column's space to long titles when necessary."""
        label = str(kicker or "").upper()
        widths = (6.7, 7.5, 8.25, W - 2*M) if self.motif != "none" else (W - 2*M,)
        for width in widths:
            title_size = _headline_size(self.title, width, 2.85, range(84, 37, -2))
            sub_size = _whole_words([subtitle], width, 1.65, (26, 24, 22, 20))
            if title_size and sub_size and text_width(label, 15, True) <= width - .1:
                break
        else:
            return False  # use the existing full slide fit for denser copy
        inset = width + 2*M
        paper = self._automatic_art and not self.dark_theme and self.motif != "none" and width < W - 2*M
        if paper:
            self._fill(e["_slide"], 0, 0, inset, H, self.c["bg"], e, role="page")
        title_ink = self.c["head"] if paper else "FFFFFF"
        detail_ink = self.c["ink"] if paper else self.c["on-dark"]
        accent = self.accent_ink if paper else _legible(self.c["accent2"], self.c["dark"])
        if label:
            self._text(e, M, .68, width, .34, label, (15,), accent, True, role="kicker")
        th = text_height([self.title], width, title_size, True)
        sh = text_height([subtitle], width, sub_size) if subtitle else 0
        y = (H - th - sh - (.38 if subtitle else 0)) / 2 + (.16 if label else 0)
        self._title(e, self.title, M, y, width, th + .06, title_ink, (title_size,), anchor="t")
        if subtitle:
            sw = _balanced_width(subtitle, width, sub_size, False)
            self._text(e, M, y + th + .38, sw, sh + .06, subtitle, (sub_size,), detail_ink, role="subtitle")
        if width < W - 2*M:
            self._motif(e, inset, 0, W - inset, H)
        return True

    def cover(self, image: str | None = None, kicker: str = "", notes: str | None = None, source=None, *,
              layout: str = "auto") -> None:
        """The title slide: the deck's title and subtitle in the selected palette; ``image`` (an id of images.json)
        sits above or beside the title; ``kicker``: one short line above the title (an event, a date, a team).
        Layout: auto, gallery (image or motif), editorial (paper), poster (accent), right (whole image at right).
        Images take precedence over typographic layouts. Dense text falls back to a safe fit."""
        e = self._new("cover", self.title, notes, kicker=kicker, bg="dark")
        if layout not in COVER_LAYOUTS:
            self.problems.append(f"{e['_where']}: unknown cover layout {layout!r}; use {', '.join(COVER_LAYOUTS)}")
        # A photograph can use the full width or height. Keep the factual source in
        # the notes and source index, and the picture credit beside the photograph.
        e["sources"] = self._cite(e["_where"], source)
        e["_dark"] = True
        # A description of the format and the audience already named above the title
        # adds no information. Retain the original metadata and all substantive subtitles.
        subtitle = self.subtitle
        audience = re.fullmatch(r"(?:(?:diapositive de )?présentation pour (?:une? |la |le |les )?"
                                r"|(?:presentation|title slide|slide deck) for (?:an? |the )?)(.+)",
                                _copy_key(subtitle))
        if _copy_key(subtitle) == _copy_key(self.title) or (audience and audience[1] == _copy_key(kicker)):
            subtitle = ""
        s = e["_slide"]
        m = self._image(e["_where"], image)
        if layout == "right" and not image:
            self.problems.append('Deck: layout="right" needs an image. ' + _COVER_HELP)
        if ART_VERSION >= 10 and not m and layout == "auto" and self._automatic_cover(e, kicker, subtitle):
            return
        if layout == "gallery" and self._gallery_cover(e, m, kicker, subtitle):
            return
        if ART_VERSION >= 9 and m and layout != "right" and self._catalogue_cover(e, m, kicker, subtitle):
            return
        if not m and layout in ("editorial", "poster") and self._frontispiece(e, kicker, subtitle, layout):
            return
        if ART_VERSION >= 9 and not m and self._frontispiece(e, kicker, subtitle):
            return
        if ART_VERSION >= 6 and not m and self._opening(e, kicker, subtitle):
            return
        art = (not m and self.motif != "none" and text_height([self.title], 7.15, 36, True) <= 2.6
               and text_height([subtitle], 7.15, 20) <= 1.6)
        tw = 6.6 if m else 7.15 if art else W - 2 * M
        if m:
            if layout != "right" and self._panorama(e, m, kicker, subtitle):
                return
            if (ART_VERSION >= 2 and m.get("kind") != "chart"
                    and self._photo_cover(e, m, kicker, subtitle, right=layout == "right")):
                return
            # Give a short heading more room for its illustration without squeezing a longer subtitle.
            if (m["ratio"] > 1 and text_height([self.title], 5.1, 40, True) <= 2.6
                    and (not subtitle or text_height([subtitle], 5.1, 20) <= 1.6)
                    and (not kicker or text_width(str(kicker).upper(), 14, True) <= 5.1)):
                tw = 5.1
            self._picture(e, m, 2 * M + tw, 0.15, W - (2 * M + tw), H - 0.3)
        sizes = (60, 54, 48, 44, 40, 36)
        if not subtitle and not m:
            sizes = (76, 68, *sizes)
        size = next((z for z in sizes if text_height([self.title], tw, z, True) <= 2.6), sizes[-1])
        th = min(2.6, text_height([self.title], tw, size, True))
        sub = text_height([subtitle], tw, 26) if subtitle else 0.0
        top = max(0.7, (H - (0.85 + th + (0.35 + min(1.6, sub) if sub else 0))) / 2 - 0.1)  # the block centred
        if kicker:
            self._text(e, M, top, tw, 0.4, str(kicker).upper(), (16, 14), self.c["on-dark"], True, role="kicker")
        self._fill(s, M, top + 0.55, 1.1, 0.09, self.c["accent2"], e, role="rule")
        self._title(e, self.title, M, top + 0.85, tw, th + 0.1, "FFFFFF", sizes, anchor="t")
        if subtitle:  # right under the title, whatever its number of lines
            y = top + 0.85 + th + 0.4
            self._text(e, M, y, tw, min(1.7, 6.7 - y), subtitle, (26, 24, 22, 20), self.c["on-dark"],
                       role="subtitle")  # fmt: skip
        if art:
            self._motif(e, 7.85, 0, W - 7.85, H)

    def section(self, title: str, number: int | str | None = None, subtitle: str = "", notes: str | None = None,
                source=None):
        """A divider before a part of the deck: a big number and the part's title on the accent's tint."""
        e = self._new("section", title, notes, bg="tint")
        e["sources"] = self._cite(e["_where"], source)
        s = e["_slide"]
        self._fill(s, 0, 0, 0.35, H, self.c["accent"], e, role="band")
        if number not in (None, ""):
            self._text(e, M + 0.5, 1.5, 4, 1.6, f"{int(number):02d}" if str(number).isdigit() else str(number),
                       (96, 80), self.accent_ink, True, role="number-big")  # fmt: skip
        self._title(e, title, M + 0.5, 3.2, W - 2 * M - 1, 1.6, None, (44, 40, 36), anchor="t")
        if subtitle:
            self._check_text(e["_where"], "subtitle", subtitle)
            self._text(e, M + 0.5, 4.9, 9.5, 1.0, subtitle, (22, 20), self.c["muted"], role="subtitle")

    def _strokes(self, group, frame, segments, colour, weight):
        # One editable freeform for each pen weight, rather than a shape for every hatch.
        shape = self._fill(group, *frame, colour)
        paths = []
        for line in segments:
            for i, (u, v) in enumerate(line):
                op = "lnTo" if i else "moveTo"
                paths.append(f'<a:{op}><a:pt x="{int(u)}" y="{int(v)}"/></a:{op}>')
        props = shape._element.spPr
        props.replace(props.prstGeom, parse_xml(
            f'<a:custGeom {nsdecls("a")}><a:avLst/><a:gdLst/><a:ahLst/><a:cxnLst/>'
            '<a:rect l="l" t="t" r="r" b="b"/><a:pathLst><a:path w="1000" h="1000" fill="none">'
            + "".join(paths) + '</a:path></a:pathLst></a:custGeom>'))
        shape.fill.background()
        shape.line.color.rgb, shape.line.width = _rgb(colour), Pt(weight)

    def _dimension_art(self, e, x, y, side):
        """One removable native drawing. Decorative only: no inferred labels or scales."""
        group = e["_slide"].shapes.add_group_shape()
        group.name = "Bird · Dimensions"
        e["boxes"].append({"role": "motif", "x": x, "y": y, "w": side, "h": side})
        ink, accent = self.c["on-dark"], self.c["accent2"]
        faint = _blend(self.c["dark"], ink, 0.26)

        def strokes(segments, colour, weight):
            self._strokes(group, (x, y, side, side), segments, colour, weight * side / 4)

        # The same projection guides frame the generic axonometric view and a named landmark.
        strokes([[(i, 55), (i, 945)] for i in range(100, 901, 100)] +
                [[(50, i), (950, i)] for i in range(100, 901, 100)], faint, 0.42)
        self._fill(group, x + side * .17, y + side * .13, side * .45, side * .45,
                   _blend(self.c["accent"], self.c["dark"], 0.26), shape=MSO_SHAPE.OVAL)
        if re.search(r"\b(?:tour eiffel|eiffel tower)\b", self.title + " " + e["title"], re.I):
            # Elevation: a tapering lattice, three decks and the lower arch.
            levels = [(162, 16, 5), (305, 22, 8), (440, 34, 13), (560, 55, 24), (623, 73, 35),
                      (698, 100, 55), (760, 131, 77), (832, 176, 113), (900, 228, 155)]
            frame, lattice = [[(500, 48), (500, 138)], [(70, 900), (930, 900)]], []
            for sign in (-1, 1):
                for edge in (1, 2):
                    frame.append([(500 + sign * row[edge], row[0]) for row in levels])
                for (v, a, b), (w, c, d) in zip(levels[:-1], levels[1:], strict=True):
                    lattice.extend([[(500 + sign*a, v), (500 + sign*d, w)],
                                    [(500 + sign*b, v), (500 + sign*c, w)],
                                    [(500 + sign*c, w), (500 + sign*d, w)]])
            frame.append([(500 + i, 900 - 106 * math.sqrt(1 - (i/155)**2)) for i in range(-155, 156, 5)])
            strokes(lattice, ink, 0.95)
            strokes(frame, "FFFFFF", 1.8)
            strokes([[(500 - w, v), (500 + w, v)] for v, w in [(152, 31), (623, 91), (760, 150)]], accent, 5)
        else:
            # An abstract dimension sketch, never an invented picture of a specific building.
            ring = [(205, 295), (516, 146), (800, 285), (489, 434), (205, 295)]
            strokes([[(u, v+dy) for u, v in ring] for dy in (0, 460)] +
                    [[(u, v), (u, v+460)] for u, v in ring[:4]], ink, 1.6)
            strokes([[(205, 295+v), (489, 434+v), (800, 285+v)] for v in range(46, 460, 46)], ink, 0.6)
            strokes([ring, [(489, 434), (489, 894)]], accent, 2.6)
        strokes([[(105, 100), (105, 900)], [(85, 120), (125, 80)], [(85, 920), (125, 880)],
                 [(95, 100), (195, 100)], [(95, 900), (195, 900)]], accent, 1.45)

    def _dimensions(self, e, items):
        """A narrow title page plus a measured register for two to four spatial dimensions."""
        if (self.motif == "none" and not self._city) or not 2 <= len(items) <= 4:
            return False
        parts = [_measurement(item) for item in items]
        if not all(p and p[0] and re.search(r"(?:[cmk]?m|k?m²|m³)$", p[1]) for p in parts):
            return False
        title, kicker = e["title"], str(e["_kicker"] or "").upper()
        panel = 5.35
        width = panel - 2*M
        pt = next((pt for pt in (38, 36, 34, 32, 30) if text_height([title], width, pt, True) <= 1.94 and
                   all(text_width(word, pt, True) <= width - .05 for word in title.split())), None)
        if pt is None or text_width(kicker, 14, True) > width:
            return False
        x, pitch = panel + M, 6.35 / len(items)
        e["_cites"] = self._cite(e["_where"], e["_source"])
        if e["_cites"] and text_width(self._source_line(e["_cites"]), 10) > W - M - x - .9:
            return False
        for display in (64, 58, 52, 48, 44, 40, 36):
            if display * LINE / 72 + .52 > pitch:
                continue
            measure = max(max(text_width(v, display, True), text_width(a, 18, True)) for a, v, _ in parts) + .13
            caption = W - M - x - measure - .26
            size = next((s for s in (24, 22, 20, 18) if caption >= 2.25 and all(
                text_height([t], caption-.08, s) <= min(1.3, pitch-.2) and
                all(text_width(word, s) <= caption-.08 for word in t.split()) for _, _, t in parts)), None)
            if size:
                break
        else:
            return False
        self._fill(e["_slide"], 0, 0, panel, H, self.c["dark"], e, role="page")
        if kicker:
            self._text(e, M, .45, width, .32, kicker, (14,), _legible(self.c["accent2"], self.c["dark"]),
                       True, role="kicker")
        self._title(e, title, M, .95 if kicker else .55, width, 1.95, "FFFFFF", (pt,), anchor="t")
        self._dimension_art(e, .45, 2.97, 4.45)
        for i, (label, value, detail) in enumerate(parts):
            y = .37 + i * pitch
            if i:
                self._fill(e["_slide"], x, y, W - M - x, .012, self.c["hair"], e, role="rule")
            vh = display * LINE / 72
            top = y + (pitch - vh - .35) / 2
            self._text(e, x, top, measure, .33, label, (18,), self.c["head"], True, role="label")
            self._text(e, x, top + .35, measure, vh, value, (display,), self.accent_ink, True, role="value")
            self._text(e, W - M - caption, y, caption, pitch, detail, (size,), self.c["ink"], anchor="m", role="detail")
        e["_fx"] = x
        return True

    def _measure_lines(self, e, parts):
        """For phrases with a lead-in, align labels, figures and qualifiers to a shared grid."""
        width = W - 2 * M
        step = (CONTENT_BOTTOM - CONTENT_TOP) / len(parts)
        gap = 0.3
        for size in (26, 24, 22, 20, 18):
            label = max(text_width(a, size, True) for a, _, _ in parts) + 0.1
            if label > 0.32 * width:
                continue
            for display in (60, 54, 48, 44, 40, 36):
                if display * LINE / 72 > step - 0.25:
                    continue
                value_w = max(text_width(v, display, True) for _, v, _ in parts) + 0.12
                caption = width - label - value_w - 2 * gap
                if caption >= 3.1 and all(len(wrap(t, caption - 0.1, size)) <= 2 and
                                          all(text_width(word, size) <= caption - 0.1 for word in t.split())
                                          for _, _, t in parts):
                    break
            else:
                continue
            break
        else:
            return False
        for i, (prefix, value, detail) in enumerate(parts):
            y = CONTENT_TOP + step * i
            if i:
                self._fill(e["_slide"], M, y, width, 0.012, self.c["hair"], e, role="rule")
            self._text(e, M, y, label, step, prefix, (size,), self.c["head"], True, align="r", anchor="m", role="label")
            self._text(e, M + label + gap, y, value_w, step, value, (display,), self.accent_ink,
                       True, anchor="m", role="value")
            self._text(e, W - M - caption, y, caption, step, detail, (size,), self.c["ink"], anchor="m", role="detail")
        return True

    def _comparison_bars(self, e, parts):
        """Only unambiguous amounts in identical units share an axis, rooted at zero."""
        if self.motif == "none":
            return False
        pattern = (r"(\d+(?:[ \u00a0\u202f]\d{3})*(?:[.,]\d{1,2})?)\s*"
                   r"(%|[€$£]|k€|M€|kg|kgCO₂e|kWh|MWh|GWh|MW|m|km|cm|mm|m²|km²|m³)")
        matches = [re.fullmatch(pattern, v) for _, v, _ in parts]
        if not all(matches) or len({m[2] for m in matches}) != 1:
            return False
        # A tariff per month and one per year can still share a currency symbol.
        if any(re.search(r"/|\b(?:par|per|monthly|annually|annuel\w*|mensuel\w*)\b", t, re.I) for _, _, t in parts):
            return False
        amounts = [float(re.sub(r"\s+", "", m[1]).replace(",", ".")) for m in matches]
        largest = max(amounts)
        if min(amounts) == largest or min(amounts) < largest * .05:
            return False
        step = (CONTENT_BOTTOM - CONTENT_TOP) / len(parts)
        for display in (68, 60, 54, 48, 44, 40):
            if display * LINE / 72 > step - .12:
                continue
            width = max(text_width(v, display, True) for _, v, _ in parts) + .14
            axis = W - 2*M - width - .42
            size = next((s for s in (26, 24, 22, 20, 18) if axis >= 5 and all(
                text_height([t], axis-.12, s) <= step-.52 and
                all(text_width(word, s) <= axis-.12 for word in t.split()) for _, _, t in parts)), None)
            if size:
                break
        else:
            return False
        x = W - M - axis
        for i, (_, value, detail) in enumerate(parts):
            y = CONTENT_TOP + i * step
            ink = self.accent_ink if amounts[i] == largest else self.c["head"]
            self._text(e, M, y, width, step, value, (display,), ink, True, align="r", anchor="m", role="value")
            self._text(e, x, y, axis, step-.5, detail, (size,), self.c["ink"], anchor="b", role="detail")
            self._fill(e["_slide"], x, y+step-.39, axis * amounts[i] / largest, .17, ink, e, role="measure-bar")
        return True

    def _measured_facts(self, e, items):
        """Use rows for complete phrases, columns for figures followed by a caption."""
        if not 2 <= len(items) <= 4:
            return False
        parts = [_measurement(item) for item in items]
        if not all(parts) or len({bool(lead) for lead, _, _ in parts}) != 1:
            return False
        if parts[0][0]:
            return self._measure_lines(e, parts)
        if ART_VERSION >= 4 and self._comparison_bars(e, parts):
            return True
        gap = 0.44
        width = (W - 2 * M + gap) / len(items) - gap
        display = next((pt for pt in (96, 84, 76, 68, 60, 54, 48, 44, 40)
                        if all(text_width(v, pt, True) <= width - 0.12 for _, v, _ in parts)), None)
        size = next((pt for pt in (26, 24, 22, 20, 18)
                     if all(len(wrap(b, width - 0.1, pt)) <= 3
                            and all(text_width(word, pt) <= width - 0.1 for word in b.split())
                            for a, _, b in parts)), None)
        if display is None or size is None:
            return False
        # If one modest type adjustment keeps every caption on a line, prefer it to a stranded word.
        size = next((pt for pt in (size, size - 2, size - 4) if pt >= 20
                     and all(text_width(t, pt) <= width - 0.1 for _, _, t in parts)), size)
        lines = max(len(wrap(t, width - 0.1, size)) for _, _, t in parts)
        height = (display + lines * size) * LINE / 72 + 0.25
        top = (CONTENT_TOP + CONTENT_BOTTOM - height) / 2
        for i, (_, value, detail) in enumerate(parts):
            x = M + i * (width + gap)
            box = self._text(e, x, top, width, height, [value, detail], (size,), self.c["ink"], role="item")
            e["boxes"][-1]["text"] = items[i]  # keep one original sentence in the notes and revision checks
            number = box.text_frame.paragraphs[0]
            number.line_spacing = Pt(display * LINE)
            number.space_after = Pt(16)
            font = number.runs[0].font
            font.size, font.bold, font.color.rgb = Pt(display), True, _rgb(self.accent_ink)
        return True

    def _service_grid(self, entry, items):
        """A labelled list can use a two-row grid when both headings and descriptions fit."""
        if len(items) not in (4, 6) or not all(isinstance(v, (tuple, list)) and len(v) == 2
                                               and all(isinstance(s, str) and s.strip() for s in v) for v in items):
            return False
        columns = len(items) // 2
        gap = .42
        width = (W - 2 * M - (columns - 1) * gap) / columns
        heading = next((pt for pt in (24, 22, 20, 18)
                        if all(text_width(a, pt, True) <= width for a, _ in items)), None)
        if not heading:
            return False
        body = next((pt for pt in (20, 18, 17, 16)
                     if pt < heading and all(text_height([b], width, pt) <= 1.53 for _, b in items)), None)
        if not body:
            return False
        self._distinct(entry["_where"], [a for a, _ in items])
        for i, (head, detail) in enumerate(items):
            self._check_text(entry["_where"], "item", head + " " + detail)
            x = M + (i % columns) * (width + gap)
            y = CONTENT_TOP + .08 + 2.46 * (i // columns)
            self._fill(entry["_slide"], x, y, width, .018, self.c["hair"], entry, role="rule")
            self._fill(entry["_slide"], x, y, .46, .045, self.c["accent"], entry, role="rule")
            self._text(entry, x, y + .14, width, .43, head, (heading,), self.accent_ink, True, role="label")
            self._text(entry, x, y + .67, width, 1.55, detail, (body,), self.c["ink"], role="item")
        return True

    def _continued_list(self, entry, items, message):
        """Use full-width rows, keeping each item intact. Split only when the measured rows run out of space."""
        width = W - 2 * M
        title, kicker = entry["title"], entry["_kicker"]
        rows = []
        for it in items:
            pair = isinstance(it, (list, tuple)) and len(it) == 2
            text = " — ".join(map(str, it)) if pair else str(it)
            rows.append((it, text_height([text], width - .38, 18, pair)))
        page = entry
        while rows:
            self._kicker(page, kicker)
            self._title(page, title)
            top = CONTENT_TOP
            if message:
                self._check_text(page["_where"], "message", message)
                height = min(4.4, text_height([message], width, 21, True))
                self._text(page, M, top, width, height, message, (21, 19, 18), self.accent_ink, True, role="message")
                top += height + .25
            room = CONTENT_BOTTOM - top
            used = 0
            n = 0
            for _, h in rows:
                if used + h > room:
                    break
                used += h + .14
                n += 1
            if n == len(rows) - 1 and n >= 3:
                n -= 1  # avoid an isolated final item
            if not n and not message:
                n = 1  # _items checks the actual fit down to the readable floor
            if n:
                self._items(page, [it for it, _ in rows[:n]], M, top, width, room,
                            sizes=(24, 22, 20, 18, 16, FLOOR), center=True)
                del rows[:n]
            self._footer(page)
            if not rows:
                break
            if len(self.slides) >= MAX_CONTENT_SLIDES + 1:
                self.problems.append(f"The presentation exceeds {MAX_CONTENT_SLIDES} content slides. Split it into two files.")
                break
            message = ""
            page = self._new("bullets", title, None, entry["_source"], kicker)
            page["continuation"] = True

    def _field_notes(self, e, copy, labels, message):
        """An illustrated margin paired with a reading column. Reserve space
        independently for every note before drawing the panorama or any text.
        """
        title, kicker = e["title"], str(e["_kicker"] or "").upper()
        pane = 5.38
        left = pane - 2 * M
        right = W - pane - 2 * M
        title_pt = _headline_size(title, left, 3.22, range(48, 33, -2))
        msg_pt = _whole_words([message], right, 1.39, (32, 30, 28, 26, 24), bold=True) if message else 0
        if not title_pt or text_width(kicker, 14, True) > left - .1 or (message and not msg_pt):
            return False
        message_h = text_height([message], right - .1, msg_pt, True) + .12 if message else 0
        start = .47 + message_h + (.32 if message else 0)
        pitch = (CONTENT_BOTTOM - start) / len(copy)
        label_pt = _whole_words(labels, right, .46, (25, 23, 21), bold=True) if labels else 0
        offset = .52 if labels else 0
        sizes = (22, 21, 20, 19, 18) if labels else (29, 27, 25, 24, 22)
        pt = _whole_words(copy, right, pitch - offset - .34, sizes)
        if not pt or (labels and not label_pt):
            return False
        c, slide = self.c, e["_slide"]
        self._distinct(e["_where"], copy)
        self._fill(slide, 0, 0, pane, H, c["tint"], e, role="page")
        if kicker:
            self._text(e, M, .52, left, .34, kicker, (14,), self.accent_ink, True, role="kicker")
        self._title(e, title, M, 1.05 if kicker else .73, left, 3.26, c["head"], (title_pt,), anchor="m")
        if self._city:
            self._quays(e, (0, 4.55, pane, H - 4.55))
        else:
            self._motif(e, 0, 4.55, pane, H - 4.55)
        x = e["_fx"] = pane + M
        if message:
            self._check_text(e["_where"], "message", message)
            self._text(e, x, .47, right, message_h, message, (msg_pt,), c["head"], True, role="message")
        for i, detail in enumerate(copy):
            key = labels[i] if labels else ""
            self._check_text(e["_where"], "item", f"{key} {detail}")
            top = start + i * pitch
            if message or i:
                self._fill(slide, x, top, right, .018, c["hair"], e, role="rule")
            height = text_height([detail], right - .1, pt) + .08
            y = top + (pitch - offset - height) / 2
            if key:
                self._text(e, x, y, right, .48, key, (label_pt,), self.accent_ink, True, role="label")
            self._text(e, x, y + offset, right, height, detail, (pt,), c["ink"], role="item")
        return True

    def _evidence_columns(self, e, items, message):
        """Short, parallel evidence reads across the page. A separate summary
        can sit above the columns or close the argument in a full-width band.
        Keep compound measurements and literal lists on their dedicated paths.
        """
        if len(items) not in (2, 3):
            return False
        if all(isinstance(s, str) and s.strip() for s in items):
            labels, copy = (), items
        elif message and all(isinstance(row, (tuple, list)) and len(row) == 2 and
                             all(isinstance(s, str) and s.strip() for s in row) for row in items):
            labels, copy = zip(*items, strict=True)
        else:
            return False
        if not message and any(re.search(r"\d", s) for s in copy):
            return False
        if (self.motif == "horizon" or self._city and e["n"] % 2 == 0) and self._field_notes(e, copy, labels, message):
            return True
        news = self.theme in ("linen", "print", "rosewood", "signal", "dune")
        if not message and not news:
            return False
        title, kicker = e["title"], str(e["_kicker"] or "").upper()
        width = W - 2 * M
        gap = .62 if news else .48
        cw = (width - (len(items) - 1) * gap) / len(items)
        th = 1.49 if kicker else 1.72
        title_size = _headline_size(title, width, th, (54, 50, 46, 42, 38, 34))
        head_size = _whole_words(labels, cw, .88, (32, 30, 28, 26, 24), bold=True) if labels else 0
        sub = _whole_words([message], width, 1.0, (30, 28, 26, 24, 22), bold=True) if message else 0
        if (not title_size or (labels and not head_size) or (message and not sub)
                or text_width(kicker, 14, True) > width - .1):
            return False
        # Reserve the source line and page number below the band. The points remain
        # independent text boxes in reading order, with no synthetic facts or labels.
        line = 2.26
        end = 5.13 if message and not news else CONTENT_BOTTOM
        if news and message:
            line = 3.32
        height = end - line - .52 - (1 if labels else 0)
        sizes = (26, 24, 22, 20, 18) if labels else (34, 32, 30, 28, 26, 24, 22)
        pts = [s for s in sizes if s < (head_size or title_size)]
        pt = _whole_words(copy, cw, height, pts)
        if not pt:
            return False
        self._distinct(e["_where"], copy)
        c, slide = self.c, e["_slide"]
        if kicker:
            self._kicker(e, kicker, y=.28)
        self._title(e, title, M, .61 if kicker else .38, width, th, sizes=(title_size,), anchor="m")
        if message:
            self._check_text(e["_where"], "message", message)
            if news:
                self._text(e, M, 2.14, width, 1.02, message, (sub,), self.accent_ink,
                           True, anchor="m", role="message")
            else:
                self._fill(slide, 0, 5.22, W, 1.48, c["dark"], e)
                self._text(e, M, 5.38, width, 1.13, message, (sub,), "FFFFFF", True, anchor="m", role="message")
        if news:
            self._fill(slide, M, line, width, .035, c["head"], e, role="rule")
        copy_h = max(text_height([text], cw - .1, pt) for text in copy)
        top = line + .28 + max(0, height - copy_h) * .34
        for i, text in enumerate(copy):
            x = M + i * (cw + gap)
            label = labels[i] if labels else ""
            self._check_text(e["_where"], "item", f"{label} {text}")
            if news and i:
                self._fill(slide, x - gap / 2, line + .22, .015, end - line - .42, c["hair"], e, role="rule")
            elif not news:
                self._fill(slide, x, line, cw, .025, c["hair"], e, role="rule")
                self._fill(slide, x, line, .76, .065, c["accent"], e, role="rule")
            if labels:
                self._text(e, x, top, cw, .91, label, (head_size,), self.accent_ink, True, role="label")
            self._text(e, x, top + (1 if labels else 0), cw, copy_h + .08, text, (pt,), c["ink"], role="item")
        return True

    def _short_list(self, e, items):
        """Short prose can sit opposite a headline. Explicit label/detail pairs align across a shared gutter."""
        if not 2 <= len(items) <= 3:
            return False
        if all(isinstance(s, str) and s.strip() for s in items):
            labels, copy = [], items
        elif all(isinstance(pair, (list, tuple)) and len(pair) == 2 and
                 all(isinstance(s, str) and s.strip() for s in pair) for pair in items):
            labels, copy = zip(*items, strict=True)
        else:
            return False
        # Keep compound measurements and ranges in the original list, with their qualifiers.
        if any(re.search(r"\d", s) for s in (*labels, *copy)):
            return False
        title, kicker = e["title"], str(e["_kicker"] or "").upper()
        slide = e["_slide"]
        if labels:
            width, x = W - 2*M, M
            title_size = _whole_words([title], width, 1.06, (44, 40, 36, 32), bold=True)
            label_size = _whole_words(labels, 4.12, .65, (32, 30, 28, 26, 24), bold=True)
            if not title_size or not label_size:
                return False
            top = 2.15
            offset = max(3.1, max(text_width(label, label_size, True) for label in labels) + .58)
        else:
            offset = 0
            pane = 5.45
            x, width = pane + M, W - pane - 2*M
            title_size = _headline_size(title, pane - 2*M, 4.3, range(48, 33, -2))
            if not title_size or text_width(kicker, 14, True) > pane - 2*M - .1:
                return False
            top = .48
        pitch = (CONTENT_BOTTOM - top) / len(items)
        pt = _whole_words(copy, width - offset, pitch - .44, (32, 30, 28, 26, 24, 22))
        if not pt:
            return False
        if labels:
            self._kicker(e, kicker)
            self._title(e, title, h=1.06, sizes=(title_size,))
        else:
            self._fill(slide, 0, 0, pane, H, self.c["tint"], e, role="page")
            if kicker:
                self._text(e, M, .7, pane - 2*M, .32, kicker, (14,), self.accent_ink, True, role="kicker")
            self._title(e, title, M, 1.45, pane - 2*M, 4.3, self.accent_ink, (title_size,), anchor="m")
        self._distinct(e["_where"], copy)
        for i, detail in enumerate(copy):
            label = labels[i] if labels else ""
            self._check_text(e["_where"], "item", f"{label} {detail}")
            y = top + i * pitch
            if i or labels:
                self._fill(slide, x, y, width, .018, self.c["hair"], e, role="rule")
            # Keep each row easy to select. Empty gutters must remain outside the
            # text boxes so a render check can still detect stray ink there.
            length = _balanced_width(detail, width - offset, pt, False)
            height = text_height([detail], length, pt)
            if labels:
                height = max(height, text_height([label], offset - .34, label_size, True))
            height += .08
            y += (pitch - height) / 2
            if labels:
                self._text(e, x, y, offset - .34, height, label, (label_size,), self.accent_ink, True,
                           anchor="m", role="label")
            self._text(e, x + offset, y, length, height, detail, (pt,), self.c["ink"], anchor="m", role="item")
        return True

    def bullets(self, title: str, items: list, message: str = "", kicker: str = "", source=None,
                notes: str | None = None, *, literal: bool = False) -> None:  # fmt: skip
        """A list fitted to the available space. An item may be (label, text). ``message``: the one sentence the
        slide must leave, shown large beside the points. Use literal=True to keep figures in a list."""
        items = list(items or [])
        metric = not literal and _single_metric(items, message)
        if metric:
            return self.big_number(*metric, title=title, kicker=kicker, source=source, notes=notes)
        if message and any(isinstance(it, str) and _copy_key(it) == _copy_key(message) for it in items):
            message = ""
        # A compact headline and takeaway fit together on a full-height page opposite
        # the evidence. Keep long headlines on one full-width line when possible.
        split = (message and text_height([title], 4.65, 34, True) <= 2.4
                 and text_height([message], 4.65, 22) <= 2.55 and text_width(str(kicker).upper(), 14, True) < 4.65)
        e = self._new("bullets", title, notes, source, kicker)
        if not items:
            self.problems.append(f"{e['_where']}: give at least one item")
            return
        if ART_VERSION >= 9 and not literal and self._evidence_columns(e, items, message):
            self._footer(e)
            return
        if ART_VERSION >= 6 and not literal and not message and self._short_list(e, items):
            self._footer(e)
            return
        if not literal and not message and self._service_grid(e, items):
            self._kicker(e, kicker)
            self._title(e, title)
            self._footer(e)
            return
        width, height = ((W - M - 6.45, 5.95) if split else
                         (W - M - 5.75 - .38, 4.2) if message else (W - 2 * M - .38, 4.3))
        heights = sum(text_height([" — ".join(map(str, it))], width, 18, True)
                      if isinstance(it, (tuple, list)) else text_height([str(it)], width, 18) for it in items)
        if (heights + .14 * (len(items) - 1) > height
                or (message and not split and text_height([message], 3.9, 22, True) > 3.85)):
            self._continued_list(e, items, message)
            return
        dimensions = ART_VERSION >= 4 and not literal and not message and self._dimensions(e, items)
        if split:
            self._check_text(e["_where"], "message", message)
            self._fill(e["_slide"], 0, 0, 5.85, H, self.c["dark"], e, role="page")
            if kicker:
                self._text(e, M, 0.5, 4.65, 0.38, str(kicker).upper(), (14,), self.c["on-dark"], True,
                           role="kicker")
            self._title(e, title, M, 1.05, 4.65, 2.4, "FFFFFF", (44, 40, 36, 34))
            self._fill(e["_slide"], M, 3.8, 1.1, 0.075, self.c["accent2"], e, role="rule")
            self._text(e, M, 4.2, 4.65, 2.55, message, (26, 24, 22), self.c["on-dark"], role="message")
            self._items(e, items, 6.45, 0.7, W - M - 6.45, 5.95, sizes=(28, 26, 24, 22, 20, 18),
                        center=True, marker=False, ruled=True)
            e["_fx"] = 6.45
        elif not dimensions:
            self._kicker(e, kicker)
            self._title(e, title)
        if message and not split:
            self._check_text(e["_where"], "message", message)
            self._fill(e["_slide"], M, CONTENT_TOP + 0.1, 4.6, 4.45, self.c["tint"], e)
            self._fill(e["_slide"], M, CONTENT_TOP + 0.1, 0.09, 4.45, self.c["accent"], e, role="rule")
            self._text(e, M + 0.4, CONTENT_TOP + 0.4, 3.9, 3.85, message, (28, 26, 24, 22), self.c["head"], True,
                       anchor="m", role="message")  # fmt: skip
            self._items(e, items, 5.75, CONTENT_TOP + 0.25, W - M - 5.75, 4.2, sizes=(24, 22, 20, 18),
                        center=True)  # fmt: skip
        elif not message:
            if dimensions or (ART_VERSION >= 3 and not literal and self._measured_facts(e, items)):
                e["layout"] = "kpis"
                e["_facts"] = items
                self._distinct(e["_where"], items)
                for item in items:
                    self._check_text(e["_where"], "item", item)
            else:
                self._items(e, items, M, CONTENT_TOP + 0.25, W - 2 * M, 4.3, sizes=(26, 24, 22, 20, 18), center=True)
        self._footer(e)

    def big_number(self, value: str, label: str, context: str = "", title: str = "", kicker: str = "",
                   source=None, notes: str | None = None) -> None:  # fmt: skip
        """One figure that dominates the slide (« 330 m », « +12 % », « 2,4 M€ »), what it measures (``label``) and,
        if useful, one line of ``context``. ``title``: the sentence that says why it matters."""
        show_label = bool(title and label and _copy_key(title) != _copy_key(label))
        standalone = not show_label and not context and self.motif != "none"
        # A compact headline statistic can occupy the full measure; its definition and
        # comparison sit together underneath, with no paragraph beside a floating number.
        display = (ART_VERSION >= 2 and show_label and text_width(str(value), 158, True) <= W - 2 * M
                   and text_height([label], W - 2 * M, 24, True) <= 0.8
                   and (not context or text_height([context], W - 2 * M, 18) <= 0.62))
        dark = standalone or display
        e = self._new("big_number", title or label, notes, source, kicker, bg="dark" if dark else "bg")
        where = e["_where"]
        self._check_text(where, "value", value)
        self._check_text(where, "label", label)
        self._check_text(where, "context", context)
        if not re.search(r"\d", str(value)):
            self.problems.append(f"{where}: value « {value} » holds no figure: big_number is for a number "
                                 "(otherwise use bullets with message=)")  # fmt: skip
        e["_dark"] = dark
        self._kicker(e, kicker, color=self.c["on-dark"] if dark else None)
        self._title(e, title or label, sizes=(34, 32, 30, 28, 26), color="FFFFFF" if dark else None)
        width = W - 2 * M
        if display:
            sizes = tuple(pt for pt in (204, 190, 174, 158) if text_width(str(value), pt, True) <= width)
            self._text(e, M, 1.8, width, 3.4, str(value), sizes, _legible(self.c["accent2"], self.c["dark"]),
                       True, anchor="m", role="value")
            self._text(e, M, 5.22, width, 0.8, label, (36, 32, 28, 24), "FFFFFF", True, anchor="m", role="label")
            if context:
                self._text(e, M, 6.14, width, 0.62, context, (24, 21, 18), self.c["on-dark"], role="context")
            self._footer(e)
            return
        # A compact value and its unit read as one phrase across the page. Amounts that
        # need the full line keep their digit groups together, with the caption underneath.
        compact = show_label and text_width(str(value), 112, True) <= 5.85
        if compact:
            sizes = tuple(pt for pt in (190, 166, 148, 132, 120, 112) if text_width(str(value), pt, True) <= 5.85)
            self._text(e, M, 2.05, 5.85, 3.4, str(value), sizes,
                       self.accent_ink, True, align="r", anchor="m", role="value")
            self._text(e, M + 6.35, 2.05, width - 6.35, 1.9 if context else 3.4, label, (42, 38, 34, 30, 28, 24),
                       self.c["head"], True, anchor="b" if context else "m", role="label")
            if context:
                self._text(e, M + 6.35, 4.17, width - 6.35, 2.5, context,
                           (26, 24, 22, 20, 18), self.c["muted"], role="context")
        else:
            h = 2.6 if show_label else 3.9
            sizes = (184, 164, 148, 132, 120, 110, 100, 88, 72, 60)
            sizes = tuple(pt for pt in sizes if text_width(str(value), pt, True) <= width) or (60,)
            self._text(e, M, 2.0, width, h, str(value), sizes,
                       self.c["accent2"] if standalone else self.accent_ink, True, align="c",
                       anchor="b" if show_label else "m", role="value")
            if show_label:
                self._text(e, M, 4.72, width, 0.92, label, (32, 30, 28, 26, 24), self.c["head"], True,
                           align="c", role="label")
        if context and not compact:
            self._text(e, M, 5.83 if show_label else 5.9, width, 0.9, context, (22, 20, 18),
                       self.c["muted"], align="c", role="context")
        self._footer(e)

    def _panels(self, layout, items, title, notes, source, kicker="", *, fits=None):
        """Balance consecutive, intact records across slides. Keep just one copy of the speaker's notes."""
        capacity = PAGE_CAPACITY[layout]
        available = MAX_CONTENT_SLIDES - sum(e["layout"] not in ("cover", "sources") for e in self.slides)
        if not items:
            self.problems.append(f"{self._where(layout)}: give at least one item")
            return
        offset = 0
        while offset < len(items):
            remaining = len(items) - offset
            if remaining > available * capacity:
                self.problems.append(f"The presentation exceeds {MAX_CONTENT_SLIDES} content slides. Split it into two files.")
                return
            # Nine rows at eight per page should give five and four, not eight and one.
            pages = math.ceil(remaining / capacity)
            count = math.ceil(remaining / pages)
            while fits and count > 1 and not fits(items[offset:offset + count], count == remaining):
                pages += 1
                count = min(count - 1, math.ceil(remaining / pages))
            e = self._new(layout, title, notes if not offset else None, source, kicker,
                          bg="dark" if layout == "closing" else "")
            if offset:
                e["continuation"] = True
            yield e, items[offset:offset + count], offset, count == remaining
            offset += count
            available -= 1

    def kpis(self, title: str, items: list, message: str = "", kicker: str = "", source=None,
             notes: str | None = None) -> None:  # fmt: skip
        """Up to four figures per page. A single figure uses the full big_number layout."""
        items = [tuple(i) for i in items or []]
        if len(items) == 1 and len(items[0]) in (2, 3):
            # A single metric can result from revising a group of KPIs. Keep all supporting
            # text visible and run the same fit, number and source checks as big_number.
            value, label, *detail = items[0]
            context = " · ".join(str(t).strip() for t in [*detail, message] if t is not None and str(t).strip())
            return self.big_number(str(value), str(label), context=context, title=title, kicker=kicker,
                                   source=source, notes=notes)

        def fits(part, last):
            if ART_VERSION >= 7 and self._kpi_geometry(part, message if last else ""):
                return True
            # Reserve at least two lines per label, with more width for a long value or detail.
            cw = (W - 2 * M - 0.35 * (len(part) - 1)) / len(part)
            detail = any(len(it) > 2 and it[2] for it in part)
            end = 5.55 if message and last else 6.55
            detail_height = end - ((CONTENT_TOP + end) / 2 + 0.05) - 0.89
            return all(text_width(str(it[0]), 32, True) <= cw - 0.25
                       and (len(it) < 2 or text_height([str(it[1])], cw, 18, True) <= (0.81 if detail else 1.21))
                       and (len(it) < 3 or not it[2] or text_height([str(it[2])], cw, 14) <= detail_height + 0.01)
                       for it in part)

        for e, page, _, last in self._panels("kpis", items, title, notes, source, kicker, fits=fits):
            self._kicker(e, kicker)
            self._title(e, title)
            self._kpi_page(e, page, message if last else "")

    @staticmethod
    def _kpi_geometry(items, message):
        """Use two dimensions before splitting a set of figures across pages.

        Four indicators share a 2 × 2 spread. Three annotated or wide figures
        read as rows, with room for their explanations beside each number.
        Measure the same layout for pagination and for the final native shapes.
        """
        n = len(items)
        if n not in (3, 4) or any(len(item) not in (2, 3) for item in items):
            return None
        values = [str(item[0]) for item in items]
        labels = [str(item[1]) for item in items]
        details = [str(item[2]) for item in items if len(item) == 3 and item[2] not in ("", None)]
        if any("\n" in value or "\r" in value for value in values):
            return None
        span = W - 2 * M
        column = (span - .7) / 3
        if (n == 3 and not details and all(text_width(v, 54, True) <= column - .25 for v in values)
                and _whole_words(labels, column, .8, (22,), bold=True)):
            return None
        end = 5.55 if message and not _repeats_metrics(message, items) else 6.7
        pitch = (end - CONTENT_TOP) / (3 if n == 3 else 2)
        width = (span - .8) / 2
        # Monetary values, signs, separators and units stay on the same line.
        display = next((pt for pt in range(64, 31, -2) if pt * LINE / 72 <= pitch - .26
                        and all(text_width(v, pt, True) <= width - .14 for v in values)), None)
        if not display:
            return None
        split = max(text_width(v, display, True) for v in values) + .18 if n == 3 else width
        copy_width = span - split - .6 if n == 3 else width
        for heading, body in ((26, 20), (24, 18), (22, 17), (20, 16), (18, 15)):
            if not _whole_words(labels, copy_width, pitch, (heading,), bold=True):
                continue
            if not _whole_words(details, copy_width, pitch, (body,)):
                continue
            lh = max(text_height([label], copy_width - .1, heading, True) for label in labels)
            dh = max((text_height([d], copy_width - .1, body) for d in details), default=0)
            block = lh + (.08 + dh if dh else 0)
            if n == 4:
                # All four share one type scale, regardless of the length of one amount.
                value_pt = min(display, int((pitch - block - .36) * 72 / LINE))
                if value_pt < 32:
                    continue
                display = value_pt
            elif block > pitch - .2:
                continue
            return pitch, split, copy_width, display, heading, body, lh, dh
        return None

    def _kpi_spread(self, e, items, geometry):
        pitch, width, copy_width, display, heading, body, lh, dh = geometry
        vh = display * LINE / 72
        block = lh + (.08 + dh if dh else 0)
        rows = len(items) == 3
        for i, item in enumerate(items):
            value, label = str(item[0]), str(item[1])
            detail = str(item[2]) if len(item) == 3 and item[2] is not None else ""
            self._check_text(e["_where"], "value", value)
            self._check_text(e["_where"], "label", f"{label} {detail}")
            x = M if rows or i % 2 == 0 else M + width + .8
            y = CONTENT_TOP + (i if rows else i // 2) * pitch
            self._fill(e["_slide"], x, y, W - 2 * M if rows else width, .018,
                       self.c["hair"], e, role="rule")
            top = y + (pitch - vh - (0 if rows else block + .1)) / 2
            self._text(e, x, top, width, vh + .04, value, (display,), self.accent_ink, True, role="value")
            cx = x + width + .6 if rows else x
            cy = y + (pitch - block) / 2 if rows else top + vh + .1
            self._text(e, cx, cy, copy_width, lh + .04, label, (heading,), self.c["head"], True, role="label")
            if detail:
                self._text(e, cx, cy + lh + .08, copy_width, dh + .04, detail, (body,), self.c["muted"],
                           role="detail")

    def _kpi_page(self, e, items, message):
        if _repeats_metrics(message, items):
            message = ""
        geometry = self._kpi_geometry(items, message) if ART_VERSION >= 7 else None
        if geometry:
            self._kpi_spread(e, items, geometry)
        else:
            self._kpi_columns(e, items, 5.55 if message else 6.55)
        if message:
            self._check_text(e["_where"], "message", message)
            self._text(e, M, 5.75, W - 2 * M, 0.95, message, (24, 22, 20), self.c["head"], True,
                       align="c", role="message")
        self._footer(e)

    def _kpi_columns(self, e, items, end):
        n = max(1, len(items))
        gap = 0.35
        cw = (W - 2 * M - gap * (n - 1)) / n
        # Reserve room for the longest column, including details when there is also a takeaway.
        has_detail = any(len(it) > 2 and it[2] for it in items)
        label_y = (CONTENT_TOP + end) / 2 + (0.05 if has_detail else 0.42)
        sizes = (108, 96, 84, 76, 66, 60, 54, 48, 44, 40, 36, 32)
        value_h = label_y - CONTENT_TOP - 0.16
        size = next((pt for pt in sizes if all(text_width(str(it[0]), pt, True) <= cw - 0.25 and pt * LINE / 72 <= value_h
                                               for it in items)), sizes[-1])
        for i, it in enumerate(items):
            value, label = str(it[0]), str(it[1]) if len(it) > 1 else ""
            detail = str(it[2]) if len(it) > 2 else ""
            self._check_text(e["_where"], "value", value)
            self._check_text(e["_where"], "label", f"{label} {detail}")
            x = M + i * (cw + gap)
            if i:
                self._fill(e["_slide"], x - gap / 2, CONTENT_TOP + 0.32, 0.025, end - CONTENT_TOP - 0.64,
                           self.c["hair"], e, role="rule")
            self._text(e, x + 0.125, CONTENT_TOP, cw - 0.25, value_h, value, (size,),
                       self.c["head"] if n == 2 and i else self.accent_ink, True, align="c", anchor="b", role="value")
            self._text(e, x, label_y, cw, 0.8 if has_detail else 1.2, label, (28, 26, 24, 22, 20, 18),
                       self.c["head"], True, align="c", role="label")
            if detail:
                self._text(e, x, label_y + 0.89, cw, end - label_y - 0.89, detail, (18, 16, 15, 14),
                           self.c["muted"], align="c", role="detail")

    @staticmethod
    def _column_parts(col):
        if isinstance(col, dict):
            head, items = col.get("title") or col.get("heading") or "", col.get("items") or col.get("text") or []
        else:
            head, items = col[0], col[1]
        return str(head), [items] if isinstance(items, str) else list(items)

    def _column(self, e, col, x, y, w, h):
        head, items = col
        self._check_text(e["_where"], "column title", head)
        self._text(e, x, y, w, 0.5, str(head), (26, 24, 22, 20), self.accent_ink, True, role="column-title")
        self._fill(e["_slide"], x, y + 0.62, w, 0.04, self.c["accent"], e, role="rule")
        self._items(e, items, x, y + 0.95, w, h - 0.95, sizes=(22, 20, 18), marker=True)

    def _paired_statements(self, e, columns, width, message):
        """Two single statements deserve the same visual weight, not a pair of one-item lists."""
        if not all(len(items) == 1 and isinstance(items[0], str) and items[0].strip()
                   and text_width(head, 20, True) <= width for head, items in columns):
            return False
        h = 2.45 if message else 3.2
        sizes = (46, 42, 38, 34, 30, 26)
        pt = next((pt for pt in sizes if all(text_height(items, width, pt, True) <= h
                   and all(text_width(word, pt, True) <= width for word in items[0].split())
                   for _, items in columns)), None)
        if not pt:
            return False
        for i, (head, items) in enumerate(columns):
            self._check_text(e["_where"], "column title", head)
            self._check_text(e["_where"], "item", items[0])
            x = M + i * (width + 0.7)
            self._text(e, x, 2.4, width, 0.4, head, (20,), self.c["muted"], True, role="column-title")
            self._text(e, x, 2.98, width, h, items[0], (pt,), self.accent_ink if i else self.c["head"],
                       True, role="item")
        return True

    def _spread(self, e, columns, message):
        """Two short perspectives, with the same type scale and aligned rows across the fold."""
        if not all(head.strip() and 1 <= len(items) <= 3 and
                   all(isinstance(s, str) and s.strip() for s in items) for head, items in columns):
            return False
        top, bottom = 2.12, 5.73 if message else CONTENT_BOTTOM
        width = W / 2 - 2 * M
        title_pt = next((pt for pt in (36, 32, 30, 28, 26)
                         if all(len(wrap(head, width, pt, True)) == 1 for head, _ in columns)), None)
        if not title_pt:
            return False
        count = max(len(items) for _, items in columns)
        title_h = title_pt * LINE / 72
        for pt in (26, 24, 22, 20):
            heights = [max(text_height([items[k]], width, pt) for _, items in columns if k < len(items))
                       for k in range(count)]
            gap = (bottom - top - title_h - sum(heights)) / (count + 2)
            if gap >= 0.26 and pt < title_pt and all(
                    text_width(word, pt) <= width for _, items in columns for s in items for word in s.split()):
                break
        else:
            return False  # keep the wider, denser list layout
        for i, (head, items) in enumerate(columns):
            self._check_text(e["_where"], "column title", head)
            self._distinct(e["_where"], items)
            x = i * W / 2
            bg = self.c["tint" if i else "dark"]
            ink = self.c["ink" if i else "on-dark"]
            self._fill(e["_slide"], x, top, W / 2, bottom - top, bg, e)
            self._text(e, x + M, top + gap, width, title_h, head, (title_pt,),
                       self.accent_ink if i else "FFFFFF", True, role="column-title")
            y = top + title_h + 2 * gap
            for k, item in enumerate(items):
                self._check_text(e["_where"], "item", item)
                if k:
                    self._fill(e["_slide"], x + M, y - gap / 2, width, 0.015,
                               _blend(bg, ink, 0.3), e, role="rule")
                self._text(e, x + M, y, width, heights[k], item, (pt,), ink, role="item")
                y += heights[k] + gap
        return True

    def _comparison_title(self, e, title, kicker):
        self._kicker(e, kicker)
        if ART_VERSION >= 5 and not kicker:
            self._title(e, title, y=0.25, h=1.62, sizes=(38, 36, 32, 28), anchor="m")
        else:
            self._title(e, title)

    def two_columns(self, title: str, left, right, message: str = "", kicker: str = "", source=None,
                    notes: str | None = None) -> None:  # fmt: skip
        """Two distinct perspectives. Each side is (heading, [items]) or {"title": …, "items": […]}.
        Headings print verbatim. Write them in the audience's language, preserving supplied names.
        For options judged on shared criteria, use compare() instead of pasting earlier lists."""
        e = self._new("two_columns", title, notes, source, kicker)
        self._comparison_title(e, title, kicker)
        h = 3.55 if message else 4.4
        cw = (W - 2 * M - 0.7) / 2
        columns = self._column_parts(left), self._column_parts(right)
        paired = ART_VERSION >= 2 and self._paired_statements(e, columns, cw, message)
        if not paired and not (ART_VERSION >= 5 and self._spread(e, columns, message)):
            self._column(e, columns[0], M, CONTENT_TOP + 0.2, cw, h)
            self._column(e, columns[1], M + cw + 0.7, CONTENT_TOP + 0.2, cw, h)
        if message:
            self._check_text(e["_where"], "message", message)
            self._fill(e["_slide"], M, 5.95, W - 2 * M, 0.75, self.c["tint"], e)
            self._text(e, M + 0.3, 6.03, W - 2 * M - 0.6, 0.6, message, (22, 20, 18), self.c["head"], True,
                       anchor="m", role="message")  # fmt: skip
        self._footer(e)

    @staticmethod
    def _grid_geometry(header, rows, w, h, first_bold):
        """Use the same font metrics for breaking tables across slides and placing their native cells."""
        ncol = len(header)
        pad = 0.12
        grid = [header, *rows]
        # Compare a regular grid with one that gives spare width to the text-heavy
        # columns. Measure the actual bold header as well as each body row.
        weights = [1.25 if j == 0 and first_bold else 1.0 for j in range(ncol)]
        regular = [w * k / sum(weights) for k in weights]
        demand = [max(text_width(line, 16, i == 0 or (j == 0 and first_bold))
                      for i, row in enumerate(grid) for line in row[j].split("\n"))
                  for j in range(ncol)]
        adaptive = [1.0 + (w - ncol) * k / sum(demand) for k in demand] if any(demand) and ncol < w else regular

        compare = ART_VERSION >= 5 and first_bold and ncol in (3, 4)
        choices = [regular, adaptive]
        if compare:
            # Keep options equally prominent when a short criterion leaves room for longer answers.
            criterion = max(0.2 * w, min(w / ncol, demand[0] * 1.4 + 2 * pad))
            choices.insert(0, [criterion] + [(w - criterion) / (ncol - 1)] * (ncol - 1))

        def heights(widths, size):
            return [max(0.5, max(text_height([cell], cw - 2 * pad, size, i == 0 or (j == 0 and first_bold))
                                 for j, (cell, cw) in enumerate(zip(row, widths, strict=True))) + 2 * pad)
                    for i, row in enumerate(grid)]

        numeric = _amount_columns(rows, ncol) if ART_VERSION >= 9 and not first_bold else set()
        fallback = None
        for size in ((24, 22) if compare else ()) + (20, 18, 16, 15, 14):
            row_h, cws = min(((heights(widths, size), widths) for widths in choices),
                             key=lambda pair: sum(pair[0]))
            if not numeric:
                if sum(row_h) <= h:
                    break
                continue
            # A tall neighbouring cell can mask a currency symbol or a minus sign
            # wrapping onto a line of its own. Reserve the entire amount, allowing
            # a few points for differences between Office and Pillow font metrics.
            required = {j: max(text_width(line, size) for r in rows for line in r[j].split("\n")) + 2 * pad + .06
                        for j in numeric}
            if all(cws[j] >= width for j, width in required.items()):
                if sum(row_h) <= h:
                    break
                continue
            if fallback is None and sum(row_h) <= h:
                fallback = pad, compare, size, row_h, cws
            # Protect the longest word in each heading and text column as well.
            # Give the leftover width to columns in proportion to their unmet needs.
            widths = []
            for j in range(ncol):
                word = max((text_width(token, size, i == 0) for i, row in enumerate(grid)
                            for token in row[j].split()), default=0)
                widths.append(max(1.0, required.get(j, 0), word + 2 * pad + .06))
            free = w - sum(widths)
            if free < 0:
                continue
            weights = [max(0, length * size / 16 + 2 * pad - width)
                       for length, width in zip(demand, widths, strict=True)]
            total = sum(weights)
            widths = [width + free * (weight / total if total else 1 / ncol)
                      for width, weight in zip(widths, weights, strict=True)]
            measured = heights(widths, size)
            if sum(measured) <= h:
                row_h, cws = measured, widths
                break
        else:
            # If no size keeps every number together, preserve the original
            # fitting layout. Pagination still handles a grid that's too tall.
            if fallback:
                return fallback
        return pad, compare, size, row_h, cws

    def _table(self, e, header, rows, x, y, w, h, first_bold=True, highlight=None, geometry=None, heat=None):
        where = e["_where"]
        ncol = len(header)
        if not ncol:
            return 0.0  # table() has already recorded the missing header
        rows = [[str(c) for c in r] for r in rows]
        for r in rows:
            if len(r) != ncol:
                self.problems.append(f"{where}: a row has {len(r)} cells, the header {ncol}: give each row "
                                     f"{ncol} cells")  # fmt: skip
        rows = [(r + [""] * ncol)[:ncol] for r in rows]
        body = [c for r in rows for c in r[1:]]
        if body and sum(bool(EMPTY_CELL.match(c)) for c in body) * 3 > len(body):
            self.problems.append(f"{where}: most cells are empty (« — »): a table holds the facts you have; drop "
                                 "the columns or rows you have no figure for")  # fmt: skip
        for r in rows:
            for c in r:
                self._check_text(where, "cell", c)
        pad, compare, size, row_h, cws = geometry or self._grid_geometry(header, rows, w, h, first_bold)
        header_pt = size
        if compare:
            # A larger heading is useful only if it preserves both wrapping and the body type size.
            for pt in (size + 4, size + 2):
                hh = pt * LINE / 72 + 2 * pad
                if hh + sum(row_h[1:]) <= h and all(
                        len(wrap(v, cw - 2 * pad, pt, True)) == 1 for v, cw in zip(header, cws, strict=True)):
                    header_pt, row_h[0] = pt, hh
                    break
        if sum(row_h) > h + 0.01:
            self.problems.append(f"{where}: the table does not fit at 14 pt ({len(rows)} rows): keep fewer rows or "
                                 "continue the table on the next slide")  # fmt: skip
        else:
            # Share only the space that remains. Forcing all rows up to the average
            # previously rejected a perfectly fitting grid with one wrapped cell.
            extra = max(0, (h - sum(row_h)) / len(row_h))
            row_h = ([r + extra for r in row_h] if compare else
                     [r + min(extra, max(0, 0.85 - r)) for r in row_h])
        gf = e["_slide"].shapes.add_table(len(rows) + 1, ncol, Inches(x), Inches(y), Inches(w),
                                          Inches(sum(row_h)))  # fmt: skip
        tbl = gf.table
        tbl.first_row, tbl.horz_banding = True, False
        for j, cw in enumerate(cws):
            tbl.columns[j].width = Inches(cw)
        for i, rh in enumerate(row_h):
            tbl.rows[i].height = Inches(rh)
        numeric = _amount_columns(rows, ncol)
        if compare:
            # One continuous header. Colour the criteria, never imply a winning option.
            band = _blend(self.c["dark"], self.c["accent"], 0.28)
            band_ink = _ink_on(band)
        for i, r in enumerate([header, *rows]):
            for j, val in enumerate(r):
                cell = tbl.cell(i, j)
                cell.margin_left = cell.margin_right = Inches(pad)
                cell.margin_top = cell.margin_bottom = Inches(pad * 0.7)
                cell.vertical_anchor = MSO_ANCHOR.MIDDLE
                cell.fill.solid()
                _cell_rules(cell, i, self.c)
                if compare:
                    fill = band if i == 0 and j else self.c["bg"] if j or not i else self.c["tint"]
                    cell.fill.fore_color.rgb = _rgb(fill)
                elif i == 0:
                    cell.fill.fore_color.rgb = _rgb(self.c["bg"] if j != highlight else self.c["accent"])
                else:
                    cell.fill.fore_color.rgb = _rgb(self.c["tint"] if i % 2 == 0 else self.c["bg"])
                tf = cell.text_frame
                tf.word_wrap = True
                align = PP_ALIGN.RIGHT if j in numeric else PP_ALIGN.LEFT
                header_ink = self.accent_ink if j != highlight else _ink_on(self.c["accent"])
                if compare:
                    header_ink = band_ink if j else self.c["head"]
                ink = header_ink if i == 0 else self.c["head"] if j == 0 else self.c["ink"]
                if heat and j:
                    align = PP_ALIGN.CENTER
                    if i:
                        fill = heat[i - 1][j - 1]
                        cell.fill.fore_color.rgb = _rgb(fill)
                        ink = _ink_on(fill)
                for k, line in enumerate(val.split("\n")):
                    p = tf.add_paragraph() if k else tf.paragraphs[0]
                    p.alignment = align
                    if "\n" in val:
                        p.space_before = p.space_after = Pt(0)
                        p.font.size = Pt(header_pt if not i else size)
                    run = p.add_run()
                    run.text = line
                    f = run.font
                    f.name, f.size = FONT, Pt(header_pt if not i else size)
                    f.bold = i == 0 or (j == 0 and first_bold)
                    f.color.rgb = _rgb(ink)
        e["tables"] += 1
        e["data"] = [" · ".join([str(head) + " " + val if head else val
                                  for head, val in zip(header, row, strict=True)]) for row in rows]
        e["boxes"].append({"role": "table", "x": x, "y": y, "w": w, "h": round(sum(row_h), 3), "pt": size,
                           "text": " / ".join(header)[:200]})  # fmt: skip
        return sum(row_h)

    def compare(self, title: str, columns: list, rows: list, message: str = "", kicker: str = "", source=None,
                notes: str | None = None) -> None:  # fmt: skip
        """A native table. ``columns`` = 2-3 audience-facing labels in the deck language, printed verbatim
        (« Solaire », « Éolien »). ``rows`` = [(criterion, value for each option)], six criteria per page."""
        if not 2 <= len(columns or []) <= 3:
            self.problems.append(f"{self._where('compare')}: compare takes 2 or 3 options, got {len(columns or [])}. "
                                 "Use the option names as headers in the requested language. "
                                 "Put the criterion first in each row, not in columns.")
            return
        self._tables("compare", title, ["", *map(str, columns)], rows, message, kicker, source, notes)

    def table(self, title: str, header: list, rows: list, message: str = "", kicker: str = "", source=None,
              notes: str | None = None) -> None:  # fmt: skip
        """A native table with repeated headers on each slide (2–5 columns)."""
        if not 2 <= len(header or []) <= 5:
            self.problems.append(f"{self._where('table')}: a table takes 2 to 5 columns, got {len(header or [])}")
            return
        self._tables("table", title, list(map(str, header)), rows, message, kicker, source, notes)

    def _tables(self, layout, title, header, rows, message, kicker, source, notes, *, heat=None):
        compare = layout == "compare"
        # Text pasted from a spreadsheet can use CRLF. Measure and export the
        # same logical lines, including any deliberately empty paragraph.
        def cell_text(value):
            return str(value).replace("\r\n", "\n").replace("\r", "\n")

        header = [cell_text(value) for value in header]
        rows = [[cell_text(value) for value in row] for row in rows or []]
        geometry = None

        def fits(part, last):
            nonlocal geometry
            geometry = None
            if any(len(row) != len(header) for row in part):
                return True  # _table reports malformed cells, resizing cannot fix them.
            h = 3.6 if last and message else 4.5
            candidate = self._grid_geometry(header, part, W - 2 * M, h, compare)
            if sum(candidate[3]) > h + 0.01:
                return False
            geometry = candidate  # reuse the chosen widths and heights without a second round of font measurements
            return True

        for e, page, start, last in self._panels(layout, rows, title, notes, source, kicker, fits=fits):
            if compare:
                self._comparison_title(e, title, kicker)
            else:
                self._kicker(e, kicker)
                self._title(e, title)
            h = 3.6 if last and message else 4.5
            used = self._table(e, header, page, M, CONTENT_TOP + 0.15, W - 2 * M, h,
                               first_bold=compare, geometry=geometry, heat=heat[start:start + len(page)] if heat else None)
            geometry = None
            if last and message:
                self._check_text(e["_where"], "message", message)
                self._text(e, M, CONTENT_TOP + 0.35 + used, W - 2 * M, 0.85, message, (24, 22, 20), self.c["head"],
                           True, role="message")
            self._footer(e)

    def image_text(self, title: str, image: str, text: str = "", items: list | None = None, side: str = "left",
                   kicker: str = "", source=None, notes: str | None = None) -> None:  # fmt: skip
        """An uncropped picture beside text or a list of items. The copy and visual share an optical centre."""
        e = self._new("image_text", title, notes, source, kicker)
        m = self._image(e["_where"], image)
        left = side != "right"
        if image in (None, ""):
            self.problems.append(f"{e['_where']}: use an image id from images.json or a layout without a picture")
        if text:
            if items:
                self.problems.append(f"{e['_where']}: choose text= or items=, move extra details to notes=")
            self._check_text(e["_where"], "text", text)
            lines = [text]
        elif not items:
            self.problems.append(f"{e['_where']}: give text= or items= beside the picture")
            lines = []
        else:
            items = list(items)
            lines = [" — ".join(map(str, it)) if isinstance(it, (list, tuple)) else str(it) for it in items]

        def copy_height(width, size):
            return text_height(lines, width if text else width - 0.38, size, gap=0.9 * size)

        # A roomy landscape or chart gets the larger side of the spread. Yield room to longer copy before
        # stepping down font size. Keep the footer clear across the whole slide, whichever side holds the image.
        tw = W - 5.6 - 2 * M
        widths = (4.55, 5.15, 5.85) if m and m["ratio"] > 1 else ()
        for width in widths:
            if (text_height([title], width, 30, True) > 1.55
                    or (kicker and text_width(str(kicker).upper(), 14, True) > width)):
                continue
            if copy_height(width, 20) <= 3.9:
                tw = width
                break
        pw = W - 2 * M - tw
        px = 0 if left else W - pw
        tx = pw + M if left else M
        if m:
            self._picture(e, m, px, 0.3, pw, 6.4)
        # Centre the actual lines, not a box sized for the longest possible text.
        sizes = (36, 34, 32, 30, 28, 26)
        max_h = 1.55 if kicker else 2.02
        th = next((h for pt in sizes if (h := text_height([title], tw, pt, True)) <= max_h), max_h)
        bh = min(3.9, copy_height(tw, 22 if text else 21))
        y = 3.5 - (th + 0.27 + bh + (0.47 if kicker else 0)) / 2
        if kicker:
            self._text(e, tx, y, tw, 0.35, str(kicker).upper(), (14, 12), self.accent_ink, True, role="kicker")
            y += 0.47
        self._title(e, title, tx, y, tw, th, sizes=sizes)
        y += th + 0.27
        if text:
            self._text(e, tx, y, tw, bh, text, (22, 20, 18), self.c["ink"], role="text")
        elif items:
            self._items(e, items, tx, y, tw, bh, sizes=(21, 20, 18))
        self._footer(e)

    @staticmethod
    def _dated_rows(events, message=False):
        """Measure the row layout before creating a slide so dense timelines can paginate."""
        if len(events) < 2 or not all(len(ev) > 1 and str(ev[1]).strip() for ev in events):
            return None
        dates, copy = [str(ev[0]) for ev in events], [str(ev[1]) for ev in events]
        width = W - 2 * M
        if (len(events) <= 4 and all(text_width(d, 40, True) <= width / len(events) - 0.25 for d in dates)
                and all(text_height([t], width / len(events) - 0.25, 26) <= 1.4 for t in copy)):
            return None
        step = ((5.95 if message else CONTENT_BOTTOM) - CONTENT_TOP) / len(events)
        h = step - 0.12
        scale = ((46, 34), (40, 30), (34, 26), (30, 24), (26, 22), (22, 20), (20, 18), (18, 16))

        def widths(dt):
            dw = min(5.5, max(2.5, max(text_width(d, dt, True) for d in dates) + 0.12))
            return dw, width - dw - 0.55

        rows = [(CONTENT_TOP + step * i, h) for i in range(len(events))]
        for dt, pt in scale:
            dw, tw = widths(dt)
            if (all(text_height([d], dw, dt, True) <= h for d in dates)
                    and all(text_height([t], tw, pt) <= h for t in copy)):
                break
        else:
            # Keep every previously valid horizontal timeline. If even its
            # smallest captions overflow, let short rows give space to long
            # ones instead of rejecting an otherwise usable presentation.
            if all(text_height([t], width / len(events) - .24, 16) <= (1.76 if message else 2.11) for t in copy):
                return None
            for dt, pt in scale:
                dw, tw = widths(dt)
                required = [max(text_height([d], dw - .1, dt, True), text_height([t], tw - .1, pt))
                            for d, t in zip(dates, copy, strict=True)]
                spare = h - sum(required) / len(events)
                if spare < 0:
                    continue
                if not (_whole_words(dates, dw, max(required), (dt,), bold=True)
                        and _whole_words(copy, tw, max(required), (pt,))):
                    continue
                rows, y = [], CONTENT_TOP
                for height in required:
                    rows.append((y, height + spare))
                    y += height + spare + .12
                break
            else:
                return None
        return dates, copy, rows, dw, tw, dt, pt

    def _draw_dated_rows(self, e, geometry):
        dates, copy, rows, dw, tw, dt, pt = geometry
        for i, (date, text) in enumerate(zip(dates, copy, strict=True)):
            y, h = rows[i]
            self._check_text(e["_where"], "date", date)
            self._check_text(e["_where"], "event", text)
            if i:
                self._fill(e["_slide"], M, y, W - 2 * M, 0.015, self.c["hair"], e, role="rule")
            self._text(e, M, y + 0.06, dw, h, date, (dt,), self.accent_ink, True, anchor="m", role="date")
            self._text(e, M + dw + 0.55, y + 0.06, tw, h, text, (pt,), self.c["ink"], anchor="m", role="event")

    def timeline(self, title: str, events: list, kicker: str = "", source=None, notes: str | None = None,
                 *, message: str = "") -> None:
        """Consecutive dates, up to six per page. An optional takeaway closes the last page."""
        events = [(x, "") if isinstance(x, str) else tuple(x) for x in events or []]
        rows = None

        def fits(part, last):
            nonlocal rows
            rows = self._dated_rows(part, last)
            if rows:
                return True
            width = (W - 2 * M) / len(part)
            return all(text_height([str(ev[0])], width - .2, 20, True) <= .86 and
                       (len(ev) < 2 or text_height([str(ev[1])], width - .24, 16) <= (1.76 if last else 2.11))
                       for ev in part)

        for e, page, _, last in self._panels("timeline", events, title, notes, source, kicker,
                                             fits=fits if message else None):
            self._kicker(e, kicker)
            self._title(e, title)
            if not message and ART_VERSION >= 2:
                rows = self._dated_rows(page)
            self._distinct(e["_where"], [ev[1] for ev in page if len(ev) > 1])
            if rows:
                self._draw_dated_rows(e, rows)
            else:
                self._timeline_page(e, page, last and message)
            self._process_end(e, message if last else "")
            rows = None

    def _timeline_page(self, e, events, message):
        n = max(1, len(events))
        cw = (W - 2 * M) / n
        # Place the line between the first and last dates. With two bare endpoints,
        # give the interval the full width without inventing steps or intermediate events.
        interval = n == 2 and all(len(ev) == 1 or not str(ev[1]).strip() for ev in events)
        shift = .45 if message else 0
        line_y = 4.05 - shift
        inset = 0.28 if interval else cw / 2
        date_sizes = (32, 28, 26, 24, 22, 20)
        if ART_VERSION >= 2 and not interval:
            common = next((pt for pt in (72, 62, 52, 44, 38)
                           if all(text_width(str(ev[0]), pt, True) + 0.25 <= cw for ev in events)), None)
            if common:
                date_sizes = (common,)
        if interval:
            line = self._fill(e["_slide"], M + inset, 3.03, W - 2 * (M + inset), 2.22, self.c["accent"],
                              e, role="line")
            _curve(line, [(0, 1000), (600, 1000), (400, 0), (1000, 0)], 14, self.c["accent"])
        elif n > 1:
            self._fill(e["_slide"], M + inset, line_y, W - 2 * (M + inset), 0.05, self.c["hair"], e, role="line")
        for i, ev in enumerate(events):
            date, text = str(ev[0]), str(ev[1]) if len(ev) > 1 else ""
            self._check_text(e["_where"], "date", date)
            self._check_text(e["_where"], "event", text)
            x = M + i * cw
            if interval:
                self._text(e, x + (0.25 if i else 0), 3.85 if i else 2.52, cw - 0.25, 1.75, date,
                           (72, 64, 54, 46, 38, 32, 26), self.c["head"], True,
                           align="r" if i else "l", anchor="t" if i else "b", role="date")
                dot = W - M - inset if i else M + inset
                point_y = 3.03 if i else 5.25
                for r, color in ((0.26, "accent"), (0.115, "bg")):
                    self._fill(e["_slide"], dot - r, point_y - r, r * 2, r * 2, self.c[color],
                               e, MSO_SHAPE.OVAL, "dot")
            else:
                date_h = 1.25 if date_sizes[0] > 32 else 0.85
                self._text(e, x + 0.1, 3.8 - shift - date_h, cw - 0.2, date_h, date, date_sizes,
                           self.accent_ink, True, align="c", anchor="b", role="date")
                dot = x + cw / 2
                self._fill(e["_slide"], dot - 0.14, line_y - 0.115, 0.28, 0.28, self.c["accent"],
                           e, MSO_SHAPE.OVAL, "dot")
            if text.strip():
                self._text(e, x + 0.12, 4.55 - shift, cw - 0.24, 1.75 if message else 2.1, text, (24, 22, 20, 18, 16),
                           self.c["ink"], align="c", role="event")

    @staticmethod
    def _step_rows(steps, message):
        """Try numbered rows before splitting a process into extra slides. Short rows lend height to long ones."""
        if not all(len(st) > 1 and str(st[1]).strip() for st in steps):
            return None
        labels, texts = [str(st[0]) for st in steps], [str(st[1]) for st in steps]
        available = (5.95 if message else CONTENT_BOTTOM) - CONTENT_TOP
        for pt in (22, 20, 18, 17, 16):
            for label_w in (3.4, 2.85, 4.0):
                text_w = W - 2 * M - 1.0 - label_w
                heights = [max(text_height([label], label_w - .1, pt + 2, True),
                               text_height([text], text_w - .1, pt), (pt + 4) * LINE / 72)
                           for label, text in zip(labels, texts, strict=True)]
                gap = (available - sum(heights)) / len(steps)
                if (gap >= .12 and _whole_words(labels, label_w, max(heights), (pt + 2,), bold=True)
                        and _whole_words(texts, text_w, max(heights), (pt,))):
                    return pt, label_w, text_w, heights, gap
        return None

    def steps(self, title: str, steps: list, kicker: str = "", source=None, notes: str | None = None,
              *, message: str = "") -> None:
        """A process in order: steps = [(label, text)] or [label], numbered across pages."""
        steps = [tuple(s) if isinstance(s, (list, tuple)) else (str(s), "") for s in steps or []]
        rows = None

        def fits(part, last):
            nonlocal rows
            width = (W - 2 * M) / len(part) - 0.35
            h = 1.04 if last and message else 1.9
            if all(text_height([str(st[0])], width, 20, True) <= 0.96 and
                   (len(st) < 2 or text_height([str(st[1])], width, 15) <= h + 0.01) for st in part):
                return True
            if ART_VERSION >= 9:
                rows = self._step_rows(part, last and message)
            return rows is not None

        for e, page, start, last in self._panels("steps", steps, title, notes, source, kicker, fits=fits):
            self._kicker(e, kicker)
            self._title(e, title)
            self._steps_page(e, page, start, message if last else "", rows)
            rows = None

    def _steps_page(self, e, steps, start, message, rows):
        n = max(1, len(steps))
        cw = (W - 2 * M) / n
        if rows:
            pt, label_w, text_w, heights, gap = rows
            y = CONTENT_TOP
        elif n > 1:
            self._fill(e["_slide"], M + 0.45, 3.0, cw * (n - 1), 0.05, self.c["hair"], e, role="line")
        self._distinct(e["_where"], [st[1] for st in steps if len(st) > 1 and st[1]])
        for i, st in enumerate(steps):
            label, text = str(st[0]), str(st[1]) if len(st) > 1 else ""
            self._check_text(e["_where"], "step", f"{label} {text}")
            self._check_text(e["_where"], "step label", label)
            if rows:
                if i:
                    self._fill(e["_slide"], M, y, W - 2 * M, .015, self.c["hair"], e, role="rule")
                top, h = y + gap / 2, heights[i]
                self._text(e, M, top, .58, h, str(start + i + 1), (pt + 4,), self.accent_ink,
                           True, anchor="m", role="step-number")
                self._text(e, M + .72, top, label_w, h, label, (pt + 2,), self.c["head"],
                           True, anchor="m", role="step-label")
                self._text(e, M + 1 + label_w, top, text_w, h, text, (pt,), anchor="m", role="step-text")
                y += h + gap
                continue
            x = M + i * cw
            circle = self._fill(e["_slide"], x, 2.57, 0.9, 0.9, self.c["accent"], e, MSO_SHAPE.OVAL, "dot")
            self._text(e, x, 2.57, 0.9, 0.9, str(start + i + 1), (28, 24, 20), _ink_on(self.c["accent"]),
                       True, "c", "m", role="step-number", shape=circle)
            self._text(e, x, 3.8, cw - 0.35, 0.95, label, (26, 24, 22, 20), self.c["head"], True, role="step-label")
            if text:
                self._text(e, x, 4.8, cw - 0.35, 1.04 if message else 1.9, text, (20, 18, 16, 15),
                           self.c["ink"], role="step-text")
        self._process_end(e, message)

    def _process_end(self, e, message):
        if message:
            self._check_text(e["_where"], "message", message)
            self._fill(e["_slide"], M, 5.95, 0.07, 0.75, self.c["accent"], e)
            self._text(e, M + 0.25, 5.95, W - 2 * M - 0.25, 0.75, message, (22, 20, 18),
                       self.c["head"], True, anchor="m", role="message")
        self._footer(e)

    def flow(self, title: str, stages: list, message: str = "", kicker: str = "", source=None,
             notes: str | None = None) -> None:
        """A continuous chain of 2–5 native PowerPoint arrows, each (short label, explanation)."""
        where = self._where("flow")
        if not (2 <= len(stages or []) <= 5 and all(isinstance(s, (tuple, list)) and len(s) == 2
                                                    and all(str(x or "").strip() for x in s) for s in stages)):
            self.problems.append(f"{where}: use 2–5 (label, explanation) pairs. For longer processes use d.steps().")
            return
        labels, texts = zip(*[(str(a), str(b)) for a, b in stages], strict=True)
        n = len(labels)
        width = (W - 2 * M) / n
        available = (5.95 if message else CONTENT_BOTTOM) - CONTENT_TOP
        head = _whole_words(labels, width - .42, 1, (28, 26, 24, 22, 20, 18, 16), bold=True)
        body = _whole_words(texts, width - .24, available - 1.95, (22, 20, 18, 17, 16))
        if not head or not body:
            # Keep all words in order when the captions need more measure than the arrows can give them.
            self.steps(title, stages, kicker=kicker, source=source, notes=notes, message=message)
            return
        self._distinct(where, texts)
        e = self._new("flow", title, notes, source, kicker)
        self._kicker(e, kicker)
        self._title(e, title)
        height = max(text_height([t], width - .34, body) for t in texts)
        top = CONTENT_TOP + (available - 1.7 - height) / 2
        for i, (label, text) in enumerate(zip(labels, texts, strict=True)):
            self._check_text(where, "stage label", label)
            self._check_text(where, "stage explanation", text)
            x = M + i * width
            fill = _blend(self.c["tint"], self.accent_ink, i / (n - 1))
            arrow = self._fill(e["_slide"], x, top, width, 1.35, fill,
                               shape=MSO_SHAPE.CHEVRON if i else MSO_SHAPE.PENTAGON)
            arrow.adjustments[0] = .18
            arrow.name = label
            self._text(e, x, top, width, 1.35, label, (head,), _ink_on(fill), True, align="c", anchor="m",
                       role="step-label", shape=arrow)
            self._text(e, x + .12, top + 1.7, width - .24, height, text, (body,), align="c", role="step-text")
        self._process_end(e, message)

    def roadmap(self, title: str, phases: list, tasks: list, message: str = "", kicker: str = "", source=None,
                notes: str | None = None) -> None:
        """Gantt chart by period. Task = (name, first period, last period), inclusive and counting from one."""
        where = self._where("roadmap")
        if (not isinstance(phases, (tuple, list)) or not 2 <= len(phases) <= 6
                or not all(str(p or "").strip() for p in phases)):
            self.problems.append(f"{where}: use 2–6 short period names, in chronological order")
            return
        phases = list(map(str, phases))
        self._distinct(where, phases)
        for p in phases:
            self._check_text(where, "period", p)
        for t in tasks or []:
            if not (isinstance(t, (tuple, list)) and len(t) == 3 and str(t[0] or "").strip()
                    and type(t[1]) is type(t[2]) is int and 1 <= t[1] <= t[2] <= len(phases)):
                self.problems.append(f"{where}: give each task as (label, first, last) with period numbers "
                                     f"from 1 to {len(phases)}, first <= last")
                return
        label_w = 3.9
        left = M + label_w + .22
        width = (W - M - left) / len(phases)
        header = _whole_words(phases, width - .08, .58, (21, 20, 18, 16, 15), bold=True)
        if not header:
            self.problems.append(f"{where}: shorten period names so each fits above its column")
            return

        for e, page, start, last, row, pt, top in self._labelled_rows(
                "roadmap", tasks, title, notes, source, kicker, message, label_w):
            height = len(page) * row
            for col, phase in enumerate(phases):
                x = left + col * width
                if col % 2 == 0:
                    self._fill(e["_slide"], x, top, width, height, self.c["tint"], e, role="period-band")
                self._text(e, x + .04, top - .67, width - .08, .58, phase, (header,), self.accent_ink,
                           True, align="c", anchor="m", role="period")
            for i, (label, first, end) in enumerate(page):
                y = top + row * i
                self._fill(e["_slide"], M, y, W - 2 * M, .012, self.c["hair"], e, role="rule")
                self._text(e, M, y, label_w, row, str(label), (pt,), self.c["head"], True, anchor="m", role="task")
                bar_h = min(.38, row * .5)
                fill = _blend(self.accent_ink, self.c["accent2"], (start + i) / max(1, len(tasks) - 1))
                bar = self._fill(e["_slide"], left + width * (first - 1) + .05, y + (row - bar_h) / 2,
                                 width * (end - first + 1) - .1, bar_h, _legible(fill, self.c["tint"], 3),
                                 e, MSO_SHAPE.ROUNDED_RECTANGLE, "duration")
                span = phases[first - 1] + (" – " + phases[end - 1] if end > first else "")
                bar.name = f"{label} · {span}"
                e["data"].append(bar.name)
            self._process_end(e, message if last else "")

    def _labelled_rows(self, layout, rows, title, notes, source, kicker, message, label_w):
        """Paginate an editable horizontal plot without breaking a category or losing its shared axis."""
        def measure(part, last):
            room = (5.85 if last and message else CONTENT_BOTTOM) - 2.71
            row = min(room / len(part), 1.35)
            return row, _whole_words([str(t[0]) for t in part], label_w, row - .085, (22, 20, 18, 16), bold=True)

        for e, page, start, last in self._panels(layout, rows, title, notes, source, kicker,
                                                fits=lambda part, last: measure(part, last)[1]):
            self._kicker(e, kicker)
            self._title(e, title)
            row, pt = measure(page, last)
            if not pt:
                self.problems.append(f"{e['_where']}: shorten the row label « {str(page[0][0])[:50]} »")
                return
            height = len(page) * row
            top = 2.71 + ((5.85 if last and message else CONTENT_BOTTOM) - 2.71 - height) / 2
            for item in page:
                self._check_text(e["_where"], "row label", item[0])
            e["data"] = []
            yield e, page, start, last, row, pt, top

    def _measurements(self, layout, columns, rows, unit):
        """Use one scale and retain all supplied digits on every continuation, including constant series."""
        where = self._where(layout)
        limit = 2 if layout == "dumbbell" else 6
        if (not isinstance(columns, (tuple, list)) or not 2 <= len(columns) <= limit
                or not all(str(c).strip() and c is not None for c in columns)):
            self.problems.append(f"{where}: give {'two' if limit == 2 else '2–6'} short column labels")
            return
        names = list(map(str, columns))
        self._distinct(where, names)
        for name in names:
            self._check_text(where, "column", name)
        self._check_text(where, "unit", unit)
        if not (isinstance(rows, (tuple, list)) and rows and all(
                isinstance(r, (tuple, list)) and len(r) == len(names) + 1 and str(r[0]).strip() and r[0] is not None
                and all(type(v) in (float, int) and math.isfinite(v) for v in r[1:]) for r in rows)):
            self.problems.append(f"{where}: each row needs a label and {len(names)} finite numbers, "
                                 "in column order. Give the unit separately.")
            return
        values = [v for r in rows for v in r[1:]]
        low, high = min(values), max(values)
        if not math.isfinite(high - low):
            self.problems.append(f"{where}: the numeric range is too large to represent")
            return

        def display(v):
            value = str(v).replace(".", ",") if self.lang == "fr" else str(v)
            return f"{value} {unit}".rstrip()

        labels = [[str(r[0]), *map(display, r[1:])] for r in rows]
        scaled = [[(v - low) / (high - low) if high > low else .5 for v in r[1:]] for r in rows]
        return names, labels, scaled, (display(low), display(high))

    def heatmap(self, title: str, columns: list, rows: list, unit: str = "", message: str = "", kicker: str = "",
                source=None, notes: str | None = None) -> None:
        """A native table of comparable measures. Colour encodes magnitude, never a good/bad judgment."""
        data = self._measurements("heatmap", columns, rows, unit)
        if data:
            names, labels, scaled, _ = data
            base = self.c["tint"]
            peak = _legible(self.accent_ink, base, 7)
            heat = [[_blend(base, peak, value) for value in row] for row in scaled]
            self._tables("heatmap", title, ["", *names], labels, message, kicker, source, notes, heat=heat)

    def _marker(self, e, x, y, color, filled, name, role):
        size = .15 if filled else .25
        point = self._fill(e["_slide"], x - size / 2, y - size / 2, size, size,
                           color if filled else self.c["bg"], e, MSO_SHAPE.OVAL, role)
        point.name = name
        if not filled:
            point.line.color.rgb = _rgb(color)
            point.line.width = Pt(2)

    def dumbbell(self, title: str, periods: list, rows: list, unit: str = "", message: str = "", kicker: str = "",
                 source=None, notes: str | None = None) -> None:
        """Paired measurements as editable dots and lines, with exact values in two aligned columns."""
        data = self._measurements("dumbbell", periods, rows, unit)
        if not data:
            return
        names, labels, scaled, axis = data
        label_w, left, right = 3.05, M + 3.9, W - M - 4.12
        header = _whole_words(names, 1.28, .55, (20, 18, 16, 15, 14), bold=True)
        value_pt = _whole_words([v for r in labels for v in r[1:]], 1.56, .38, (21, 20, 18, 16, 14), bold=True)
        if not header or not value_pt:
            self.problems.append(f"{self._where('dumbbell')}: use shorter period labels or d.compare() for wide values")
            return
        colors = (self.c["head"], _legible(self.c["accent"], self.c["bg"]))
        for e, page, start, last, row, pt, top in self._labelled_rows(
                "dumbbell", labels, title, notes, source, kicker, message, label_w):
            positions = [left, right] if axis[0] != axis[1] else [(left + right) / 2]
            for x, label in zip(positions, axis, strict=False):
                self._text(e, x - .78, top - .58, 1.56, .45, label, (16, 14), self.c["ink"],
                           align="c", anchor="m", role="axis")
            for j, name in enumerate(names):
                x = W - M - 3.28 + j * 1.68
                self._marker(e, x + .14, top - .355, colors[j], j, name, "key")
                self._text(e, x + .32, top - .63, 1.28, .55, name, (header,), colors[j], True,
                           align="c", anchor="m", role="period")
            for i, (category, a, b) in enumerate(page):
                y = top + i * row
                mid = y + row / 2
                self._text(e, M, y, label_w, row, category, (pt,), self.c["head"], True, anchor="m", role="category")
                self._fill(e["_slide"], left, mid - .009, right - left, .018, self.c["hair"], e, role="rule")
                xs = [left + v * (right - left) for v in scaled[start + i]]
                if abs(xs[1] - xs[0]) > .01:
                    self._fill(e["_slide"], min(xs), mid - .028, abs(xs[1] - xs[0]), .056, colors[1], e, role="span")
                for j, v in enumerate((a, b)):
                    self._marker(e, xs[j], mid, colors[j], j, f"{category} · {names[j]} {v}", "point")
                    self._text(e, W - M - 3.26 + j * 1.68, y, 1.56, row, v, (value_pt,), colors[j], bool(j),
                               align="c", anchor="m", role="amount")
                e["data"].append(f"{category} · {names[0]} {a} · {names[1]} {b}")
            self._process_end(e, message if last else "")

    def chart(self, title: str, kind: str, categories: list, series: dict, message: str = "", unit: str = "",
              kicker: str = "", source=None, notes: str | None = None, focus=None, *, x_label: str = "",
              sizes: dict | None = None) -> None:
        """A native editable chart. For scatter and bubble, categories are numeric X coordinates and series
        contains the Y values. Bubble requires sizes keyed by series name. Other charts take category labels.
        ``series`` {name: [numbers]} (pie and doughnut: one series); ``message``: the takeaway shown large beside it
        (« +12 % en un an »); ``unit``: shown on the labels (« M€ », « % »). On a single bar or column
        series, ``focus`` gives the exact category name(s) to emphasise, without reordering the source."""
        e = self._new("chart", title, notes, source, kicker)
        where = e["_where"]
        self._kicker(e, kicker)
        self._title(e, title)
        ct = CHART_KINDS.get(str(kind))
        if ct is None:
            self.problems.append(f"{where}: chart kind {kind!r} unknown: {', '.join(CHART_KINDS)}")
            ct = XL_CHART_TYPE.COLUMN_CLUSTERED
        xs = list(categories or [])
        cats = [str(c) for c in xs]
        ser = dict(series or {})
        selected = set()
        if focus:
            selected = {str(c) for c in (focus if isinstance(focus, (tuple, list)) else [focus])}
            if kind not in ("bar", "column") or len(ser) != 1:
                self.problems.append(f"{where}: focus needs a single bar or column series. Remove focus here.")
            if any(cats.count(name) != 1 for name in selected):
                self.problems.append(f"{where}: focus must name unique categories exactly as in categories. "
                                     "Use the same spelling or remove focus.")
        if not cats or not ser:
            self.problems.append(f"{where}: a chart needs categories and at least one series")
        ok = bool(cats and ser)
        for name, vals in ser.items():
            vals = ser[name] = list(vals or [])
            if len(vals) != len(cats):
                self.problems.append(f"{where}: series « {name} » has {len(vals)} values for {len(cats)} categories")
                ok = False
            if not all(isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) for v in vals):
                self.problems.append(f"{where}: series « {name} » must hold finite numbers only (no text, NaN or %)")
                ok = False
        if kind in ("pie", "doughnut") and len(ser) != 1:
            self.problems.append(f"{where}: a {kind} chart takes exactly one series")
            ok = False
        if kind in XY_KINDS:
            if not all(type(v) in (float, int) and math.isfinite(v) for v in xs):
                self.problems.append(f"{where}: {kind} requires numeric X coordinates in categories, not labels")
                ok = False
            self._check_text(where, "X axis", x_label)
        elif len(cats) > 12:
            self.problems.append(f"{where}: {len(cats)} categories, at most 12")
        if kind == "bubble":
            if not (isinstance(sizes, dict) and sizes.keys() == ser.keys()
                    and all(isinstance(s, (list, tuple)) and len(s) == len(xs)
                            and all(type(v) in (float, int) and math.isfinite(v) and v > 0 for v in s)
                            for s in sizes.values())):
                self.problems.append(f"{where}: bubble requires sizes matching each series, one positive number per point")
                ok = False
        elif sizes is not None:
            self.problems.append(f"{where}: sizes is only for a bubble chart")
        if ok and kind in ("percent_area", "percent_bar", "percent_column"):
            if any(min(col) < 0 or max(col) <= 0 for col in zip(*ser.values(), strict=True)):
                self.problems.append(f"{where}: 100% stacks need nonnegative parts and a positive total in every category")
                ok = False
        if ok and kind in ("area", "stacked_area", "percent_area") and len(cats) < 2:
            self.problems.append(f"{where}: area needs at least two categories to show the change")
            ok = False
        if ok and kind in ("radar", "radar_filled") and (len(cats) < 3 or any(min(v) < 0 for v in ser.values())):
            self.problems.append(f"{where}: radar requires three or more axes with nonnegative, comparable measures")
            ok = False
            ok = False
        if ok and kind in ("pie", "doughnut"):
            values = next(iter(ser.values()))
            if min(values) < 0 or max(values) <= 0:
                self.problems.append(f"{where}: {kind} needs nonnegative parts with a positive total. "
                                     "Use bar or column to show negative values")
                ok = False
        wide = ((kind in EXTENDED_CHARTS and kind not in ("radar", "radar_filled"))
                or kind in ("bar", "pie", "doughnut", "radar", "radar_filled")
                and any(text_width(c, 14) > 2.8 for c in cats))
        grid = axis_only = False
        side = None
        if ok:
            dec = _decimals(ser.values())
            negative = any(v < 0 for vals in ser.values() for v in vals)
            if ART_VERSION >= 8 and kind == "doughnut" and len(cats) > 6:
                side = _ring_column(cats, next(iter(ser.values())), dec, unit)
                wide = wide or side is not None
            if kind in ("column", "line", "stacked", "bar"):
                table_fits, label_width = _chart_spacing(cats, ser, dec, unit)
                if kind == "bar":
                    # Adjacent grouped bars can be shorter than a line of type.
                    axis_only = len(ser) * len(cats) > 10
                    wide = wide or axis_only or label_width > 1.4
                elif len(ser) > 1 or len(cats) >= 8 or (label_width + 0.12) * len(cats) > 6.7:
                    # Use a live data table when labels would overlap. Impress places it at
                    # zero (over negative columns) and splits overlong keys into fragments.
                    # Fall back to a keyed plot with units on the axis in those cases.
                    wide = True
                    grid = table_fits and not negative and len(ser) <= 5
                    axis_only = not grid
        cw = 7.9 if message and not wide else W - 2 * M
        ch = 3.8 if message and wide else 4.6
        if side and side[0] < 0.02 * cw + 0.94 * ch + 0.4:
            self.problems.append(f"{where}: not enough space for the doughnut and its values. "
                                 "Shorten category names or the unit, or use a bar chart.")
            ok = False
        if ok:
            num = "#,##0" + ("." + "0" * dec if dec else "")
            fmt = num + (f' "{unit}"' if unit else "")
            # python-pptx interpolates the number format into the chart XML verbatim.
            # Add literal units such as "R&D" through the XML text API instead.
            safe_fmt = num if any(c in fmt for c in "<>&") else fmt
            if kind in XY_KINDS:
                data = BubbleChartData() if kind == "bubble" else XyChartData()
                for name, vals in ser.items():
                    points = data.add_series(str(name), number_format=safe_fmt)
                    for j, (x, y) in enumerate(zip(xs, vals, strict=True)):
                        if kind == "bubble":
                            points.add_data_point(x, y, sizes[name][j])
                        else:
                            points.add_data_point(x, y)
            else:
                data = CategoryChartData(number_format=safe_fmt)
                data.categories = cats
                for name, vals in ser.items():
                    data.add_series(str(name), [float(v) for v in vals])
            gf = e["_slide"].shapes.add_chart(ct, Inches(M), Inches(CONTENT_TOP), Inches(cw), Inches(ch), data)
            if safe_fmt != fmt:
                for code in gf.chart._chartSpace.xpath(".//c:numCache/c:formatCode"):
                    code.text = fmt
            if kind in XY_KINDS:
                # python-pptx also copies Y's currency or unit to the X and size caches.
                for tag in ("xVal", "bubbleSize"):
                    for code in gf.chart._chartSpace.xpath(f".//c:{tag}/c:numRef/c:numCache/c:formatCode"):
                        code.text = "General"
                if x_label:
                    frame = gf.chart.category_axis.axis_title.text_frame
                    frame.text = str(x_label)
                    frame.paragraphs[0].font.size = Pt(13)
            self._style_chart(gf.chart, str(kind), fmt, len(ser), grid=grid, negative=negative,
                              axis_fmt=_axis_format(kind, ser, unit) if axis_only or kind in EXTENDED_CHARTS else None)
            if kind == "doughnut":
                _ring_labels(gf.chart, cw, ch, self.c["ink"], side)
            if selected and kind in ("bar", "column") and len(ser) == 1:
                muted = _legible(self.c["hair"], self.c["bg"], 2.4)
                for i, point in enumerate(gf.chart.series[0].points):
                    fill = point.format.fill
                    fill.solid()
                    fill.fore_color.rgb = _rgb(self.accent_ink if cats[i] in selected else muted)
            e["charts"] += 1
            e["data"] = [f"{name} " + " · ".join(f"{cat} {v} {unit}".rstrip()
                                                  for cat, v in zip(cats, vals, strict=True))
                         for name, vals in ser.items()]
            if kind in XY_KINDS:
                e["data"] = [f"{name} " + " · ".join(
                    f"{x_label or 'X'}={x}, Y={v} {unit}".rstrip()
                    + (f", size={sizes[name][j]}" if kind == "bubble" else "")
                    for j, (x, v) in enumerate(zip(xs, vals, strict=True))) for name, vals in ser.items()]
            e["boxes"].append({"role": "chart", "x": M, "y": CONTENT_TOP, "w": cw, "h": ch})
        if message:
            self._check_text(where, "message", message)
            if wide:
                self._text(e, M, CONTENT_TOP + ch + 0.1, cw, 0.9, message, (24, 22, 20, 18),
                           self.accent_ink, True, anchor="m", role="message")
            else:
                x = M + cw + 0.45
                self._text(e, x, CONTENT_TOP + 0.2, W - M - x, 4.2, message, (32, 30, 28, 26, 24, 22),
                           self.accent_ink, True, anchor="m", role="message")
        self._footer(e)

    def _style_chart(self, chart, kind: str, fmt: str, nser: int, *, grid: bool, negative: bool,
                     axis_fmt: str | None) -> None:
        colors = self.c["chart"].split(",")
        chart.has_title = False
        chart.font.name, chart.font.size = FONT, Pt(14)
        chart.font.color.rgb = _rgb(self.c["ink"])
        plot = chart.plots[0]
        if kind in EXTENDED_CHARTS:
            self._style_extended(chart, kind, axis_fmt, negative)
            return
        if kind in ("pie", "doughnut"):
            if ART_VERSION >= 8:
                colors = _slice_colors(colors, len(plot.series[0].values), self.c["bg"])
            chart.has_legend = True
            chart.legend.position = XL_LEGEND_POSITION.RIGHT
            chart.legend.include_in_layout = False
            chart.legend.font.size = Pt(14)
            plot.has_data_labels = True
            dl = plot.data_labels
            dl.show_value = True  # doughnut defaults to false even with data labels enabled
            dl.number_format, dl.number_format_is_linked = fmt, False
            dl.font.size, dl.font.bold = Pt(14), True
            dl.font.color.rgb = _rgb(self.c["ink"])
            dl.position = XL_LABEL_POSITION.OUTSIDE_END if kind == "pie" else XL_LABEL_POSITION.CENTER
            for i, pt in enumerate(plot.series[0].points):
                fill = colors[i % len(colors)]
                pt.format.fill.solid()
                pt.format.fill.fore_color.rgb = _rgb(fill)
                if kind == "doughnut":
                    label = pt.data_label
                    label.font.size, label.font.bold = Pt(14), True
                    label.font.color.rgb = _rgb(_ink_on(fill))
            return
        chart.has_legend = (nser > 1 or bool(axis_fmt)) and not grid
        if chart.has_legend:
            chart.legend.position = XL_LEGEND_POSITION.BOTTOM
            chart.legend.include_in_layout = False
            chart.legend.font.size = Pt(14)
        for i, s in enumerate(plot.series):
            col = _rgb(colors[i % len(colors)])
            if kind == "line":
                s.format.line.color.rgb = _rgb(_legible(str(col), self.c["bg"], 3.0))
                s.format.line.width = Pt(3)
                s.smooth = False
                if nser > 1:
                    symbols = (XL_MARKER_STYLE.CIRCLE, XL_MARKER_STYLE.DIAMOND, XL_MARKER_STYLE.TRIANGLE,
                               XL_MARKER_STYLE.SQUARE)
                    s.marker.style = symbols[i % len(symbols)]
                    s.marker.size = 7
            else:
                # With the Office default, some Impress versions flip negative bars
                # *and their labels* above zero. Set the native series flag explicitly.
                s.invert_if_negative = False
                s.format.fill.solid()
                s.format.fill.fore_color.rgb = col
        if kind in ("column", "bar", "stacked"):
            try:
                plot.gap_width = 60
                if kind == "stacked":
                    plot.overlap = 100
            except AttributeError:
                pass
        plot.has_data_labels = not (grid or axis_fmt)
        if grid:
            _chart_table(chart, len(plot.series[0].values))
        elif not axis_fmt:
            dl = plot.data_labels
            dl.number_format, dl.number_format_is_linked = fmt, False
            dl.font.size, dl.font.bold = Pt(14), True
            dl.font.color.rgb = _rgb(self.c["head"] if kind != "stacked" else _ink_on(colors[0]))
            if kind in ("column", "bar"):
                dl.position = XL_LABEL_POSITION.OUTSIDE_END
            elif kind == "line":
                dl.position = XL_LABEL_POSITION.ABOVE
        va, ca = chart.value_axis, chart.category_axis
        direct = kind == "bar" and not negative and nser == 1 and not axis_fmt
        va.has_major_gridlines = not direct
        if grid and self.dark_theme:
            # Impress extends the white table under the left axis. Put the labels
            # on the right so the lowest tick stays entirely on the dark slide.
            va.tick_label_position = XL_TICK_LABEL_POSITION.HIGH
        if kind == "bar":
            # PowerPoint's default plots the first item at the bottom, contradicting a ranked list.
            ca.reverse_order = True
            if direct:
                va.tick_label_position = XL_TICK_LABEL_POSITION.NONE
        if kind != "line" and not negative:
            va.minimum_scale = 0
        if negative:
            ca.tick_label_position = XL_TICK_LABEL_POSITION.LOW
        if not direct:
            va.major_gridlines.format.line.color.rgb = _rgb(self.c["hair"])
        va.format.line.fill.background()
        va.tick_labels.font.size = Pt(12)
        va.tick_labels.font.color.rgb = _rgb(self.c["muted"])
        va.tick_labels.number_format, va.tick_labels.number_format_is_linked = axis_fmt or "General", False
        ca.tick_labels.font.size = Pt(14)
        ca.format.line.color.rgb = _rgb(self.c["hair"])

    def _style_extended(self, chart, kind, axis_fmt, negative):
        """Format native plots, leaving category order, Excel source data and automatic bounds live."""
        plot = chart.plots[0]
        # python-pptx emits signed IDs. OOXML requires unsignedInt, but Impress can
        # conflate two values above INT_MAX and then label X with Y's units.
        refs = {}
        for node in chart._chartSpace.xpath(".//c:axId|.//c:crossAx"):
            node.set("val", refs.setdefault(node.get("val"), str(len(refs) + 1)))
        chart.has_legend = True
        chart.legend.position = XL_LEGEND_POSITION.BOTTOM
        chart.legend.include_in_layout = False
        chart.legend.font.size = Pt(14)
        chart.legend.font.color.rgb = _rgb(self.c["ink"])
        colors = _slice_colors(self.c["chart"].split(","), len(plot.series), self.c["bg"])
        bars = kind in ("stacked_bar", "percent_bar", "percent_column")
        radar = kind in ("radar", "radar_filled")
        if radar:
            # The stock writer also adds a line-chart-only smoothing flag to radar series.
            for flag in chart._chartSpace.xpath(".//c:radarChart/c:ser/c:smooth"):
                flag.getparent().remove(flag)
            chart.legend.position = XL_LEGEND_POSITION.RIGHT
        if bars:
            plot.gap_width, plot.overlap = 60, 100
        if kind == "bubble":
            plot.bubble_scale = 60
        for i, series in enumerate(plot.series):
            col = _rgb(_legible(colors[i % len(colors)], self.c["bg"], 3.0))
            if kind == "scatter":
                symbols = (XL_MARKER_STYLE.CIRCLE, XL_MARKER_STYLE.DIAMOND, XL_MARKER_STYLE.TRIANGLE,
                           XL_MARKER_STYLE.SQUARE)
                series.marker.style = symbols[i % len(symbols)]
                series.marker.size = 9
                series.marker.format.fill.solid()
                series.marker.format.fill.fore_color.rgb = col
                series.marker.format.line.color.rgb = col
                series.format.line.fill.background()
                continue
            if bars:
                series.invert_if_negative = False
            if kind != "radar":
                series.format.fill.solid()
                series.format.fill.fore_color.rgb = col
            if kind in ("area", "bubble", "radar", "radar_filled"):
                series.format.line.color.rgb = col
                series.format.line.width = Pt(2.5 if radar else 1.5)
                # A second filled series must not hide a preceding one.
                for fill in series._element.xpath("./c:spPr/a:solidFill/a:srgbClr"):
                    alpha = 37000 if radar or kind == "area" else 60000
                    fill.append(parse_xml(f'<a:alpha {nsdecls("a")} val="{alpha}"/>'))
        va, ca = chart.value_axis, chart.category_axis
        if kind.startswith("percent_"):
            axis_fmt = "0%"
            va.maximum_scale = 1
        if kind not in XY_KINDS and not negative:
            va.minimum_scale = 0
        if kind in ("stacked_bar", "percent_bar"):
            ca.reverse_order = True
        if negative or kind in XY_KINDS:
            ca.tick_label_position = XL_TICK_LABEL_POSITION.LOW
        if kind in XY_KINDS:
            ca.tick_labels.number_format = "General"
            va.tick_label_position = XL_TICK_LABEL_POSITION.LOW
        va.tick_labels.number_format, va.tick_labels.number_format_is_linked = axis_fmt, False
        va.has_major_gridlines = True
        va.major_gridlines.format.line.color.rgb = _rgb(self.c["hair"])
        for axis in (ca, va):
            axis.tick_labels.font.size = Pt(13)
            axis.tick_labels.font.color.rgb = _rgb(self.c["ink"])
            axis.format.line.color.rgb = _rgb(self.c["hair"])

    def quote(self, text: str, author: str, role: str = "", title: str = "", source=None,
              notes: str | None = None) -> None:  # fmt: skip
        """A quotation that carries the slide (≤ 45 words, a real quote from your sources, with its author)."""
        e = self._new("quote", title or author, notes, source, bg="tint")
        self._check_text(e["_where"], "quote", text)
        who = str(author) + (f", {role}" if role else "")
        heading = ART_VERSION >= 10 and title and _copy_key(title) not in (_copy_key(author), _copy_key(who))
        if heading:
            # The title placeholder drives both the outline and the editable title in the slide.
            self._title(e, title)
            self._text(e, M, 2.0, .95, 1.3, "\u201c", (72,), self.accent_ink, True, role="mark")
        else:
            self._text(e, M + 0.2, 0.3, 1.5, 1.65, "\u201c", (96,), self.accent_ink, True, role="mark")
        self._text(e, M + 1.0, 2.0, W - 2 * M - 1.6, 2.9, str(text), (34, 32, 30, 28, 26, 24), self.c["head"],
                   italic=True, anchor="m", role="quote")  # fmt: skip
        if heading:
            self._check_text(e["_where"], "attribution", who)
            self._text(e, M + 1.0, 5.15, W - 2 * M - 1.6, 1.1, who, (22, 20, 18), self.accent_ink,
                       True, role="attribution")
        else:
            self._title(e, who, M + 1.0, 5.15, W - 2 * M - 1.6, 0.6, self.accent_ink, (22, 20, 18), anchor="t")
        self._footer(e)

    def closing(self, title: str, takeaways: list, call: str = "", notes: str | None = None, source=None) -> None:
        """Up to four takeaways per page, with an optional final call to action."""
        # A bare field label is not an action. Keep any specific instruction, including
        # ones beginning with these words, and never strip the speaker's own notes.
        if ART_VERSION >= 2 and _copy_key(call).rstrip(" :") in {
            "le prochain pas", "prochain pas", "prochaine étape", "prochaines étapes", "la prochaine étape",
            "appel à l’action", "appel à l'action", "the next step", "next step", "next steps", "call to action",
        }:
            call = ""

        def fits(part, last):
            height = (3.3 if last and call else 4.2) / len(part) - 0.12
            return all(text_height([str(t)], W - 2 * M - 1.0, 18) <= height + 0.01 for t in part)

        for e, page, start, last in self._panels("closing", list(takeaways or []), title, notes, source, fits=fits):
            self._closing_page(e, page, start, call if last else "")

    def _closing_page(self, e, tk, start, call):
        title = e["title"]
        e["_dark"] = True
        s = e["_slide"]
        tall = ART_VERSION >= 2 and text_height([title], W - 2 * M, 32, True) > 1.0
        self._title(e, title, M, 0.50 if tall else 0.7, W - 2 * M, 1.42 if tall else 1.0, "FFFFFF", (36, 34, 32))
        y = 2.1
        avail = 3.3 if call else 4.2
        hh = avail / max(1, len(tk))
        for i, t in enumerate(tk):
            self._check_text(e["_where"], "takeaway", t)
            if len(tk) == 1:
                if not str(t).strip() or _copy_key(t) == _copy_key(title):
                    self.problems.append(f"{e['_where']}: give the reason behind the title or drop this slide")
                self._text(e, M, y, W - 2 * M, avail, str(t), (36, 32, 28, 24), self.c["on-dark"],
                           anchor="m", role="takeaway")
                continue
            self._text(e, M, y + i * hh, 0.8, 0.6, f"{start + i + 1:02d}", (26, 24, 20), self.c["accent2"], True, role="index")
            self._text(e, M + 1.0, y + i * hh + 0.04, W - 2 * M - 1.0, hh - 0.12, str(t), (24, 22, 20, 18), "FFFFFF",
                       role="takeaway")  # fmt: skip
        if call:
            self._check_text(e["_where"], "call", call)
            self._fill(s, M, 5.75, W - 2 * M, 0.03, self.c["on-dark"], e, role="rule")
            self._text(e, M, 5.95, W - 2 * M, 0.8, call, (26, 24, 22, 20), self.c["accent2"], True, role="call")
        self._footer(e)

    def custom(self, title: str, kicker: str = "", source=None, notes: str | None = None):
        """The escape hatch: a slide with Bird's title, background, footer and notes, returned as a python-pptx
        slide to draw on freely (``d.area`` is the content box: x, y, w, h in inches; ``d.c`` the colours;
        use ``pptx.util.Inches``). Alternatively use draw and label with percentages of this area."""
        e = self._new("custom", title, notes, source, kicker)
        self._kicker(e, kicker)
        self._title(e, title)
        self.area = (M, CONTENT_TOP, W - 2 * M, CONTENT_BOTTOM - CONTENT_TOP)
        e["_custom"] = True
        self._footer(e)
        return e["_slide"]

    def _custom_ink(self, entry, x, y, w, h, ink, role, large):
        """Check the actual surface under a caption, credit or label, including native edits to the slide."""
        left, top, right, bottom = map(Inches, (x, y, x + w, y + h))
        # Skip earlier transparent labels in one pass, without rebuilding every PowerPoint object per label.
        layers = entry["_slide"].shapes._spTree.xpath(
            "./p:pic | ./p:sp[not(p:spPr/a:noFill)] | ./p:graphicFrame | ./p:grpSp | ./p:cxnSp"
        )
        for shape in reversed(layers):
            sx, sy, sw, sh = shape.x, shape.y, shape.cx, shape.cy
            if None in (sx, sy, sw, sh) or shape.rot:
                return ink
            # A shape's origin and extent are rounded separately, sometimes differing by one EMU.
            if sx >= right - 1 or sy >= bottom - 1 or sx + sw <= left + 1 or sy + sh <= top + 1:
                continue
            # Only trust one opaque rectangle covering the whole text. Images, partial overlaps,
            # gradients, alpha and colour transforms all leave the author's choice untouched.
            if sx > left + 1 or sy > top + 1 or sx + sw < right - 1 or sy + sh < bottom - 1:
                return ink
            fills = shape.xpath('self::p:sp/p:spPr[a:prstGeom[@prst="rect"]]/a:solidFill/a:srgbClr[not(*)]/@val')
            if not fills:
                return ink
            bg = fills[0]
            if role == "credit":
                return ink if _contrast(ink, bg) >= 4.5 else _legible(ink, bg, 7)
            if _contrast(ink, bg) >= (3 if large else 4.5):
                return ink
            # Invert with the theme's paper first, keeping a stronger hierarchy than the small credits.
            return self.c["bg"] if _contrast(self.c["bg"], bg) >= 7 else _ink_on(bg)
        return ink

    def _custom_box(self, x, y, w, h, color):
        """Resolve the current drawing surface, its percentage grid and an opaque solid colour."""
        if self.slides and self.slides[-1]["layout"] == "cover":
            self.problems.append("Deck: d.photo, d.draw and d.label only work on a custom content slide. " + _COVER_HELP)
            return None
        if not self.slides or self.slides[-1]["layout"] != "custom":
            self.problems.append("Deck: call d.custom(title) before d.draw, d.label or d.photo")
            return None
        e = self.slides[-1]
        if (not all(type(v) in (int, float) and 0 <= v <= 100 for v in (x, y, w, h))
                or not w or not h or x + w > 100 + 1e-9 or y + h > 100 + 1e-9):
            self.problems.append(f"{e['_where']}: keep x, y, x + w and y + h in 0–100 %, with positive w and h")
            return None
        rgb = self.c.get(color, color) if isinstance(color, str) else ""
        if not re.fullmatch(r"#?[0-9a-fA-F]{6}", rgb):
            self.problems.append(f"{e['_where']}: use a palette colour like 'accent' or an opaque RRGGBB colour")
            return None
        left, top, width, height = self.area
        return e, left + width * x / 100, top + height * y / 100, width * w / 100, height * h / 100, rgb.lstrip("#")

    def photo(self, image, x, y, w, h, *, caption="", fit="contain", focus=(50, 50)):
        """One editable picture in a custom layout. Keep the whole image by default.

        For an explicit cover crop, focus=(0, 50) preserves the left edge, (100, 50) the right.
        Registered credits and alt text follow the picture. No filenames or URLs are opened here.
        """
        box = self._custom_box(x, y, w, h, "ink")
        if box is None:
            return None
        e, x, y, w, h, _ = box
        if (fit not in ("contain", "cover") or not isinstance(focus, (tuple, list)) or len(focus) != 2
                or not all(type(v) in (int, float) and 0 <= v <= 100 for v in focus)):
            self.problems.append(f"{e['_where']}: d.photo needs fit='contain' or 'cover' and focus=(x, y) in 0–100 %")
            return None
        if not image:
            self.problems.append(f"{e['_where']}: d.photo needs an available image id")
            return None
        m = self._image(e["_where"], image)
        if not m:
            return None
        crop = None
        if fit == "cover" and not m.get("logo") and m.get("kind") not in ("chart", "map"):
            crop = (focus[0] / 100, focus[1] / 100)
        caption = str(caption or "").strip()
        if caption:
            self._check_text(e["_where"], "caption", caption)
            for size in (18, 16, 14):
                if any(text_width(word, size, True) > w for word in caption.split()):
                    continue
                height = text_height([caption], w, size, True)
                if height + .16 < h:
                    break
            else:
                self.problems.append(f"{e['_where']}: enlarge the picture slot to fit its caption")
                return None
            self._text(e, x, y + h - height, w, height, caption, (size,), self.c["ink"], True, "c", "m", role="text")
            h -= height + .16
        return self._picture(e, m, x, y, w, h, crop=crop)

    def draw(self, shape, x, y, w, h, color="accent"):
        """Place an editable PowerPoint shape on the current custom slide. A circle fits centred in its box."""
        box = self._custom_box(x, y, w, h, color)
        if box is None:
            return None
        e, x, y, w, h, rgb = box
        kinds = {"rect": MSO_SHAPE.RECTANGLE, "circle": MSO_SHAPE.OVAL, "oval": MSO_SHAPE.OVAL,
                 "triangle": MSO_SHAPE.ISOSCELES_TRIANGLE, "arrow": MSO_SHAPE.RIGHT_ARROW,
                 "up_arrow": MSO_SHAPE.UP_ARROW, "trapezoid": MSO_SHAPE.TRAPEZOID}
        if not isinstance(shape, str) or shape not in kinds:
            self.problems.append(f"{e['_where']}: d.draw shape must be one of {', '.join(kinds)}")
            return None
        if shape == "circle":
            side = min(w, h)
            x, y, w, h = x + (w - side) / 2, y + (h - side) / 2, side, side
        return self._fill(e["_slide"], x, y, w, h, rgb, e, shape=kinds[shape], role="drawing")

    def label(self, text, x, y, w, h, size=20, color="ink", bold=False, align="center"):
        """Add editable, measured text. Labels enter the same fit, notes and overlap checks as other slide text."""
        box = self._custom_box(x, y, w, h, color)
        if box is None:
            return None
        e, x, y, w, h, rgb = box
        if align not in ("left", "center", "right"):
            self.problems.append(f"{e['_where']}: d.label align must be left, center or right")
            return None
        if type(size) not in (int, float) or not FLOOR <= size <= 120:
            self.problems.append(f"{e['_where']}: d.label size must be between {FLOOR} and 120 pt")
            return None
        text = str(text if text is not None else "").strip()
        if not text:
            self.problems.append(f"{e['_where']}: give d.label non-empty text")
            return None
        self._check_text(e["_where"], "label", text)
        # A tall, narrow box must not disguise an over-wide word by stacking individual letters.
        bold = bool(bold)
        sizes = [size, *range(math.ceil(size) - 1, FLOOR - 1, -1)]
        for i, s in enumerate(sizes):
            if all(text_width(word, s, bold) <= w for word in text.split()):
                return self._text(e, x, y, w, h, text.splitlines(), sizes[i:], rgb, bold, align[0], "m", role="text")
        self.problems.append(f"{e['_where']}: a label word does not fit even at {FLOOR} pt: widen its box")
        return None

    # ------------------------------------------------------------ the end

    def _notes(self, e, *, include_references=False) -> str:
        given = e.get("_notes")
        if e.get("_custom") and e["_slide"].has_notes_slide:
            # A script can use the python-pptx slide returned by custom() directly.
            frame = e["_slide"].notes_slide.notes_text_frame
            if frame is not None and frame.text and frame.text != e["notes"]:
                given = e["_notes"] = frame.text
        if given and not include_references and not (e["sources"] and e["layout"] in ("cover", "section")):
            return str(given)
        texts = [b.get("text") for b in e["boxes"] if b.get("role") in ("message", "value", "label", "item", "event",
                 "date", "takeaway", "call", "quote", "text", "subtitle", "step-label", "step-text", "context",
                 "detail", "column-title", "attribution") and b.get("text")]
        lines = [str(given)] if given else [e["title"], *e.get("_facts", texts), *e.get("data", [])]
        if e["sources"]:
            references = []
            for citation in e["sources"]:
                match = re.match(r"^\[(\d+)\] ", citation)
                url = self.sources.get(int(match[1]), {}).get("url") if match and include_references else ""
                references.append(f"{citation} — {url}" if url else citation)
            lines.append(f"{self.w['sources']} : " + " · ".join(references))
        for im in e["images"]:
            if im.get("credit"):
                lines.append(im["credit"])
        return "\n".join(x for x in lines if x)

    def _sources_slide(self) -> None:
        cited = [n for n in sorted(self.sources) if n in self.cited]
        # A generated illustration is already labelled on its slide and in the notes.
        # It is not a documentary source and does not warrant an extra slide.
        creds = [self.images[i] for i in self.credited if self.images.get(i, {}).get("credit")
                 and self.images[i].get("kind") != "generated"]
        if not cited and not creds:
            return
        lines = [f"[{n}] {self.sources[n]['title']}" + (f" — {self.sources[n]['url']}" if self.sources[n]["url"]
                                                       else "") for n in cited]  # fmt: skip
        lines += [str(m["credit"]) if re.match(r"(?i)(photo|image|graphique|chart|carte|map|illustration)\b",
                                                str(m["credit"])) else f"{self.w['photo']} : {m['credit']}"
                  for m in creds]  # fmt: skip
        width, height = W - 2 * M, 4.6
        # Keep compact indexes as they were. For a longer bibliography, measure each entry together
        # with its address. Break between sources, never between a source and its address or credit.
        pages = [lines]
        if len(lines) > 12 or text_height(lines, width, 12, gap=.4 * 12) > height:
            heights = [text_height([line], width - .25, 14) + .4 * 14 / 72 for line in lines]
            pages, start = [], 0
            remaining = sum(heights)
            while start < len(lines):
                if len(pages) >= MAX_CONTENT_SLIDES:
                    self.problems.append("Too many source pages. Use d.save(sources_slide=False) for references in notes.")
                    return
                # Balance the remaining lines, then check that the actual group fits the page.
                count = len(lines) - start
                groups = max(math.ceil(count / 12), math.ceil(remaining / height))
                used, end = 0, start
                for i in range(start, start + math.ceil(count / groups)):
                    if used + heights[i] > height and i > start:
                        break
                    used, end = used + heights[i], i + 1
                pages.append(lines[start:end])
                remaining -= used
                start = end
        title = self.w["sources"] + (" et crédits" if creds and self.lang == "fr" else " and credits" if creds else "")
        for i, page in enumerate(pages, 1):
            e = self._new("sources", self.w["sources"], None)
            if i > 1:
                e["continuation"] = True
            self._title(e, title if len(pages) == 1 else f"{title}   {i} / {len(pages)}")
            self._text(e, M, CONTENT_TOP, width, height, page, (16, 15, 14, 12), self.c["ink"], gap=.4,
                       role="source-list")
            self._footer(e)

    def save(self, path: str = "out.pptx", *, sources_slide: bool = True) -> str:
        """Write the deck and manifest. For an exact slide count, sources_slide=False keeps all
        references in the respective slides' notes and their short credits on the slides."""
        if not self.slides:
            self.problems.append("Deck: no slide: call d.cover() then the slides")
        content = [s for s in self.slides if s["layout"] not in ("cover", "sources")]
        if self.slides and self.slides[0]["layout"] != "cover":
            self.problems.insert(0, "Deck: the first slide should be d.cover(). " + _COVER_HELP)
        if len(content) > MAX_CONTENT_SLIDES:
            self.problems.append(f"Deck: {len(content)} slides, at most {MAX_CONTENT_SLIDES}")
        if sources_slide and not any(s["layout"] == "sources" for s in self.slides):
            self._sources_slide()
        if self.problems:
            raise DeckError("\n".join(dict.fromkeys(self.problems)))
        for e in self.slides:
            e["notes"] = self._notes(e, include_references=not sources_slide or e.get("_short_refs", False))
            e["_slide"].notes_slide.notes_text_frame.text = e["notes"]
        props = self.prs.core_properties
        props.title, props.author = self.title[:200], "Bird"
        props.subject = self.subtitle[:200]
        self.prs.save(os.path.join(self.folder, path))
        manifest = {"title": self.title, "subtitle": self.subtitle, "theme": self.theme, "motif": self.motif,
                    "lang": self.lang, "art_version": ART_VERSION,
                    "slides": [{k: v for k, v in e.items() if not k.startswith("_")} for e in self.slides],
                    "sources": {str(n): s for n, s in self.sources.items() if n in self.cited},
                    "images": [{"id": i, "credit": self.images[i].get("credit", "")} for i in self.credited]}  # fmt: skip
        with open(os.path.join(self.folder, "deck.json"), "w", encoding="utf-8") as fh:
            json.dump(manifest, fh, ensure_ascii=False)
        return path


def emu(inches: float) -> Emu:
    """Inches as EMU (for custom slides)."""
    return Inches(inches)
