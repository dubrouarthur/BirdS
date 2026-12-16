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

from birds.canvas import excel_charts
from birds.harness.analysis.cells import plain
from birds.harness.workbook import calc as C  # noqa: E402
from birds.harness.workbook import look as LK  # noqa: E402
from birds.harness.workbook.ops import OPS
from birds.harness.workbook.query import CHARTS, CMPS, FNS, STEP_OPS

log = logging.getLogger("bird.workbook")

INTENTS = ("query", "edit", "audit", "explain", "formula_help", "none")
# « agent »: offered only to a model whose chat turn is an agent loop (Bird 35B, hooks.agent_profile). The request
# is about the workbook but is more than this planner's typed operations can do in full: the turn is handed to the
# agent loop, which edits the real file with its own tools (birds/harness/officetools.py).
AGENT = "agent"
MAX_TOKENS = 400
BUDGET_S = 4.0


def _env_number(name: str, floor: float) -> float:
    """A budget raised by the environment (an endpoint shared by several runs queues its calls: a live measure
    raises BIRD_WORKBOOK_PLAN_S instead of counting the queue as a failed plan). Never lowers the code's value."""
    import os

    try:
        return max(floor, float(os.environ.get(name, "") or 0))
    except ValueError:
        return floor
MAX_QUESTION_CHARS = 500
STOP = ["<|im_end|>", "<|endoftext|>", "\n\n"]
PREFIX = '{"intent":'

