"""The language a person writes in (French or English), read from their own words.

Used once per conversation, on its first message: the conversation's language (the persona, the history markers,
the harness sentences, the default language of a deck or a document) follows the text, not the interface. The
interface language is only the fallback when the text says nothing (« ok », a URL, a name).

Later messages keep that language unless they clearly switch (``birds.web.backends.run_lang``): a short « ajoute des
images » in a French conversation stays French.

Measured on a fixed set (``scripts/bench_reply_lang.py``, ``tests/fixtures/reply_lang_cases.json``):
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
    r"bien|ici|maintenant|aujourd'hui|demain|hier|qu'est|est-ce|peux-tu|pouvez-vous|"
    # frequent requests written without accents (« convertis 100 dollars en euros », « calcule 2+2 »)
    r"calcule|calculer|convertis|convertir|corrige|corriger|résume|résumer|traduire|aide|aide-moi|rends|"
    r"parfait|diapo|diapos|diapositives?|pib|plus\s+court|plus\s+courte|plus\s+long|plus\s+longue|"
    r"en\s+fran[cç]ais|en\s+anglais)\b",
    re.I,
)
# French common nouns and verbs a short request opens with: never a name, even capitalised and followed by one
# (« Présentation Larcher », « Météo Paris », « Recette Crêpes »)
_FR_LEXICON = re.compile(
    r"(?:pr[eé]sentation|r[eé]sum[eé]|m[eé]t[eé]o|biographie|diaporama|recette|[eé]cris|r[eé]dige|g[eé]n[eè]re|"
    r"cr[eé]e|pr[eé]sente|d[eé]finition|histoire|actualit[eé]s?|carte|itin[eé]raire|traduction|liste|tableau|"
    r"graphique|calendrier|r[eé]sultats?|horaires?|programme|recherche|exemple|lettre|courrier)",
    re.I,
)
_ALSO_ENGLISH = {"presentation", "resume", "tableau", "programme", "cree", "definition", "presente"}
# A one-word instruction before or after a pasted text (« Résume : <an English mail> », « <a French text> summarize »)
_IMPERATIVE = {
    "fr": re.compile(
        r"(?:r[eé]sume[sz]?|traduis|traduisez|corrige[sz]?|explique[sz]?|reformule[sz]?|relis|relisez|"
        r"am[eé]liore[sz]?|simplifie[sz]?|raccourcis|commente[sz]?|r[eé][eé]cris|r[eé]dige[sz]?|v[eé]rifie[sz]?|"
        r"analyse[sz]?)(?:-(?:le|la|les|moi|nous))?",
        re.I,
    ),
    "en": re.compile(
        r"summari[sz]e|translate|fix|correct|explain|rephrase|reword|rewrite|proofread|improve|simplify|shorten|"
        r"review|check|analy[sz]e",
        re.I,
    ),
}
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
_QUOTES = re.compile(
    r"«[^»]{0,4000}»|“[^”]{0,4000}”|\"[^\"\n]{0,4000}\""
    # single quotes around 3 words or more, opened after a space (never an elision: « l'art », « it's »)
    r"|(?:(?<=[\s(:])|^)['‘](?=[^'’\n]{0,400}\s[^'’\n]{0,400}\s)[^'’\n]{3,400}['’](?=[\s.,;:!?)]|$)",
    re.M,
)
# code without backticks: indented lines (4 spaces or a tab), and the line that opens such a block (« for x in y: »)
_INDENTED = re.compile(r"^(?:[ ]{4,}|\t).*$", re.M)
_BLOCK_OPENER = re.compile(r"^[ \t]*\S[^\n]*:[ \t]*\n(?=(?:[ ]{4,}|\t))", re.M)
# a name phrase: capitalised words, joined by French particles (« Gérard Larcher, président du Sénat », « Conseil
# d'État », « la Belle Époque »): its French words say nothing about the language the person writes in
_CAP = r"[A-ZÀ-Ý][\w’'-]*"
_NAME_PHRASE = re.compile(
    rf"(?:\b(?:la|le|les)\s+|\b[lL]['’])?(?<![\w'’]){_CAP}"
    rf"(?:(?:\s*,\s*[a-zà-ÿ]+\s+(?:de\s+la|de|du|des)\s+|\s+(?:de\s+la|de|du|des)\s+|\s+[dl]['’]|[dl]['’]|\s+){_CAP})+"
)
_NAME_NEXT = re.compile(r"\s+[A-ZÀ-Ý]|\s*$")  # followed by another capitalised word, or alone
_SENTENCE_START = re.compile(r"(?:^|[.!?…\n]\s*|[-*•>]\s+)$")


def _clean(text: str, quotes: bool = True) -> str:
    text = _CODE.sub(" ", text or "")
    text = _URL.sub(" ", text)
    if not quotes:
        return text
    if "\n" in text.strip():  # indented code only in a message of several lines (never its own first line)
        text = _BLOCK_OPENER.sub("\n", text)
        text = _INDENTED.sub(" ", text)
    return _QUOTES.sub(" ", text)


def _common(word: str) -> bool:
    """A word that is a marker or a common noun or verb, never part of a name (« Bonjour », « The », « Météo »)."""
    w = word.strip("'’-")
    return bool(_FR_WORDS.fullmatch(w) or _EN_WORDS.fullmatch(w) or _FR_LEXICON.fullmatch(w)
                or _IMPERATIVE["fr"].fullmatch(w) or _IMPERATIVE["en"].fullmatch(w))  # fmt: skip


def _drop_names(text: str) -> str:
    """The text without its name phrases (``_NAME_PHRASE``), unless one of their capitalised words is common."""

    def sub(m: re.Match) -> str:
        caps = re.findall(_CAP, m.group(0))
        return m.group(0) if any(_common(c) for c in caps) else " "

    return _NAME_PHRASE.sub(sub, text)


def scores(text: str) -> tuple[int, int]:
    """(French markers, English markers) in a text already cleaned. An accented word counts once, and only when it
    is not a capitalised name in the middle of a sentence (« Gérard », « Sénat » do not make English text French)."""
    text = _drop_names(text)
    n_fr = len(_FR_WORDS.findall(text)) + len(_FR_ELISION.findall(text))
    for m in _ACCENTED.finditer(text):
        word = m.group(0)
        if _FR_WORDS.fullmatch(word):
            continue  # already counted (« très », « ça »)
        if (word[:1].isupper() and not _common(word)
                and (not _SENTENCE_START.search(text[: m.start()]) or _NAME_NEXT.match(text, m.end()))):  # fmt: skip
            continue  # a name (« Gérard Larcher », « the Élysée »), not « Écris un mail », « Météo Paris »
        n_fr += 1
    for m in re.finditer(r"[^\W\d_]+", text):  # common nouns without accents (« Recette », « biographie »)
        w = m.group(0)
        if (_FR_LEXICON.fullmatch(w) and not _ACCENTED.fullmatch(w) and not _FR_WORDS.fullmatch(w)
                and w.lower() not in _ALSO_ENGLISH):  # fmt: skip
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
        if (len(before.split()) >= 2 or _instruction(before)) and len(after.strip()) >= 20:
            lines[:1] = [before, after]
    return lines


def _instruction(part: str) -> str | None:
    """The language of a short instruction of one to three words around a pasted text (« Résume : », « Translate
    this: », « résume-le »), when one of its words is an instruction verb of one language only."""
    words = re.findall(r"[^\W\d_][\w'’-]*", part)
    if not 1 <= len(words) <= 3:
        return None
    found = {lang for lang, rx in _IMPERATIVE.items() for w in words if rx.fullmatch(w)}
    return found.pop() if len(found) == 1 else None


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
                one = _instruction(part)  # « Résume : <an English mail> »: one verb is enough before a pasted text
                if one and r and one != r and len(rest_text.strip()) >= 20:
                    return one
        got = _decide(*scores(body))
        if got is not None or not _QUOTES.search(_CODE.sub(" ", text or "")):
            return got
    return None


def first_lang(text: str, ui: str) -> str:
    """The conversation's language from its first message; the interface's when the text does not say."""
    return guess(text) or ("en" if ui == "en" else "fr")
