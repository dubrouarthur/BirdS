"""Word and PowerPoint translation in chat: which file, which language(s), and a best-effort copy.

``translate_turn`` keeps the PDF path and the delivery. This module holds what is specific to an attached
.docx / .pptx:

- ``plan``: the file the request designates (one attachment among several: « le document Word », « le premier
  document », a file name) and every target language asked (« en espagnol », « en anglais et en allemand »). The
  guards of ``translate_turn.target`` (a partial request, another task) are reused unchanged;
- ``best_effort``: the translation loop of an Office copy. One passage the checks cannot confirm (a figure written
  differently, a passage left as it was) never refuses the document any more: it is asked once again, then keeps
  its source wording, and the answer says in one sentence what to re-read. A document whose translation is mostly
  unusable is still refused.
"""

from __future__ import annotations

import re
import unicodedata
from pathlib import Path

# word (ASCII, lower case, as ``translate_turn.target`` normalises the request) -> language given to the model
LANGS = {
    "francais": "French", "french": "French", "anglais": "English", "english": "English",
    "allemand": "German", "german": "German", "espagnol": "Spanish", "spanish": "Spanish", "castillan": "Spanish",
    "italien": "Italian", "italian": "Italian", "portugais": "Portuguese", "portuguese": "Portuguese",
    "neerlandais": "Dutch", "dutch": "Dutch", "chinois simplifie": "Chinese", "simplified chinese": "Chinese",
    "chinois": "Chinese", "chinese": "Chinese",
}  # fmt: skip
CODES = {"French": "FR", "English": "EN", "German": "DE", "Spanish": "ES", "Italian": "IT", "Portuguese": "PT",
         "Dutch": "NL", "Chinese": "ZH"}  # fmt: skip
NAMES_FR = {"French": "français", "English": "anglais", "German": "allemand", "Spanish": "espagnol",
            "Italian": "italien", "Portuguese": "portugais", "Dutch": "néerlandais", "Chinese": "chinois simplifié"}  # fmt: skip
_LANG = "(?:" + "|".join(sorted(LANGS, key=len, reverse=True)) + ")"
_ART = r"(?:le |l'? ?)?"
# « en anglais vers l'espagnol »: the first language is the source's
_FROM = re.compile(rf"\b(?:en|in|de|du|from) {_ART}{_LANG} (?=(?:vers|into|to) {_ART}{_LANG}\b)")
_MORE = rf"(?:(?: et | and | puis | then |, ?| & | ainsi qu'? ?)(?:(?:aussi|also) )?(?:en |in |into |to |vers )?{_ART}{_LANG})"
_ASKED = re.compile(rf"\b(?:en|vers|to|into|in) {_ART}({_LANG})({_MORE}*)\b")

_EXT_WORDS = {
    ".docx": r"(?:fichier |document |file )?(?:word|docx)|(?:word|docx) (?:document|file)",
    ".pptx": r"(?:fichier |file )?(?:power ?point|pptx?)|presentation|diaporama|diapositives|diapos|slides|slide deck|deck",
    ".pdf": r"(?:fichier |document |file )?pdf|pdf (?:document|file)",
    ".xlsx": r"(?:fichier |file )?(?:excel|xlsx)|classeur|tableur|spreadsheet|workbook",
}
_ORDINALS = (
    (r"premiere?|1er|1ere|first|1st", 0), (r"deuxieme|second|seconde|2e|2eme|2nd", 1),
    (r"troisieme|third|3e|3eme|3rd", 2), (r"derniere?|last", -1),
)
_NOUN = r"(?:document|fichier|file|piece jointe|attachment|doc)"


def _plain(words: str) -> str:
    return " ".join(unicodedata.normalize("NFKD", words.lower().replace("’", "'")).encode("ascii", "ignore").decode().split())


def targets(words: str, ext: str) -> tuple[str, ...] | None:
    """Every language the request asks for, in its order, or None when it is not a whole-file translation."""
    from . import translate_turn

    text = _FROM.sub("", _plain(words))
    asked = _ASKED.findall(text)
    if not asked:
        single = translate_turn.target(words, ext)
        return (single,) if single else None
    found = []
    for first, more in asked:
        for word in [first, *re.findall(_LANG, more)]:
            if LANGS[word] not in found:
                found.append(LANGS[word])
    # The guards (a paragraph only, a summary, another format…) are those of the French / English path: ask them
    # about the same sentence with one stand-in target.
    probe = _ASKED.sub("en anglais", text)
    if translate_turn.target(probe, ext) != "English":
        return None
    return tuple(found)


def _designated(words: str, files: list[str]) -> tuple[str, str] | None:
    """(the one attachment the request designates, the request without that designation), among several."""
    text = _plain(words)
    by_name = [f for f in files if _plain(Path(f).name) in text or _plain(Path(f).stem) in text.split()]
    if len(by_name) == 1:
        return by_name[0], words
    for pattern, index in _ORDINALS:
        m = re.search(rf"\b(?:le |la |the )?(?:{pattern}) (?:{_NOUN})\b", text)
        if m and len(files) > (index if index >= 0 else 0):
            return files[index], text[:m.start()] + "le document" + text[m.end():]
    hits = {}
    for ext, pattern in _EXT_WORDS.items():
        if re.search(rf"\b(?:{pattern})\b", text):
            hits[ext] = [f for f in files if Path(f).suffix.lower() == ext]
    if len(hits) == 1:
        (ext, same), = hits.items()
        if len(same) == 1:
            # « le document Word » names the file, it is not a second task: the guards read « le document »
            neutral = re.sub(rf"\b(?:le |la |ce |cette |mon |ma |the |this |my )?(?:{_EXT_WORDS[ext]})\b", "le document", text)
            return same[0], neutral
    return None


