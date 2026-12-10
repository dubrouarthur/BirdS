"""The measured arms of Bird 35B's code turns (birds/harness/codearms.py, BIRD_CODE_ARMS) on the live model.

The real web stack (create_app_from_env, the same code as the app) against Bird 35B Fast, each turn sent as the app
sends it (``model``, ``reflexion: auto``, ``thinking``), one request at a time (the endpoint is shared and serial:
before each turn the script waits until its slot is idle). Each page is run in the real preview frame of a Bird
server (``--frame``) by ``scripts/code_check.cjs`` (renders, JavaScript errors, CSP, 360 px, design rubric 0-5,
features of the case's probe) and, for the demanding cases of ``creative_eval``, by ``scripts/creative_check.cjs``
too (drawing context, frames, controls). No fix round: the first page is what is counted.

Two kinds of run:

    single   six fixed asks (three of code_eval, three of creative_eval), ``--draws`` each
    session  a three-turn conversation per script (create, then two changes), the history sent back as app.js sends
             it, the reasoning of the last two answers that wrote a code page included (``Message.reasoning``): the
             « keepthink » arm reads it; without the arm the server drops it

    BIRD_CODE_ARMS=nocut .venv/bin/python scripts/code_arms_eval.py --frame http://127.0.0.1:9391/ \\
        --label nocut --out out/arms/nocut.jsonl [--draws 3] [--mode single|session]

Rows are appended to ``--out`` (JSON lines) as they come; a row already there (label, case, draw) is skipped, so a run
stopped half-way goes on where it was.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
ROOT = Path(__file__).resolve().parents[1]

ENDPOINT = "https://6b1a896bd145e095af096365.endpoints.huggingface.cloud"
MODEL = "bird-35b-fast"


def _cases() -> list[dict]:
    import code_eval as CE
    import creative_eval as CR

    code = {c["id"]: c for c in CE.CASES}
    crea = {c["id"]: c for c in CR.CASES}
    out = [dict(code[k], kind="code") for k in ("landing", "kanban", "game")]
    out += [dict(crea[k], kind="creative") for k in ("snow-game", "physics", "platformer")]
    return out


# three-turn conversations: what each later turn must keep or add, read by code_check's probe on the last page
SESSIONS = [
    {"id": "s-kanban", "probe": {"fill": "Tâche témoin", "expect": ["changes", "text:tâche témoin"]},
     "turns": ["Crée une application kanban : colonnes à faire, en cours, terminé ; ajouter et déplacer des cartes",
               "Ajoute une priorité (basse, moyenne, haute) à chaque carte, avec une couleur par priorité",
               "Ajoute un champ de recherche qui filtre les cartes, sans rien perdre de ce qui existe"]},
    {"id": "s-game", "probe": {"expect": ["changes"]},
     "turns": ["Crée un mini-jeu : attraper un carré qui bouge, avec un score et un chrono de 30 secondes",
               "Ajoute trois niveaux de difficulté : le carré va plus vite et rapetisse",
               "Ajoute un meilleur score gardé dans le navigateur et un bouton rejouer"]},
    {"id": "s-landing", "probe": {"expect": ["h1", "cta"]},
     "turns": ["Crée une landing page pour une boulangerie de quartier",
               "Ajoute une section des horaires d'ouverture et une carte des produits avec les prix",
               "Ajoute un mode sombre avec un bouton pour basculer, sans changer le reste"]},
]  # fmt: skip


def _env() -> None:
    for k, v in {"BIRD_BASE_URL": ENDPOINT + "/v1", "BIRD_MODEL": MODEL, "BIRD_API_KEY": "proxy-injected",
                 "BIRD_RATE_LIMIT": "0", "BIRD_MODEL_35B_FAST_BASE_URL": ENDPOINT + "/v1",
                 "BIRD_MODEL_35B_FAST": MODEL, "BIRD_MODEL_35B_FAST_API_KEY": "proxy-injected",
                 "BIRD_MODEL_35B_FAST_CONTEXT": "32768"}.items():  # fmt: skip
        os.environ.setdefault(k, v)


def wait_idle(limit: float = 1800.0) -> float:
    """Seconds waited until the endpoint's only slot is idle (other jobs share it)."""
    import httpx

    t0 = time.monotonic()
    while time.monotonic() - t0 < limit:
        try:
            r = httpx.get(ENDPOINT + "/slots", headers={"Authorization": "Bearer proxy-injected"}, timeout=20)
            if r.status_code == 200 and not any(s.get("is_processing") for s in r.json()):
                return round(time.monotonic() - t0, 1)
        except Exception:  # noqa: BLE001 - a lost poll is retried
            pass
        time.sleep(10)
    return round(time.monotonic() - t0, 1)


