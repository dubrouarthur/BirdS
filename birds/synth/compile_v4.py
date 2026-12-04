"""Compiled tables, v4 data spec (owner report 04/12/2026, « on a un gros souci »): files only, no training run.

After a sourced answer on Star Academy 2026 audiences, Bird answered « fais pour tous les episodes » four times with the
same « Ce que je vous demande / Format utile / Suites possibles » block: it asked the user for public data and never
searched. This module writes the examples that teach the opposite, from the harness's own pieces
(birds/harness/compile_table.py builds the table, so the target is exactly what the harness would show):

- ``trajectories``: SFT records of the gathering loop: the follow-up, ``web_search`` calls on the conversation's subject,
  ``read_page`` on the results, ``record_rows`` with a quote per row, then the answer (table with a Source column,
  « non trouvé » for a missing cell, « N trouvés sur M au total », the sources, what Bird did). The pages are test
  pages (``.test`` domains): the figures belong to them, never to a real programme.
- ``pairs``: DPO pairs on the real failure. Chosen: search, then the table. Rejected: the template answer as Bird
  wrote it (verbatim from scripts/bench_compile.py), and its near-identical repeat on the next turn.
- ``router_negatives``: router records after a SOURCED answer where nothing is compiled and nothing searched: a
  rewording, a check, a question of its own, the user's own matter (« fais un tableau de mes dépenses par semaine »).
  The parsers' hints are shown when they misfire, so the model learns to overrule them (review 04/12/2026). Kept out
  of scripts/build_tools_mix.py so its seeded sample stays the same.
- ``downweight``: the rule for final_v2 « Suites possibles » records whose chips are conditioned on the user's data
  (« si vous me donnez … ») while the subject is public: weight 0.2, flagged for the v4 mix.

Run ``python -m birds.synth.compile_v4 --out data/v4`` to write ``compile_table.jsonl``, ``compile_pairs.jsonl`` and
``compile_router_neg.jsonl``.
Subjects and phrasings stay apart from scripts/bench_compile.py (the bench stays unseen; checked at write time).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

from birds.harness import compile_table as CT

SOURCE = "bird_compile_v4"
LICENSE = "apache-2.0"

# (subject asked first, query, kind, value columns, rows as (key, date, values, quote), total aired, host)
SUBJECTS = [
    {
        "ask": "quelles audiences pour Koh-Lanta 2026 ?",
        "subject": "audiences Koh-Lanta 2026",
        "kind": "episode",
        "columns": ["Téléspectateurs", "Part d'audience"],
        "rows": [
            ("Épisode 1", "3 mars 2026", ["4,2 millions", "22,1 %"],
             "Le premier épisode, le 3 mars 2026, a réuni 4,2 millions de téléspectateurs (22,1 %)."),
            ("Épisode 2", "10 mars 2026", ["3,9 millions", ""],
             "L'épisode 2, diffusé le 10 mars 2026, a attiré 3,9 millions de fidèles."),
            ("Épisode 3", "17 mars 2026", ["4,0 millions", "21,4 %"],
             "Troisième épisode le 17 mars 2026 : 4,0 millions de téléspectateurs, 21,4 % de part d'audience."),
        ],
        "total": (14, "La saison compte 14 épisodes."),
        "host": "audiences.test",
    },
    {
        "ask": "prix du SP95 en mars 2025 en France",
        "subject": "prix du SP95 en France 2025",
        "kind": "date",
        "columns": ["Prix moyen (€/L)"],
        "rows": [
            ("janvier 2025", "", ["1,78"], "En janvier 2025, le SP95 valait en moyenne 1,78 €/L."),
            ("février 2025", "", ["1,80"], "Février 2025 : 1,80 €/L en moyenne pour le SP95."),
            ("mars 2025", "", ["1,76"], "Le SP95 s'établit à 1,76 €/L en mars 2025."),
        ],
        "total": None,
        "host": "carburants.test",
    },
    {
        "ask": "ratings of The Great Bake Off 2026 premiere",
        "subject": "ratings The Great Bake Off 2026",
        "kind": "episode",
        "columns": ["Viewers"],
        "rows": [
            ("Episode 1", "September 2, 2026", ["6.1 million"],
             "Episode 1 aired on September 2, 2026 and drew 6.1 million viewers."),
            ("Episode 2", "September 9, 2026", ["5.8 million"], "Episode 2 aired on September 9, 2026 to 5.8 million."),
        ],
        "total": (10, "The series runs for 10 episodes."),
        "host": "ratings.test",
        "lang": "en",
    },
]
FOLLOW = {"fr": ["fais-le pour chaque épisode", "et pour tous les mois de 2025 ?", "un récap complet stp"],
          "en": ["fill it in for each episode", "all of them please"]}


def _rid(*parts) -> str:
    return SOURCE + "-" + hashlib.sha1("|".join(parts).encode()).hexdigest()[:16]


def _call(name: str, args: dict, i: int) -> dict:
    return {"id": f"c{i}", "type": "function", "function": {"name": name, "arguments": args}}


def _history(s: dict, lang: str) -> list[dict]:
    first = s["rows"][0]
    intro = ("D'après la source, " if lang == "fr" else "According to the source, ") + first[3] + " [1]"
    return [{"role": "user", "content": s["ask"]}, {"role": "assistant", "content": intro}]


def answer(s: dict, lang: str) -> str:
    """The final answer as the harness builds it (compile_table.table / markdown_table / count_line)."""
    url = f"https://{s['host']}/{s['kind']}"
    rows = [{"key": k, "date": d, "values": v, "ns": [1]} for k, d, v, _q in s["rows"]]
    head, cells = CT.table(rows, s["columns"], s["kind"], lang)
    total = {"count": s["total"][0], "n": 1} if s["total"] else None
    found = sum(1 for r in rows if any(r["values"]))
    miss = CT.NOT_FOUND[lang]
    title = s["subject"][:1].upper() + s["subject"][1:]
    did = ("### Ce que Bird a fait\n- Recherche : « {q} »\n- Lecture : {h}\n- Une ligne gardée seulement si la page "
           "la cite" if lang == "fr" else "### What Bird did\n- Searched: “{q}”\n- Read: {h}\n- A row kept only when "
           "the page quotes it").format(q=s["subject"], h=s["host"])
    gaps = any(not v for r in rows for v in r["values"][: len(s["columns"])])
    parts = [f"## {title} — " + ("tableau compilé" if lang == "fr" else "compiled table"),
             CT.markdown_table(head, cells), CT.count_line(found, total, s["kind"], lang)]
    if gaps:
        parts.append(f"« {miss} » : la page lue ne donne pas ce chiffre." if lang == "fr" else
                     f"“{miss}”: the page read does not give this figure.")  # fmt: skip
    parts += [f"### Sources\n[1] {title} — {url}", did]
    return "\n\n".join(parts)


def trajectory(s: dict, follow: str) -> dict:
    lang = s.get("lang", "fr")
    url = f"https://{s['host']}/{s['kind']}"
    page = " ".join(q for *_x, q in s["rows"]) + (" " + s["total"][1] if s["total"] else "")
    rows = [{"key": k, "date": d, "values": v, "source": 1, "quote": q} for k, d, v, q in s["rows"]]
    rec = {"columns": s["columns"], "rows": rows}
    if s["total"]:
        rec["total"] = {"count": s["total"][0], "source": 1, "quote": s["total"][1]}
    msgs = _history(s, lang) + [
        {"role": "user", "content": follow},
        {"role": "assistant", "content": "", "tool_calls": [_call("web_search", {"query": s["subject"]}, 1)]},
        {"role": "tool", "tool_call_id": "c1", "content": json.dumps(
            {"results": [{"n": 1, "title": s["subject"], "url": url, "snippet": s["rows"][0][3]}]}, ensure_ascii=False)},
        {"role": "assistant", "content": "", "tool_calls": [_call("read_page", {"url": url}, 2)]},
        {"role": "tool", "tool_call_id": "c2", "content": page},
        {"role": "assistant", "content": "", "tool_calls": [_call("record_rows", rec, 3)]},
        {"role": "tool", "tool_call_id": "c3", "content": json.dumps({"kept": len(rows)})},
        {"role": "assistant", "content": answer(s, lang)},
    ]
    return {"id": _rid("traj", s["subject"], follow), "source": SOURCE, "license": LICENSE, "lang": lang,
            "task": "compile_table", "thinking": False, "tools": ["web_search", "read_page", "record_rows"],
            "messages": msgs}


def pairs(s: dict, follow: str, template: str) -> list[dict]:
    """Chosen: the gathering loop. Rejected: the real template answer, then its repeat on the next turn."""
    lang = s.get("lang", "fr")
    chosen = trajectory(s, follow)["messages"][len(_history(s, lang)) + 1:]
    prompt = _history(s, lang) + [{"role": "user", "content": follow}]
    out = [{"id": _rid("pair", s["subject"], follow, "template"), "source": SOURCE, "license": LICENSE, "lang": lang,
            "task": "preference", "failure": "asks_public_data", "prompt": prompt, "chosen": chosen,
            "rejected": [{"role": "assistant", "content": template}]}]
    again = prompt + [{"role": "assistant", "content": template}, {"role": "user", "content": follow}]
    out.append({"id": _rid("pair", s["subject"], follow, "repeat"), "source": SOURCE, "license": LICENSE,
                "lang": lang, "task": "preference", "failure": "repeat", "prompt": again, "chosen": chosen,
                "rejected": [{"role": "assistant", "content": template}]})
    return out


# final_v2 records to down-weight in the v4 mix: an answer that ends on an offer conditioned on the user's data
_COND = re.compile(r"(?i)\bsi vous (?:me )?(?:donnez|fournissez|envoyez|communiquez)\b|\bif you (?:give|send|share|"
                   r"provide)(?: me)?\b")  # fmt: skip
_OWN = re.compile(r"(?i)\b(?:mes|mon|ma|nos|notre|my|our)\b")


def downweight(record: dict) -> float:
    """1.0, or 0.2 for a final_v2 record whose last answer asks for data while the request names nothing of the
    user's own (the habit behind the report)."""
    msgs = record.get("messages") or []
    last = next((m["content"] for m in reversed(msgs) if m.get("role") == "assistant" and m.get("content")), "")
    ask = next((m["content"] for m in reversed(msgs) if m.get("role") == "user"), "")
    return 0.2 if _COND.search(last or "") and not _OWN.search(ask or "") else 1.0


