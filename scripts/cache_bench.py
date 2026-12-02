"""Before / after bench of the caches for repeated questions (docs/CACHES.md, docs/measures/caches-2026-12-02.md).

Two parts:

1. ``--offline`` (default): a fixed replay of 50 first-turn questions with realistic repeats (« météo à Lyon »,
   « 100 dollars en euros », « qui est l'Unesco »…), several people, some asking twice, a few with personal
   instructions or in a temporary chat, through the real server (/api/chat), the real harness and tools, on the
   demo's recorded upstream answers (birds/web/demo_data: no network) and a scripted model that is deterministic on
   its input. Vercel is simulated: 4 instances (each its own geo.POLICY L1), turns spread among them, an instance
   restarting cold now and then; one shared in-process store. Run twice, flags off then on (L2 + memo « on »).
   Measured: upstream requests, calls that reached the model, generated tokens, estimated Wh (the meter), answers
   and widgets equal between the two runs, store commands.
2. ``--live N``: N questions against the live model (BIRD_BASE_URL, BIRD_MODEL, BIRD_API_KEY), tools on the same
   recorded answers. Each question: twice with the memo off (the reference determinism), then three people with
   the memo on (miss, miss + written at k=2, replayed). Measured: time to the first answer token at the client,
   total time, equality of the texts.

    .venv/bin/python scripts/cache_bench.py --offline --json /tmp/cache_offline.json
    BIRD_BASE_URL=… BIRD_MODEL=adubrou/Bird-S-4B BIRD_API_KEY=… .venv/bin/python scripts/cache_bench.py --live 3
"""

from __future__ import annotations

import argparse
import json
import os
import random
import re
import sys
import threading
import time
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from birds.harness import answer_cache, geo, toolcache  # noqa: E402
from birds.harness.answer_cache import Memo  # noqa: E402
from birds.harness.toolcache import L2, MemoryCacheStore  # noqa: E402

SECRET = b"bench-secret-bench-secret-bench!"

# (question, people who ask it, extra fields): 50 first turns
REPLAY = [
    ("Quel temps fait-il à Lyon ?", ["p1", "p2", "p3", "p4", "p1", "p5", "p6", "p7", "p8", "p2"], {}),
    ("Météo à Lille demain ?", ["p9", "p10", "p11", "p9"], {}),
    ("Combien font 100 dollars en euros ?", ["p12", "p13", "p14", "p15", "p12", "p16", "p17", "p18"], {}),
    ("Qui est l'Unesco ?", ["p19", "p20", "p21", "p22", "p20", "p23"], {}),
    ("Roubaix, combien d'habitants ?", ["p24", "p25", "p26", "p27", "p24"], {}),
    ("Quels sont les jours fériés en 2026 ?", ["p28", "p29", "p30", "p31", "p32"], {}),
    ("Trouve des articles scientifiques sur les batteries sodium-ion", ["p33", "p34", "p35", "p33"], {}),
    ("Bonjour, qui es-tu ?", ["p36", "p37", "p38", "p39"], {}),
    # never shared: personal instructions, a temporary chat
    ("Quel temps fait-il à Lyon ?", ["p40", "p41"], {"personal": {"about": "J'habite Lyon 3e, deux enfants"}}),
    ("Combien font 100 dollars en euros ?", ["p42", "p43"], {"temporary": True}),
]

TOOLS = [  # the scripted model's choice for each question (a stand-in for the real model, never Bird's routing)
    (r"temps fait-il à Lyon", "get_weather", {"place": "Lyon"}),
    (r"Lille demain", "get_weather", {"place": "Lille", "day": "demain"}),
    (r"dollars en euros", "convert_currency", {"amount": 100, "from": "USD", "to": "EUR"}),
    (r"Unesco", "lookup_entity", {"name": "Unesco"}),
    (r"Roubaix", "find_commune", {"name": "Roubaix"}),
    (r"fériés en 2026", "work_calendar", {"period": "jours fériés 2026"}),
    (r"sodium-ion", "find_papers", {"query": "batteries sodium-ion"}),
]


