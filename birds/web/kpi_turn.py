"""Serve simple one-table KPI requests and explicit CSV or workbook comparisons without inference."""

from __future__ import annotations

import base64
import binascii
import hashlib
import re
import time
from decimal import ROUND_HALF_UP, Decimal

from .backends import MIME, ChatRequest, RunContext, conv_lang, final_event, usage_event

_INTENT = re.compile(r"\b(?:kpis?|tableau de bord|dashboard|indicateurs cl[ée]s)\b", re.I)
# A spreadsheet can be the requested output too. Only accept these format
# names in the words that designate the source.
_TABLE_INPUT = re.compile(
    r"\b(?:depuis|avec|partir de|from|using|based on)"
    r"(?: (?:ce|le|mon|fichier|classeur|the|this|my|attached)){0,3} (?:csv|tsv|excel|xlsx)\b"
)
# Recognise only the simple request. Any particular metric, filter, source name,
# chart, date, extra task or other constraint belongs to the general agent.
_WORDS = frozenset(
    """
    fais fait faites faire cree creez creer genere generer generez prepare preparer preparez
    construis transforme produis calcule donne moi nous stp svp s il te vous plait peux tu
    voudrais veux je j aimerais avoir pouvez pourrais bonjour merci sur pour
    des mes un une les le la de du d a partir avec depuis ce cette cet ces mon ma ca ceci
    donnees joint jointe jointes joints fichier document classeur tableur ci dessous en et
    kpi kpis tableau bord indicateurs cles presentation diapositive diapositives diapos
    make create build generate prepare produce calculate give me please could you can
    would i like want hi thanks
    turn this these into from using based on with my an the data attached file spreadsheet table
    workbook dataset below and as for dashboard slide slides deck presentation export of
    pptx powerpoint dans in
""".split()
)


def _formats(instruction: str) -> tuple[bool, bool]:
    """Read requested outputs independently of their order, ignoring source spreadsheets."""
    from birds.harness.analysis.cells import plain

    words = plain(re.sub(r"[-’'.,!?\s:]+", " ", instruction))
    # Remove source mentions first, including "turn this spreadsheet into ...".
    # A remaining bare format ("KPI tableur", "as spreadsheet") is an output.
    workbook = r"\b(?:classeur|tableur|workbook|spreadsheet)\b"
    outputs = re.sub(
        r"\b(?:depuis|avec|du|de|from|using|based on|with|of|data in|turn|transforme)"
        r"(?: (?:ce|le|mon|un|fichier|the|this|my|a|attached|kpis?)){0,3} " + workbook,
        "", words,
    )
    slides = re.compile(r"\b(?:diapos?(?:itives?)?|presentation|slides?|deck|pptx|powerpoint)\b")
    wants_slides = bool(slides.search(outputs))
    wants_book = bool(re.search(workbook, outputs))
    # A separate dashboard and a presentation imply two files, in either order.
    # "KPI presentation and slides" describes a single presentation.
    if wants_slides and not wants_book:
        wants_book = any(_INTENT.search(part) and not slides.search(part)
                         for part in re.split(r"\b(?:et|and)\b", outputs))
    return wants_slides or not wants_book, wants_book


def _eligible(request: ChatRequest) -> bool:
    return not (
        request.resume is not None
        or request.agent_slice is not None
        or request.agent_plan is not None
        or request.studio
        or request.repo
        or request.images
        or request.redo
        # A stored search preference does not request research. Only the
        # user's actual instructions can take this simple file task online.
        or request.agent_notes
        or request.work_steer
    )


# Only the unmodified composer templates in a new, empty chat. An ordinary request
# for a demonstration or a follow-up about an earlier document still needs the agent.
_UPLOAD_PROMPTS = {
    "Crée un tableau de bord KPI à partir de ce fichier et prépare les diapositives.":
        "Joignez le fichier CSV ou XLSX, ou son archive ZIP, pour créer le tableau de bord et les diapositives.",
    "Create a KPI dashboard from this file and prepare the slides.":
        "Attach a file (CSV, XLSX or a ZIP containing it) to create the dashboard and slides.",
    "Compare les KPI de ces deux fichiers et prépare les diapositives.":
        "Joignez deux fichiers CSV ou XLSX. Le premier servira de référence pour la comparaison.",
    "Compare the KPIs of these two files and prepare the slides.":
        "Attach two files (CSV or XLSX). The first will serve as the baseline for the comparison.",
}


