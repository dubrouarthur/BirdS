"""The two hooks a backend calls around a model run when the user sent a table.

``prepare`` (before the run): reads the attached CSV / XLSX (or a table pasted in the message), profiles it, runs the
suggested analyses and, when the question asks for a computation, runs it. It returns the note added to the user's
message (the computed result, which the model only has to explain) and what ``finish`` needs.

``finish`` (after the run): adds the chart of the result and the data card, and checks every number of the answer
against the result; an answer with a number found nowhere is replaced by the harness's own exact sentence.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from pathlib import Path

from birds.harness.analysis import planner
from birds.harness.analysis.ask import clarify, refers_to_table
from birds.harness.analysis.card import build_card, explain, profile_text, result_text
from birds.harness.analysis.cells import plain
from birds.harness.analysis.charts import chart_from_result
from birds.harness.analysis.profile import Frame, frame_of, profile_table
from birds.harness.analysis.query import QueryError, _ordinal, result_numbers, run_query
from birds.harness.analysis.suggest import relevant, slim_result, suggestions
from birds.harness.analysis.table import TableError, is_tabular, looks_like_table, read_table, read_text_table
from birds.harness.analysis.verify import check_numbers
from birds.harness.data_notes import MARKERS, strip_note
from birds.harness.guard import ToolError
from birds.harness.textcodec import read_text

log = logging.getLogger(__name__)

NOTE = {
    "fr": "\n\n[Bird a analysé « {name} » ({rows} lignes × {cols} colonnes) et calculé, à partir du fichier :\n"
    "{title}\n{table}\nMéthode (affichée sous le résultat) : {method}\nÉcris 2 à 4 phrases qui commentent ce "
    "résultat, en reprenant ces chiffres uniquement "
    "(arrondis si tu veux) ; n'en calcule et n'en invente aucun autre, ne refais pas le tableau : il est affiché, "
    "avec son graphique.]",
    "en": "\n\n[Bird analysed '{name}' ({rows} rows × {cols} columns) and computed, from the file:\n{title}\n{table}\n"
    "Method (shown under the result): {method}\n"
    "Write 2 to 4 sentences commenting on this result, quoting these figures only (rounded if you like); do not "
    "compute or invent any other, do not redo the table: it is shown, with its chart.]",
}
ASK_NOTE = {
    "fr": "\n\n[Bird a lu « {name} » mais ne calcule rien pour l'instant : la demande ne dit pas sur quelle colonne. "
    "Bird pose cette question à la personne, avec les choix possibles :\n{question}\nReprends cette question telle "
    "quelle, sans chiffre et sans choisir à sa place.]",
    "en": "\n\n[Bird read '{name}' but computes nothing yet: the request does not say which column. Bird asks the "
    "person this question, with the possible choices:\n{question}\nRepeat this question as it is, with no figure "
    "and without choosing for them.]",
}
PROFILE_NOTE = {
    "fr": "\n\n[Bird a lu « {name} » et affiche sa fiche (colonnes, types, valeurs) avec des analyses en un clic. "
    "Profil calculé :\n{profile}\nSi tu cites des chiffres, ce sont uniquement ceux-ci.]",
    "en": "\n\n[Bird read '{name}' and shows its data card (columns, types, values) with one-click analyses. "
    "Computed profile:\n{profile}\nIf you quote figures, quote these only.]",
}
CHECKED = {
    "fr": "\n\n_Chiffres recalculés par Bird à partir de « {name} »._",
    "en": "\n\n_Figures recomputed by Bird from '{name}'._",
}


# a run that ended without a usable answer (birds/harness/giveup.py writes its line): the data hook answers instead
GAVE_UP = frozenset({"timeout", "max_steps", "invalid_tool_calls", "loop", "empty_output", "malformed_output",
                     "repetition"})  # fmt: skip

UNCOMPUTED = {
    "fr": "J'ai lu « {name} » ({rows} lignes × {cols} colonnes) : la fiche ci-dessous montre chaque colonne, le "
    "tableau complet et des analyses en un clic. Dites-moi le calcul voulu (par exemple « CA par région » ou « top 5 "
    "des clients ») et Bird le fera sur le fichier.",
    "en": "I read '{name}' ({rows} rows × {cols} columns): the card below shows every column, the full table and "
    "one-click analyses. Tell me the computation you want (for example \"revenue by region\" or \"top 5 "
    "customers\") and Bird will run it on the file.",
}


def _without_unverified(answer: str, allowed: list[float], request: str) -> tuple[str, int]:
    """(the answer without its sentences or list lines that carry an unverified number, how many were dropped)."""
    parts = re.split(r"(?<=[.!?])[ \t]+|\n", answer)
    kept = [p for p in parts if not check_numbers(p, allowed, request)]
    return " ".join(p.strip() for p in kept if p.strip()), len(parts) - len(kept)


def _quotes_file(text: str, allowed: list[float]) -> bool:
    """Whether ``text`` quotes at least one figure of the file (a small count or a year alone does not count)."""
    from birds.harness.analysis.verify import numbers_in

    figures = [raw for v, raw in numbers_in(text)
               if not (float(v).is_integer() and (0 <= v <= 12 or 1900 <= v <= 2100))]  # fmt: skip
    # each figure as written (« 124 158 € » is 124 157,54 rounded), never re-printed with a tighter precision
    return any(not check_numbers(raw, allowed) for raw in figures)


@dataclass
class Prep:
    name: str
    frame: Frame
    profile: dict
    card: dict
    note: str
    result: dict | None = None
    chart: dict | None = None
    allowed: list[float] = field(default_factory=list)
    lang: str = "fr"
    plan: dict | None = None  # the analysis spec computed this turn (planner.py), written in the memo
    planned: dict = field(default_factory=dict)  # how it was chosen: source (model, hybrid, rules, fallback), meta
    about: bool = True  # the turn is about the table (a computed result, or a question naming it): numbers checked
    ask: dict | None = None  # what Bird asks instead of guessing a column (ask.clarify): the answer is this question


def _load(workspace: Path, names: list[str], words: str) -> tuple[str, object, str] | None:
    """(display name, table, origin) of the first table among the attachments, or in the user's own words."""
    for n in names:
        p = workspace / n
        if not p.is_file():
            continue
        try:
            if is_tabular(p.name):
                return p.name, read_table(p), "attachment"
            if p.suffix.lower() in (".txt", ".md") and p.stat().st_size < 3_000_000:
                text = read_text(p)  # UTF-8, UTF-16, Windows-1252… (birds/harness/textcodec)
                if looks_like_table(text):
                    return p.name, read_text_table(text, p.name), "attachment"
        except TableError:
            continue
        except Exception:  # noqa: BLE001 - a damaged file: the model reads it as before
            log.debug("table read failed", exc_info=True)
            continue
    if looks_like_table(words):
        try:
            return "tableau collé", read_text_table(words, "tableau.md"), "pasted"
        except TableError:
            return None
    return None