def _without_copies(made: list[dict] | None, uploads: list[str]) -> list[dict]:
    """The files Bird made, without the translated copies of an upload (« rapport-EN.docx » beside « rapport.docx »):
    a copy in another language is neither a second document nor a revision, and the next « traduis en espagnol »
    starts again from the person's own file. Live 16/12/2026: the second language went through the edit loop
    (96 s, « rapport-v2.docx ») because the English copy made the source ambiguous."""
    codes = "|".join(sorted(set(CODES.values())))
    stems = {(Path(f).stem.casefold(), Path(f).suffix.lower()) for f in uploads}
    out = []
    for m in made or []:
        name = str(m.get("name") or "")
        got = re.fullmatch(rf"(.+)-(?:{codes})(\.[A-Za-z]+)", name)
        if got and (got[1].casefold(), got[2].lower()) in stems:
            continue
        out.append(m)
    return out


def plan(words: str, new: list[str], old: list[str], made: list[dict] | None):
    """(file, language) or (file, (languages…)) for ``translate_turn.attempt``, else (None, None)."""
    from . import translate_turn

    uploads = [f for f in dict.fromkeys([*old, *new]) if Path(f).suffix.lower() in (".pdf", ".pptx", ".docx", ".xlsx")]
    request = words
    # Independent uploads: only the one the request designates, never a guess.
    picked = _designated(words, uploads) if len(uploads) > 1 else None
    if picked is not None:
        rel, request = picked
        if translate_turn._source([rel], [], [], "") != rel:
            return None, None
    else:
        rel = translate_turn._source(new, old, _without_copies(made, uploads), words)
    if not rel:
        return None, None
    ext = Path(rel).suffix.lower()
    if ext == ".pdf":
        language = translate_turn.target(request, ext)
        return (rel, language) if language else (None, None)
    found = targets(request, ext)
    if not found:
        return None, None
    return rel, (found[0] if len(found) == 1 else found)


# ---------------------------------------------------------------- the translation of an Office copy


def _where(keys: list[str], fr: bool) -> str:
    slides = sorted({int(m[1]) for k in keys if (m := re.match(r"s(\d+)\b", k))})
    if not slides:
        return ""
    shown = ", ".join(map(str, slides[:6])) + ("…" if len(slides) > 6 else "")
    if fr:
        return f" (diapositive{'s' if len(slides) > 1 else ''} {shown})"
    return f" (slide{'s' if len(slides) > 1 else ''} {shown})"


def note(kept: list[str], lang: str) -> str:
    """One short sentence: what kept its source wording and where to re-read."""
    if not kept:
        return ""
    n, fr = len(kept), lang == "fr"
    if fr:
        return (f"{n} passage{'s' if n > 1 else ''} {'ont' if n > 1 else 'a'} gardé {'leur' if n > 1 else 'sa'} "
                f"formulation d’origine{_where(kept, True)} : à relire.")
    return (f"{n} passage{'s' if n > 1 else ''} kept {'their' if n > 1 else 'its'} original wording"
            f"{_where(kept, False)}: please re-read {'them' if n > 1 else 'it'}.")


def already(mapping: dict, language: str) -> bool:
    """Every passage came back as it was. True when that is consistent with a file already in the target language
    (never when the text is recognisably French or English and another language was asked)."""
    from birds.harness import lang as detect

    text = " ".join(v.strip() for v in mapping.values() if v.strip())
    if not text:
        return False
    seen = detect.guess(text)
    want = {"French": "fr", "English": "en"}.get(language)
    return seen == want if want else seen is None


def best_effort(run, mapping: dict, groups: list[dict], language: str, generate) -> dict:
    """``translate_turn._translate`` for a .docx / .pptx: every batch once, the passages the checks cannot confirm
    asked once more together, then kept as they were (``run.office_kept``). Raises ``Incomplete`` only when most
    of the document has no usable translation."""
    from . import translate_turn as tt

    changes, seen, failed = {}, {}, {}
    total = sum(len(batch) for batch in groups)

    def take(batch: dict, out: dict) -> None:
        try:
            translated = tt._translation_result(out)
        except tt.Incomplete:
            translated = {}
        if translated.keys() - batch.keys():
            translated = {}  # unknown keys: the whole answer is unusable, never read around them
        for key, source in batch.items():
            try:
                value = tt._translated_value(source, translated.get(key), language, seen, pdf=False, recompose=False)
            except tt.Incomplete:
                failed[key] = source
                continue
            failed.pop(key, None)
            if value != source:
                changes[key] = mapping[key].replace(source, value, 1)

    for batch in groups:
        out = generate(batch)
        tt._translation_usage(run, out)
        take(batch, out)
    if failed and len(failed) <= 64:
        # One correction pass at most, on those passages only.
        for batch in list(tt._groups(dict(failed))):
            try:
                out = generate(batch, True)
            except tt.Incomplete:
                break  # out of time: what is translated is delivered, these passages keep their wording
            tt._translation_usage(run, out)
            take(batch, out)
    if failed and (len(failed) * 2 > total or not changes):
        raise tt.Incomplete
    run.office_kept = list(failed)
    return changes
