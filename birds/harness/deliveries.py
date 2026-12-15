"""Cross-check partial Office batches against the actual tool history, never a draft's claims."""

from __future__ import annotations

import json
import re
from collections import Counter
from dataclasses import dataclass

WRITERS = {
    "document": ("make_document", "make_word"),
    "sheet": ("make_sheet", "make_excel"),
    "slides": ("make_slides", "make_deck"),
}
_KIND = {tool: kind for kind, tools in WRITERS.items() for tool in tools}
_SUFFIX = {"document": ".docx", "sheet": ".xlsx", "slides": ".pptx"}
_LABEL = {"document": "Word", "sheet": "Excel", "slides": "PowerPoint"}

# Only an unambiguous request for one file. Separate copies can legitimately differ by title alone.
_ONE = r"\b(?:un|une|a|an|one|1)\s+(?:(?:seule?|single)\s+)?"
_SINGLE = {
    "make_document": re.compile(_ONE + r"(?:document|rapport|fiche|report|word|docx)\b"),
    "make_sheet": re.compile(_ONE + r"(?:tableur|classeur|spreadsheet|workbook|excel|xlsx)\b"),
    "make_slides": re.compile(_ONE + r"(?:pr[ée]sentation|diaporama|deck|powerpoint|pptx)\b"),
}
_COPIES = re.compile(r"\b(?:copies|exemplaires|versions|variantes|variants|each|every|per|par|chaque|chacune?|plusieurs|"
                     r"another|autre|distincte?s?|s[ée]par[ée]s?|separate|respectivement|"
                     r"(?:et|puis|and|then)\s+(?:une?|a|one|pour|for))\b")


# Only positively requested, distinct file formats. A reference to a source,
# a conversion, alternatives or a graph *inside* a document is not a batch.
_CREATE = re.compile(
    r"\b(?:cr[ée]e[rz]?|g[ée]n[èe]re[rz]?|pr[ée]pare[rz]?|fais|faites|produi[st]|fournis|livre[rz]?|"
    r"write|create|generate|prepare|make|build|produce|deliver|provide)\b(?:-moi)?", re.I)
_EXCLUDE = re.compile(
    r"\b(?:ou|soit|or|either|sans|pas|aucun\w*|sauf|ni|ne|non|plutôt|instead|no|not|never|without|only|"
    r"seulement|uniquement|facultati\w*|option\w*|si|if|unless|comment|how|exempl\w*|example\w*|"
    r"convert\w*|transform\w*|modifi(?!able)\w*|edit(?!able)\w*|tradui\w*|translate|avant de|before|attends?|wait|"
    r"annul\w*|oublie[rz]?|laisse[rz]? tomber|cancel\w*|skip|omit|drop|ignore|forget|hold off|"
    r"sous r[ée]serve|[àa] condition|s['’]ils?(?! (?:te|vous) pla[iî]t\b)|apr[èe]s (?:mon accord|ma validation)|"
    r"subject to|pending approval|(?:once|when) approved|(?:after|upon) (?:my )?approval|"
    r"deuxi[èe]me|second|another|variantes?|versions?|brouillon|prompt|explic\w*|explique\w*|explain|modèle de demande)\b|\bn['’]|\wn['’]t\b", re.I)
# Only a complete, separate constraint on the data can negate something without
# affecting delivery. Leave mixed clauses and unknown objects to the model.
_DATA_CONSTRAINT = re.compile(
    r"(?:(?:ne supposez?|n['’]inventez?) (?:aucune? |pas de |pas d['’])"
    r"(?:devises?|unit[ée]s?|ann[ée]es?|dates?|chiffres?|donn[ée]es?|valeurs?|montants?|taux)(?: manquante?s?)?|"
    r"(?:do not|don['’]t|never) (?:assume|invent|guess) (?:(?:an?|any|the) )?(?:missing )?"
    r"(?:currency|currencies|units?|years?|dates?|numbers?|figures?|data|values?|amounts?|rates?))[.!;]?", re.I)
_FILE_FORMAT = re.compile(
    r"\s*(?:(?:une?|an?|the|le|la|les|des)\s+)?(?:(?:fichier|file|petit|short|brief|new|nouveau)\s+)?"
    r"(?:(?P<sheet>tableur|classeur|workbook|spreadsheet|xlsx|excel|(?:tableau de bord|dashboard)(?: kpi)? excel|"
    r"tableau de bord(?: modifiable)? dans un classeur|(?:editable )?dashboard in (?:a|an excel) (?:workbook|spreadsheet))|"
    r"(?P<slides>pr[ée]sentation|diaporama|(?:(?:\d{1,2}|deux|trois|quatre|two|three|four) )?"
    r"(?:diapos(?:itives)?|slides)|slide deck|deck|pptx|powerpoint)|"
    r"(?P<document>(?:document|rapport|note|report) (?:word|docx)|word|docx))\b", re.I)
