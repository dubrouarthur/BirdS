"""Measure local HTTP and SSE overhead without network or inference.

Run with an isolated interpreter: .venv/bin/python -I scripts/bench_http.py
Use --source to compare another checkout under the same Python environment.
"""

import argparse
import asyncio
import hashlib
import json
import math
import sys
import time
from pathlib import Path
from statistics import median

DEFAULT_ROOT = Path(__file__).resolve().parents[1]
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--source", type=Path, default=DEFAULT_ROOT, help="Checkout to benchmark")
parser.add_argument("--output", type=Path, help="Optional JSON file for metadata and per-request timings")
args = parser.parse_args()
SOURCE = args.source.resolve()
sys.path.insert(0, str(SOURCE))


def local_only(action, args):
    if action in ("socket.connect", "socket.getaddrinfo", "socket.gethostbyname", "socket.sendto"):
        raise RuntimeError("no network in this benchmark")


sys.addaudithook(local_only)
import fastapi
import httpx
import starlette
from starlette.responses import StreamingResponse

from birds.web import assets, server
from birds.web.backends import DemoBackend
from birds.web.settings import Settings

assert Path(server.__file__).resolve().is_relative_to(SOURCE)
ROUNDS, N, WARM = 5, 40, 8
FILE = "agent-mode.js"
FILE_DATA = (assets.STATIC_DIR / FILE).read_bytes()
DATA = b'data: {"type":"delta","text":"abc"}\n\n'


class Demo(DemoBackend):
    def run(self, request, ctx):
        for _ in range(61):
            ctx.emit({"type": "delta", "text": "abc"})
        ctx.emit({"type": "answer", "content": "abc", "stop_reason": "answer"})
        ctx.emit({"type": "final", "pending": []})
        # The real /api/chat stream adds 'done', yielding 64 data records.


app = server.create_app(Settings(rate_limit=0, demo_delay=0), demo=Demo(delay=0))


@app.get("/api/_bench/events")
async def events():
    async def stream():
        for _ in range(64):
            yield DATA

    return StreamingResponse(stream(), media_type="text/event-stream")


def stats(xs):
    return {
        "n": len(xs),
        "p50_ms": round(median(xs), 4),
        "p95_ms": round(sorted(xs)[math.ceil(0.95 * len(xs)) - 1], 4),
        "ms_per_request": round(sum(xs) / len(xs), 4),
        "sum_ms": round(sum(xs), 3),
    }


async def main():
    timings = {}

    async def measured(scope, receive, send):
        async def record(msg):
            body = msg.get("body")
            if body and msg["type"] == "http.response.body" and body.startswith(b"data:"):
                if not timings["events"]:
                    timings["first"] = time.perf_counter_ns()
                timings["events"] += 1
            await send(msg)

        await app(scope, receive, record)

    endpoints = {
        "static": f"/static/v/{assets.version()}/{FILE}",
        "health": "/api/health",
        "sse64": "/api/_bench/events",
        "chat64": "/api/chat",
    }
    info = {
        "python": sys.version.split()[0],
        "fastapi": fastapi.__version__,
        "starlette": starlette.__version__,
        "httpx": httpx.__version__,
        "source": str(SOURCE),
        "rounds": ROUNDS,
        "n_per_round": N,
        "warmup_per_route": WARM,
        "server_sha256": hashlib.sha256(Path(server.__file__).read_bytes()).hexdigest(),
        "file_sha256": hashlib.sha256(FILE_DATA).hexdigest(),
        "static_count": sum(p.is_file() for p in assets.STATIC_DIR.rglob("*")),
        "middleware": [m.cls.__name__ for m in app.user_middleware],
        "endpoints": endpoints,
    }
    print(json.dumps(info), flush=True)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=measured),
        base_url="http://testserver",
        headers={"Accept-Encoding": "identity"},
        trust_env=False,
    ) as client:
        samples = {k: [] for k in endpoints}

        async def run(name):
            timings.update(events=0, first=None)
            t0 = time.perf_counter_ns()
            if name == "chat64":
                res = await client.post(
                    endpoints[name], json={"mode": "demo", "messages": [{"role": "user", "content": "Bonjour"}]}
                )
            else:
                res = await client.get(endpoints[name])
            elapsed = (time.perf_counter_ns() - t0) / 1e6
            assert res.status_code == 200, (name, res.status_code)
            if name == "static":
                assert res.content == FILE_DATA and "immutable" in res.headers.get("cache-control", "")
            elif name == "health":
                assert res.json()["model_state"] == "ready" and not res.json()["models"]
            else:
                assert res.headers["content-type"].startswith("text/event-stream")
                assert res.content.count(b"data:") == timings["events"] == 64, (
                    name,
                    timings["events"],
                    len(res.content),
                )
                if name == "sse64":
                    assert res.content == 64 * DATA
                else:
                    assert b'"done"' in res.content and b'"error"' not in res.content
            return elapsed, (timings["first"] - t0) / 1e6 if timings["first"] else None

        for name in endpoints:
            for _ in range(WARM):
                await run(name)
        for rnd in range(ROUNDS):
            keys = list(endpoints)
            idx = rnd % len(keys)
            for name in keys[idx:] + keys[:idx]:
                seq = [await run(name) for _ in range(N)]
                samples[name].append(seq)
                print(rnd + 1, name, stats([v for v, _ in seq]), flush=True)
    results = {}
    for name, rounds in samples.items():
        times = [x for seq in rounds for x, _ in seq]
        first = [d for seq in rounds for _, d in seq if d is not None]
        results[name] = stats(times) | {"round_p50_ms": [round(median([x for x, _ in seq]), 4) for seq in rounds]}
        if first:
            results[name]["first_data"] = stats(first)
    if args.output:
        args.output.write_text(json.dumps({"meta": info, "results": results, "raw_ms": samples}, indent=2))
    print(json.dumps(results, indent=2))


if __name__ == "__main__":
    asyncio.run(main())