def _other_context(request: ChatRequest) -> bool:
    return bool(any(request.history_brief) or request.canvas or request.made or request.canvas_media
                or request.knowledge or request.api or (request.notes or {}).get("items")
                or (request.personal or {}).get("project"))


def _missing_upload(request: ChatRequest) -> str:
    if (len(request.messages) != 1 or request.messages[0].get("role") != "user"
            or request.attachments or not _eligible(request) or _other_context(request)):
        return ""
    return _UPLOAD_PROMPTS.get(request.messages[0]["content"].strip(), "")


# Extract quoted sheet names before normalising the surrounding command. Cell ranges,
# filters, or further instructions are never stripped to force a native comparison.
_SHEET_NAME = r'(?:"[^"]{1,31}"|«[^«»]{1,33}»|“[^“”]{1,31}”)'
_SHEETS = re.compile(
    r" (?:sur (?:la feuille|les feuilles|l[’']onglet|les onglets)|(?:on|in) (?:the )?(?:work)?sheets?) "
    rf"({_SHEET_NAME})(?: (?:et|and) ({_SHEET_NAME}))?", re.I,
)


_TITLES_ONLY = re.compile(rf"({_SHEET_NAME})(?: (?:et|and) ({_SHEET_NAME}))?", re.I)
_PICK_SINGLE = (
    "Plusieurs feuilles contiennent des données. Choisissez celle à analyser ou indiquez son nom entre guillemets.",
    "Several sheets contain data. Choose one to analyse or type its name in quotes.",
)
_PICK_SHEETS = (
    "Plusieurs feuilles sont visibles. Choisissez celles à comparer ou indiquez leur nom entre guillemets.",
    "Several sheets are visible. Choose the sheets to compare or type their names in quotes.",
)
_VISIBLE = re.compile(
    r"(?:feuille visible n° ([1-9]\d?)|visible sheet #([1-9]\d?)"
    r"|feuilles visibles n° ([1-9]\d?) et ([1-9]\d?)|visible sheets #([1-9]\d?) and #([1-9]\d?))", re.I
)


def _choices(sources, ctx):
    """Only on a bound clarification. Return labels for the ephemeral controls, never for the LLM."""
    from . import kpi_data

    options = []
    for index, source in enumerate(sources):
        if not source["name"].lower().endswith(".xlsx"):
            continue
        ctx.check()
        try:
            raw = _raw(source)
            if not 0 < len(raw) <= kpi_data.MAX_BYTES:
                return []
            names = kpi_data._xlsx(raw, "", lambda fr, en: en, [], names_only=True)
        except Exception:  # A malformed second file must not disclose parser details.
            return []
        if any(not name.strip() or len(name) > 31 for name in names):
            return []
        options.append({"period": index, "names": names})
    return options


def _sheet_memo(request, history, clarification):
    """Bind a one-turn answer to this thread, prompt and ordered inputs. This is
    a consistency check, never an authorization. All inputs are validated again."""
    from .kpi_data import _SHEET_CHOICE

    files = request.attachments
    if (not request.conversation_id or _other_context(request)
            or any(a.get("patches") or a.get("selection") for a in files)):
        return None
    if clarification in _PICK_SINGLE:
        if len(files) != 1 or not files[0]["name"].lower().endswith((".xlsx", ".zip")):
            return None
    else:
        fr, en = _SHEET_CHOICE
        if (len(files) != 2 or len({a["name"].casefold() for a in files}) != 2
                or not any(a["name"].lower().endswith(".xlsx") for a in files)
                or any(not a["name"].lower().endswith((".xlsx", ".csv")) for a in files)
                or clarification not in (*_PICK_SHEETS, f"Référence — {fr}", f"Période comparée — {fr}",
                                         f"Baseline — {en}", f"Comparison period — {en}")):
            return None
    digest = hashlib.sha256()

    def add(text):
        buf = text.encode("utf-8")
        digest.update(len(buf).to_bytes(8, "big"))
        digest.update(buf)

    add(request.conversation_id)
    for message in history:
        add(message["role"])
        add(message["content"])
    add(clarification)
    for file in files:
        add(file["name"])
        add(file.get("encoding", "text"))
        add(file["content"])
    return "kpi-sheet:" + digest.hexdigest()