class JsonTok:
    """The prompt is the JSON of what the chat template was given (deterministic, cheap)."""

    def apply_chat_template(self, messages, tools=None, enable_thinking=False, tokenize=False,
                            add_generation_prompt=False):  # fmt: skip
        return json.dumps({"think": enable_thinking, "tools": [t["function"]["name"] for t in tools or []],
                           "messages": messages}, ensure_ascii=False)  # fmt: skip


class ScriptLLM:
    """A model deterministic on its input: a tool call for a known question, then a sentence built from the tool's
    result. Counts the calls and tokens that reached it."""

    url = "https://scripted.invalid/v1/completions"
    model = "bird-scripted"
    temperature = 0.0

    def __init__(self):
        self.calls, self.tokens_out, self.lock = 0, 0, threading.Lock()

    def generate(self, prompt, max_tokens, stop, *, on_token=None, **_):
        try:
            messages = json.loads(prompt)["messages"]
        except (ValueError, KeyError, TypeError):
            messages = []
        last = messages[-1] if messages else {}
        user = next((m["content"] for m in reversed(messages) if m.get("role") == "user"), "")
        text = "Bonjour, je suis Bird, conçu en France."
        if last.get("role") == "tool":
            first = re.sub(r"\s+", " ", str(last.get("content") or ""))[:160]
            text = f"Voici ce que dit la source : {first}"
        else:
            for pattern, tool, args in TOOLS:
                if re.search(pattern, str(user)):
                    params = "".join(f"<parameter={k}>\n{v}\n</parameter>\n" for k, v in args.items())
                    text = f"<tool_call>\n<function={tool}>\n{params}</function>\n</tool_call>"
                    break
        if on_token:
            on_token(text)
        n_in, n_out = len(prompt) // 4, max(1, len(text) // 4)
        with self.lock:
            self.calls += 1
            self.tokens_out += n_out
        return {"text": text, "prompt_tokens": n_in, "completion_tokens": n_out, "busy_seconds": 0.0,
                "seconds": 0.0, "finish_reason": "stop"}  # fmt: skip


class SlowStore(MemoryCacheStore):
    """The shared store with a latency per call (a parameter of the bench, not a measure of Upstash)."""

    def __init__(self, latency: float):
        super().__init__()
        self.latency = latency

    def pipeline(self, commands):
        if self.latency:
            time.sleep(self.latency)
        return super().pipeline(commands)


def _events(text: str) -> list[dict]:
    return [json.loads(f[6:]) for f in text.split("\n\n") if f.startswith("data: ")]


