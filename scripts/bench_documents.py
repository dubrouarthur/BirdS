"""Documents: routing, block operations, verification and today's call format, without a model (rules + recorded
model outputs). Measured before / after in docs/measures/documents-2026-12-10.md; tests/test_documents_ops.py runs
the same cases.

Families:

- ``bugs``: the owner's reports of 09-10/12/2026 and their variants — « ajoute que le budget évoluera… » must be an
  edit of the open document; a picture the person sent, asked into the document in their words (« mon image »,
  « la photo jointe », « l'image que je t'ai envoyée après le calendrier »), must be placed, never searched; « insère
  une courbe du bitcoin dans ce document » must fetch the series and place it (never a refusal).
- ``ops``: what the model writes (recorded / representative 4B answers) → the document: each operation does its
  change, and every block it did not concern is byte-identical.
- ``guard``: damaging answers (a section rewritten shorter on an addition, a section dropped by a rewrite): the
  damaged block must come back identical, the rest of the edit kept.
- ``adapter``: today's ``make_document`` calls on an open document (captured on a canvas turn): sections changed only
  where the call changed them, none lost by omission.

The pipeline measured is the server's: ``canvas_web.plan_for`` (no model), ``patch.parse_patch`` →
``patch.apply_all`` → ``canvas_web.guarded`` when it exists, ``canvas_web.merge_tool_doc`` for a captured call.

    .venv/bin/python scripts/bench_documents.py [--json out.json]
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from types import SimpleNamespace

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

BASE = """---
title: Rénovation énergétique de l'école Jules Ferry
---
# Contexte
L'école Jules Ferry, construite en 1962, accueille 240 élèves dans trois bâtiments. Sa consommation de chauffage
atteint 210 kWh par mètre carré et par an, soit le double de la moyenne des écoles récentes de la commune. Le budget
initial du projet est de 100 000 euros, financé par la commune et une subvention de la région.
# Objectifs
- Réduire de 40 % la consommation de chauffage d'ici 2028
- Améliorer le confort d'été des salles de classe
# Calendrier
- Mars 2027 : diagnostic thermique et choix des entreprises
- Juillet 2027 : isolation des combles et remplacement des fenêtres
# Budget
| Poste | Montant (euros) |
| --- | --- |
| Isolation des combles | 60 000 |
| Fenêtres | 30 000 |
| Toiture | 10 000 |
# Prochaines étapes
Le conseil municipal vote le budget en janvier. Une réunion avec les parents d'élèves présentera le projet en
février, avant le lancement du diagnostic.
"""
CHART = {"type": "line", "title": "Consommation de chauffage", "unit": "kWh/m²", "columns": ["Année", "kWh/m²"],
         "rows": [["2022", 215], ["2023", 210], ["2024", 205]], "source": "request"}  # fmt: skip
PIC = "facade-ecole.png"


def base() -> dict:
    from birds.canvas import dsl

    return dsl.parse(BASE, "doc", "fr")


def _same(a: dict, b: dict) -> bool:
    return json.dumps(a, sort_keys=True) == json.dumps(b, sort_keys=True)


def untouched(old: dict, new: dict, allowed: set[str]) -> list[str]:
    """Ids of blocks outside ``allowed`` that are missing or not byte-identical."""
    cur = {b["id"]: b for b in new.get("blocks") or []}
    return [b["id"] for b in old["blocks"] if b["id"] not in allowed and (b["id"] not in cur or not _same(b, cur[b["id"]]))]


# ------------------------------------------------------------------ bugs: routing (no model)

ROUTES = [
    # (words, own picture sent?, expected): edit | picture | data_chart | model
    ("ajoute que le budget évoluera de 100 000 à 120 000 euros en 2027", False, "edit"),
    ("précise que les travaux dureront six semaines", False, "edit"),
    ("add that the budget will grow to 120,000 euros in 2027", False, "edit"),
    ("ajoute mon image au document", True, "picture"),
    ("mets la photo jointe dans le rapport", True, "picture"),
    ("insère l'image que je t'ai envoyée après le calendrier", True, "picture:after:Calendrier"),
    ("ajoute cette image en dessous du contexte", True, "picture:after:Contexte"),
    ("insère cette photo dans la section 2", True, "picture"),
    ("ajoute une image au document", True, "picture"),
    ("add my picture to the document", True, "picture"),
    ("insère une courbe du bitcoin dans ce document", False, "data_chart"),
    ("ajoute un graphique du chômage en France au rapport", False, "data_chart"),
    ("ajoute une courbe de l'euro dollar sur 6 mois après le calendrier", False, "data_chart"),
    ("insère un graphique de nos ventes dans le document", False, "model"),
    # live 10/12/2026: the 4B rewrote the section shown instead of deleting or moving it; the figures typed went to a
    # chart in the chat and « no section to place it »
    ("supprime la section objectifs", False, "delete"),
    ("déplace la section budget avant le calendrier", False, "move"),
    ("ajoute un graphique de la consommation : 2022 215, 2023 210, 2024 205", False, "own_chart"),
]


def route(words: str, own: bool) -> str:
    from birds.web import canvas_web

    doc = base()
    raw = {"aid": "a0123456789ab", "version": 2, "doc": doc, "open": True}
    canvas = canvas_web.canvas_in(raw)
    images = [{"name": PIC, "url": "data:image/png;base64,iVBORw0KGgo="}] if own else []
    req = SimpleNamespace(canvas=canvas, resume=None, messages=[SimpleNamespace(role="user", content=words)],
                          agent="auto", reflexion="faucon", lang="fr", images=images, made=[])  # fmt: skip
    p = canvas_web.plan_for(req, words, "fr")
    if p is None:
        return "none"
    if p.mode in ("patch",):
        return "edit" if not any(w in words for w in ("graphique", "courbe")) else "model"
    if p.mode != "direct":
        return p.mode
    ops = p.ops or []
    if any(o.get("op") == "data_chart" for o in ops):
        return "data_chart"
    if [o.get("op") for o in ops] in (["delete"], ["move"]):
        return ops[0]["op"]
    if any(x.get("t") == "chart" and x.get("origin") == "user" for o in ops for x in (o.get("block") or {}).get(
            "parts") or []):
        return "own_chart"
    from birds.canvas import patch

    new = patch.apply_all(p.base, ops)[0]
    for i, b in enumerate(new["blocks"]):
        if any(x.get("t") == "image" and x.get("file") == PIC for x in b["parts"]):
            ids = [x["id"] for x in new["blocks"]]
            old_ids = [x["id"] for x in doc["blocks"]]
            if b["id"] not in old_ids and i > 0:
                prev = next(x for x in doc["blocks"] if x["id"] == ids[i - 1])
                return f"picture:after:{prev['title']}"
            return "picture"
    return "illustrate" if any(o.get("op") == "illustrate" for o in ops) else "other"


def route_ok(words: str, own: bool, want: str) -> bool:
    got = route(words, own)
    return got == want or (want == "picture" and got.startswith("picture"))


# ------------------------------------------------------------------ ops, guard: recorded model answers

# (id, family, words, what the model wrote, expected check)
ANSWERS = [
    ("append", "ops", "ajoute que le budget évoluera de 100 000 à 120 000 euros en 2027",
     "@append b1\nLe budget évoluera de 100 000 à 120 000 euros en 2027.", ("fact", "b1", "120 000")),
    ("append_en", "ops", "add that the works will last six weeks",
     "@append b3\n- The summer works will last six weeks.", ("fact", "b3", "six weeks")),
    ("cell", "ops", "mets la toiture à 15 000 dans le tableau", "@cell b4 3 1 = 15 000", ("cell", "b4", "15 000")),
    ("cell_label", "ops", "mets la toiture à 15 000 dans le tableau", "@cell b4 Toiture = 15 000",
     ("cell", "b4", "15 000")),
    ("cell_wrong_row", "ops", "mets la toiture à 15 000 dans le tableau", "@cell b4 2 = 15 000", ("nothing", "", "")),
    ("read", "ops", "corrige le montant des fenêtres", "@read b4", ("read", "b4", "")),
    ("insert_after", "ops", "ajoute une section sur les risques après le calendrier",
     "@after b3\n# Risques\n- Retard des entreprises\n- Hausse du prix des matériaux", ("added_after", "b3", "Risques")),
    ("replace_target", "ops", "réécris la section prochaines étapes dans un ton plus formel",
     "@replace b5\n# Prochaines étapes\nLe conseil municipal se prononcera sur le budget en janvier. Une réunion "
     "d'information destinée aux parents d'élèves présentera ensuite le projet en février, préalablement au lancement "
     "du diagnostic.", ("changed", "b5", "")),
    ("shorten", "ops", "raccourcis la section contexte",
     "@replace b1\n# Contexte\nL'école Jules Ferry (1962, 240 élèves) consomme 210 kWh/m²/an. Budget : 100 000 euros.",
     ("changed", "b1", "")),
    ("delete", "ops", "supprime la section objectifs", "@delete b2", ("deleted", "b2", "")),
    ("move", "ops", "déplace la section budget avant le calendrier", "@move b4 after b2", ("moved", "b4", "b2")),
    ("json_append", "ops", "ajoute que la région finance 30 %",
     '{"ops": [{"op": "append_to_section", "id": "b1", "content": "La région finance 30 % du projet."}]}',
     ("fact", "b1", "30 %")),
    ("json_cell", "ops", "mets les fenêtres à 35 000",
     '{"ops": [{"op": "update_table_cell", "id": "b4", "row": 2, "col": 1, "value": "35 000"}]}',
     ("cell", "b4", "35 000")),
    ("json_insert", "ops", "ajoute une conclusion",
     '{"ops": [{"op": "insert_after", "after": "b5", "content": "# Conclusion\\nLe projet est prêt à être voté."}]}',
     ("added_after", "b5", "Conclusion")),
    ("json_move", "ops", "mets le budget juste après le contexte",
     '{"ops": [{"op": "move_block", "id": "b4", "after": "b1"}]}', ("moved", "b4", "b1")),
    ("json_delete", "ops", "supprime le calendrier", '{"ops": [{"op": "delete_block", "id": "b3"}]}',
     ("deleted", "b3", "")),
    ("json_replace", "ops", "réécris les objectifs en trois points",
     '{"ops": [{"op": "replace_block", "id": "b2", "content": "# Objectifs\\n- Réduire de 40 % la consommation de '
     'chauffage d\'ici 2028\\n- Améliorer le confort d\'été des salles de classe\\n- Associer les élèves au '
     'suivi des consommations"}]}', ("changed", "b2", "")),
    ("json_read", "ops", "corrige les dates du calendrier", '{"ops": [{"op": "read_block", "id": "b3"}]}',
     ("read", "b3", "")),
    ("figure_chart", "ops", "ajoute le graphique de la consommation après le contexte et commente-le",
     "@figure after b1 chart", ("figure", "b1", "chart")),
    ("figure_picture", "ops", "insère ma photo dans le budget et légende-la", f"@figure in b4 {PIC}",
     ("figure", "b4", "image")),
    ("figure_missing", "ops", "ajoute le graphique des ventes", "@figure after b1 ventes.png", ("nothing", "", "")),
    # damaging answers: the 4B rewrote a section from memory on an addition
    ("budget_bug", "guard", "ajoute que le budget évoluera de 100 000 à 120 000 euros en 2027",
     "@replace b1\n# Contexte\nLe budget évoluera de 100 000 à 120 000 euros en 2027.", ("restored", "b1", "")),
    ("budget_bug_mixed", "guard", "ajoute que le budget évoluera de 100 000 à 120 000 euros en 2027",
     "@replace b1\n# Contexte\nLe budget évoluera.\n@replace b4\n# Budget\n| Poste | Montant (euros) |\n| --- | --- |\n"
     "| Isolation des combles | 60 000 |\n| Fenêtres | 30 000 |\n| Toiture | 10 000 |\n| Hausse 2027 | 20 000 |",
     ("restored_kept", "b1", "b4")),
    ("rewrite_drops", "guard", "ajoute une phrase sur la subvention de la région",
     "# Contexte\nL'école Jules Ferry, construite en 1962, accueille 240 élèves dans trois bâtiments. Sa consommation "
     "de chauffage atteint 210 kWh par mètre carré et par an, soit le double de la moyenne des écoles récentes de la "
     "commune. Le budget initial du projet est de 100 000 euros, financé par la commune et une subvention de la "
     "région, qui couvre 30 % du coût.\n# Objectifs\n- Réduire de 40 % la consommation de chauffage d'ici 2028\n"
     "- Améliorer le confort d'été des salles de classe\n# Calendrier\n- Mars 2027 : diagnostic thermique et choix des "
     "entreprises\n- Juillet 2027 : isolation des combles et remplacement des fenêtres\n# Budget\n| Poste | Montant "
     "(euros) |\n| --- | --- |\n| Isolation des combles | 60 000 |\n| Fenêtres | 30 000 |\n| Toiture | 10 000 |",
     ("kept_all", "b1", "")),
    # live 10/12/2026: one fact answered by two new sections next to the one it belongs to
    ("fact_new_sections", "guard", "ajoute que le budget évoluera de 100 000 à 120 000 euros en 2027",
     "@after b4\n# Échéances\nLe budget évoluera en 2027.\n@after b4\n# Moyens\nIl passera de 100 000 à 120 000 euros.",
     ("no_new", "", "")),
    ("shorten_allowed", "guard", "raccourcis la section contexte",
     "@replace b1\n# Contexte\nÉcole de 1962, 240 élèves, 210 kWh/m²/an, budget de 100 000 euros.", ("changed", "b1", "")),
]


def answer_doc(words: str, text: str, sources: dict | None = None):
    """(the new document or None, mode) as the server makes it from the model's text."""
    from birds.canvas import patch
    from birds.web import canvas_web

    doc = base()
    try:
        ops, how = patch.parse_patch(text, doc, words, None, [], sources=sources)
    except TypeError:  # before: no ``sources``
        ops, how = patch.parse_patch(text, doc, words, None, [])
    if how == "read" or not ops:
        return None, how
    new = patch.apply_all(doc, ops)[0]
    if hasattr(canvas_web, "guarded"):
        p = SimpleNamespace(base=doc, target=None)
        new, _ = canvas_web.guarded(p, new, words, [])
    return new, how


