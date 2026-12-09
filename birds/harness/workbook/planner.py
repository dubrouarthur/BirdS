"""Bird decides what the turn asks of the attached workbook: ONE structured call, constrained by a JSON schema built
from the workbook itself (its sheets, regions, headers and audit findings are enums), answered as one JSON line:

    {"intent": "edit", "patch": {"title": "…", "ops": [{"op": "fix", "finding": "F2"}]}, "query": null,
     "explain": null, "chart": "auto"}

intent: ``query`` (a computation on its tables; ``query`` null hands it to the data analysis planner), ``edit`` (a
patch: ops.py), ``audit`` (the findings, nothing changed), ``explain`` (the formulas of a range, read by the
harness), ``formula_help`` (write a formula: the model answers, the harness checks), ``none`` (the turn is not
about the workbook). The harness validates the answer (``check``), repairs it once, then falls back to the rules.

The rules (``rule_plan``) are hints in the prompt and the fallback when the endpoint is paused, slow or answers
something unusable; they also guard the known false friends: without a workbook in the turn, nothing here runs.
"""

from __future__ import annotations

import json
import logging
import re
import time
from dataclasses import dataclass, field

from birds.harness.analysis.cells import plain
from birds.harness.workbook.ops import OPS
from birds.harness.workbook.query import CHARTS, CMPS, FNS, STEP_OPS

log = logging.getLogger("bird.workbook")

INTENTS = ("query", "edit", "audit", "explain", "formula_help", "none")
MAX_TOKENS = 400
BUDGET_S = 4.0
MAX_QUESTION_CHARS = 500
STOP = ["<|im_end|>", "<|endoftext|>", "\n\n"]
PREFIX = '{"intent":'

_HEAD = {
    "fr": (
        "Tu es le planificateur du module Classeur de Bird. Un classeur Excel est joint ; Bird lit, calcule et modifie "
        "lui-même, tu choisis seulement QUOI faire. Réponds par UNE ligne JSON : "
        '{"intent":"query|edit|audit|explain|formula_help|none","query":{…}|null,"patch":{"title":…,"ops":[…]}|null,'
        '"explain":{"range":…}|null,"chart":"auto|bar|line|…|none"}.\n'
        "edit = un patch d'opérations (fix d'un point Fn, set_formula, number_format currency_eur|percent_1|date_fr…, "
        "style bold|italic|underline|wrap|clear true/false, color et fill #RRGGBB, align left|center|right ; col_width, freeze, to_table, cond_format, validation_list, dedupe, sort_range, add_column, clean, "
        "replace_lookup xlookup|index_match, write_query vers une nouvelle feuille, add_sheet, rename_sheet…). "
        "Plages en A1 avec la feuille (Ventes!F4:F15) ; formules en anglais avec des virgules. "
        "query = étapes filter, join, lookup, compute, group, pivot, sort, top, distinct, select (null pour un simple "
        "calcul sur une colonne : l'analyse de données s'en charge). audit = vérifier sans modifier. explain = "
        "expliquer les formules d'une plage. none si le message ne porte pas sur le classeur."
    ),
    "en": (
        "You are the planner of Bird's Workbook module. An Excel workbook is attached; Bird reads, computes and edits "
        "by itself, you only choose WHAT to do. Answer with ONE JSON line: "
        '{"intent":"query|edit|audit|explain|formula_help|none","query":{…}|null,"patch":{"title":…,"ops":[…]}|null,'
        '"explain":{"range":…}|null,"chart":"auto|bar|line|…|none"}.\n'
        "edit = a patch of ops (fix of a finding Fn, set_formula, number_format currency_eur|percent_1|date_fr…, "
        "style bold|italic|underline|wrap|clear true/false, color and fill #RRGGBB, align left|center|right; col_width, freeze, to_table, cond_format, validation_list, dedupe, sort_range, add_column, clean, "
        "replace_lookup xlookup|index_match, write_query to a new sheet, add_sheet, rename_sheet…). Ranges in A1 with "
        "the sheet (Ventes!F4:F15); formulas in English with commas. query = steps filter, join, lookup, compute, "
        "group, pivot, sort, top, distinct, select (null for a plain computation on one column: the data analysis "
        "does it). audit = check without changing. explain = explain the formulas of a range. none when the message "
        "is not about the workbook."
    ),
}