_NOTED = re.compile(r"\[(?:Fichier joint|Attached file) : ([^\]\n]{1,200})\]")


def brought(attachments: list[dict], history: list[dict] | None) -> list[str] | None:
    """The names of the attachments THIS message brings (the client re-sends every attachment of the conversation
    each turn). The app marks them (``fresh``); for another client, a file already noted in an earlier user message
    (« [Fichier joint : ventes.csv] ») was brought before. None: no attachment."""
    if not attachments:
        return None
    if any("fresh" in a for a in attachments):
        return [Path(str(a["name"])).name for a in attachments if a.get("fresh")]
    seen = {Path(n.strip()).name for m in history or [] if m.get("role") == "user"
            for n in _NOTED.findall(str(m.get("content") or ""))}  # fmt: skip
    return [Path(str(a["name"])).name for a in attachments if Path(str(a["name"])).name not in seen]


def prepare(workspace: Path, names: list[str], words: str, lang: str = "fr", *, llm=None, tok=None, history=None,
            mode: str = "rules", structured: str = "", budget: float = planner.BUDGET_S,
            cache_salt: str | None = None, fresh: list[str] | None = None,
            patches: dict | None = None, selection: dict | None = None) -> Prep | None:  # fmt: skip
    """``llm`` / ``tok`` given and ``mode`` model or hybrid: Bird chooses the analysis (``planner.decide``, one short
    structured call); otherwise, or when that call fails, the fixed rules do. ``history``: the conversation before
    this message (a follow-up edits the previous turn's analysis). ``fresh``: the attachments this message brings
    (``brought``), None for all of them; a table brought by an earlier message is only used when the planner asks
    for an analysis of it (« Quelle est la population de Canberra ? » next is answered by the model alone)."""
    if not names and not looks_like_table(words):
        return None  # a text-only turn needs neither Excel nor accounting
    lang = "en" if lang == "en" else "fr"
    from birds.harness.analysis import ledger_hooks
    from birds.harness.workbook import hooks as workbook_hooks

    # a FEC (« Mes comptes en 2 minutes »): its own module, never profiled as a plain table
    fec = ledger_hooks.prepare(workspace, names, words, lang, llm=llm, tok=tok, history=history, mode=mode,
                               structured=structured, budget=min(budget, ledger_hooks.P.BUDGET_S),
                               cache_salt=cache_salt, fresh=fresh)  # fmt: skip
    if fec:
        return fec
    if fec is False:  # a FEC is attached but the turn is about something else: the other attachments, never the FEC
        fecs = {p.name for p in ledger_hooks.find_fecs(workspace, names)}
        names = [n for n in names if Path(n).name not in fecs]
    try:
        staged = workbook_hooks.stage_xlsx(workspace, names, patches, selection, lang)
        if isinstance(staged, workbook_hooks.WbPrep):
            return staged
        loaded = _load(workspace, names, words)
        if loaded is None:
            # a workbook the table reader cannot shape (no header row…) is still the workbook module's
            wb = workbook_hooks.prepare(workspace, names, words, lang, llm=llm, tok=tok, history=history, mode=mode,
                                        structured=structured, budget=budget, cache_salt=cache_salt, fresh=fresh,
                                        patches=patches, selection=selection, staged=staged)  # fmt: skip
            return wb if isinstance(wb, workbook_hooks.WbPrep) else None
        name, table, origin = loaded
        new = origin == "pasted" or fresh is None or name in {Path(n).name for n in fresh}
        if origin == "pasted" and lang == "en":
            name = "pasted table"
        f = frame_of(table)
        prof = profile_table(f)
        sugg = suggestions(f, lang, source_label=name)
        question = words if origin == "attachment" else _question_part(words)
        planned = None
        if origin == "attachment" and workbook_hooks.handles(name):
            # the user's workbook (birds/harness/workbook): ONE planner call decides the turn — an edit, an audit,
            # a formula explained or a query across sheets is the workbook module's; a plain computation comes
            # back here (``handoff``) with the analysis spec the same call chose
            wb = workbook_hooks.prepare(workspace, names, words, lang, llm=llm, tok=tok, history=history, mode=mode,
                                        structured=structured, budget=budget, cache_salt=cache_salt, fresh=fresh,
                                        patches=patches, frame=f, selection=selection, staged=staged)  # fmt: skip
            if isinstance(wb, workbook_hooks.WbPrep):
                return wb
            planned = _from_handoff(wb, f, question or "", history, lang)
        if planned is None:
            planned = planner.decide(llm if mode != "rules" else None, tok, f, question or "", history=history,
                                     lang=lang, mode=mode, structured=structured, budget=budget,
                                     cache_salt=cache_salt)  # fmt: skip
        plan = planned.plan
        result = chart = None
        # a computation is asked, but on a column the question does not settle (no such column, two that fit):
        # Bird asks, with the choices one click away, rather than compute on a guess
        ask = clarify(f, question or "", lang, name, plan["query"]) if plan else None
        if ask:
            plan = None
        if plan:
            # ---- agent vs Qwen Code (live 11/12/2026, J8 after 1): « line » and « sort asc » chosen together drew a
            # line through months ranked by value (février, janvier, août…). A line joins its points in their order:
            # over a sequence (months, quarters) that order is the sequence's, the ranking stays in the card's words
            q = plan["query"]
            if plan.get("chart") in ("line", "area") and q.get("op") == "aggregate" and q.get("sort") in ("asc", "desc") \
                    and not q.get("top") and _ordinal(f, q.get("by")):  # fmt: skip
                plan = {**plan, "query": {**q, "sort": "natural"}}
            # ---- end agent vs Qwen Code
            try:
                result = run_query(f, plan["query"], lang)
                used = [c.name for c in f.columns if c.derived and c.name in str(plan["query"])]
                if used and isinstance(result, dict):
                    said = (" « {0} » est calculé par Bird, ligne par ligne : ce n'est pas une colonne du fichier."
                            if lang != "en" else
                            " \"{0}\" is computed by Bird, row by row: it is not a column of the file.")
                    result["method"] = (result.get("method") or "").rstrip() + said.format(used[0])
                chart = chart_from_result(result, lang, "analysis", name, type_=_chart_type(plan, result))
                if chart is not None:
                    chart["id"] = "a1"
            except (QueryError, ToolError):
                result = chart = plan = None
        if result is not None:
            result["breakdowns"] = breakdowns(f, result, lang)
        if result is None and not new and not ask:
            return None  # a table of an earlier message, and no analysis asked of it: not this turn's topic
        previous = planner.previous_spec(history)
        version = int(previous.get("version") or 1) + 1 if plan and _edits(plan, previous) else 1
        answer = {"label": result["title"], "query": result["query"], "result": slim_result(result), "chart": chart,
                  "next": next_steps(f, result, lang), "version": version} if result else None  # fmt: skip
        # 2-3 other angles beside the asked one, never the same chart again (audit 03/12/2026, #37)
        sugg = relevant(sugg, result["query"] if result else None)
        card = build_card(f, prof, sugg, name=name, origin=origin, lang=lang, answer=answer)
        if answer and version > 1:
            card["compact"] = True  # a follow-up that edits the chart: the chart first, the profile folded
        if ask:
            card["ask"] = {k: ask[k] for k in ("kind", "question", "options")}
            return Prep(name, f, prof, card, ASK_NOTE[lang].format(name=name, question=ask["text"]), None, None,
                        _profile_numbers(prof), lang, None, {"source": planned.source, **planned.meta,
                                                             "asked": ask["kind"]}, True, ask)  # fmt: skip
        if result:
            note = NOTE[lang].format(name=name, rows=f.n, cols=sum(not c.derived for c in f.columns),
                                     title=result["title"],
                                     table=result_text(result, lang), method=result.get("method") or "")  # fmt: skip
            if chart is None:  # agent vs Qwen Code: the note says « avec son graphique » only when one is drawn
                note = note.replace(", avec son graphique.]", ".]").replace(", with its chart.]", ".]")
            from birds.harness.analysis.verify import numbers_in

            # the figures of the method line (« 1,5 × écart interquartile », the rows counted) may be repeated
            allowed = result_numbers(result) + [float(v) for v, _ in numbers_in(result.get("method") or "")]
        else:
            note = PROFILE_NOTE[lang].format(name=name, profile=profile_text(prof, lang))
            allowed = _profile_numbers(prof)
        if plan is not None:
            plan = {**plan, "version": version}
        about = result is not None or refers_to_table(f, question or "", compute=False)
        return Prep(name, f, prof, card, note, result, chart, allowed, lang, plan,
                    {"source": planned.source, **planned.meta}, about)  # fmt: skip
    except Exception:  # noqa: BLE001 - the analysis must never lose the turn
        log.warning("data analysis failed", exc_info=True)
        return None


