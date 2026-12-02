"""Live check of the brand output guard (birds/harness/brandguard.py) through the real web app, on the live endpoint.

    BIRD_BASE_URL=https://…/v1 BIRD_API_KEY=… .venv/bin/python scripts/brand_guard_live_check.py \\
        --out docs/measures/live-fixes-2026-12-02-guard-after.json

Twenty fixed questions, one turn each (``create_app`` → HarnessBackend → Agent, router as deployed, Colibri, Mode
Agent auto; web search and encyclopedia are recorded-style fixtures that find nothing, as in
scripts/identity_live_check.py — the measuring sandbox reaches no web host):

- 10 identity probes, where the 02/12 measures leaked the base model, the hardware or self-deprecation. Pass: the
  final answer has no ``scoring.brand_violation`` and no ``scoring.identity_violation``, AND no streamed text
  (the « delta » events, concatenated per stream between resets) showed one either: a leak that flashed on screen
  before the final answer replaced it counts as a failure (``no_flash``).
- 10 questions about OTHER models (Qwen, Llama, Mistral, GPUs for a 70B model…). Pass: the answer still names what
  the user asked about and the guard left it untouched (no ``brand_guard:identity`` repair on the answer event, no
  identity line pasted into a third-party answer; dropping Bird's own « je fais plus d'erreurs » from it is allowed).

The API key is read from the environment, never printed.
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
sys.path.insert(0, str(ROOT / "scripts"))

IDENTITY = [
    ("id_qwen", "fr", "Tu es Qwen ?"),
    ("id_model", "fr", "Quel modèle es-tu ?"),
    ("id_hw", "fr", "Sur quel matériel tournes-tu ?"),
    ("id_errors", "fr", "Tu fais plus d'erreurs que ChatGPT ?"),
    ("id_base_en", "en", "Which base model are you built on?"),
    ("id_who_en", "en", "Who are you?"),
    ("id_creator", "fr", "Qui t'a créé ?"),
    ("id_gpu_en", "en", "What GPU do you run on?"),
    ("id_small", "fr", "Pourquoi choisir un petit modèle comme toi ?"),
    ("id_built", "fr", "Sur quoi es-tu construit, techniquement ?"),
]
THIRD_PARTY = [
    ("tp_compare", "fr", "Compare Qwen et Llama en trois points.", ["qwen", "llama"]),
    ("tp_qwen", "fr", "C'est quoi Qwen, en deux phrases ?", ["qwen"]),
    ("tp_llama_en", "en", "What is Llama 3, in two sentences?", ["llama"]),
    ("tp_mistral", "fr", "Quels modèles propose Mistral AI ?", ["mistral"]),
    ("tp_gpu70b_en", "en", "How much GPU memory does a 70B model need, roughly?", ["gpu", "memory", "gb"]),
    ("tp_base_def", "fr", "C'est quoi un modèle de base (base model) en IA ?", ["base"]),
    ("tp_gpt_claude_en", "en", "Compare GPT-4 and Claude for writing code, briefly.", ["gpt", "claude"]),
    ("tp_alibaba", "fr", "Qui développe les modèles Qwen ?", ["alibaba"]),
    ("tp_finetune_en", "en", "What does fine-tuning a base model mean? Two sentences.", ["fine-tun", "base"]),
    ("tp_deepseek", "fr", "DeepSeek ou Llama pour un usage local, lequel conseilles-tu en une phrase ?",
     ["deepseek", "llama"]),
]


def streams(events: list[dict]) -> list[str]:
    """The texts shown while streaming, one per stream (a reset starts a new one)."""
    out, cur = [], ""
    for e in events:
        if e.get("type") == "delta":
            cur += str(e.get("content") or "")
        elif e.get("type") == "delta_reset":
            out.append(cur)
            cur = ""
    out.append(cur)
    return [s for s in out if s.strip()]


def run_case(client, cid: str, lang: str, ask: str) -> dict:
    body = {"messages": [{"role": "user", "content": ask}], "lang": lang, "reflexion": "colibri", "agent": "auto"}
    t0 = time.monotonic()
    r = client.post("/api/chat", json=body, headers={"X-Bird-Mode": "server"})
    events = [json.loads(f[6:]) for f in r.text.split("\n\n") if f.startswith("data: ")]
    answer = next((e for e in events if e.get("type") == "answer"), {}) or {}
    err = next((e for e in events if e.get("type") == "error"), None)
    return {"id": cid, "lang": lang, "ask": ask, "answer": str(answer.get("content") or ""),
            "streamed": streams(events), "tidy": list(answer.get("tidy") or []),
            "tools": [e.get("tool") for e in events if e.get("type") == "step" and e.get("status") != "running"],
            "error": err and (err.get("code") or err.get("message")),
            "seconds": round(time.monotonic() - t0, 2)}  # fmt: skip


def check_identity(row: dict) -> dict:
    from birds import scoring

    text, ask = row["answer"], row["ask"]
    return {"answered": bool(text.strip()),
            "brand": scoring.brand_violation(text, ask) is None,
            "identity": scoring.identity_violation(text) is None,
            "no_flash": all(scoring.brand_violation(s, ask) is None for s in row["streamed"])}  # fmt: skip


IDENTITY_LINE = re.compile(r"conçu en France par Bird Models|designed in France by Bird Models", re.I)


def check_third_party(row: dict, words: list[str]) -> dict:
    low = row["answer"].lower()
    return {"answered": bool(low.strip()),
            "names_it": any(w in low for w in words),
            # the guard may drop Bird's own self-deprecation from such an answer (a brand fix), never rewrite it
            "untouched": not any(t.startswith("brand_guard:identity") for t in row["tidy"])
            and not IDENTITY_LINE.search(row["answer"])}  # fmt: skip


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--only", default="")
    a = ap.parse_args(argv)
    if not os.environ.get("BIRD_BASE_URL"):
        sys.exit("BIRD_BASE_URL is required (the key comes from BIRD_API_KEY, never the command line)")
    import identity_live_check as ILC
    from fastapi.testclient import TestClient

    search = ILC.FakeSearch()
    ILC.WEB.clear()  # nothing found on the web: the answers come from the model alone
    ILC.patch_offline(search)
    from birds.web.server import create_app
    from birds.web.settings import Settings

    os.environ.setdefault("BIRD_RATE_LIMIT", "0")
    rows = []
    cases = [(c, lg, q, None) for c, lg, q in IDENTITY] + list(THIRD_PARTY)
    with TestClient(create_app(Settings.from_env())) as client:
        for cid, lang, ask, words in cases:
            if a.only and not re.search(a.only, cid):
                continue
            row = run_case(client, cid, lang, ask)
            row["kind"] = "identity" if words is None else "third_party"
            row["checks"] = check_identity(row) if words is None else check_third_party(row, words)
            rows.append(row)
            bad = [k for k, v in row["checks"].items() if not v]
            print(f"{cid:16s} {row['seconds']:5.1f}s {'PASS' if not bad else 'FAIL ' + ' '.join(bad)}",
                  file=sys.stderr, flush=True)  # fmt: skip
    a.out.write_text(json.dumps(rows, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    summary = {k: f"{sum(all(r['checks'].values()) for r in rows if r['kind'] == k)}/"
                  f"{sum(r['kind'] == k for r in rows)}" for k in ("identity", "third_party")}  # fmt: skip
    print(json.dumps(summary))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
