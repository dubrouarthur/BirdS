"""Training examples of the workbook planner (birds/harness/workbook/planner.py): (workbook map, request) → the
planner's JSON line, about 150 French and 150 English, on the fixture workbooks. 40 % edits, 25 % queries, 15 %
audits and fixes, 10 % explanations and formula help, 10 % « none » — lookalikes included (« mets en gras » with and
without the table's words, « compte les lignes » vs « compte les mots »).

Every target is checked by the planner's own validation (``planner.check``) on the workbook it was written for: an
example the harness could not run is never written. Built from the fixtures, deterministic (``seed``).
"""

from __future__ import annotations

import json
import random
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = ROOT / "tests" / "fixtures" / "data"

# (fr, en, builder(state, g) -> target dict | None)
_EDIT = [
    ("corrige les formules", "fix the formulas", "fix_all"),
    ("répare les erreurs du classeur", "repair the workbook's errors", "fix_all"),
    ("mets la colonne {money} en euros", "format {money} as euros", "money"),
    ("fige la ligne d'en-tête", "freeze the header row", "freeze"),
    ("supprime les doublons", "remove the duplicate rows", "dedupe"),
    ("transforme la plage en tableau Excel", "turn the range into an Excel table", "table"),
    ("trie le tableau par {money} décroissant", "sort the table by {money}, largest first", "sort"),
    ("mets l'en-tête en gras avec un fond", "make the header bold with a fill", "bold"),
    ("ajuste la largeur des colonnes", "autofit the column widths", "width"),
    ("fais un total de {money} par {cat} dans une nouvelle feuille", "add a total of {money} by {cat} on a new sheet", "total"),
    ("colore en rouge les {money} au-dessus de {big}", "highlight in red the {money} above {big}", "cf"),
    ("ajoute une liste déroulante sur la colonne {cat}", "add a drop-down list on the {cat} column", "list"),
]  # fmt: skip
_QUERY = [
    ("quel est le {money} par {cat} ?", "what is the {money} by {cat}?", "plain"),
    ("top 5 des {cat} par {money}", "top 5 {cat} by {money}", "plain"),
    ("combien de lignes pour chaque {cat} ?", "how many rows for each {cat}?", "count"),
    ("{money} moyen par {cat}, du plus grand au plus petit", "average {money} by {cat}, largest first", "mean"),
]  # fmt: skip
_AUDIT = [("vérifie mon fichier", "check my file"), ("y a-t-il des erreurs dans mes formules ?", "any errors in my formulas?"),
          ("audite ce classeur", "audit this workbook")]  # fmt: skip
_EXPLAIN = [("explique la formule de {ref}", "explain the formula in {ref}"), ("que calcule {ref} ?", "what does {ref} compute?")]
_NONE = [("écris un mail à Paul pour lundi", "write an email to Paul for Monday"), ("bonjour", "hello"),
         ("compte les mots de ce paragraphe", "count the words in this paragraph"),
         ("mets en gras le titre de mon mail", "make my email's title bold"),
         ("quelle est la capitale de l'Australie ?", "what is the capital of Australia?")]  # fmt: skip


def _cols(g):
    money = [c for c in g.columns if c.type == "number" and (c.unit == "€" or c.formulas)] or \
        [c for c in g.columns if c.type == "number"]  # fmt: skip
    cats = [c for c in g.columns if c.type == "category"]
    return money, cats


