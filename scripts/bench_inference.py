"""Bird inference A/B on an HF endpoint. Default prints a plan with zero network access.

    .venv/bin/python scripts/bench_inference.py --words 128 2048 --tokens 128
    python3 scripts/bench_inference.py --bird-fast --live --tokens 64
    .venv/bin/python scripts/bench_inference.py --live --expect-context 16384 --out A.json
    # Change ONE server setting separately, wait for the replica to be ready, keep the same hardware and load.
    .venv/bin/python scripts/bench_inference.py --live --expect-context 32768 --out B.json

Uses the profile's usual environment (default BIRD_MODEL_35B_FAST_BASE_URL and BIRD_MODEL_35B_FAST_API_KEY).
--bird-fast selects the endpoint pinned in the Bird code evaluation and requires only
BIRD_MODEL_35B_FAST_API_KEY in this process. No other API key or URL is used in that mode.
Only --live sends requests. At most two metadata reads and 36 bounded generations, no retries.
--words sizes the synthetic payload, never the server context. --expect-context checks the served
window (/props per slot or /v1/models), even if the configured client limit differs.

Compare matching rows across runs on an idle endpoint with a fresh prefix cache. Cold = distinct
seeded prefixes, warm = immediate replay, never a claim about replica startup or a cache hit.
Check cached_tokens, actual input and output lengths. Times start at dispatch. headers_ms and
event_ms mark the headers and first SSE event, TTFT the first nonempty generated piece. Fields
are means unless marked as maxima or aggregate. Aggregate tokens/s includes prefill and waiting
over the whole batch. Missing counters stay null, even when only one response omits a field.
For 1 vs 2 clients compare the slowest TTFT, server decode time and reported queue_ms. Where
queue_ms is null, outside_compute_ms (wall minus prompt and decode) includes network, proxy and
scheduling too. A growing gap with stable decode suggests contention but cannot isolate queue time.
"""

from __future__ import annotations

import argparse
import json
import os
import random
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from statistics import mean

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from birds.harness import capacity, chatroute, llm, models
from birds.harness.template import TemplateTokenizer
from scripts.measure_energy import synthetic_message


def _number(value):
    return type(value) in (int, float) and 0 <= value <= 3_600_000


def _metadata(client, path):
    try:
        response = client.get(path, timeout=8)
        data = response.json() if response.is_success else None
        return data if isinstance(data, dict) else {}
    except (httpx.HTTPError, ValueError):
        return {}


def _request(endpoint, tokenizer, words, tokens, rng):
    text = synthetic_message(words, rng, "Recopie cette liste en boucle, séparée par des virgules, sans titre.")
    messages = [{"role": "user", "content": text}]
    kwargs = {"enable_thinking": False, "reasoning_effort": "off"}
    extra = {"stream_options": {"include_usage": True}}
    if endpoint.route == "chat":
        return chatroute.body(endpoint.model, {"messages": messages, "kwargs": kwargs}, tokens, 0, True, extra)
    prompt = tokenizer.apply_chat_template(messages, add_generation_prompt=True, **kwargs)
    return dict(model=endpoint.model, prompt=prompt, max_tokens=tokens, temperature=0, stream=True, **extra)


def _stream(client, route, barrier, body):
    # No automatic retry, route fallback or shortening of the requested generation during measurement.
    chunks = chatroute.ChatDeltas(False) if "messages" in body else None
    usage, timings, stats = {}, {}, {}
    first, done = None, False
    barrier.wait(timeout=5)
    start = time.monotonic()
    with client.stream("POST", route, json=body) as response:
        stats["headers_ms"] = (time.monotonic() - start) * 1000
        response.raise_for_status()
        for line in response.iter_lines():
            now = time.monotonic()
            if now - start > 90:
                raise TimeoutError
            if not line.startswith("data:"):
                continue
            data = line[5:].strip()
            if data == "[DONE]":
                done = True
                break
            obj = json.loads(data)
            if obj.get("error"):
                raise ValueError
            stats.setdefault("event_ms", (now - start) * 1000)
            if first is None and (chunks.feed(obj) if chunks else llm._piece(obj)):
                first = now
            usage.update(obj.get("usage") or {})
            timings.update(obj.get("timings") or {})
    end = time.monotonic()
    if not done or first is None:
        raise ValueError  # a truncated or non-streaming response cannot be timed reliably
    cached = (usage.get("prompt_tokens_details") or {}).get("cached_tokens", timings.get("cache_n"))
    prompt, output = usage.get("prompt_tokens"), usage.get("completion_tokens", timings.get("predicted_n"))
    if prompt is None and _number(timings.get("prompt_n")) and _number(cached):
        prompt = timings["prompt_n"] + cached
    stats.update(
        {
            k: timings[k]
            for k in ("prompt_ms", "predicted_ms", "predicted_per_second", "queue_ms")
            if _number(timings.get(k))
        }
    )
    if "prompt_ms" in stats and "predicted_ms" in stats:
        stats["outside_compute_ms"] = (end - start) * 1000 - stats["prompt_ms"] - stats["predicted_ms"]
    for key, value in (("prompt_tokens", prompt), ("output_tokens", output), ("cached_tokens", cached)):
        if _number(value):
            stats[key] = value
    return start, first, end, stats