_HEAD = {
    "fr": (
        "Tu es le planificateur du module Classeur de Bird. Un classeur Excel est joint ; Bird lit, calcule et modifie "
        "lui-même, tu choisis seulement QUOI faire. Réponds par UNE ligne JSON : "
        '{"intent":"query|edit|audit|explain|formula_help|none","query":{…}|null,"patch":{"title":…,"ops":[…]}|null,'
        '"explain":{"range":…}|null,"chart":"auto|bar|line|…|none"}.\n'
        "edit = un patch d'opérations, chacune avec ses arguments : fix {finding}, set_formula {range, formula}, "
        "set_values {range, values}, number_format {range, format currency_eur|percent_1|date_fr…}, style {range, "
        "bold|italic|underline|wrap|clear true/false, color et fill #RRGGBB, align left|center|right}, cond_format "
        "{range, rule gt|lt|ge|le|eq|between|top_n|duplicate, value, fill bad|good|neutral}, sort_range {region, by "
        "[{col, dir asc|desc}]}, add_column {region, header, formula}, dedupe {region}, clear {range}, freeze, "
        "to_table, col_width, validation_list, clean, replace_lookup xlookup|index_match, add_chart {data, type}, "
        "data avec en-têtes et libellés puis mesures. scatter = X numérique puis Y, bubble = X, Y, taille positive, "
        "combo = dernière série en courbe, bar vertical, hbar horizontal. "
        "move_chart {sheet, index, from, at} (index et cellule de départ indiqués dans la carte, destination en A1), "
        "write_query vers une nouvelle feuille, add_sheet, rename_sheet… "
        "Plages en A1 avec la feuille (Ventes!F4:F15) ; formules en anglais avec des virgules (=SUM, =AVERAGE, =IF, "
        "=XLOOKUP), écrites pour la première ligne de données. Sélection = la plage que la personne a sélectionnée "
        "dans le tableur : « ça », « ici », « cette colonne », « ces cellules », « la sélection » la désignent, "
        "reprends-la telle quelle. look {find [textes], read [plages]} = lire avant d'agir quand la réponse dépend "
        "de cellules que la carte ne montre pas (où est un libellé, quelle formule tient une cellule) : Bird lit et "
        "te redemande le plan avec ce qu'il a lu ; sinon look null. calc {fn sum|mean|median|min|max|count, range} (avec intent query) = un chiffre "
        "d'une plage (« somme de la sélection », « moyenne de E2:E11 ») : Bird le calcule. "
        "query = étapes filter, join, lookup, compute, group, pivot, sort, top, distinct, select (null pour un simple "
        "calcul sur une colonne : l'analyse de données s'en charge). audit = vérifier sans modifier. explain = "
        "expliquer les formules d'une plage. none si le message ne porte pas sur le classeur."
    ),
    "en": (
        "You are the planner of Bird's Workbook module. An Excel workbook is attached; Bird reads, computes and edits "
        "by itself, you only choose WHAT to do. Answer with ONE JSON line: "
        '{"intent":"query|edit|audit|explain|formula_help|none","query":{…}|null,"patch":{"title":…,"ops":[…]}|null,'
        '"explain":{"range":…}|null,"chart":"auto|bar|line|…|none"}.\n'
        "edit = a patch of ops, each with its arguments: fix {finding}, set_formula {range, formula}, set_values "
        "{range, values}, number_format {range, format currency_eur|percent_1|date_fr…}, style {range, "
        "bold|italic|underline|wrap|clear true/false, color and fill #RRGGBB, align left|center|right}, cond_format "
        "{range, rule gt|lt|ge|le|eq|between|top_n|duplicate, value, fill bad|good|neutral}, sort_range {region, by "
        "[{col, dir asc|desc}]}, add_column {region, header, formula}, dedupe {region}, clear {range}, freeze, "
        "to_table, col_width, validation_list, clean, replace_lookup xlookup|index_match, add_chart {data, type}, "
        "data includes headers, labels then values. scatter = numeric X then Y, bubble = X, Y, positive size, "
        "combo = last series as a line, bar vertical, hbar horizontal. "
        "move_chart {sheet, index, from, at} (use the map's index and source cell, destination in A1), "
        "write_query to a new sheet, add_sheet, rename_sheet… Ranges in A1 with the sheet (Ventes!F4:F15); formulas "
        "in English with commas (=SUM, =AVERAGE, =IF, =XLOOKUP), written for the first data row. Selection = the "
        'range the person selected in the sheet: "this", "here", "this column", "these cells", "the selection" '
        "mean it, use it as it is. look {find [texts], read [ranges]} = read before acting when the answer depends "
        "on cells the map does not show (where a label is, which formula a cell holds): Bird reads and asks you for "
        "the plan again with what it read; otherwise look null. calc {fn sum|mean|median|min|max|count, range} (with intent query) = one figure "
        'of a range ("sum of the selection", "average of E2:E11"): Bird computes it. '
        "query = steps filter, join, lookup, compute, "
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
# the same map for a model that reads formulas as they are written in their cells (``model.map_text(a1=True)``)
EXAMPLE_MAP_A1 = (
    "Feuille « Ventes » : région Ventes!A3:H16 (en-tête ligne 3, 12 lignes, total ligne 16) : A Date (date) ; "
    "B Région (catégorie) ; C Produit (catégorie) ; D Qté (nombre) ; E Prix (nombre; €) ; F CA (nombre; formule "
    "=D4*E4 en ligne 4) ; G Tarif (formule =VLOOKUP(C4,Prix!$A$2:$B$4,2,FALSE) en ligne 4). Feuille « Prix » : "
    "tableau Excel TPrix Prix!A1:B4. Points à revoir : F1 INCONS Ventes!F9 ; F2 ERR Ventes!F10"
)
AGENT_LINE = {
    "fr": "Formules toujours en A1 (=D4*E4), jamais en notation RC. Plusieurs changements demandés = un seul patch "
          "avec une opération par changement, tous. agent = la demande porte sur le classeur mais dépasse ces "
          "opérations, en tout ou en partie (mise en page libre, fusion de cellules, image, graphique particulier, "
          "restructuration…) : Bird passe la main à son agent, qui modifie le fichier lui-même ; ne rends jamais un "
          "patch qui ne ferait qu'une partie de la demande.",
    "en": "Formulas always in A1 (=D4*E4), never in RC notation. Several changes asked = one patch with one "
          "operation per change, all of them. agent = the request is about the workbook but goes beyond these "
          "operations, in full or in part (free layout, merged cells, a picture, a particular chart, a "
          "restructuring…): Bird hands over to its agent, which edits the file itself; never return a patch that "
          "would do only part of the request.",
}
AGENT_EXAMPLES: tuple[tuple[str, dict], ...] = (
    ("ajoute une colonne Marge = CA moins 30 %, une ligne de total du CA et un graphique du CA par région",
     {"intent": "edit", "patch": {"title": "Marge, total et graphique", "ops": [
         {"op": "add_column", "region": "Ventes!A3:H16", "header": "Marge", "formula": "=F4*0.7"},
         {"op": "set_values", "range": "Ventes!A17", "values": [["Total"]]},
         {"op": "set_formula", "range": "Ventes!F17", "formula": "=SUM(F4:F15)"},
         {"op": "add_chart", "data": "Ventes!A3:H16", "type": "bar"}]}, "query": None, "explain": None,
      "chart": "none"}),
    ("fusionne les cellules du titre, mets la feuille aux couleurs de notre charte et ajoute notre logo en haut",
     {"intent": "agent", "query": None, "patch": None, "explain": None, "chart": "none"}),
    # a new sheet whose cells are formulas on another sheet: a patch cannot write in a sheet it creates (live
    # 11/12/2026: the planner copied the values in a new sheet and left the totals and the shares out, silently)
    ("crée une feuille Récap avec le CA total de chaque vendeur en formules, sa part du total en % et un graphique",
     {"intent": "agent", "query": None, "patch": None, "explain": None, "chart": "none"}),
)  # fmt: skip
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
    ("trie par CA décroissant", {"intent": "edit", "patch": {"title": "Tri", "ops": [
        {"op": "sort_range", "region": "Ventes!A3:H16", "by": [{"col": "CA", "dir": "desc"}]}]}, "query": None,
        "explain": None, "chart": "none"}),
    ("mets en rouge les quantités supérieures à 10", {"intent": "edit", "patch": {"title": "Mise en évidence", "ops": [
        {"op": "cond_format", "range": "Ventes!D4:D15", "rule": "gt", "value": 10, "fill": "bad"}]}, "query": None,
        "explain": None, "chart": "none"}),
    ("somme de D4:D9", {"intent": "query", "query": None, "patch": None, "explain": None, "chart": "none",
                        "calc": {"fn": "sum", "range": "Ventes!D4:D9"}}),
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
             previous: dict | None = None, selection: str = "", agent: bool = False) -> list[dict]:  # fmt: skip
    """``agent``: the prompt of a model whose chat turn is an agent loop (formulas shown and written in A1, the
    « agent » intent). Off, the prompt is byte for byte the one the trained planner examples were built with."""
    lg = "en" if lang == "en" else "fr"
    sep = ": " if lg == "en" else " : "
    shots = [("Workbook" if lg == "en" else "Classeur") + sep + (EXAMPLE_MAP_A1 if agent else EXAMPLE_MAP)]
    shots += [f"« {q} » → {_dump(a)}" for q, a in (*EXAMPLES, *(AGENT_EXAMPLES if agent else ()))]
    system = _HEAD[lg] + "\n" + ANALYSIS_LINE[lg] + "\n" + (AGENT_LINE[lg] + "\n" if agent else "") + \
        ("Examples:" if lg == "en" else "Exemples :") + "\n" + "\n".join(shots)  # fmt: skip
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


def schema(state, findings: list[dict], frame=None, with_look: bool = True, agent: bool = False) -> dict:
    """The JSON schema of a planner answer for THIS workbook: sheets, regions, headers and findings are enums.
    ``agent``: the « agent » intent is offered too."""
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
    op = {"anyOf": _op_schemas(enum, s80, value, sheets, regions, headers, fids, query)}
    calc = {"type": "object", "properties": {"fn": enum(C.FNS), "range": {"type": "string", "maxLength": 200}},
            "required": ["fn", "range"], "additionalProperties": False}  # fmt: skip
    patch = {"type": "object", "properties": {"title": {"type": "string", "maxLength": 80},
                                              "ops": {"type": "array", "minItems": 1, "maxItems": 20, "items": op}},
             "required": ["ops"], "additionalProperties": False}  # fmt: skip
    texts = lambda n: {"type": "array", "maxItems": n, "items": {"type": "string", "maxLength": 120}}  # noqa: E731
    look = {"type": "object", "properties": {"find": texts(LK.MAX_FIND), "read": texts(LK.MAX_READ)},
            "additionalProperties": False}  # fmt: skip
    return {
        "type": "object",
        "properties": {"intent": enum((*INTENTS, AGENT) if agent else INTENTS),
                       "query": {"anyOf": [{"type": "null"}, query]},
                       "patch": {"anyOf": [{"type": "null"}, patch]},
                       "explain": {"anyOf": [{"type": "null"}, {"type": "object", "properties": {"range": s80},
                                                                "required": ["range"], "additionalProperties": False}]},
                       "chart": enum(CHARTS), "calc": {"anyOf": [{"type": "null"}, calc]},
                       **({"look": {"anyOf": [{"type": "null"}, look]}} if with_look else {}),
                       **_analysis_schema(frame)},
        "required": ["intent"], "additionalProperties": False,
    }  # fmt: skip


def _op_schemas(enum, s80, value, sheets, regions, headers, fids, query) -> list[dict]:
    """One object per operation, with ITS arguments and nothing else (the keys ``ops.validate`` accepts): a planner
    held to this schema cannot write « sort_range » without « by », nor a « style » with no range."""
    from birds.harness.workbook.ops import ALIGNS, BORDERS, CF_FILLS
    from birds.harness.workbook.summary import FORMATS, RULES

    boolean, integer = {"type": "boolean"}, {"type": "integer", "minimum": 1, "maximum": 100000}
    a1 = {"type": "string", "maxLength": 120}
    formula = {"type": "string", "maxLength": 300}
    text = {"type": "string", "maxLength": 60}
    hx = {"type": "string", "maxLength": 9}
    at = {"anyOf": [integer, {"type": "string", "maxLength": 8}]}
    names = {"type": "array", "maxItems": 6, "items": enum(headers)}
    spec = {
        "set_values": ({"range": a1, "values": {"type": "array", "maxItems": 50, "items": {
            "type": "array", "maxItems": 20, "items": value}}}, ["range", "values"]),
        "set_formula": ({"range": a1, "formula": formula, "fill": enum(["down", "right", "none"])}, ["range", "formula"]),
        "fix": ({"finding": enum(fids)}, ["finding"]),
        "replace_lookup": ({"range": a1, "to": enum(["xlookup", "index_match"])}, ["range", "to"]),
        "number_format": ({"range": a1, "format": enum(FORMATS["fr"]), "custom": text}, ["range", "format"]),
        "style": ({"range": a1, "bold": boolean, "italic": boolean, "underline": boolean, "wrap": boolean,
                   "clear": boolean, "color": hx, "fill": hx, "align": enum(ALIGNS), "border": enum(BORDERS)}, ["range"]),
        "col_width": ({"sheet": enum(sheets), "cols": text, "width": {"anyOf": [
            {"type": "number"}, enum(["auto"])]}}, []),
        "freeze": ({"sheet": enum(sheets), "cell": {"type": "string", "maxLength": 10}}, ["cell"]),
        "to_table": ({"range": a1, "name": text, "style": enum(["medium2", "light1", "none"])}, ["range"]),
        "cond_format": ({"range": a1, "rule": enum(RULES), "value": {"anyOf": [{"type": "number"}, text]},
                         "value2": {"anyOf": [{"type": "number"}, text]}, "fill": enum(CF_FILLS)}, ["range", "rule"]),
        "validation_list": ({"range": a1, "items": {"type": "array", "maxItems": 30, "items": text}, "from": a1},
                            ["range"]),
        "insert_rows": ({"sheet": enum(sheets), "at": at, "count": integer}, ["at"]),
        "delete_rows": ({"sheet": enum(sheets), "at": at, "count": integer}, ["at"]),
        "insert_cols": ({"sheet": enum(sheets), "at": at, "count": integer}, ["at"]),
        "delete_cols": ({"sheet": enum(sheets), "at": at, "count": integer}, ["at"]),
        "add_column": ({"region": enum(regions), "header": text, "formula": formula,
                        "values": {"type": "array", "maxItems": 200, "items": value}}, ["region", "header"]),
        "clean": ({"range": a1, "do": {"type": "array", "maxItems": 4, "items": enum(
            ["trim", "text_to_number", "text_to_date", "proper", "upper", "lower"])}}, ["range", "do"]),
        "dedupe": ({"region": enum(regions), "keys": names, "keep": enum(["first", "last"])}, ["region"]),
        "sort_range": ({"region": enum(regions), "by": {"type": "array", "minItems": 1, "maxItems": 3, "items": {
            "type": "object", "properties": {"col": enum(headers), "dir": enum(["asc", "desc"])},
            "required": ["col", "dir"], "additionalProperties": False}}}, ["region", "by"]),
        "split_column": ({"col": a1, "sep": {"type": "string", "maxLength": 4},
                          "into": {"type": "array", "maxItems": 6, "items": text}}, ["col"]),
        "merge_columns": ({"region": enum(regions), "cols": names, "sep": {"type": "string", "maxLength": 4},
                           "header": text}, ["cols"]),
        "fill_blanks": ({"range": a1, "with": enum(["above", "zero", "value"]), "value": value}, ["range"]),
        "add_sheet": ({"name": text}, ["name"]),
        "rename_sheet": ({"name": enum(sheets), "new_name": text}, ["name", "new_name"]),
        "delete_sheet": ({"name": enum(sheets)}, ["name"]),
        "write_query": ({"query": query, "to": a1, "as": enum(["formulas", "values"])}, ["query"]),
        "add_chart": ({"sheet": enum(sheets), "data": a1, "type": enum(list(excel_charts.KINDS)),
                       "title": {"type": "string", "maxLength": 80}, "at": {"type": "string", "maxLength": 10}}, ["data"]),
        "move_chart": ({"sheet": enum(sheets), "index": {"type": "integer", "minimum": 0}, "from": a1, "at": a1},
                       ["sheet", "index", "from", "at"]),
        "named_range": ({"name": text, "ref": a1}, ["name", "ref"]),
        "clear": ({"range": a1}, ["range"]),
    }  # fmt: skip
    if set(spec) != set(OPS):  # an operation added to ops.py without its arguments here
        raise RuntimeError(f"planner schema out of date: {sorted(set(OPS) ^ set(spec))}")
    return [{"type": "object", "properties": {"op": enum([name]), **props}, "required": ["op", *req],
             "additionalProperties": False} for name, (props, req) in spec.items()]  # fmt: skip


def _analysis_schema(frame) -> dict:
    if frame is None:
        return {}
    from birds.harness.analysis import planner as AP

    return {"analysis": AP.schema(frame)["properties"]["analysis"]}


# ---------------------------------------------------------------- validation (and one repair)


def _chart_series(state, patch: dict) -> str:
    """'' or why a planned chart cannot be read: Excel plots the first column of the range as labels and every next
    column as a series, so a text column among them draws nothing. Live 16/12/2026: « fais un graphique en barres »
    under a revenue per region charted the whole table (Commandes!A1:F121: client and product names as series)."""
    from birds.harness.workbook.ops import PatchError, resolve

    for op in (patch or {}).get("ops") or []:
        if not isinstance(op, dict) or op.get("op") != "add_chart" or \
                (op.get("type") or "bar") not in ("bar", "hbar", "line", "pie", "donut"):  # fmt: skip
            continue
        try:
            a = resolve(state, op.get("data") or "")
        except PatchError:
            continue  # ops.apply says why
        for c in range(a.c0 + 1, a.c1 + 1):
            cells = [state.book.value(a.sheet, r, c) for r in range(a.r0 + 1, min(a.r1, a.r0 + 60) + 1)]
            if cells and not any(isinstance(v, int | float) and not isinstance(v, bool) for v in cells):
                head = str(state.book.value(a.sheet, a.r0, c) or "")[:40]
                return (f"invalid chart: the column « {head} » of {op.get('data')} holds no number. A chart range is "
                        "one label column then only number columns, one bar per row. For totals by category (a sum "
                        "per region, per product), answer with intent query and its analysis and chart instead")
    return ""


def check(state, obj) -> tuple[dict | None, str]:
    """(plan, '') for a usable answer, (None, why) otherwise. The patch and the query are validated for real
    (``ops.validate``, ``query.run_query``): an answer the harness cannot run is refused here, never half-applied."""
    from birds.harness.workbook.ops import PatchError, validate
    from birds.harness.workbook.query import QueryError, run_query

    if not isinstance(obj, dict) or obj.get("intent") not in INTENTS:
        return None, "no intent"
    plan = {"intent": obj["intent"], "query": None, "patch": None, "explain": None,
            "chart": obj.get("chart") if obj.get("chart") in CHARTS else "auto"}  # fmt: skip
    calc = obj.get("calc")
    if plan["intent"] == "query" and obj.get("query") is None and isinstance(calc, dict):
        # one figure of a range (« somme de la sélection »): the range must exist, the harness computes
        try:
            C.run(state, calc.get("fn"), calc.get("range"), default_sheet=_default_sheet(state))
        except C.CalcError as e:
            return None, f"invalid calc: {e}"
        plan["calc"] = {"fn": calc["fn"], "range": calc["range"]}
        plan["chart"] = "none"
        return plan, ""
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
        why = _chart_series(state, plan["patch"])
        if why:
            return None, why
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


def a1_formulas(state, obj) -> bool:
    """Formulas a model wrote in R1C1 (« =RC[-2]-RC[-1] ») rewritten in A1 for the cell they are meant for, in
    place: the first cell of a set_formula's range, the first data row of the new column for add_column. True when
    one was rewritten. A notation, not a decision: the workbook only stores A1 (live 11/12/2026: the patch was
    refused with « tableau inconnu « RC » » and none of the three changes asked was made)."""
    from birds.harness.workbook import formula as F
    from birds.harness.workbook.ops import PatchError, region_of, resolve

    ops = ((obj or {}).get("patch") or {}).get("ops") if isinstance(obj, dict) and isinstance(obj.get("patch"), dict) \
        else obj.get("patch") if isinstance(obj, dict) and isinstance(obj.get("patch"), list) else None  # fmt: skip
    done = False
    for op in ops or []:
        if not isinstance(op, dict) or not F.has_r1c1(op.get("formula")):
            continue
        try:
            if op.get("op") == "set_formula":
                a = resolve(state, op.get("range"))
                row, col = a.r0, a.c0
            elif op.get("op") == "add_column":
                g = region_of(state, op.get("region"))
                row, col = g.r0, g.c1 + 1
            else:
                continue
            op["formula"] = F.from_r1c1(op["formula"], row, col)
            done = True
        except (PatchError, ValueError, TypeError):
            continue  # the check refuses it by name, and the model is told why
    return done


def dry_run(state, plan: dict) -> str:
    """'' when the plan's patch applies to a copy of the workbook, else why it does not (the reason ``ops.apply``
    gives). ``check`` validates a patch's shape and references; some refusals only show when the operations run
    one after the other (a column added twice, a formula that reads a cell a previous operation moved). Knowing it
    here lets the model correct its plan instead of the person reading « refusé »."""
    import copy
    import tempfile
    import warnings
    from pathlib import Path

    from birds.harness.workbook.model import open_book
    from birds.harness.workbook.ops import PatchError, State, apply

    if plan.get("intent") != "edit" or not plan.get("patch"):
        return ""
    try:
        # the copy is the workbook written and read again (a deep copy of an openpyxl workbook loses its styles)
        with tempfile.TemporaryDirectory() as d, warnings.catch_warnings():
            warnings.simplefilter("ignore")
            f = Path(d) / ("trial.xlsm" if state.kind == "xlsm" else "trial.xlsx")
            state.wb.save(str(f))
            trial = State(open_book(f, state.name))
    except Exception:  # noqa: BLE001 - a workbook that cannot be copied: no rehearsal, apply decides
        return ""
    try:
        apply(trial, copy.deepcopy(plan["patch"]))
    except PatchError as e:
        return f"the patch does not apply: {e}"
    except Exception as e:  # noqa: BLE001
        return f"the patch does not apply: {type(e).__name__}"
    return ""


def _default_sheet(state) -> str:
    g = state.map.main_region()
    return g.sheet if g else state.book.sheets[0].name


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


_TOTAL_ROW = re.compile(r"\b(ajoute[rz]?|add|insere[rz]?|insert|mets?|cree[rz]?|create)\b.{0,30}\b(ligne (de |des )?tota(l|ux)|"
                        r"ligne total|total row|totals row)\b")  # fmt: skip
_COND = re.compile(r"\b(?:mets?|mettre|colore[rz]?|surligne[rz]?|highlight|color|mark|affiche[rz]?)\b.{0,30}?\b(?:en |in )?"
                   r"(?P<color>rouge|red|vert|green|orange|jaune|yellow)\b.{0,50}?(?P<cmp>superieure?s?|plus de|au-dessus|"
                   r"greater|above|over|more than|>|inferieure?s?|moins de|en dessous|below|under|less than|<)\s*"
                   r"(?:ou egale?s? )?(?:a |de |than |to )?(?P<n>\d[\d ]*(?:[.,]\d+)?)")  # fmt: skip


_SHORT_HEADERS = {"qte": "quantites?|quantity|quantities", "qty": "quantites?|quantity|quantities",
                  "pu": "prix unitaires?|unit prices?", "mt": "montants?|amounts?", "nb": "nombres?|count",
                  "ca": "chiffres? d'affaires|revenue|sales", "ref": "references?", "tel": "telephones?|phones?"}  # fmt: skip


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
            if len(h) >= 2 and re.search(r"(?<![\w])" + re.escape(h) + r"s?(?![\w])", words_plain):
                return reg, ci
    # the header written short (« Qté », « Qty », « PU ») and named in full in the message
    for reg in m.all_regions():
        for ci in reg.columns:
            full = _SHORT_HEADERS.get(plain(ci.header).rstrip("."))
            if full and re.search(r"(?<![\w])(?:" + full + r")(?![\w])", words_plain):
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
_CHART = re.compile(r"\b(graphiques?|graph|charts?|diagrammes?|courbes?|camemberts?|histogrammes?|plot|scatter|nuage de points)\b")
_CLEAN = re.compile(r"\b(nettoie[rz]?|nettoyer|nettoyage|clean(?:\s+up)?|tidy)\b")
_ERRORS_HERE = re.compile(r"\b(erreurs?|errors?|problemes?|issues?|anomalies?|incoherences?)\b")
# the words that point at the selection (« ici », « ça », « cette sélection », « here », « this ») and those that ask
# for the whole workbook (« tout », « all », « les 11 points »): only the first narrow a fix to the selection
_HERE = re.compile(r"\b(ici|ca|cela|ceci|cette (?:plage|zone|colonne|ligne|cellule)|ces (?:cellules|lignes|colonnes)|"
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


def selection_line(state, selection, more=(), lang: str = "fr") -> str:
    """« Ventes!B4:D15 (B Région, C Produit, D Qté) ; 36 cellules, 12 nombres : somme 123… ; valeurs : Nord | … »:
    the planner's Sélection line (the range, its headers, its figures and a few values, computed here), or ''."""
    a = scope_of(state, selection)
    if a is None:
        return ""
    return C.line(state, [*more, a], lang)


def points_at_selection(words: str) -> bool:
    """« la sélection », « ces cellules », « ici », « ça »: the words point at what is selected. A selection sent
    ``soft`` (made in the open sheet, with no chip saying the request is about it) is used only then."""
    return bool(_HERE.search(_words(words)))


def scope_more(state, selection) -> list:
    """The other ranges of a selection in several parts (Ctrl + click): {"ranges": [...]} beside the active one."""
    if not isinstance(selection, dict) or not isinstance(selection.get("ranges"), list):
        return []
    main = scope_of(state, selection)
    out = []
    for rng in selection["ranges"][: C.MAX_AREAS]:
        a = scope_of(state, {"sheet": selection.get("sheet"), "range": rng})
        if a is not None and a != main and a not in out:
            out.append(a)
    return out


def _scope_cols(g, a) -> list:
    return [ci for ci in g.columns if a.c0 <= ci.c <= a.c1] if g else []


_CELLS = re.compile(r"\b(cellules?|cells?|plage|range|colonne|column|ligne|row)\b")
_SORT_HERE = re.compile(r"\b(trie[rz]?|tri|sort|ordonne[rz]?|classe[rz]?)\b")
_CLEAR = re.compile(r"\b(efface[rz]?|vide[rz]?|clear|erase|empty)\b")
_FORMULA_AT = re.compile(r"\b(?:en|in|dans|into)\s+(?:la cellule\s+|cell\s+)?([a-z]{1,3}\d{1,7})\b")
_CALC = (("count", r"\bcombien de (cellules|lignes|valeurs)|\bnombre de (cellules|valeurs)|\bhow many (cells|values|rows)|"
                   r"\bcount\b|\bcompte[rz]?\b"),
         ("mean", r"\bmoyennes?\b|\baverage\b|\bmean\b"), ("median", r"\bmedian\w*\b"),
         ("max", r"\bmax(imum|imale?|i)?\b|\bplus (grand|grande|eleve|elevee|haut|haute)\b|\b(largest|highest|biggest)\b"),
         ("min", r"\bmin(imum|imale?|i)?\b|\bplus (petit|petite|bas|basse|faible)\b|\b(smallest|lowest)\b"),
         ("sum", r"\bsommes?\b|\btota(l|ux)\b|\badditionne[rz]?\b|\bsum\b|\badd(s|ing)? up\b|\btotal\b"))  # fmt: skip
_COLORS = {"jaune": "#FFFF00", "yellow": "#FFFF00", "rouge": "#FF0000", "red": "#FF0000", "vert": "#00B050",
           "green": "#00B050", "bleu": "#0070C0", "blue": "#0070C0", "orange": "#FFC000", "gris": "#D9D9D9",
           "grey": "#D9D9D9", "gray": "#D9D9D9", "rose": "#FF99CC", "pink": "#FF99CC", "violet": "#7030A0",
           "purple": "#7030A0"}  # fmt: skip
_FILL_WORDS = re.compile(r"\b(surligne[rz]?|highlight|fond|remplis|remplissage|fill|background|colore[rz]?|colorie[rz]?|"
                         r"shade)\b")  # fmt: skip
EXCEL_FN = {"sum": "SUM", "mean": "AVERAGE", "median": "MEDIAN", "min": "MIN", "max": "MAX", "count": "COUNTA"}


_ONE_RANGE = r"(?:(?:'[^'\n]{1,64}'|[\wÀ-ÿ]{1,40})!)?\$?[A-Za-z]{1,3}\$?\d{1,7}:\$?[A-Za-z]{1,3}\$?\d{1,7}"
_TYPED_RANGE = re.compile(rf"(?<![\w!]){_ONE_RANGE}(?:\s*[,;]\s*{_ONE_RANGE})*")
_WRITE = re.compile(r"\b(ecris|ecrire|mets?|mettre|ajoute[rz]?|inscris|write|put|add|insere[rz]?|insert|formule|formula|"
                    r"graphique|chart|trie[rz]?|sort|gras|bold)\b")


def _calc_fn(t: str) -> str | None:
    return next((fn for fn, rx in _CALC if re.search(rx, t)), None)


def _style_of(t: str) -> dict:
    """The look asked in so many words: {"bold": True}, {"align": "center"}, {"fill": "#FFFF00"}…"""
    out: dict = {}
    if re.search(r"\bgras\b|\bbold\b", t):
        out["bold"] = True
    if re.search(r"\bitaliques?\b|\bitalics?\b", t):
        out["italic"] = True
    if re.search(r"\bsouligne[rz]?\b|\bunderlined?\b", t):
        out["underline"] = True
    if re.search(r"\bcentre[rz]?\b|\bcentrer\b|\bcenter(ed)?\b", t):
        out["align"] = "center"
    elif re.search(r"\b(aligne\w*|align\w*)\b.{0,20}\b(droite|right)\b", t):
        out["align"] = "right"
    elif re.search(r"\b(aligne\w*|align\w*)\b.{0,20}\b(gauche|left)\b", t):
        out["align"] = "left"
    color = next((hx for w, hx in _COLORS.items() if re.search(rf"\b{w}\b", t)), None)
    if color:
        out["fill" if _FILL_WORDS.search(t) else "color"] = color
    return out


def _arith_words(expr: str) -> str:
    """« 20 % du montant », « Qté fois Prix », « Montant times 0.9 » as an arithmetic expression."""
    e = " ".join(expr.strip().rstrip(".").split())
    e = re.sub(r"(\d+(?:[.,]\d+)?)\s*%\s*(?:du|de la|de l'|des|de|of(?: the)?)\s+(.+)$",
               lambda m: f"{m.group(2)}*{float(m.group(1).replace(',', '.')) / 100:g}", e, flags=re.I)  # fmt: skip
    for rx, sign in ((r"\s+(?:fois|multiplie par|multiplié par|times|multiplied by)\s+", "*"),
                     (r"\s+(?:divise par|divisé par|divided by)\s+", "/"),
                     (r"\s+(?:plus)\s+", "+"), (r"\s+(?:moins|minus)\s+", "-")):  # fmt: skip
        e = re.sub(rx, sign, e, flags=re.I)
    return re.sub(r"(?<=\d),(?=\d)", ".", e)


def _chart_kind(t):
    """Workbook patch names. Historical bar is vertical and hbar is horizontal."""
    if re.search(r"\b(bulles?|bubbles?)\b", t):
        return "bubble"
    if re.search(r"\b(scatter|nuage de points|dispersion)\b", t):
        return "scatter"
    if re.search(r"\b(radar|spider|toile d.araignee)\b", t):
        return "radar_filled" if re.search(r"\b(filled|rempli\w*|plein\w*)\b", t) else "radar"
    if re.search(r"\b(combo|combin\w*)\b", t):
        return "combo"
    if re.search(r"\b(donut|doughnut|anneau\w*)\b", t):
        return "donut"
    percent = re.search(r"100\s*%|\b(?:percent(?:age)?|pourcentage)\b", t)
    stacked = re.search(r"\b(empile\w*|stacked)\b", t)
    if re.search(r"\b(aires?|surfaces?|areas?)\b", t):
        return "percent_area" if percent else "stacked_area" if stacked else "area"
    if re.search(r"\b(horizont\w*|hbar)\b", t):
        return "percent_bar" if percent else "stacked_bar" if stacked else "hbar"
    if stacked:
        return "percent_column" if percent else "stacked"
    if re.search(r"\b(camembert|pie|secteurs?|parts?)\b", t):
        return "pie"
    return "line" if re.search(r"\b(courbe|line|evolution)\b", t) else "bar"


def _scoped_rules(state, t: str, a, findings: list[dict], lang: str, more=()) -> dict | None:
    """Rules for a request scoped to the panel's selection that names no range (hints and the fallback only)."""
    from birds.harness.workbook.refs import Area

    g = _scope_region(state, a)
    cols = _scope_cols(g, a)
    pointed = bool(_HERE.search(t) or _CELLS.search(t))
    fn = _calc_fn(t)
    if fn and not _CHART.search(t) and (pointed or len(t.split()) <= 3) and not _FORMULA_AT.search(t):
        # « somme de la sélection », « moyenne de ces cellules », « max ici »: the figure of the selected cells
        return _plan("query", calc={"fn": fn, "range": C.text_of([*more, a])}, chart="none")
    if _SORT_HERE.search(t) and g is not None and cols and (pointed or len(t.split()) <= 3):
        desc = bool(re.search(r"decroissant|desc|du plus grand|plus eleve|largest|highest|descending|z-a", t))
        return _plan("edit", patch={"title": "Tri" if lang != "en" else "Sort", "ops": [
            {"op": "sort_range", "region": g.id, "by": [{"col": cols[0].header, "dir": "desc" if desc else "asc"}]}]})
    look = _style_of(t)
    if look and (pointed or len(t.split()) <= 6) and not re.search(r"\d", t):
        ops = [{"op": "style", "range": x.text(), **look} for x in [*more, a]]
        return _plan("edit", patch={"title": "Mise en forme" if lang != "en" else "Formatting", "ops": ops[:20]})
    if _CLEAR.search(t) and (pointed or len(t.split()) <= 3):
        return _plan("edit", patch={"title": "Effacement" if lang != "en" else "Clear", "ops": [
            {"op": "clear", "range": x.text()} for x in [*more, a]][:20]})
    if _EXPLAIN_HERE.search(t) and not _CHART.search(t):
        return _plan("explain", explain={"range": a.text()}, chart="none")
    if _CHART.search(t) and g is not None and len(cols) >= 2:
        # the labels: the column just before the selection's last block of numbers (« Région, Produit, Qté » → the
        # quantities by product); an Excel chart reads one label column and the series right after it
        k = len(cols)
        while k > 0 and cols[k - 1].type == "number":
            k -= 1
        first, rest = (cols[k - 1], cols[k:]) if 0 < k < len(cols) else (cols[0], cols[1:])
        kind = _chart_kind(t)
        if kind in excel_charts.XY:
            if k >= len(cols) - 1 or (kind == "bubble" and len(cols) - k != 3):
                return None
            first, rest = cols[k], cols[k + 1:]
        elif first.type == "number":
            return None
        nums = [c for c in rest if c.type == "number"]
        if nums and len(nums) == len(rest) and rest[0].c == first.c + 1:
            r0 = g.header if a.r0 <= g.r0 else a.r0  # the header row names the series
            r1 = min(a.r1, g.r1)  # never the total row
            if r1 - r0 >= 1:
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


def rule_plan(state, words: str, findings: list[dict], lang: str = "fr", selection=None, more=()) -> dict | None:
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
    typed = _TYPED_RANGE.search(words or "")
    if typed and _calc_fn(t) and not _WRITE.search(t):
        # « somme de E4:E15 », « average of Ventes!E4:E7, G4:G7 »: the range is typed as in a spreadsheet
        try:
            rng = C.text_of(C.areas_of(state, typed.group(0).replace(";", ","), sheet))
        except C.CalcError:
            rng = ""
        if rng:
            return _plan("query", calc={"fn": _calc_fn(t), "range": rng}, chart="none")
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
    if _TOTAL_ROW.search(t) and g is not None and not g.total_row and not tb:
        from birds.harness.workbook.refs import Area

        r = g.r1 + 1
        rate = lambda c: re.search(r"\b(prix|price|tarif|taux|rate|pourcentage|percent|unitaire|unit)\b", plain(c.header))  # noqa: E731
        nums = [c for c in g.columns if c.type == "number" and not rate(c)]
        if nums:
            first = g.columns[0]
            if first.type != "number":
                ops.append({"op": "set_values", "range": Area(g.sheet, r, first.c, r, first.c).text(), "values": [["Total"]]})
            for c in nums[:12]:
                ops.append({"op": "set_formula", "range": Area(g.sheet, r, c.c, r, c.c).text(),
                            "formula": f"=SUM({c.letter}{g.r0}:{c.letter}{g.r1})", "fill": "none"})  # fmt: skip
            title = title or ("Ligne de total" if lang != "en" else "Total row")
    cf = _COND.search(t)
    if cf and g is not None:
        reg, ci = _named_column(state, t, words)
        num = re.sub(r"\s", "", cf.group("n")).replace(",", ".")
        if ci is not None and ci.type == "number" and re.fullmatch(r"\d+(\.\d+)?", num):
            below = bool(re.search(r"inferieur|moins de|en dessous|below|under|less|<", cf.group("cmp")))
            fill = {"rouge": "bad", "red": "bad", "vert": "good", "green": "good"}.get(cf.group("color"), "neutral")
            ops.append({"op": "cond_format", "range": _col_range(reg, ci), "rule": "lt" if below else "gt",
                        "value": float(num) if "." in num else int(num), "fill": fill})  # fmt: skip
    fa = _FORMULA_AT.search(t)
    fn_asked = _calc_fn(t)
    if fa and fn_asked and g is not None and re.search(r"\b(ecris|ecrire|mets?|mettre|ajoute[rz]?|inscris|write|put|add|"
                                                       r"insere[rz]?|insert)\b", t) and scope is None:  # fmt: skip
        from birds.harness.workbook.refs import quote_sheet

        reg, ci = _named_column(state, t, words)
        if ci is not None and ci.type == "number":
            ops.append({"op": "set_formula", "range": f"{quote_sheet(reg.sheet)}!{fa.group(1).upper()}",
                        "formula": f"={EXCEL_FN[fn_asked]}({ci.letter}{reg.r0}:{ci.letter}{reg.r1})", "fill": "none"})
            title = title or ("Formule" if lang != "en" else "Formula")
    ac = _ADD_COL.search(t)
    if ac and g is not None:
        raw = re.search(r"(?:=|:|qui vaut|égale à|equal to)\s*(.+)$", words or "", re.I)
        name_raw = re.search(r"(?:colonne|column)\s+[«\"']?\s*([\wÀ-ÿ' ]{1,40}?)\s*[»\"']?\s*(?:=|:|qui vaut|égale à|equal to)",
                             words or "", re.I)  # fmt: skip
        if raw and name_raw:
            f = _header_formula(_arith_words(raw.group(1)), g)
            if f:
                ops.append({"op": "add_column", "region": g.id, "header": name_raw.group(1).strip()[:40], "formula": f})
    if ops:
        return _plan("edit", patch={"title": title or "Modifications", "ops": ops[:20]})
    if scope is not None:
        scoped = _scoped_rules(state, t, scope, findings, lang, more)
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
    if kw.get("calc"):
        out["calc"] = kw["calc"]  # one figure of a range, computed by the harness (calc.run)
    if kw.get("nofix"):
        out["nofix"] = kw["nofix"]  # a fix asked on the selection, with nothing fixable in it: nothing changes
    return out


# ---------------------------------------------------------------- the decision


MAX_ROUNDS = 3  # a reading, a plan, one correction (TODO(model registry): per-model, with BUDGET_S)


def look_turns(state, ask: dict, lang: str = "fr") -> list[dict]:
    """The two messages a reading adds to the planner's conversation: the model's look request, then what Bird read
    and the request for the plan. The same text at inference (``decide``) and in the training examples
    (``birds.synth.work_v2.gen_workbook_look``)."""
    en = lang == "en"
    seen = LK.report(LK.run(state, ask, _default_sheet(state)), lang)
    return [{"role": "assistant", "content": _dump({"intent": "none", "look": ask})},
            {"role": "user", "content": ("Read by Bird:\n" if en else "Lu par Bird :\n") + seen + "\n" + (
                "Now answer with the plan (no look)." if en else "Réponds maintenant avec le plan (sans look).")}]


def decide(llm, tok, state, words: str, findings: list[dict], *, lang: str = "fr", mode: str = "hybrid",
           structured: str = "", budget: float = BUDGET_S, cache_salt: str | None = None, frame=None,
           history=None, selection=None, more=(), agent: bool = False) -> Planned:  # fmt: skip
    """One planner call. Never raises: any failure gives the rules' plan with ``source == "fallback"``.
    ``selection``: the range selected in the workbook's Bird panel (validated here, ignored when invalid).
    ``agent``: the model's chat turn is an agent loop (hooks.agent_profile): formulas in A1 in the map, the «
    agent » intent offered (plan {"intent": "agent"}), and a patch that does not apply never stands."""
    from birds.harness.workbook.model import map_text

    scope = scope_of(state, selection)
    more = [a for a in more if a is not None] if scope is not None else []
    base = rule_plan(state, words, findings, lang, selection=scope, more=more)
    base_checked = None
    if base is not None:
        base_checked, why = check(state, base)
        if why:
            log.info("rule plan refused: %s", why)
        elif base.get("nofix"):
            base_checked["nofix"] = base["nofix"]  # « rien à corriger dans la sélection »: kept past the schema
    meta: dict = {"mode": mode, "structured": structured or "prompt", "hint": bool(base),
                  **({"scoped": True} if scope is not None else {})}  # fmt: skip
    # An unambiguous single request has an exact formula. Keep compound
    # instructions, scoped edits and ambiguous multi-table files with the planner.
    simple_total = re.fullmatch(
        r"(?:ajoute[rz]?(?: au tableau)? (?:une |la )?ligne (?:de |des )?tota(?:l|ux)(?: au tableau)?"
        r"|add (?:a )?totals? row(?: to the table)?)[.! ]*", _words(words))
    if (simple_total and scope is None and base_checked and base_checked.get("intent") == "edit"
            and len(state.map.all_regions()) == 1 and len(state.book.sheets) == 1):
        region = state.map.main_region()
        if (region.r1 == state.book.sheets[0].max_row and len(region.columns) <= 12
                and all(o["op"] in ("set_formula", "set_values") for o in base_checked["patch"]["ops"])):
            return Planned(base_checked, "rules", meta)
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
    msgs = messages(map_text(state.map, findings, lang, a1=agent), words, hints=hint, lang=lang, columns=columns,
                    previous=previous, agent=agent,
                    selection=selection_line(state, scope, more, lang) if scope is not None else "")  # fmt: skip
    budget = _env_number("BIRD_WORKBOOK_PLAN_S", budget)
    max_tokens = int(_env_number("BIRD_WORKBOOK_PLAN_TOKENS", MAX_TOKENS * (2 if agent else 1)))
    t0 = time.monotonic()
    en = lang == "en"
    # read -> plan -> check: the model may ask to read first (``look``), and a plan the harness cannot run goes back
    # to it once with the reason (the refused formula, the unknown range). At most MAX_ROUNDS calls, each with the
    # planner's budget (a plan that needs neither is still one call); the rules stand in when none is usable.
    looked = refused = False
    for round_no in range(MAX_ROUNDS):
        prompt = render_prompt(tok, msgs, [], False)
        prompt = prompt if structured else prompt + PREFIX
        extra = {"temperature": 0, **structured_extra(structured, schema(state, findings, frame,
                                                                         with_look=not looked, agent=agent))}  # fmt: skip
        if cache_salt:
            extra["cache_salt"] = cache_salt
        try:
            # each round has the planner's budget: a reading or a correction is one more short call
            out = llm.generate(prompt, max_tokens, STOP, deadline=time.monotonic() + budget, extra=extra)
        except Exception as e:  # noqa: BLE001 - an endpoint error: the turn goes on with the rules
            meta.update({"fallback": meta.get("refused") or getattr(e, "kind", type(e).__name__),
                         "seconds": round(time.monotonic() - t0, 3), **({"invalid": True} if refused else {})})
            return Planned(base_checked, "fallback", meta)
        meta["seconds"] = round(time.monotonic() - t0, 3)
        meta["rounds"] = round_no + 1
        try:
            obj = parse_raw(out.get("text") or "", "" if structured else PREFIX)
        except ValueError:
            meta.update({"fallback": "invalid_json", "invalid": True})
            return Planned(base_checked, "fallback", meta)
        ask = LK.valid(obj.get("look")) if isinstance(obj, dict) and not looked else None
        if ask is not None:
            looked = True
            meta["look"] = ask
            msgs = [*msgs, *look_turns(state, ask, lang)]
            continue
        if agent and isinstance(obj, dict) and obj.get("intent") == AGENT:
            meta["model"] = {"intent": AGENT}
            return Planned({"intent": AGENT}, "model", meta)
        if a1_formulas(state, obj):
            meta["r1c1"] = True  # the model wrote R1C1: rewritten in A1 for the target cell
        plan, why = check(state, obj)
        if not why:
            why = dry_run(state, plan)
            if why and refused and not agent:
                why = ""  # as before: ``ops.apply`` refuses it and the card says why
        if why:
            fixed = repair(obj)
            plan, why2 = check(state, fixed) if fixed else (None, why)
            if not why2:
                why2 = dry_run(state, plan)
            if why2 and not refused:
                refused = True
                meta["refused"] = why[:200]
                msgs = [*msgs, {"role": "assistant", "content": _dump(obj)[:1500]},
                        {"role": "user", "content": ((f"Bird could not run this plan: {why[:300]}. Correct it and answer "
                                                      "again with a plan the workbook accepts.") if en else
                                                     (f"Bird n'a pas pu exécuter ce plan : {why[:300]}. Corrige-le et "
                                                      "réponds de nouveau avec un plan que le classeur accepte."))}]
                continue
            if why2:
                meta.update({"fallback": why, "invalid": True})
                return Planned(base_checked, "fallback", meta)
            meta["repaired"] = True
        meta["model"] = {"intent": plan["intent"]}
        return Planned(plan, "model", meta)
    meta.update({"fallback": meta.get("refused") or "no plan after reading", "invalid": True})
    return Planned(base_checked, "fallback", meta)


__all__ = [
    "EXAMPLES", "INTENTS", "MAX_ROUNDS", "Planned", "check", "decide", "look_turns", "messages", "points_at_selection", "repair", "rule_plan", "schema", "scope_more",
           "scope_of", "selection_line"]
