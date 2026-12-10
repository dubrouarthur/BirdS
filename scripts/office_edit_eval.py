"""Live measure of the edits of an open deck and an open document, on a fixed set (real endpoint, real web stack).

    BIRD_BASE_URL=https://…/v1 BIRD_MODEL=… BIRD_API_KEY=… .venv/bin/python scripts/office_edit_eval.py \
        [--only id,id] [--out out/office_edit_eval.json]

Each case is ONE turn on a fixed deck (canvas_eval.BASE_DECK) or a fixed document (DOC below): an ask typed in the
chat, or sent from a block (« Demander à Bird », ``target``). Counted from the events, nothing judged by hand:

* ``version``: a new version came out (never « c'est fait » with nothing changed);
* ``others_kept``: every block the ask does not concern is word for word what it was;
* ``target_changed``: the block the ask concerns differs from before;
* the case's own check: ``shorter`` / ``not_shorter`` (characters of the block), ``has`` (words that must be in it),
  ``count`` (blocks added), ``part`` (a part of that type in the block), ``notes`` (speaker notes on the slide);
* ``chips``: the turn proposes next steps (the continuity rule).

``ok`` is all of them. The set is fixed: compare two checkouts by running it in each.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

DOC = """---
title: Sobriété numérique au bureau
---
# Contexte
Le numérique représente une part croissante de la consommation d'énergie des bureaux. Les postes de travail, les écrans et les serveurs fonctionnent souvent en continu, y compris la nuit et le week-end. Cette note propose des mesures simples, mesurables et peu coûteuses.

# Constats
Les équipements sont renouvelés tous les trois ans en moyenne, alors que leur durée de vie technique dépasse six ans. Les boîtes de messagerie conservent des pièces jointes volumineuses pendant des années. La visioconférence en haute définition est utilisée par défaut, même pour de simples points d'équipe.

# Mesures proposées
- Allonger la durée d'usage des ordinateurs à cinq ans
- Éteindre les écrans et les postes la nuit
- Limiter la taille des pièces jointes et privilégier les liens
- Choisir la définition standard pour les réunions courantes

# Calendrier
| Étape | Échéance | Responsable |
|---|---|---|
| Diagnostic | Janvier | DSI |
| Pilote | Mars | Services généraux |
| Généralisation | Juin | Direction |