ANALYSIS_LINE = {
    "fr": "Pour un simple calcul sur le tableau principal (intent query, query null), ajoute \"analysis\" au format "
          "de l'analyse de données : {\"op\":\"aggregate\",\"measure\":…,\"agg\":\"sum\",\"by\":…} (ou null si aucun "
          "calcul) ; le graphique dans \"chart\". Aussi : per + top (les N premiers dans chaque groupe), rank, "
          "cumulative, share avec filters sans by (la part gardée), against (colonne d'une autre feuille, "
          "réalisé / budget), op compare + spans [\"2024-T1\",\"2025-T1\"], op outliers, op rows (les lignes).",
    "en": "For a plain computation on the main table (intent query, query null), add \"analysis\" in the data analysis "
          "format: {\"op\":\"aggregate\",\"measure\":…,\"agg\":\"sum\",\"by\":…} (or null for no computation); the "
          "chart in \"chart\". Also: per + top (the top N within each group), rank, cumulative, share with filters "
          "and no by (the part kept), against (a column of another sheet, actual / budget), op compare + spans "
          "[\"2024-T1\",\"2025-T1\"], op outliers, op rows (the rows themselves).",
}
EXAMPLE_MAP = (
    "Feuille « Ventes » : région Ventes!A3:H16 (en-tête ligne 3, 12 lignes, total ligne 16) : A Date (date) ; "
    "B Région (catégorie) ; C Produit (catégorie) ; D Qté (nombre) ; E Prix (nombre; €) ; F CA (nombre; formule "
    "=RC[-2]*RC[-1]) ; G Tarif (formule =VLOOKUP(RC[-4],Prix!R2C1:R4C2,2,FALSE)). Feuille « Prix » : tableau Excel "
    "TPrix Prix!A1:B4. Points à revoir : F1 INCONS Ventes!F9 ; F2 ERR Ventes!F10"
)
EXAMPLES: tuple[tuple[str, dict], ...] = (
    ("corrige les formules", {"intent": "edit", "patch": {"title": "Formules corrigées", "ops": [
        {"op": "fix", "finding": "F1"}, {"op": "fix", "finding": "F2"}]}, "query": None, "explain": None,
        "chart": "auto"}),
    ("mets la colonne CA en euros et fige l'en-tête", {"intent": "edit", "patch": {"title": "Format et volets",
        "ops": [{"op": "number_format", "range": "Ventes!F4:F15", "format": "currency_eur"},
                {"op": "freeze", "sheet": "Ventes", "cell": "A4"}]}, "query": None, "explain": None, "chart": "auto"}),
    ("fais un tableau croisé du CA par région et produit dans une nouvelle feuille", {"intent": "edit", "patch": {
        "title": "Synthèse CA", "ops": [{"op": "write_query", "to": "Synthèse!A1", "as": "values", "query": {
            "source": {"region": "Ventes!A3:H16"}, "steps": [{"op": "pivot", "rows": "Région", "cols": "Produit",
                                                              "value": "CA", "fn": "sum"}]}}]},
        "query": None, "explain": None, "chart": "auto"}),
    ("quel est le tarif moyen des produits vendus dans le Nord ?", {"intent": "query", "query": {
        "source": {"region": "Ventes!A3:H16"}, "steps": [{"op": "filter", "where": [{"col": "Région", "cmp": "eq",
                                                                                     "value": "Nord"}]},
                                                       {"op": "group", "by": [], "aggs": [{"col": "Tarif", "fn": "mean"}]}]},
        "patch": None, "explain": None, "chart": "none"}),
    ("CA par région", {"intent": "query", "query": None, "patch": None, "explain": None, "chart": "bar",
                       "analysis": {"op": "aggregate", "measure": "CA", "agg": "sum", "by": "Région", "sort": "desc"}}),
    ("explique la formule de G5", {"intent": "explain", "explain": {"range": "Ventes!G5"}, "query": None,
                                   "patch": None, "chart": "none"}),
    ("vérifie mon fichier", {"intent": "audit", "query": None, "patch": None, "explain": None, "chart": "none"}),
    ("écris un mail à Paul pour la réunion de lundi", {"intent": "none", "query": None, "patch": None,
                                                       "explain": None, "chart": "none", "analysis": None}),
)  # fmt: skip


@dataclass
class Planned:
    plan: dict | None  # {"intent", "query", "patch", "explain", "chart"}
    source: str = "rules"
    meta: dict = field(default_factory=dict)


def _dump(obj) -> str:
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"))


def messages(map_text: str, question: str, *, hints: dict | None = None, lang: str = "fr", columns: str = "",
             previous: dict | None = None, selection: str = "") -> list[dict]:  # fmt: skip
    lg = "en" if lang == "en" else "fr"
    sep = ": " if lg == "en" else " : "
    shots = [("Workbook" if lg == "en" else "Classeur") + sep + EXAMPLE_MAP]
    shots += [f"« {q} » → {_dump(a)}" for q, a in EXAMPLES]
    system = _HEAD[lg] + "\n" + ANALYSIS_LINE[lg] + "\n" + ("Examples:" if lg == "en" else "Exemples :") + "\n" + \
        "\n".join(shots)  # fmt: skip
    turn = [("Workbook" if lg == "en" else "Classeur") + sep + map_text]
    if columns:
        turn.append(("Main table columns" if lg == "en" else "Colonnes du tableau principal") + sep + columns)
    if previous:
        turn.append(("Previous analysis" if lg == "en" else "Analyse précédente") + sep + _dump(previous))
    if selection:  # the range selected in the workbook's Bird panel (validated A1 + its headers): « ça », « ici »
        turn.append(("Selection" if lg == "en" else "Sélection") + sep + selection)
    turn += [
            ("Hints" if lg == "en" else "Indices") + sep + (_dump(hints) if hints else "null"),
            "Message" + sep + " ".join((question or "").split())[:MAX_QUESTION_CHARS]]  # fmt: skip
    return [{"role": "system", "content": system}, {"role": "user", "content": "\n".join(turn)}]