def _sheet_reply(request, prompt):
    prompt = prompt.removesuffix(".").rstrip()
    choice = _SHEETS.fullmatch(" " + prompt)
    ordinal = _VISIBLE.fullmatch(prompt)
    if len(request.messages) < 3 or any(a.get("fresh") is not False for a in request.attachments):
        return None
    if choice:
        a, b = choice.groups()
        forms = ((f"sur les feuilles {a} et {b}", f"on sheets {a} and {b}") if b else
                 (f"sur la feuille {a}", f"on sheet {a}"))
        if prompt.casefold() not in {s.casefold() for s in forms}:
            return None
    elif request.messages[-2]["content"] in (*_PICK_SHEETS, *_PICK_SINGLE):
        choice = tuple(int(n) for n in ordinal.groups() if n) if ordinal else _TITLES_ONLY.fullmatch(prompt)
        if not choice:
            return None
    else:
        return None
    original, answer, reply = request.messages[-3:]
    instruction = original["content"].strip()
    if ([original["role"], answer["role"], reply["role"]] != ["user", "assistant", "user"]
            or answer.get("interrupted") or not answer.get("memo")
            or len(instruction) > 220 or "\n" in instruction or _SHEETS.search(instruction)
            or answer["memo"] != _sheet_memo(request, request.messages[:-2], answer["content"])):
        return None
    return instruction, choice


def _pair(request: ChatRequest):
    # Only the immediate reply to a sheet clarification may reuse earlier inputs.
    # A named metric, requested filter, named period or additional task belongs to the agent.
    if len(request.attachments) < 2 or not _eligible(request):
        return None
    from birds.harness.analysis.cells import plain

    prompt = request.messages[-1]["content"].strip()
    if "\n" in prompt or len(prompt) > 220:
        return None
    files = [a for a in request.attachments if a.get("fresh")]
    if not files:
        resumed = _sheet_reply(request, prompt)
        if not resumed:
            return None
        prompt, choice = resumed
        files = request.attachments
    else:
        choice = _SHEETS.search(prompt)
        if choice:
            prompt = prompt[:choice.start()] + " " + prompt[choice.end():]
    words = plain(re.sub(r"[-’'.,!?\s:]+", " ", prompt))
    match = re.fullmatch(
        r"(?:please |peux tu |pouvez vous |can you )?compare(?:r|z)? "
        r"(?:(?:les|mes|the|my) )?kpis? "
        r"(?:(?:de|des|entre|from|of|between|for|in) )?"
        r"(?:(?:ces|les|mes|the|these|my) )?(?:(?:deux|two|2) )?"
        r"(?P<kind>fichiers(?: csv| xlsx| excel)?|(?:csv|xlsx|excel)(?: files?)?|files|periodes|periods"
        r"|classeurs|workbooks|tableurs|spreadsheets)"
        r"(?: (?:joints|attached))?"
        r"(?P<slides> (?:et|and) (?:(?:prepare|cree|genere|make|create|generate) )?"
        r"(?:(?:les|une|des|a|the) )?(?:diapositives|diapos|presentation|slides|deck|pptx))?",
        words,
    )
    if not match:
        return None
    if len(files) != 2 or any(a.get("selection") or a.get("patches") or
                              not a["name"].lower().endswith((".csv", ".xlsx")) for a in files):
        return None
    books = [i for i, a in enumerate(files) if a["name"].lower().endswith(".xlsx")]
    kind = match["kind"]
    wants_books = "xlsx" in kind or "excel" in kind or kind in {"classeurs", "workbooks", "tableurs", "spreadsheets"}
    if ("csv" in kind and books) or (wants_books and len(books) != 2):
        return None
    sheets = ["", ""]
    if isinstance(choice, tuple):
        if len(choice) != len(books):
            return None
        for i, n in zip(books, choice, strict=True):
            sheets[i] = n
    elif choice:
        # Straight and English quotes delimit the exact worksheet name, including spaces.
        titles = [q[1:-1].strip() if q.startswith("«") else q[1:-1] for q in choice.groups() if q]
        if not all(title.strip() for title in titles) or len(titles) > len(books):
            return None
        for i in books:
            sheets[i] = titles[0] if len(titles) == 1 else titles[i]
    return files, bool(match["slides"]), sheets, prompt


