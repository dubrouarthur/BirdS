"""Serve simple one-table KPI requests and explicit two-CSV comparisons without inference."""

from __future__ import annotations

import base64
import binascii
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


def _csv_pair(request: ChatRequest):
    # Operate on newly uploaded CSVs only, in the order shown in the composer.
    # A named metric, requested filter, named period or additional task belongs to the agent.
    if len(request.attachments) < 2 or not _eligible(request):
        return None
    from birds.harness.analysis.cells import plain

    prompt = request.messages[-1]["content"].strip()
    if "\n" in prompt or len(prompt) > 220:
        return None
    words = plain(re.sub(r"[-’'.,!?\s:]+", " ", prompt))
    match = re.fullmatch(
        r"(?:please |peux tu |pouvez vous |can you )?compare(?:r|z)? "
        r"(?:(?:les|mes|the|my) )?kpis? "
        r"(?:(?:de|des|entre|from|of|between|for|in) )?"
        r"(?:(?:ces|les|mes|the|these|my) )?(?:(?:deux|two|2) )?"
        r"(?:fichiers(?: csv)?|csv(?: files?)?|files|periodes|periods)"
        r"(?: (?:joints|attached))?"
        r"(?P<slides> (?:et|and) (?:(?:prepare|cree|genere|make|create|generate) )?"
        r"(?:(?:les|une|des|a|the) )?(?:diapositives|diapos|presentation|slides|deck|pptx))?",
        words,
    )
    if not match:
        return None
    fresh = [a for a in request.attachments if a.get("fresh")]
    if len(fresh) != 2 or any(a.get("selection") or a.get("patches") or not a["name"].lower().endswith(".csv")
                              for a in fresh):
        return None
    return fresh, bool(match["slides"])


def _source(request: ChatRequest) -> tuple[str, bytes] | None:
    if not _eligible(request):
        return None
    prompt = request.messages[-1]["content"].strip()
    instruction, _, pasted = prompt.partition("\n")
    if not instruction or len(instruction) > 220 or not _INTENT.search(instruction):
        return None
    from birds.harness.analysis.cells import plain

    words = plain(re.sub(r"[-’'.,!?\s:]+", " ", instruction))
    if not set(_TABLE_INPUT.sub("", words).split()) <= _WORDS:
        return None
    if "?" in instruction and words in {"kpi", "kpis", "tableau de bord", "dashboard"}:
        return None
    fresh = [a for a in request.attachments if a.get("fresh")]
    if pasted.strip():
        # The header is the first line after the request. Never merge two sources.
        pasted = pasted.strip()
        if fresh or "\n" not in pasted or not re.search("[,;\t]", pasted.split("\n", 1)[0]):
            return None
        return "", pasted.encode("utf-8")
    if not fresh and (request.canvas or request.made):
        return None
    candidates = fresh or request.attachments
    if len(candidates) != 1:
        return None
    source = candidates[0]
    name = source["name"]
    if source.get("selection") or source.get("patches") or not name.lower().endswith((".csv", ".tsv", ".xlsx", ".zip")):
        return None
    try:
        return name, _raw(source)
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
    pair = _csv_pair(request)
    source = _source(request) if pair is None else None
    if not source and not pair:
        return False
    from birds.harness.lang import guess

    from .kpi_data import _Error, analyze
    from .kpi_deck import deck, value_label

    start = time.monotonic()
    ctx.check()
    # The table may be in a different language from the actual request.
    lang = guess(request.messages[-1]["content"].strip().partition("\n")[0]) or conv_lang(request)
    def done(text, files):
        ctx.check()
        # Set before the final event can reach the stream reader on another thread.
        ctx.local_kpi_only = True
        ctx.emit({"type": "answer", "content": text, "stop_reason": "answer", "files": files,
                  "sources": [], "widgets": [], "charts": []})
        ctx.emit(usage_event(model="Bird", thinking=False, seconds=time.monotonic() - start))
        ctx.emit(final_event())
        return True

    instruction = request.messages[-1]["content"].strip().splitlines()[0]
    if pair:
        from . import kpi_compare

        sources, include_slides = pair
        en = lang == "en"
        files = []
        try:
            comparison = kpi_compare.compare([(a["name"], _raw(a)) for a in sources], lang=lang)
            text = _summary(comparison, "", en)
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
            return done(str(exc), [])
        except ValueError:
            if files:
                message = ("The presentation export failed. The workbook is attached." if en
                           else "La présentation n’a pas pu être exportée. Le tableur est joint.")
                return done(text + "\n\n" + message, files)
            return done("Check the two CSV files. The workbook export failed." if en
                        else "Le tableur n’a pas pu être exporté. Vérifiez les deux CSV.", [])
        return done(text, files)
    name, raw = source
    slides, workbook = _formats(instruction)
    book_only = not slides
    # Once a single table was explicitly requested, a validation error must
    # never silently trigger research or editing the workbook instead.
    try:
        data = analyze(name or "table.csv", raw, lang=lang)
        ctx.check()
        content = b"" if book_only else deck(data, lang=lang)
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