def schema(state, findings: list[dict], frame=None) -> dict:
    """The JSON schema of a planner answer for THIS workbook: sheets, regions, headers and findings are enums."""
    m = state.map
    sheets = [s.name for s in state.book.sheets]
    regions = [g.id for g in m.all_regions()] or ["A1"]
    headers = sorted({ci.header for g in m.all_regions() for ci in g.columns}) or ["A"]
    fids = [f["id"] for f in findings] or ["F0"]
    enum = lambda xs: {"type": "string", "enum": list(dict.fromkeys(xs))}  # noqa: E731
    s80 = {"type": "string", "maxLength": 120}
    value = {"anyOf": [s80, {"type": "number"}, {"type": "boolean"}, {"type": "null"},
                       {"type": "array", "maxItems": 12, "items": {"anyOf": [s80, {"type": "number"}]}}]}  # fmt: skip
    source = {"type": "object", "properties": {"region": enum(regions), "table": enum(list(state.book.tables) or ["T"])},
              "additionalProperties": False, "minProperties": 1, "maxProperties": 1}  # fmt: skip
    step = {"type": "object", "properties": {
        "op": enum(STEP_OPS), "where": {"type": "array", "maxItems": 3, "items": {"type": "object", "properties": {
            "col": enum(headers), "cmp": enum(CMPS), "value": value}, "required": ["col", "cmp"],
            "additionalProperties": False}}, "mode": enum(["all", "any"]),
        "with": source, "in": source, "on": {"type": "array", "maxItems": 2, "items": {"type": "array", "items": s80,
                                                                                     "minItems": 2, "maxItems": 2}},
        "how": enum(["left", "inner"]), "take": {"type": "array", "items": s80, "maxItems": 6},
        "key": s80, "match": s80, "return": s80, "as": s80, "expr": {"type": "string", "maxLength": 200},
        "by": {"anyOf": [{"type": "array", "maxItems": 3, "items": {"anyOf": [s80, {"type": "object", "properties": {
            "col": s80, "dir": enum(["asc", "desc"])}, "additionalProperties": False}]}}]},
        "aggs": {"type": "array", "maxItems": 6, "items": {"type": "object", "properties": {
            "col": s80, "fn": enum(FNS), "as": s80}, "additionalProperties": False}},
        "rows": s80, "cols": {"anyOf": [s80, {"type": "array", "items": s80, "maxItems": 6}]}, "value": s80,
        "fn": enum(FNS), "n": {"type": "integer", "minimum": 1, "maximum": 1000}},
        "required": ["op"], "additionalProperties": False}  # fmt: skip
    query = {"type": "object", "properties": {"source": source, "steps": {"type": "array", "maxItems": 8,
                                                                          "items": step}, "chart": enum(CHARTS)},
             "required": ["source", "steps"], "additionalProperties": False}  # fmt: skip
    op = {"type": "object", "properties": {"op": enum(OPS), "finding": enum(fids), "sheet": enum(sheets),
                                           "region": enum(regions)}, "required": ["op"]}  # fmt: skip
    patch = {"type": "object", "properties": {"title": {"type": "string", "maxLength": 80},
                                              "ops": {"type": "array", "minItems": 1, "maxItems": 20, "items": op}},
             "required": ["ops"], "additionalProperties": False}  # fmt: skip
    return {
        "type": "object",
        "properties": {"intent": enum(INTENTS), "query": {"anyOf": [{"type": "null"}, query]},
                       "patch": {"anyOf": [{"type": "null"}, patch]},
                       "explain": {"anyOf": [{"type": "null"}, {"type": "object", "properties": {"range": s80},
                                                                "required": ["range"], "additionalProperties": False}]},
                       "chart": enum(CHARTS), **_analysis_schema(frame)},
        "required": ["intent"], "additionalProperties": False,
    }  # fmt: skip


def _analysis_schema(frame) -> dict:
    if frame is None:
        return {}
    from birds.harness.analysis import planner as AP

    return {"analysis": AP.schema(frame)["properties"]["analysis"]}


# ---------------------------------------------------------------- validation (and one repair)


def check(state, obj) -> tuple[dict | None, str]:
    """(plan, '') for a usable answer, (None, why) otherwise. The patch and the query are validated for real
    (``ops.validate``, ``query.run_query``): an answer the harness cannot run is refused here, never half-applied."""
    from birds.harness.workbook.ops import PatchError, validate
    from birds.harness.workbook.query import QueryError, run_query

    if not isinstance(obj, dict) or obj.get("intent") not in INTENTS:
        return None, "no intent"
    plan = {"intent": obj["intent"], "query": None, "patch": None, "explain": None,
            "chart": obj.get("chart") if obj.get("chart") in CHARTS else "auto"}  # fmt: skip
    if plan["intent"] == "query" and obj.get("query") is None:  # a plain computation: the data card's planner checks it
        chart = obj.get("chart") if obj.get("chart") in CHARTS and obj.get("chart") != "none" else "auto"
        plan["analysis"] = {"analysis": obj.get("analysis"), "chart": chart}
    if plan["intent"] == "edit":
        p = obj.get("patch")
        if not isinstance(p, dict):
            return None, "edit without a patch"
        try:
            plan["patch"] = validate({k: v for k, v in p.items() if k in ("title", "ops")}, state)
        except PatchError as e:
            return None, f"invalid patch: {e}"
    elif plan["intent"] == "query" and obj.get("query") is not None:
        try:
            run_query(state, obj["query"])
        except QueryError as e:
            return None, f"invalid query: {e}"
        except Exception as e:  # noqa: BLE001 - a query the engine cannot run
            return None, f"invalid query: {type(e).__name__}"
        plan["query"] = obj["query"]
    elif plan["intent"] == "explain":
        ex = obj.get("explain")
        if not isinstance(ex, dict) or not isinstance(ex.get("range"), str):
            return None, "explain without a range"
        from birds.harness.workbook.ops import resolve

        try:
            resolve(state, ex["range"])
        except PatchError as e:
            return None, f"invalid range: {e}"
        plan["explain"] = {"range": ex["range"]}
    return plan, ""


def repair(obj) -> dict | None:
    """One repair of a near-miss: an edit whose patch is a bare list of ops, a missing intent inferred from the
    fields present, string « null »."""
    if not isinstance(obj, dict):
        return None
    out = {k: (None if v == "null" else v) for k, v in obj.items()}
    if isinstance(out.get("patch"), list):
        out["patch"] = {"ops": out["patch"]}
    if out.get("intent") not in INTENTS:
        out["intent"] = "edit" if out.get("patch") else "query" if out.get("query") else "explain" if out.get(
            "explain") else ("query" if out.get("analysis") else "none") if "analysis" in out else None  # fmt: skip
    return out if out.get("intent") else None


# ---------------------------------------------------------------- the rules (hints, fallback, no model)