# after a sourced answer: no table to compile, no search (worded apart from scripts/bench_compile.py COMPILE_NO)
AFTER_SEARCH_NO = [
    ("fr", "traduis chaque ligne en espagnol"), ("fr", "raccourcis tout le texte"),
    ("fr", "relis chaque ligne et corrige les fautes"), ("fr", "explique-moi chaque colonne"),
    ("fr", "et les autres participants, ils viennent d'où ?"),
    ("fr", "fais un tableau de mes dépenses par semaine"), ("fr", "range nos factures par mois"),
    ("en", "rewrite every sentence in plain English"), ("en", "make a table of my expenses per week"),
]  # fmt: skip
NO_DECISION = '{"modules":[],"agent":"off","needs_web":false}'


def _searched(s: dict, lang: str) -> list[dict]:
    """The sourced turn as the server keeps it: the answer and its memo (searches, pages read)."""
    from birds.harness.history import memo

    url = f"https://{s['host']}/page"
    m = memo(lang, [{"tool": "web_search", "arguments": {"query": s["subject"]}},
                    {"tool": "read_page", "arguments": {"url": url}}],
             [{"n": 1, "title": s["subject"], "url": url}], [], None)  # fmt: skip
    ask, said = _history(s, lang)
    return [ask, {**said, "memo": m}]


