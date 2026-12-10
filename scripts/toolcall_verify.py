"""Tool-call verifier: the same asks on both routes of a model, with Bird's REAL product tools, and a gate.

Idea taken from MoonshotAI/K2-Vendor-Verifier (ideas only: that repository carries no licence file, so no code is
copied): a serving build (a new GGUF, a llama.cpp release, a route change) is accepted only when its tool calls are
as good as the last accepted one's, measured on a frozen set.

Routes (both through the production client, ``birds.harness.llm.CompletionsClient``; nothing is re-implemented):

    raw   Bird renders the prompt with the model's own template (``birds.render.prompt`` + ``models.tokenizer_for``)
          and parses the text with ``birds.parse.parse_output``: the production route of a text turn (``auto``).
    chat  ``/v1/chat/completions`` with the tools (``chatroute.body`` → ``chatroute.openai_messages``): the server's
          template and tool parser; its calls are read back as the agent reads them (``ChatDeltas`` → parse_output).
          The server's own ``tool_calls`` are also scored as returned (« native »).

Per route: trigger precision / recall / F1 and the right tool; schema accuracy BEFORE (Draft 2020-12, the guard's
schemas, no extra key) and AFTER the guard's repair (``guard.validate_args``); trap values kept as written (SIRET,
phone with a leading 0, IBAN, postcode, « 3.10 », decimal amounts, dates); malformed outputs; finish_reason mix;
seconds and tokens. Every result file records the served model name and the ``system_fingerprint``, and keeps the
raw HTTP responses (fixtures for a recorded-stream replay).

    # strictly serial, one request at a time (the endpoint is shared)
    .venv/bin/python scripts/toolcall_verify.py --base-url https://…/v1 --model bird-35b-fast --out run.json
    .venv/bin/python scripts/toolcall_verify.py … --stability --out run.json   # + 2nd pass on the 12-ask subset
    .venv/bin/python scripts/toolcall_verify.py --rescore run.json              # offline, from the stored outputs
    .venv/bin/python scripts/toolcall_verify.py --compare old.json new.json     # deltas; exit 1 when the gate fails

The key is read from ``BIRD_VERIFY_API_KEY`` (never printed, never stored).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
import time
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from jsonschema import Draft202012Validator  # noqa: E402

from birds.harness import guard, models  # noqa: E402
from birds.parse import dangling_call, parse_output  # noqa: E402
from birds.tools import PRODUCT_TOOLS  # noqa: E402

SET = ROOT / "evals" / "toolcall" / "set.jsonl"
ROUTES = ("raw", "chat")
# tools bound to a session the bench has not (personal recall, a knowledge base, the runner's console and file jobs):
# the production agent withdraws them on such a turn too (agent._allowed)
SESSION_BOUND = {"recall", "open_deliverable", "memory_lookup", "memory_forget", "search_knowledge", "file_job",
                 "run_command"}  # fmt: skip
OFFERED = [t for t in PRODUCT_TOOLS if t["function"]["name"] not in SESSION_BOUND]
OFFERED_NAMES = [t["function"]["name"] for t in OFFERED]

# the gate (docs/measures/toolcall-verify-35b-fast-2026-12-10.md)
GATE_F1_DROP = 0.05
GATE_SCHEMA_AFTER = 1.0


# ---------------------------------------------------------------- the set


def load_set(path: Path = SET) -> tuple[list[dict], str]:
    raw = path.read_bytes()
    cases = [json.loads(line) for line in raw.decode("utf-8").splitlines() if line.strip()]
    return cases, hashlib.sha256(raw).hexdigest()


# ---------------------------------------------------------------- scoring (pure: tested offline)


def schema_ok(name: str, args) -> tuple[bool, str]:
    """Draft 2020-12 on the arguments as the model wrote them, against the guard's schema, no extra key."""
    if name not in guard.SCHEMAS or name not in OFFERED_NAMES:
        return False, f"unknown tool {name!r}"
    if not isinstance(args, dict):
        return False, "arguments are not an object"
    errs = sorted(Draft202012Validator({**guard.SCHEMAS[name], "additionalProperties": False}).iter_errors(args),
                  key=lambda e: str(e.message))  # fmt: skip
    return (not errs), (errs[0].message[:160] if errs else "")


