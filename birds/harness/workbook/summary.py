"""The change summary of a version (« 12 formules corrigées dans Ventes!F4:F15 ») and the next steps (2-3 chips),
written from the facts of the applied ops and from the audit — never from the model's prose."""

from __future__ import annotations

import re
from collections import defaultdict

from birds.harness.workbook import audit as A
from birds.harness.workbook.formula import to_display
from birds.harness.workbook.funcs_fr import fr_name

FORMATS = {
    "fr": {"currency_eur": "Format monétaire (€)", "number_2": "Format nombre à 2 décimales", "integer": "Format entier",
           "thousands": "Séparateur de milliers", "percent_1": "Format pourcentage", "percent": "Format pourcentage",
           "date_fr": "Format date (jj/mm/aaaa)", "date_iso": "Format date ISO (aaaa-mm-jj)", "text": "Format texte",
           "custom": "Format personnalisé"},
    "en": {"currency_eur": "Currency format (€)", "number_2": "Number format with 2 decimals",
           "integer": "Integer format", "thousands": "Thousands separator", "percent_1": "Percent format",
           "percent": "Percent format", "date_fr": "Date format (dd/mm/yyyy)", "date_iso": "ISO date format",
           "text": "Text format", "custom": "Custom format"},
}  # fmt: skip
RULES = {"gt": ">", "lt": "<", "ge": "≥", "le": "≤", "eq": "=", "between": "entre", "top_n": "top",
         "bottom_n": "bottom", "duplicate": "doublons", "data_bar": "barres", "color_scale": "échelle de couleurs"}  # fmt: skip
FORMULA_CODES = {"INCONS", "ERR", "HARDCODE", "LOOKUP_IDX", "LOOKUP_APPROX", "SHORT"}


def _join_ranges(ranges: list[str]) -> str:
    """« Ventes!F9 », « Ventes!F10 », « Ventes!H4:H6 » → « Ventes!F9:F10,H4:H6 » (one sheet named once)."""
    from birds.harness.workbook.refs import compress, parse_area, split_sheet

    by: dict = defaultdict(list)
    for r in ranges:
        sh, ref = split_sheet(r)
        for part in ref.split(","):
            part = part.strip().rstrip("…")
            if not part:
                continue
            try:
                a = parse_area(part)
            except ValueError:
                continue
            if a.size <= 5000:
                by[sh] += list(a.cells())
    return " ; ".join(compress(cells, sh, 5) for sh, cells in by.items())


def lines(facts: list[dict], lang: str = "fr") -> list[str]:
    fr = lang != "en"
    out: list[str] = []
    fixed_formulas = [f for f in facts if f.get("kind") == "fixed" and f.get("code") in FORMULA_CODES]
    if fixed_formulas:
        n = sum(f.get("n", 1) for f in fixed_formulas)
        rng = _join_ranges([f["range"] for f in fixed_formulas])
        out.append(f"{n} formule{'s' if n > 1 else ''} corrigée{'s' if n > 1 else ''} dans {rng}" if fr else
                    f"{n} formula{'s' if n > 1 else ''} fixed in {rng}")  # fmt: skip
    drift = [f for f in facts if f.get("kind") == "fixed" and f.get("code") == "ABS"]
    if drift:
        n = sum(f.get("n", 1) for f in drift)
        rng = _join_ranges([f["range"] for f in drift])
        out.append(f"Référence rendue absolue dans {n} formule{'s' if n > 1 else ''} ({rng})" if fr else
                    f"Reference made absolute in {n} formula{'s' if n > 1 else ''} ({rng})")  # fmt: skip
    textnum = [f for f in facts if f.get("kind") == "clean" and f.get("code") == "TEXTNUM"]
    if textnum:
        n = sum(f.get("n", 1) for f in textnum)
        rng = _join_ranges([f["range"] for f in textnum])
        out.append(f"{n} valeur{'s' if n > 1 else ''} convertie{'s' if n > 1 else ''} du texte en nombre ou date "
                    f"({rng})" if fr else f"{n} value{'s' if n > 1 else ''} converted from text to number or date "
                    f"({rng})")  # fmt: skip
    for f in facts:
        k = f.get("kind")
        if (k == "fixed" and f.get("code") in FORMULA_CODES | {"ABS"}) or (k == "clean" and f.get("code") == "TEXTNUM"):
            continue
        line = _line(f, fr, lang)
        if line and line not in out:
            out.append(line)
    return out[:8]