def _source(request: ChatRequest) -> tuple[str, bytes, str, str | int] | None:
    if not _eligible(request):
        return None
    prompt = request.messages[-1]["content"].strip()
    instruction, _, pasted = prompt.partition("\n")
    fresh = [a for a in request.attachments if a.get("fresh")]
    candidates = fresh or request.attachments
    sheet = ""
    if (not pasted and len(instruction) <= 220 and len(candidates) == 1
            and candidates[0]["name"].lower().endswith((".xlsx", ".zip"))):
        resumed = None if fresh else _sheet_reply(request, prompt)
        if resumed:
            instruction, choice = resumed
        else:
            choice = _SHEETS.search(instruction)
            if choice:
                instruction = instruction[:choice.start()] + " " + instruction[choice.end():]
        if isinstance(choice, tuple):
            if len(choice) != 1:
                return None
            sheet = choice[0]
        elif choice:
            title, second = choice.groups()
            sheet = title[1:-1].strip() if title.startswith("«") else title[1:-1]
            if second or not sheet.strip():
                return None
    if not instruction or len(instruction) > 220 or not _INTENT.search(instruction):
        return None
    from birds.harness.analysis.cells import plain

    words = plain(re.sub(r"[-’'.,!?\s:]+", " ", instruction))
    if not set(_TABLE_INPUT.sub("", words).split()) <= _WORDS:
        return None
    if "?" in instruction and words in {"kpi", "kpis", "tableau de bord", "dashboard"}:
        return None
    if pasted.strip():
        # The header is the first line after the request. Never merge two sources.
        pasted = pasted.strip()
        if fresh or "\n" not in pasted or not re.search("[,;\t]", pasted.split("\n", 1)[0]):
            return None
        return "", pasted.encode("utf-8"), instruction, ""
    if not fresh and (request.canvas or request.made):
        return None
    if len(candidates) != 1:
        return None
    source = candidates[0]
    name = source["name"]
    if source.get("selection") or source.get("patches") or not name.lower().endswith((".csv", ".tsv", ".xlsx", ".zip")):
        return None
    try:
        return name, _raw(source), instruction, sheet
    except (ValueError, binascii.Error):
        return None


def _raw(source):
    if source.get("encoding") == "base64":
        return base64.b64decode(source["content"], validate=True)
    return source["content"].encode("utf-8")


def _summary(data: dict, name: str, en: bool) -> str:
    # Keep all untrusted labels in code spans, never as Markdown links or HTML.
    def label(text):
        return "`" + " ".join(text.replace("`", "ʼ").split()) + "`"

    def fmt(amount):
        text = f"{Decimal(str(amount)):,f}"
        return text if en else text.replace(",", "\u202f").replace(".", ",")

    def percent(amount, base):
        pct = (amount * 100 / base).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)
        return fmt(pct.normalize()) + ("%" if en else "\u00a0%")

    value, group = label(data["value"]), label(data["group"])
    if data.get("periods"):
        left, right = map(label, data["periods"])
        first, second = data["totals"]
        delta = second - first
        change = ("+" if delta > 0 else "") + fmt(delta)
        if first > 0:
            change += " (" + percent(delta, first) + ")"
        n, total = data["shared"], len(data["items"])
        equivalent = ""
        if n < total:
            diff = data["matched"][1] - data["matched"][0]
            comparable = ("+" if diff > 0 else "") + fmt(diff)
            equivalent = (f" Like-for-like change **{comparable}**." if en else
                          f" À périmètre constant, l’écart est de **{comparable}**.")
        if en:
            return (f"The total for {value} went from **{fmt(first)}** to **{fmt(second)}**, a change of **{change}**.\n\n"
                    f"Baseline {left} → comparison {right}.\n\n"
                    f"Summed by {group}. The chart compares {n} of {total} groups present in both files. "
                    f"Totals include all groups.{equivalent}")
        return (f"Le total de la colonne {value} passe de **{fmt(first)}** à **{fmt(second)}**, soit **{change}**.\n\n"
                f"Référence {left} → comparaison {right}.\n\n"
                f"Sommes par {group}. Le graphique compare les groupes communs aux deux fichiers "
                f"({n} sur {total}). Les totaux incluent tous les groupes.{equivalent}")
    source = label(name) if name else ("the pasted table" if en else "le tableau collé")
    if data["sheet"]:
        source += " · " + label(data["sheet"])
    rows = data["rows"]
    noun = ("row" if en else "ligne") + ("s" if rows > 1 else "")
    if data.get("trend"):
        start, end = data["items"][0], data["items"][-1]
        first, last = Decimal(str(start["value"])), Decimal(str(end["value"]))
        change = last - first
        rate = f" ({percent(change, first)})" if first > 0 else ""
        period = f"{label(start['label'])} → {label(end['label'])}"
        overview = (f"{value} went from **{fmt(first)}** to **{fmt(last)}**{rate}."
                    if en else f"{value} passe de **{fmt(first)}** à **{fmt(last)}**{rate}.")
        delivery = ("The editable presentation is attached." if en else "La présentation modifiable est jointe.")
        return "\n".join([overview, "", f"{period} · {source}", *data["warnings"], "", delivery])
    total = Decimal(str(data["total"]))
    if data["value"] in data["columns"]:
        method = f"I summed {value} by {group}" if en else f"J’ai additionné {value} par {group}"
    else:
        method = f"I counted rows by {group}" if en else f"J’ai compté les lignes par {group}"
    lines = [method + (" from " if en else " dans ") + f"{source} ({rows} {noun}).", "", f"- Total **{fmt(total)}**"]
    if data["total_cost"] is not None:
        margin = total - Decimal(str(data["total_cost"]))
        ratio = f" ({percent(margin, total)})" if total > 0 else ""
        lines.append(
            ("- Gross profit" if en else "- Marge brute")
            + f" **{fmt(margin)}{ratio}** · {value} − {label(data['cost'])}"
        )
    if data["total_target"] is not None:
        target = Decimal(str(data["total_target"]))
        attainment = "target attainment" if en else "taux d’atteinte"
        ratio = f" · {attainment} **{percent(total, target)}**" if target > 0 else ""
        lines.append(f"- {label(data['target'])} **{fmt(target)}**{ratio}")
    if data["warnings"]:
        lines.extend(["", *data["warnings"]])
    lines.extend(
        ["", "The editable presentation is attached." if en else "La présentation modifiable est jointe à ma réponse."]
    )
    return "\n".join(lines)