def repaired(name: str, args) -> tuple[bool, dict, str]:
    """The production guard: repair (coerce), then the schema check."""
    fixed, err = guard.validate_args(name, args, set(OFFERED_NAMES))
    return err is None, fixed, (err or "")[:160]


def _match(value, rule: dict) -> bool:
    if "eq" in rule:
        want = rule["eq"]
        if isinstance(want, (int, float)) and not isinstance(want, bool):
            try:
                return abs(float(str(value).replace(",", ".")) - float(want)) < 1e-9
            except ValueError:
                return False
        return value == want
    if "has" in rule:
        return isinstance(value, str) and rule["has"] in value.replace(" ", "")
    return False


def trap_kept(case: dict, args: dict) -> list[tuple[str, bool]]:
    """Each trap value of the case kept as written in the (repaired) arguments: ``"a|b"`` = any of these keys."""
    out = []
    for keys, rule in (case.get("expect") or {}).items():
        out.append((keys, any(_match(args.get(k), rule) for k in keys.split("|") if k in args)))
    return out


def native_calls(response: dict | None) -> list[dict] | None:
    """The server's own parsed calls (chat route), arguments JSON-decoded as an OpenAI client would."""
    if not isinstance(response, dict):
        return None
    ch = (response.get("choices") or [{}])[0] or {}
    msg = ch.get("message") or {}
    out = []
    for tc in msg.get("tool_calls") or []:
        fn = tc.get("function") or {}
        a = fn.get("arguments")
        try:
            a = json.loads(a) if isinstance(a, str) else a
        except ValueError:
            a = {"_raw": a}
        out.append({"name": fn.get("name"), "arguments": a})
    return out


def judge(case: dict, rec: dict) -> dict:
    """Everything scored for one (case, route) record: from its stored text, error and raw response only."""
    parsed = parse_output(rec.get("text") or "")
    calls = parsed["tool_calls"]
    content = parsed["content"]
    malformed = []
    if rec.get("error"):
        malformed.append("error: " + rec["error"][:120])
    elif rec.get("fallback"):
        malformed.append("route fell back to raw: " + rec["fallback"])
    else:
        if dangling_call(content) is not None:
            malformed.append("tool call opened and never finished")
        if any(not isinstance(c["arguments"], dict) or "_raw" in c["arguments"] for c in calls):
            malformed.append("arguments not a JSON object")
        if not calls and not content.strip():
            malformed.append("empty answer")
    out_calls = []
    for c in calls:
        ok_before, why_before = schema_ok(c["name"], c["arguments"])
        ok_after, fixed, why_after = repaired(c["name"], c["arguments"])
        out_calls.append({"name": c["name"], "arguments": c["arguments"], "before": ok_before, "why_before": why_before,
                          "after": ok_after, "why_after": why_after, "repaired": fixed,
                          "traps": trap_kept(case, fixed) if c["name"] in case["want"] else []})  # fmt: skip
    native = native_calls(rec.get("response")) if rec.get("route") == "chat" else None
    return {"calls": out_calls, "malformed": malformed,
            "native": [{"name": c["name"], "before": schema_ok(c["name"], c["arguments"])[0]} for c in native]
            if native is not None else None}  # fmt: skip


def _r(x: float | None) -> float | None:
    return None if x is None else round(x, 3)