def offline(on: bool, *, instances: int = 4, cold: float = 0.1, seed: int = 7, latency: float = 0.0) -> dict:
    from fastapi.testclient import TestClient

    from birds.web import demo_widgets, quota
    from birds.web.backends import HarnessBackend
    from birds.web.server import create_app, harness_config
    from birds.web.settings import Settings
    from tests.cache_fixtures import RecordedHttp

    recorded = datetime.fromisoformat(demo_widgets.MET_RECORDED)
    from birds.harness import guard
    from birds.harness.tools import weather

    guard.resolve = lambda host: ["93.184.216.34"]
    weather.utcnow = lambda: recorded
    who = ["?"]
    quota.fingerprint = lambda key, day, ip: who[0]
    s = Settings(demo_delay=0.0, signing_secret=SECRET, signing="configured", rate_limit=0)
    llm, http, store = ScriptLLM(), RecordedHttp(), SlowStore(latency)
    model = Memo(llm, store, SECRET, mode="on", k=2, sleep=lambda x: None, background=False) if on else llm
    backend = HarnessBackend(model, JsonTok(), kind="completions", model="bird-scripted", http=http,
                             config=harness_config(s))  # fmt: skip
    app = create_app(s, server_backend=backend)
    rng = random.Random(seed)
    turns = [(q, p, extra) for q, people, extra in REPLAY for p in people]
    rng.shuffle(turns)

    def instance() -> geo.Policy:
        p = geo.Policy()
        p.sleep, p.wait_turn = (lambda x: None), (lambda host: None)
        p.l2 = L2(store, SECRET, background=False) if on else None
        return p

    pool = [instance() for _ in range(instances)]
    out, colds, t0 = [], 0, time.monotonic()
    toolcache.STATS.clear()
    answer_cache.STATS.clear()
    with TestClient(app) as client:
        for i, (q, person, extra) in enumerate(turns):
            k = rng.randrange(instances)
            if rng.random() < cold:  # this instance was recycled: cold start, empty memory
                pool[k], colds = instance(), colds + 1
            geo.POLICY = pool[k]
            who[0] = person
            body = {"messages": [{"role": "user", "content": q}], "lang": "fr", "temporary": False, **extra}
            calls_before, up_before = llm.calls, len(http.calls)
            t = time.monotonic()
            r = client.post("/api/chat", json=body)
            ev = _events(r.text)
            answer = next((e for e in ev if e["type"] == "answer"), {})
            usage = next((e for e in ev if e["type"] == "usage"), {})
            widgets = [w for e in ev if e["type"] == "widget" for w in e.get("widgets") or []]
            out.append({"i": i, "q": q, "who": person, "personal": "personal" in extra,
                        "temporary": bool(extra.get("temporary")), "answer": answer.get("content", ""),
                        "widgets": json.dumps(widgets, sort_keys=True, ensure_ascii=False),
                        "model_calls": llm.calls - calls_before, "upstream": len(http.calls) - up_before,
                        "wh": usage.get("energy_wh") or 0.0, "memo": (usage.get("memo_reuse") or {}).get("calls", 0),
                        "seconds": round(time.monotonic() - t, 4)})  # fmt: skip
    geo.POLICY = geo.Policy()
    return {
        "flags": "on" if on else "off",
        "turns": out,
        "upstream": len(http.calls),
        "model_calls": llm.calls,
        "tokens_out": llm.tokens_out,
        "wh": round(sum(t["wh"] for t in out), 4),
        "replayed_turns": sum(1 for t in out if t["memo"]),
        "cold_starts": colds,
        "store_commands": len(store.commands),
        "stats": {**dict(toolcache.STATS), **dict(answer_cache.STATS)},
        "wall_s": round(time.monotonic() - t0, 2),
    }


def compare(off: dict, on: dict) -> dict:
    same_answer = sum(1 for a, b in zip(off["turns"], on["turns"], strict=True) if a["answer"] == b["answer"])
    same_widgets = sum(1 for a, b in zip(off["turns"], on["turns"], strict=True) if a["widgets"] == b["widgets"])
    private = [t for t in on["turns"] if t["personal"] or t["temporary"]]
    hits = toolcache_hits(on["stats"])
    return {
        "turns": len(off["turns"]),
        "upstream": [off["upstream"], on["upstream"]],
        "model_calls": [off["model_calls"], on["model_calls"]],
        "tokens_out": [off["tokens_out"], on["tokens_out"]],
        "wh": [off["wh"], on["wh"]],
        "replayed_turns": on["replayed_turns"],
        "same_answer": same_answer,
        "same_widgets": same_widgets,
        "private_turns_replayed": sum(1 for t in private if t["memo"]),
        "l2": hits,
        "cold_starts": on["cold_starts"],
        "store_commands": on["store_commands"],
    }


def toolcache_hits(stats: dict) -> dict:
    agg: dict[str, int] = {}
    for k, n in stats.items():
        if k.startswith("l2:"):
            ev = k.rsplit(":", 1)[1]
            agg[ev] = agg.get(ev, 0) + n
    eligible = agg.get("hit_l1", 0) + agg.get("hit_l2", 0) + agg.get("miss", 0)
    if eligible:
        agg["hit_rate"] = round((agg.get("hit_l1", 0) + agg.get("hit_l2", 0)) / eligible, 3)
    return agg


# ---------------------------------------------------------------- live


LIVE = ["Quel temps fait-il à Lyon ?", "Combien font 100 dollars en euros ?", "Qui est l'Unesco ?",
        "Roubaix, combien d'habitants ?", "Bonjour, qui es-tu ?"]  # fmt: skip