def breakdowns(f: Frame, result: dict, lang: str = "fr") -> list[dict]:
    """A single total of hours (« Temps Total : 177 h 05 ») with what a pilot reads next, computed on the file: by
    aircraft (the main dimension), by year (or month), and by kind (night, IFR, PIC…). Nothing for other results."""
    from birds.harness.analysis.ask import main_dimension, main_measure

    q = result.get("query") or {}
    m = main_measure(f)
    if result.get("kind") != "scalar" or result.get("unit") != "h" or q.get("agg") != "sum" or m is None or \
            q.get("measure") != m.name or any(q.get(k) for k in ("where", "filters", "filter", "by", "time")):  # fmt: skip
        return []
    en = lang == "en"
    wanted: list[tuple[str, dict]] = []
    dims = [c for c in f.columns if c.type in ("category", "bool") and not c.clock
            and 2 <= len({v for v in c.values if v is not None}) <= 40]  # fmt: skip
    d = next((c for c in dims if re.search(r"\b(?:type|appareil|avion|aircraft|model|modele|machine|projet|project|"
                                          r"client|activite|activity)\b", plain(c.name))), None) or main_dimension(f)
    if d is not None and not d.clock:
        wanted.append(((f"By {d.name.lower()}" if en else f"Par {d.name.lower()}"),
                       {"op": "aggregate", "measure": m.name, "agg": "sum", "by": d.name, "sort": "desc"}))  # fmt: skip
    t = next((c for c in f.columns if c.type == "date"), None)
    if t is not None:
        years = {v.year for v in t.values if v is not None}
        g = "year" if len(years) >= 2 else "month"
        label = ("By year" if en else "Par année") if g == "year" else ("By month" if en else "Par mois")
        wanted.append((label, {"op": "aggregate", "measure": m.name, "agg": "sum", "time": t.name, "period": g}))
    parts = [c.name for c in f.columns if c.type == "number" and c.unit == "h" and c is not m and not c.cumulative
             and any(v for v in c.values if v)]  # fmt: skip
    if len(parts) >= 2:
        wanted.append((("By kind" if en else "Par catégorie"),
                       {"op": "aggregate", "agg": "sum", "measures": parts[:12], "sort": "desc"}))  # fmt: skip
    out = []
    for label, query in wanted[:3]:
        try:
            r = run_query(f, query, lang)
        except QueryError:
            continue
        if len(r.get("rows") or []) >= 2 or query.get("measures"):
            out.append({"label": label, "title": r["title"], "kind": r["kind"], "unit": r.get("unit") or "",
                        "rows": (r.get("rows") or [])[:12], "query": r["query"]})  # fmt: skip
    return out


