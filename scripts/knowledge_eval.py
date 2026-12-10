"""Retrieval quality of « Bases de connaissances » on a fixed set (docs/KNOWLEDGE.md, docs/measures/knowledge-*.md).

Run: .venv/bin/python scripts/knowledge_eval.py [--json out.json]  (no network, no model)

The set: 64 questions (FR 51, EN 13) on six fictional documents in every format a base takes
(tests/fixtures/knowledge/, built by scripts/knowledge_fixtures.py), each with the words its answer holds
(tests/evals/knowledge_cases.jsonl). Two bases: « small » (the six documents) and « large » (the same six among
Bird's own documentation, docs/*.md: 44 real, long French and English documents as distractors), with 8 more
questions whose answers sit deep inside those long documents (72 in all).

What is compared, each on the same passages (birds/harness/knowledge.passages):
- ``before``: what Bird did before bases existed. A project's file (4 at most, 60 000 characters each) was joined
  to the turn and read by read_file, whose result stops at ``max_result_chars`` (6 000 characters): the answer is
  visible only when its document fits a project and the answer sits in its first 6 000 characters. Counted
  generously: as if the right document were always among the project's 4 files and always opened.
- ``bm25_recall``: BM25 with the tokenizer of the conversations' recall (birds/web/workspace/recall.words).
- ``bm25_stem``: BM25 with the knowledge tokenizer (numbers kept, light FR/EN stemming), text only.
- ``bm25_fields``: the same, plus the passage's heading and the document's name (the shipped choice).
- ``trigram``: TF-IDF cosine over character 4-grams (a fuzzy matcher, no model).
- ``hybrid``: reciprocal-rank fusion of ``bm25_fields`` and ``trigram``.
- ``pipeline``: what a turn does: the browser preselects MAX_TURN_PASSAGES passages within MAX_TURN_CHARS with the
  person's message (static/knowledge-data.js, the same BM25), the tool ranks them again with the model's query and
  returns HITS passages within HIT_CHARS (here the query is the question itself).

Embeddings: none is measured, because no embedding model is available server-side (the hosted deployment ships
no model file; one would mean a download from a third party and an inference service). See the measure page.
"""

from __future__ import annotations

import argparse
import json
import math
import re
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from birds.harness import knowledge as K  # noqa: E402

CORPUS = ROOT / "tests" / "fixtures" / "knowledge"
CASES = ROOT / "tests" / "evals" / "knowledge_cases.jsonl"
BEFORE_CHARS = 6000  # birds/harness/config.Config.max_result_chars: what one read_file result shows the model
ATTACHMENT_CHARS = 60_000  # birds/web/settings.Settings.max_attachment_chars: a longer text file is refused


def corpus(large: bool) -> list[dict]:
    """Every passage of the base: {id, doc, doc_name, part, label, head, text}."""
    items = []
    names = sorted(p.name for p in CORPUS.iterdir() if p.is_file() and K.kind_of(p.name))
    files = [(n, (CORPUS / n).read_bytes()) for n in names]
    if large:  # Bird's own documentation, as it is in this commit: real long documents, French and English
        files += [(p.name, p.read_bytes()) for p in sorted((ROOT / "docs").glob("*.md"))]
    for d, (name, data) in enumerate(files):
        try:
            doc = K.read_document(name, data)
        except K.KnowledgeError:
            continue
        for p in K.passages(doc):
            items.append({**p, "doc": f"d{d}", "doc_name": name})
    return items


def gold(items: list[dict], case: dict) -> set[int]:
    must = K.fold(case["must"]).strip()
    return {i for i, p in enumerate(items) if p["doc_name"] == case["doc"] and must in K.fold(p["text"])}


# ---------------------------------------------------------------- retrievers (each: query -> ranked indexes)


def bm25_ranker(items: list[dict], tokenize, fields: bool):
    def terms(p):
        base = tokenize(p["text"])
        if fields:
            head = tokenize(p.get("head") or "")
            name = tokenize(re.sub(r"\.[a-z]+$", "", p["doc_name"]).replace("-", " ").replace("_", " "))
            base = base + head * K.HEAD_WEIGHT + name * K.NAME_WEIGHT
        return base

    docs = [terms(p) for p in items]
    tfs = []
    df: dict[str, int] = {}
    for ts in docs:
        c: dict[str, int] = {}
        for t in ts:
            c[t] = c.get(t, 0) + 1
        tfs.append(c)
        for t in c:
            df[t] = df.get(t, 0) + 1
    n, avg = len(docs), sum(len(d) for d in docs) / max(1, len(docs))

    def rank(query: str) -> list[int]:
        q = list(dict.fromkeys(tokenize(query)))
        scored = []
        for i, c in enumerate(tfs):
            s = 0.0
            for t in q:
                f = c.get(t, 0)
                if f:
                    idf = math.log(1 + (n - df[t] + 0.5) / (df[t] + 0.5))
                    s += idf * f * 2.2 / (f + 1.2 * (0.25 + 0.75 * len(docs[i]) / avg))
            if s:
                scored.append((-s, i))
        return [i for _, i in sorted(scored)]

    return rank


