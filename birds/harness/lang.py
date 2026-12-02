"""The language a person writes in (French or English), read from their own words.

Used once per conversation, on its first message: the conversation's language (the persona, the history markers,
the harness sentences, the default language of a deck or a document) follows the text, not the interface. The
interface language is only the fallback when the text says nothing (« ok », a URL, a name).

Later messages keep that language unless they clearly switch (``birds.web.backends.run_lang``): a short « ajoute des
images » in a French conversation stays French.

Measured on a fixed set (``scripts/lang_bench.py``, ``tests/data/reply_lang_cases.json``):
``docs/measures/reply-language-2026-12-02.md``.
"""

from __future__ import annotations

import re

# French: words a person writing French uses all the time, and nearly never in English. Words shared by both
# languages (« on », « a », « me », « son », « plus », « car », « pour »…) are left out.
_FR_WORDS = re.compile(
    r"\b(?:le|la|les|des|du|de|un|une|est|et|ou|que|qui|quoi|dans|sur|avec|vous|nous|je|tu|il|ils|elle|elles|"
    r"ce|cet|cette|ces|mon|ma|mes|ta|tes|sa|ses|notre|nos|votre|vos|leur|leurs|au|aux|pas|ne|tr[eè]s|"
    r"peux|peut|pouvez|veux|voudrais|fais|faites|fait|ajoute|ajouter|ajoutes|enl[eè]ve|retire|mets|remplace|"
    r"merci|bonjour|salut|bonsoir|oui|non|comment|pourquoi|quel|quelle|quels|quelles|moi|toi|lui|sont|"
    r"mais|donc|aussi|entre|sous|chez|[cç]a|cela|ceci|voici|voil[aà]|svp|stp|cherche|donne|montre|"
    r"traduis|explique|raconte|parle|dis|combien|avant|apr[eè]s|encore|plut[oô]t|moins|beaucoup|"
    r"bien|ici|maintenant|aujourd'hui|demain|hier|qu'est|est-ce|peux-tu|pouvez-vous)\b",
    re.I,
)
_FR_ELISION = re.compile(r"\b(?:l|d|j|qu|c|n|s|m|t|jusqu|lorsqu|puisqu)['’](?=[a-zàâéèêîôûœh])", re.I)
_ACCENTED = re.compile(r"[a-zàâäéèêëîïôöùûüçœ'’-]*[àâéèêëîïôùûüçœ][a-zàâäéèêëîïôöùûüçœ'’-]*", re.I)
# English: the same idea; « in », « at », « by » are short but nearly never French words
_EN_WORDS = re.compile(
    r"\b(?:the|is|are|was|were|and|for|that|with|you|your|we|our|they|their|them|what|how|why|who|when|where|"
    r"which|please|can|could|would|should|will|this|these|those|of|to|hello|hi|hey|thanks|thank|my|it|its|"
    r"in|at|by|from|about|into|be|been|do|does|did|has|have|had|not|just|also|there|here|"
    r"make|add|write|give|show|tell|create|find|explain|summarize|summarise|translate|help|"
    r"some|any|more|less|than|then|now|today|tomorrow|yesterday|yes|want|need|i'm|i've|i'd|don't|"
    r"can't|it's|let's|what's|doesn't|isn't|won't)\b",
    re.I,
)
_EN_I = re.compile(r"(?<![\w'’])I(?![\w'’])")  # « I », capital only (« i » is a list marker or a variable)

_CODE = re.compile(r"```.*?(?:```|$)|`[^`\n]*`", re.S)
_URL = re.compile(r"(?:https?://|www\.)\S+|\b[\w.+-]+@[\w-]+\.[\w.]+\b", re.I)
_QUOTES = re.compile(r"«[^»]{0,4000}»|“[^”]{0,4000}”|\"[^\"\n]{0,4000}\"")
_NAME_NEXT = re.compile(r"\s+[A-ZÀ-Ý]|\s*$")  # followed by another capitalised word, or alone
_SENTENCE_START = re.compile(r"(?:^|[.!?…\n]\s*|[-*•>]\s+)$")


def _clean(text: str, quotes: bool = True) -> str:
    text = _CODE.sub(" ", text or "")
    text = _URL.sub(" ", text)
    return _QUOTES.sub(" ", text) if quotes else text


def scores(text: str) -> tuple[int, int]:
    """(French markers, English markers) in a text already cleaned. An accented word counts once, and only when it
    is not a capitalised name in the middle of a sentence (« Gérard », « Sénat » do not make English text French)."""
    n_fr = len(_FR_WORDS.findall(text)) + len(_FR_ELISION.findall(text))
    for m in _ACCENTED.finditer(text):
        word = m.group(0)
        if _FR_WORDS.fullmatch(word):
            continue  # already counted (« très », « ça »)
        if word[:1].isupper() and (not _SENTENCE_START.search(text[: m.start()]) or _NAME_NEXT.match(text, m.end())):
            continue  # a name (« Gérard Larcher », « the Élysée »), not « Écris un mail »
        n_fr += 1
    n_en = len(_EN_WORDS.findall(text)) + len(_EN_I.findall(text))
    return n_fr, n_en


def _decide(n_fr: int, n_en: int) -> str | None:
    if n_fr > n_en and (n_en == 0 or n_fr >= 1.5 * n_en):
        return "fr"
    if n_en > n_fr and (n_fr == 0 or n_en >= 1.5 * n_fr):
        return "en"
    return None


def _segments(text: str) -> list[str]:
    """The lines of the message; the first is cut at its colon when a pasted text follows it (« Traduis : … »)."""
    lines = [line for line in text.splitlines() if line.strip()]
    if lines and ":" in lines[0]:
        before, after = lines[0].split(":", 1)
        if len(before.split()) >= 2 and len(after.strip()) >= 20:
            lines[:1] = [before, after]
    return lines


def guess(text: str) -> str | None:
    """ "fr", "en", or None when the text does not say (« ok », « Paris », a URL, as many markers of each).

    A message is often an instruction plus a text handed over (« Résume ce mail : <English mail> », « <a French
    article>\\n\\nSummarize this »): when its first (or last) part disagrees with the rest, the shorter one, the
    instruction, wins if it says enough on its own (2 markers)."""
    for quotes in (True, False):  # the quoted words are not the person's; unless they are all there is
        body = _clean(text, quotes)
        segs = _segments(body)
        if len(segs) >= 2:
            for part, rest in ((segs[0], segs[1:]), (segs[-1], segs[:-1])):
                rest_text = "\n".join(rest)
                (pf, pe), (rf, re_) = scores(part), scores(rest_text)
                p, r = _decide(pf, pe), _decide(rf, re_)
                if p and r and p != r and len(part) <= len(rest_text) and max(pf, pe) >= 2:
                    return p
        got = _decide(*scores(body))
        if got is not None or not _QUOTES.search(_CODE.sub(" ", text or "")):
            return got
    return None


def first_lang(text: str, ui: str) -> str:
    """The conversation's language from its first message; the interface's when the text does not say."""
    return guess(text) or ("en" if ui == "en" else "fr")
