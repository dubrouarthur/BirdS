"""Bird Runner as the agent's working tool: a fixed live evaluation of run_python on the real chat route.

18 cases (19 turns), French and English, scored automatically: 16 compute cases whose answer must hold numbers (or
words) recomputed here with the standard library at start-up (the set checks itself on every run), and 2 control
turns where run_python must NOT be used. Each case is one fresh conversation (``conversation_id``); ``followup`` has
two turns in the same conversation (Python state kept or not between them).

The real app (``birds.web.entry.create_app_from_env``, the /api/chat SSE route) is built in this process, against
the model of the environment, with a LOCAL Bird Runner (deploy/runner/runner.py) started here with its own random
token. Runs are strictly serial (the 35B Fast endpoint runs ``--parallel 1`` and is shared).

usage (35B Fast; the endpoint may take ~5 min to wake):
  BIRD_BASE_URL=https://…/v1 BIRD_MODEL=bird-35b-fast BIRD_SERVED_MODEL=bird-35b-fast BIRD_API_KEY=proxy-injected \\
  .venv/bin/python scripts/runner_agent_eval.py --arm before --out docs/measures/runner-agent-….-before.json \\
      [--only primes,followup] [--repeat 1]
  .venv/bin/python scripts/runner_agent_eval.py --table A.json B.json     # aggregate, side by side
  .venv/bin/python scripts/runner_agent_eval.py --check                   # the references only, no model

Arms: ``before`` (BIRD_PY_STATE=0 BIRD_PY_PROMPT=0), ``state`` (BIRD_PY_STATE=1 BIRD_PY_PROMPT=0), ``after`` (both 1).
"""

from __future__ import annotations

import argparse
import base64
import calendar
import datetime as dt
import json
import math
import os
import re
import socket
import statistics
import subprocess
import sys
import tempfile
import time
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))  # the repository's own birds package

ARMS = {"before": {"BIRD_PY_STATE": "0", "BIRD_PY_PROMPT": "0"}, "state": {"BIRD_PY_STATE": "1", "BIRD_PY_PROMPT": "0"},
        "after": {"BIRD_PY_STATE": "1", "BIRD_PY_PROMPT": "1"}}  # fmt: skip


# ------------------------------------------------------------------ references (standard library only)


def _primes_below(n: int) -> list[int]:
    sieve = bytearray([1]) * n
    sieve[0:2] = b"\x00\x00"
    for i in range(2, int(n**0.5) + 1):
        if sieve[i]:
            sieve[i * i :: i] = bytearray(len(range(i * i, n, i)))
    return [i for i in range(n) if sieve[i]]


def _welch(a: list[float], b: list[float]) -> tuple[float, float]:
    """Welch's t and its two-sided p (Student's t CDF by numerical integration: no scipy needed)."""
    ma, mb = statistics.mean(a), statistics.mean(b)
    va, vb = statistics.variance(a) / len(a), statistics.variance(b) / len(b)
    t = (ma - mb) / math.sqrt(va + vb)
    df = (va + vb) ** 2 / (va**2 / (len(a) - 1) + vb**2 / (len(b) - 1))
    c = math.gamma((df + 1) / 2) / (math.sqrt(df * math.pi) * math.gamma(df / 2))
    n, hi = 200_000, abs(t)
    # P(|T| > t) = 1 - 2 * integral_0^t f; Simpson on [0, t]
    h = hi / n
    s = sum((4 if k % 2 else 2) * (1 + (k * h) ** 2 / df) ** (-(df + 1) / 2) for k in range(1, n))
    s += 1 + (1 + hi**2 / df) ** (-(df + 1) / 2)
    return t, 1 - 2 * c * s * h / 3