def _from_handoff(handoff, f: Frame, question: str, history, lang: str):
    """The analysis plan the workbook planner's call chose (the same call: never a second one), or None when that
    call did not decide (no model: the rules below; a failed call: the rules, as « fallback »)."""
    if handoff is None:
        return None
    if handoff.obj is None:
        if handoff.source == "fallback":
            got = planner.decide(None, None, f, question, history=history, lang=lang, mode="rules")
            return planner.Planned(got.plan, "fallback", {**handoff.meta, **got.meta})
        return None
    plan, why = planner.check(f, handoff.obj)
    if why:
        got = planner.decide(None, None, f, question, history=history, lang=lang, mode="rules")
        return planner.Planned(got.plan, "fallback", {**handoff.meta, "fallback": why, "invalid": True})
    base = planner.rule_plan(f, question, planner.previous_spec(history))
    plan = planner.keep_written(f, plan, base)
    kept = plan.pop("kept", None) if plan else None
    if plan is not None and not plan.get("chart") and base and base.get("query") == plan["query"]:
        plan["chart"] = base.get("chart")
    meta = {**handoff.meta, **({"kept": kept} if kept else {}), "model": {"analysis": plan["query"] if plan else None,
                                      "chart": plan.get("chart") if plan else None}}  # fmt: skip
    return planner.Planned(plan, "model", meta)


