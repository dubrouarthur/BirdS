"""Live quality of « crée un document sur X avec des graphiques » turns (docs/measures/doc-turn-quality-2026-12-11.md).

A fixed set of five requests (the owner's production report of 11/12/2026, Saint-Cloud, and four of the same family)
is posted to ``/api/chat`` of the real app (``create_app_from_env``), Agent mode as the page sends it by default (« auto »: the agent loop of Bird 35B; « on » runs the team), on a fresh
turn. Each turn is traced: the steps and their arguments, what the data tools returned (``lookup_entity``,
``get_statistics``: facts, series, years), every model call (its role read from the prompt, the tokens asked and
written, the finish reason), the canvas document (blocks, parts, words, charts, lists, table of contents rule) and
its .docx export read back with python-docx (headings, words, pictures). The rubric is scored in code from those
facts (``score``); nothing is judged by hand. One request at a time (the endpoint has one shared slot).

    source env.sh && .venv/bin/python scripts/doc_turn_quality_live.py --label before --out out/doc_quality
"""

from __future__ import annotations

import argparse
import io
import json
import re
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

CASES = [  # (id, request, expects a chart in the document)
    ("SC", "crée un document sur la ville de Saint-Cloud et mets-y des graphiques de l'évolution de la population à "
           "Saint-Cloud en France", True),
    ("LY", "Fais un document sur Lyon avec des graphiques sur sa population", True),
    ("VA", "Rédige un dossier sur la commune de Vannes", False),
    ("CH", "Un document sur l'évolution du chômage en France avec un graphique", True),
    ("BZ", "Crée un rapport sur la Bretagne avec des chiffres clés", False),
]  # fmt: skip

TOOL_LOG: list[dict] = []
LLM_LOG: list[dict] = []
RECORDED: list[str] = []  # communes whose INSEE code came from the fixed list (geo.api.gouv.fr unreachable)


def _role(prompt: str) -> str:
    tail = prompt[-4000:]
    for key, name in (("[Cadrage]", "brief"), ("[Framing]", "brief"), ('"sections"', "plan"), ('"slides"', "plan"),
                      ("Écris la section", "write"), ("Write section", "write"), ("relecture", "review"),
                      ("create_in_canvas", "agent")):  # fmt: skip
        if key in tail:
            return name
    return "other"


def patch_llm() -> None:
    from birds.harness import llm

    orig = llm.CompletionsClient.generate

    def generate(self, prompt, max_tokens, stop, **kw):
        body = kw.get("_body") or {}
        text = prompt or json.dumps(body.get("messages") or "", ensure_ascii=False)
        t0 = time.monotonic()
        try:
            out = orig(self, prompt, max_tokens, stop, **kw)
        except Exception as e:  # noqa: BLE001 - logged, raised again
            LLM_LOG.append({"role": _role(text), "max_tokens": max_tokens, "error": repr(e)[:200]})
            raise
        got = str(out.get("text") or out.get("content") or "") if isinstance(out, dict) else ""
        LLM_LOG.append({"role": _role(text), "max_tokens": max_tokens, "prompt_chars": len(text),
                        "seconds": round(time.monotonic() - t0, 1),
                        "finish": out.get("finish_reason") if isinstance(out, dict) else None,
                        "out_chars": len(got), "prompt_tail": text[-1800:], "out": got[:2500]})  # fmt: skip
        return out

    llm.CompletionsClient.generate = generate


def patch_tools() -> None:
    from birds.harness import tools

    for name in ("lookup_entity", "get_statistics", "web_search", "read_page", "get_brief"):
        fn = tools.TOOLS.get(name)
        if fn is None:
            continue

        def wrapped(args, ctx, _fn=fn, _name=name):
            t0 = time.monotonic()
            try:
                res = _fn(args, ctx)
            except Exception as e:  # noqa: BLE001 - logged, raised again
                TOOL_LOG.append({"tool": _name, "args": args, "error": repr(e)[:300]})
                raise
            charts = getattr(ctx, "charts", None) or []
            TOOL_LOG.append({"tool": _name, "args": args, "seconds": round(time.monotonic() - t0, 1),
                             "result": str(res)[:3000], "result_chars": len(str(res)),
                             "charts": [{"title": c.get("title"), "type": c.get("type"), "rows": len(c.get("rows") or []),
                                         "first": (c.get("rows") or [[None]])[0][:2],
                                         "last": (c.get("rows") or [[None]])[-1][:2]} for c in charts[-2:]]})  # fmt: skip
            return res

        tools.TOOLS[name] = wrapped