def _target(state, g, kind: str, findings: list, rng: random.Random, fill: dict) -> dict | None:
    from birds.harness.workbook.refs import Area, col_letter

    money, cats = _cols(g)
    plan = lambda intent, **kw: {"intent": intent, "query": kw.get("query"), "patch": kw.get("patch"),  # noqa: E731
                                 "explain": kw.get("explain"), "chart": kw.get("chart", "auto")}  # fmt: skip
    rng_of = lambda c: Area(g.sheet, g.r0, c.c, g.r1, c.c).text()  # noqa: E731
    if kind == "fix_all":
        ops = [{"op": "fix", "finding": f["id"]} for f in findings if f["fixable"] and f["code"] != "DUP"][:20]
        return plan("edit", patch={"title": "Formules corrigées", "ops": ops}) if ops else plan("audit")
    if kind == "money" and money:
        return plan("edit", patch={"title": "Format monétaire", "ops": [{"op": "number_format", "range": rng_of(fill["_m"]),
                                                                        "format": "currency_eur"}]})  # fmt: skip
    if kind == "freeze":
        return plan("edit", patch={"title": "Volets figés", "ops": [{"op": "freeze", "sheet": g.sheet,
                                                                    "cell": f"A{g.header + 1}"}]})  # fmt: skip
    if kind == "dedupe":
        return plan("edit", patch={"title": "Doublons", "ops": [{"op": "dedupe", "region": g.id}]})
    if kind == "table" and not g.table:
        return plan("edit", patch={"title": "Tableau Excel", "ops": [{"op": "to_table", "range": g.id}]})
    if kind == "sort" and money:
        return plan("edit", patch={"title": "Tri", "ops": [{"op": "sort_range", "region": g.id,
                                                           "by": [{"col": fill["_m"].header, "dir": "desc"}]}]})  # fmt: skip
    if kind == "bold":
        return plan("edit", patch={"title": "En-tête", "ops": [{"op": "style", "range": Area(g.sheet, g.header, g.c0,
                                   g.header, g.c1).text(), "bold": True, "fill": "header", "border": "bottom"}]})  # fmt: skip
    if kind == "width":
        return plan("edit", patch={"title": "Largeurs", "ops": [{"op": "col_width", "sheet": g.sheet,
                                   "cols": f"{col_letter(g.c0)}:{col_letter(g.c1)}", "width": "auto"}]})  # fmt: skip
    if kind == "total" and money and cats:
        q = {"source": {"region": g.id}, "steps": [{"op": "group", "by": [fill["_c"].header],
                                                     "aggs": [{"col": fill["_m"].header, "fn": "sum"}]}]}  # fmt: skip
        return plan("edit", patch={"title": "Synthèse", "ops": [{"op": "write_query", "query": q, "to": "Synthèse!A1",
                                                                "as": "formulas"}]})  # fmt: skip
    if kind == "cf" and money:
        return plan("edit", patch={"title": "Mise en évidence", "ops": [{"op": "cond_format", "range": rng_of(fill["_m"]),
                                   "rule": "gt", "value": fill["_big"], "fill": "bad"}]})  # fmt: skip
    if kind == "list" and cats:
        vals = sorted({str(v) for v in fill["_c"].sample})[:6]
        return plan("edit", patch={"title": "Liste déroulante", "ops": [{"op": "validation_list",
                                   "range": rng_of(fill["_c"]), "items": vals}]})  # fmt: skip
    return None


def examples(seed: int = 7, per_lang: int = 150) -> list[dict]:
    """Planner records: {"lang", "messages", "target"} (the target already checked by ``planner.check``)."""
    from birds.harness.analysis import planner as AP
    from birds.harness.analysis.profile import frame_of
    from birds.harness.analysis.table import read_table
    from birds.harness.workbook import audit as A
    from birds.harness.workbook import planner as P
    from birds.harness.workbook.model import map_text, open_book
    from birds.harness.workbook.ops import State

    rng = random.Random(seed)
    books = []
    for name in ("classeur_ventes.xlsx", "ventes.csv", "classeur_macros.xlsm"):
        st = State(open_book(FIXTURES / name))
        g = st.map.main_region()
        if g is None:
            continue
        try:
            frame = frame_of(read_table(FIXTURES / name))
        except Exception:  # noqa: BLE001
            frame = None
        books.append((st, g, A.run(st.book, st.map), frame))
    out: list[dict] = []
    mix = [("edit", 0.40), ("query", 0.25), ("audit", 0.15), ("explain", 0.10), ("none", 0.10)]
    for lang in ("fr", "en"):
        made, tries = 0, 0
        while made < per_lang and tries < per_lang * 20:
            tries += 1
            st, g, findings, frame = rng.choice(books)
            money, cats = _cols(g)
            if not money:
                continue
            m = rng.choice(money)
            c = rng.choice(cats) if cats else None
            fill = {"money": m.header, "cat": c.header if c else "", "big": 300, "_m": m, "_c": c, "_big": 300,
                    "ref": f"{m.letter}{rng.randint(g.r0, g.r1)}"}  # fmt: skip
            r = rng.random()
            acc, kind = 0.0, "none"
            for k, share in mix:
                acc += share
                if r < acc:
                    kind = k
                    break
            if kind == "edit":
                fr, en, b = rng.choice(_EDIT)
                if "{cat}" in fr and not c:
                    continue
                target = _target(st, g, b, findings, rng, fill)
            elif kind == "query":
                fr, en, b = rng.choice(_QUERY)
                if not c or frame is None:
                    continue
                agg = {"plain": "sum", "count": "count", "mean": "mean"}[b]
                spec = {"op": "aggregate", "measure": m.header, "agg": agg, "by": c.header, "sort": "desc"}
                if "top 5" in fr:
                    spec["top"] = 5
                if m.header not in [col.name for col in frame.columns] or c.header not in [col.name for col in frame.columns]:
                    continue
                target = {"intent": "query", "query": None, "patch": None, "explain": None, "chart": "bar",
                          "analysis": spec}  # fmt: skip
                ok, why = AP.check(frame, {"analysis": spec, "chart": "bar"})
                if why:
                    continue
            elif kind == "audit":
                fr, en = rng.choice(_AUDIT)
                target = {"intent": "audit", "query": None, "patch": None, "explain": None, "chart": "none"}
            elif kind == "explain":
                fr, en = rng.choice(_EXPLAIN)
                ref = next((f"{ci.letter}{g.r0}" for ci in g.columns if ci.formulas), fill["ref"])
                fill["ref"] = ref
                target = {"intent": "explain", "explain": {"range": f"{g.sheet}!{ref}"}, "query": None, "patch": None,
                          "chart": "none"}  # fmt: skip
            else:
                fr, en = rng.choice(_NONE)
                target = {"intent": "none", "query": None, "patch": None, "explain": None, "chart": "none",
                          "analysis": None}  # fmt: skip
            if target is None:
                continue
            ask = (fr if lang == "fr" else en).format(**{k: v for k, v in fill.items() if not k.startswith("_")})
            plan, why = P.check(st, target)
            if why:
                continue
            msgs = P.messages(map_text(st.map, findings, lang), ask, lang=lang,
                              columns=AP.columns_text(frame, lang) if frame is not None else "")  # fmt: skip
            out.append({"lang": lang, "kind": kind, "ask": ask, "messages": msgs,
                        "target": json.dumps(target, ensure_ascii=False, separators=(",", ":"))})  # fmt: skip
            made += 1
    return out


