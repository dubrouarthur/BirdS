"""Design tokens: ONE source for the colours and type of a deck, a document or a site, whatever renders it.

Before (89a9d9d) the five themes lived in four hand-kept copies: the office engine's ``THEMES`` (17 keys), the deck
exporter's ``PALETTES`` (11 keys), the demo illustrations' ``_PALETTES`` (4 RGB tuples) and canvas.css (``.cvt-*``,
the ``--d-*`` variables). ``PRESETS`` holds those exact values once; ``office.THEMES``, ``deck_pptx.PALETTES`` and
``images._PALETTES`` are now built from it (byte-identical: tests/test_tokens.py), canvas.css is checked against it.

A document may carry its own tokens (``doc["tokens"]``: the user's brand colours and fonts, set by an edit such as
« mets les couleurs : violet #6D28D9 et police Poppins »). ``resolve`` turns preset + overrides into one ``Palette``:
pure and deterministic, every colour derived in OKLCH (soft tints, the dark heading colour of the accent's hue, chart
series by hue steps) and clamped for legibility (text ≥ 4.5:1, large text and UI ≥ 3:1, WCAG 2.x), each clamp named
in ``repairs`` (FR and EN) so the version can say « orange #FF5500 assombri à #D94800 pour la lisibilité du texte ».
The emitters then give every renderer the same values: ``office_c`` (Word, the office engine), ``pptx_palette``,
``image_palette``, ``css_vars`` (the canvas preview, applied with CSSOM ``setProperty``: the app's CSP forbids inline
style attributes, not CSSOM) and ``kit_css`` (a site's ``tokens.css``, with its dark-mode block).

The base theme of a document stays ``doc["theme"]`` (the theme menu, the exports, every test); the tokens hold only
what the person changed on top of it. No tokens: the preset, byte for byte.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from typing import Literal

_HEX6 = "^#[0-9A-Fa-f]{6}$"
# the fonts a document may name: bundled (static/fonts, SIL OFL 1.1) so the preview never contacts a third party; the
# office files name the font and its fallback (Calibri / Georgia) for a computer that lacks it
FONTS: dict[str, dict[str, str]] = {
    "Carlito": {"file": "carlito", "licence": "OFL-1.1", "category": "sans", "office": "Calibri",
                "licence_file": "OFL.txt"},
    "Georgia": {"file": "", "licence": "system", "category": "serif", "office": "Georgia", "licence_file": ""},
    "Inter": {"file": "inter", "licence": "OFL-1.1", "category": "sans", "office": "Calibri",
              "licence_file": "OFL-inter.txt"},
    "Poppins": {"file": "poppins", "licence": "OFL-1.1", "category": "geometric", "office": "Calibri",
                "licence_file": "OFL-poppins.txt"},
    "Source Serif 4": {"file": "sourceserif4", "licence": "OFL-1.1", "category": "serif", "office": "Georgia",
                       "licence_file": "OFL-sourceserif4.txt"},
}  # fmt: skip
SAFE_FONTS = tuple(FONTS)
DENSITIES = ("airy", "normal", "compact")
RADII = ("none", "soft", "round")
_COLOR_KEYS = ("accent", "accent2", "ink", "paper")

# ------------------------------------------------------------------ the presets: the four former copies, verbatim
# deck: deck_pptx.PALETTES = canvas.css --d-*; office: office.THEMES; image: images._PALETTES (dark, accent, light,
# soft); pos / neg: canvas.css --t-pos / --t-neg; head_font: deck_pptx.HEAD_FONT (Carlito is Calibri's metric twin)
PRESETS: dict[str, dict] = {
    "corporate": {
        "deck": {"bg": "FFFFFF", "ink": "121A2E", "head": "0B1B3F", "accent": "1E5BD8", "muted": "586078",
                 "soft": "E2E9F8", "tint": "F4F6FB", "hair": "D9DEE8", "dark": "0B1B3F", "on-dark": "C9D3EA",
                 "accent2": "5BD69B"},
        "office": {"NAVY": "0B1B3F", "BLUE": "1E5BD8", "INK": "121A2E", "MUTED": "586078", "SOFT": "E2E9F8",
                   "TINT": "F4F6FB", "POS": "5BD69B", "POS_T": "EEFAF3", "ON_DARK": "C9D3EA", "ON_DARK2": "8FA0C8",
                   "HAIR": "D9DEE8", "SUB": "39435C", "DARK_LINE": "24366B", "BG": "FFFFFF", "ACCENT2": "5BD69B",
                   "CHART": "1E5BD8,0B1B3F,0F9E7A,C27A2C,7C83F2,586078"},
        "image": ((11, 27, 63), (30, 91, 216), (127, 164, 238), (226, 233, 248)),
        "pos": "1A8A5A", "neg": "B23B2A", "head_font": "Carlito",
    },
    "modern": {
        "deck": {"bg": "FFFFFF", "ink": "0F172A", "head": "111827", "accent": "0D9488", "muted": "64748B",
                 "soft": "CCFBF1", "tint": "F1F5F9", "hair": "E2E8F0", "dark": "111827", "on-dark": "CBD5E1",
                 "accent2": "6366F1"},
        "office": {"NAVY": "111827", "BLUE": "0D9488", "INK": "0F172A", "MUTED": "64748B", "SOFT": "CCFBF1",
                   "TINT": "F1F5F9", "POS": "5EEAD4", "POS_T": "ECFDF5", "ON_DARK": "CBD5E1", "ON_DARK2": "94A3B8",
                   "HAIR": "E2E8F0", "SUB": "334155", "DARK_LINE": "1F2937", "BG": "FFFFFF", "ACCENT2": "6366F1",
                   "CHART": "0D9488,6366F1,111827,B3611F,A58418,64748B"},
        "image": ((17, 24, 39), (13, 148, 136), (99, 102, 241), (204, 251, 241)),
        "pos": "0F8A6A", "neg": "B23B2A", "head_font": "Carlito",
    },
    "warm": {
        "deck": {"bg": "FFFCF8", "ink": "2B1D16", "head": "3B1F14", "accent": "C2410C", "muted": "7C6A5E",
                 "soft": "FDE7D7", "tint": "F8EEE4", "hair": "EADFD3", "dark": "3B1F14", "on-dark": "F3E5D8",
                 "accent2": "E8A26B"},
        "office": {"NAVY": "3B1F14", "BLUE": "C2410C", "INK": "2B1D16", "MUTED": "7C6A5E", "SOFT": "FDE7D7",
                   "TINT": "F8EEE4", "POS": "F2B25C", "POS_T": "FEF3E2", "ON_DARK": "F3E5D8", "ON_DARK2": "C9AE98",
                   "HAIR": "EADFD3", "SUB": "5A4336", "DARK_LINE": "5A3A2A", "BG": "FFFCF8", "ACCENT2": "E8A26B",
                   "CHART": "C2410C,3B1F14,A58418,9A6B4F,4E8F57,7C6A5E"},
        "image": ((59, 31, 20), (194, 65, 12), (232, 162, 107), (253, 231, 215)),
        "pos": "2F7D4F", "neg": "B23B2A", "head_font": "Georgia",
    },
    "forest": {
        "deck": {"bg": "FBFCF8", "ink": "14231B", "head": "12301F", "accent": "2E7D52", "muted": "5C6B61",
                 "soft": "DDEED6", "tint": "F2F7EF", "hair": "DCE5DA", "dark": "12301F", "on-dark": "D3E6D5",
                 "accent2": "C9A227"},
        "office": {"NAVY": "12301F", "BLUE": "2E7D52", "INK": "14231B", "MUTED": "5C6B61", "SOFT": "DDEED6",
                   "TINT": "F2F7EF", "POS": "8FC484", "POS_T": "EEF7EA", "ON_DARK": "D3E6D5", "ON_DARK2": "93B39C",
                   "HAIR": "DCE5DA", "SUB": "34473B", "DARK_LINE": "24503A", "BG": "FBFCF8", "ACCENT2": "C9A227",
                   "CHART": "2E7D52,12301F,5B7BB8,A58418,B3611F,5C6B61"},
        "image": ((16, 42, 30), (46, 125, 82), (143, 196, 132), (221, 238, 214)),
        "pos": "1F7A4A", "neg": "B23B2A", "head_font": "Carlito",
    },
    "night": {
        "deck": {"bg": "0F1424", "ink": "E8ECF5", "head": "FFFFFF", "accent": "7FA4FF", "muted": "9AA4BC",
                 "soft": "232B42", "tint": "161C2E", "hair": "2A3350", "dark": "070A14", "on-dark": "C9D3EA",
                 "accent2": "A78BFA"},
        "office": {"NAVY": "0A0E1A", "BLUE": "5B8DEF", "INK": "E8ECF5", "MUTED": "9AA4BC", "SOFT": "232B42",
                   "TINT": "161C2E", "POS": "5BD69B", "POS_T": "15302A", "ON_DARK": "C9D3EA", "ON_DARK2": "8FA0C8",
                   "HAIR": "2A3350", "SUB": "C9D3EA", "DARK_LINE": "24366B", "BG": "0F1424", "ACCENT2": "A78BFA",
                   "CHART": "5B8DEF,A78BFA,5BD69B,F2B25C,7FA4EE,9AA4BC"},
        "image": ((10, 14, 26), (91, 141, 239), (167, 139, 250), (40, 48, 72)),
        "pos": "5BD69B", "neg": "FF8A7A", "head_font": "Carlito",
    },
    # Additional Office palettes shared by the canvas and native generators.
    "atlas": {
        "deck": {"bg": "F9FCFA", "ink": "152B2D", "head": "073B40", "accent": "006962", "muted": "4B6261",
                 "soft": "CFEDE3", "tint": "EDF6F2", "hair": "CBDDD8", "dark": "073337", "on-dark": "C7E8DE",
                 "accent2": "FF9D52"},
        "office": {"NAVY": "073B40", "BLUE": "006962", "INK": "152B2D", "MUTED": "4B6261", "SOFT": "CFEDE3",
                   "TINT": "EDF6F2", "POS": "FF9D52", "POS_T": "EDF6F2", "ON_DARK": "C7E8DE", "ON_DARK2": "FF9D52",
                   "HAIR": "CBDDD8", "SUB": "4B6261", "DARK_LINE": "006962", "BG": "F9FCFA", "ACCENT2": "FF9D52",
                   "CHART": "006962,DE671C,3457A4,883859,66873E,455459"},
        "image": ((7, 51, 55), (0, 105, 98), (255, 157, 82), (207, 237, 227)),
        "pos": "166A4E", "neg": "B13429", "head_font": "Carlito",
    },
    "iris": {
        "deck": {"bg": "FBFAFF", "ink": "231F3B", "head": "292055", "accent": "5D42BD", "muted": "625D76",
                 "soft": "E6E1FA", "tint": "F3F0FB", "hair": "DCD6ED", "dark": "251E51", "on-dark": "E1DBFC",
                 "accent2": "B5A2FF"},
        "office": {"NAVY": "292055", "BLUE": "5D42BD", "INK": "231F3B", "MUTED": "625D76", "SOFT": "E6E1FA",
                   "TINT": "F3F0FB", "POS": "B5A2FF", "POS_T": "F3F0FB", "ON_DARK": "E1DBFC", "ON_DARK2": "B5A2FF",
                   "HAIR": "DCD6ED", "SUB": "625D76", "DARK_LINE": "5D42BD", "BG": "FBFAFF", "ACCENT2": "B5A2FF",
                   "CHART": "5D42BD,00766F,BD543D,31497E,AD497F,645D74"},
        "image": ((37, 30, 81), (93, 66, 189), (181, 162, 255), (230, 225, 250)),
        "pos": "166A4E", "neg": "B13429", "head_font": "Carlito",
    },
    "print": {
        "deck": {"bg": "FFFCF3", "ink": "21201C", "head": "1B1B1A", "accent": "B6321E", "muted": "645F55",
                 "soft": "F7E3D7", "tint": "F7F3E9", "hair": "DDD5C6", "dark": "1B1B1A", "on-dark": "EDE5D2",
                 "accent2": "FF6847"},
        "office": {"NAVY": "1B1B1A", "BLUE": "B6321E", "INK": "21201C", "MUTED": "645F55", "SOFT": "F7E3D7",
                   "TINT": "F7F3E9", "POS": "FF6847", "POS_T": "F7F3E9", "ON_DARK": "EDE5D2", "ON_DARK2": "FF6847",
                   "HAIR": "DDD5C6", "SUB": "645F55", "DARK_LINE": "B6321E", "BG": "FFFCF3", "ACCENT2": "FF6847",
                   "CHART": "B6321E,272724,326477,9E7429,50644C,785A8D"},
        "image": ((27, 27, 26), (182, 50, 30), (255, 104, 71), (247, 227, 215)),
        "pos": "166A4E", "neg": "B13429", "head_font": "Georgia",
    },
    "rosewood": {
        "deck": {"bg": "FFFAF8", "ink": "311E25", "head": "532237", "accent": "982753", "muted": "705562",
                 "soft": "F6DBE1", "tint": "FBF0EF", "hair": "E8D2D7", "dark": "44192C", "on-dark": "F4DBDF",
                 "accent2": "FFACBB"},
        "office": {"NAVY": "532237", "BLUE": "982753", "INK": "311E25", "MUTED": "705562", "SOFT": "F6DBE1",
                   "TINT": "FBF0EF", "POS": "FFACBB", "POS_T": "FBF0EF", "ON_DARK": "F4DBDF", "ON_DARK2": "FFACBB",
                   "HAIR": "E8D2D7", "SUB": "705562", "DARK_LINE": "982753", "BG": "FFFAF8", "ACCENT2": "FFACBB",
                   "CHART": "982753,176D6D,B06D36,4A5798,684A65,756257"},
        "image": ((68, 25, 44), (152, 39, 83), (255, 172, 187), (246, 219, 225)),
        "pos": "166A4E", "neg": "B13429", "head_font": "Georgia",
    },
    "tide": {
        "deck": {"bg": "FAFCFF", "ink": "162C45", "head": "112F67", "accent": "154FC0", "muted": "516280",
                 "soft": "D7E8FE", "tint": "EDF5FB", "hair": "C8DAEB", "dark": "092B61", "on-dark": "CFE3FF",
                 "accent2": "61E6C7"},
        "office": {"NAVY": "112F67", "BLUE": "154FC0", "INK": "162C45", "MUTED": "516280", "SOFT": "D7E8FE",
                   "TINT": "EDF5FB", "POS": "61E6C7", "POS_T": "EDF5FB", "ON_DARK": "CFE3FF", "ON_DARK2": "61E6C7",
                   "HAIR": "C8DAEB", "SUB": "516280", "DARK_LINE": "154FC0", "BG": "FAFCFF", "ACCENT2": "61E6C7",
                   "CHART": "154FC0,008272,AD483A,6E4BA4,B47B1A,465669"},
        "image": ((9, 43, 97), (21, 79, 192), (97, 230, 199), (215, 232, 254)),
        "pos": "166A4E", "neg": "B13429", "head_font": "Carlito",
    },
    "citron": {
        "deck": {"bg": "FBFCF6", "ink": "20251F", "head": "242F24", "accent": "4C6417", "muted": "525E4C",
                 "soft": "E6F3C1", "tint": "F2F6E7", "hair": "D4DFBE", "dark": "191F1C", "on-dark": "D8E6CB",
                 "accent2": "D4FA58"},
        "office": {"NAVY": "242F24", "BLUE": "4C6417", "INK": "20251F", "MUTED": "525E4C", "SOFT": "E6F3C1",
                   "TINT": "F2F6E7", "POS": "D4FA58", "POS_T": "F2F6E7", "ON_DARK": "D8E6CB", "ON_DARK2": "D4FA58",
                   "HAIR": "D4DFBE", "SUB": "525E4C", "DARK_LINE": "4C6417", "BG": "FBFCF6", "ACCENT2": "D4FA58",
                   "CHART": "4C6417,275B98,B74D29,723866,0E7573,8C621C"},
        "image": ((25, 31, 28), (76, 100, 23), (212, 250, 88), (230, 243, 193)),
        "pos": "166A4E", "neg": "B13429", "head_font": "Carlito",
    },
    "sienna": {
        "deck": {"bg": "FFFBF7", "ink": "35251D", "head": "592F21", "accent": "A04124", "muted": "67554D",
                 "soft": "DBEDF6", "tint": "F8F1EB", "hair": "E5D5CA", "dark": "492418", "on-dark": "FFE2D0",
                 "accent2": "9CDAFF"},
        "office": {"NAVY": "592F21", "BLUE": "A04124", "INK": "35251D", "MUTED": "67554D", "SOFT": "DBEDF6",
                   "TINT": "F8F1EB", "POS": "9CDAFF", "POS_T": "F8F1EB", "ON_DARK": "FFE2D0", "ON_DARK2": "9CDAFF",
                   "HAIR": "E5D5CA", "SUB": "67554D", "DARK_LINE": "A04124", "BG": "FFFBF7", "ACCENT2": "9CDAFF",
                   "CHART": "A04124,1A6895,697732,693D79,167266,99601C"},
        "image": ((73, 36, 24), (160, 65, 36), (156, 218, 255), (219, 237, 246)),
        "pos": "166A4E", "neg": "B13429", "head_font": "Georgia",
    },
    "lagoon": {
        "deck": {"bg": "F6FCFB", "ink": "102E34", "head": "073742", "accent": "006C72", "muted": "4C6264",
                 "soft": "CEEFEA", "tint": "E9F7F2", "hair": "BDDAD6", "dark": "042F39", "on-dark": "BFEFE9",
                 "accent2": "FF9B55"},
        "office": {"NAVY": "073742", "BLUE": "006C72", "INK": "102E34", "MUTED": "4C6264", "SOFT": "CEEFEA",
                   "TINT": "E9F7F2", "POS": "FF9B55", "POS_T": "E9F7F2", "ON_DARK": "BFEFE9", "ON_DARK2": "FF9B55",
                   "HAIR": "BDDAD6", "SUB": "4C6264", "DARK_LINE": "006C72", "BG": "F6FCFB", "ACCENT2": "FF9B55",
                   "CHART": "006C72,B94916,4D4BAC,926421,994977,30794B"},
        "image": ((4, 47, 57), (0, 108, 114), (255, 155, 85), (206, 239, 234)),
        "pos": "166A4E", "neg": "B13429", "head_font": "Carlito",
    },
    "alpine": {
        "deck": {"bg": "F7FAFA", "ink": "162925", "head": "14352D", "accent": "146243", "muted": "485C55",
                 "soft": "D8EDE0", "tint": "EDF4EF", "hair": "C5D7D1", "dark": "0D2B26", "on-dark": "DEF1E1",
                 "accent2": "9FDBFE"},
        "office": {"NAVY": "14352D", "BLUE": "146243", "INK": "162925", "MUTED": "485C55", "SOFT": "D8EDE0",
                   "TINT": "EDF4EF", "POS": "9FDBFE", "POS_T": "EDF4EF", "ON_DARK": "DEF1E1", "ON_DARK2": "9FDBFE",
                   "HAIR": "C5D7D1", "SUB": "485C55", "DARK_LINE": "146243", "BG": "F7FAFA", "ACCENT2": "9FDBFE",
                   "CHART": "146243,2368A0,B4552C,69559F,907015,9C406A"},
        "image": ((13, 43, 38), (20, 98, 67), (159, 219, 254), (216, 237, 224)),
        "pos": "166A4E", "neg": "B13429", "head_font": "Georgia",
    },
    "dune": {
        "deck": {"bg": "FFFAF1", "ink": "362411", "head": "442918", "accent": "925110", "muted": "6F5843",
                 "soft": "F8E5C5", "tint": "FAF0DE", "hair": "D9CDB6", "dark": "341D10", "on-dark": "F7E6C7",
                 "accent2": "FFCF67"},
        "office": {"NAVY": "442918", "BLUE": "925110", "INK": "362411", "MUTED": "6F5843", "SOFT": "F8E5C5",
                   "TINT": "FAF0DE", "POS": "FFCF67", "POS_T": "FAF0DE", "ON_DARK": "F7E6C7", "ON_DARK2": "FFCF67",
                   "HAIR": "D9CDB6", "SUB": "6F5843", "DARK_LINE": "925110", "BG": "FFFAF1", "ACCENT2": "FFCF67",
                   "CHART": "925110,1B7577,7A4177,A93627,507328,2F5593"},
        "image": ((52, 29, 16), (146, 81, 16), (255, 207, 103), (248, 229, 197)),
        "pos": "166A4E", "neg": "B13429", "head_font": "Georgia",
    },
    "prism": {
        "deck": {"bg": "FAF9FF", "ink": "17192E", "head": "211947", "accent": "4332C1", "muted": "555478",
                 "soft": "DDDCFF", "tint": "F1F0FC", "hair": "D5D0ED", "dark": "1C123D", "on-dark": "E6DBFF",
                 "accent2": "FB82D3"},
        "office": {"NAVY": "211947", "BLUE": "4332C1", "INK": "17192E", "MUTED": "555478", "SOFT": "DDDCFF",
                   "TINT": "F1F0FC", "POS": "FB82D3", "POS_T": "F1F0FC", "ON_DARK": "E6DBFF", "ON_DARK2": "FB82D3",
                   "HAIR": "D5D0ED", "SUB": "555478", "DARK_LINE": "4332C1", "BG": "FAF9FF", "ACCENT2": "FB82D3",
                   "CHART": "4332C1,A72866,05796A,A2580D,0761A7,7D438E"},
        "image": ((28, 18, 61), (67, 50, 193), (251, 130, 211), (221, 220, 255)),
        "pos": "166A4E", "neg": "B13429", "head_font": "Carlito",
    },
    "signal": {
        "deck": {"bg": "FFFDFA", "ink": "161920", "head": "101936", "accent": "C03016", "muted": "535866",
                 "soft": "FFE1D4", "tint": "F9F0EB", "hair": "DECCC2", "dark": "101936", "on-dark": "DDE7FF",
                 "accent2": "FFA06D"},
        "office": {"NAVY": "101936", "BLUE": "C03016", "INK": "161920", "MUTED": "535866", "SOFT": "FFE1D4",
                   "TINT": "F9F0EB", "POS": "FFA06D", "POS_T": "F9F0EB", "ON_DARK": "DDE7FF", "ON_DARK2": "FFA06D",
                   "HAIR": "DECCC2", "SUB": "535866", "DARK_LINE": "C03016", "BG": "FFFDFA", "ACCENT2": "FFA06D",
                   "CHART": "C03016,1E4685,0F766F,88387C,936218,5A6924"},
        "image": ((16, 25, 54), (192, 48, 22), (255, 160, 109), (255, 225, 212)),
        "pos": "166A4E", "neg": "B13429", "head_font": "Carlito",
    },
    "linen": {
        "deck": {"bg": "F8F8EE", "ink": "282A22", "head": "29392A", "accent": "475F3E", "muted": "545B50",
                 "soft": "E2EAD7", "tint": "F0F1E5", "hair": "D4D8C6", "dark": "242F26", "on-dark": "DDE8CD",
                 "accent2": "C5DA97"},
        "office": {"NAVY": "29392A", "BLUE": "475F3E", "INK": "282A22", "MUTED": "545B50", "SOFT": "E2EAD7",
                   "TINT": "F0F1E5", "POS": "C5DA97", "POS_T": "F0F1E5", "ON_DARK": "DDE8CD", "ON_DARK2": "C5DA97",
                   "HAIR": "D4D8C6", "SUB": "545B50", "DARK_LINE": "475F3E", "BG": "F8F8EE", "ACCENT2": "C5DA97",
                   "CHART": "475F3E,974C32,225D7C,895980,95670E,066F66"},
        "image": ((36, 47, 38), (71, 95, 62), (197, 218, 151), (226, 234, 215)),
        "pos": "166A4E", "neg": "B13429", "head_font": "Georgia",
    },
    "orchid": {
        "deck": {"bg": "FFF9FE", "ink": "332133", "head": "401735", "accent": "8E2868", "muted": "6E5266",
                 "soft": "F6DEEE", "tint": "F8EFF5", "hair": "E5D2E0", "dark": "321329", "on-dark": "FAE2F1",
                 "accent2": "D9ACFF"},
        "office": {"NAVY": "401735", "BLUE": "8E2868", "INK": "332133", "MUTED": "6E5266", "SOFT": "F6DEEE",
                   "TINT": "F8EFF5", "POS": "D9ACFF", "POS_T": "F8EFF5", "ON_DARK": "FAE2F1", "ON_DARK2": "D9ACFF",
                   "HAIR": "E5D2E0", "SUB": "6E5266", "DARK_LINE": "8E2868", "BG": "FFF9FE", "ACCENT2": "D9ACFF",
                   "CHART": "8E2868,1A7874,5848A1,A3541B,587223,226590"},
        "image": ((50, 19, 41), (142, 40, 104), (217, 172, 255), (246, 222, 238)),
        "pos": "166A4E", "neg": "B13429", "head_font": "Georgia",
    },
    "copper": {
        "deck": {"bg": "F9FBFB", "ink": "172A2C", "head": "0C343B", "accent": "974525", "muted": "4D6264",
                 "soft": "F3DFCF", "tint": "F5F0E9", "hair": "D5DCD9", "dark": "072F35", "on-dark": "CCECE7",
                 "accent2": "F6B17A"},
        "office": {"NAVY": "0C343B", "BLUE": "974525", "INK": "172A2C", "MUTED": "4D6264", "SOFT": "F3DFCF",
                   "TINT": "F5F0E9", "POS": "F6B17A", "POS_T": "F5F0E9", "ON_DARK": "CCECE7", "ON_DARK2": "F6B17A",
                   "HAIR": "D5DCD9", "SUB": "4D6264", "DARK_LINE": "974525", "BG": "F9FBFB", "ACCENT2": "F6B17A",
                   "CHART": "974525,146374,5650A1,8C670B,9C4167,33733D"},
        "image": ((7, 47, 53), (151, 69, 37), (246, 177, 122), (243, 223, 207)),
        "pos": "166A4E", "neg": "B13429", "head_font": "Carlito",
    },
}  # fmt: skip

# One catalogue for the DSL, tool schemas, user preferences and preview/export.
BASES = tuple(PRESETS)
Theme = Literal[*BASES]
THEME_NAMES = {
    "corporate": {"fr": "Sobre", "en": "Corporate"},
    "modern": {"fr": "Moderne", "en": "Modern"},
    "warm": {"fr": "Chaleureux", "en": "Warm"},
    "forest": {"fr": "Forêt", "en": "Forest"},
    "night": {"fr": "Nuit", "en": "Night"},
    "atlas": {"fr": "Atlas", "en": "Atlas"},
    "iris": {"fr": "Iris", "en": "Iris"},
    "print": {"fr": "Presse", "en": "Press"},
    "rosewood": {"fr": "Palissandre", "en": "Rosewood"},
    "tide": {"fr": "Marée", "en": "Tide"},
    "citron": {"fr": "Citron", "en": "Citron"},
    "sienna": {"fr": "Sienne", "en": "Sienna"},
    "lagoon": {"fr": "Lagon", "en": "Lagoon"},
    "alpine": {"fr": "Alpin", "en": "Alpine"},
    "dune": {"fr": "Dune", "en": "Dune"},
    "prism": {"fr": "Prisme", "en": "Prism"},
    "signal": {"fr": "Signal", "en": "Signal"},
    "linen": {"fr": "Lin", "en": "Linen"},
    "orchid": {"fr": "Orchidée", "en": "Orchid"},
    "copper": {"fr": "Cuivre", "en": "Copper"},
}
TOKENS_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "base": {"enum": list(BASES)},
        **{k: {"type": "string", "pattern": _HEX6} for k in _COLOR_KEYS},
        "font_head": {"enum": list(SAFE_FONTS)},
        "font_body": {"enum": list(SAFE_FONTS)},
        "density": {"enum": list(DENSITIES)},
        "radius": {"enum": list(RADII)},
    },
    "required": ["base"],
}

# ------------------------------------------------------------------ colour maths (sRGB <-> OKLCH, WCAG contrast)


def hex_rgb(h: str) -> tuple[int, int, int]:
    h = h.lstrip("#")
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


def rgb_hex(rgb) -> str:
    return "".join(f"{max(0, min(255, round(c))):02X}" for c in rgb)


def _lin(c: float) -> float:
    c /= 255
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def _gam(c: float) -> float:
    c = c * 12.92 if c <= 0.0031308 else 1.055 * c ** (1 / 2.4) - 0.055
    return c * 255


def luminance(h: str) -> float:
    r, g, b = (_lin(c) for c in hex_rgb(h))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(a: str, b: str) -> float:
    la, lb = sorted((luminance(a), luminance(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def to_oklch(h: str) -> tuple[float, float, float]:
    r, g, b = (_lin(c) for c in hex_rgb(h))
    l_ = (0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b) ** (1 / 3)
    m_ = (0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b) ** (1 / 3)
    s_ = (0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b) ** (1 / 3)
    L = 0.2104542553 * l_ + 0.7936177850 * m_ - 0.0040720468 * s_
    A = 1.9779984951 * l_ - 2.4285922050 * m_ + 0.4505937099 * s_
    B = 0.0259040371 * l_ + 0.7827717662 * m_ - 0.8086757660 * s_
    return L, math.hypot(A, B), math.degrees(math.atan2(B, A)) % 360


def _oklch_rgb(L: float, C: float, H: float) -> tuple[float, float, float]:
    A, B = C * math.cos(math.radians(H)), C * math.sin(math.radians(H))
    l_ = (L + 0.3963377774 * A + 0.2158037573 * B) ** 3
    m_ = (L - 0.1055613458 * A - 0.0638541728 * B) ** 3
    s_ = (L - 0.0894841775 * A - 1.2914855480 * B) ** 3
    r = 4.0767416621 * l_ - 3.3077115913 * m_ + 0.2309699292 * s_
    g = -1.2684380046 * l_ + 2.6097574011 * m_ - 0.3413193965 * s_
    b = -0.0041960863 * l_ - 0.7034186147 * m_ + 1.7076147010 * s_
    return r, g, b


def from_oklch(L: float, C: float, H: float) -> str:
    """The sRGB colour of (L, C, H), its chroma reduced until it fits the gamut (hue and lightness kept)."""
    L = max(0.0, min(1.0, L))
    for _ in range(40):
        r, g, b = _oklch_rgb(L, C, H)
        if all(-1e-4 <= c <= 1.0001 for c in (r, g, b)):
            break
        C *= 0.9
    r, g, b = _oklch_rgb(L, C, H)
    return rgb_hex(_gam(max(0.0, min(1.0, c))) for c in (r, g, b))


def mix(a: str, b: str, t: float) -> str:
    """``a`` moved ``t`` of the way to ``b`` (sRGB, enough for tints and hairlines)."""
    ra, rb = hex_rgb(a), hex_rgb(b)
    return rgb_hex(ra[i] + (rb[i] - ra[i]) * t for i in range(3))


def clamp(fg: str, bg: str, ratio: float) -> str:
    """``fg`` with its OKLCH lightness moved (darker on a light background, lighter on a dark one) until it reaches
    ``ratio`` against ``bg``; hue kept, chroma only as the gamut requires. Unchanged when it already does."""
    if contrast(fg, bg) >= ratio:
        return fg
    L, C, H = to_oklch(fg)
    step = -0.01 if luminance(bg) > 0.18 else 0.01
    out = fg
    for _ in range(100):
        L += step
        out = from_oklch(L, C, H)
        if contrast(out, bg) >= ratio or L <= 0 or L >= 1:
            break
    if contrast(out, bg) < ratio:  # the extreme of that direction always passes (black or white)
        out = "000000" if step < 0 else "FFFFFF"
    return out


def on(color: str) -> str:
    """Black or white text on ``color``, whichever reads better."""
    return "FFFFFF" if contrast("FFFFFF", color) >= contrast("111111", color) else "111111"


# ------------------------------------------------------------------ the resolved palette


@dataclass
class Palette:
    base: str
    deck: dict[str, str]
    office: dict[str, str]
    image: tuple
    pos: str
    neg: str
    head_font: str
    body_font: str = "Carlito"
    density: str = "normal"
    radius: str = "soft"
    on_accent: str = "FFFFFF"
    custom: bool = False  # anything set on top of the preset
    tokens: dict = field(default_factory=dict)


def clean(raw, base: str | None = None) -> tuple[dict, list[dict]]:
    """A tokens object made valid against ``TOKENS_SCHEMA``: unknown keys and invalid values dropped, each drop named
    (never a silent null). ``base``: the document's theme when the tokens name none."""
    notes: list[dict] = []
    out: dict = {}
    raw = raw if isinstance(raw, dict) else {}
    b = raw.get("base") if raw.get("base") in BASES else base if base in BASES else "corporate"
    out["base"] = b
    for k, v in raw.items():
        if k == "base":
            continue
        if k in _COLOR_KEYS and isinstance(v, str) and re.fullmatch(r"#?[0-9A-Fa-f]{6}", v.strip()):
            out[k] = "#" + v.strip().lstrip("#").upper()
        elif k in ("font_head", "font_body") and v in FONTS:
            out[k] = v
        elif k == "density" and v in DENSITIES:
            out[k] = v
        elif k == "radius" and v in RADII:
            out[k] = v
        else:
            notes.append({"fr": f"réglage de style « {str(k)[:20]} » ignoré (valeur non valide)",
                          "en": f"style setting “{str(k)[:20]}” ignored (invalid value)"})  # fmt: skip
    return out, notes


