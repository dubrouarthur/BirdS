"""Follow-ups on an open document or deck that involve a chart, a table or a named section (trigger_bench family
« doc_followups »).

Owner's report of 30/11/2026: « insère cette courbe dans le document », « améliore la section 2 », « ajoute un
tableau » work badly — « le contexte est flou et Bird switch sur les mauvais outils ». What was measured in the
code: the chart of the turn before reached the model only as a 400-character memo line (a long series was cut), so
inserting it meant copying figures by hand (and the provenance check then removed them); « la section 2 » was left
to the model to map onto a block tag; « ajoute une courbe de … » on an open document made a chart in the chat.

Each case: (words, open artifact, panel shown, what the conversation holds, expected) with expected one of

- ``chart``: a new version of the open artifact that holds the conversation's last chart, row for row, placed by
  the harness (no figure is copied by the model);
- ``table``: the same for the last table written in the conversation;
- ``target:<title>``: an edit of the open artifact aimed at that one block (the model is shown this block only);
- ``edit``: an edit of the open artifact written by the model (never a chart in the chat, never a new file);
- ``none``: an ordinary turn (the open artifact is not touched).

Measured at the server's entry point (``canvas_web.plan_for`` without a model: the parsers' plan, which is also
the hint and the fallback of the router), the same before and after; a direct plan is applied to check what it puts
in the document. The live counterpart (the model's ``canvas`` decision with the descriptor of the open deliverable)
is scripts/router_eval.py --canvas.
"""

from __future__ import annotations

from types import SimpleNamespace

CHART = {"type": "line", "title": "Taux de chômage en France", "unit": "%", "columns": ["Année", "Taux"],
         "rows": [[str(y), v] for y, v in zip(range(2005, 2025), [8.5, 8.4, 7.7, 7.1, 8.7, 8.9, 8.8, 9.4, 9.9, 10.3,
                                                                  10.4, 10.1, 9.4, 9.0, 8.4, 8.0, 7.9, 7.3, 7.3, 7.4],
                                                     strict=True)],
         "source": "Banque mondiale"}  # fmt: skip
TABLE_MD = ("Voici le comparatif :\n\n| Modèle | Prix | Charge |\n|---|---|---|\n| Urban Arrow | 5 990 € | 250 kg |\n"
            "| Douze V2 | 4 690 € | 205 kg |\n| Bullitt | 3 850 € | 180 kg |\n\nLe Bullitt est le moins cher.")
TABLE_ROWS = [["Modèle", "Prix", "Charge"], ["Urban Arrow", "5 990 €", "250 kg"], ["Douze V2", "4 690 €", "205 kg"],
              ["Bullitt", "3 850 €", "180 kg"]]  # fmt: skip


def _block(i: int, title: str, parts: list[dict]) -> dict:
    return {"id": f"b{i}", "title": title, "parts": parts, "notes": ""}


DOC = {"v": 1, "kind": "doc", "title": "Rapport vélos cargo", "subtitle": "", "theme": "corporate", "lang": "fr",
       "template": "rapport", "media": {},
       "blocks": [_block(1, "Introduction", [{"t": "text", "text": "Le vélo cargo progresse en ville."}]),
                  _block(2, "Le marché", [{"t": "text", "text": "En 2025, les ventes augmentent."},
                                          {"t": "table", "rows": [["Année", "Ventes"], ["2024", "1200"],
                                                                  ["2025", "1500"]]}]),
                  _block(3, "Les prix", [{"t": "list", "items": ["Entrée de gamme", "Haut de gamme"]}]),
                  _block(4, "Conclusion", [{"t": "text", "text": "À suivre."}])]}  # fmt: skip
DECK = {"v": 1, "kind": "deck", "title": "Vélos cargo", "subtitle": "", "theme": "corporate", "lang": "fr", "media": {},
        "blocks": [_block(1, "Le marché", [{"t": "list", "items": ["a", "b"]}]),
                   _block(2, "Les prix", [{"t": "list", "items": ["c", "d"]}]),
                   _block(3, "Merci", [])]}  # fmt: skip
DOCS = {"doc": DOC, "deck": DECK}

