"""Measure server startup and time to the first streamed word in fresh local processes.

    .venv/bin/python scripts/bench_chat_startup.py --runs 5

The Studio sample uses the demo's normal delays. The chat sample exercises HarnessBackend with a
scripted completion and local tokenizer. Neither measures model latency or contacts an endpoint.
"""

from __future__ import annotations

import argparse
import json
import statistics
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class _Tokenizer:
    def apply_chat_template(self, messages, tools=None, enable_thinking=False, **kwargs):
        return json.dumps({"think": enable_thinking, "tools": [t["function"]["name"] for t in tools or []],
                           "messages": messages}, ensure_ascii=False)


def _sample(kind):
    sys.path.insert(0, str(ROOT))
    start = time.perf_counter()
    from birds.web.server import create_app
    from birds.web.settings import Settings

    imported = time.perf_counter()
    settings = Settings(demo_delay=1.0, rate_limit=0, signing_secret=b"local-benchmark", signing="configured")
    body = {"messages": [{"role": "user", "content": "Bonjour"}]}
    if kind == "studio":
        agent = dict(id="agent-0001", name="Assistant réunions", description="Comptes rendus",
                     instructions="Réponds en puces courtes.", tools=["web_search", "make_document", "run_python"],
                     skills=[], mcp=[])
        body["studio"] = {"agent": agent, "skills": [], "servers": []}
        app = create_app(settings)
    else:
        from birds.harness import FakeClient
        from birds.web.backends import HarnessBackend

        llm = FakeClient(["Bonjour, voici la réponse complète."] * 2)
        app = create_app(settings, server_backend=HarnessBackend(llm, _Tokenizer(), model="bird-test"))
    ready = time.perf_counter()
    from fastapi.testclient import TestClient

    results = {"import_ms": imported - start, "build_ms": ready - imported, "startup_ms": ready - start}
    with TestClient(app) as client:
        for label in ("first_ms", "second_ms"):
            t0 = time.perf_counter()
            with client.stream("POST", "/api/chat", json=body) as response:
                response.raise_for_status()
                for line in response.iter_lines():
                    if line.startswith("data: ") and json.loads(line[6:]).get("type") == "delta":
                        results[label] = time.perf_counter() - t0
                        break
                else:
                    raise RuntimeError("No text was streamed")
    return {key: round(value * 1000, 1) for key, value in results.items()}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runs", type=int, default=5)
    parser.add_argument("--sample", choices=("studio", "chat"), help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.sample:
        print(json.dumps(_sample(args.sample)))
        return
    if args.runs < 1:
        parser.error("--runs must be positive")
    for kind in ("studio", "chat"):
        samples = []
        for _ in range(args.runs):
            result = subprocess.run([sys.executable, __file__, "--sample", kind], capture_output=True, text=True,
                                    timeout=60, cwd=ROOT, check=True)
            samples.append(json.loads(result.stdout.splitlines()[-1]))
        medians = {k: round(statistics.median(row[k] for row in samples), 1) for k in samples[0]}
        print(json.dumps({"scenario": kind, "median": medians, "samples": samples}), flush=True)


if __name__ == "__main__":
    main()
