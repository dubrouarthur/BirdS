"""Cross-check partial Office batches against the actual tool history, never a draft's claims."""

from __future__ import annotations

import re
from collections import Counter

WRITERS = {
    "document": ("make_document", "make_word"),
    "sheet": ("make_sheet", "make_excel"),
    "slides": ("make_slides", "make_deck"),
}
_KIND = {tool: kind for kind, tools in WRITERS.items() for tool in tools}
_SUFFIX = {"document": ".docx", "sheet": ".xlsx", "slides": ".pptx"}
_LABEL = {"document": "Word", "sheet": "Excel", "slides": "PowerPoint"}


def _title(step):
    value = (getattr(step, "arguments", None) or {}).get("title")
    return " ".join(value.casefold().split()) if isinstance(value, str) else ""


class Batch:
    """A later success can settle an earlier failure, never the other way round."""

    def __init__(self, steps):
        self.done = Counter()
        pending = {}
        uncertain = set()
        alternative = set()
        for step in steps:
            kind = _KIND.get(step.tool)
            if not kind:
                continue
            key = kind, _title(step)
            if step.error or step.decision not in ("allow", "confirmed"):
                pending[key] = step
                uncertain.discard(key)
                alternative.discard(key)
                continue
            self.done[kind] += 1
            if key[1] and key in pending:
                del pending[key]
                continue
            # A different title may be a correction or a separate deliverable. A native script has no
            # title argument at all. Never ask for another write or assert a missing file on that basis.
            uncertain.update(k for k in pending if k[0] == kind)
            if not key[1]:
                alternative.update(k for k in pending if k[0] == kind)
        self.failed = {k[0]: step for k, step in pending.items() if k not in uncertain}
        self.unmatched = {k[0] for k in pending if k[1] and k not in alternative}
        self.denied = any(str(s.decision).startswith("denied") for s in pending.values())

    def counts(self, files):
        """Do not contradict a successful alternative writer such as an edit or a file conversion."""
        if not self.done or not files or not (self.failed or self.unmatched):
            return None
        counts = {kind: sum(str(f).lower().endswith(ext) for f in files) for kind, ext in _SUFFIX.items()}
        if any(counts[k] > self.done[k] for k in self.failed):
            return None
        return counts

    def conflicts(self, content, files):
        """Return the contradicted sentences only."""
        if content.lstrip().startswith(("{", "[")):
            return []
        if self.failed and not self.done and not files:
            # No file at all. A useful answer in chat can still be ready to copy.
            # Do not treat a bare "ready", an Office product or inline instructions as a receipt.
            return [s for s, prose in _parts(content) if prose and _absent_file_claim(s)]
        counts = self.counts(files)
        if not counts:
            return []
        return [s for s, prose in _parts(content) if prose and self._contradicted(s, counts, len(files))]

    def _contradicted(self, sentence, counts, total):
        words = sentence.casefold().replace("*", "").strip()
        if words.endswith("?") or _LIMIT.search(words) or not _SUCCESS.search(words):
            return False
        named = {kind for kind, pattern in _NOUN.items() if pattern.search(words)}
        if self.failed and _ALL.search(words) and not named:
            return True
        if any(not counts[kind] for kind in named & self.failed.keys()):
            return True
        for m in _NUMBER.finditer(words):
            count = _NUM.get(m[1], int(m[1]) if m[1].isdigit() else 0)
            kind = next((k for k, pattern in _NOUN.items() if pattern.search(m[2])), None)
            if count > (counts[kind] if kind in self.failed or kind in self.unmatched else total):
                return True
        return False

    def reminder(self):
        names = ", ".join(sorted({step.tool for step in self.failed.values()}))
        return (f"Partial delivery. Failed writes: {names}. Keep the successful files. Never repeat successful "
                "actions. Check the errors above. Correct only the missing output if possible, otherwise "
                "state what was not delivered. Do not claim that everything is ready.")

    def settle(self, content, files, lang):
        bad = self.conflicts(content, files)
        if not bad:
            return content
        labels = ", ".join(_LABEL[k] for k in self.failed)
        if not files:
            note = ("Aucun fichier n’a été créé." if lang == "fr" else "No file was created.")
        elif len(self.failed) > 1:
            note = (f"Certains fichiers n’ont pas pu être créés ({labels}). Les autres restent disponibles."
                    if lang == "fr" else f"Some files could not be created ({labels}). The others are still available.")
        elif labels:
            note = (f"La création d’un fichier {labels} n’a pas abouti. Les autres fichiers restent disponibles."
                    if lang == "fr" else f"One {labels} file could not be created. The other files are still available.")
        else:
            # The titles differ. A numerical overstatement is provable, the missing target is not.
            n = len(files)
            if lang == "fr":
                note = "Un fichier est joint à ce message." if n == 1 else f"{n} fichiers sont joints à ce message."
            else:
                note = "One file is attached to this message." if n == 1 else f"{n} files are attached to this message."
        remove = set(bad)
        kept = "".join(s for s, prose in _parts(content) if not prose or s not in remove)
        return (note + "\n\n" + kept.lstrip("\r\n")).rstrip()