def resolve(t: dict | None, theme: str | None = None) -> tuple[Palette, list[dict]]:
    """(palette, repairs) of the preset ``t['base']`` (else ``theme``) with ``t``'s overrides. Pure, deterministic."""
    tok, repairs = clean(t or {}, theme)
    base = tok["base"]
    pre = PRESETS[base]
    deck, office = dict(pre["deck"]), dict(pre["office"])
    image = tuple(pre["image"])
    pal = Palette(base, deck, office, image, pre["pos"], pre["neg"], pre["head_font"], tokens=tok)
    pal.on_accent = on(deck["accent"])
    dark_base = luminance(deck["bg"]) < 0.18
    if "paper" in tok:
        paper = tok["paper"][1:]
        deck["bg"] = office["BG"] = paper
        dark_base = luminance(paper) < 0.18
        deck["tint"] = office["TINT"] = mix(paper, deck["ink"], 0.04)
        deck["hair"] = office["HAIR"] = mix(paper, deck["ink"], 0.13)
    bg = deck["bg"]
    if "ink" in tok or "paper" in tok:
        ink = tok.get("ink", "#" + deck["ink"])[1:]
        fixed = clamp(ink, bg, 7.0 if "ink" not in tok else 4.5)
        if fixed != ink and "ink" in tok:
            repairs.append(_said(ink, fixed, "text"))
        deck["ink"] = office["INK"] = fixed
        deck["muted"] = office["MUTED"] = clamp(mix(fixed, bg, 0.4), bg, 4.5)
        office["SUB"] = mix(fixed, bg, 0.2)
        if dark_base:
            deck["head"] = clamp(mix(fixed, "FFFFFF", 0.5), bg, 7.0)
    if "accent" in tok:
        asked = tok["accent"][1:]
        acc = clamp(asked, bg, 4.5)  # the accent writes text (kickers, KPI values, links): normal-text contrast
        if acc != asked:
            repairs.append(_said(asked, acc, "text"))
        deck["accent"] = office["BLUE"] = acc
        L, C, H = to_oklch(acc)
        soft = from_oklch(0.30 if dark_base else 0.94, min(C, 0.05), H)
        deck["soft"] = office["SOFT"] = soft
        if not dark_base:  # the heading colour, the cover and dark bands: a deep shade of the brand's own hue
            head = clamp(from_oklch(0.27, min(C * 0.55, 0.09), H), bg, 7.0)
            deck["head"] = deck["dark"] = office["NAVY"] = head
            deck["on-dark"] = office["ON_DARK"] = clamp(from_oklch(0.88, min(C, 0.04), H), head, 4.5)
            office["ON_DARK2"] = clamp(from_oklch(0.72, min(C, 0.06), H), head, 3.0)
            office["DARK_LINE"] = from_oklch(0.36, min(C * 0.6, 0.1), H)
        office["CHART"] = ",".join(series(acc, bg, tok.get("accent2", "")[1:], deck["muted"]))
        image = (hex_rgb(deck["dark"] if not dark_base else office["NAVY"]), hex_rgb(acc),
                 hex_rgb(from_oklch(0.75, min(C, 0.12), H)), hex_rgb(soft))  # fmt: skip
        pal.on_accent = on(acc)
    if "accent2" in tok:
        asked = tok["accent2"][1:]
        a2 = clamp(asked, bg, 3.0)  # a second colour for marks and bars (UI contrast)
        if a2 != asked:
            repairs.append(_said(asked, a2, "ui"))
        deck["accent2"] = office["ACCENT2"] = office["POS"] = a2
        office["POS_T"] = mix(bg, a2, 0.1)
        image = (image[0], image[1], hex_rgb(a2), image[3])
        if "accent" not in tok:
            office["CHART"] = ",".join([office["CHART"].split(",")[0], a2, *office["CHART"].split(",")[2:]])
    if any(k in tok for k in _COLOR_KEYS):  # a brand kit: every colour of it legible, the preset's second one too
        for key, okey, ratio in (("accent2", "ACCENT2", 3.0), ("muted", "MUTED", 4.5), ("accent", "BLUE", 4.5)):
            fixed = clamp(deck[key], bg, ratio)
            if fixed != deck[key]:
                deck[key] = office[okey] = fixed
    pal.image = image
    if tok.get("font_head"):
        pal.head_font = tok["font_head"]
    if tok.get("font_body"):
        pal.body_font = tok["font_body"]
    pal.density = tok.get("density", "normal")
    pal.radius = tok.get("radius", "soft")
    pal.custom = len(tok) > 1
    return pal, repairs


