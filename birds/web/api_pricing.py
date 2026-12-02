"""Credits of the Bird API (paid beta on invitation, docs/API.md « Bêta, crédits et tarification (provisoire) »).

The only place where the pricing constants live. They are PLACEHOLDERS — « tarif bêta, susceptible d'évoluer » —
until scripts/doc_bench.py has recorded the real usage per task and level (docs/measures/api-documents.md); no price
in euros exists anywhere. ``/api/v1/me`` publishes them with ``status: "beta"``.

credits = ceil((BASE + in/1000 x PER_1K_INPUT + out/1000 x PER_1K_OUTPUT + ocr_pages x PER_OCR_PAGE
               + images x PER_IMAGE + text_pages x PER_TEXT_PAGE + WEB if the web was used) x LEVEL[level])

A call holds its worst case first (``estimate``), then is settled at the real figure (``credits``), never above
the hold.
"""

from __future__ import annotations

import math

STATUS = "beta"
NOTE = {"fr": "tarif bêta, susceptible d'évoluer", "en": "beta pricing, subject to change"}
UNIT = "credit"

BASE = 1  # per call
PER_1K_INPUT = 0.25
PER_1K_OUTPUT = 1.0
PER_OCR_PAGE = 1  # a scanned page read by the vision model
PER_IMAGE = 1  # an image read by the vision model
PER_TEXT_PAGE = 0  # a page with a text layer
WEB = 2  # a call that used the web (never in the documents preset)
LEVEL = {"colibri": 1.0, "hirondelle": 1.0, "faucon": 1.5, "chouette": 2.0, "albatros": 3.0}

# worst-case estimate of the hold
CHARS_PER_TOKEN = 3  # request characters -> input tokens (French text is closer to 3.5-4: a ceiling)
TOKENS_PER_PAGE = 1200  # cap of the input tokens a page read may add to the prompt
MAX_SCAN_PAGES = 6  # birds/web/backends.MAX_SCAN_PAGES


def level_of(level: str | None) -> str:
    """A known level; « auto » and unknown values count as the dearest one (worst case)."""
    return level if level in LEVEL else "albatros"


def credits(
    input_tokens: int,
    output_tokens: int,
    *,
    ocr_pages: int = 0,
    images: int = 0,
    text_pages: int = 0,
    level: str | None = "hirondelle",
    web: bool = False,
) -> tuple[int, dict]:
    """(credits, breakdown) of a call from its real figures."""
    lv = level_of(level)
    i_part = max(0, int(input_tokens or 0)) / 1000 * PER_1K_INPUT
    o_part = max(0, int(output_tokens or 0)) / 1000 * PER_1K_OUTPUT
    raw = BASE + i_part + o_part + ocr_pages * PER_OCR_PAGE + images * PER_IMAGE + text_pages * PER_TEXT_PAGE
    raw += WEB if web else 0
    total = math.ceil(round(raw * LEVEL[lv], 6))
    return total, {
        "base": BASE,
        "input": round(i_part, 3),
        "output": round(o_part, 3),
        "ocr_pages": int(ocr_pages),
        "images": int(images),
        "web": WEB if web else 0,
        "level": lv,
        "level_multiplier": LEVEL[lv],
    }


def estimate(
    request_chars: int,
    max_output_tokens: int,
    *,
    pages: int = 0,
    scanned_pages: int = 0,
    images: int = 0,
    level: str | None = "auto",
    repair: bool = False,
    web: bool = False,
) -> int:
    """The hold: input = request chars / 3 + a cap per page, output = max_output_tokens (twice with a repair turn),
    OCR pages = min(scanned pages, MAX_SCAN_PAGES), level = the asked one, or Albatros for « auto »."""
    tin = request_chars // CHARS_PER_TOKEN + pages * TOKENS_PER_PAGE
    tout = max_output_tokens * (2 if repair else 1)
    if repair:
        tin *= 2
    return credits(tin, tout, ocr_pages=min(scanned_pages, MAX_SCAN_PAGES), images=images, level=level, web=web)[0]


def public(lang: str = "fr") -> dict:
    return {
        "unit": UNIT,
        "base": BASE,
        "per_1k_input_tokens": PER_1K_INPUT,
        "per_1k_output_tokens": PER_1K_OUTPUT,
        "per_ocr_page": PER_OCR_PAGE,
        "per_image": PER_IMAGE,
        "per_text_page": PER_TEXT_PAGE,
        "web": WEB,
        "level_multiplier": dict(LEVEL),
        "formula": "ceil((base + in/1000*per_1k_input + out/1000*per_1k_output + ocr_pages + images + web) * level)",
        "status": STATUS,
        "note": NOTE["en" if lang == "en" else "fr"],
    }
