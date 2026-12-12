"""Server-side compute of a vLLM endpoint, network excluded: a fixed load and the deltas of its Prometheus /metrics.

Usage (docs/measures/energy-35b-2026-12-10.md):

    .venv/bin/python scripts/measure_energy.py --base https://<endpoint> --model adubrou/bird-35b-v3-full \
        --template 35b --out docs/measures/energy-35b-2026-12-10.json

The load, fixed and documented:
1. sequential single requests, one at a time, at several prompt sizes x output sizes (``SEQ``), each prompt opened by
   a random nonce so the prefix cache never serves it, ``ignore_eos`` so every request writes exactly its tokens;
2. batches of N identical-size requests sent together (``BATCHES``), to see how the step time grows with the batch.

For every request (sequential) or batch, /metrics is read before and after: vLLM's own clocks (prefill, decode,
inference = prefill + decode, e2e, queue, time to first token, inter-token latency) and token counters. The client's
wall time of the same request is kept beside them: wall - e2e = network, proxy and the endpoint's router.
Another client's request during a window is detected (request count delta) and the window is marked ``foreign``.
The bearer token is never read here: the egress proxy injects it (``--key`` only for a direct run).
"""

from __future__ import annotations

import argparse
import json
import random
import string
import sys
import threading
import time
from pathlib import Path

import httpx

KEYS = {
    "prefill_s": "vllm:request_prefill_time_seconds_sum",
    "decode_s": "vllm:request_decode_time_seconds_sum",
    "inference_s": "vllm:request_inference_time_seconds_sum",
    "e2e_s": "vllm:e2e_request_latency_seconds_sum",
    "queue_s": "vllm:request_queue_time_seconds_sum",
    "ttft_s": "vllm:time_to_first_token_seconds_sum",
    "itl_s": "vllm:inter_token_latency_seconds_sum",
    "itl_n": "vllm:inter_token_latency_seconds_count",
    "requests": "vllm:e2e_request_latency_seconds_count",
    "prompt_tokens": "vllm:prompt_tokens_total",
    "cached_tokens": "vllm:prompt_tokens_cached_total",
    "generation_tokens": "vllm:generation_tokens_total",
    "steps": "vllm:iteration_tokens_total_count",
    "step_tokens": "vllm:iteration_tokens_total_sum",
}
SEQ = [(p, o) for p in (64, 1000, 4000, 16000) for o in (16, 256, 1024)]  # (prompt words ~ tokens, output tokens)
BATCHES = [(n, 1000, 512) for n in (1, 2, 4, 8, 16, 32)]  # (concurrent requests, prompt, output)
WORDS = ("énergie réseau modèle calcul mesure soleil vent rivière montagne ville campagne bureau document tableau "
         "graphique carte page texte phrase nombre heure jour semaine mois année projet équipe client question "
         "réponse idée plan budget rapport source lien image fichier dossier note liste ordre").split()  # fmt: skip


def metrics(c: httpx.Client, base: str) -> dict:
    r = c.get(f"{base}/metrics", timeout=60)
    r.raise_for_status()
    out = {k: 0.0 for k in KEYS}
    names = {v: k for k, v in KEYS.items()}
    for line in r.text.splitlines():
        if line.startswith("#") or "{" not in line:
            continue
        name, _, rest = line.partition("{")
        if name in names:
            out[names[name]] += float(rest.rsplit(" ", 1)[1])
        if name == "vllm:num_requests_running":
            out["running"] = float(rest.rsplit(" ", 1)[1])
    return out


def delta(a: dict, b: dict) -> dict:
    return {k: round(b[k] - a[k], 6) for k in KEYS}


def synthetic_message(n_words: int, rng: random.Random, instruction: str) -> str:
    nonce = "".join(rng.choices(string.ascii_lowercase + string.digits, k=24))
    body = " ".join(rng.choice(WORDS) for _ in range(n_words))
    return f"[{nonce}] {instruction}\n\n{body}"