def summarize(cases: list[dict], records: list[dict]) -> dict:
    """Per route: the numbers of the gate and of the measure."""
    by_id = {c["id"]: c for c in cases}
    out = {}
    for route in sorted({r["route"] for r in records}, key=lambda r: ROUTES.index(r) if r in ROUTES else 9):
        rs = [r for r in records if r["route"] == route]
        tp = fp = fn = tn = right = 0
        calls = before = after = traps = kept = malformed = 0
        nat_calls = nat_ok = 0
        finish: Counter = Counter()
        secs, tin, tout = [], 0, 0
        for r in rs:
            case, j = by_id[r["id"]], r["judged"]
            want, got = bool(case["want"]), bool(j["calls"])
            tp += want and got
            fn += want and not got
            fp += got and not want
            tn += not want and not got
            right += bool(want and got and j["calls"][0]["name"] in case["want"])
            for c in j["calls"]:
                calls += 1
                before += c["before"]
                after += c["after"]
                for _, ok in c["traps"]:
                    traps += 1
                    kept += ok
            malformed += bool(j["malformed"])
            for c in j.get("native") or []:
                nat_calls += 1
                nat_ok += c["before"]
            finish[str(r.get("finish_native"))] += 1
            if r.get("seconds") is not None:
                secs.append(r["seconds"])
            tin += r.get("prompt_tokens") or 0
            tout += r.get("completion_tokens") or 0
        p = tp / (tp + fp) if tp + fp else None
        rc = tp / (tp + fn) if tp + fn else None
        f1 = 2 * p * rc / (p + rc) if p and rc else (0.0 if p is not None or rc is not None else None)
        s = {"n": len(rs), "TP": tp, "FP": fp, "FN": fn, "TN": tn, "precision": _r(p), "recall": _r(rc), "f1": _r(f1),
             "right_tool": right, "right_tool_rate": _r(right / (tp + fn)) if tp + fn else None,
             "calls": calls, "schema_before": _r(before / calls) if calls else None,
             "schema_after": _r(after / calls) if calls else None,
             "traps": traps, "traps_kept": kept, "malformed": malformed, "finish": dict(sorted(finish.items())),
             "seconds_mean": _r(sum(secs) / len(secs)) if secs else None, "seconds_total": _r(sum(secs)),
             "prompt_tokens": tin, "completion_tokens": tout}  # fmt: skip
        if route == "chat":
            s["native_calls"] = nat_calls
            s["native_schema_before"] = _r(nat_ok / nat_calls) if nat_calls else None
        out[route] = s
    return out


def agreement(a: list[dict], b: list[dict]) -> dict:
    """Two passes on the same cases: share of (case, route) with the same tools, and with the same arguments."""
    key = lambda r: (r["id"], r["route"])  # noqa: E731
    bb = {key(r): r for r in b}
    same_tools = same_args = n = 0
    for r in a:
        o = bb.get(key(r))
        if o is None:
            continue
        n += 1
        ta = [c["name"] for c in r["judged"]["calls"]]
        tb = [c["name"] for c in o["judged"]["calls"]]
        same_tools += ta == tb
        same_args += ta == tb and [c["arguments"] for c in r["judged"]["calls"]] == [
            c["arguments"] for c in o["judged"]["calls"]
        ]
    return {"n": n, "same_tools": _r(same_tools / n) if n else None, "same_args": _r(same_args / n) if n else None}


# ---------------------------------------------------------------- the gate


def gate(old: dict, new: dict) -> tuple[list[str], list[str]]:
    """(lines to print, failures). ``old`` / ``new``: result files (``summary`` and ``meta``)."""
    lines, fails = [], []
    prod = (new.get("meta") or {}).get("production_route", "raw")
    so, sn = old.get("summary") or {}, new.get("summary") or {}
    keys = ("f1", "precision", "recall", "right_tool_rate", "schema_before", "schema_after", "malformed",
            "traps_kept", "seconds_mean")  # fmt: skip
    for route in [r for r in ROUTES if r in sn] + [r for r in sn if r not in ROUTES]:
        a, b = so.get(route) or {}, sn[route]
        cells = []
        for k in keys:
            x, y = a.get(k), b.get(k)
            d = f"{y - x:+.3f}" if isinstance(x, (int, float)) and isinstance(y, (int, float)) else "n/a"
            cells.append(f"{k} {x} -> {y} ({d})")
        lines.append(f"[{route}{' production' if route == prod else ''}] " + "; ".join(cells))
        if isinstance(a.get("f1"), (int, float)) and isinstance(b.get("f1"), (int, float)):
            if a["f1"] - b["f1"] > GATE_F1_DROP + 1e-9:
                fails.append(f"{route}: F1 dropped by {a['f1'] - b['f1']:.3f} (> {GATE_F1_DROP})")
        elif b.get("f1") is None:
            fails.append(f"{route}: no F1 in the new run")
        if b.get("malformed"):
            fails.append(f"{route}: {b['malformed']} malformed output(s)")
        if route == prod and b.get("calls") and (b.get("schema_after") or 0) < GATE_SCHEMA_AFTER:
            fails.append(
                f"{route} (production): schema accuracy after repair {b.get('schema_after')} < {GATE_SCHEMA_AFTER}"
            )
    if prod not in sn:
        fails.append(f"the production route {prod!r} is missing from the new run")
    mo, mn = old.get("meta") or {}, new.get("meta") or {}
    if mo.get("set_sha256") and mn.get("set_sha256") and mo["set_sha256"] != mn["set_sha256"]:
        fails.append("the two runs are not on the same frozen set (sha256 differ)")
    lines.append(
        f"build: {mo.get('system_fingerprint')} -> {mn.get('system_fingerprint')}; "
        f"served: {mo.get('served_model')} -> {mn.get('served_model')}"
    )
    return lines, fails