def series(accent: str, bg: str, accent2: str = "", muted: str = "") -> list[str]:
    """Six chart colours from the accent: the accent, then hue steps of 72° at the same lightness band (each ≥ 3:1
    on the background, as bars and lines are graphics), the second brand colour second when there is one."""
    L, C, H = to_oklch(accent)
    out = [accent]
    if accent2:
        out.append(clamp(accent2, bg, 3.0))
    for k in range(1, 6):
        if len(out) >= 5:
            break
        c = from_oklch(L, max(C, 0.08), (H + 72 * k) % 360)
        out.append(clamp(c, bg, 3.0))
    out.append(muted or clamp("808080", bg, 3.0))
    return out[:6]


def _said(asked: str, got: str, use: str) -> dict:
    darker = luminance(got) < luminance(asked)
    fr_verb = "assombri" if darker else "éclairci"
    en_verb = "darkened" if darker else "lightened"
    fr_use = "la lisibilité du texte" if use == "text" else "rester visible sur le fond"
    en_use = "text legibility" if use == "text" else "visibility on the background"
    return {"fr": f"#{asked} {fr_verb} à #{got} pour {fr_use}", "en": f"#{asked} {en_verb} to #{got} for {en_use}"}


# ------------------------------------------------------------------ emitters


def office_c(p: Palette) -> dict[str, str]:
    """The office engine's colour table (office.THEMES shape, 17 keys)."""
    return dict(p.office)


