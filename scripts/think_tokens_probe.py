"""How close « Réflexion · N jetons » is to the reasoning's real token count (docs/measures/
thinking-kimi-trace-tokens-2026-12-10.md).

The trace's figure is agent.think_tokens: the server's ``completion_tokens`` of one generation, shared by the
characters written before the reasoning closed. llama.cpp streams one token per chunk, so the reasoning's chunks
(``reasoning_content`` deltas) are its exact count: this script asks a fixed set of questions, streams each answer,
and compares the two. The base URL and model come from the environment; the key, if any, is injected by the egress
proxy and never read here.

    BIRD_PROBE_URL=https://…/v1 BIRD_PROBE_MODEL=bird-35b-fast .venv/bin/python scripts/think_tokens_probe.py
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from birds.harness.agent import think_tokens  # noqa: E402

ASKS = [
    "Combien font 17 x 23 ? Réponds en une phrase.",
    "Explique en trois phrases pourquoi le ciel est bleu.",
    "Quelle est la différence entre un virus et une bactérie ? Réponds brièvement.",
    "Write a haiku about winter in Lyon.",
    "Un train part à 14 h 10 et arrive à 17 h 45 : combien de temps dure le trajet ?",
    "Give two pros and two cons of remote work, as a short list.",
]


def one(client: httpx.Client, url: str, model: str, ask: str) -> dict:
    body = {"model": model, "messages": [{"role": "user", "content": ask}], "max_tokens": 1500, "stream": True,
            "stream_options": {"include_usage": True}}  # fmt: skip
    chunks, reasoning, content, usage = 0, "", "", {}
    with client.stream("POST", f"{url}/chat/completions", json=body,
                       headers={"Authorization": "Bearer proxy-injected"}) as r:  # fmt: skip
        r.raise_for_status()
        for line in r.iter_lines():
            if not line.startswith("data:") or line.strip() == "data: [DONE]":
                continue
            obj = json.loads(line[5:])
            usage = obj.get("usage") or usage
            for ch in obj.get("choices") or []:
                d = ch.get("delta") or {}
                if d.get("reasoning_content"):
                    chunks += 1
                    reasoning += d["reasoning_content"]
                if d.get("content"):
                    content += d["content"]
    # Bird's completions route sees « <think>…</think>answer »: the same text, the same shares
    text = f"<think>\n{reasoning}\n</think>\n\n{content}"
    out = {"text": text, "completion_tokens": usage.get("completion_tokens"), "completion_chars": len(text)}
    return {"ask": ask[:40], "completion_tokens": usage.get("completion_tokens"), "reasoning_chunks": chunks,
            "estimate": think_tokens(out, reasoning)}  # fmt: skip


def main() -> int:
    url, model = os.environ.get("BIRD_PROBE_URL", "").rstrip("/"), os.environ.get("BIRD_PROBE_MODEL", "")
    if not url or not model:
        print("set BIRD_PROBE_URL and BIRD_PROBE_MODEL", file=sys.stderr)
        return 2
    rows = []
    with httpx.Client(timeout=600) as client:
        for ask in ASKS:  # one at a time: the endpoint serves one request at once
            row = one(client, url, model, ask)
            row["error"] = row["estimate"] - row["reasoning_chunks"]
            rows.append(row)
            print(json.dumps(row, ensure_ascii=False), flush=True)
    total = sum(r["reasoning_chunks"] for r in rows)
    err = sum(abs(r["error"]) for r in rows)
    print(json.dumps({"asks": len(rows), "reasoning_tokens": total, "estimated": sum(r["estimate"] for r in rows),
                      "abs_error": err, "abs_error_pct": round(100 * err / max(1, total), 1),
                      "max_abs_error": max(abs(r["error"]) for r in rows)}))  # fmt: skip
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