# ---------------------------------------------------------------- live run


def _client(base_url: str, served: str, key: str | None, timeout: float):
    from birds.harness.llm import CompletionsClient

    client = CompletionsClient(base_url, served, key, temperature=0.0, timeout=timeout, stream=False)
    client.model_spec = models.BIRD_35B_FAST if served == models.BIRD_35B_FAST.served else None
    seen: list = []

    def keep(response):  # the raw HTTP answer, kept as a fixture (the body is read once; the client reads it again)
        response.read()
        seen.append({"status": response.status_code, "url_path": response.url.path, "body": response.content})

    client.http.event_hooks = {"request": [], "response": [keep]}
    return client, seen


def run_one(client, seen: list, tok, case: dict, route: str, *, thinking: bool, max_tokens: int, extra: dict) -> dict:
    from birds.harness.llm import STOP, EndpointError
    from birds.render import prompt as render_prompt
    from birds.sources.identity import DEFAULT_SYSTEM

    msgs = [{"role": "system", "content": DEFAULT_SYSTEM[case["lang"]]}, {"role": "user", "content": case["ask"]}]
    prompt = render_prompt(tok, msgs, OFFERED, thinking)
    client.route, client.chat_ok = route, True
    client.chat_fallback = None
    seen.clear()
    rec = {"id": case["id"], "route": route}
    t = time.monotonic()
    try:
        out = client.generate(prompt, max_tokens, STOP, extra=extra or None)
        rec.update(text=out["text"], finish_bird=out.get("finish_reason"), prompt_tokens=out.get("prompt_tokens"),
                   completion_tokens=out.get("completion_tokens"), seconds=out.get("seconds"))  # fmt: skip
    except EndpointError as e:
        rec.update(text="", error=f"{e.kind}: {str(e)[:200]}", seconds=round(time.monotonic() - t, 3))
    if route == "chat" and getattr(client, "chat_fallback", None):
        rec["fallback"] = client.chat_fallback
    last = seen[-1] if seen else None
    if last is not None:
        try:
            body = json.loads(last["body"])
        except ValueError:
            body = {"_text": last["body"][:2000].decode("utf-8", "replace")}
        rec["http_status"], rec["response"] = last["status"], body
        if isinstance(body, dict):
            rec["system_fingerprint"] = body.get("system_fingerprint")
            rec["served_model"] = body.get("model")
            ch = (body.get("choices") or [{}])[0] or {}
            rec["finish_native"] = ch.get("finish_reason")
    rec["judged"] = judge(case, rec)
    return rec


def _commit() -> str | None:
    try:
        return subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, capture_output=True, text=True,
                              timeout=10).stdout.strip() or None  # fmt: skip
    except (OSError, subprocess.SubprocessError):
        return None