def word_c(p: Palette) -> dict[str, str]:
    """Word's white paper needs dark text even when the canvas uses a dark slide master."""
    if p.base != "night" or p.custom:
        return office_c(p)
    # Same printable Night palette as the standalone Word generator in birddoc.
    return {**PRESETS["corporate"]["office"], "NAVY": p.deck["dark"], "BLUE": "3D6FE0",
            "ACCENT2": p.office["ACCENT2"], "CHART": "3D6FE0,7C5CE0,0F9E7A,C27A2C,5B8DEF,586078"}


def pptx_palette(p: Palette) -> dict[str, str]:
    """The deck exporter's palette (deck_pptx.PALETTES shape, 11 keys)."""
    return dict(p.deck)


def image_palette(p: Palette) -> tuple:
    """The demo illustrations' four RGB tuples (images._PALETTES shape)."""
    return tuple(p.image)


def office_font(name: str) -> str:
    """The font an office file names for ``name``: the font itself (Carlito is written as Calibri, its twin)."""
    return "Calibri" if name == "Carlito" else name


_SPACE = {"airy": "1.25", "normal": "1", "compact": "0.85"}
_RADIUS = {"none": "0px", "soft": "10px", "round": "18px"}


def css_vars(p: Palette) -> dict[str, str]:
    """The canvas preview's variables (the ``--d-*`` names of canvas.css ``.cvt-*``, plus fonts and spacing when
    set). For a preset: exactly the values canvas.css carries."""
    out = {f"--d-{k}": "#" + v.lower() for k, v in p.deck.items()}
    if p.head_font != PRESETS[p.base]["head_font"]:
        out["--t-head"] = _stack(p.head_font)
    if p.body_font != "Carlito":
        out["--deck-sans"] = _stack(p.body_font)
    if p.density != "normal":
        out["--t-space"] = _SPACE[p.density]
    if p.radius != "soft":
        out["--t-radius"] = _RADIUS[p.radius]
    return out


