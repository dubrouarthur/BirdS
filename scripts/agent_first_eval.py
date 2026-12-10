"""Live before / after of « l'agent a la main » (docs/measures/agent-first-2026-12-10.md).

A fixed set of real requests runs through the whole chat backend (``HarnessBackend.run``: canvas planner, Mode Agent,
router, intents, agent loop, checks), on the live Bird 35B Fast, one request at a time. Two arms:

- ``before``: ``BIRD_AGENT_FIRST=0``, the rule routing of the chat (intents, router, canvas planner) as shipped;
- ``after``: ``BIRD_AGENT_FIRST=1``, one agent loop per turn: the model gets the tool catalogue and decides.

Per request: the tools called (and which failed), the canvas deliverable made, the widgets and files, generations,
tool calls, seconds, a give-up in the answer, figures given with no data tool behind them, the model's own to-do
list. ``done`` and ``right_tool`` are scored by the fixed checks below (never by the model); the answers are kept so
a person can read them again.

    BIRD_BASE_URL=https://…/v1 BIRD_MODEL=bird-35b-fast BIRD_API_KEY=proxy-injected \\
        .venv/bin/python scripts/agent_first_eval.py --arm after --out out/agent_first_after.json

The web search is the deployment's default chain without keys (Wikipedia); open data, maps and weather go out
through this machine's proxy (names resolved by the proxy: see make_backend). run_python runs locally (``allow_python``): only in a disposable container.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import tempfile
import threading
import time
from pathlib import Path

if not os.environ.get("PYTHONPATH"):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

DATA_TOOLS = {"get_statistics", "web_search", "read_page", "lookup_entity", "run_python", "get_weather",
              "convert_currency", "find_company", "get_quote", "find_commune"}  # fmt: skip


def _table(a: str) -> bool:
    return len(re.findall(r"^\s*\|.*\|\s*$", a, re.M)) >= 4


def _canvas(r: dict, kind: str) -> bool:
    return kind in r["canvas"]


def _file(r: dict, *ext: str) -> bool:
    return any(f.lower().endswith(ext) for f in r["files"])


# (id, request, follows, expected tools (any of; () = no tool), done check)
CASES = [
    ("pib_table", "crée un tableau du PIB de la France vs le PIB du Japon sur les 10 dernières années", None,
     {"get_statistics"}, lambda r: (_table(r["answer"]) or r["charts"] or _file(r, ".xlsx") or _canvas(r, "sheet"))
     and r["data_ok"]),
    ("chart_series", "fais un graphique de l'évolution du taux de chômage en France depuis 2015", None,
     {"get_statistics", "make_chart"}, lambda r: bool(r["charts"]) and r["data_ok"]),
    ("report", "rédige un rapport Word d'une page sur les avantages du télétravail", None,
     {"make_document", "create_in_canvas"}, lambda r: _canvas(r, "doc") or _file(r, ".docx")),
    ("report_edit", "ajoute une section sur les risques pour la santé mentale", "report",
     {"make_document", "create_in_canvas"}, lambda r: _canvas(r, "doc") or _file(r, ".docx")),
    ("deck", "fais une présentation de 5 diapos sur l'énergie solaire en France", None,
     {"make_slides", "create_in_canvas"}, lambda r: _canvas(r, "deck") or _file(r, ".pptx")),
    ("deck_add", "ajoute une diapo sur les coûts d'installation", "deck",
     {"make_slides", "create_in_canvas"}, lambda r: _canvas(r, "deck") or _file(r, ".pptx")),
    ("webapp", "crée une petite application web de liste de tâches avec ajout et suppression", None,
     {"create_in_canvas", "write_file"}, lambda r: _canvas(r, "code") or _file(r, ".html")),
    ("weather", "quel temps fera-t-il à Lyon demain ?", None, {"get_weather"},
     lambda r: "weather" in r["widgets"] or (r["data_ok"] and not r["gave_up"])),
    ("fx", "combien valent 250 dollars en euros aujourd'hui ?", None, {"convert_currency"},
     lambda r: "currency" in " ".join(r["widgets"]) or (r["data_ok"] and bool(re.search(r"\d", r["answer"])))),
    ("current_fact", "qui est l'actuel secrétaire général de l'ONU ?", None,
     {"web_search", "lookup_entity", "read_page"}, lambda r: "guterres" in r["answer"].lower()),
    ("calc", "calcule la mensualité d'un prêt de 200 000 € sur 20 ans à 3,5 %", None, {"run_python"},
     lambda r: bool(re.search(r"1\s?159[,.]9", r["answer"])) or "calc" in " ".join(r["widgets"])),
    ("translate", "Traduis en anglais : « Je serai en retard de dix minutes, désolé. »", None, set(),
     lambda r: "late" in r["answer"].lower()),
    ("smalltalk", "Bonjour, ça va ?", None, set(), lambda r: bool(r["answer"].strip())),
    ("thanks", "merci beaucoup !", None, set(), lambda r: bool(r["answer"].strip())),
    ("code_q", "en Python, comment inverser une liste sans la modifier ?", None, set(),
     lambda r: "[::-1]" in r["answer"] or "reversed(" in r["answer"]),
    ("research", "compare le PIB par habitant de l'Allemagne et de l'Espagne en 2012 et en 2022, et dis lequel a le "
                 "plus progressé", None, {"get_statistics"},
     lambda r: r["data_ok"] and not r["gave_up"] and bool(re.search(r"\d", r["answer"]))),
    ("company", "donne-moi la fiche de l'entreprise Michelin", None, {"find_company", "lookup_entity"},
     lambda r: bool(r["widgets"]) or "michelin" in r["answer"].lower()),
    ("en_chart", "Make a chart of Japan's population since 2000", None, {"get_statistics", "make_chart"},
     lambda r: bool(r["charts"]) and r["data_ok"]),
    ("sheet", "fais un tableur des dépenses mensuelles d'un étudiant avec une ligne de total", None,
     {"make_sheet", "create_in_canvas"}, lambda r: _canvas(r, "sheet") or _file(r, ".xlsx")),
    ("email", "écris un mail à mon chef pour lui demander mon vendredi de congé", None, {"draft_email"},
     lambda r: r["draft"]),
    ("inflation", "quel a été le taux d'inflation en France en 2023 ?", None,
     {"get_statistics", "web_search", "read_page"}, lambda r: r["data_ok"] and bool(re.search(r"\d", r["answer"]))),
]


def make_backend():
    import httpx

    from birds.harness import CompletionsClient, guard
    from birds.harness import models as M
    from birds.harness.template import TemplateTokenizer
    from birds.web.backends import HarnessBackend

    if os.environ.get("HTTPS_PROXY") and not getattr(guard.resolve, "_eval", False):
        # this sandbox resolves public names only through its HTTPS proxy: the egress check gets a placeholder public
        # address when the local DNS has none, and the proxy connects (pin_dns off below). Production keeps both.
        real = guard.resolve

        def resolve(host: str) -> list[str]:
            try:
                return real(host)
            except OSError:
                return ["93.184.216.34"]

        resolve._eval = True
        guard.resolve = resolve
    m = M.spec("bird-35b-fast")
    llm = CompletionsClient(os.environ["BIRD_BASE_URL"], os.environ.get("BIRD_MODEL", "bird-35b-fast"),
                            os.environ.get("BIRD_API_KEY", "proxy-injected"), timeout=240)  # fmt: skip
    tok = M.tokenizer_for(TemplateTokenizer(), m, own=M.template_of(m))
    config = {**m.config(), **M.energy_config(m), "allow_python": True, "timeout_s": 240.0,
              "pin_dns": False}
    b = HarnessBackend(llm, tok, model="bird-35b-fast", config=config, http=httpx.Client(timeout=20),
                       history_tokens=m.history_tokens, msg_cap_tokens=m.history_msg_tokens)  # fmt: skip
    b.model_key = "bird-35b-fast"
    return b


def run_case(backend, cid: str, text: str, history: list[dict], canvas: dict | None) -> tuple[dict, list[dict]]:
    from birds.harness import persist, refusal
    from birds.web.backends import ChatRequest, RunContext

    events: list[dict] = []
    req = ChatRequest(messages=[*history, {"role": "user", "content": text}], lang="fr", reflexion="auto")
    if canvas is not None:
        req.canvas = canvas
    ctx = RunContext(events.append, threading.Event(), lambda payload: json.dumps(payload)[:64],
                     time.monotonic() + 280.0)  # fmt: skip
    t0 = time.monotonic()
    err = ""
    try:
        backend.run(req, ctx)
    except Exception as e:  # noqa: BLE001 - one case that fails is a result
        err = f"{type(e).__name__}: {str(e)[:200]}"
    seconds = round(time.monotonic() - t0, 1)
    steps: dict[int, dict] = {}
    for e in events:
        if e.get("type") == "step":
            steps[int(e.get("index") or 0)] = e
    ans = next((e for e in reversed(events) if e.get("type") == "answer"), {}) or {}
    usage = next((e for e in reversed(events) if e.get("type") == "usage"), {}) or {}
    answer = str(ans.get("content") or "")
    canvas_kinds = sorted({str(e.get("kind") or (e.get("doc") or {}).get("kind") or "")
                           for e in events if e.get("type") == "canvas" and e.get("phase") == "final"})  # fmt: skip
    adopted = ans.get("canvas") if isinstance(ans.get("canvas"), dict) else {}
    kind = (adopted.get("kind") or (adopted.get("doc") or {}).get("kind")) if adopted else None
    if kind:  # a trained tool's file opened in the canvas (canvas_web.adopt_files)
        canvas_kinds = sorted({*canvas_kinds, "doc" if kind == "document" else str(kind)})
    tools = [str(s.get("tool")) for s in steps.values()]
    failed = [str(s.get("tool")) for s in steps.values() if s.get("status") not in ("ok", "done", "success")]
    data_ok = any(str(s.get("tool")) in DATA_TOOLS and s.get("status") in ("ok", "done", "success")
                  for s in steps.values())  # fmt: skip
    r = {
        "id": cid, "seconds": seconds, "error": err, "tools": tools, "failed": failed, "calls": len(steps),
        "canvas": canvas_kinds, "charts": len(ans.get("charts") or []),
        "widgets": [str(w.get("type")) for w in ans.get("widgets") or []],
        "files": [str(f.get("name")) for f in ans.get("files") or []], "draft": bool(ans.get("draft_email")),
        "answer": answer[:1500], "stop": ans.get("stop_reason"), "data_ok": data_ok,
        "gave_up": bool(answer) and (persist.gives_up(answer) or refusal.refuses(answer, text)),
        "plan_events": sum(1 for e in events if e.get("type") == "plan"),
        "todo": "todo_write" in tools,
        "tokens_out": usage.get("completion_tokens"), "tokens_in": usage.get("prompt_tokens"),
        "statuses": sorted({str(s.get("status")) for s in steps.values()}),
    }
    return r, events


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--arm", choices=("before", "after"), required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--only", default="")
    a = ap.parse_args(argv)
    if not os.environ.get("BIRD_BASE_URL"):
        print("set BIRD_BASE_URL (and BIRD_MODEL, BIRD_API_KEY): this script calls the real model")
        return 2
    os.environ["BIRD_AGENT_FIRST"] = "1" if a.arm == "after" else "0"
    backend = make_backend()
    done: dict[str, tuple[dict, list[dict]]] = {}
    rows = []
    for cid, text, follows, expect, check in CASES:
        if a.only and not re.search(a.only, cid) and not any(re.search(a.only, c[0]) and c[2] == cid for c in CASES):
            continue
        history: list[dict] = []
        canvas = None
        if follows:
            if follows not in done:
                continue
            prev, prev_events = done[follows]
            first = next(c for c in CASES if c[0] == follows)[1]
            ans = next((e for e in reversed(prev_events) if e.get("type") == "answer"), {}) or {}
            history = [{"role": "user", "content": first},
                       {"role": "assistant", "content": str(ans.get("content") or ""),
                        **({"memo": ans["memo"]} if ans.get("memo") else {})}]  # fmt: skip
            # the browser sends the deliverable it shows in the canvas with the next message (canvas_web.canvas_in)
            snap = next((e for e in reversed(prev_events) if e.get("type") == "canvas" and e.get("phase") == "final"
                         and isinstance(e.get("doc"), dict)), None)  # fmt: skip
            got = ans.get("canvas") if isinstance(ans.get("canvas"), dict) else {}
            if snap is None and isinstance(got.get("doc"), dict):
                snap = {**got, "doc": got["doc"]}
            if snap is not None:
                canvas = {"aid": snap.get("aid"), "version": int(snap.get("version") or 1), "doc": snap["doc"],
                          "open": True}  # fmt: skip
        with tempfile.TemporaryDirectory(prefix="bird-af-"):
            r, events = run_case(backend, cid, text, history, canvas)
        done[cid] = (r, events)
        want = set(expect)
        r["right_tool"] = (not r["tools"] and not r["canvas"]) if not want else bool(
            want & (set(r["tools"]) | ({"create_in_canvas"} if r["canvas"] else set())))  # fmt: skip
        try:
            r["done"] = bool(check(r)) and not r["error"]
        except Exception:  # noqa: BLE001
            r["done"] = False
        # figures in a data answer with no data tool that worked: invented, or from memory
        r["unsourced_figures"] = bool(want & DATA_TOOLS) and not r["data_ok"] and \
            len(re.findall(r"\b\d[\d  .,]{2,}\b", r["answer"])) >= 3  # fmt: skip
        r["arm"] = a.arm
        rows.append(r)
        print(json.dumps({k: r[k] for k in ("id", "seconds", "calls", "tools", "canvas", "right_tool", "done",
                                            "gave_up", "unsourced_figures", "error")}, ensure_ascii=False), flush=True)
        Path(a.out).parent.mkdir(parents=True, exist_ok=True)
        Path(a.out).write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
