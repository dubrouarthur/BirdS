"""Builds tests/fixtures/figures_answer.json: two answers stored the way app.js stores them, whose ``figures`` report is
the one birds.harness.figures computes from the turn's tool results (kept beside each turn under ``_evidence``, so
tests/test_figures.py checks that the fixture is still what the module says). Run:

    .venv/bin/python tests/fixtures/figures_build.py
"""

from __future__ import annotations

import json
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from birds.harness import figures as F  # noqa: E402

TODAY = date(2026, 12, 4)
OUT = Path(__file__).with_name("figures_answer.json")

TURNS = [
    {
        "ask": "Quel est le prix de l'immobilier à Nantes ?",
        "steps": [{"tool": "get_statistics", "arguments": {"query": "prix immobilier Nantes"},
                   "summary": "Prix médians DVF, Nantes"}],
        "evidence": [
            {"origin": "tool", "label": "Statistiques publiques", "tool": "get_statistics", "text":
             "Nantes (44109) — appartements, 2025 : prix médian 3 412 €/m² ; 2024 : 3 568 €/m². Nombre de ventes "
             "2025 : 4 186. Maisons, 2025 : prix médian 3 905 €/m².",
             "source": {"label": "DVF — DGFiP", "url": "https://www.data.gouv.fr/fr/datasets/demandes-de-valeurs-foncieres/"},
             "license": {"label": "Licence Ouverte 2.0"}},
        ],
        "answer": "À Nantes, le prix médian des appartements est de **3 412 €/m²** en 2025, en baisse de 4,4 % sur un an "
        "(3 568 €/m² en 2024).\n\n- **Ventes** : 4 186 appartements vendus en 2025.\n- **Maisons** : 3 905 €/m², soit "
        "493 € de plus au mètre carré que les appartements.",
    },
    {
        "ask": "Compare ces deux devis de cuisine.",
        "steps": [{"tool": "read_file", "arguments": {"path": "devis-A.pdf"}, "summary": "2 pages lues"},
                  {"tool": "read_file", "arguments": {"path": "devis-B.pdf"}, "summary": "1 page lue"}],
        "evidence": [
            {"origin": "file", "label": "devis-A.pdf", "tool": "read_file", "text":
             "[page 1]\nCuisine Atelier Loire — devis n° 2026-118\n[page 2]\nTotal HT : 4 280,00 €\nTVA 20 % : 856,00 €\n"
             "Total TTC : 5 136,00 €\nLivraison prévue : 15/01/2027"},
            {"origin": "file", "label": "devis-B.pdf", "tool": "read_file", "text":
             "[page 1]\nMenuiserie Brière — devis 4471\nTotal HT : 3 950,00 €\nTVA 20 % : 790,00 €\nTotal TTC : 4 740,00 €\n"
             "Pose non comprise."},
        ],
        "answer": "Le **devis B** est le moins cher : **3 950 € HT**, contre 4 280 € HT pour le devis A, soit 330 € "
        "d'écart.\n\n| Devis | HT | TTC |\n| --- | --- | --- |\n| A — Atelier Loire | 4 280 € | 5 136 € |\n"
        "| B — Menuiserie Brière | 3 950 € | 4 740 € |\n\nAttention : le devis B ne comprend pas la pose, comptez "
        "environ 600 € de plus. Le devis A annonce une livraison le 15 janvier 2027 ; l'atelier existe depuis 1998.",
    },
    {
        # English, and a figure whose digits first appear in a reference the server skips (« Section 1500 »): the
        # page must underline the rent, not the section number (review of 04/12/2026)
        "lang": "en",
        "ask": "What does the lease say about the rent?",
        "steps": [{"tool": "read_file", "arguments": {"path": "lease.pdf"}, "summary": "1 page read"}],
        "evidence": [
            {"origin": "file", "label": "lease.pdf", "tool": "read_file", "text":
             "[page 1]\nResidential lease — Flat 4B\nMonthly rent: 1500\nSecurity deposit: 3000\nTerm: 12 months from "
             "01/02/2027"},
        ],
        "answer": "Section 1500 of the housing code does not apply here. The monthly rent is 1500 and the security "
        "deposit 3000, as in the lease; utilities add about 120 a month.",
    },
]


def main() -> int:
    turns = []
    for k, scn in enumerate(TURNS):
        ev = [F.Evidence(e["text"], origin=e["origin"], label=e["label"], tool=e["tool"], source=e.get("source"),
                         license=e.get("license")) for e in scn["evidence"]]  # fmt: skip
        report = F.reconcile(scn["answer"], ev, scn.get("lang", "fr"), today=TODAY)
        report["v"] = 1
        turns.append({"role": "user", "content": scn["ask"]})
        turns.append({
            "role": "assistant", "id": f"figfix{k}", "status": "done", "mode": "server", "thinking": True,
            "reflexion": "auto", "flight": {"level": "faucon", "auto": True}, "files": [], "error": None,
            "confirm": None, "feedback": None, "reasoning": "", "counted": True, "ts": 1795870196655 + k,
            "steps": [{"type": "step", "index": i, "tool": s["tool"], "arguments": s["arguments"], "status": "done",
                       "summary": s["summary"], "seconds": 0.2, "flags": [], "repairs": [], "info": {}, "code": None,
                       "preview": ""} for i, s in enumerate(scn["steps"])],  # fmt: skip
            "answer": {"content": scn["answer"], "sources": [], "draft_email": None, "stop_reason": "answer", "memo": "",
                       "images": [], "charts": [], "web_images": [], "code_checks": [], "widgets": [], "fallback": "",
                       "canvas": None, "reflexion": None, "figures": report},  # fmt: skip
            "_evidence": scn["evidence"],
            "_lang": scn.get("lang", "fr"),
        })
    OUT.write_text(json.dumps({"title": "Prix et devis", "today": TODAY.isoformat(), "turns": turns},
                              ensure_ascii=False, indent=1) + "\n", encoding="utf-8")  # fmt: skip
    for t in turns:
        if t["role"] == "assistant":
            f = t["answer"]["figures"]
            print(t["id"], {k: f[k] for k in ("found", "computed", "known", "unverified")},
                  [(i["raw"], i["status"]) for i in f["items"]])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
