"""Word content checks shared by the structured writer and the native script reviewer."""

from __future__ import annotations

import re

EMPTY_WORD = (
    "No Word file was delivered. The draft has no body content. Write the requested text in "
    "sections[].content or supply a real table or figure. Do not repeat the empty draft. "
    "If the information is unavailable, explain what is missing."
)

PICTURE_LINE = re.compile(r"^[ \t]*!\[([^\]\n]{0,200})\]\(\s*<?([^)\s>]+)>?(?:\s+\"[^\"]*\")?\s*\)[ \t]*$", re.M)
_INVISIBLE = re.compile(r"[\s\u00ad\u061c\u200b-\u200f\u202a-\u202e\u2060-\u206f\ufeff]+")
_BLANK = re.compile(
    r"\b(?:(?:document|fichier|mod[èe]le|page|feuille|trame|fiche|formulaire|rapport|word|docx)"
    r"(?: word| docx)? (?:vierge|vide|blanc(?:he)?|[àa] (?:remplir|compl[ée]ter))|"
    r"(?:blank|empty|fill[ -]in)(?: word| docx)? (?:page|form|template|document|file|report)|"
    r"(?:template|form|document) to fill in|sans (?:texte|contenu)|no body text)\b"
)
_COVER = re.compile(
    r"\b(?:(?:page de (?:garde|titre|couverture)|cover page|title page)|"
    r"(?:juste|seulement|uniquement) (?:un |le )?titre|titre (?:seul|uniquement)|"
    r"(?:only|just) (?:a |the )?title|title[ -]only)\b"
)
_ADDITIONAL = re.compile(
    r"\b(?:(?:avec|incluant|comprenant) (?:une |sa |la )?page de|"
    r"(?:with|including) (?:a |the )?(?:cover|title) page|"
    r"(?:et|suivie? de) (?:un |une |le |la )?(?:corps|rapport|synth[èe]se|analyse|introduction)|"
    r"(?:and|followed by) (?:a |an |the )?(?:full )?(?:report|summary|analysis|introduction|body))\b"
)
_OUTLINE = re.compile(r"\b(?:plan|outline|structure|sommaire|titres|headings?|template|mod[èe]le|trame)\b")
_NEGATED = re.compile(r"\b(?:pas|sans|not|without|no|never|don['’]t) (?:\w+ ){0,3}$")
_ONLY = re.compile(r"\b(?:seulement|juste|uniquement|just|only) (?:la |une |the |a )?$")
_EXTRACT = re.compile(
    r"\b(?:extrais|extraire|isole|isoler|extract|isolate|"
    r"(?:garde|conserve|exporte|keep|export) (?:uniquement|seulement|only|just))\b"
)
_EXPAND = re.compile(
    r"\b(?:ajout\w*|ins[èe]r\w*|add|insert|write|r[ée]dige\w*) (?:\w+ ){0,3}"
    r"(?:chapitres?|paragraphes?|parties?|corps|synth[èe]se|rapports?|chapters?|paragraphs?|body|"
    r"reports?|sections?|summar(?:y|ies)|tableaux?|tables?|introduction)\b"
)


def visible(text: str) -> bool:
    return bool(_INVISIBLE.sub("", text or ""))


def cover_requested(request: str, previous: dict | None = None) -> bool:
    words = " ".join((request or "").casefold().split())
    cover = _COVER.search(words)
    blank = _BLANK.search(words)
    if previous:
        # Editing the cover of an existing report must not silently remove its body.
        # A cover already delivered on its own can be translated or re-exported.
        if [b.get("kind") for b in previous.get("blocks") or []] == ["cover"]:
            return not _EXPAND.search(words)
        return bool(cover and _EXTRACT.search(words) and not _ADDITIONAL.search(words))
    if blank and not _NEGATED.search(words[:blank.start()]):
        return True
    if not cover or _ADDITIONAL.search(words):
        return False
    before = words[:cover.start()]
    return bool(not _NEGATED.search(before) and (
        _ONLY.search(before) or not re.search(r"\b(?:rapports?|reports?|dossiers?|analyses?)\b", before)
    ))


def outline_requested(request: str) -> bool:
    return bool(_OUTLINE.search((request or "").casefold()))