def _line(f: dict, fr: bool, lang: str) -> str:
    k = f.get("kind") or f.get("op")
    n = f.get("n", 0)
    rng = f.get("range", "")
    if k == "formulas_written":
        formula = to_display(f.get("formula") or "", lang)
        return (f"Formule {formula} écrite dans {rng} ({n} cellule{'s' if n > 1 else ''})" if fr else
                f"Formula {formula} written in {rng} ({n} cell{'s' if n > 1 else ''})")  # fmt: skip
    if k == "number_format":
        return f"{FORMATS['fr' if fr else 'en'].get(f.get('format'), f.get('format'))} " + (
            f"appliqué à {rng}" if fr else f"applied to {rng}")  # fmt: skip
    if k == "style":
        bits = []
        if f.get("bold"):
            bits.append("gras" if fr else "bold")
        if f.get("clear"):
            bits.append("mise en forme effacée" if fr else "formatting cleared")
        if f.get("bold") is False:
            bits.append("sans gras" if fr else "not bold")
        if "italic" in f:
            bits.append(("italique" if fr else "italic") if f["italic"] else ("sans italique" if fr else "not italic"))
        if "underline" in f:
            bits.append(("souligné" if fr else "underlined") if f["underline"] else
                        ("sans soulignement" if fr else "not underlined"))  # fmt: skip
        if f.get("color"):
            bits.append(("couleur du texte automatique" if fr else "automatic text colour") if f["color"] == "auto"
                        else (f"texte #{f['color']}" if fr else f"text #{f['color']}"))  # fmt: skip
        if f.get("fill") == "header":
            bits.append("fond d'en-tête" if fr else "header fill")
        elif f.get("fill") == "accent":
            bits.append("fond d'accent" if fr else "accent fill")
        elif f.get("fill") == "none":
            bits.append("sans fond" if fr else "no fill")
        elif f.get("fill"):
            bits.append(f"fond #{f['fill']}" if fr else f"fill #{f['fill']}")
        if f.get("align"):
            names = {"left": ("aligné à gauche", "left-aligned"), "center": ("centré", "centred"),
                     "right": ("aligné à droite", "right-aligned"), "general": ("alignement standard", "default alignment")}
            bits.append(names[f["align"]][0 if fr else 1])
        if "wrap" in f:
            bits.append(("renvoi à la ligne" if fr else "wrap text") if f["wrap"] else
                        ("sans renvoi à la ligne" if fr else "no wrap"))  # fmt: skip
        return (f"Mise en forme de {rng}" if fr else f"Formatting of {rng}") + (f" ({', '.join(bits)})" if bits else "")
    if k == "col_width":
        return (f"Largeur des colonnes {f['cols']} ajustée" if fr else f"Width of columns {f['cols']} adjusted")
    if k == "freeze":
        row = f.get("row", 0)
        if row <= 0:
            return "Volets libérés" if fr else "Panes unfrozen"
        return (f"Volets figés sous la ligne {row}" if fr else f"Panes frozen below row {row}")
    if k == "table":
        return (f"Plage {rng} convertie en tableau Excel « {f['name']} »" if fr else
                f"Range {rng} converted to Excel table '{f['name']}'")  # fmt: skip
    if k == "cond_format":
        rule = RULES.get(f.get("rule"), f.get("rule"))
        val = f" {f['value']}" if f.get("value") is not None else ""
        return (f"Mise en forme conditionnelle sur {rng} ({rule}{val})" if fr else
                f"Conditional formatting on {rng} ({f.get('rule')}{val})")  # fmt: skip
    if k == "validation":
        return (f"Liste déroulante ({n} choix) sur {rng}" if fr else f"Drop-down list ({n} items) on {rng}")
    if k in ("insert_rows", "delete_rows", "insert_cols", "delete_cols"):
        what = ("ligne" if "rows" in k else "colonne") if fr else ("row" if "rows" in k else "column")
        verb = ("insérée" if k.startswith("insert") else "supprimée") if fr else (
            "inserted" if k.startswith("insert") else "deleted")  # fmt: skip
        pl = "s" if n > 1 else ""
        return (f"{n} {what}{pl} {verb}{pl} en {f['sheet']}!{f['at']}" if fr else
                f"{n} {what}{pl} {verb} at {f['sheet']}!{f['at']}")  # fmt: skip
    if k == "add_column" or k == "merge_columns":
        extra = ""
        if f.get("formula"):
            extra = f" ({to_display(f['formula'], lang)})"
        return (f"Colonne « {f['header']} » ajoutée en {f['col']}{extra}" if fr else
                f"Column '{f['header']}' added in {f['col']}{extra}")  # fmt: skip
    if k == "clean" or (k == "fixed" and f.get("code") == "TEXTNUM"):
        if k == "fixed":
            return (f"{n} cellule{'s' if n > 1 else ''} convertie{'s' if n > 1 else ''} (texte → nombre ou date) en {rng}"
                    if fr else f"{n} cell{'s' if n > 1 else ''} converted (text → number or date) in {rng}")  # fmt: skip
        if not n:
            return ""  # a range of a scoped clean with nothing to do: the other lines say what changed
        return (f"{n} cellule{'s' if n > 1 else ''} nettoyée{'s' if n > 1 else ''} dans {rng}" if fr else
                f"{n} cell{'s' if n > 1 else ''} cleaned in {rng}")  # fmt: skip
    if k == "dedupe" or (k == "fixed" and f.get("code") == "DUP"):
        keys = ", ".join(f.get("keys") or [])
        if not n:
            return "Aucun doublon trouvé" if fr else "No duplicate found"
        return (f"{n} doublon{'s' if n > 1 else ''} supprimé{'s' if n > 1 else ''} (clés : {keys})" if fr else
                f"{n} duplicate{'s' if n > 1 else ''} removed (keys: {keys})")  # fmt: skip
    if k == "sort":
        cols = ", ".join(f"{c} ({'décroissant' if d else 'croissant'})" if fr else f"{c} ({'descending' if d else 'ascending'})"
                         for c, d in zip(f.get("by") or [], f.get("desc") or [], strict=False))  # fmt: skip
        return (f"{rng} trié par {cols}" if fr else f"{rng} sorted by {cols}")
    if k == "split":
        return (f"Colonne {f['col']} scindée en {', '.join(f['into'])}" if fr else
                f"Column {f['col']} split into {', '.join(f['into'])}")  # fmt: skip
    if k == "fill_blanks":
        return (f"{n} cellule{'s' if n > 1 else ''} vide{'s' if n > 1 else ''} remplie{'s' if n > 1 else ''} dans {rng}"
                if fr else f"{n} blank cell{'s' if n > 1 else ''} filled in {rng}")  # fmt: skip
    if k == "add_sheet":
        return (f"Feuille « {f['name']} » ajoutée" if fr else f"Sheet '{f['name']}' added")
    if k == "rename_sheet":
        return (f"Feuille « {f['name']} » renommée « {f['new_name']} »" if fr else
                f"Sheet '{f['name']}' renamed '{f['new_name']}'")  # fmt: skip
    if k == "delete_sheet":
        return (f"Feuille « {f['name']} » supprimée" if fr else f"Sheet '{f['name']}' deleted")
    if k == "write_query":
        fn = f.get("fn")
        how = ((f" (formules {fr_name(fn)})" if fr else f" ({fn} formulas)") if fn and f.get("formulas") else
               (" (valeurs)" if fr else " (values)"))  # fmt: skip
        if f.get("created"):
            return (f"Feuille « {f['sheet']} » ajoutée : {f.get('title')}{how}" if fr else
                    f"Sheet '{f['sheet']}' added: {f.get('title')}{how}")  # fmt: skip
        return (f"{f.get('title')} écrit en {rng}{how}" if fr else f"{f.get('title')} written in {rng}{how}")
    if k == "chart":
        t = f" « {f['title']} »" if f.get("title") else ""
        return (f"Graphique{t} ajouté sur {f['sheet']}!{f['at']}" if fr else f"Chart{t} added on {f['sheet']}!{f['at']}")
    if k == "move_chart":
        return (f"Graphique déplacé de {f['from']} à {f['at']} sur {f['sheet']}" if fr else
                f"Chart moved from {f['from']} to {f['at']} on {f['sheet']}")
    if k == "named_range":
        return (f"Nom « {f['name']} » = {f['ref']}" if fr else f"Name '{f['name']}' = {f['ref']}")
    if k == "lookup_replaced":
        to = f.get("to")
        new = ("RECHERCHEX" if to == "xlookup" else "INDEX/EQUIV") if fr else ("XLOOKUP" if to == "xlookup" else "INDEX/MATCH")
        same = f.get("same", 0)
        return (f"RECHERCHEV remplacée par {new} dans {rng} (mêmes résultats sur {same} cellule{'s' if same > 1 else ''})"
                if fr else f"VLOOKUP replaced by {new} in {rng} (same results on {same} cell{'s' if same > 1 else ''})")  # fmt: skip
    if k in ("set_values", "clear") or f.get("op") in ("set_values", "clear"):
        return (f"{n} cellule{'s' if n > 1 else ''} modifiée{'s' if n > 1 else ''} dans {rng}" if fr else
                f"{n} cell{'s' if n > 1 else ''} changed in {rng}")  # fmt: skip
    return ""