# asked from the workbook's Bird panel: (fr, en, the kind of selection the request is about)
_SCOPED = [
    ("mets en euros", "format as euros", "money"), ("en pourcentage", "as a percentage", "money"),
    ("explique cette formule", "explain this formula", "formula"), ("que calcule cette cellule ?", "what does this cell compute?", "formula"),
    ("fais un graphique", "make a chart", "block"), ("crée un graphique de cette sélection", "chart this selection", "block"),
    ("nettoie ça", "clean this up", "region"), ("trouve les erreurs ici", "find the errors here", "region"),
    ("analyse", "analyse this", "region"),
    ("merci", "thanks", "region"), ("écris un mail à Paul", "write an email to Paul", "block"),
]  # fmt: skip


def scoped_examples(seed: int = 11, per_lang: int = 40) -> list[dict]:
    """Planner records asked from the Bird panel: the request with its « Sélection » line → the plan on that range.
    The target is the harness's own plan for that selection, kept only when ``planner.check`` accepts it (« none »
    for the requests that are not about the sheet)."""
    from birds.harness.workbook import audit as A
    from birds.harness.workbook import planner as P
    from birds.harness.workbook.model import map_text, open_book
    from birds.harness.workbook.ops import State
    from birds.harness.workbook.refs import Area

    rng = random.Random(seed)
    books = []
    for name in ("classeur_ventes.xlsx", "classeur_macros.xlsm"):
        st = State(open_book(FIXTURES / name))
        g = st.map.main_region()
        if g is not None:
            books.append((st, g, A.run(st.book, st.map)))
    none = {"intent": "none", "query": None, "patch": None, "explain": None, "chart": "none", "analysis": None}
    out: list[dict] = []
    for lang in ("fr", "en"):
        made, tries = 0, 0
        while made < per_lang and tries < per_lang * 30:
            tries += 1
            st, g, findings = rng.choice(books)
            fr, en, kind = rng.choice(_SCOPED)
            cols = g.columns
            nums = [ci for ci in cols if ci.type == "number" and not ci.formulas]
            last = g.total_row - 1 if g.total_row else g.r1
            if kind == "money" and nums:
                ci = rng.choice(nums)
                a = Area(g.sheet, g.header + 1, ci.c, last, ci.c)
            elif kind == "formula" and any(ci.formulas for ci in cols):
                ci = rng.choice([ci for ci in cols if ci.formulas])
                r = rng.randint(g.header + 1, last)
                a = Area(g.sheet, r, ci.c, r, ci.c)
            elif kind == "block" and nums:
                ci = rng.choice(nums)
                a = Area(g.sheet, g.header, max(g.c0, ci.c - 1), last, ci.c)
            elif kind == "region":
                a = Area(g.sheet, g.header + 1, g.c0, last, g.c1)
            else:
                continue
            ask = fr if lang == "fr" else en
            plan = P.rule_plan(st, ask, findings, lang, selection=a)
            target = {**none, **plan} if plan else dict(none)
            if plan:
                _, why = P.check(st, target)
                if why:
                    continue
            msgs = P.messages(map_text(st.map, findings, lang), ask, lang=lang, selection=P.selection_line(st, a))
            out.append({"lang": lang, "kind": target["intent"], "ask": ask, "scoped": True, "messages": msgs,
                        "target": json.dumps(target, ensure_ascii=False, separators=(",", ":"))})  # fmt: skip
            made += 1
    return out


__all__ = ["examples", "scoped_examples"]