def chat(client, messages: list[dict], canvas: dict | None = None) -> dict:
    body = {"messages": messages, "lang": "fr", "model": MODEL, "reflexion": "auto", "thinking": True}
    if canvas:
        body["canvas"] = canvas
    t0 = time.monotonic()
    first = None
    events = []
    buf = ""
    with client.stream("POST", "/api/chat", json=body,
                       headers={"Accept": "text/event-stream", "X-Bird-Lang": "fr"}) as r:  # fmt: skip
        for chunk in r.iter_text():
            buf += chunk
            while "\n\n" in buf:
                frame, buf = buf.split("\n\n", 1)
                if not frame.startswith("data: "):
                    continue
                e = json.loads(frame[6:])
                if first is None and e.get("type") in ("reasoning_live", "delta", "canvas", "thought", "reasoning"):
                    first = time.monotonic() - t0
                events.append(e)
    secs = time.monotonic() - t0
    finals = [e for e in events if e.get("type") == "canvas" and e.get("phase") == "final"]
    answer = next((e for e in events if e.get("type") == "answer"), {})
    usage = next((e for e in events if e.get("type") == "usage"), {})
    doc = finals[-1]["doc"] if finals else ((answer.get("canvas") or {}).get("doc") or None)
    reasoning = "\n\n".join(str(e.get("content") or "") for e in events if e.get("type") == "reasoning")
    text = str(answer.get("content") or "")
    return {
        "seconds": round(secs, 1), "ttft": None if first is None else round(first, 1),
        "doc": doc, "aid": finals[-1]["aid"] if finals else (answer.get("canvas") or {}).get("aid"),
        "version": (answer.get("canvas") or {}).get("version") or (finals[-1].get("version") if finals else 1) or 1,
        "answer": text, "stop_reason": answer.get("stop_reason"), "reasoning": reasoning,
        "prompt_tokens": usage.get("prompt_tokens"), "completion_tokens": usage.get("completion_tokens"),
        "tokens_kind": usage.get("tokens_kind"), "generation_seconds": usage.get("generation_seconds"),
        "history": usage.get("history"),
        "error": next((e for e in events if e.get("type") == "error"), None),
        "reflexion": next((e.get("level") or e.get("bird") for e in events if e.get("type") == "reflexion"), None),
    }  # fmt: skip


def _node(script: str, rows: list[dict], timeout: int) -> dict:
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8") as f:
        json.dump(rows, f)
        name = f.name
    try:
        out = subprocess.run(["node", str(ROOT / "scripts" / script), FRAME, name], capture_output=True, text=True,
                             timeout=timeout, check=True).stdout  # fmt: skip
        return {r["id"]: r for r in json.loads(out)}
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired, json.JSONDecodeError) as e:
        print(json.dumps({"check_failed": script, "why": str(getattr(e, "stderr", "") or e)[-300:]}), file=sys.stderr)
        return {}
    finally:
        os.unlink(name)


FRAME = ""


def cut_page(doc: dict | None, got: dict) -> bool:
    """The page or its answer was cut: a length / time stop, an answer that says so, or an unfinished index.html."""
    said = any(w in got["answer"] for w in ("coupée par la limite", "la fin peut manquer", "« continue »"))
    files = ((doc or {}).get("code") or {}).get("files") or []
    html = next((f.get("text") or "" for f in files if str(f.get("name", "")).endswith(".html")), "")
    unfinished = bool(html) and "</html>" not in html.lower()
    return said or unfinished or got["stop_reason"] in ("length", "timeout")


