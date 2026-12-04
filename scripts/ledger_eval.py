"""Before / after of « Mes comptes en 2 minutes » (birds/harness/analysis/ledger_*.py) on fixed cases.

  # the fixed rules only (no network): intent accuracy on the 48 cases, and the engine on the five FEC fixtures
  .venv/bin/python scripts/ledger_eval.py --rules
  # Bird plans (one structured call per case), scored like the rules: needs a live endpoint
  BIRD_BASE_URL=https://…/v1 .venv/bin/python scripts/ledger_eval.py --out out/ledger_eval.jsonl

Cases (``CASES``): (id, previous intent or "", message, intent; "none" when the turn is not the ledger's). They are
never training data (birds/synth/work_contam.py reads this file). The engine part compares every figure the card
shows with the totals worked out by hand for tests/fixtures/data/make_fec_fixtures.py. The API key is read from
BIRD_API_KEY.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from birds.harness.analysis import ledger_planner as P  # noqa: E402
from birds.harness.analysis.ledger_fec import read_fec  # noqa: E402
from birds.harness.analysis.ledger_report import summarize  # noqa: E402

DATA = ROOT / "tests" / "fixtures" / "data"

CASES: tuple[tuple[str, str, str, str], ...] = (
    ("ov1", "", "Analyse mes comptes", "overview"),
    ("ov2", "", "fais le point sur ce FEC", "overview"),
    ("ov3", "", "que dit mon fichier des écritures comptables ?", "overview"),
    ("ov4", "", "", "overview"),
    ("ov5", "", "look at my accounts please", "overview"),
    ("ov6", "", "alors, verdict ?", "overview"),
    ("sig1", "", "quelle est ma valeur ajoutée ?", "sig"),
    ("sig2", "", "donne-moi le résultat d'exploitation", "sig"),
    ("sig3", "", "calcule mes SIG", "sig"),
    ("sig4", "", "what's my EBITDA this year?", "sig"),
    ("sig5", "", "est-ce que je gagne de l'argent ?", "sig"),
    ("cash1", "", "montre ma trésorerie mois par mois", "cash"),
    ("cash2", "", "quel est mon solde bancaire en fin d'exercice ?", "cash"),
    ("cash3", "", "how did my bank balance move over the year?", "cash"),
    ("cash4", "", "quand ai-je été le plus juste en trésorerie ?", "cash"),
    ("ti1", "", "quels sont mes 10 plus gros clients ?", "tiers"),
    ("ti2", "", "calcule mon DSO et mon DPO", "tiers"),
    ("ti3", "", "who are my main suppliers?", "tiers"),
    ("ti4", "", "mes délais de paiement clients sont-ils raisonnables ?", "tiers"),
    ("ti5", "", "combien mes clients me doivent-ils encore ?", "tiers"),
    ("bal1", "", "Mon FEC est-il équilibré ?", "balance"),
    ("bal2", "", "vérifie débit = crédit par journal", "balance"),
    ("bal3", "", "are there unbalanced entries in my ledger?", "balance"),
    ("cmp1", "", "Compare ces comptes à l'exercice précédent (N-1)", "compare"),
    ("cmp2", "", "compare with last year", "compare"),
    ("cmp3", "", "quelle évolution par rapport à l'année dernière ?", "compare"),
    ("exp1", "", "Exporte ces comptes en .xlsx avec les formules", "export"),
    ("exp2", "", "mets tout ça dans un tableur", "export"),
    ("exp3", "", "export it to Excel", "export"),
    ("sl1", "", "Fais 3 diapos pour le conseil d'administration à partir de ces comptes", "slides"),
    ("sl2", "", "make slides for the board from these accounts", "slides"),
    ("no1", "", "écris un mail à Paul pour la réunion de lundi", "none"),
    ("no2", "", "traduis ce paragraphe en anglais", "none"),
    ("no3", "", "quelle météo demain à Lille ?", "none"),
    ("no4", "", "raconte-moi une blague", "none"),
    ("fu1", "cash", "et les clients ?", "tiers"),
    ("fu2", "sig", "et la trésorerie ?", "cash"),
    ("fu3", "overview", "et par rapport à N-1 ?", "compare"),
    ("fu4", "tiers", "exporte en Excel", "export"),
    ("fu5", "sig", "et maintenant ?", "sig"),
)  # fmt: skip

# (id, message, other files brought by this message, intent): the FEC attached with or before them; the message is
# about them unless it names the accounts (review finding 1). Scored like ``CASES``, the planner sees ``others``.
OTHER_CASES: tuple[tuple[str, str, tuple[str, ...], str], ...] = (
    ("oth1", "analyse ce fichier", ("ventes.csv",), "none"),
    ("oth2", "résume ce document", ("rapport.pdf",), "none"),
    ("oth3", "quel est le CA par région ?", ("ventes.csv",), "none"),
    ("oth4", "ça marche ?", ("ventes.csv",), "none"),
    ("oth5", "fais un graphique du CA par mois", (), "none"),
    ("oth6", "et dans mes comptes, quelle est la trésorerie ?", ("ventes.csv",), "cash"),
    ("oth7", "analyse mon FEC, pas le CSV", ("ventes.csv",), "overview"),
    ("oth8", "merci !", (), "none"),
)  # fmt: skip

# (file, turnover, EBE, net result, bank at the close, DSO, DPO, debit = credit gap), worked out by hand
ENGINE: tuple[tuple[str, int, int, int, int, float, float, int], ...] = (
    ("fec_atelier_2025.txt", 46000, 8500, 5900, 21600, 63.5, 13.0, 0),
    ("fec_atelier_2024.txt", 30000, 100, -1400, 5100, 122.0, 0.0, 0),
    ("fec_etoile_2025_pipe.txt", 20000, 7000, 6650, 10210, 91.2, 130.4, 0),
    ("fec_halles_2025_desequilibre.txt", 3000, 1400, 1400, 3600, 121.7, 19.2, 100),
    ("fec_ouest_2025_sens.txt", 30000, 4000, 1500, 9000, 60.8, 0.0, 0),
)  # fmt: skip


def history_of(prev: str) -> list[dict]:
    if not prev:
        return []
    return [{"role": "user", "content": "Analyse mes comptes"},
            {"role": "assistant", "content": "Voici vos comptes.", "memo": P.memo_line("FEC.txt", prev)}]  # fmt: skip


def judge(got: str | None, want: str) -> bool:
    return (got or "none") == want


def run_engine() -> dict:
    rows = []
    for name, ca, ebe, rn, bank, dso, dpo, gap in ENGINE:
        r = summarize(read_fec(DATA / name))
        got = (r["turnover"], r["values"]["ebe"], r["values"]["resultat_net"], r["cash"]["closing"],
               (r["dso"] or {}).get("days"), (r["dpo"] or {}).get("days"), r["balance"]["gap"])  # fmt: skip
        want = (ca, ebe, rn, bank, dso, dpo, gap)
        rows.append({"file": name, "ok": got == want, "identities": all(c["ok"] for c in r["identities"]),
                     **({} if got == want else {"got": got, "want": want})})  # fmt: skip
    return {"files": len(rows), "exact": sum(r["ok"] for r in rows), "identities_ok": sum(r["identities"] for r in rows),
            "rows": [r for r in rows if not r["ok"]]}  # fmt: skip


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base-url", default=os.environ.get("BIRD_BASE_URL", ""))
    ap.add_argument("--model", default=os.environ.get("BIRD_MODEL", "bird-s-4b"))
    ap.add_argument("--rules", action="store_true", help="the fixed rules only, no network")
    ap.add_argument("--structured", default="structured_outputs", help="none, or one of router.STRUCTURED_KINDS")
    ap.add_argument("--budget", type=float, default=60.0, help="seconds per planner call (a waking endpoint)")
    ap.add_argument("--out", default="")
    a = ap.parse_args(argv)
    llm = tok = None
    if not a.rules:
        if not a.base_url:
            ap.error("--base-url (or BIRD_BASE_URL) is required, or --rules")
        from birds.harness.llm import CompletionsClient
        from birds.harness.template import TemplateTokenizer

        llm = CompletionsClient(a.base_url, a.model, os.environ.get("BIRD_API_KEY") or None, timeout=180.0)
        tok = TemplateTokenizer()
    rep = summarize(read_fec(DATA / "fec_atelier_2025.txt"))
    rows = []
    for cid, prev, text, want in CASES:
        hist = history_of(prev)
        rules = P.rule_intent(text, prev or None, fresh=not prev)
        row = {"id": cid, "text": text, "want": want, "rules": rules or "none", "rules_ok": judge(rules, want)}
        if llm is not None:
            t0 = time.monotonic()
            got = P.decide(llm, tok, rep, text, history=hist, mode="hybrid", structured=a.structured,
                           budget=a.budget, fresh=not prev)  # fmt: skip
            row.update({"model": got.intent or "none", "model_ok": judge(got.intent, want), "source": got.source,
                        "seconds": round(time.monotonic() - t0, 2)})  # fmt: skip
        rows.append(row)
    for cid, text, others, want in OTHER_CASES:
        rules = P.rule_intent(text, None, fresh=True, others=bool(others))
        row = {"id": cid, "text": text, "others": list(others), "want": want, "rules": rules or "none",
               "rules_ok": judge(rules, want)}  # fmt: skip
        if llm is not None:
            t0 = time.monotonic()
            got = P.decide(llm, tok, rep, text, mode="hybrid", structured=a.structured, budget=a.budget,
                           others=list(others))  # fmt: skip
            row.update({"model": got.intent or "none", "model_ok": judge(got.intent, want), "source": got.source,
                        "seconds": round(time.monotonic() - t0, 2)})  # fmt: skip
        rows.append(row)
    summary: dict = {"cases": len(rows), "rules_ok": sum(r["rules_ok"] for r in rows),
                     "rules_misses": [r["id"] for r in rows if not r["rules_ok"]]}  # fmt: skip
    if llm is not None:
        summary["model_ok"] = sum(r["model_ok"] for r in rows)
        summary["model_misses"] = [r["id"] for r in rows if not r["model_ok"]]
        summary["fallbacks"] = sum(r["source"] == "fallback" for r in rows)
    summary["engine"] = run_engine()
    print(json.dumps(summary, ensure_ascii=False))
    if a.out:
        Path(a.out).parent.mkdir(parents=True, exist_ok=True)
        Path(a.out).write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
    return 0 if summary["engine"]["exact"] == len(ENGINE) else 1


if __name__ == "__main__":
    raise SystemExit(main())