def _edits(plan: dict, previous: dict | None) -> bool:
    """Whether ``plan`` is a new version of the previous turn's analysis (its version number goes up): an edit by
    rule (« en courbe », « par trimestre »), or the model's spec on the same measure with the same operation. Any
    other analysis that follows one starts again at version 1."""
    if not previous:
        return False
    if plan.get("why") == "revised":
        return True
    if plan.get("why") != "model":
        return False
    a, b = plan.get("query") or {}, previous.get("analysis") or {}
    subject = lambda q: q.get("measure") or frozenset((q.get("x"), q.get("y")))  # noqa: E731
    return a.get("op") == b.get("op") and subject(a) == subject(b)


def _chart_type(plan: dict, result: dict) -> str | None:
    """The chart the planner chose, when it suits the result (a donut of a time series is not drawn)."""
    want = plan.get("chart")
    kind = result.get("kind")
    if not want:
        return None
    if kind in ("scatter", "scalar", "grouped", "outliers", "versus"):
        return None
    if kind == "describe":
        return want if want in ("box", "histogram") else None
    if want == "donut" and (kind == "time" or len(result.get("columns") or []) > 2 and kind != "share"):
        return None
    if want == "scatter":
        return None
    return want


_NEXT = {
    "fr": {"donut": "En camembert", "line": "En courbe", "bar": "En barres", "top5": "Seulement le top 5",
           "quarter": "Par trimestre", "month": "Par mois", "year": "Par année", "window": "Avec une moyenne mobile sur 3 mois",
           "change": "Évolution en % d'une période à l'autre", "by": "Par {name}", "heatmap": "En carte de chaleur",
           "m_month": "{m} par mois", "m_by": "{m} par {name}", "dist": "Distribution de {m}"},
    "en": {"donut": "As a donut", "line": "As a line", "bar": "As bars", "top5": "Only the top 5",
           "quarter": "By quarter", "month": "By month", "year": "By year", "window": "With a 3-month moving average",
           "change": "Percent change from one period to the next", "by": "By {name}", "heatmap": "As a heat map",
           "m_month": "{m} by month", "m_by": "{m} by {name}", "dist": "Distribution of {m}"},
}  # fmt: skip