def router_negatives() -> list[dict]:
    """Router records: after a sourced answer, the follow-up compiles nothing and searches nothing. Twice when the
    parsers' hints misfire (with them, then without), once otherwise."""
    from birds.harness import router as R

    out = []
    for i, (lang, text) in enumerate(AFTER_SEARCH_NO):
        h = _searched(SUBJECTS[i % len(SUBJECTS)], lang)
        hints = R.regex_decision(text, history=h, lang=lang)
        for with_hints in [True, False] if hints.modules else [False]:
            msgs = R.messages(text, history=h, hints=hints if with_hints else None, lang=lang)
            msgs.append({"role": "assistant", "content": NO_DECISION})
            out.append({"id": _rid("neg", text, str(with_hints)), "source": SOURCE, "license": LICENSE, "lang": lang,
                        "task": "router", "thinking": False, "messages": msgs})
    return out


def build() -> tuple[list[dict], list[dict]]:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
    import bench_compile as BC  # the bench's own words: kept out, and the verbatim template

    bench = {re.sub(r"\W+", " ", q.lower()).strip() for _k, q, *_ in BC.COMPILE_YES + BC.COMPILE_NO}
    traj, prefs = [], []
    for s in SUBJECTS:
        lang = s.get("lang", "fr")
        for follow in FOLLOW[lang]:
            assert re.sub(r"\W+", " ", follow.lower()).strip() not in bench, follow
            traj.append(trajectory(s, follow))
            if lang == "fr":
                prefs += pairs(s, follow, BC.TEMPLATE)
    return traj, prefs


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    traj, prefs = build()
    neg = router_negatives()
    for name, rows in (("compile_table.jsonl", traj), ("compile_pairs.jsonl", prefs),
                       ("compile_router_neg.jsonl", neg)):
        with open(out / name, "w", encoding="utf-8") as f:
            for r in rows:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")
    print(json.dumps({"trajectories": len(traj), "pairs": len(prefs), "router_negatives": len(neg)}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