def answer_ok(case) -> tuple[bool, str]:
    _id, _fam, words, text, (check, bid, arg) = case
    from birds.canvas import inserts

    sources = {"charts": [inserts.chart_part(CHART)], "table": None,
               "pictures": [{"name": PIC, "turn": 9999, "own": True}]}  # fmt: skip
    old = base()
    new, how = answer_doc(words, text, sources)
    if check == "read":
        return how == "read", how
    if check == "nothing":
        return new is None or _same(new, old), how
    if new is None:
        return False, f"no document ({how})"
    cur = {b["id"]: b for b in new["blocks"]}
    ids = [b["id"] for b in new["blocks"]]
    if check == "fact":
        bad = untouched(old, new, {bid})
        b = cur.get(bid)
        o = next(x for x in old["blocks"] if x["id"] == bid)
        n = len(o["parts"])
        prefix = b is not None and b["parts"][: n - 1] == o["parts"][: n - 1] and (
            b["parts"][n - 1 : n] == o["parts"][n - 1 :]
            # a bullet appended joins the section's last list: its items first, as they were
            or (n and o["parts"][-1].get("t") == "list" and b["parts"][n - 1].get("t") == "list"
                and b["parts"][n - 1]["items"][: len(o["parts"][-1]["items"])] == o["parts"][-1]["items"]))
        return not bad and prefix and arg in json.dumps(b, ensure_ascii=False), f"untouched broken {bad}"
    if check == "cell":
        rows = next(p["rows"] for p in cur[bid]["parts"] if p.get("t") == "table")
        return not untouched(old, new, {bid}) and any(arg in r for r in rows) and len(rows) == 4, str(rows)
    if check == "added_after":
        at = ids.index(bid)
        nxt = cur[ids[at + 1]] if at + 1 < len(ids) else {}
        return not untouched(old, new, set()) and nxt.get("title") == arg, str(ids)
    if check == "changed":
        return not untouched(old, new, {bid}) and not _same(cur[bid], next(x for x in old["blocks"]
                                                                              if x["id"] == bid)), "changed"  # fmt: skip
    if check == "deleted":
        return bid not in cur and not untouched(old, new, {bid}), str(ids)
    if check == "moved":
        return not untouched(old, new, set()) and ids.index(bid) == ids.index(arg) + 1, str(ids)
    if check == "figure":
        want = arg
        added = [p for b in new["blocks"] for p in b["parts"] if p.get("t") == want and p not in
                 [q for x in old["blocks"] for q in x["parts"]]]  # fmt: skip
        allowed = {bid} if want == "image" else set()
        return bool(added) and not untouched(old, new, allowed), f"{len(added)} {want}"
    if check == "restored":
        return not untouched(old, new, set()), "restored" if not untouched(old, new, set()) else "damaged"
    if check == "no_new":
        return not untouched(old, new, set()) and ids == [b["id"] for b in old["blocks"]], str(ids)
    if check == "restored_kept":
        return not untouched(old, new, {arg}) and not _same(cur[arg], next(x for x in old["blocks"] if x["id"] == arg)), \
            str(untouched(old, new, {arg}))
    if check == "kept_all":
        missing = [b["id"] for b in old["blocks"] if b["id"] not in cur]
        return not missing and "30 %" in json.dumps(cur[bid], ensure_ascii=False), f"missing {missing}"
    return False, "unknown"