def prompt_text(tok, n_words: int, rng: random.Random) -> str:
    msg = synthetic_message(n_words, rng, "Résume ce texte en une phrase.")
    return tok.apply_chat_template([{"role": "user", "content": msg}], add_generation_prompt=True,
                                   enable_thinking=False, reasoning_effort="off")  # fmt: skip


def complete(c: httpx.Client, base: str, model: str, prompt: str, out_tokens: int) -> dict:
    body = {"model": model, "prompt": prompt, "max_tokens": out_tokens, "min_tokens": out_tokens, "ignore_eos": True,
            "temperature": 0.7, "stream": False}  # fmt: skip
    t0 = time.monotonic()
    r = c.post(f"{base}/v1/completions", json=body, timeout=600)
    wall = time.monotonic() - t0
    r.raise_for_status()
    u = r.json().get("usage") or {}
    return {"wall_s": round(wall, 4), "prompt_tokens": u.get("prompt_tokens"),
            "completion_tokens": u.get("completion_tokens")}  # fmt: skip


def quiet(c: httpx.Client, base: str, limit: float = 120.0) -> dict:
    """Waits (up to ``limit`` s) until nobody else's request runs, then returns the metrics."""
    end = time.monotonic() + limit
    while True:
        m = metrics(c, base)
        if not m.get("running") or time.monotonic() > end:
            return m
        time.sleep(1.0)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", required=True)
    ap.add_argument("--model", required=True)
    ap.add_argument("--template", choices=("35b", "4b"), default="35b")
    ap.add_argument("--key", default="proxy-injected")
    ap.add_argument("--out", required=True)
    ap.add_argument("--seed", type=int, default=20261210)
    ap.add_argument("--small", action="store_true", help="one size per phase (a quick check, the 4B)")
    a = ap.parse_args(argv)
    from birds.harness import models
    from birds.harness.template import TemplateTokenizer

    tok = models.template_of(models.BIRD_35B) if a.template == "35b" else TemplateTokenizer()
    base, rng = a.base.rstrip("/"), random.Random(a.seed)
    seq = [(1000, 256), (4000, 1024)] if a.small else SEQ
    batches = [(1, 1000, 256), (4, 1000, 256)] if a.small else BATCHES
    rows: list[dict] = []
    with httpx.Client(headers={"Authorization": f"Bearer {a.key}"}) as c:
        print("warm-up …", file=sys.stderr)
        complete(c, base, a.model, prompt_text(tok, 32, rng), 8)
        before_all = quiet(c, base)
        for p, o in seq:
            m0 = quiet(c, base)
            res = complete(c, base, a.model, prompt_text(tok, p, rng), o)
            time.sleep(1.5)  # the metrics of a finished request are published by the next logging tick
            d = delta(m0, metrics(c, base))
            rows.append({"phase": "sequential", "n": 1, "words": p, "out": o, **res, "server": d,
                         "foreign": d["requests"] != 1})  # fmt: skip
            print(json.dumps(rows[-1]), file=sys.stderr)
        for n, p, o in batches:
            prompts = [prompt_text(tok, p, rng) for _ in range(n)]
            results: list = [None] * n
            m0 = quiet(c, base)

            def go(i, results=results, prompts=prompts, o=o):
                results[i] = complete(c, base, a.model, prompts[i], o)

            t0 = time.monotonic()
            th = [threading.Thread(target=go, args=(i,)) for i in range(n)]
            for t in th:
                t.start()
            for t in th:
                t.join()
            wall = time.monotonic() - t0
            time.sleep(1.5)
            d = delta(m0, metrics(c, base))
            rows.append({"phase": "batch", "n": n, "words": p, "out": o, "wall_s": round(wall, 4),
                         "requests": results, "server": d, "foreign": d["requests"] != n})  # fmt: skip
            print(json.dumps({k: v for k, v in rows[-1].items() if k != "requests"}), file=sys.stderr)
        after_all = metrics(c, base)
    out = {"model": a.model, "seed": a.seed, "when": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
           "rows": rows, "totals": delta(before_all, after_all)}  # fmt: skip
    Path(a.out).write_text(json.dumps(out, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