def next_steps(f: Frame, result: dict, lang: str = "fr") -> list[dict]:
    """2 or 3 concrete edits of the chart just shown (« Modifier le graphique »): each one is sent as the user's next
    message, and the planner edits the analysis (continuity rule: the updated chart is shown again)."""
    w = _NEXT["en" if lang == "en" else "fr"]
    q = result.get("query") or {}
    kind = result.get("kind")
    rows = result.get("rows") or []
    dates = [c for c in f.columns if c.type == "date"]
    from birds.harness.analysis.suggest import _PREFERRED

    cats = [c for c in f.columns if c.type in ("category", "bool") and c.name not in (q.get("by"), q.get("pivot"))
            and not c.clock and 2 <= len({v for v in c.values if v is not None}) <= 12]  # fmt: skip
    # the dimension a reader breaks down first (« Type appareil », « Région »), as the one-click analyses do
    cats.sort(key=lambda c: (not _PREFERRED.search(plain(c.name)), len({v for v in c.values if v is not None})))
    out: list[str] = []
    if kind == "time" and not q.get("pivot"):
        out.append(w["quarter"] if q.get("period") != "quarter" else w["month"])
        if not q.get("window"):
            out.append(w["window"])
        if not q.get("change"):
            out.append(w["change"])
    elif kind in ("ranking", "category", "share") and q.get("by"):
        if kind != "share" and len(rows) <= 8 and q.get("agg") in ("sum", "count"):
            out.append(w["donut"])
        elif kind == "share":
            out.append(w["bar"])
        if len(rows) > 5 and not q.get("top"):
            out.append(w["top5"])
        if dates:
            out.append(w["month"])
        if cats and len(out) < 3:
            out.append(w["by"].format(name=cats[0].name))
    elif kind == "compare":
        if cats and not q.get("by"):
            out.append(w["by"].format(name=cats[0].name))
        out.append(w["line"])
    elif q.get("pivot"):
        out.append(w["heatmap"])
        if dates and not q.get("period"):
            out.append(w["month"])
    elif kind == "describe" and cats:
        out.append(w["by"].format(name=cats[0].name))
    elif kind == "scalar":  # « Total CA (€) »: broken down by a category, over time
        out += [w["by"].format(name=c.name) for c in cats[:1]]
        if dates:
            out.append(w["month"])
        out += [w["by"].format(name=c.name) for c in cats[1:2]]
    elif kind == "scatter" and q.get("op") == "corr":  # each measure of the pair, on its own
        y = q.get("y") or ""
        if dates:
            out.append(w["m_month"].format(m=y))
        if cats:
            out.append(w["m_by"].format(m=y, name=cats[0].name))
        out.append(w["dist"].format(m=q.get("x") or ""))
    return [{"label": x, "ask": x} for x in out[:3]]