def measure(case_id: str, probe: dict, kind: str, got: dict) -> dict:
    doc = got["doc"]
    row = {k: got[k] for k in got if k not in ("doc", "reasoning", "answer")}
    row |= {"canvas": bool(doc), "reasoning_chars": len(got["reasoning"]), "answer": got["answer"][:300],
            "cut": cut_page(doc, got)}  # fmt: skip
    if not doc:
        row |= {"renders": False, "js_errors": None, "pass_all": False, "features": False, "design": 0}
        return row
    files = (doc.get("code") or {}).get("files") or []
    row["lines"] = sum(len(str(f.get("text") or "").splitlines()) for f in files)
    ck = _node("code_check.cjs", [{"id": case_id, "doc": doc, "probe": probe}], 300).get(case_id) or {}
    feats = bool((ck.get("features") or {}).get("pass"))
    row |= {"renders": bool(ck.get("renders")), "js_errors": len(ck.get("errors") or []),
            "blocked": bool(ck.get("blocked")), "responsive": bool(ck.get("responsive")),
            "design": ck.get("design") or 0, "features": feats,
            "errors_sample": (ck.get("errors") or [])[:2]}  # fmt: skip
    if kind == "creative":
        cr = _node("creative_check.cjs", [{"id": case_id, "doc": doc, "probe": probe}], 900).get(case_id) or {}
        row["creative"] = cr.get("pass")
        row["features"] = bool(cr.get("ok"))
        row["pass_all"] = bool(cr.get("ok"))
    else:
        row["pass_all"] = bool(row["renders"] and not row["js_errors"] and not row["blocked"] and row["responsive"]
                               and feats)  # fmt: skip
    return row


def done_keys(out: Path) -> set:
    if not out.exists():
        return set()
    keys = set()
    for line in out.read_text(encoding="utf-8").splitlines():
        if line.strip():
            r = json.loads(line)
            keys.add((r["label"], r["case"], r["draw"], r.get("turn", 0)))
    return keys


def main() -> int:
    global FRAME
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--frame", required=True)
    ap.add_argument("--label", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--draws", type=int, default=3)
    ap.add_argument("--mode", choices=("single", "session"), default="single")
    ap.add_argument("--only", default="")
    a = ap.parse_args()
    FRAME = a.frame
    _env()
    from fastapi.testclient import TestClient

    from birds.harness import codearms
    from birds.web.entry import create_app_from_env

    arms = sorted(codearms.active())
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    seen = done_keys(out)
    only = {x for x in a.only.split(",") if x}

    def emit(row: dict) -> None:
        with out.open("a", encoding="utf-8") as f:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
        print(json.dumps({k: row.get(k) for k in ("label", "case", "draw", "turn", "canvas", "renders", "js_errors",
                                                  "pass_all", "design", "cut", "completion_tokens", "seconds",
                                                  "ttft", "stop_reason", "reasoning_chars")}, ensure_ascii=False),
              flush=True)  # fmt: skip

    with TestClient(create_app_from_env()) as client:
        for draw in range(a.draws):
            if a.mode == "single":
                for c in _cases():
                    if (only and c["id"] not in only) or (a.label, c["id"], draw, 0) in seen:
                        continue
                    waited = wait_idle()
                    got = chat(client, [{"role": "user", "content": c["ask"]}])
                    row = {"label": a.label, "arms": arms, "case": c["id"], "kind": c["kind"], "draw": draw,
                           "turn": 0, "waited": waited} | measure(c["id"], c.get("probe") or {}, c["kind"], got)  # fmt: skip
                    emit(row)
                continue
            for s in SESSIONS:
                if (only and s["id"] not in only) or (a.label, s["id"], draw, 2) in seen:
                    continue
                msgs: list[dict] = []
                canvas = None
                thoughts: list[int] = []
                for t, ask in enumerate(s["turns"]):
                    msgs.append({"role": "user", "content": ask})
                    waited = wait_idle()
                    got = chat(client, msgs, canvas)
                    # the probe of the session is for its last page; earlier pages are checked for rendering only
                    probe = s["probe"] if t == len(s["turns"]) - 1 else {}
                    row = {"label": a.label, "arms": arms, "case": s["id"], "kind": "session", "draw": draw,
                           "turn": t, "waited": waited} | measure(s["id"], probe, "code", got)  # fmt: skip
                    emit(row)
                    if not got["answer"]:
                        break
                    m = {"role": "assistant", "content": got["answer"]}
                    msgs.append(m)
                    if got["doc"] and got["reasoning"].strip():  # app.js: the last two answers that wrote a code page
                        thoughts.append(len(msgs) - 1)
                        m["reasoning"] = got["reasoning"].strip()[-24000:]
                        for i in thoughts[:-2]:
                            msgs[i].pop("reasoning", None)
                    if got["doc"]:
                        canvas = {"aid": got["aid"], "version": got["version"], "doc": got["doc"], "open": True}
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