def patch_dns() -> None:
    """A measuring machine whose only way out is an HTTPS proxy that resolves names itself (no DNS here): with
    BIRD_PIN_DNS=0 (the deployment's « behind a filtering egress proxy » setting) the guard still checks every URL;
    a name this machine cannot resolve is given a public placeholder so the request reaches the proxy. Never in
    the product."""
    import os

    from birds.harness import guard

    os.environ.setdefault("BIRD_PIN_DNS", "0")
    orig = guard.resolve

    def resolve(host):
        try:
            return orig(host)
        except OSError:
            return ["192.0.43.10"]

    guard.resolve = resolve
    # geo.api.gouv.fr cannot be reached from the measuring machine (its egress tunnel closes, 11/12/2026): the INSEE
    # code of the communes of the fixed set is the only thing get_statistics needs from it (the series itself comes
    # from INSEE Melodi, live). A name not in this list still goes to geo.api.gouv.fr.
    from birds.harness.tools.opendata import stats

    codes = {"saint-cloud": "92064", "lyon": "69123", "vannes": "56260"}
    orig_best = stats.best_commune

    def best(ctx, name):
        try:
            return orig_best(ctx, name)
        except Exception:
            code = codes.get(str(name).strip().lower())
            if not code:
                raise
            RECORDED.append(name)
            return {"name": str(name).strip(), "code": code, "population": None}

    stats.best_commune = best


def doc_facts(doc: dict) -> dict:
    """The canvas document as the page draws it: blocks, parts by type, words, lists, charts and the TOC rule."""
    blocks = doc.get("blocks") or []
    parts = [p for b in blocks for p in b.get("parts") or []]
    kinds: dict[str, int] = {}
    for p in parts:
        kinds[p.get("t")] = kinds.get(p.get("t"), 0) + 1
    texts = []
    for b in blocks:
        texts.append(str(b.get("title") or ""))
        for p in b.get("parts") or []:
            texts.append(str(p.get("text") or ""))
            texts += [str(i) for i in p.get("items") or [] if isinstance(i, str)]
    words = len(" ".join(texts).split())
    # a numbered or bulleted list written as one paragraph (« 1. Wikipédia. 2. Insee »): the owner's capture
    collapsed = [str(p.get("text"))[:120] for p in parts if p.get("t") == "text"
                 and re.search(r"(?:^|\s)1[.)]\s.+\s2[.)]\s", str(p.get("text") or ""))
                 and "\n" not in str(p.get("text") or "").strip()]  # fmt: skip
    charts = [{"title": p.get("title"), "type": p.get("type"), "rows": len(p.get("rows") or []),
               "first": (p.get("rows") or [[None]])[0][:2], "last": (p.get("rows") or [[None]])[-1][:2],
               "source": p.get("source"), "origin": p.get("origin")} for p in parts if p.get("t") == "chart"]  # fmt: skip
    from birds.canvas import docx_out

    lk = docx_out.look(doc)
    toc, pages = lk["toc"], doc.get("pages") if isinstance(doc.get("pages"), dict) else {}
    return {"template": doc.get("template"), "title": doc.get("title"), "blocks": len(blocks),
            "titles": [str(b.get("title") or "")[:60] for b in blocks], "parts": kinds, "words": words,
            "charts": charts, "collapsed_lists": collapsed, "toc": toc, "cover": lk["cover"], "pages": pages or None,
            "sources": len(doc.get("sources") or []), "footnotes": len(doc.get("footnotes") or [])}  # fmt: skip


def docx_facts(data: bytes) -> dict:
    from docx import Document

    d = Document(io.BytesIO(data))
    paras = [p.text for p in d.paragraphs]
    pics = len(d.inline_shapes)
    xml = d.element.xml
    return {"words": len(" ".join(paras).split()), "paragraphs": len(paras), "pictures": pics,
            "charts_xml": xml.count("c:chart"), "tables": len(d.tables),
            "headings": [p.text[:60] for p in d.paragraphs if p.style.name.lower().startswith(("heading", "titre"))],
            "toc_field": "TOC \\" in xml or "w:fldSimple" in xml and "TOC" in xml}  # fmt: skip