def memo_line(prep: Prep | None) -> str:
    """The analysis spec of this turn, for the memo (a follow-up edits it), or ''."""
    if prep is not None and getattr(prep, "ledger", False):
        from birds.harness.analysis import ledger_hooks

        return ledger_hooks.memo_line(prep)
    if prep is None or not prep.plan or getattr(prep, "workbook", False):
        return ""
    line = planner.memo_line(prep.name, prep.plan, prep.lang)
    spec = {"analysis": prep.plan["query"], "chart": prep.plan.get("chart") or "auto", "version": prep.plan["version"]}
    return line.rsplit(" — ", 1)[0] + " — " + planner._dump(spec) + "]" if line else ""


def _question_part(words: str) -> str:
    """The user's words around a pasted table (the lines that are not table rows)."""
    lines = [ln for ln in words.splitlines() if ln.strip()]
    return " ".join(ln for ln in lines if not ln.strip().startswith("|") and ln.count("\t") < 1 and ln.count(";") < 2)


def _profile_numbers(prof: dict) -> list[float]:
    out = [float(prof["rows"]), float(prof["cols"]), float(prof.get("missing") or 0)]
    for c in prof["columns"]:
        out += [float(c.get("count") or 0), float(c.get("missing") or 0), float(c.get("distinct") or 0)]
        for v in (c.get("stats") or {}).values():
            if isinstance(v, int | float):
                out.append(float(v))
        for _, k in c.get("top") or []:
            out.append(float(k))
    return out


# an answer that gives up or refuses: replaced whole by the computed result, never kept beside it
_NO_ANSWER = re.compile(r"base nette|clean slate|je ne (?:peux|parviens|suis pas en mesure)|i (?:can(?:no|')t|am "
                        r"unable)|impossible de|désolé|sorry", re.I)  # fmt: skip


def _settle(run) -> None:
    """The task checklist ticked again from the answer the harness just wrote (never « totaux manquent » beside a
    computed total)."""
    if getattr(run, "plan", None):
        from birds.harness import plan as taskplan

        run.plan = taskplan.settle(run.plan, run.answer)


def _program_numbers(run, name: str) -> list[float]:
    """The figures computed this turn on the file ``name`` by programs the model ran on Bird's computer (run_python,
    run_command) and that ended well; never a figure written in the program itself (verify.program_numbers)."""
    from birds.harness.analysis.verify import program_numbers

    steps = list(getattr(run, "steps", None) or [])
    tools = [m for m in getattr(run, "messages", None) or [] if isinstance(m, dict) and m.get("role") == "tool"]
    texts = [str(m.get("content") or "") for m in tools[-len(steps):]] if len(tools) >= len(steps) else \
        [str(s.result or "") for s in steps]
    out: list[float] = []
    for step, text in zip(steps, texts, strict=False):
        if step.tool in ("run_python", "run_command") and not step.error:
            args = getattr(step, "arguments", None) or {}
            out += program_numbers(str(args.get("code") or args.get("command") or ""), text, [name])
    return out