def title_of(facts: list[dict], lang: str = "fr") -> str:
    ls = lines(facts, lang)
    return (ls[0] if ls else ("Modification" if lang != "en" else "Change"))[:80]


# ---------------------------------------------------------------- next steps


def next_steps(state, facts: list[dict], findings: list[dict], lang: str = "fr", *, asked: str = "") -> list[dict]:
    """2-3 concrete chips: what is left to fix, then improvements possible but not done yet. Each is the exact prompt
    sent on click (the rules of planner.py understand every one of them)."""
    fr = lang != "en"
    out: list[str] = []
    done = {f.get("kind") for f in facts}
    fixable = [f for f in findings if f["fixable"] and f["code"] != "DUP"]
    if fixable:
        if len(fixable) == 1:
            f = fixable[0]
            out.append(f"Corriger {f['range']}" if fr else f"Fix {f['range']}")
        else:
            out.append(f"Corriger les {len(fixable)} points restants" if fr else f"Fix the {len(fixable)} remaining issues")
    if any(f["code"] == "DUP" for f in findings):
        out.append("Supprimer les doublons" if fr else "Remove the duplicates")
    m = state.map
    g = m.main_region()
    book = state.book
    if g is not None:
        sheet = book.sheet(g.sheet)
        nums = [c for c in g.columns if c.type == "number"]
        cats = [c for c in g.columns if c.type == "category"]
        dates = [c for c in g.columns if c.type == "date"]
        money = [c for c in nums if c.unit == "€" or re.search(r"\b(ca|montant|prix|total|chiffre|revenue|amount)\b",
                                                               c.header.lower())]  # fmt: skip
        has_vlookup = any(isinstance(v, str) and "VLOOKUP(" in v.upper() for s in book.sheets for v in s.cells.values())
        if has_vlookup and "lookup_replaced" not in done:
            out.append("Remplacer les RECHERCHEV par des RECHERCHEX" if fr else "Replace the VLOOKUPs with XLOOKUPs")
        if not g.table and "table" not in done:
            out.append(f"Convertir {g.sheet} en tableau Excel" if fr else f"Convert {g.sheet} to an Excel table")
        if (not sheet.freeze or sheet.freeze == "A1") and "freeze" not in done:
            out.append("Figer la ligne d'en-tête" if fr else "Freeze the header row")
        unformatted = [c for c in money if "€" not in (c.fmt or "")]
        if unformatted and "number_format" not in done:
            c = unformatted[0]
            out.append(f"Mettre {c.header} en format monétaire" if fr else f"Format {c.header} as currency")
        if cats and nums and "write_query" not in done:
            measure = (money or nums)[-1].header
            out.append(f"Ajouter un total de {measure} par {cats[0].header}" if fr else
                       f"Add a total of {measure} by {cats[0].header}")  # fmt: skip
        if dates and nums and "chart" not in done:
            measure = (money or nums)[-1].header
            out.append(f"Graphique du {measure} par mois" if fr else f"Chart of {measure} by month")
    seen = set()
    chips = []
    for x in out:
        if x.lower() in seen or x.lower() == (asked or "").strip().lower():
            continue
        seen.add(x.lower())
        chips.append({"label": x, "ask": x})
    return chips[:3]


def audit_line(findings: list[dict], lang: str = "fr") -> str:
    return A.summary_line(findings, lang)


__all__ = ["audit_line", "lines", "next_steps", "title_of"]
