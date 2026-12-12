"""Short observations for the model that owns the turn. No retry, rewrite or completion signal."""
from __future__ import annotations

import re

_EMPTY_DECISION = re.compile(
    r"\b(?:(?:valider|confirmer|prendre) (?:la|une) d[ée]cision|"
    r"(?:validate|confirm|make) (?:the|a) decision)"
    r"(?: (?:pour|en|for|in) (?:[a-zéû]+|\d{4}))?[.! ]*$", re.I)


def review(manifest: dict) -> str:
    """Only derived observations, never echo project text back as an instruction."""
    notes = []
    seen = {}
    slides = manifest.get("slides") or []
    for i, slide in enumerate(slides, 1):
        title = " ".join(str(slide.get("title") or "").casefold().split()).strip(" .!?")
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