_FIX_ALL = re.compile(r"\b(corrige[rz]?|repare[rz]?|fixe[rz]?|fix|repair)\b.{0,40}\b(formules?|erreurs?|errors?|formulas?|"
                      r"points?|issues?|problemes?|tout|all|classeur|fichier|workbook)\b|\btout corriger\b|\bfix all\b")  # fmt: skip
_FIX_REF = re.compile(r"\b(?:corrige[rz]?|fix)\s+(?:la cellule\s+|cell\s+)?([\w'À-ÿ ]+!)?\$?([a-z]{1,3})\$?(\d{1,7})"
                      r"(?::\$?([a-z]{1,3})\$?(\d{1,7}))?\b", re.I)  # fmt: skip
_AUDIT = re.compile(r"\b(verifie[rz]?|audite[rz]?|controle[rz]?|check|audit|review|ameliore[rz]?|improve|analyse ou "
                    r"ameliore|qu'est-ce qui ne va pas|what'?s wrong|des erreurs|any errors)\b")  # fmt: skip
_DEDUPE = re.compile(r"\b(supprime[rz]?|enleve[rz]?|retire[rz]?|elimine[rz]?|remove|delete|drop)\b.{0,30}"
                     r"\b(doublons?|duplicates?|lignes? en double)\b|\bdedoublonne")  # fmt: skip
_LOOKUP = re.compile(r"\b(remplace[rz]?|convertis|convertir|transforme[rz]?|replace|convert|passe[rz]?)\b.{0,40}"
                     r"\b(recherchev|vlookup)s?\b.{0,40}\b(recherchex|xlookup|index)")  # fmt: skip
_TABLE = re.compile(r"\b(convertis|convertir|transforme[rz]?|mets?|mettre|met|convert|format|turn)\b.{0,50}"
                    r"\b(tableau excel|sous forme de tableau|en tableau|excel table|as a table|into a table)\b")  # fmt: skip
_FREEZE = re.compile(r"\b(fige[rz]?|figes|bloque[rz]?|freeze)\b.{0,25}\b(lignes?|rows?|en-?tetes?|entetes?|headers?|volets?|"
                     r"panes?|colonnes?|columns?|titres?|premiere|first|top)\b")  # fmt: skip
_MONEY = re.compile(r"\b(format monetaire|monetaire|en euros?|en €|euros?\b|currency|as money)")
_PCT = re.compile(r"\b(en pourcentage|format pourcentage|en %|percent(age)? format|as percent)")
_DATEF = re.compile(r"\b(format date|en date|as dates?|date format)\b")
_BOLD = re.compile(r"\b(mets?|mettre|met|put|make)\b.{0,30}\b(gras|bold)\b|\ben gras\b|\bbold\b")
_WIDTH = re.compile(r"\b(ajuste[rz]?|elargi[rz]?|elargis|adapte[rz]?|autofit|resize)\b.{0,30}\b(colonnes?|largeurs?|columns?|"
                    r"widths?)\b|\blargeur auto")  # fmt: skip
_SORT = re.compile(r"\b(trie[rz]?|tri|classe[rz]? les lignes|sort)\b.{0,30}\b(par|by|selon)\s+([\w'À-ÿ ]{1,40})")
_TOTAL_BY = re.compile(r"\b(ajoute[rz]?|fais|faire|cree[rz]?|add|make|create|construis|calcule[rz]?)\b.{0,50}\b(total|somme|"
                       r"tableau croise|tcd|pivot|synthese|summary|recap(?:itulatif)?)\b.{0,60}\b(par|by|per)\s+"
                       r"([\w'À-ÿ]+)(?:\s+(?:et|and)\s+(?:par\s+|by\s+)?([\w'À-ÿ]+))?")  # fmt: skip
_EXPLAIN = re.compile(r"\b(explique[rz]?|explain|que fait|what does|comment marche|comment fonctionne|d'ou vient|"
                      r"where does)\b.{0,40}?\b([a-z]{1,3}\d{1,7}(?::[a-z]{1,3}\d{1,7})?)\b")  # fmt: skip
_ADD_COL = re.compile(r"\b(ajoute[rz]?|add|cree[rz]?)\b\s+(?:une\s+|a\s+)?(?:nouvelle\s+|new\s+)?(?:colonne|column)\s+"
                      r"[«\"']?\s*([\w'À-ÿ ]{1,40}?)\s*[»\"']?\s*(?:=|:|qui vaut|egale a|equal to)\s*(.+)$")  # fmt: skip
# known false friends of the rules, a file attached or not (the model decides; these only stop the safety net):
# « corrige la formule chimique », « explique la formule E=mc2 », « convertis 3 euros en dollars », a list typed in
# the message (« supprime les doublons de cette liste : a, b, a »), a text, a mail or code to fix
_NOT_WORKBOOK = re.compile(r"\bformules? (chimique|mathematique|de politesse|magique|1\b|un\b)|\b\d+([.,]\d+)? ?(euros?|€|dollars?)"
                           r"\b.{0,20}\b(en|in|to)\b|\b(ce|cette|mon|ma|this|my) (texte|mail|e-mail|courriel|lettre|phrase|"
                           r"paragraphe|code|liste|poeme|cv|text|email|letter|sentence|list|poem)\b|\bfautes?\b|"
                           r"\borthographe\b|\bspelling\b")  # fmt: skip
_WORKBOOK_WORDS = re.compile(r"\b(classeur|fichier|excel|feuilles?|cellules?|colonnes?|lignes?|tableau|workbook|"
                             r"spreadsheet|sheets?|cells?|columns?|rows?|xlsx|csv)\b")  # fmt: skip
_INLINE_LIST = re.compile(r":\s*[^,:]{1,40}(?:,[^,:]{1,40}){2,}\s*$")
_FORMAT_VERB = re.compile(r"\b(mets?|mettre|met|format\w*|affiche[rz]?|passe[rz]?|colonnes?|columns?|cellules?|cells?)\b")
_COLUMN = re.compile(r"\b(?:colonne|column|col\.?)\s+([a-z]{1,3})\b")