def live(n: int) -> dict:
    from fastapi.testclient import TestClient

    from birds.harness import CompletionsClient, guard
    from birds.harness.tools import weather
    from birds.web import demo_widgets, quota
    from birds.web.backends import HarnessBackend
    from birds.web.server import create_app, harness_config
    from birds.web.settings import Settings
    from tests.cache_fixtures import RecordedHttp

    base, model = os.environ["BIRD_BASE_URL"], os.environ.get("BIRD_MODEL", "adubrou/Bird-S-4B")
    recorded = datetime.fromisoformat(demo_widgets.MET_RECORDED)
    guard.resolve = lambda host: ["93.184.216.34"]
    weather.utcnow = lambda: recorded
    who = ["?"]
    quota.fingerprint = lambda key, day, ip: who[0]
    s = Settings(demo_delay=0.0, signing_secret=SECRET, signing="configured", rate_limit=0, base_url=base, model=model)
    raw = CompletionsClient(base, model, os.environ.get("BIRD_API_KEY"), timeout=120)
    store = MemoryCacheStore()
    memo = Memo(raw, store, SECRET, mode="on", k=2, background=False)
    rows = []

    def turn(client, q: str, person: str) -> dict:
        who[0] = person
        body = {"messages": [{"role": "user", "content": q}], "lang": "fr", "temporary": False}
        t0, first, text, usage, answered = time.monotonic(), None, "", {}, 0.0
        with client.stream("POST", "/api/chat", json=body) as r:
            for line in r.iter_lines():
                if not line.startswith("data: "):
                    continue
                e = json.loads(line[6:])
                if e["type"] == "delta" and first is None and e.get("content", "").strip():
                    first = time.monotonic() - t0
                if e["type"] == "answer":
                    text, answered = e.get("content", ""), time.monotonic() - t0
                if e["type"] == "usage" and not usage:  # the turn's receipt (a later one: the next steps)
                    usage = e
        # « answer »: the answer is complete on screen; « total »: the stream ends (next steps included)
        return {"ttft": round(first or 0.0, 3), "answer": round(answered, 3), "total": round(time.monotonic() - t0, 3),
                "text": text,
                "memo": (usage.get("memo_reuse") or {}).get("calls", 0), "tokens_out": usage.get("completion_tokens"),
                "wh": usage.get("energy_wh")}  # fmt: skip

    for q in LIVE[:n]:
        row = {"q": q}
        for label, llm in (("off", raw), ("on", memo)):
            geo.POLICY = geo.Policy()
            backend = HarnessBackend(llm, kind="completions", model=model, http=RecordedHttp(),
                                     config=harness_config(s))  # fmt: skip
            with TestClient(create_app(s, server_backend=backend)) as client:
                people = ("a", "b") if label == "off" else ("c", "d", "e")
                row[label] = [turn(client, q, f"{label}-{p}") for p in people]
        rows.append(row)
    return {"rows": rows}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--offline", action="store_true")
    ap.add_argument("--live", type=int, default=0)
    ap.add_argument("--latency", type=float, default=0.0, help="simulated store latency per call, seconds")
    ap.add_argument("--json")
    a = ap.parse_args()
    result: dict = {}
    if a.offline or not a.live:
        off, on = offline(False, latency=a.latency), offline(True, latency=a.latency)
        result["offline"] = compare(off, on)
        result["offline_wall_s"] = [off["wall_s"], on["wall_s"]]
        print(json.dumps(result["offline"], indent=1, ensure_ascii=False))
    if a.live:
        got = live(a.live)
        result["live"] = got
        for row in got["rows"]:
            off, on = row["off"], row["on"]
            print(json.dumps({"q": row["q"], "off_same": off[0]["text"] == off[1]["text"],
                              "on_same": len({x["text"] for x in on}) == 1,
                              "ttft": [x["ttft"] for x in off + on], "answer": [x["answer"] for x in off + on],
                              "total": [x["total"] for x in off + on], "wh": [x["wh"] for x in off + on],
                              "memo": [x["memo"] for x in on]}, ensure_ascii=False))  # fmt: skip
    if a.json:
        Path(a.json).write_text(json.dumps(result, indent=1, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    main()