# Conclusion
La sobriété numérique réduit les coûts et l'empreinte de l'entreprise sans dégrader le travail. Un suivi trimestriel permettra d'ajuster les mesures.
"""

# on: the block the ask concerns (index in the fixed deck / document); target: sent from that block (« Demander à Bird »)
CASES = [
    # ---- deck, from a block
    {"id": "deck_punchy", "kind": "deck", "ask": "rends ce bloc plus percutant", "on": 2, "target": True},
    {"id": "deck_cards", "kind": "deck", "ask": "Mets cette diapo en 3 blocs", "on": 2, "target": True, "part": "cards"},
    {"id": "deck_short_block", "kind": "deck", "ask": "plus court", "on": 1, "target": True, "shorter": True},
    {"id": "deck_rephrase", "kind": "deck", "ask": "reformule cette diapo", "on": 1, "target": True},
    {"id": "deck_example", "kind": "deck", "ask": "ajoute un exemple concret", "on": 2, "target": True,
     "not_shorter": True},
    {"id": "deck_english", "kind": "deck", "ask": "traduis cette diapo en anglais", "on": 4, "target": True},
    # ---- deck, typed in the chat
    {"id": "deck_add", "kind": "deck", "ask": "ajoute une diapo sur les risques", "count": 1},
    {"id": "deck_notes", "kind": "deck", "ask": "ajoute des notes d'orateur à la diapo 3", "on": 1, "notes": True},
    {"id": "deck_named", "kind": "deck", "ask": "dans la diapo Outils, ajoute un point sur la sauvegarde", "on": 2,
     "has": ["sauvegarde"], "not_shorter": True},
    {"id": "deck_table", "kind": "deck", "ask": "transforme la diapo Outils en tableau à deux colonnes : outil, usage",
     "on": 2, "part": "table"},
    # ---- document, from a block
    {"id": "doc_punchy", "kind": "doc", "ask": "rends ce passage plus percutant", "on": 1, "target": True},
    {"id": "doc_short_block", "kind": "doc", "ask": "plus court", "on": 0, "target": True, "shorter": True},
    {"id": "doc_formal", "kind": "doc", "ask": "reformule de façon plus formelle", "on": 4, "target": True},
    {"id": "doc_list", "kind": "doc", "ask": "transforme ce passage en liste à puces", "on": 1, "target": True,
     "part": "list"},
    # ---- document, typed in the chat: « ajoute que… » never shortens what was there, nor touches the rest
    {"id": "doc_add_that", "kind": "doc", "ask": "ajoute dans les constats que le parc compte 120 postes de travail",
     "on": 1, "has": ["120"], "not_shorter": True},
    {"id": "doc_add_that2", "kind": "doc", "ask": "ajoute que le suivi sera présenté au comité de direction",
     "on": 4, "has": ["comité"], "not_shorter": True},
    {"id": "doc_add_section", "kind": "doc", "ask": "ajoute une section sur les risques", "count": 1},
    {"id": "doc_add_row", "kind": "doc", "ask": "ajoute au calendrier une ligne : Bilan, Septembre, Direction",
     "on": 3, "has": ["Bilan", "Septembre"], "not_shorter": True},
    {"id": "doc_heading", "kind": "doc", "ask": "renomme la section Constats en État des lieux", "on": 1,
     "title": "État des lieux"},
    {"id": "doc_en", "kind": "doc", "ask": "add a sentence to the conclusion saying the plan starts in January",
     "on": 4, "has": ["anvier", "anuary"], "any": True, "not_shorter": True, "lang": "en"},
]


def _text(b: dict) -> str:
    from birds.canvas import dsl

    return dsl.block_dsl(b, ids=False)


def judge(case: dict, old: dict, new: dict | None, chips: list) -> dict:
    row = {"version": bool(new), "chips": bool(chips)}
    if not new:
        row["ok"] = False
        return row
    before = {b["id"]: b for b in old["blocks"]}
    after = {b["id"]: b for b in new["blocks"]}
    on = old["blocks"][case["on"]]["id"] if "on" in case else None
    others = [i for i in before if i != on]
    row["others_kept"] = all(i in after and _text(after[i]) == _text(before[i]) for i in others)
    checks = [row["others_kept"]]
    if on is not None:
        hit = after.get(on)
        row["target_changed"] = bool(hit) and (_text(hit) != _text(before[on]) or (hit.get("notes") or "") != (before[on].get("notes") or ""))  # fmt: skip
        checks.append(row["target_changed"])
        a, b = len(_text(before[on])), len(_text(hit)) if hit else 0
        row["chars"] = [a, b]
        if case.get("shorter"):
            checks.append(b < a)
        if case.get("not_shorter"):
            checks.append(b >= a)
        if case.get("has") and hit:
            found = [w.lower() in _text(hit).lower() for w in case["has"]]
            checks.append(any(found) if case.get("any") else all(found))
        if case.get("part"):
            checks.append(bool(hit) and any(p.get("t") == case["part"] for p in hit.get("parts") or []))
        if case.get("notes"):
            checks.append(bool(hit) and bool((hit.get("notes") or "").strip()))
        if case.get("title"):
            checks.append(bool(hit) and hit.get("title", "").strip().lower() == case["title"].lower())
    if "count" in case:
        row["added"] = len(after) - len(before)
        checks.append(row["added"] == case["count"])
        row["others_kept"] = all(i in after and _text(after[i]) == _text(before[i]) for i in before)
        checks[0] = row["others_kept"]
    row["ok"] = all(checks)
    return row


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="out/office_edit_eval.json")
    ap.add_argument("--only", default="")
    args = ap.parse_args()
    if not os.environ.get("BIRD_BASE_URL"):
        print("set BIRD_BASE_URL (and BIRD_MODEL, BIRD_API_KEY): this script calls the real endpoint")
        return 2
    os.environ.setdefault("BIRD_RATE_LIMIT", "0")
    import canvas_eval
    from fastapi.testclient import TestClient

    from birds.canvas import dsl
    from birds.web.entry import create_app_from_env

    only = {x for x in args.only.split(",") if x}
    base = {"deck": dsl.parse(canvas_eval.BASE_DECK, "deck", "fr"), "doc": dsl.parse(DOC, "doc", "fr")}
    rows = []
    with TestClient(create_app_from_env()) as client:
        for case in CASES:
            if only and case["id"] not in only:
                continue
            old = base[case["kind"]]
            canvas = {"aid": "a0000000000e1", "version": 1, "doc": old}
            if case.get("target"):
                canvas["target"] = old["blocks"][case["on"]]["id"]
            body = {"messages": [{"role": "user", "content": case["ask"]}], "lang": case.get("lang", "fr"),
                    "canvas": canvas}  # fmt: skip
            t0 = time.monotonic()
            r = client.post("/api/chat", json=body)
            events = [json.loads(f[6:]) for f in r.text.split("\n\n") if f.startswith("data: ")]
            finals = [e for e in events if e.get("type") == "canvas" and e.get("phase") == "final"]
            answer = next((e for e in events if e.get("type") == "answer"), {})
            sugg = next((e for e in events if e.get("type") == "suggestions"), {})
            chips = list(sugg.get("items") or sugg.get("suggestions") or answer.get("chips") or [])
            new = finals[-1]["doc"] if finals else None
            row = {"id": case["id"], "ask": case["ask"], "seconds": round(time.monotonic() - t0, 1),
                   **judge(case, old, new, chips), "chat": str(answer.get("content") or "")[:200]}  # fmt: skip
            rows.append(row)
            print(json.dumps({k: row[k] for k in row if k not in ("ask", "chat")}, ensure_ascii=False), flush=True)
    n = len(rows)
    summary = {"cases": n, "ok": sum(r["ok"] for r in rows), "version": sum(r["version"] for r in rows),
               "others_kept": sum(bool(r.get("others_kept")) for r in rows), "chips": sum(r["chips"] for r in rows),
               "by_kind": {k: f"{sum(r['ok'] for r in rows if r['id'].startswith(k))}/"
                              f"{sum(1 for r in rows if r['id'].startswith(k))}" for k in ("deck", "doc")}}  # fmt: skip
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({"summary": summary, "rows": rows}, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