def _words(text: str) -> str:
    return plain(text or "")


def _named_column(state, words_plain: str, raw: str):
    """(region, column) named in the words: « colonne C », a header (« le CA »), longest header first."""
    m = state.map
    g = m.main_region()
    hit = _COLUMN.search(words_plain)
    if hit and g is not None:
        ci = g.col(hit.group(1).upper())
        if ci is not None:
            return g, ci
    for reg in m.all_regions():
        for ci in sorted(reg.columns, key=lambda c: -len(c.header)):
            h = plain(ci.header)
            if len(h) >= 2 and re.search(r"(?<![\w])" + re.escape(h) + r"(?![\w])", words_plain):
                return reg, ci
    return g, None


def _col_range(g, ci) -> str:
    from birds.harness.workbook.refs import quote_sheet

    return f"{quote_sheet(g.sheet)}!{ci.letter}{g.r0}:{ci.letter}{g.r1}"


def _header_formula(expr: str, g) -> str | None:
    """« CA - Qté * Tarif » → « =F4-D4*G4 » (headers of the region on its first data row)."""
    text = expr.strip().rstrip(".")
    out = text
    for ci in sorted(g.columns, key=lambda c: -len(c.header)):
        pat = re.compile(r"(?<![\w\[])\[?" + re.escape(ci.header) + r"\]?(?![\w])", re.I)
        out = pat.sub(f"{ci.letter}{g.r0}", out)
    if re.search(r"[A-Za-zÀ-ÿ]{4,}", re.sub(r"\b[A-Z]{1,3}\d+\b", "", out)) and not re.search(r"\w+\(", out):
        return None
    return "=" + out.lstrip("=")


_A1 = re.compile(r"^\$?[A-Za-z]{1,3}\$?\d{1,7}(?::\$?[A-Za-z]{1,3}\$?\d{1,7})?$")
# the words of a request scoped to the panel's selection (« explique cette formule », « nettoie ça », « fais un
# graphique », « analyse », « trouve les erreurs ici »): hints for the rules only, the model reads the Sélection line
_EXPLAIN_HERE = re.compile(r"\b(explique[rz]?|explain|que fait|que calcule|what does|comment (?:marche|fonctionne)|"
                           r"d'ou vient|where does|how does)\b")  # fmt: skip
_CHART = re.compile(r"\b(graphiques?|graph|charts?|diagrammes?|courbes?|camemberts?|histogrammes?|plot)\b")
_CLEAN = re.compile(r"\b(nettoie[rz]?|nettoyer|nettoyage|clean(?:\s+up)?|tidy)\b")
_ERRORS_HERE = re.compile(r"\b(erreurs?|errors?|problemes?|issues?|anomalies?|incoherences?)\b")
# the words that point at the selection (« ici », « ça », « cette sélection », « here », « this ») and those that ask
# for the whole workbook (« tout », « all », « les 11 points »): only the first narrow a fix to the selection
_HERE = re.compile(r"\b(ici|ca|cela|ceci|cette (?:plage|zone|colonne|ligne)|ces (?:cellules|lignes|colonnes)|"
                   r"selection|selectionnee?s?|here|this|these|selected)\b")  # fmt: skip
_EVERYWHERE = re.compile(r"\b(tout|toutes|tous|all|every|classeur|fichier|workbook|file|restants?|remaining)\b|\b\d+ "
                         r"(?:points?|erreurs?|errors?|issues?)\b")  # fmt: skip
_ANALYSE = re.compile(r"\b(analyse[rz]?|analyze|analysis|resume[rz]?|summari[sz]e|statistiques?|stats)\b")


def scope_of(state, selection):
    """The panel's selection ({"sheet", "range"} from the browser, or an Area) as an Area of a real sheet, clipped to
    its used range, or None: an invalid one is ignored, never echoed (A1 only, the sheet must exist)."""
    from birds.harness.workbook.refs import Area, RefError, parse_area, split_sheet

    if isinstance(selection, Area):
        return selection
    if not isinstance(selection, dict):
        return None
    sheet, rng = selection.get("sheet"), selection.get("range")
    if not isinstance(sheet, str) or not isinstance(rng, str) or len(sheet) > 64 or len(rng) > 80:
        return None
    if not state.book.has_sheet(sheet):
        return None
    try:
        _, ref = split_sheet(rng.strip())
    except Exception:  # noqa: BLE001 - a malformed sheet prefix
        return None
    if not _A1.match(ref.strip()):
        return None
    name = state.book.sheet_name(sheet)
    try:
        a = parse_area(ref.strip(), name)
    except RefError:
        return None
    s = state.book.sheet(name)
    rows, cols = max(s.max_row, 1), max(s.max_col, 1)
    if a.r0 > rows or a.c0 > cols:
        return None
    return Area(name, a.r0, a.c0, min(a.r1, rows), min(a.c1, cols))


def _scope_region(state, a):
    """The data region the selection is in (the one it overlaps most), or None."""
    best, score = None, 0
    for g in state.map.regions.get(a.sheet, []):
        rows = min(a.r1, g.total_row or g.r1) - max(a.r0, g.header) + 1
        cols = min(a.c1, g.c1) - max(a.c0, g.c0) + 1
        if rows > 0 and cols > 0 and rows * cols > score:
            best, score = g, rows * cols
    return best


def selection_line(state, selection) -> str:
    """« Ventes!B4:D15 (B Région, C Produit, D Qté) »: the planner's Sélection line, or '' (invalid / none)."""
    a = scope_of(state, selection)
    if a is None:
        return ""
    g = _scope_region(state, a)
    heads = [f"{ci.letter} {ci.header[:40]}" for ci in (g.columns if g else []) if a.c0 <= ci.c <= a.c1][:8]
    return a.text() + (f" ({', '.join(heads)})" if heads else "")