_FILE_JOIN = re.compile(r"\s*(?:,\s*)?(?:\b(?:et|puis|ainsi que|and|then)\b|[+,;])\s*", re.I)
_QUALIFIER = re.compile(r"\s+(?:Excel|XLSX|Word|DOCX|PowerPoint|PPTX|workbook|spreadsheet|document|report|presentation|file)\b", re.I)


def requested_formats(request: str) -> tuple[str, ...]:
    """Only a direct list of new files in the user's instruction. Never read a tool result or a plan."""
    if not request or len(request) > 3000:
        return ()
    text = " ".join(request.split())
    text = re.sub(r'```.*?(?:```|$)|`[^`]*`|«[^»]*»|"[^"]*"|“[^”]*”', " ", text)
    start = _CREATE.search(text)
    if not start or start.start() > 80 or ":" in text[:start.start()]:
        return ()
    if any(_EXCLUDE.search(clause) and not _DATA_CONSTRAINT.fullmatch(clause)
           for clause in re.split(r"(?<=[.!;]) ", text)):
        return ()
    outputs = []
    pos = start.end()
    if now := re.compile(r" (?:maintenant|now)\b", re.I).match(text, pos):
        pos = now.end()
    while item := _FILE_FORMAT.match(text, pos):
        kind = item.lastgroup
        if kind in outputs:  # counts and variants require interpretation by the model
            return ()
        outputs.append(kind)
        end = item.end()
        if qualifier := _QUALIFIER.match(text, end):
            end = qualifier.end()
        if re.match(r" (?:formul\w*|macro\w*|functions?|fonctions?|tips?|instructions?|plugins?|"
                    r"templates?|mod[èe]les?|commands?|commandes?|skills?)\b", text[end:], re.I):
            return ()
        join = _FILE_JOIN.match(text, end)
        if not join:
            break
        verb = _CREATE.match(text, join.end())
        pos = verb.end() if verb else join.end()
    return tuple(outputs) if len(outputs) >= 2 else ()


def missing_writers(omitted, replacements, available):
    writers = [replacements.get(WRITERS[k][0], WRITERS[k][0]) for k in omitted]
    return tuple(name for name in writers if name in available)


def completion_note(writers):
    return ("The file list is incomplete. Only these requested files have not been attempted: "
            + ", ".join(writers) + ". Use the corresponding tools now with the facts already available. "
            "Preserve the other files. Do not repeat successful actions or invent missing information. "
            "If blocked, explain exactly what is missing.")


def retitled_copy(call, ctx, steps) -> str:
    """Skip a second download with identical contents, only after the first was delivered."""
    from birds.harness import guard

    writer = call.get("name")
    if writer not in _SINGLE or not ctx.files:
        return ""
    text = (ctx.request or "").casefold()
    if len(_SINGLE[writer].findall(text)) != 1 or _COPIES.search(text) or _NUMBER.search(text):
        return ""
    # Compare what the writer actually receives, e.g. a section's "body" becomes "content".
    args, error = guard.validate_args(writer, call.get("arguments"), ctx.config.allowed_tools)
    if error:
        return ""

    def payload(arguments):
        # Preserve even the distinction between true and 1 in spreadsheet cells.
        return json.dumps({k: v for k, v in arguments.items() if k != "title"}, sort_keys=True, default=str)

    body = payload(args)
    for step in reversed(steps):
        if step.tool != writer or step.error or step.decision not in ("allow", "confirmed"):
            continue
        preview = (step.info or {}).get("preview_file")
        if preview and any(str(f).rsplit("/", 1)[-1] == preview for f in ctx.files) and payload(step.arguments) == body:
            return ("The requested file with the same content was already delivered. Changing the title alone "
                    "would create a duplicate. Use the existing file or edit it if it needs a correction.")
    return ""


def _title(step):
    value = (getattr(step, "arguments", None) or {}).get("title")
    return " ".join(value.casefold().split()) if isinstance(value, str) else ""


@dataclass(frozen=True)
class Evidence:
    """Files actually returned by the turn, including alternatives from edits or conversions."""

    total: int
    counts: dict[str, int]
    failed: dict
    unmatched: set[str]
    covered: set[str]
    omitted: tuple[str, ...] = ()

    @property
    def missing(self):
        return (*self.failed, *self.omitted)

    def reminder(self):
        names = ", ".join(sorted({step.tool for step in self.failed.values()}))
        return (f"Partial delivery. Failed writes: {names}. Keep the successful files. Never repeat successful "
                "actions. Check the errors above. Correct only the missing output if possible, otherwise "
                "state what was not delivered. Do not claim that everything is ready.")