def trigram_ranker(items: list[dict]):
    def grams(text: str) -> dict[str, int]:
        t = " " + " ".join(K.fold(text).split()) + " "
        c: dict[str, int] = {}
        for i in range(len(t) - 3):
            g = t[i : i + 4]
            c[g] = c.get(g, 0) + 1
        return c

    vecs = [grams(p["text"] + " " + (p.get("head") or "")) for p in items]
    df: dict[str, int] = {}
    for v in vecs:
        for g in v:
            df[g] = df.get(g, 0) + 1
    n = len(vecs)
    idf = {g: math.log((n + 1) / (d + 1)) + 1 for g, d in df.items()}
    norms = [math.sqrt(sum((f * idf[g]) ** 2 for g, f in v.items())) or 1 for v in vecs]

    def rank(query: str) -> list[int]:
        q = grams(query)
        qn = math.sqrt(sum((f * idf.get(g, 0)) ** 2 for g, f in q.items())) or 1
        scored = []
        for i, v in enumerate(vecs):
            s = sum(f * idf.get(g, 0) * v.get(g, 0) * idf.get(g, 0) for g, f in q.items() if g in v)
            if s:
                scored.append((-s / (qn * norms[i]), i))
        return [i for _, i in sorted(scored)]

    return rank


def rrf(*rankers, k: int = 60):
    def rank(query: str) -> list[int]:
        score: dict[int, float] = {}
        for r in rankers:
            for pos, i in enumerate(r(query)[:100]):
                score[i] = score.get(i, 0) + 1 / (k + pos + 1)
        return [i for i, _ in sorted(score.items(), key=lambda x: -x[1])]

    return rank


def pipeline_ranker(items: list[dict]):
    """The browser's preselection (same BM25, its passage and character caps), then the tool's own ranking."""
    idx = K.Index(items)  # built once, as the browser keeps its base's index

    def rank(query: str) -> list[int]:
        pre, used = [], 0
        for _, i in idx.scores(query):
            size = len(items[i]["text"])
            if len(pre) >= K.MAX_TURN_PASSAGES or used + size > K.MAX_TURN_CHARS:
                break
            pre.append(i)
            used += size
        sub = [{**items[i], "_i": i} for i in pre]
        hits = K.fit(K.Index(sub).search(query, K.HITS))
        return [h["_i"] for h in hits]

    return rank


def before_ranker(items: list[dict]):
    """The right document read from its start, BEFORE_CHARS characters: every passage that starts in them."""
    by_doc: dict[str, list[int]] = {}
    for i, p in enumerate(items):
        by_doc.setdefault(p["doc_name"], []).append(i)

    def rank(query: str, doc: str) -> list[int]:
        seen, out = 0, []
        if sum(len(items[i]["text"]) for i in by_doc.get(doc, [])) > ATTACHMENT_CHARS:
            return []  # refused as a project's file: « an attached document is longer than 60 000 characters »
        for i in by_doc.get(doc, []):
            if seen >= BEFORE_CHARS:
                break
            out.append(i)
            seen += len(items[i]["text"])
        return out

    return rank


def evaluate(large: bool) -> dict:
    items = corpus(large)
    cases = [json.loads(line) for line in CASES.read_text(encoding="utf-8").splitlines() if line.strip()]
    cases = [c for c in cases if large or c.get("base") != "large"]  # a question on Bird's docs: the large base
    from birds.web.workspace.recall import words as recall_words

    t0 = time.perf_counter()
    rankers = {
        "bm25_recall": bm25_ranker(items, recall_words, False),
        "bm25_stem": bm25_ranker(items, K.words, False),
        "bm25_fields": bm25_ranker(items, K.words, True),
        "trigram": trigram_ranker(items),
    }
    rankers["hybrid"] = rrf(rankers["bm25_fields"], rankers["trigram"])
    rankers["pipeline"] = pipeline_ranker(items)
    build_s = time.perf_counter() - t0
    before = before_ranker(items)
    out = {"passages": len(items), "chars": sum(len(p["text"]) for p in items), "cases": len(cases),
           "docs": len({p["doc_name"] for p in items}), "build_s": round(build_s, 3), "scores": {}, "misses": {}}
    rows = {name: [] for name in ["before", *rankers]}
    timings = {name: 0.0 for name in rankers}
    for c in cases:
        g = gold(items, c)
        if not g:
            raise SystemExit(f"{c['id']}: no passage holds « {c['must']} »")
        rows["before"].append(1 if g & set(before(c["q"], c["doc"])) else None)
        for name, r in rankers.items():
            t = time.perf_counter()
            ranked = r(c["q"])
            timings[name] += time.perf_counter() - t
            pos = next((k + 1 for k, i in enumerate(ranked[:10]) if i in g), None)
            rows[name].append(pos)
            if pos is None or pos > 5:
                out["misses"].setdefault(name, []).append(c["id"])
    for name, got in rows.items():
        n = len(got)

        def at(k, got=got, n=n):
            return round(sum(1 for p in got if p is not None and p <= k) / n, 3)

        out["scores"][name] = {"hit@1": at(1), "hit@3": at(3), "hit@5": at(5),
                               "mrr@10": round(sum(1 / p for p in got if p) / n, 3) if name != "before" else None,
                               "ms_per_query": round(1000 * timings.get(name, 0) / n, 2) if name in timings else None}
        if name == "before":  # visible or not: there is no ranking
            out["scores"][name] = {"visible": at(1)}
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", help="write the measures to this file")
    args = ap.parse_args()
    report = {"small": evaluate(False), "large": evaluate(True)}
    for base, r in report.items():
        print(f"\n== base « {base} »: {r['docs']} documents, {r['passages']} passages, {r['chars']:,} characters, "
              f"{r['cases']} questions")  # fmt: skip
        for name, s in r["scores"].items():
            print(f"  {name:12s} " + "  ".join(f"{k} {v}" for k, v in s.items() if v is not None))
        for name, ids in r["misses"].items():
            if name in ("bm25_fields", "pipeline"):
                print(f"  misses@5 {name}: {', '.join(ids)}")
    if args.json:
        Path(args.json).write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