def live(args) -> dict:
    from birds.harness.template import TemplateTokenizer

    cases, sha = load_set(Path(args.set))
    if args.only:
        cases = [c for c in cases if c["id"] in set(args.only.split(","))]
    m = models.spec(args.spec)
    tok = models.tokenizer_for(TemplateTokenizer(), m, own=models.template_of(m))
    client, seen = _client(args.base_url, args.model, os.environ.get("BIRD_VERIFY_API_KEY") or None, args.timeout)
    extra = m.sampling_for(args.thinking) if args.sampling == "product" else {}
    routes = args.routes.split(",")

    def one_pass(subset: list[dict], label: str) -> list[dict]:
        recs = []
        for route in routes:  # route-major: each route's long tools prefix stays in the server's prompt cache
            for c in subset:
                r = run_one(client, seen, tok, c, route, thinking=args.thinking, max_tokens=args.max_tokens,
                            extra=extra)  # fmt: skip
                recs.append(r)
                j = r["judged"]
                print(
                    f"{label} {route:4} {c['id']:24} calls={[x['name'] for x in j['calls']]} "
                    f"before={[x['before'] for x in j['calls']]} after={[x['after'] for x in j['calls']]} "
                    f"fin={r.get('finish_native')} s={r.get('seconds')} bad={j['malformed']}",
                    flush=True,
                )
        return recs

    records = one_pass(cases, "p1")
    fps = sorted({str(r.get("system_fingerprint")) for r in records if r.get("system_fingerprint")})
    served = sorted({str(r.get("served_model")) for r in records if r.get("served_model")})
    result = {
        "meta": {"date": time.strftime("%Y-%m-%d"), "endpoint_id": hashlib.sha256(args.base_url.split("/")[2].encode()).hexdigest()[:12],
                 "model_requested": args.model, "served_model": served[0] if len(served) == 1 else served,
                 "system_fingerprint": fps[0] if len(fps) == 1 else fps, "spec": m.key,
                 "production_route": "raw" if m.route in ("raw", "auto") else m.route,
                 "set": str(Path(args.set).relative_to(ROOT)) if Path(args.set).is_relative_to(ROOT) else args.set,
                 "set_sha256": sha, "cases": len(cases), "routes": routes, "thinking": args.thinking,
                 "sampling": extra or {"temperature": 0.0}, "max_tokens": args.max_tokens,
                 "tools_offered": len(OFFERED), "bird_commit": _commit(), "serial": True},
        "summary": summarize(cases, records),
        "records": records,
    }  # fmt: skip
    if args.stability:
        sub = [c for c in cases if c.get("stability")]
        again = one_pass(sub, "p2")
        first = [r for r in records if r["id"] in {c["id"] for c in sub}]
        result["stability"] = {"cases": len(sub), "summary_pass1": summarize(sub, first),
                               "summary_pass2": summarize(sub, again), "agreement": agreement(first, again),
                               "records": again}  # fmt: skip
    return result


def rescore(path: Path) -> dict:
    """Score a stored run again (offline: same text, today's parser, guard and schemas)."""
    data = json.loads(path.read_text(encoding="utf-8"))
    cases, sha = load_set(ROOT / data["meta"]["set"]) if (ROOT / data["meta"]["set"]).exists() else (None, None)
    by_id = {c["id"]: c for c in cases or []}
    for r in data["records"]:
        r["judged"] = judge(by_id[r["id"]], r)
    data["summary"] = summarize([by_id[i] for i in dict.fromkeys(r["id"] for r in data["records"])], data["records"])
    if sha and sha != data["meta"].get("set_sha256"):
        print("warning: the set changed since this run (sha256 differ)", file=sys.stderr)
    return data


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--base-url")
    ap.add_argument("--model", default=models.BIRD_35B_FAST.served, help="served model name")
    ap.add_argument("--spec", default=models.BIRD_35B_FAST.key, help="Bird model entry (template, identity)")
    ap.add_argument("--set", default=str(SET))
    ap.add_argument("--only", help="comma-separated case ids")
    ap.add_argument("--routes", default="raw,chat")
    ap.add_argument("--thinking", action="store_true")
    ap.add_argument(
        "--sampling",
        choices=("greedy", "product"),
        default="greedy",
        help="greedy: temperature 0 (the gate's default); product: the model's main-answer sampling",
    )
    ap.add_argument("--max-tokens", type=int, default=1024)
    ap.add_argument("--timeout", type=float, default=300.0)
    ap.add_argument("--stability", action="store_true", help="2nd pass on the set's stability subset")
    ap.add_argument("--out")
    ap.add_argument("--rescore", metavar="RUN.json")
    ap.add_argument("--compare", nargs=2, metavar=("OLD.json", "NEW.json"))
    args = ap.parse_args(argv)

    if args.compare:
        old, new = (json.loads(Path(p).read_text(encoding="utf-8")) for p in args.compare)
        lines, fails = gate(old, new)
        print("\n".join(lines))
        print("GATE " + ("FAIL\n- " + "\n- ".join(fails) if fails else "PASS"))
        return 1 if fails else 0
    if args.rescore:
        data = rescore(Path(args.rescore))
        print(json.dumps(data["summary"], indent=1, ensure_ascii=False))
        if args.out:
            Path(args.out).write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        return 0
    if not args.base_url:
        ap.error("--base-url is required for a live run")
    data = live(args)
    print(json.dumps(data["summary"], indent=1, ensure_ascii=False))
    if "stability" in data:
        print(json.dumps({k: data["stability"][k] for k in ("summary_pass1", "summary_pass2", "agreement")},
                         indent=1, ensure_ascii=False))  # fmt: skip
    if args.out:
        Path(args.out).write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