C, T = "chart", "table"  # what the conversation holds: a chart shown the turn before, a table written in the answer
CASES: list[tuple[str, str, bool, str, str]] = [
    # ---- the conversation's chart, inserted as it is
    ("insère cette courbe dans le document", "doc", True, C, "chart"),
    ("mets le graphique dans le rapport", "doc", True, C, "chart"),
    ("ajoute ce graphique au document", "doc", True, C, "chart"),
    ("intègre la courbe à la fin du document", "doc", True, C, "chart"),
    ("insère ce graphique après la section 2", "doc", True, C, "chart"),
    ("ajoute ce graphique à la présentation", "deck", True, C, "chart"),
    ("insert this chart into the document", "doc", True, C, "chart"),
    ("put the chart in the report", "doc", True, C, "chart"),
    # ---- the conversation's table
    ("ajoute ce tableau au document", "doc", True, T, "table"),
    ("insère le tableau dans le rapport", "doc", True, T, "table"),
    ("add this table to the document", "doc", True, T, "table"),
    # ---- a named section: the edit is aimed at that block
    ("améliore la section 2", "doc", True, "", "target:Le marché"),
    ("améliore la deuxième section", "doc", True, "", "target:Le marché"),
    ("développe la partie sur le marché", "doc", True, "", "target:Le marché"),
    ("réécris l'introduction en plus court", "doc", True, "", "target:Introduction"),
    ("raccourcis la conclusion", "doc", True, "", "target:Conclusion"),
    ("improve section 2", "doc", True, "", "target:Le marché"),
    ("ajoute un tableau dans la section 3", "doc", True, "", "target:Les prix"),
    ("étoffe la section sur les prix", "doc", True, "", "target:Les prix"),
    # ---- a new chart or table the model writes: an edit of the open document, never a chart in the chat
    ("ajoute un tableau", "doc", True, "", "edit"),
    ("ajoute un tableau comparatif des prix", "doc", True, "", "edit"),
    ("ajoute un graphique de l'évolution des ventes", "doc", True, "", "edit"),
    ("ajoute une courbe de l'évolution du chômage en France", "doc", True, "", "edit"),
    ("add a chart of sales by quarter", "doc", True, "", "edit"),
    ("transforme ce tableau en graphique", "doc", True, "", "edit"),
    ("ajoute une section sur les risques après la section 2", "doc", True, "", "edit"),
    ("insère cette courbe dans le document", "doc", True, "", "edit"),  # no chart in the conversation: the model's
    ("supprime la section 2", "doc", True, "", "edit"),
    # ---- not the open document's business
    ("trace la courbe du chômage en France depuis 2015", "doc", True, "", "none"),
    ("quelle est la météo demain ?", "doc", True, C, "none"),
    ("explique ce graphique", "doc", True, C, "none"),
    ("what does this chart show?", "doc", True, C, "none"),
]


def _request(words: str, kind: str, shown: bool, holds: str):
    from birds.web import canvas_web

    raw = {"aid": "a0123456789ab", "version": 3, "doc": DOCS[kind], "open": shown}
    if holds == C:
        raw["charts"] = [CHART]  # what the browser sends: the charts the conversation showed (canvas.js payload)
    canvas = canvas_web.canvas_in(raw)
    last = TABLE_MD if holds == T else "Voici la courbe du taux de chômage." if holds == C else "D'accord."
    msgs = [{"role": "user", "content": "une question"}, {"role": "assistant", "content": last},
            {"role": "user", "content": words}]  # fmt: skip
    return SimpleNamespace(canvas=canvas, resume=None, messages=[SimpleNamespace(**m) for m in msgs], agent="auto",
                           reflexion="faucon", lang="fr")  # fmt: skip


def outcome(words: str, kind: str, shown: bool, holds: str) -> str:
    """What the server does with these words (no model): chart | table | target:<title> | edit | new | none."""
    from birds.canvas import patch
    from birds.web import canvas_web

    req = _request(words, kind, shown, holds)
    p = canvas_web.plan_for(req, words, "fr")
    if p is None:
        return "none"
    if p.mode == "create":
        return "new"
    doc = DOCS[kind]
    if p.mode == "direct":
        if any(o.get("op") == "data_chart" for o in p.ops or []):
            return "edit"  # a chart of public data the harness fetches and places (turn.data_chart_plan)
        new, done, _ = patch.apply_all(p.base, p.ops or [])
        parts = [x for b in new["blocks"] for x in b["parts"]]
        old = [x for b in doc["blocks"] for x in b["parts"]]
        if any(x.get("t") == "chart" and [list(r) for r in x.get("rows") or []] == CHART["rows"] for x in parts):
            return "chart"
        if any(x.get("t") == "table" and x.get("rows") == TABLE_ROWS for x in parts if x not in old):
            return "table"
        return "edit" if done else "none"
    if p.target:
        b = next((b for b in doc["blocks"] if b["id"] == p.target), None)
        return f"target:{b['title'] if b else '?'}"
    return "edit"


def case_ok(case) -> bool:
    words, kind, shown, holds, want = case
    return outcome(words, kind, shown, holds) == want


if __name__ == "__main__":
    import json
    import sys
    from pathlib import Path

    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    rows, by = [], {}
    for case in CASES:
        got = outcome(*case[:4])
        want = case[4]
        fam = want.split(":")[0]
        by.setdefault(fam, [0, 0])
        by[fam][0] += got == want
        by[fam][1] += 1
        rows.append({"words": case[0], "kind": case[1], "holds": case[3], "want": want, "got": got, "ok": got == want})
        print(f"{'ok ' if got == want else 'BAD'} {want:22} {got:22} {case[0]}")
    out = {"total": [sum(r["ok"] for r in rows), len(rows)], "by": by, "rows": rows}
    print(json.dumps({"total": out["total"], "by": by}, ensure_ascii=False))
    if len(sys.argv) > 2 and sys.argv[1] == "--out":
        Path(sys.argv[2]).write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
