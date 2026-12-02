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
import tempfile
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


# ---------------------------------------------------------------- lives (--ttl): the table before / after

# the lives before the change of 2 December 2026 (the constants then in code), set through BIRD_CACHE_TTL_<KIND>
OLD_TTLS = {"encyclopedia": "1d", "papers": "1d", "companies": "1d", "places": "7d", "statistics": "1d",
            "images": "7d", "holidays": "30d", "water": "1d", "routes": "7d", "search": "20m", "weather": "30m",
            "news": "0", "quotes": "5m", "tenders": "1h", "pois": "7d"}  # fmt: skip
NONE_TTLS = dict.fromkeys(OLD_TTLS, "0")  # no cache at all: the reference answers (weather keeps MET's minimum)
# the tool calls of the public questions of REPLAY (same daily proportions), run as the agent runs them: the
# chat path is not used here, because the request's tool selection refuses the scripted model's lookup_entity and
# find_commune (the server offers a subset of tools per request), so it never reached Wikipedia nor the API Géo
DAILY = [
    ("get_weather", {"place": "Lyon"}, 10), ("get_weather", {"place": "Lille", "day": "demain"}, 4),
    ("convert_currency", {"amount": 100, "from": "USD", "to": "EUR"}, 8), ("lookup_entity", {"name": "Unesco"}, 6),
    ("find_commune", {"name": "Roubaix"}, 5), ("work_calendar", {"period": "2026"}, 5),
    ("find_papers", {"query": "batteries sodium-ion"}, 4),
]  # fmt: skip


class AgedPolicy(geo.Policy):
    """geo.Policy that notes the age of every entry it serves (per kind): how stale a longer life can make data."""

    def __init__(self, ages: dict):
        super().__init__()
        self.ages = ages

    def get(self, key, disk=None):
        got = super().get(key, disk)
        if got is not None:
            hit = self.cache.get(key)
            if hit is not None and hit[2]:
                self.ages.setdefault(self.kind_of(key), []).append(self.wall() - hit[2])
        return got


def ttl_run(table: dict, *, days: int = 14, instances: int = 4, idle_s: float = 900.0, seed: int = 7) -> dict:
    """The tool calls of DAILY every day for ``days`` days (simulated clock, random waking hours), on ``instances``
    instances that start cold after ``idle_s`` without a request (Vercel), L2 on: upstream calls per kind, hit rate,
    the tools' texts and widgets, ages of what was served."""
    from birds.harness import Config, cachepolicy, guard
    from birds.harness.tools import TOOLS, weather
    from birds.web import demo_widgets
    from tests.cache_fixtures import RecordedHttp, run_tool

    saved = {k: os.environ.get(cachepolicy._env_name(k)) for k in cachepolicy.KINDS}
    for k, v in table.items():
        os.environ[cachepolicy._env_name(k)] = v
    try:
        recorded = datetime.fromisoformat(demo_widgets.MET_RECORDED)
        guard.resolve = lambda host: ["93.184.216.34"]
        weather.utcnow = lambda: recorded
        clock = [recorded.timestamp()]
        sim = lambda: clock[0]  # noqa: E731
        http, store = RecordedHttp(), MemoryCacheStore(now=sim)
        rng = random.Random(seed)
        start = clock[0] - (clock[0] % 86400)
        calls = []
        for d in range(days):
            for tool, args, n in DAILY:
                for _ in range(n):
                    calls.append((start + d * 86400 + rng.uniform(8 * 3600, 22 * 3600), tool, args))
        calls.sort(key=lambda c: c[0])
        ages: dict = {}

        def instance() -> geo.Policy:
            p = AgedPolicy(ages)
            p.sleep, p.wait_turn, p.wall = (lambda x: None), (lambda host: None), sim
            p.l2 = L2(store, SECRET, background=False, wall=sim)
            return p

        pool = [instance() for _ in range(instances)]
        last = [0.0] * instances
        out, colds = [], 0
        toolcache.STATS.clear()
        with tempfile.TemporaryDirectory() as tmp:
            cfg = Config(workspace=Path(tmp), audit_file=None, geo_cache_dir=None)
            for at, tool, args in calls:
                clock[0] = at
                k = rng.randrange(instances)
                if at - last[k] > idle_s:
                    pool[k], colds = instance(), colds + 1
                last[k] = at
                geo.POLICY = pool[k]
                try:
                    got = run_tool(TOOLS[tool], args, cfg, http, now=at)
                except Exception as e:  # noqa: BLE001 - a tool error is an outcome too (compared as such)
                    got = {"text": f"error: {e}", "widget": None}
                out.append({"tool": tool, "text": got["text"],
                            "widget": json.dumps(got["widget"], sort_keys=True, ensure_ascii=False, default=str)})  # fmt: skip
        geo.POLICY = geo.Policy()
        per_kind: dict[str, int] = {}
        for host in http.calls:
            kind = cachepolicy.kind_of_url(f"https://{host}/")
            per_kind[kind] = per_kind.get(kind, 0) + 1

        def pct(xs, p):
            xs = sorted(xs)
            return round(xs[int(p * (len(xs) - 1))] / 3600, 1) if xs else None

        return {"turns": out, "upstream": len(http.calls), "upstream_per_kind": dict(sorted(per_kind.items())),
                "hits": toolcache_hits(dict(toolcache.STATS)), "cold_starts": colds,
                "served_age_h": {k: {"n": len(v), "p50": pct(v, 0.5), "p95": pct(v, 0.95), "max": pct(v, 1.0)}
                                 for k, v in sorted(ages.items()) if k != "weather"}}  # fmt: skip
    finally:
        for k, v in saved.items():
            if v is None:
                os.environ.pop(cachepolicy._env_name(k), None)
            else:
                os.environ[cachepolicy._env_name(k)] = v


