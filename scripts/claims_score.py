"""Deterministic claims scorer of recorded deck / document runs (docs/measures/*.json), no model, no network.

For each item it counts what a reader could not check:
  unsupported_years   years 1000-2100 written in the file and found neither in the request nor in the recorded
                      sources / fetched text
  unsourced_quotes    quotations no recorded text carries, or attributed to a generic author (« auteur inconnu »,
                      « citation inspirée de », « Expert en … »)
  unsupported_names   proper names of two words or more absent from the request and the recorded texts (reported)
  unsourced_figures   figures (crew_checks.figures) in neither the request nor the recorded texts
  sources_n           sources listed (doc["sources"], or the « Sources » slide's lines)
  has_sources_part    a « Sources » slide or footnotes
  honesty_notice      the file or the chat says nothing was found / it is unverified

Recorded runs keep the file and the request; most keep no fetched page, so a figure or a year a page carried counts
as unsupported here (an upper bound; the live arm of grounding_eval.py records the corpus).

    python scripts/claims_score.py docs/measures/deck-eval-2026-11-28-after3.json [more.json] [--json]
"""

from __future__ import annotations

import ast
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from birds.harness import crew_checks as cc  # noqa: E402

_HONEST = re.compile(
    r"je n'ai pas trouv|je n’ai pas trouv|aucune source|sans recherche|à vérifier|a verifier|non v[ée]rifi|"
    r"could not find|no source|not verified|unverified|written without research",
    re.I,
)


def _strings(v) -> list[str]:
    if isinstance(v, str):
        return [v]
    if isinstance(v, dict):
        return [s for k, x in v.items() if k not in ("media", "theme", "id", "layout", "kind", "v", "t", "tone")
                for s in _strings(x)]  # fmt: skip
    if isinstance(v, list | tuple):
        return [s for x in v for s in _strings(x)]
    return []


def _doc(item: dict) -> dict | None:
    raw = item.get("doc")
    if isinstance(raw, dict):
        return raw
    if isinstance(raw, str) and raw.startswith("{"):
        for parse in (json.loads, ast.literal_eval):
            try:
                d = parse(raw)
                return d if isinstance(d, dict) else None
            except (ValueError, SyntaxError):
                continue
    return None


def split(item: dict) -> tuple[list[str], list[str], int, bool]:
    """(body texts, sources texts, sources_n, has_sources_part) of one recorded item."""
    doc = _doc(item)
    if doc is not None:
        body, src = [], []
        listed = 0
        for b in doc.get("blocks") or []:
            parts = b.get("parts") or []
            if str(b.get("title") or "").strip().lower() == "sources":
                texts = _strings(parts)
                src += texts
                listed += sum(1 for t in texts if re.search(r"https?://", t))
                continue
            # a chart drawn from an official series (it carries its source) is tool data, not the model's claim
            src += [s for p in parts if p.get("t") == "chart" and p.get("source") for s in _strings(p)]
            body += [str(b.get("title") or "")] + _strings([p for p in parts if not (p.get("t") == "chart"
                                                                                     and p.get("source"))])
        body += [str(doc.get("title") or ""), str(doc.get("subtitle") or "")]
        sources = doc.get("sources") or []
        src += [f"{s.get('title', '')} {s.get('url', '')}" for s in sources if isinstance(s, dict)]
        src += [str(f.get("text") or "") for f in doc.get("footnotes") or [] if isinstance(f, dict)]
        part = bool(doc.get("footnotes")) or any(str(b.get("title") or "").strip().lower() == "sources"
                                                 for b in doc.get("blocks") or [])  # fmt: skip
        return body, src, len(sources) or listed, part
    raw = str(item.get("raw") or "")
    chunks = re.split(r"(?m)^\s*#\s+", raw)
    body, src, n, part = [], [], 0, False
    for ch in chunks:
        head = ch.split("\n", 1)[0].strip().lower()
        if head in ("sources", "références", "references"):
            part = True
            lines = [x for x in ch.split("\n")[1:] if x.strip()]
            src += lines
            n += sum(1 for x in lines if re.search(r"https?://|\[\d+\]", x))
        else:
            body.append(ch)
    return body, src, n, part


def score(item: dict) -> dict:
    body, src, n, part = split(item)
    ask = str(item.get("ask") or "")
    corpus = "\n".join(src) + "\n" + str(item.get("fetched") or "") + "\n" + str(item.get("corpus") or "")
    text = "\n".join(body)
    # the DSL's own lines (front matter, layout and picture keys) are not claims
    text = re.sub(r"(?mi)^\s*(?:title|subtitle|image|layout|theme|query|by|source|credit)\s*:.*$", "", text)
    years = cc.unsupported_dates(text, ask, corpus)
    quotes = [q for q in cc.quotations(text) if not cc.quote_supported(q, ask, corpus)]
    generic = len(re.findall(cc.GENERIC_AUTHOR, text))
    names = cc.unsupported_names(text, ask, corpus)
    figs = cc.unsupported(text, cc.allowed_figures(ask, corpus))
    chat = str(item.get("chat") or "")
    return {
        "n": str(item.get("n") or ""),
        "ask": ask[:80],
        "unsupported_years": len(years),
        "years": sorted(set(years))[:12],
        "unsourced_quotes": len(quotes) + generic,
        "generic_authors": generic,
        "unsupported_names": len(names),
        "names": names[:8],
        "unsourced_figures": len(figs),
        "sources_n": n,
        "has_sources_part": part,
        "honesty_notice": bool(_HONEST.search(text + "\n" + chat)),
    }


def load(path: str) -> list[dict]:
    d = json.load(open(path, encoding="utf-8"))
    if isinstance(d, dict):
        d = d.get("items") or d.get("results") or []
    return [x for x in d if isinstance(x, dict)]


def main(argv: list[str]) -> int:
    as_json = "--json" in argv
    paths = [a for a in argv if not a.startswith("--")]
    out = {}
    for p in paths:
        rows = [score(x) for x in load(p)]
        out[os.path.basename(p)] = rows
        if as_json:
            continue
        print(f"== {os.path.basename(p)}")
        print("  n  years quotes(gen) names figs src part honest  ask")
        for r in rows:
            print(f"  {r['n']:>2} {r['unsupported_years']:>5} {r['unsourced_quotes']:>3}({r['generic_authors']}) "
                  f"{r['unsupported_names']:>5} {r['unsourced_figures']:>4} {r['sources_n']:>3} "
                  f"{'y' if r['has_sources_part'] else 'n':>4} {'y' if r['honesty_notice'] else 'n':>6}  "
                  f"{r['ask'][:60]}")  # fmt: skip
        tot = {k: sum(r[k] for r in rows) for k in ("unsupported_years", "unsourced_quotes", "unsupported_names",
                                                    "unsourced_figures", "sources_n")}  # fmt: skip
        tot["has_sources_part"] = sum(r["has_sources_part"] for r in rows)
        tot["honesty_notice"] = sum(r["honesty_notice"] for r in rows)
        print("  total", tot, f"over {len(rows)} items")
    if as_json:
        print(json.dumps(out, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