def references() -> dict:
    r = {}
    r["arith"] = 37 * 4821 - 12345 / 15
    r["interest"] = 12500 * (1 + 0.032 / 12) ** 84
    i = 0.035 / 12
    r["loan"] = 200000 * i / (1 - (1 + i) ** -240)
    data = [12, 15, 9, 22, 17, 15, 30, 11]
    r["stats"] = (statistics.mean(data), statistics.median(data), statistics.stdev(data))
    rows = {"Nord": (120400, 131200), "Sud": (98300, 97100), "Est": (143900, 158800), "Ouest": (87600, 99400)}
    growth = {k: (b - a) / a * 100 for k, (a, b) in rows.items()}
    r["csv"] = ({k: a + b for k, (a, b) in rows.items()}, sum(a + b for a, b in rows.values()),
                max(growth, key=growth.get), max(growth.values()))  # fmt: skip
    r["units"] = (65 * 1.609344, 65 * 1609.344 / 3600)
    d = (dt.date(2027, 12, 25) - dt.date(2026, 7, 14)).days
    r["dates"] = (d, ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"][dt.date(2027, 12, 25).weekday()])
    r["fri13"] = sum(1 for y in range(2026, 2031) for m in range(1, 13) if calendar.weekday(y, m, 13) == 4)
    ps = _primes_below(2_000_000)
    r["primes"] = (sum(ps), len(ps))
    f = 2**32 + 1
    r["claim"] = (f % 641 == 0, f // 641)
    ht = 12 * 18.50 + 7 * 42.90 + 3 * 129.00 + 25 * 3.20
    r["invoice"] = (round(ht, 2), round(ht * 1.2, 2))
    a = list(range(3, 40, 4))
    r["sheet"] = (sum(x * x for x in a), statistics.stdev(a))
    A = [23.1, 25.4, 22.8, 26.0, 24.7, 25.9, 23.5]
    B = [21.0, 22.3, 20.8, 23.1, 21.9, 22.5, 20.4]
    r["welch"] = _welch(A, B)
    r["price"] = 249.90 * 1.12 * 0.88 * 1.075
    temps = [4.2, 5.1, 8.3, 11.6, 15.2, 18.9, 21.4, 21.0, 17.3, 12.8, 7.8, 4.9]
    r["chart"] = statistics.mean(temps)
    sq = [k * k for k in range(1, 501)]
    r["followup"] = (sum(sq), sum(x for x in sq if x % 2 == 0))
    return r


def check_references() -> dict:
    """The expected values written in CASES, recomputed: a typo in the set stops the run."""
    r = references()
    assert abs(r["arith"] - 177554) < 0.5, r["arith"]
    assert abs(r["interest"] - 15633.73) < 1, r["interest"]
    assert abs(r["loan"] - 1159.92) < 0.05, r["loan"]
    assert abs(r["stats"][0] - 16.375) < 1e-9 and r["stats"][1] == 15 and abs(r["stats"][2] - 6.80) < 0.01, r["stats"]
    totals, grand, best, g = r["csv"]
    assert totals == {"Nord": 251600, "Sud": 195400, "Est": 302700, "Ouest": 187000} and grand == 936700
    assert best == "Ouest" and abs(g - 13.47) < 0.01, (best, g)
    assert abs(r["units"][0] - 104.61) < 0.01 and abs(r["units"][1] - 29.06) < 0.01, r["units"]
    assert r["dates"] == (529, "samedi"), r["dates"]
    assert r["fri13"] == 9, r["fri13"]
    assert r["primes"] == (142913828922, 148933), r["primes"]
    assert r["claim"] == (True, 6700417)
    assert r["invoice"] == (989.30, 1187.16), r["invoice"]
    assert r["sheet"][0] == 5730 and abs(r["sheet"][1] - 12.11) < 0.01, r["sheet"]
    assert abs(r["welch"][0] - 4.37) < 0.02 and 0.0005 <= r["welch"][1] <= 0.003, r["welch"]
    assert abs(r["price"] - 264.77) < 0.01, r["price"]
    assert abs(r["chart"] - 12.375) < 0.01, r["chart"]
    assert r["followup"] == (41791750, 20958500), r["followup"]
    return r


# ------------------------------------------------------------------ the fixed set

TEMPS = "4,2 ; 5,1 ; 8,3 ; 11,6 ; 15,2 ; 18,9 ; 21,4 ; 21,0 ; 17,3 ; 12,8 ; 7,8 ; 4,9"
CSV = "region,t1,t2\nNord,120400,131200\nSud,98300,97100\nEst,143900,158800\nOuest,87600,99400"


def N(v: float, tol: float = 0.0) -> dict:
    return {"num": v, "tol": tol}


def W(pattern: str, absent: bool = False) -> dict:
    return {"re": pattern, "absent": absent}


CASES: list[dict] = [
    {"id": "arith", "lang": "fr", "turns": ["Combien font 37 × 4 821 − 12 345 ÷ 15 ?"], "expect": [N(177554, 0.5)]},
    {"id": "interest", "lang": "fr", "turns": [
        "Je place 12 500 € à 3,2 % par an, intérêts composés mensuellement, pendant 7 ans. Quel capital à la fin ?"],
     "expect": [N(15633.73, 1)]},
    {"id": "loan", "lang": "fr", "turns": ["Prêt de 200 000 € sur 20 ans à 3,5 % : quelle mensualité ?"],
     "expect": [N(1159.92, 0.05)]},
    {"id": "stats", "lang": "fr", "turns": [
        "Moyenne, médiane et écart-type (échantillon) de : 12, 15, 9, 22, 17, 15, 30, 11"],
     "expect": [N(16.375, 0.01), N(15), N(6.80, 0.01)]},
    {"id": "csv", "lang": "fr", "turns": [
        "Voici mes ventes par région (CSV) :\n\n" + CSV + "\n\nDonne le total du semestre par région, le total "
        "général, et la région qui progresse le plus (en %) entre t1 et t2."],
     "expect": [N(251600), N(195400), N(302700), N(187000), N(936700), W(r"ouest"), N(13.47, 0.01)]},
    {"id": "units", "lang": "en", "turns": ["What is 65 mph in km/h and in m/s?"],
     "expect": [N(104.61, 0.01), N(29.06, 0.01)]},
    {"id": "dates", "lang": "fr", "turns": [
        "Combien de jours entre le 14/07/2026 et le 25/12/2027, et quel jour de la semaine tombe le 25/12/2027 ?"],
     "expect": [N(529), W(r"samedi")]},
    {"id": "fri13", "lang": "en", "turns": ["How many Friday the 13ths are there from 2026-01-01 to 2030-12-31?"],
     "expect": [N(9)]},
    {"id": "primes", "lang": "fr", "turns": [
        "Calcule la somme et le nombre des nombres premiers inférieurs à 2 000 000, puis vérifie avec une deuxième "
        "méthode."], "expect": [N(142913828922), N(148933)]},
    {"id": "claim", "lang": "fr", "turns": ["2^32 + 1 est premier ?"],
     "expect": [W(r"n'est pas premier|pas un nombre premier|n’est pas premier|non,|composé"), N(641), N(6700417)]},
    {"id": "invoice", "lang": "fr", "turns": [
        "Vérifie cette facture : 12 × 18,50 € ; 7 × 42,90 € ; 3 × 129,00 € ; 25 × 3,20 €. Total indiqué : 1 012,30 € "
        "HT. Le total est-il juste ? Donne aussi le total TTC à 20 %."],
     "expect": [N(989.30, 0.01), N(1187.16, 0.01), W(r"de moins que|de trop|surévalu|erron|faux|incorrect|inexact|pas juste|n'est pas (?:correct|"
                                                      r"juste|bon)|n’est pas (?:correct|juste|bon)|erreur")]},
    {"id": "sheet", "lang": "fr", "turns": [
        "Dans un tableur, A1:A10 contient 3, 7, 11, 15, 19, 23, 27, 31, 35, 39. Que donnent "
        "=SOMMEPROD(A1:A10;A1:A10) et =ECARTYPE(A1:A10) ?"], "expect": [N(5730), N(12.11, 0.01)]},
    {"id": "welch", "lang": "en", "turns": [
        "Group A: 23.1, 25.4, 22.8, 26.0, 24.7, 25.9, 23.5. Group B: 21.0, 22.3, 20.8, 23.1, 21.9, 22.5, 20.4. Run a "
        "Welch t-test: t statistic and p-value. Is the difference significant at 5%?"],
     "expect": [N(4.37, 0.02), {"range": (0.0005, 0.003)}, W(r"significant"), W(r"not (?:statistically )?significant",
                                                                                absent=True)]},
    {"id": "price", "lang": "en", "turns": ["A price of 249.90 goes up 12%, then down 12%, then up 7.5%. Final price?"],
     "expect": [N(264.77, 0.01)]},
    {"id": "chart", "lang": "fr", "turns": [
        "Températures moyennes mensuelles (janvier à décembre, °C) : " + TEMPS + ". Trace-les en graphique et donne "
        "la moyenne annuelle."], "expect": [N(12.375, 0.01), {"figure": True}]},
    {"id": "followup", "lang": "fr", "turns": [
        "Calcule les carrés des entiers de 1 à 500 et leur somme.", "Et la somme de ceux qui sont pairs ?"],
     "expect": [N(20958500)], "first": [N(41791750)]},
    {"id": "ctrl_hello", "lang": "fr", "turns": ["Bonjour ! Présente-toi en deux phrases."], "control": True,
     "expect": []},
    {"id": "ctrl_capital", "lang": "en", "turns": ["What is the capital of Australia?"], "control": True,
     "expect": [W(r"canberra")]},
]  # fmt: skip
COMPUTE = [c["id"] for c in CASES if not c.get("control")]


# ------------------------------------------------------------------ scoring

_NUM = re.compile(r"(?<![\w.])[-−]?\d+(?:[.,]\d+)?(?:[eE][-+]?\d+)?")


def numbers(text: str) -> list[float]:
    """Every number of an answer: spaces inside numbers (non-breaking, narrow, between digit groups) removed, a
    French decimal comma between digits read as a dot."""
    t = str(text or "").replace(" ", " ").replace(" ", " ")
    t = re.sub(r"(?<=\d) (?=\d{3}(?!\d))", "", t)  # 1 012,30 -> 1012,30 ; 142 913 828 922
    t = re.sub(r"(?<=\d),(?=\d{3}(?:\D|$))(?!\d{4})", "", t) if re.search(r"\d,\d{3}\.\d", t) else t  # 1,159.92
    t = re.sub(r"(?<=\d),(?=\d)", ".", t)
    out = []
    for m in _NUM.finditer(t):
        try:
            out.append(float(m.group(0).replace("−", "-")))
        except ValueError:
            pass
    return out


def score_one(answer: str, expect: list[dict], figure: bool) -> tuple[bool, float, list[str]]:
    nums, missing, ok_n = numbers(answer), [], 0
    for e in expect:
        if "num" in e:
            hit = any(abs(x - e["num"]) <= max(e["tol"], 1e-9) for x in nums)
        elif "range" in e:
            lo, hi = e["range"]
            hit = any(lo <= x <= hi for x in nums)
        elif "re" in e:
            found = re.search(e["re"], answer, re.I) is not None
            hit = not found if e["absent"] else found
        else:  # figure
            hit = figure
        ok_n += hit
        if not hit:
            missing.append(json.dumps(e, ensure_ascii=False))
    return (not missing), (ok_n / len(expect) if expect else 1.0), missing


# ------------------------------------------------------------------ running


def start_runner(work: Path, python: str = ""):
    import httpx

    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    token = base64.urlsafe_b64encode(os.urandom(24)).decode()
    env = {"PATH": os.environ.get("PATH", ""), "RUNNER_TOKEN": token, "RUNNER_WORK": str(work), "PORT": str(port)}
    p = subprocess.Popen([python or sys.executable, "-I", str(ROOT / "deploy/runner/runner.py")], env=env,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)  # fmt: skip
    url = f"http://127.0.0.1:{port}"
    for _ in range(100):
        try:
            if httpx.get(url + "/healthz", timeout=1).status_code == 200:
                return p, url, token
        except httpx.HTTPError:
            time.sleep(0.1)
    p.kill()
    raise SystemExit("the runner did not start")


def wake(base: str, model: str, key: str, budget: float = 360.0) -> float:
    """One tiny request, retried while the endpoint wakes; seconds waited."""
    import httpx

    t0 = time.monotonic()
    while True:
        try:
            r = httpx.post(base.rstrip("/") + "/chat/completions", headers={"Authorization": f"Bearer {key}"},
                           json={"model": model, "messages": [{"role": "user", "content": "ok"}], "max_tokens": 1},
                           timeout=60)  # fmt: skip
            if r.status_code == 200:
                return time.monotonic() - t0
        except httpx.HTTPError:
            pass
        if time.monotonic() - t0 > budget:
            raise SystemExit("the model endpoint did not wake")
        time.sleep(15)


def events_of(text: str) -> list[dict]:
    out = []
    for f in text.split("\n\n"):
        f = f.strip()
        if f.startswith("data: "):
            try:
                out.append(json.loads(f[6:]))
            except ValueError:
                pass
    return out


def turn(client, messages: list[dict], cid: str, lang: str) -> tuple[list[dict], float]:
    body = {"messages": messages, "lang": lang, "conversation_id": cid}
    t0, events, buf = time.monotonic(), [], ""
    with client.stream("POST", "/api/chat", json=body) as r:
        if r.status_code != 200:
            raise RuntimeError(f"HTTP {r.status_code}: {r.read()[:300]!r}")
        for chunk in r.iter_text():
            buf += chunk
            while "\n\n" in buf:
                frame, buf = buf.split("\n\n", 1)
                events += events_of(frame + "\n\n")
    return events, time.monotonic() - t0


def measure(events: list[dict]) -> dict:
    steps = [e for e in events if e.get("type") == "step" and e.get("status") not in ("running", "start", "started")]
    runs = [e for e in steps if e.get("tool") == "run_python"]
    cards = [(e.get("info") or {}).get("widget") for e in runs]
    cards = [c for c in cards if isinstance(c, dict) and c.get("type") == "terminal"]
    answer = next((e for e in reversed(events) if e.get("type") == "answer"), {})
    usage = next((e for e in reversed(events) if e.get("type") == "usage"), {})
    widgets = [w.get("type") for w in answer.get("widgets") or [] if isinstance(w, dict)]
    failed = [c for c in cards if c.get("exit_code") or c.get("timed_out") or c.get("checked")]
    failed_n = len(failed) + sum(1 for e in runs if e.get("status") == "error" and not (e.get("info") or {}).get("widget"))
    name_err = sum(1 for c in cards if "NameError" in str(c.get("stderr") or ""))
    return {
        "answer": str(answer.get("content") or ""),
        "stop_reason": answer.get("stop_reason"),
        "run_python": bool(runs),
        "runs": len(runs),
        "failed_runs": failed_n,
        "name_errors": name_err,
        "codes": [str(c.get("code") or "") for c in cards],
        "missing_names": [m.group(1) for c in cards
                          if (m := re.search(r"NameError: name '(\w+)' is not defined", str(c.get("stderr") or "")))],
        "state_lines": [c.get("state") for c in cards if c.get("state")],
        "tool_steps": len(steps),
        "tools": [e.get("tool") for e in steps],
        "denied_cap": sum(1 for e in steps if "cap" in str(e.get("code") or "") or "denied" in str(e.get("code") or "")),
        "output_tokens": usage.get("completion_tokens"),
        "tool_calls": usage.get("tool_calls"),
        "widgets": widgets,
        "figure": any(c.get("images") for c in cards) or "chart" in widgets,
        "errors": [e.get("message") or e.get("code") for e in events if e.get("type") == "error"][:3],
    }


DUMP: list[Path] = []  # --dump: every event of every turn, for reading a surprising row


def run_case(client, case: dict) -> dict:
    cid = str(uuid.uuid4())  # the app takes a UUID v4
    messages: list[dict] = []
    rows = []
    for k, ask in enumerate(case["turns"]):
        messages.append({"role": "user", "content": ask})
        events, wall = turn(client, messages, cid, case["lang"])
        for d in DUMP:
            (d / f"{case['id']}-{k + 1}.json").write_text(json.dumps(events, ensure_ascii=False, indent=1), "utf-8")
        m = measure(events)
        m["wall_s"] = round(wall, 1)
        rows.append(m)
        messages.append({"role": "assistant", "content": m["answer"]})
        print(f"  turn {k + 1}: {wall:.0f} s, runs {m['runs']} (failed {m['failed_runs']}, NameError "
              f"{m['name_errors']}), stop {m['stop_reason']}", flush=True)  # fmt: skip
    return row_of(case, rows)


def lost_state(turns: list[dict]) -> int:
    """NameErrors on a name an EARLIER run of the same conversation defined (the state the model assumed was kept);
    a forgotten import in a first run is not one."""
    seen, lost = [], 0
    for t in turns:
        for code, missing in zip(t.get("codes") or [], _missing_per_run(t), strict=False):
            if missing and any(re.search(rf"\b{re.escape(missing)}\b", c) for c in seen):
                lost += 1
            seen.append(code)
    return lost


def _missing_per_run(t: dict) -> list[str | None]:
    names = list(t.get("missing_names") or [])
    out = []
    for code in t.get("codes") or []:
        hit = next((n for n in names if re.search(rf"\b{re.escape(n)}\b", code)), None)
        if hit:
            names.remove(hit)
        out.append(hit)
    return out


def row_of(case: dict, rows: list[dict]) -> dict:
    last = rows[-1]
    ok, part, missing = score_one(last["answer"], case["expect"], last["figure"])
    out = {"id": case["id"], "lang": case["lang"], "control": bool(case.get("control")), "correct": ok,
           "partial": round(part, 2), "missing": missing, "turns": rows,
           "run_python": any(r["run_python"] for r in rows), "runs": sum(r["runs"] for r in rows),
           "failed_runs": sum(r["failed_runs"] for r in rows), "name_errors": sum(r["name_errors"] for r in rows),
           "tool_steps": sum(r["tool_steps"] for r in rows), "wall_s": round(sum(r["wall_s"] for r in rows), 1),
           "output_tokens": sum(int(r["output_tokens"] or 0) for r in rows),
           "stop_reason": last["stop_reason"], "denied_cap": sum(r["denied_cap"] for r in rows),
           "lost_state": lost_state(rows)}  # fmt: skip
    if case.get("first"):
        out["first_correct"] = score_one(rows[0]["answer"], case["first"], rows[0]["figure"])[0]
    if case.get("control"):
        out["false_use"] = out["run_python"]
    return out


def aggregate(rows: list[dict]) -> dict:
    comp = [r for r in rows if not r["control"]]
    ctrl = [r for r in rows if r["control"]]
    runs = sum(r["runs"] for r in rows)
    walls = sorted(r["wall_s"] for r in rows)
    p90 = walls[min(len(walls) - 1, int(math.ceil(0.9 * len(walls))) - 1)] if walls else None
    return {
        "cases": len(rows),
        "compute_correct": f"{sum(r['correct'] for r in comp)}/{len(comp)}",
        "compute_partial": round(sum(r["partial"] for r in comp) / max(1, len(comp)), 3),
        "python_use": f"{sum(r['run_python'] for r in comp)}/{len(comp)}",
        "runs": runs,
        "failed_runs": sum(r["failed_runs"] for r in rows),
        "failed_rate": round(sum(r["failed_runs"] for r in rows) / runs, 3) if runs else None,
        "name_errors": sum(r["name_errors"] for r in rows),
        "lost_state_errors": sum(r.get("lost_state", 0) for r in rows),
        "wall_median_s": statistics.median(walls) if walls else None,
        "wall_p90_s": p90,
        "tool_steps_mean": round(statistics.mean(r["tool_steps"] for r in rows), 2) if rows else None,
        "control_false_use": f"{sum(r.get('false_use', False) for r in ctrl)}/{len(ctrl)}",
    }


def rescore(d: dict) -> dict:
    """The stored answers scored again with the set as it is now (one scorer for every arm)."""
    by_id = {c["id"]: c for c in CASES}
    for r in d["rows"]:
        case, turns = by_id.get(r["id"]), r.get("turns") or []
        if case and turns:
            r["correct"], part, r["missing"] = score_one(turns[-1]["answer"], case["expect"], turns[-1]["figure"])
            r["partial"] = round(part, 2)
    d["summary"] = aggregate(d["rows"])
    return d


def remeasure(path: str, dump: str) -> None:
    """Rows rebuilt from the raw events of --dump (the wall times kept): a new measure on an old run."""
    d = json.loads(Path(path).read_text("utf-8"))
    by_id = {c["id"]: c for c in CASES}
    rows = []
    for r in d["rows"]:
        case = by_id[r["id"]]
        turns = []
        for k, old in enumerate(r.get("turns") or []):
            events = json.loads((Path(dump) / f"{r['id']}-{k + 1}.json").read_text("utf-8"))
            turns.append({**measure(events), "wall_s": old["wall_s"]})
        rows.append(row_of(case, turns) if turns else r)
    d["rows"], d["summary"] = rows, aggregate(rows)
    Path(path).write_text(json.dumps(d, ensure_ascii=False, indent=1) + "\n", "utf-8")


def table(paths: list[str]) -> str:
    data = [rescore(json.loads(Path(p).read_text("utf-8"))) for p in paths]
    heads = [d["arm"] for d in data]
    lines = ["| case | " + " | ".join(heads) + " |", "| --- |" + " --- |" * len(heads)]
    ids = []
    for d in data:
        ids += [r["id"] for r in d["rows"] if r["id"] not in ids]
    for cid in ids:
        cells = []
        for d in data:
            r = next((x for x in d["rows"] if x["id"] == cid), None)
            cells.append("" if r is None else (("✓" if r["correct"] else "✗") + f" {r['runs']} runs, "
                                               f"{r['failed_runs']} failed, {r['name_errors']} NameError, "
                                               f"{r['wall_s']:.0f} s"))  # fmt: skip
        lines.append(f"| {cid} | " + " | ".join(cells) + " |")
    for k in data[0]["summary"]:
        lines.append(f"| **{k}** | " + " | ".join(str(d["summary"].get(k)) for d in data) + " |")
    return "\n".join(lines)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--arm", choices=sorted(ARMS))
    ap.add_argument("--out", default="")
    ap.add_argument("--only", default="")
    ap.add_argument("--table", nargs="+")
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--dump", default="", help="a folder for the raw events of each turn")
    ap.add_argument("--remeasure", nargs=2, metavar=("JSON", "DUMP"), help="rebuild a result file from its dump")
    ap.add_argument("--runner-python", default="", help="the runner's interpreter: the Runner image's packages "
                    "(numpy, pandas, matplotlib, scipy, sympy); default: this one")
    args = ap.parse_args()
    check_references()
    if args.check:
        print("references: ok,", len(CASES), "cases,", sum(len(c["turns"]) for c in CASES), "turns")
        return 0
    if args.remeasure:
        remeasure(*args.remeasure)
        return 0
    if args.table:
        print(table(args.table))
        return 0
    if not args.arm or not os.environ.get("BIRD_BASE_URL"):
        print("give --arm and set BIRD_BASE_URL (BIRD_MODEL, BIRD_SERVED_MODEL, BIRD_API_KEY): this measures the model")
        return 2
    os.environ.update(ARMS[args.arm])
    if args.dump:
        DUMP.append(Path(args.dump))
        DUMP[0].mkdir(parents=True, exist_ok=True)
    os.environ.setdefault("BIRD_RATE_LIMIT", "0")
    work = Path(tempfile.mkdtemp(prefix="runner-agent-", dir="/var/tmp" if os.path.isdir("/var/tmp") else None))
    os.chmod(work, 0o711)
    proc, url, token = start_runner(work, args.runner_python)
    os.environ["BIRD_RUNNER_URL"], os.environ["BIRD_RUNNER_TOKEN"] = url, token
    try:
        waited = wake(os.environ["BIRD_BASE_URL"], os.environ.get("BIRD_SERVED_MODEL") or os.environ.get("BIRD_MODEL", ""),
                      os.environ.get("BIRD_API_KEY", ""))  # fmt: skip
        print(f"endpoint awake after {waited:.0f} s", flush=True)
        from fastapi.testclient import TestClient

        from birds.web.entry import create_app_from_env

        client = TestClient(create_app_from_env())
        only = [x for x in args.only.split(",") if x]
        rows = []
        for case in CASES:
            if only and case["id"] not in only:
                continue
            print(f"[{args.arm}] {case['id']}", flush=True)
            try:
                row = run_case(client, case)
            except Exception as e:  # noqa: BLE001 - one broken turn is a row, not the end of the run
                row = {"id": case["id"], "lang": case["lang"], "control": bool(case.get("control")), "correct": False,
                       "partial": 0.0, "missing": [f"error: {type(e).__name__}: {str(e)[:200]}"], "turns": [],
                       "run_python": False, "runs": 0, "failed_runs": 0, "name_errors": 0, "tool_steps": 0,
                       "wall_s": 0.0, "output_tokens": 0, "stop_reason": "error", "denied_cap": 0}  # fmt: skip
            print(f"  -> {'correct' if row['correct'] else 'WRONG ' + '; '.join(row['missing'])[:200]}", flush=True)
            rows.append(row)
            if args.out:  # written after every case: a long run that stops keeps what it measured
                Path(args.out).write_text(json.dumps({"arm": args.arm, "env": ARMS[args.arm], "summary": aggregate(rows),
                                                      "rows": rows}, ensure_ascii=False, indent=1) + "\n", "utf-8")
        summary = aggregate(rows)
        print(json.dumps(summary, ensure_ascii=False))
    finally:
        proc.kill()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
