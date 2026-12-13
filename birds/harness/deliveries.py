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
        return [sentence for sentence, _ in self._corrections(content, files)]

    def _corrections(self, content, files):
        if content.lstrip().startswith(("{", "[")):
            return
        counts = self.counts(files)
        if not counts and not (self.failed and not self.done and not files):
            return
        for sentence, prose in _parts(content):
            if not prose or not _SUCCESS.search(sentence.casefold()):
                continue
            qualified = bool(_LIMIT.search(sentence.casefold()))
            kept = []
            for join, clause in _clauses(sentence):
                # With no file at all, do not mistake inline content for a receipt.
                if (_absent_file_claim(clause) if not counts else
                        self._contradicted(clause, counts, len(files), qualified)):
                    continue
                if kept:
                    kept.append(join)
                elif join:
                    # Only capitalize known sentence starters, never a file name, quote or data.
                    clause = re.sub(r"^(le|la|les|the|voici|here|copiez|pas|not)\b", lambda m: m[0].capitalize(), clause)
                kept.append(clause)
            remainder = "".join(kept)
            if remainder != sentence:
                if remainder and sentence.endswith((".", "!")) and not remainder.rstrip('»”" ').endswith((".", "!", "?")):
                    remainder = remainder.rstrip() + sentence[-1]
                yield sentence, remainder

    def _contradicted(self, sentence, counts, total, qualified):
        words = _claim_text(sentence)
        if not words or not _SUCCESS.search(words):
            return False
        named = {kind for kind, pattern in _NOUN.items() if pattern.search(words)}
        if self.failed and _ALL.search(words) and not named:
            # An exception can qualify "all files" across a clause boundary.
            return not qualified
        # A product being available, or a document created by someone else,
        # is not the agent claiming a delivery.
        receipt = _ATTACHED.search(words) or (_OUTPUT.search(words) and _HAS_STATUS.search(words))
        if receipt and any(not counts[kind] for kind in named & self.failed.keys()):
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
        corrections = dict(self._corrections(content, files))
        if not corrections:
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
        kept = "".join(corrections.get(s, s) if prose else s for s, prose in _parts(content))
        return (note + "\n\n" + kept.lstrip("\r\n")).rstrip()


_FILE = (
    r"(?:fichiers?|rapports?|documents?|classeurs?|tableurs?|pr[ée]sentations?|diaporamas?|trames?|"
    r"files?|reports?|workbooks?|spreadsheets?|presentations?|decks?|templates?|docx|xlsx|pptx)"
)
_STATE = (
    r"(?:pr[êe]te?s?|disponibles?|cr[ée][ée]e?s?|générée?s?|livrée?s?|terminée?s?|préparée?s?|jointe?s?|"
    r"ready|available|created|generated|delivered|prepared|done|complete[sd]?|attached)"
)
_STATUS = (
    r"(?:est|sont|(?:a|ont) (?:bien )?été|is|are|has been|have been)\s+"
    r"(?:(?:now|bien|désormais|maintenant|successfully)\s+){0,2}" + _STATE
)
_ACTION = (
    r"(?:voici|voilà|ci-jointe?s?|here (?:is|are)|attached (?:is|are)|j['’]ai (?:créé|joint|généré|préparé|terminé)|"
    r"i (?:have )?(?:created|attached|generated|prepared|completed))"
)
_SUCCESS = re.compile(rf"\b(?:{_STATE}|voici|voilà|here (?:is|are))\b")
_HAS_STATUS = re.compile(rf"\b{_STATUS}\b")
_OUTPUT = re.compile(rf"\b(?:{_FILE}|budgets?|feuilles?|sheets?)\b")
_ATTACHED = re.compile(
    rf"\b{_FILE}\b(?:\s+(?:word|excel|powerpoint))?\s+{_STATUS}\b|"
    rf"\b{_ACTION}\s+(?:(?:le|la|les|votre|vos|ton|ta|tes|the|your|word|excel|powerpoint|un|une|a|an)\s+){{0,3}}{_FILE}\b"
)
_INLINE = re.compile(
    r"\b(?:(?:re)?copier|coller|dans le chat|en texte|à remplir ici|copy|paste|in (?:the )?chat|"
    r"as (?:plain )?text|inline|example|exemple|à traduire|to translate)\b"
)
_APP_REFERENCE = re.compile(
    r"\b(?:dans|sous|avec|pour|for|in|into|with|using|via)\s+(?:microsoft\s+)?(?:word|excel|powerpoint)\b"
)
_QUOTED = re.compile(r'"[^"]*"|«[^«»]*»|“[^“”]*”|‘[^‘’]*’')
_JOIN = r"(?:et|mais|tandis que|alors que|and|but|while|whereas)"
_BOUNDARY = re.compile(rf"({_QUOTED.pattern})|[,;]\s+(?:{_JOIN}\s+)?|(?<!\s)\s+{_JOIN}\s+", re.I)
_PREDICATE = re.compile(
    rf"\b(?:{_ACTION}|est|sont|sera|seront|ont|a été|reste\w*|je|j['’]|dit|donne|"
    r"is|are|was|were|will|has|have|can|could|needs?|remains?|reads)\b",
)
_DATA = re.compile(r"[€$£%:：]|\s[—–-]\s")