# cache-level model for the kinds the replay does not reach (no recorded answers for them): a day's requests
# (Zipf 1.1 over distinct keys, at random waking hours), a single shared level. An assumption of load, said as such.
MODEL_LOAD = {"companies": (30, 400), "search": (300, 2000), "news": (60, 12), "quotes": (80, 40), "routes": (30, 300),
              "statistics": (40, 150), "images": (50, 500), "water": (20, 200), "tenders": (10, 50)}  # fmt: skip


def ttl_model(kind: str, life: float, *, days: int = 14, seed: int = 11) -> dict:
    per_day, keys = MODEL_LOAD[kind]
    rng = random.Random(seed)
    weights = [1 / (i + 1) ** 1.1 for i in range(keys)]
    asks = sorted((d * 86400 + rng.uniform(8 * 3600, 22 * 3600), rng.choices(range(keys), weights)[0])
                  for d in range(days) for _ in range(per_day))  # fmt: skip
    born: dict[int, float] = {}
    hits, ages = 0, []
    for at, key in asks:
        b = born.get(key)
        if b is not None and at - b < life:
            hits += 1
            ages.append(at - b)
        else:
            born[key] = at
    ages.sort()
    return {"asks": len(asks), "upstream": len(asks) - hits, "hit_rate": round(hits / len(asks), 3),
            "age_p50_h": round(ages[len(ages) // 2] / 3600, 2) if ages else None}  # fmt: skip


def ttl_compare() -> dict:
    from birds.harness import cachepolicy

    none, old, new = ttl_run(NONE_TTLS), ttl_run(OLD_TTLS), ttl_run({})
    out: dict = {"turns": len(new["turns"]), "cold_starts": new["cold_starts"]}
    for label, run in (("none", none), ("old", old), ("new", new)):
        out[label] = {"upstream": run["upstream"], "upstream_per_kind": run["upstream_per_kind"],
                      "hit_rate": run["hits"].get("hit_rate"), "served_age_h": run["served_age_h"]}  # fmt: skip
    for label, run in (("old", old), ("new", new)):
        pairs = list(zip(none["turns"], run["turns"], strict=True))
        out[label]["same_text_as_none"] = sum(a["text"] == b["text"] for a, b in pairs)
        out[label]["same_widget_as_none"] = sum(a["widget"] == b["widget"] for a, b in pairs)
    model = {}
    for kind in MODEL_LOAD:
        o = cachepolicy.parse_duration(OLD_TTLS[kind]) or 0.0
        n = cachepolicy.ttl(kind) or 0.0
        model[kind] = {"old_s": o, "new_s": n, "old": ttl_model(kind, o), "new": ttl_model(kind, n)}
    out["model"] = model
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--offline", action="store_true")
    ap.add_argument("--ttl", action="store_true", help="the lives before / after over 14 simulated days")
    ap.add_argument("--live", type=int, default=0)
    ap.add_argument("--latency", type=float, default=0.0, help="simulated store latency per call, seconds")
    ap.add_argument("--json")
    a = ap.parse_args()
    result: dict = {}
    if a.ttl:
        result["ttl"] = ttl_compare()
        print(json.dumps(result["ttl"], indent=1, ensure_ascii=False))
    if a.offline or not (a.live or a.ttl):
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