class Batch:
    """A later success can settle an earlier failure, never the other way round."""

    def __init__(self, steps):
        self.tried = set()
        self.done = Counter()
        pending = {}
        uncertain = set()
        alternative = set()
        edited_at, failed_at = {}, {}
        for index, step in enumerate(steps):
            kind = _KIND.get(step.tool)
            if not kind:
                # The editor reports the exact name only when handing over a new version.
                if (step.tool in ("edit_office_file", "run_office_script") and not step.error
                        and step.decision in ("allow", "confirmed")):
                    report = (getattr(step, "info", None) or {}).get("office")
                    if isinstance(report, dict) and isinstance(report.get("file"), str):
                        edited_at[report["file"]] = index
                continue
            self.tried.add(kind)
            key = kind, _title(step)
            if step.error or step.decision not in ("allow", "confirmed"):
                pending[key] = step
                failed_at[key] = index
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
        self._denied = {k[0] for k, s in pending.items() if str(s.decision).startswith("denied")}
        self.denied = bool(self._denied)
        # A previous edit is a real delivery, but cannot repair a subsequent failed write.
        self._prior = {}
        for kind, step in self.failed.items():
            cutoff = failed_at[kind, _title(step)]
            self._prior[kind] = {name for name, pos in edited_at.items() if pos < cutoff}

    def evidence(self, files, expected=()) -> Evidence:
        # A resumed writer can reuse a path. Only its last bytes survive in the workspace.
        paths = {str(f) for f in files if f}
        counts = {kind: sum(f.lower().endswith(ext) for f in paths) for kind, ext in _SUFFIX.items()}
        # An alternative writer can cover a failed format, never the failures of the whole batch.
        # A previous version also does not establish that the person approved another file.
        covered = set()
        for kind in self.failed:
            earlier = sum(f.lower().endswith(_SUFFIX[kind]) and f.rsplit("/", 1)[-1] in self._prior[kind]
                          for f in paths)
            if kind not in self._denied and counts[kind] > self.done[kind] + earlier:
                covered.add(kind)
        omitted = ()
        if (expected and any(counts[k] and self.done[k] for k in expected)
                and not any(p.lower().endswith(".zip") for p in paths)):
            omitted = tuple(k for k in expected if not counts[k] and k not in self.tried)
        return Evidence(len(paths), counts, {k: v for k, v in self.failed.items() if k not in covered},
                        self.unmatched - covered, covered, omitted)

    def conflicts(self, content, files):
        """Return the contradicted sentences only."""
        return [sentence for sentence, _ in self._corrections(content, self.evidence(files))]

    def _corrections(self, content, evidence):
        if content.lstrip().startswith(("{", "[")):
            return
        if not (evidence.missing or evidence.unmatched):
            return
        if not evidence.total and (self.done or not evidence.failed):
            return
        for sentence, prose in _parts(content):
            if not prose or not _SUCCESS.search(sentence.casefold()):
                continue
            qualified = bool(_LIMIT.search(sentence.casefold()))
            kept = []
            for join, clause in _clauses(sentence):
                # With no file at all, do not mistake inline content for a receipt.
                if (_absent_file_claim(clause) if not evidence.total else
                        self._contradicted(clause, evidence, qualified)):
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

    @staticmethod
    def _contradicted(sentence, evidence, qualified):
        words = _claim_text(sentence)
        if not words or not _SUCCESS.search(words):
            return False
        named = {kind for kind, pattern in _NOUN.items() if pattern.search(words)}
        if evidence.missing and _ALL.search(words) and not named:
            # An exception can qualify "all files" across a clause boundary.
            return not qualified
        # A product being available, or a document created by someone else,
        # is not the agent claiming a delivery.
        receipt = _ATTACHED.search(words) or (_OUTPUT.search(words) and _HAS_STATUS.search(words))
        if receipt and any(not evidence.counts[kind] for kind in named.intersection(evidence.missing)):
            return True
        for m in _NUMBER.finditer(words):
            count = _NUM.get(m[1], int(m[1]) if m[1].isdigit() else 0)
            kind = next((k for k, pattern in _NOUN.items() if pattern.search(m[2])), None)
            if count > evidence.counts.get(kind, evidence.total):
                return True
        return False

    def settle(self, content, files, lang, expected=()):
        evidence = self.evidence(files, expected)
        corrections = dict(self._corrections(content, evidence))
        if not corrections and not evidence.omitted:
            return content
        labels = ", ".join(_LABEL[k] for k in evidence.missing)
        if evidence.omitted:
            formats = ", ".join(_SUFFIX[k][1:].upper() for k in evidence.missing)
            if len(evidence.missing) == 1:
                note = f"Le fichier {formats} manque encore." if lang == "fr" else f"The {formats} file is still missing."
            else:
                note = (f"Livraison partielle. Il manque encore les fichiers {formats}." if lang == "fr"
                        else f"Partial delivery. Missing files ({formats}).")
        elif not evidence.total:
            note = ("Aucun fichier n’a été créé." if lang == "fr" else "No file was created.")
        elif len(evidence.failed) > 1:
            note = (f"Certains fichiers n’ont pas pu être créés ({labels}). Les autres restent disponibles."
                    if lang == "fr" else f"Some files could not be created ({labels}). The others are still available.")
        elif labels:
            note = (f"La création d’un fichier {labels} n’a pas abouti. Les autres fichiers restent disponibles."
                    if lang == "fr" else f"One {labels} file could not be created. The other files are still available.")
        else:
            # The titles differ. A numerical overstatement is provable, the missing target is not.
            n = evidence.total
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