def _scope_cols(g, a) -> list:
    return [ci for ci in g.columns if a.c0 <= ci.c <= a.c1] if g else []


def _scoped_rules(state, t: str, a, findings: list[dict], lang: str) -> dict | None:
    """Rules for a request scoped to the panel's selection that names no range (hints and the fallback only)."""
    from birds.harness.workbook.refs import Area

    g = _scope_region(state, a)
    cols = _scope_cols(g, a)
    if _EXPLAIN_HERE.search(t) and not _CHART.search(t):
        return _plan("explain", explain={"range": a.text()}, chart="none")
    if _CHART.search(t) and g is not None and len(cols) >= 2:
        # the labels: the column just before the selection's last block of numbers (« Région, Produit, Qté » → the
        # quantities by product); an Excel chart reads one label column and the series right after it
        k = len(cols)
        while k > 0 and cols[k - 1].type == "number":
            k -= 1
        first, rest = (cols[k - 1], cols[k:]) if 0 < k < len(cols) else (cols[0], cols[1:])
        nums = [c for c in rest if c.type == "number"]
        if first.type != "number" and nums and len(nums) == len(rest) and rest[0].c == first.c + 1:
            r0 = g.header if a.r0 <= g.r0 else a.r0  # the header row names the series
            r1 = min(a.r1, g.r1)  # never the total row
            if r1 - r0 >= 1:
                kind = "line" if re.search(r"\b(courbe|line|evolution)\b", t) else "pie" if re.search(
                    r"\b(camembert|pie|secteurs?|parts?)\b", t) else "bar"  # fmt: skip
                data = Area(g.sheet, r0, first.c, r1, rest[-1].c).text()
                # the rows as they are, one bar per row (never a total by label): the title says which rows, not
                # « par Produit », which would read as a grouped sum
                d0 = r0 + 1 if r0 == g.header else r0
                rows_ = (f"lignes {d0}-{r1}" if lang != "en" else f"rows {d0}-{r1}") if r1 > d0 else (
                    f"ligne {d0}" if lang != "en" else f"row {d0}")  # fmt: skip
                title = ", ".join(c.header[:40] for c in nums[:2]) + f" ({rows_})"
                return _plan("edit", patch={"title": "Graphique" if lang != "en" else "Chart", "ops": [
                    {"op": "add_chart", "data": data, "type": kind, "title": title[:80]}]})  # fmt: skip
    if _CLEAN.search(t):
        ops = [{"op": "clean", "range": a.text(), "do": ["trim"]}]
        for ci in cols:
            do = "text_to_number" if ci.type == "number" else "text_to_date" if ci.type == "date" else None
            if do and min(a.r1, g.r1) >= max(a.r0, g.r0):
                ops.append({"op": "clean", "range": Area(a.sheet, max(a.r0, g.r0), ci.c, min(a.r1, g.r1), ci.c).text(),
                            "do": [do]})  # fmt: skip
        return _plan("edit", patch={"title": "Nettoyage" if lang != "en" else "Clean-up", "ops": ops[:20]})
    if _ERRORS_HERE.search(t) or _AUDIT.search(t):
        return _plan("audit", chart="none")
    if _ANALYSE.search(t) and g is not None:
        nums = [c for c in cols if c.type == "number"][:3]
        cats = [c for c in cols if c.type == "category"]
        if nums:
            rate = lambda c: re.search(r"\b(prix|price|tarif|taux|rate|pourcentage|percent)\b", plain(c.header))  # noqa: E731
            aggs = [{"col": c.header, "fn": "mean" if rate(c) else "sum"} for c in nums]
            key = next((c for c in reversed(nums) if not rate(c)), nums[0])
            if cats:
                steps = [{"op": "group", "by": [cats[0].header], "aggs": aggs},
                         {"op": "sort", "by": [{"col": key.header, "dir": "desc"}]}]  # fmt: skip
            else:
                steps = [{"op": "group", "by": [], "aggs": aggs + [{"col": c.header, "fn": "mean"} for c in nums]}]
            return _plan("query", query={"source": {"region": g.id}, "steps": steps}, chart="auto")
    return None