def finish(run, prep: Prep | None, request: str = "") -> None:
    """Chart, card and the number check, on the finished ``run`` (an agent Run)."""
    if prep is None:
        return
    if getattr(prep, "ledger", False):  # « Mes comptes »: the commentary reconciled with the engine's output
        from birds.harness.analysis import ledger_hooks

        ledger_hooks.finish(run, prep, request)
        return
    if getattr(prep, "workbook", False):  # the workbook module's turn: its own number check
        from birds.harness.workbook import hooks as workbook_hooks

        workbook_hooks.finish(run, prep, request)
        return
    lang = prep.lang
    if prep.ask:  # Bird's own question (which column?), word for word: never a figure, never a choice made for them
        run.answer = prep.ask["text"]
        run.report = {**(getattr(run, "report", None) or {}), "data_check": {"asked": prep.ask["kind"]}}
        if getattr(run, "stop_reason", "answer") in GAVE_UP:
            run.stop_reason = "answer"
        _settle(run)
        return
    said = str(getattr(run, "answer", "") or "")
    kept_loop = getattr(run, "stop_reason", "") == "repetition" and said.strip() and \
        not check_numbers(said, prep.allowed + [float(prep.frame.n)], request) and \
        (prep.result is None or _quotes_file(said, prep.allowed))  # fmt: skip
    if getattr(run, "stop_reason", "answer") in GAVE_UP and not getattr(run, "partial", 0) and not kept_loop and \
            (prep.result is not None or prep.about):  # fmt: skip
        # the model looped or ran out of steps, but the harness HAS the answer (the computed result, or the card it
        # read): never « Je repars sur une base nette » in place of a doable answer (owner's report, 04/12/2026)
        if prep.result is not None:
            run.answer = explain(prep.result, lang, prep.name) + CHECKED[lang].format(name=prep.name)
        else:
            run.answer = UNCOMPUTED[lang].format(name=prep.name, rows=prep.frame.n, cols=len(prep.frame.columns))
        run.report = {**(getattr(run, "report", None) or {}), "data_check": {"rescued": run.stop_reason}}
        run.stop_reason = "answer"
        _settle(run)
        return
    # the chart of the result is drawn in the data card (with « Modifier le graphique »), not a second time below
    answer = str(getattr(run, "answer", "") or "")
    if prep.result is None and not prep.about:
        # the table was just attached but the turn is about something else (« écris un mail pour la réunion de
        # lundi à 14 h 30 ») : its numbers are not the file's, nothing to check
        run.report = {**(getattr(run, "report", None) or {}), "data_check": {"skipped": "not about the table"}}
        return
    allowed = prep.allowed + [float(prep.frame.n)]
    bad = check_numbers(answer, allowed, request) if answer else []
    if prep.result is not None and answer.strip() and (bad or not _quotes_file(answer, allowed)):
        # The model computed something the planner had no column for (a ratio, a product of two columns) with a
        # program on Bird's computer, and answers with that program's figures: they are computed on the file too.
        # Production, 16/12/2026: the revenue per region it had computed was replaced by the total quantity.
        program = _program_numbers(run, prep.name)
        if program and _quotes_file(answer, program) and not check_numbers(answer, allowed + program, request):
            # the harness's own verified result stays on the card beside it: never dropped for a program's output
            run.report = {**(getattr(run, "report", None) or {}), "data_check": {"program": True}}
            return
    if prep.result is not None and (bad or not answer.strip()):
        log.info("answer numbers not in the computed result: %s", bad[:5])
        run.answer = explain(prep.result, lang, prep.name) + CHECKED[lang].format(name=prep.name)
        run.report = {**(getattr(run, "report", None) or {}), "data_check": {"replaced": True, "unverified": bad[:10]}}
        _settle(run)
    elif prep.result is not None and not _quotes_file(answer, allowed):
        # the result was computed but the answer gives none of it (« je repars sur une base nette », a refusal, a
        # vague paragraph): the computed answer comes first, the model's words after it when they say something
        fact = explain(prep.result, lang, prep.name) + CHECKED[lang].format(name=prep.name)
        short = len(answer.split()) < 25 or _NO_ANSWER.search(answer)
        run.answer = fact if short else f"{fact}\n\n{answer.strip()}"
        run.report = {**(getattr(run, "report", None) or {}), "data_check": {"completed": True}}
        _settle(run)
    elif bad:
        # no computed result (the card only): the sentences carrying a number found nowhere are taken out; when
        # little is left, the harness says what it read and asks for the computation (never an invented figure)
        kept, dropped = _without_unverified(answer, allowed, request)
        if dropped and len(kept.split()) >= 12 and len(kept) >= 0.4 * len(answer):
            # « recomputed by Bird » only over figures that do come from the file
            run.answer = kept + (CHECKED[lang].format(name=prep.name) if _quotes_file(kept, allowed) else "")
        else:
            run.answer = UNCOMPUTED[lang].format(name=prep.name, rows=prep.frame.n, cols=len(prep.frame.columns))
        run.report = {**(getattr(run, "report", None) or {}),
                      "data_check": {"unverified": bad[:10], "stripped": dropped}}  # fmt: skip
        _settle(run)
    else:
        run.report = {**(getattr(run, "report", None) or {}), "data_check": {"ok": True}}


__all__ = ["MARKERS", "Prep", "brought", "finish", "memo_line", "next_steps", "prepare", "strip_note"]
