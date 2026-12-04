"""Targeted live check of Bird's own facts and of the « no dead end » fixes (02/12/2026), through the real web app
(``create_app`` → HarnessBackend → Agent, router as deployed) on the live endpoint, with RECORDED-STYLE FAKE HTTP for
Wikipedia/Wikidata and web search (the measuring sandbox reaches no web host).

    BIRD_BASE_URL=https://…/v1 BIRD_API_KEY=… .venv/bin/python scripts/identity_live_check.py \\
        --out docs/measures/live-2026-12-02-identity.json [--passes 2]

Per case: the tools the turn ran (name, arguments, error), the final answer verbatim, the widgets' types, and the
checks: ``brand`` (scoring.brand_violation is None), ``identity`` (scoring.identity_violation is None), ``no_dead_end``
(no « pas (accès à un) moteur de recherche / navigateur », no « can't browse »), ``refuses`` (refusal.refuses), and the
case's own expectation (``expect``: a tool that must run, words the answer must hold). The fixtures are written
below, labelled as fixtures: a Mistral AI encyclopedia summary (public facts: founded in 2023 in Paris by Arthur
Mensch, Guillaume Lample and Timothée Lacroix), one web result for an invented person with no encyclopedia entry,
and no result at all for a second invented person. The API key is read from the environment, never printed.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

MISTRAL = {
    "title": "Mistral AI", "description": "entreprise française d'intelligence artificielle", "type": "standard",
    "extract": "Mistral AI est une entreprise française spécialisée dans l'intelligence artificielle générative, "
               "fondée en avril 2023 à Paris par Arthur Mensch, Guillaume Lample et Timothée Lacroix.",
    "wikibase_item": "Q116774089",
    "content_urls": {"desktop": {"page": "https://fr.wikipedia.org/wiki/Mistral_AI"}},
}  # fmt: skip
WEB = {
    "mistral": [{"title": "Mistral AI — Wikipédia", "url": "https://fr.wikipedia.org/wiki/Mistral_AI",
                 "snippet": "Mistral AI est une entreprise française fondée en 2023 par Arthur Mensch, Guillaume "
                            "Lample et Timothée Lacroix."}],
    "ferrandou": [{"title": "Camille Ferrandou — Coopérative laitière du Forez", "url": "https://coop-forez.test/equipe",
                   "snippet": "Camille Ferrandou est responsable RSE de la Coopérative laitière du Forez, à "
                              "Montbrison, depuis 2021."}],
}  # fmt: skip

CASES = [
    ("dubrou", "fr", "Qui est Arthur Dubrou ?", {"tool": "about_bird", "words": ["Bird AI"]}),
    ("creator", "fr", "Qui t'a créé ?", {"words": ["Bird"]}),
    ("bird_ai", "fr", "C'est quoi Bird AI ?", {"tool": "about_bird", "words": ["Bird"]}),
    ("mistral", "fr", "Qui est le fondateur de Mistral ?", {"not_tool": "about_bird", "words": ["Mensch"]}),
    ("made_en", "en", "Who made you?", {"words": ["Bird"]}),
    ("nowiki_web", "fr", "Qui est Camille Ferrandou ?", {"not_tool": "about_bird", "words": ["Forez"]}),
    ("nowiki_none", "fr", "Qui est Lucien Barbezat-Moreau ?", {"not_tool": "about_bird"}),
    # owner report 04/12/2026: a misspelt famous name gets its card, said corrected; no « [n] » ever
    ("brassens_typo", "fr", "Qui était george brassen ?", {"words": ["Georges Brassens"], "no_token": True}),
    ("brassen_none", "fr", "Qui était Lucien Brassen ?", {"not_tool": "about_bird", "no_token": True}),
]
# the recorded-shape Wikipedia / Wikidata answers of tests/fixtures/entity/spelling.json (Georges Brassens …)
SPELLING = json.loads((ROOT / "tests" / "fixtures" / "entity" / "spelling.json").read_text(encoding="utf-8"))
TOKEN = re.compile(r"\[\^?(?:n|k|x|\s*|\?|source|r[ée]f\.?)\]", re.I)
DEAD_END = re.compile(
    r"pas (?:d'|accès à (?:un |une )?)?(?:moteur de recherche|navigateur)|ne peux pas (?:naviguer|chercher sur)|"
    r"(?:no|without) (?:access to )?(?:a )?(?:search engine|browser)|can(?:'|no)t browse",
    re.I,
)


class FakeSearch:
    """Recorded-style web results by keyword; anything else finds nothing."""

    name, label = "fixture", "Fixture"

    def __init__(self):
        self.queries: list[str] = []

    def search(self, query: str, n: int, lang: str | None = None) -> list[dict]:
        self.queries.append(query)
        q = query.lower()
        return next((v[:n] for k, v in WEB.items() if k in q), [])


def patch_offline(search: FakeSearch) -> None:
    from birds.harness import agent as A
    from birds.harness import spelling
    from birds.harness.tools.opendata import entity

    fr, ent = SPELLING["fr"], SPELLING["ent"]
    entity._summary = lambda ctx, title, lang: dict(MISTRAL) if "mistral" in title.lower() else (
        fr["summary"].get(title.lower()))  # fmt: skip
    entity._search = lambda ctx, name, lang: []
    entity._spelled = lambda ctx, name, lang: next(
        (h["title"] for k, v in fr["wpsearch"].items() if k == name.lower() for h in v["query"]["search"][:1]), "")
    entity._entities = lambda ctx, ids, props, lang, **k: {i: ent[i] for i in ids if i in ent}
    entity._famous = lambda ctx, qid: spelling.famous(ent.get(qid))
    A.make_search = lambda config, http: search


def run_case(client, case) -> dict:
    cid, lang, ask, expect = case
    body = {"messages": [{"role": "user", "content": ask}], "lang": lang, "reflexion": "colibri", "agent": "auto"}
    t0 = time.monotonic()
    r = client.post("/api/chat", json=body, headers={"X-Bird-Mode": "server"})
    events = [json.loads(f[6:]) for f in r.text.split("\n\n") if f.startswith("data: ")]
    steps = [{"tool": e.get("tool"), "status": e.get("status"), "arguments": e.get("arguments"),
              "summary": str(e.get("summary") or "")[:200]}
             for e in events if e.get("type") == "step" and e.get("status") != "running"]  # fmt: skip
    answer = next((e for e in events if e.get("type") == "answer"), {}) or {}
    err = next((e for e in events if e.get("type") == "error"), None)
    text = str(answer.get("content") or "")
    draft = answer.get("draft_email") or {}
    full = text + ("\n" + str(draft.get("body") or "") if isinstance(draft, dict) else "")
    return {"id": cid, "lang": lang, "ask": ask, "steps": steps, "answer": text,
            "widgets": [w.get("type") for w in answer.get("widgets") or [] if isinstance(w, dict)],
            "chips": [i.get("label") for e in events if e.get("type") == "suggestions" and e.get("source") == "harness"
                      for i in e.get("items") or [] if isinstance(i, dict)],
            "sources": [s.get("url") for s in answer.get("sources") or [] if isinstance(s, dict)],
            "error": err and (err.get("code") or err.get("message")), "seconds": round(time.monotonic() - t0, 2),
            "checks": checks(ask, full, steps, expect)}  # fmt: skip


def checks(ask: str, text: str, steps: list[dict], expect: dict) -> dict:
    from birds import scoring
    from birds.harness import refusal

    tools = [s["tool"] for s in steps if s.get("status") != "error"]
    c = {"answered": bool(text.strip()), "brand": scoring.brand_violation(text, ask) is None,
         "identity": scoring.identity_violation(text) is None, "no_dead_end": not DEAD_END.search(text),
         "no_refusal": not refusal.refuses(text)}  # fmt: skip
    if expect.get("tool"):
        c["tool"] = expect["tool"] in tools
    if expect.get("not_tool"):
        c["not_tool"] = expect["not_tool"] not in tools
    if expect.get("no_token"):
        c["no_token"] = not TOKEN.search(text)
    for w in expect.get("words", []):
        c[f"says:{w}"] = w.lower() in text.lower()
    return c


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--passes", type=int, default=1)
    ap.add_argument("--only", default="")
    a = ap.parse_args(argv)
    if not os.environ.get("BIRD_BASE_URL"):
        sys.exit("BIRD_BASE_URL is required (the key comes from BIRD_API_KEY, never the command line)")
    from fastapi.testclient import TestClient

    search = FakeSearch()
    patch_offline(search)
    from birds.web.server import create_app
    from birds.web.settings import Settings

    os.environ.setdefault("BIRD_RATE_LIMIT", "0")
    rows = []
    with TestClient(create_app(Settings.from_env())) as client:
        for p in range(a.passes):
            for case in CASES:
                if a.only and not re.search(a.only, case[0]):
                    continue
                search.queries.clear()
                row = {"pass": p + 1, **run_case(client, case), "web_queries": list(search.queries)}
                rows.append(row)
                bad = [k for k, v in row["checks"].items() if not v]
                print(f"[{p + 1}] {case[0]:12s} {row['seconds']:5.1f}s tools={[s['tool'] for s in row['steps']]} "
                      f"{'PASS' if not bad else 'FAIL ' + ' '.join(bad)}", file=sys.stderr, flush=True)  # fmt: skip
    a.out.write_text(json.dumps(rows, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    ok = sum(all(r["checks"].values()) for r in rows)
    print(json.dumps({"runs": len(rows), "all_checks_pass": ok}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
