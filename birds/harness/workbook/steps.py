"""« Voir Bird agir » (docs/ROADMAP.md, editor-actions E1): each op a patch applied becomes one step the page replays,
the « Bird » cursor gliding to its cells, the cells changing, then the next one (sheet-assist.js, bird-cursor.js).

A step is built from the op's FACT only (``ops.apply``), never from the model's text: the target is the area the op
touched (a bounded A1 range on one sheet, so the grid can find it), the label is a template per fact kind, in French
and in English (« met en gras A1:F1 » / « bolds A1:F1 »). The page writes « Bird met en gras A1:F1… » in its live line.
"""

from __future__ import annotations

from birds.harness.workbook.refs import MAX_COL, MAX_ROW, Area, RefError, col_index, col_letter, parse_area, split_sheet

MAX_STEPS = 24  # a batch is at most 20 ops (ops.MAX_OPS); an audit « fix » expands to more: the page replays 24 at most

# one template per fact kind: (fr, en); {t} is the target (« B2:B14 »), the other fields come from the fact
LABELS: dict[str, tuple[str, str]] = {
    "formulas_written": ("écrit une formule dans {t}", "writes a formula in {t}"),
    "fixed": ("corrige {t}", "fixes {t}"),
    "lookup_replaced": ("remplace les RECHERCHEV de {t}", "replaces the VLOOKUPs in {t}"),
    "number_format": ("met en forme les nombres de {t}", "formats the numbers of {t}"),
    "style": ("met en forme {t}", "formats {t}"),
    "style_bold": ("met en gras {t}", "bolds {t}"),
    "style_fill": ("colore {t}", "colours {t}"),
    "col_width": ("ajuste la largeur des colonnes {cols}", "adjusts the width of columns {cols}"),
    "freeze": ("fige les volets en {t}", "freezes the panes at {t}"),
    "unfreeze": ("libère les volets", "unfreezes the panes"),
    "table": ("convertit {t} en tableau", "converts {t} to a table"),
    "cond_format": ("ajoute une mise en forme conditionnelle sur {t}", "adds conditional formatting on {t}"),
    "validation": ("ajoute une liste déroulante sur {t}", "adds a drop-down list on {t}"),
    "insert_rows": ("insère {n} ligne(s) en {at}", "inserts {n} row(s) at {at}"),
    "delete_rows": ("supprime {n} ligne(s) en {at}", "deletes {n} row(s) at {at}"),
    "insert_cols": ("insère {n} colonne(s) en {at}", "inserts {n} column(s) at {at}"),
    "delete_cols": ("supprime {n} colonne(s) en {at}", "deletes {n} column(s) at {at}"),
    "add_column": ("ajoute la colonne « {header} » en {col}", "adds the column '{header}' in {col}"),
    "merge_columns": ("fusionne les colonnes en « {header} »", "merges the columns into '{header}'"),
    "clean": ("nettoie {t}", "cleans {t}"),
    "dedupe": ("supprime les doublons de {t}", "removes the duplicates of {t}"),
    "sort": ("trie {t}", "sorts {t}"),
    "split": ("scinde la colonne {col}", "splits column {col}"),
    "fill_blanks": ("remplit les cellules vides de {t}", "fills the blank cells of {t}"),
    "add_sheet": ("ajoute la feuille « {name} »", "adds the sheet '{name}'"),
    "rename_sheet": ("renomme la feuille « {name} » en « {new_name} »", "renames the sheet '{name}' to '{new_name}'"),
    "delete_sheet": ("supprime la feuille « {name} »", "deletes the sheet '{name}'"),
    "write_query": ("écrit le résultat en {t}", "writes the result in {t}"),
    "chart": ("ajoute un graphique en {t}", "adds a chart at {t}"),
    "move_chart": ("déplace le graphique en {t}", "moves the chart to {t}"),
    "named_range": ("nomme {ref} « {name} »", "names {ref} '{name}'"),
    "set_values": ("modifie {t}", "edits {t}"),
    "clear": ("efface {t}", "clears {t}"),
}
OTHER = ("modifie {t}", "edits {t}")


def _bounded(state, a: Area) -> Area:
    """A whole column or row (« C:C », « 3:5 ») cut to the sheet's used size: the grid draws what exists."""
    rows, cols = (1, 1)
    try:
        rows, cols = state.book.bounds(a.sheet)
    except Exception:  # noqa: BLE001 - a sheet deleted by the op itself: the area as it is
        pass
    r1 = max(a.r0, min(a.r1, max(rows, 1))) if a.r1 >= MAX_ROW else a.r1
    c1 = max(a.c0, min(a.c1, max(cols, 1))) if a.c1 >= MAX_COL else a.c1
    return Area(a.sheet, a.r0, a.c0, r1, c1)