def _clauses(sentence):
    """Separate independent statements, keeping coordinated subjects and quoted examples together."""
    words = sentence.casefold()
    if words.rstrip().endswith("?") or re.search(r"\b(?:si|if)\b", words):
        yield "", sentence
        return
    # A single predicate applies to both subjects in "Word and Excel files are ready".
    # Two independent predicates must not share a success or a negation.
    marks = [m for m in _BOUNDARY.finditer(sentence) if not m[1]]
    start, join, active, status = 0, "", False, False
    for i in range(len(marks) + 1):
        left = marks[i - 1].end() if i else 0
        right = marks[i].start() if i < len(marks) else len(sentence)
        raw = sentence[left:right].casefold()
        fragment = _QUOTED.sub("", raw)
        # After "the report is ready" another file can have an implicit status
        # ("workbook pending"). Never treat quoted text or figures as disposable.
        if (_PREDICATE.search(fragment) or _LIMIT.search(fragment) or _DATA.search(fragment)
                or raw != fragment or (status and _OUTPUT.search(fragment))):
            if active:
                yield join, sentence[start:marks[i - 1].start()]
                start, join = left, marks[i - 1][0]
            active = True
            status = bool(_HAS_STATUS.search(fragment))
        if re.search(r"[:：]|\s[—–-]\s|\b(?:example|exemple)\b", fragment):
            break  # Everything following the introduction can be user data.
    yield join, sentence[start:]


def _claim_text(sentence):
    # Check for inline data before masking quotes, including a table written as
    # a quoted CSV row after a colon or dash.
    if re.search(r"(?:[:：]|\s[—–-])\s*\S", sentence):
        return ""
    # A whole quoted statement is content in its own right. A short quoted
    # title ("Budget") can still occur inside an actual receipt.
    if any(m[0][:-1].rstrip().endswith((".", "!", "?")) for m in _QUOTED.finditer(sentence)):
        return ""
    # Ignore the quoted example or title, not an actual receipt around it.
    words = _QUOTED.sub(" ", sentence).casefold().replace("*", "").strip()
    # Protect inline answers for both total and partial failures. An unnecessary
    # correction round can rerun a writer as well as removing the user's data.
    if words.endswith("?") or _LIMIT.search(words) or _INLINE.search(words) or re.search(r'["«»“”]', words):
        return ""
    # "The Word files are ready to import into Excel" promises no workbook.
    return _APP_REFERENCE.sub("", words)


def _absent_file_claim(sentence):
    words = _claim_text(sentence)
    # "Here is the report below" can introduce an inline answer. "The report
    # is attached below" explicitly promises a downloadable file.
    claim = _ATTACHED.search(words)
    return bool(claim and (not re.search(r"\b(?:ci-dessous|below)\b", words)
                           or re.search(r"\b(?:jointe?s?|attached)\b", claim[0])))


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
            start = 0
            for match in _SENTENCE.finditer(line):
                if match[1]:
                    # Quoted sentences belong to their introduction. A receipt after the
                    # closing quote must not take the whole example with it.
                    if match[1][:-1].rstrip().endswith((".", "!", "?")) and _AFTER_QUOTE.match(line, match.end()):
                        yield line[start:match.end()], False
                        start = match.end()
                    continue
                if start < match.start():
                    yield line[start:match.start()], True
                yield match[0], False
                start = match.end()
            if start < len(line):
                yield line[start:], True


_SENTENCE = re.compile(rf"({_QUOTED.pattern})|(?<=[.!?])\s+|\n+")
_AFTER_QUOTE = re.compile(rf"\s+(?!{_JOIN}\b)\S", re.I)
_LIMIT = re.compile(
    r"\b(?:pas|sans|seuls?|seules?|aucun\w*|manqu\w*|échec|échou\w*|impossible|sauf|hormis|exception|mais|si|"
    r"partiel\w*|refus\w*|not|no|only|except|but|without|fail\w*|missing|unable|cannot|partial\w*|if|would)\b|n['’]t\b"
)
_ALL = re.compile(
    r"\b(?:tout (?:est|a été)|(?:tous les|toutes les|all(?: the)?) (?:fichiers|documents|files|livrables|outputs|"
    r"deliverables)|everything (?:is|has been)|all (?:done|ready))\b"
)
_NOUN = {
    "sheet": re.compile(r"\b(?:excel|xlsx|tableurs?|classeurs?|workbooks?|spreadsheets?)\b"),
    "document": re.compile(r"\b(?:word|docx)\b"),
    "slides": re.compile(r"\b(?:powerpoint|pptx|pr[ée]sentations?|diaporamas?|decks?)\b"),
}
_NUM = {"deux": 2, "trois": 3, "quatre": 4, "both": 2, "two": 2, "three": 3, "four": 4}
_NUMBER = re.compile(
    r"\b(\d{1,3}|" + "|".join(_NUM) + r")\s+((?:fichiers|documents|files)(?:\s+(?:word|excel|powerpoint))?|"
    r"(?:(?:word|excel|powerpoint)\s+)?(?:files|documents|classeurs|tableurs|spreadsheets|workbooks|"
    r"présentations|presentations|diaporamas|decks))\b"
)