_FILE = (
    r"(?:fichiers?|rapports?|documents?|classeurs?|tableurs?|pr[ée]sentations?|diaporamas?|trames?|"
    r"files?|reports?|workbooks?|spreadsheets?|presentations?|decks?|templates?|docx|xlsx|pptx)"
)
_ATTACHED = re.compile(
    rf"\b{_FILE}\b(?:\s+(?:word|excel|powerpoint))?\s+"
    r"(?:est|sont|a été|ont été|is|are|has been|have been)\s+(?:(?:now|bien|désormais|maintenant)\s+){0,2}"
    r"(?:pr[êe]te?s?|cr[ée][ée]e?s?|générée?s?|disponibles?|joints?|ready|attached|created|available|generated)\b|"
    rf"\b(?:voici|voilà|here (?:is|are)|j['’]ai (?:créé|joint|généré)|i (?:have )?(?:created|attached|generated))\s+"
    rf"(?:(?:le|la|les|votre|vos|ton|ta|tes|the|your|word|excel|powerpoint)\s+){{0,3}}{_FILE}\b"
)
_INLINE = re.compile(
    r"\b(?:copier|coller|ci-dessous|dans le chat|en texte|à remplir ici|copy|paste|below|in (?:the )?chat|"
    r"as (?:plain )?text|inline|example|exemple|à traduire|to translate)\b"
)


def _absent_file_claim(sentence):
    words = sentence.casefold().replace("*", "").strip()
    # A quotation or the introduction to an inline answer can mention a report
    # without promising an attachment. Never discard that text.
    return bool(not words.endswith("?") and not re.search(r'["«»“”]|(?:[:：]|\s[—–-])\s*\S', words)
                and not _LIMIT.search(words) and not _INLINE.search(words)
                and _ATTACHED.search(words))


def _parts(content):
    """Keep examples verbatim, even when the same sentence also appears in the verdict."""
    fence = ""
    for line in content.splitlines(keepends=True):
        stripped = line.strip()
        if fence:
            if stripped.startswith(fence) and not stripped.strip(fence[0]):
                fence = ""
            yield line, False
        elif match := re.match(r"`{3,}|~{3,}", stripped):
            fence = match[0]
            yield line, False
        elif line.startswith(("    ", "\t")) or stripped.startswith((">", "|")) or "`" in line:
            yield line, False
        else:
            for part in _SENTENCE.split(line):
                yield part, bool(part.strip())


_SENTENCE = re.compile(r"((?<=[.!?])\s+|\n+)")
_LIMIT = re.compile(
    r"\b(?:pas|sans|seuls?|seules?|aucun\w*|manqu\w*|échec|échou\w*|impossible|sauf|hormis|mais|si|"
    r"partiel\w*|refus\w*|not|no|only|except|but|without|fail\w*|missing|unable|cannot|partial\w*|if|would)\b|n['’]t\b"
)
_SUCCESS = re.compile(
    r"\b(?:pr[êe]te?s?|disponibles?|cr[ée][ée]e?s?|générée?s?|livrée?s?|terminée?s?|préparée?s?|voici|voilà|"
    r"ready|available|created|generated|delivered|prepared|done|complete[sd]?|attached|here (?:is|are))\b"
)
_ALL = re.compile(
    r"\b(?:tout (?:est|a été)|(?:tous les|toutes les|all(?: the)?) (?:fichiers|documents|files|livrables|outputs|"
    r"deliverables)|everything (?:is|has been)|all (?:done|ready))\b"
)
_NOUN = {
    "sheet": re.compile(r"\b(?:excel|xlsx|tableurs?|classeurs?|workbooks?|spreadsheets?)\b"),
    "document": re.compile(r"\b(?:word|docx)\b"),
    "slides": re.compile(r"\b(?:powerpoint|pptx|pr[ée]sentations?|decks?)\b"),
}
_NUM = {"deux": 2, "trois": 3, "quatre": 4, "both": 2, "two": 2, "three": 3, "four": 4}
_NUMBER = re.compile(
    r"\b(\d{1,3}|" + "|".join(_NUM) + r")\s+((?:fichiers|documents|files)(?:\s+(?:word|excel|powerpoint))?|"
    r"(?:(?:word|excel|powerpoint)\s+)?(?:files|documents|classeurs|tableurs|spreadsheets|workbooks|"
    r"présentations|presentations|decks))\b"
)