def rule_plan(state, words: str, findings: list[dict], lang: str = "fr", selection=None) -> dict | None:
    """The fixed rules: a plan for the clear asks (fix, formats, freeze, table, duplicates, lookups, sort, totals,
    explain). None when nothing matches: the turn is left to the model (or to the data analysis). ``selection``: the
    range selected in the workbook's Bird panel ({"sheet", "range"}), the default range of a request that names none."""
    t = _words(words)
    if not t:
        return None
    scope = scope_of(state, selection)
    if _INLINE_LIST.search(words or "") or _NOT_WORKBOOK.search(t) and not _WORKBOOK_WORDS.search(t):
        return None  # the model may still decide it is about the workbook; the rules never do
    g = state.map.main_region()
    sheet = g.sheet if g else state.book.sheets[0].name
    ops: list[dict] = []
    title = ""
    ex = _EXPLAIN.search(t)
    if ex:
        from birds.harness.workbook.refs import quote_sheet

        ref = ex.group(2).upper()
        from birds.harness.workbook.refs import parse_area

        a = parse_area(ref)
        s_ = state.book.sheet(sheet)
        if a.r0 <= max(s_.max_row, 1) and a.c0 <= max(s_.max_col, 1) and "=" not in t[max(0, ex.start(2) - 2):ex.start(2)]:
            return _plan("explain", explain={"range": f"{quote_sheet(sheet)}!{ref}"}, chart="none")
    m = _FIX_REF.search(words or "")
    if m and findings:
        from birds.harness.workbook.refs import parse_area

        sh = (m.group(1) or "").rstrip("!").strip().strip("'") or sheet
        try:
            a = parse_area(f"{m.group(2)}{m.group(3)}" + (f":{m.group(4)}{m.group(5)}" if m.group(4) else ""))
        except Exception:  # noqa: BLE001
            a = None
        if a is not None:
            hit = [f for f in findings if f["fixable"] and f["sheet"].lower() == sh.lower()
                   and any(a.r0 <= r <= a.r1 and a.c0 <= c <= a.c1 for r, c in f["cells"])]  # fmt: skip
            if hit:
                return _plan("edit", patch={"title": "Correction", "ops": [{"op": "fix", "finding": f["id"]} for f in hit]})
    if _FIX_ALL.search(t) or scope is not None and re.search(r"\b(corrige[rz]?|repare[rz]?|fix|repair)\b", t) and \
            _ERRORS_HERE.search(t):  # fmt: skip
        fixable = [f for f in findings if f["fixable"] and f["code"] != "DUP"]
        if scope is not None and _HERE.search(t) and not _EVERYWHERE.search(t):
            # « corrige les erreurs ici »: the points inside the selection only; none there, nothing changes (never
            # the whole workbook in its place). « Corriger les 11 points restants », « tout corriger »: the workbook
            inside = [f for f in fixable if f["sheet"] == scope.sheet and any(scope.contains(r, c) for r, c in f["cells"])]
            if not inside:
                return _plan("audit", chart="none", nofix=scope.text())
            fixable = inside
        if fixable:
            ops_fix = [{"op": "fix", "finding": f["id"]} for f in fixable][:20]
            return _plan("edit", patch={"title": "Corrections", "ops": ops_fix})
        return _plan("audit")
    if _DEDUPE.search(t) and g is not None:
        ops.append({"op": "dedupe", "region": g.id})
    if _LOOKUP.search(t):
        to = "index_match" if "index" in t else "xlookup"
        for s in state.book.sheets:
            cols = sorted({c for (r, c), v in s.cells.items() if isinstance(v, str) and "VLOOKUP(" in v.upper()})
            for c in cols:
                rows = [r for (r, cc), v in s.cells.items() if cc == c and isinstance(v, str) and "VLOOKUP(" in v.upper()]
                from birds.harness.workbook.refs import Area

                ops.append({"op": "replace_lookup", "range": Area(s.name, min(rows), c, max(rows), c).text(), "to": to})
    if _TABLE.search(t) and g is not None and not g.table:
        ops.append({"op": "to_table", "range": g.id})
    if _FREEZE.search(t) and g is not None:
        ops.append({"op": "freeze", "sheet": g.sheet, "cell": f"A{g.header + 1}"})
    for rx, fmt in ((_MONEY, "currency_eur"), (_PCT, "percent_1"), (_DATEF, "date_fr")):
        # in the panel a bare « en pourcentage » is the request itself (a short phrase, the selection as its object)
        if rx.search(t) and (_FORMAT_VERB.search(t) or (scope is not None and len(t.split()) <= 4)):
            reg, ci = _named_column(state, t, words)
            if ci is not None:
                ops.append({"op": "number_format", "range": _col_range(reg, ci), "format": fmt})
            elif scope is not None:  # « mets en euros » in the panel: the selected cells
                ops.append({"op": "number_format", "range": scope.text(), "format": fmt})
            elif g is not None and fmt == "currency_eur":
                for c in g.columns:
                    if c.type == "number" and (c.unit == "€" or re.search(r"\b(ca|montant|prix|total|tarif|revenue|amount)\b",
                                                                          plain(c.header))):  # fmt: skip
                        ops.append({"op": "number_format", "range": _col_range(g, c), "format": fmt})
            break
    if _BOLD.search(t) and g is not None and re.search(r"en-?tete|entete|header|titres?|premiere ligne", t):
        from birds.harness.workbook.refs import Area

        ops.append({"op": "style", "range": Area(g.sheet, g.header, g.c0, g.header, g.c1).text(), "bold": True,
                    "fill": "header", "border": "bottom"})  # fmt: skip
    if _WIDTH.search(t) and g is not None:
        from birds.harness.workbook.refs import col_letter

        ops.append({"op": "col_width", "sheet": g.sheet, "cols": f"{col_letter(g.c0)}:{col_letter(g.c1)}", "width": "auto"})
    so = _SORT.search(t)
    if so and g is not None and not _TOTAL_BY.search(t):
        ci = g.col(so.group(3).split(" ")[0]) or next((c for c in g.columns if plain(c.header) in so.group(3)), None)
        if ci is not None:
            desc = bool(re.search(r"decroissant|desc|du plus grand|plus eleve|largest|highest|descending", t))
            ops.append({"op": "sort_range", "region": g.id, "by": [{"col": ci.header, "dir": "desc" if desc else "asc"}]})
    tb = _TOTAL_BY.search(t)
    if tb and g is not None:
        by1 = _header_in(g, tb.group(4))
        by2 = _header_in(g, tb.group(5)) if tb.group(5) else None
        measure = _measure_in(g, t)
        if by1 is not None and measure is not None:
            if by2 is not None:
                steps = [{"op": "pivot", "rows": by1.header, "cols": by2.header, "value": measure.header, "fn": "sum"}]
                as_ = "values"
            else:
                steps = [{"op": "group", "by": [by1.header], "aggs": [{"col": measure.header, "fn": "sum"}]},
                         {"op": "sort", "by": [{"col": measure.header, "dir": "desc"}]}]  # fmt: skip
                as_ = "formulas"
            target = "Synthèse" if lang != "en" else "Summary"
            k = 2
            while state.book.has_sheet(target):
                target, k = f"{'Synthèse' if lang != 'en' else 'Summary'} {k}", k + 1
            ops.append({"op": "write_query", "to": f"{target}!A1", "as": as_,
                        "query": {"source": {"region": g.id}, "steps": steps}})  # fmt: skip
    ac = _ADD_COL.search(t)
    if ac and g is not None:
        raw = re.search(r"(?:=|:|qui vaut|égale à|equal to)\s*(.+)$", words or "", re.I)
        name_raw = re.search(r"(?:colonne|column)\s+[«\"']?\s*([\wÀ-ÿ' ]{1,40}?)\s*[»\"']?\s*(?:=|:|qui vaut|égale à|equal to)",
                             words or "", re.I)  # fmt: skip
        if raw and name_raw:
            f = _header_formula(raw.group(1), g)
            if f:
                ops.append({"op": "add_column", "region": g.id, "header": name_raw.group(1).strip()[:40], "formula": f})
    if ops:
        return _plan("edit", patch={"title": title or "Modifications", "ops": ops[:20]})
    if scope is not None:
        scoped = _scoped_rules(state, t, scope, findings, lang)
        if scoped is not None:
            return scoped
    if _AUDIT.search(t) and re.search(r"fichier|classeur|tableau|excel|feuille|formules?|workbook|file|sheet|spreadsheet|"
                                      r"donnees|data", t):  # fmt: skip
        return _plan("audit")
    return None