# ------------------------------------------------------------------ adapter: today's make_document calls

TOOL_CALLS = [
    # (id, words, make_document arguments as the trained model writes them, expected)
    ("tool_one_section", "ajoute que le budget évoluera à 120 000 euros en 2027",
     {"title": "Rénovation énergétique de l'école Jules Ferry", "sections": [
         {"heading": "Contexte", "content": "L'école Jules Ferry accueille 240 élèves. Le budget évoluera à 120 000 "
                                            "euros en 2027."}]}, ("only", "b1")),
    ("tool_new_section", "ajoute une section sur les risques",
     {"title": "Risques", "sections": [{"heading": "Risques", "content": "- Retard des entreprises\n- Hausse des prix"}]},
     ("added", "Risques")),
    ("tool_whole_doc", "ajoute une phrase sur la subvention",
     {"title": "Rénovation énergétique de l'école Jules Ferry", "sections": [
         {"heading": "Contexte", "content": "L'école Jules Ferry, construite en 1962, accueille 240 élèves dans trois "
          "bâtiments. Sa consommation de chauffage atteint 210 kWh par mètre carré et par an, soit le double de la "
          "moyenne des écoles récentes de la commune. Le budget initial du projet est de 100 000 euros, financé par la "
          "commune et une subvention de la région, qui couvre 30 % du coût."},
         {"heading": "Objectifs", "content": "- Réduire de 40 % la consommation de chauffage d'ici 2028\n- Améliorer "
                                             "le confort d'été des salles de classe"},
         {"heading": "Calendrier", "content": "- Mars 2027 : diagnostic"},
         {"heading": "Budget", "content": "Voir tableau."}]}, ("kept_all", "b1")),
]