def try_run(request: ChatRequest, ctx: RunContext) -> bool:
    pair = _pair(request)
    source = _source(request) if pair is None else None
    missing = _missing_upload(request) if not pair and not source else ""
    if not source and not pair and not missing:
        # history._render appends tool memos to the model's context. Leave the
        # readable question intact but remove this private bookkeeping field.
        for message in request.messages:
            if message.get("role") == "assistant" and re.fullmatch(r"kpi-sheet:[0-9a-f]{64}", message.get("memo") or ""):
                message.pop("memo")
        return False
    from birds.harness.lang import guess

    from .kpi_data import _Error, _SheetChoice, analyze
    from .kpi_deck import deck, value_label

    start = time.monotonic()
    ctx.check()
    # The table may be in a different language from the actual request.
    instruction = pair[3] if pair else source[2] if source else request.messages[-1]["content"]
    lang = guess(instruction) or conv_lang(request)

    def done(text, files, memo=None, options=None):
        ctx.check()
        # Set before the final event can reach the stream reader on another thread.
        ctx.local_kpi_only = True
        ctx.emit({"type": "answer", "content": text, "stop_reason": "answer", "files": files,
                  "sources": [], "widgets": [], "charts": [], **({"memo": memo} if memo else {}),
                  **({"kpi_sheets": options} if options else {})})
        ctx.emit(usage_event(model="Bird", thinking=False, seconds=time.monotonic() - start))
        ctx.emit(final_event())
        return True

    if missing:
        return done(missing, [])

    if pair:
        from . import kpi_compare

        sources, include_slides, sheets, _ = pair
        en = lang == "en"
        files = []
        try:
            comparison = kpi_compare.compare([(a["name"], _raw(a)) for a in sources], lang=lang, sheets=sheets)
            text = "\n\n".join([_summary(comparison, "", en), *comparison["warnings"]])
            formats = [(".xlsx", kpi_compare.workbook)]
            if include_slides:
                formats.append((".pptx", deck))
            for ext, render in formats:
                ctx.check()
                blob = render(comparison, lang=lang)
                if len(blob) > ctx.max_inline_file_bytes:
                    raise ValueError("size")
                files.append({"name": "Bird-Comparaison" + ext, "mime": MIME[ext], "size": len(blob),
                              "data": base64.b64encode(blob).decode("ascii"), "preview": {}})
        except _Error as exc:
            memo = _sheet_memo(request, request.messages, str(exc))
            if memo and (options := _choices(sources, ctx)):
                question = _PICK_SHEETS[int(en)]
                return done(question, [], _sheet_memo(request, request.messages, question), options)
            return done(str(exc), [], memo)
        except ValueError:
            if files:
                message = ("The presentation export failed. The workbook is attached." if en
                           else "La présentation n’a pas pu être exportée. Le tableur est joint.")
                return done(text + "\n\n" + message, files)
            return done("Check both files. The workbook export failed." if en
                        else "Le tableur n’a pas pu être exporté. Vérifiez les deux fichiers.", [])
        return done(text, files)
    name, raw, _, sheet = source
    slides, workbook = _formats(instruction)
    book_only = not slides
    # Once a single table was explicitly requested, a validation error must
    # never silently trigger research or editing the workbook instead.
    try:
        data = analyze(name or "table.csv", raw, lang=lang, sheet=sheet)
        ctx.check()
        content = b"" if book_only else deck(data, lang=lang)
    except _SheetChoice as exc:
        question = _PICK_SINGLE[int(lang == "en")]
        memo = _sheet_memo(request, request.messages, question)
        if memo and all(name.strip() and len(name) <= 31 for name in exc.names):
            return done(question, [], memo, [{"period": 0, "names": exc.names, "purpose": "dashboard"}])
        return done(str(exc), [])
    except _Error as exc:
        # Only the importer's own translated diagnostics are safe to display.
        message = ("I couldn’t create the KPI presentation. " if lang == "en"
                   else "Je n’ai pas pu créer la présentation KPI. ")
        if book_only:
            message = "I couldn’t create the KPI workbook. " if lang == "en" else "Je n’ai pas pu créer le tableur KPI. "
        return done(message + str(exc), [])
    except ValueError:
        return done("I couldn’t export these indicators. Check the labels and numeric values." if lang == "en"
                    else "L’export a échoué. Vérifiez les libellés et les valeurs numériques du tableau.", [])
    if len(content) > ctx.max_inline_file_bytes:
        return done("The presentation is too large to attach. Try a shorter period." if lang == "en"
                    else "La présentation dépasse la taille autorisée. Essayez une période plus courte.", [])
    ctx.check()
    # Only the selected aggregates, never a copy of the source table, unrelated
    # column names or the names of other worksheets.
    fields = (
        "sheet",
        "group",
        "value",
        "cost",
        "target",
        "rows",
        "items",
        "total",
        "total_cost",
        "total_target",
        "warnings",
    )
    preview = {key: data[key] for key in fields}
    preview["value"] = value_label(data)
    for flag in ("combined", "trend"):
        if data.get(flag):
            preview[flag] = True
    file = {
        "name": "Bird-KPI.pptx",
        "mime": MIME[".pptx"],
        "size": len(content),
        "data": base64.b64encode(content).decode("ascii"),
        "preview": {"kind": "kpi", **preview},
    }
    text = _summary({**data, "value": preview["value"]}, name, lang == "en")
    files = [] if book_only else [file]
    if book_only:
        text = text.rsplit("\n\n", 1)[0]
    # Asking for a dashboard AND slides should yield the same pair from a
    # French CSV, a spreadsheet or an archive. Ignore words in pasted rows.
    if workbook:
        from .sales_export import dashboard

        ctx.check()
        try:
            book = dashboard({**data, "value": preview["value"]}, lang=lang)
            if len(book) > ctx.max_inline_file_bytes:
                raise ValueError("size")
        except Exception:
            if book_only:
                return done(text + ("\n\nWorkbook export failed." if lang == "en"
                                    else "\n\nLe tableur n’a pas pu être exporté."), [])
            text += ("\n\nThe workbook export failed. The presentation is available." if lang == "en"
                     else "\n\nLe tableur n’a pas pu être exporté. La présentation est disponible.")
        else:
            files.append({"name": "Bird-KPI.xlsx", "mime": MIME[".xlsx"], "size": len(book),
                          "data": base64.b64encode(book).decode("ascii"), "preview": {}})
            text += ("\n\n" if book_only else " ") + ("The workbook includes the figures and an editable chart." if lang == "en"
                     else "Le tableur contient les chiffres et un graphique modifiable.")
    return done(text, files)