def _header_in(g, word: str | None):
    if not word:
        return None
    w = plain(word)
    for ci in g.columns:
        h = plain(ci.header)
        if h == w or h.startswith(w) or w.startswith(h) and len(h) >= 3:
            return ci
    return None


def _measure_in(g, t: str):
    nums = [c for c in g.columns if c.type == "number"]
    for ci in sorted(nums, key=lambda c: -len(c.header)):
        if re.search(r"(?<!\w)" + re.escape(plain(ci.header)) + r"(?!\w)", t):
            return ci
    money = [c for c in nums if c.unit == "€"]
    return (money or nums or [None])[-1]


def _plan(intent: str, **kw) -> dict:
    out = {"intent": intent, "query": kw.get("query"), "patch": kw.get("patch"), "explain": kw.get("explain"),
           "chart": kw.get("chart", "auto")}  # fmt: skip
    if kw.get("nofix"):
        out["nofix"] = kw["nofix"]  # a fix asked on the selection, with nothing fixable in it: nothing changes
    return out


# ---------------------------------------------------------------- the decision


def decide(llm, tok, state, words: str, findings: list[dict], *, lang: str = "fr", mode: str = "hybrid",
           structured: str = "", budget: float = BUDGET_S, cache_salt: str | None = None, frame=None,
           history=None, selection=None) -> Planned:  # fmt: skip
    """One planner call. Never raises: any failure gives the rules' plan with ``source == "fallback"``.
    ``selection``: the range selected in the workbook's Bird panel (validated here, ignored when invalid)."""
    from birds.harness.workbook.model import map_text

    scope = scope_of(state, selection)
    base = rule_plan(state, words, findings, lang, selection=scope)
    base_checked = None
    if base is not None:
        base_checked, why = check(state, base)
        if why:
            log.info("rule plan refused: %s", why)
        elif base.get("nofix"):
            base_checked["nofix"] = base["nofix"]  # « rien à corriger dans la sélection »: kept past the schema
    meta: dict = {"mode": mode, "structured": structured or "prompt", "hint": bool(base),
                  **({"scoped": True} if scope is not None else {})}  # fmt: skip
    if mode == "rules" or llm is None:
        return Planned(base_checked, "rules", meta)
    from birds.harness.router import parse_raw, structured_extra
    from birds.render import prompt as render_prompt

    columns, previous, hint = "", None, base
    if frame is not None:
        from birds.harness.analysis import planner as AP

        columns = AP.columns_text(frame, lang)
        previous = AP.previous_spec(history)
        a_base = AP.rule_plan(frame, words, previous)
        if base is None and a_base:
            hint = {"intent": "query", "query": None, "analysis": a_base["query"], "chart": a_base.get("chart") or "auto"}
    msgs = messages(map_text(state.map, findings, lang), words, hints=hint, lang=lang, columns=columns, previous=previous,
                    selection=selection_line(state, scope) if scope is not None else "")  # fmt: skip
    prompt = render_prompt(tok, msgs, [], False)
    prompt = prompt if structured else prompt + PREFIX
    extra = {"temperature": 0, **structured_extra(structured, schema(state, findings, frame))}
    if cache_salt:
        extra["cache_salt"] = cache_salt
    t0 = time.monotonic()
    try:
        out = llm.generate(prompt, MAX_TOKENS, STOP, deadline=t0 + budget, extra=extra)
    except Exception as e:  # noqa: BLE001 - an endpoint error: the turn goes on with the rules
        meta.update({"fallback": getattr(e, "kind", type(e).__name__), "seconds": round(time.monotonic() - t0, 3)})
        return Planned(base_checked, "fallback", meta)
    meta["seconds"] = round(time.monotonic() - t0, 3)
    try:
        obj = parse_raw(out.get("text") or "", "" if structured else PREFIX)
    except ValueError:
        meta.update({"fallback": "invalid_json", "invalid": True})
        return Planned(base_checked, "fallback", meta)
    plan, why = check(state, obj)
    if why:
        fixed = repair(obj)
        plan, why2 = check(state, fixed) if fixed else (None, why)
        if why2:
            meta.update({"fallback": why, "invalid": True})
            return Planned(base_checked, "fallback", meta)
        meta["repaired"] = True
    meta["model"] = {"intent": plan["intent"]}
    return Planned(plan, "model", meta)


__all__ = ["EXAMPLES", "INTENTS", "Planned", "check", "decide", "messages", "repair", "rule_plan", "schema", "scope_of",
           "selection_line"]