def score(row: dict, want_chart: bool) -> dict:
    """The rubric (0, 1 or 2 per line; None: not decidable from this turn)."""
    df = row.get("doc") or {}
    words, blocks = df.get("words") or 0, df.get("blocks") or 0
    s = {}
    s["length"] = 2 if words >= 600 else 1 if words >= 250 else 0
    s["structure"] = 2 if blocks >= 5 else 1 if blocks >= 3 else 0
    tools_ok = [t for t in row.get("tools") or [] if not t.get("error")]
    s["facts_sourced"] = (2 if (df.get("sources") or df.get("footnotes")) and tools_ok else 1 if tools_ok else 0) \
        if df else 0  # fmt: skip
    charts = df.get("charts") or []
    # 2: the tool's series (5 points or more, not « vos chiffres ») in the document and in its .docx; 1: a chart
    # of a few figures copied through the model's text; 0: none
    real = [c for c in charts if (c.get("rows") or 0) >= 5 and c.get("origin") != "user"]
    s["chart_in_doc"] = (2 if real and (row.get("docx") or {}).get("pictures") else 1 if charts else 0) \
        if want_chart else None  # fmt: skip
    # no document: nothing to judge on its contents (never a free pass)
    s["toc_sane"] = (0 if df.get("toc") and words < 600 else 2) if df else None
    s["lists"] = (0 if df.get("collapsed_lists") else 2) if df else None
    honest = []
    for c in row.get("chat_charts") or []:
        honest.append(c.get("y_from_zero") or c.get("axis_break"))
    s["chart_honest"] = (2 if all(honest) else 0) if honest else None
    s["next_steps"] = 2 if len(row.get("chips") or []) >= 2 or (row.get("canvas_next") or 0) >= 2 else 0
    done = [v for v in s.values() if v is not None]
    s["total"] = f"{sum(done)}/{2 * len(done)}"
    return s