def _aggregate(batches):
    elapsed = sum(max(r[2] for r in batch) - min(r[0] for r in batch) for batch in batches)
    samples = [sample for batch in batches for sample in batch]
    ttfts = [(first - start) * 1000 for start, first, _, _ in samples]
    totals = [s.get("output_tokens") for _, _, _, s in samples]
    rate = sum(totals) / elapsed if elapsed > 0 and None not in totals else None
    out = {
        "ttft_ms": mean(ttfts),
        "max_ttft_ms": max(ttfts),
        "aggregate_tokens_s": rate,
        "batch_ms": 1000 * elapsed / len(batches),
    }
    for key in (
        "prompt_tokens",
        "output_tokens",
        "cached_tokens",
        "headers_ms",
        "event_ms",
        "prompt_ms",
        "predicted_ms",
        "predicted_per_second",
        "queue_ms",
        "outside_compute_ms",
    ):
        values = [s.get(key) for _, _, _, s in samples]
        out[key] = mean(values) if None not in values else None
    return {key: round(value, 3) if value is not None else None for key, value in out.items()}


def _run(args, report, transport):
    spec = models.REGISTRY[args.profile]
    if args.bird_fast:
        # Pin the destination, route and model, even in a checkout with a different default provider.
        from scripts.code_arms_eval import ENDPOINT

        key = os.environ.get(spec.env_key, "").strip()
        if not key:
            return "missing_bird_fast_secret"
        endpoint = models.endpoint(spec, {spec.env_base: ENDPOINT, spec.env_key: key})
    else:
        endpoint = models.endpoint(spec, os.environ)
    if not endpoint or not models._inference_endpoint(endpoint.base_url):
        return "missing_or_invalid_hf_endpoint"
    base = llm.normalize_base_url(endpoint.base_url)
    url = httpx.URL(base)
    if not models._inference_endpoint(str(url)) or url.raw_path != b"/v1" or url.fragment:
        return "invalid_hf_path"
    headers = {"Authorization": f"Bearer {endpoint.api_key}"} if endpoint.api_key else {}
    route = "/v1/chat/completions" if endpoint.route == "chat" else "/v1/completions"
    rng = random.Random(args.seed)
    tokenizer = None if endpoint.route == "chat" else models.template_of(spec) or TemplateTokenizer()
    with (
        httpx.Client(
            base_url=base[:-3],
            headers=headers,
            transport=transport,
            follow_redirects=False,
            timeout=httpx.Timeout(90, connect=10),
        ) as client,
        ThreadPoolExecutor(max_workers=2) as pool,
    ):
        # Open two idle connections before the timed trials. Extract only numeric capacity, never raw metadata.
        props, served = pool.map(lambda path: _metadata(client, path), ("/props", "/v1/models"))
        context, source = capacity.read_context(served, props, endpoint.model)
        slots = props.get("total_slots")
        report.update(
            route=route,
            served_context=context,
            context_source=source or None,
            configured_context=endpoint.context,
            slots=slots if _number(slots) else None,
        )
        if args.expect_context and args.expect_context != context:
            return "served_context_unverified_or_different"
        for words in args.words:
            for n in (1, 2):
                runs = {"cold": [], "warm": []}
                for _ in range(args.rounds):
                    requests = [_request(endpoint, tokenizer, words, args.tokens, rng) for _ in range(n)]
                    for batches in runs.values():
                        barrier = threading.Barrier(n)
                        jobs = [pool.submit(_stream, client, route, barrier, body) for body in requests]
                        batches.append([job.result() for job in jobs])
                for phase, batches in runs.items():
                    report["rows"].append(dict(words=words, concurrent=n, phase=phase, **_aggregate(batches)))


def main(argv=None, *, transport=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--bird-fast", action="store_true", help="Use Bird's pinned 35B Fast inference endpoint")
    parser.add_argument("--profile", choices=models.REGISTRY, default="bird-35b-fast")
    parser.add_argument("--words", nargs="+", type=int, default=[128, 2048])
    parser.add_argument("--tokens", type=int, default=128, help="maximum output tokens per generation")
    parser.add_argument("--rounds", type=int, default=1)
    parser.add_argument("--seed", type=int, default=20261212)
    parser.add_argument("--expect-context", type=int)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args(argv)
    if args.bird_fast and args.profile != models.BIRD_35B_FAST.key:
        parser.error("--bird-fast requires the bird-35b-fast profile")
    count = 6 * args.rounds * len(args.words)
    if len(set(args.words)) != len(args.words) or not all(1 <= w <= 8192 for w in args.words):
        parser.error("use distinct lengths of 1 to 8192 words")
    if not (1 <= args.tokens <= 512 and 1 <= args.rounds <= 3 and count <= 36):
        parser.error("limits are 512 output tokens, 3 rounds and 36 generations")
    if args.expect_context is not None and args.expect_context <= 0:
        parser.error("expected context must be positive")
    report = dict(
        live=args.live,
        profile=args.profile,
        seed=args.seed,
        words=args.words,
        max_tokens=args.tokens,
        rounds=args.rounds,
        expect_context=args.expect_context,
        planned_generations=count,
        rows=[],
    )
    if args.live:
        try:
            error = _run(args, report, transport)
        except httpx.HTTPStatusError as exc:
            error = f"http_{exc.response.status_code}"
        except (httpx.TimeoutException, TimeoutError):
            error = "timeout"
        except (httpx.HTTPError, httpx.InvalidURL):
            error = "transport_error"
        except (ValueError, TypeError, AttributeError, IndexError, OverflowError):
            error = "invalid_config_or_stream"
        if error:
            report["error"] = error
    payload = json.dumps(report, indent=2, allow_nan=False) + "\n"
    if args.out:
        args.out.write_text(payload, encoding="utf-8")
    else:
        sys.stdout.write(payload)
    return int("error" in report)


if __name__ == "__main__":
    raise SystemExit(main())