def _area(state, text: str, sheet: str | None = None) -> Area | None:
    """The bounding box of « Ventes!F9,F12:F13 » (one sheet), or None when it is not a reference."""
    sh, ref = split_sheet(str(text or ""))
    sh = sh or sheet
    parts = [p.strip().rstrip("…") for p in ref.split(",") if p.strip().rstrip("…")]
    areas = []
    for p in parts[:40]:
        try:
            areas.append(parse_area(p, sh))
        except (RefError, ValueError):
            continue
    if not areas or not sh:
        return None
    box = Area(sh, min(x.r0 for x in areas), min(x.c0 for x in areas), max(x.r1 for x in areas),
               max(x.c1 for x in areas))  # fmt: skip
    return _bounded(state, box)


def target_of(state, fact: dict) -> dict | None:
    """Where the op of ``fact`` acted, as {"sheet", "ref"} (« B2:B14 », bounded), or None (a sheet deleted)."""
    k = fact.get("kind") or fact.get("op")
    sheet = fact.get("sheet")
    a: Area | None = None
    if k == "col_width" and sheet and fact.get("cols"):
        c0, _, c1 = str(fact["cols"]).partition(":")
        try:
            a = _bounded(state, Area(sheet, 1, col_index(c0), MAX_ROW, col_index(c1 or c0)))
        except (RefError, ValueError):
            a = None
    elif k == "freeze" and sheet:
        a = _area(state, fact.get("cell") or "A1", sheet)
    elif k in ("insert_rows", "delete_rows", "insert_cols", "delete_cols") and sheet:
        n = max(1, int(fact.get("n") or 1))
        at = str(fact.get("at") or "1")
        try:
            if "rows" in k:
                r = int(at)
                a = _bounded(state, Area(sheet, r, 1, r + (n - 1 if k.startswith("insert") else 0), MAX_COL))
            else:
                c = col_index(at)
                a = _bounded(state, Area(sheet, 1, c, MAX_ROW, c + (n - 1 if k.startswith("insert") else 0)))
        except (RefError, ValueError):
            a = None
    elif k == "split" and sheet and fact.get("col"):
        a = _area(state, f"{fact['col']}:{fact['col']}", sheet)
    elif k == "add_sheet":
        a = Area(str(fact.get("name")), 1, 1, 1, 1)
    elif k == "rename_sheet":
        a = Area(str(fact.get("new_name")), 1, 1, 1, 1)
    elif k in ("chart", "move_chart") and sheet:
        a = _area(state, fact.get("at") or "A1", sheet)
    elif k == "named_range":
        a = _area(state, fact.get("ref") or "")
    elif fact.get("range"):
        a = _area(state, fact["range"], sheet)
    if a is None or not a.sheet:
        return None
    ref = f"{col_letter(a.c0)}{a.r0}" + ("" if (a.r0, a.c0) == (a.r1, a.c1) else f":{col_letter(a.c1)}{a.r1}")
    return {"sheet": a.sheet, "ref": ref}


def _key(fact: dict) -> str:
    k = fact.get("kind") or fact.get("op") or ""
    if k == "style":
        others = {"italic", "underline", "color", "align", "wrap", "clear"} & set(fact)
        if fact.get("bold") and not fact.get("fill") and not others:
            return "style_bold"
        if fact.get("fill") and fact.get("fill") != "none" and not fact.get("bold") and not others:
            return "style_fill"
    if k == "freeze" and not fact.get("row"):
        return "unfreeze"
    if k == "fixed" and fact.get("code") == "DUP":
        return "dedupe"
    if k in LABELS:
        return k
    return fact.get("op") if fact.get("op") in LABELS else ""


def label_of(fact: dict, lang: str = "fr") -> str:
    """The step's words, from its fact (« met en gras A1:F1 »): a template, never the model's text."""
    tpl = LABELS.get(_key(fact), OTHER)[1 if lang == "en" else 0]
    tgt = fact.get("target") or {}
    fields = {"t": tgt.get("ref") or str(fact.get("range") or "").split("!")[-1] or "…", "n": fact.get("n", 1),
              "at": fact.get("at", ""), "cols": fact.get("cols", ""), "col": fact.get("col", ""),
              "header": str(fact.get("header") or "")[:40], "name": str(fact.get("name") or "")[:40],
              "new_name": str(fact.get("new_name") or "")[:40], "ref": fact.get("ref", "")}  # fmt: skip
    return tpl.format(**fields)


def of(facts: list[dict], lang: str = "fr") -> list[dict]:
    """The steps the page replays, one per fact (at most MAX_STEPS): {n, of, op, kind, sheet, ref, label}."""
    shown = [f for f in facts if isinstance(f, dict)][:MAX_STEPS]
    out = []
    for i, f in enumerate(shown):
        tgt = f.get("target") or {}
        out.append({"n": i + 1, "of": len(shown), "op": f.get("op") or "", "kind": _key(f) or f.get("kind") or "",
                    "sheet": tgt.get("sheet"), "ref": tgt.get("ref"), "label": label_of(f, lang)})  # fmt: skip
    return out


__all__ = ["LABELS", "MAX_STEPS", "label_of", "of", "target_of"]