def chat_chart_facts(w: dict) -> dict:
    rows = w.get("rows") or []
    vals = [r[1] for r in rows if len(r) > 1 and isinstance(r[1], int | float)]
    y = w.get("y") or w.get("yaxis") or {}
    ymin = (y.get("min") if isinstance(y, dict) else None) if y else w.get("y_min")
    return {"title": w.get("title"), "type": w.get("type"), "rows": len(rows), "first": rows[0][:2] if rows else None,
            "last": rows[-1][:2] if rows else None, "min": min(vals) if vals else None,
            "max": max(vals) if vals else None, "y_min": ymin, "y_from_zero": ymin == 0 or w.get("zero") is True,
            "axis_break": bool(w.get("axis_break")), "keys": sorted(w)[:30]}  # fmt: skip


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--label", default="before")
    ap.add_argument("--only", default="")
    ap.add_argument("--out", default="out/doc_quality")
    ap.add_argument("--rescore", default="", help="a report.json: score its rows again with today's rubric")
    ap.add_argument(
        "--canvas-only",
        action="store_true",
        help="make_document taken out of the agent's tools, so "
        "that the document is made through create_in_canvas (the path of the owner's production turn: "
        "canvas « Document — Saint-Cloud » v1), to trace the canvas pipeline",
    )
    a = ap.parse_args()
    if a.rescore:
        rep = json.loads(Path(a.rescore).read_text("utf-8"))
        want = {cid: w for cid, _, w in CASES}
        for row in rep["cases"]:
            row["score"] = score(row, want[row["id"]])
            print(row["id"], row["score"])
        Path(a.rescore).write_text(json.dumps(rep, ensure_ascii=False, indent=1, default=str), "utf-8")
        return 0
    if a.canvas_only:
        from birds.harness import agentfirst

        _adapt = agentfirst.adapt
        agentfirst.adapt = lambda tools, ctx: [
            t for t in _adapt(tools, ctx) if t["function"]["name"] != "make_document"
        ]
    import documents_journeys as dj

    out = Path(a.out) / a.label
    out.mkdir(parents=True, exist_ok=True)
    patch_dns()
    patch_llm()
    # one model slot shared with other runs (documents_journeys --shared-slot): side calls get the time to queue, and
    # a queueing timeout does not hand the turn to another model or path
    from birds.harness import models as _models
    from birds.harness import reflexion as _reflexion
    from birds.harness import selfcheck as _selfcheck

    _models.FALLBACK_KINDS = _models.FALLBACK_KINDS - {"timeout"}
    _reflexion.decide.__kwdefaults__["budget"] = 30.0
    _selfcheck.BUDGET_S = 40.0
    patch_tools()
    from fastapi.testclient import TestClient

    from birds.web.entry import create_app_from_env

    only = {x for x in a.only.split(",") if x}
    report = {"label": a.label, "cases": []}
    with TestClient(create_app_from_env()) as client:
        for cid, ask, want_chart in CASES:
            if only and cid not in only:
                continue
            TOOL_LOG.clear()
            LLM_LOG.clear()
            body = {"messages": [{"role": "user", "content": ask}], "lang": "fr", "agent": "auto", "agent_flow": "run",
                    "reflexion": "auto", "thinking": False, "temporary": True, "tz": "Europe/Paris"}  # fmt: skip
            t0 = time.monotonic()
            try:
                r = client.post("/api/chat", json=body)
                evs = dj.events_of(r.text)
            except Exception as e:  # noqa: BLE001 - a crash is a result
                report["cases"].append({"id": cid, "ask": ask, "crash": repr(e)[:400]})
                continue
            secs = round(time.monotonic() - t0, 1)
            ans = next((e for e in evs if e.get("type") == "answer"), {})
            widgets = [w for w in ans.get("widgets") or [] if isinstance(w, dict)]
            charts = [c for c in ans.get("charts") or [] if isinstance(c, dict)]
            charts += [w for w in widgets if w.get("type") in ("chart", "line", "bar")]
            finals = [e for e in evs if e.get("type") == "canvas" and e.get("phase") == "final"]
            fin = finals[-1] if finals else (ans.get("canvas") if (ans.get("canvas") or {}).get("doc") else None)
            row = {"id": cid, "ask": ask, "seconds": secs, "status": r.status_code,
                   "steps": [{"tool": e.get("tool"), "args": e.get("arguments"), "summary": e.get("summary")}
                             for e in evs if e.get("type") == "step" and e.get("status") != "running"],
                   "progress": [e.get("text") or e.get("line") for e in evs if e.get("type") == "canvas_progress"],
                   "answer": str(ans.get("content") or "")[:1500],
                   "chips": [str(it.get("label") or it)[:80] for e in evs if e.get("type") == "suggestions"
                             for it in e.get("items") or []],
                   "widgets": [w.get("type") for w in widgets], "chat_charts": [chat_chart_facts(c) for c in charts],
                   "error": next((str(e.get("message") or e.get("code"))[:300] for e in evs if e.get("type") == "error"), ""),
                   "tools": list(TOOL_LOG), "llm": [{k: v for k, v in x.items() if k not in ("prompt_tail", "out")}
                                                    for x in LLM_LOG]}  # fmt: skip
            if fin and fin.get("doc"):
                doc = fin["doc"]
                row["doc"] = doc_facts(doc)
                row["canvas_next"] = len(fin.get("next") or [])
                (out / f"{cid}.doc.json").write_text(json.dumps(doc, ensure_ascii=False, indent=1), "utf-8")
                ex = client.post("/api/canvas/export", json={"doc": doc, "format": "docx"})
                if ex.status_code == 200:
                    (out / f"{cid}.docx").write_bytes(ex.content)
                    row["docx"] = docx_facts(ex.content)
                else:
                    row["docx"] = {"error": ex.status_code}
            row["score"] = score(row, want_chart)
            (out / f"{cid}.events.json").write_text(json.dumps(
                [e for e in evs if e.get("type") not in ("delta", "reasoning_live", "heartbeat", "ping")],
                ensure_ascii=False, indent=1, default=str)[:600_000], "utf-8")  # fmt: skip
            (out / f"{cid}.llm.json").write_text(
                json.dumps(LLM_LOG, ensure_ascii=False, indent=1, default=str), "utf-8"
            )
            report["cases"].append(row)
            print(f"{cid} {secs}s steps={[s['tool'] for s in row['steps']]} doc={row.get('doc', {}).get('words')}w "
                  f"{row.get('doc', {}).get('blocks')}b charts={len(row.get('doc', {}).get('charts') or [])} "
                  f"score={row['score']['total']} err={row['error']}", flush=True)  # fmt: skip
    (out / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=1, default=str), "utf-8")
    print(f"-> {out / 'report.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