def _stack(name: str) -> str:
    serif = FONTS[name]["category"] == "serif"
    return f'"{name}", ' + ("Georgia, serif" if serif else "Carlito, Calibri, sans-serif")


def fonts_used(p: Palette) -> list[str]:
    """The bundled fonts the palette names (beyond Carlito), for the lazy ``canvas-fonts.css`` and the zip."""
    return [f for f in dict.fromkeys((p.head_font, p.body_font)) if FONTS[f]["file"] and f != "Carlito"]


def kit_css(p: Palette) -> str:
    """A site's ``tokens.css``: the kit's variables (codekit/kit.css names) set from the palette, linked after
    kit.css. A dark-mode block keeps every colour legible on the kit's dark surface."""
    d = p.deck
    light_bg = d["bg"] if luminance(d["bg"]) > 0.18 else "FFFFFF"
    acc_l = clamp(d["accent"], light_bg, 4.5)
    dark_bg = "0F1424"
    acc_d = clamp(d["accent"], dark_bg, 4.5)
    lines = ["/* tokens.css: the brand's colours and fonts (birds/canvas/tokens.py), linked after kit.css */", ":root {",
             f"  --accent: #{acc_l.lower()};", f"  --accent-ink: #{on(acc_l).lower()};",
             f"  --accent-soft: #{mix(light_bg, acc_l, 0.12).lower()};"]  # fmt: skip
    if p.head_font != "Carlito" or p.body_font != "Carlito":
        lines.append(f"  --font-head: {_stack(p.head_font)};")
        lines.append(f"  --font: {_stack(p.body_font)};")
    if p.radius != "soft":
        lines.append(f"  --radius: {_RADIUS[p.radius]};")
    lines += ["}", "@media (prefers-color-scheme: dark) {", "  :root {", f"    --accent: #{acc_d.lower()};",
              f"    --accent-ink: #{on(acc_d).lower()};", f"    --accent-soft: #{mix(dark_bg, acc_d, 0.2).lower()};",
              "  }", "}", ""]  # fmt: skip
    return "\n".join(lines)