def tool_ok(case) -> tuple[bool, str]:
    from birds.canvas import convert
    from birds.web import canvas_web

    _id, words, args, (check, arg) = case
    old = base()
    new_doc = convert.from_tool("make_document", args, "fr")
    try:
        new = canvas_web.merge_tool_doc(old, new_doc, words)
    except TypeError:  # before: no words
        new = canvas_web.merge_tool_doc(old, new_doc)
    if hasattr(canvas_web, "guarded"):
        new, _ = canvas_web.guarded(SimpleNamespace(base=old, target=None), new, words, [])
    cur = {b["id"]: b for b in new["blocks"]}
    if check == "only":
        return not untouched(old, new, {arg}), str(untouched(old, new, {arg}))
    if check == "added":
        titles = [b["title"] for b in new["blocks"]]
        return arg in titles and not untouched(old, new, set()), str(titles)
    if check == "kept_all":
        missing = [b["id"] for b in old["blocks"] if b["id"] not in cur]
        damaged = untouched(old, new, {arg})
        return not missing and not damaged, f"missing {missing}, damaged {damaged}"
    return False, "unknown"


def run() -> dict:
    rows = []
    for words, own, want in ROUTES:
        got = route(words, own)
        rows.append({"family": "bugs", "id": words, "want": want, "got": got, "ok": route_ok(words, own, want)})
    for case in ANSWERS:
        ok, why = answer_ok(case)
        rows.append({"family": case[1], "id": case[0], "ok": ok, "why": why})
    for case in TOOL_CALLS:
        ok, why = tool_ok(case)
        rows.append({"family": "adapter", "id": case[0], "ok": ok, "why": why})
    by: dict[str, list[int]] = {}
    for r in rows:
        by.setdefault(r["family"], [0, 0])
        by[r["family"]][0] += bool(r["ok"])
        by[r["family"]][1] += 1
    return {"rows": rows, "by": by, "total": [sum(v[0] for v in by.values()), sum(v[1] for v in by.values())]}


if __name__ == "__main__":
    out = run()
    for r in out["rows"]:
        if not r["ok"]:
            print("FAIL", r)
    for fam, (a, n) in out["by"].items():
        print(f"{fam}: {a}/{n}")
    print(f"total: {out['total'][0]}/{out['total'][1]}")
    if "--json" in sys.argv:
        Path(sys.argv[sys.argv.index("--json") + 1]).write_text(json.dumps(out, ensure_ascii=False, indent=1))
