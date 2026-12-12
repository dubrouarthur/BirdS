"""Short observations for the model that owns the turn. No retry, rewrite or completion signal."""
from __future__ import annotations

import re

_EMPTY_DECISION = re.compile(
    r"\b(?:(?:valider|confirmer|prendre) (?:la|une) d[ée]cision|"
    r"(?:validate|confirm|make) (?:the|a) decision)"
    r"(?: (?:pour|en|for|in) (?:[a-zéû]+|\d{4}))?[.! ]*$", re.I)


def _plain(text) -> str:
    return " ".join(str(text or "").casefold().split()).strip(" .!?")


def _composition(slides: list[dict]) -> list[str]:
    """Advisory only. Refer to slide numbers, never to the text of the document."""
    uncited, echoes, body = [], [], []
    for i, slide in enumerate(slides, 1):
        layout = slide.get("layout")
        if layout in ("cover", "section", "sources", "closing"):
            continue
        body.append(slide)
        if slide.get("charts") and not slide.get("sources"):
            uncited.append(i)
        title = _plain(slide.get("title"))
        if title and any(b.get("role") == "message" and _plain(b.get("text")) == title
                         for b in slide.get("boxes") or []):
            echoes.append(i)
    notes = []
    if uncited:
        notes.append(f"Chart slides {uncited} have no source= credit. Check figures, units and period "
                     "against the input. Credit the actual data source if available.")
    if echoes:
        notes.append(f"Slides {echoes} repeat their headline in the message. Unless requested, "
                     "remove the duplicate or explain the implication.")
    if len(body) >= 4 and all(s.get("layout") in ("bullets", "kpis", "two_columns")
                              and not (s.get("charts") or s.get("images") or s.get("tables")) for s in body):
        notes.append("The body uses only lists, figures or columns. Unless requested, consider showing "
                     "a key relationship with an editable chart or a labelled diagram where evidence supports it.")
    return notes


def review(manifest: dict, *, new_deck: bool = False) -> str:
    """Only derived observations, never echo project text back as an instruction."""
    seen = {}
    slides = manifest.get("slides") or []
    notes = _composition(slides) if new_deck else []
    for i, slide in enumerate(slides, 1):
        title = _plain(slide.get("title"))
        if title and title in seen:
            notes.append(f"Slides {seen[title]} and {i} repeat a title. Unless requested, "
                         "consider naming the distinct finding on each.")
            break
        seen[title] = i
    closing = [b.get("text") for b in (manifest.get("blocks") or [])[-3:]]
    if slides:
        closing.extend(box.get("text") for box in slides[-1].get("boxes") or [])
    if any(_EMPTY_DECISION.search(" ".join(str(value or "").split())) for value in closing):
        notes.append("The ending asks for a decision without specifying it. Consider an actionable proposal "
                     "supported by the supplied evidence.")
    notes.append("Check the full request, including any other deliverables. Decide whether to continue, "
                 "revise this file using its name in path, ask for missing input or conclude. "
                 "Do not repeat an unchanged write.")
    return " ".join(notes)