def font_face_css(prefix: str = "fonts/") -> str:
    """``@font-face`` rules of the bundled fonts (canvas-fonts.css, the exported site's fonts.css)."""
    out = []
    for name, f in FONTS.items():
        if not f["file"] or name == "Carlito":
            continue
        for weight, cut in ((400, "regular"), (700, "bold")):
            out.append(f'@font-face {{\n  font-family: "{name}";\n  font-weight: {weight};\n  font-display: swap;\n'
                       f'  src: url("{prefix}{f["file"]}-{cut}.woff2") format("woff2");\n}}')  # fmt: skip
    return "\n".join(out) + "\n"


def of_doc(doc: dict | None) -> tuple[Palette, list[dict]]:
    """The palette of a document: its tokens on its theme (no tokens: the theme's preset)."""
    doc = doc or {}
    theme = doc.get("theme") if doc.get("theme") in BASES else "corporate"
    raw = dict(doc.get("tokens") or {}) if isinstance(doc.get("tokens"), dict) else {}
    raw["base"] = theme  # the theme menu decides the base; the tokens hold what was changed on top of it
    return resolve(raw)


def merge(doc: dict, style: dict) -> dict:
    """The document's tokens after a restyle (``style``: the keys to set; '' or None leaves a key as it was)."""
    cur = dict(doc.get("tokens") or {}) if isinstance(doc.get("tokens"), dict) else {}
    cur.pop("base", None)
    for k, v in (style or {}).items():
        if k == "base" or v in ("", None):
            continue
        cur[k] = v
    tok, _ = clean(cur, doc.get("theme"))
    tok.pop("base", None)
    return tok


def label(style: dict, names: dict[str, str] | None = None, lang: str = "fr") -> str:
    """« Couleurs : violet #6D28D9 · police Poppins » / "Colours: violet #6D28D9 · Poppins font"."""
    en = lang == "en"
    names = names or {}
    bits = []
    for k in ("accent", "accent2", "ink", "paper"):
        v = style.get(k)
        if v:
            n = names.get(v.upper(), "")
            bits.append(f"{n} {v.upper()}".strip())
    head = ("Colours: " if en else "Couleurs : ") + " · ".join(bits) if bits else ""
    more = []
    f = style.get("font_head") or style.get("font")
    if f:
        more.append(f"{f} font" if en else f"police {f}")
    d = style.get("density")
    if d and d != "normal":
        more.append({"airy": ("mise en page aérée", "airy layout"), "compact": ("mise en page compacte",
                     "compact layout")}[d][1 if en else 0])  # fmt: skip
    if not head:
        return (("Style: " if en else "Style : ") + " · ".join(more)) if more else ""
    return " · ".join([head, *more])
