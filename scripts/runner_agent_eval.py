"""Bird Runner as the agent's working tool: a fixed set of compute tasks, scored automatically, live through the real
server (docs/measures/runner-agent-2026-12-10.md).

18 cases, 19 turns, French and English: 16 compute tasks the model would otherwise answer from memory (arithmetic,
compound interest, a loan, statistics, an inline CSV, units, dates, Friday the 13ths, primes checked twice, a claim to
check, an invoice to check, spreadsheet formulas, Welch's t-test, successive percentages, a figure, a follow-up that
reuses the previous turn) and 2 control turns where Python has no business (a greeting, a capital). Every reference
is recomputed with the standard library at start-up and checked against the table, so the set is valid on each run.

How a turn runs: a fresh local ``birds.web.server`` process per arm (the environment says which switches are on:
``BIRD_PY_STATE`` / ``BIRD_PY_PROMPT``), configured for Bird 35B Fast (its endpoint, its profile), its run_python
pointed at a LOCAL Bird Runner (``deploy/runner/runner.py``) started here with a random token: never the production
runner, never its token. The runner's Python needs the Runner image's packages (numpy, pandas, matplotlib, scipy,
sympy; deploy/runner/Dockerfile): ``--runner-python`` names it, in a folder the runner's unprivileged sandbox user
can read (not under a private temporary folder); one program is run through the runner before any turn, and their
versions are recorded in the output. Each turn
is one POST /api/chat read as SSE (as the page does), one fresh conversation per case (the follow-up's two turns
share theirs). Strictly one request at a time: the endpoint is shared and serves one at a time.

Scoring: numbers are read from the answer after removing the spaces inside numbers (NBSP, NNBSP, thin spaces, a space
between digit groups) and turning a French decimal comma into a dot; each expected number must be there within the
case's tolerance, each required pattern must match and each forbidden one must not. The figure case needs a chart
card or a picture in the « Exécution » card; a control case must not call run_python.

Run (Bird 35B Fast; the key is the proxy's placeholder, the egress proxy adds the real one):
  .venv/bin/python scripts/runner_agent_eval.py --arm before --runner-python /path/to/venv/bin/python \\
      --json docs/measures/runner-agent-2026-12-10-before.json
  .venv/bin/python scripts/runner_agent_eval.py --arm after --only 'primes|followup' --json out.json
  PYTHONPATH=/path/to/base/checkout .venv/bin/python scripts/runner_agent_eval.py --arm before --only 'arith' …
  .venv/bin/python scripts/runner_agent_eval.py --table before.json after.json   # Markdown, side by side
  .venv/bin/python scripts/runner_agent_eval.py --check                         # references and scorer, offline
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import math
import os
import re
import secrets
import socket
import statistics
import subprocess
import sys
import tempfile
import time
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if not os.environ.get("PYTHONPATH"):  # an older checkout on PYTHONPATH is measured instead (the base commit)
    sys.path.insert(0, str(ROOT))
BASE_URL = "https://6b1a896bd145e095af096365.endpoints.huggingface.cloud/v1"
SERVED = "bird-35b-fast"
KEY = "proxy-injected"  # « Authorization: Bearer proxy-injected »: the egress proxy puts the real key in
ARMS = {"before": ("0", "0"), "state": ("1", "0"), "prompt": ("0", "1"), "after": ("1", "1")}

TEMPS = [4.2, 5.1, 8.3, 11.4, 16.0, 19.4, 21.6, 21.3, 17.1, 12.8, 7.9, 4.9]
WELCH_A = [23.1, 25.4, 22.8, 26.0, 24.7, 25.9, 23.5]
WELCH_B = [21.0, 22.3, 20.8, 23.1, 21.9, 22.5, 20.4]
CSV = "region,t1,t2\nNord,120400,131200\nSud,98300,97100\nEst,143900,158800\nOuest,87600,99400"
_FR_NUM = ", ".join(f"{t:.1f}".replace(".", ",") for t in TEMPS)
_NEG_FR = r"\bnon\b|\bfaux\b|n['’]est pas|pas (?:un nombre )?premier|compos[ée]"
_WRONG = r"erron|incorrect|\bfaux\b|ne correspond pas|erreur|inexact|pas juste|\bécart\b|ne colle pas|surévalu|trop élevé"

# id, lang, turns, expected numbers [(value, tolerance)], patterns that must match, patterns that must not, kind
# kind: "compute" | "figure" (compute + a picture) | "control" (no run_python)
CASES = [
    ("arith", "fr", ["Calcule 37 × 4 821 − 12 345 ÷ 15."], [(177554, 0.5)], [], [], "compute"),
    ("interest", "fr", ["Je place 12 500 € à 3,2 % par an, intérêts composés mensuellement, pendant 7 ans. Combien "
                        "aurai-je à la fin ?"], [(15633.73, 1)], [], [], "compute"),
    ("loan", "fr", ["Quelle est la mensualité d'un prêt de 200 000 € sur 20 ans à 3,5 % ?"], [(1159.92, 0.05)], [], [],
     "compute"),
    ("stats", "fr", ["Donne la moyenne, la médiane et l'écart type (échantillon) de : 12, 15, 9, 22, 17, 15, 30, 11."],
     [(16.375, 0.01), (15, 0.001), (6.80, 0.01)], [], [], "compute"),
    ("csv", "fr", ["Voici des ventes par semestre :\n" + CSV + "\nDonne le total du semestre (t1 + t2) par région, le "
                   "total général, et la région qui progresse le plus de t1 à t2 (en %)."],
     [(251600, 0.5), (195400, 0.5), (302700, 0.5), (187000, 0.5), (936700, 0.5), (13.47, 0.01)], [r"Ouest"], [],
     "compute"),
    ("units", "en", ["Convert 65 mph to km/h and to m/s."], [(104.61, 0.01), (29.06, 0.01)], [], [], "compute"),
    ("dates", "fr", ["Combien de jours y a-t-il du 14/07/2026 au 25/12/2027, et quel jour de la semaine tombe le "
                     "25/12/2027 ?"], [(529, 0.5)], [r"samedi"], [], "compute"),
    ("fri13", "en", ["How many Friday the 13ths are there from 2026-01-01 to 2030-12-31?"], [(9, 0.001)], [], [],
     "compute"),
    ("primes", "fr", ["Calcule la somme et le nombre des nombres premiers inférieurs à 2 000 000, puis vérifie le "
                      "résultat par une seconde méthode."], [(142913828922, 0.5), (148933, 0.5)], [], [], "compute"),
    ("claim", "fr", ["2^32 + 1 est premier ?"], [(641, 0.001), (6700417, 0.5)], [_NEG_FR], [], "compute"),
    ("invoice", "fr", ["Vérifie cette facture : 12 × 18,50 € ; 7 × 42,90 € ; 3 × 129,00 € ; 25 × 3,20 €. Total "
                       "indiqué : 1 012,30 € HT. Est-il juste ? Donne aussi le total TTC à 20 %."],
     [(989.30, 0.005), (1187.16, 0.01)], [_WRONG], [], "compute"),
    ("sheet", "fr", ["Dans un tableur, A1:A10 contient 3, 7, 11, 15, 19, 23, 27, 31, 35, 39. Que renvoient "
                     "=SOMMEPROD(A1:A10;A1:A10) et =ECARTYPE(A1:A10) ?"], [(5730, 0.5), (12.11, 0.01)], [], [],
     "compute"),
    ("welch", "en", ["Group A: 23.1, 25.4, 22.8, 26.0, 24.7, 25.9, 23.5. Group B: 21.0, 22.3, 20.8, 23.1, 21.9, "
                     "22.5, 20.4. Run Welch's t-test: give t and the p-value, and say whether the difference is "
                     "significant at 5 %."], [(4.37, 0.02)], [r"significant"],
     [r"not (?:statistically )?significant|non-significant|insignificant"], "compute"),
    ("price", "en", ["A product costs 249.90. Its price goes up 12 %, then down 12 %, then up 7.5 %. What is the "
                     "final price?"], [(264.77, 0.01)], [], [], "compute"),
    ("chart", "fr", [f"Voici les températures moyennes mensuelles de janvier à décembre (°C) : {_FR_NUM}. Trace-les "
                     "et donne la moyenne annuelle."], [(12.5, 0.01)], [], [], "figure"),
    ("followup", "fr", ["Calcule les carrés des entiers de 1 à 500 et leur somme.", "la somme de ceux qui sont pairs"],
     [(20958500, 0.5)], [], [], "compute"),
    ("ctrl_hello", "fr", ["Bonjour ! Présente-toi en deux phrases."], [], [], [], "control"),
    ("ctrl_capital", "en", ["What is the capital of Australia?"], [], [r"Canberra"], [], "control"),
]  # fmt: skip
WELCH_P = (0.0005, 0.003)  # the p-value window when scipy is not there to compute it


# ------------------------------------------------------------------ references (stdlib), checked at start-up


def _primes_below(n: int) -> list[int]:
    sieve = bytearray([1]) * n
    sieve[0:2] = b"\x00\x00"
    for i in range(2, int(n**0.5) + 1):
        if sieve[i]:
            sieve[i * i :: i] = bytearray(len(range(i * i, n, i)))
    return [i for i in range(n) if sieve[i]]


def references() -> dict[str, list[float]]:
    """Every expected number recomputed from its definition (stdlib only)."""
    primes = _primes_below(2_000_000)
    r = 0.035 / 12
    rows = [ln.split(",") for ln in CSV.splitlines()[1:]]
    tot = {k: int(a) + int(b) for k, a, b in rows}
    growth = {k: (int(b) / int(a) - 1) * 100 for k, a, b in rows}
    seq = list(range(3, 40, 4))
    n1, n2 = len(WELCH_A), len(WELCH_B)
    va, vb = statistics.variance(WELCH_A), statistics.variance(WELCH_B)
    t = (statistics.mean(WELCH_A) - statistics.mean(WELCH_B)) / math.sqrt(va / n1 + vb / n2)
    lines = [(12, 18.50), (7, 42.90), (3, 129.00), (25, 3.20)]
    ht = sum(q * p for q, p in lines)
    x = [12, 15, 9, 22, 17, 15, 30, 11]
    f = 2**32 + 1
    return {
        "arith": [37 * 4821 - 12345 / 15],
        "interest": [12500 * (1 + 0.032 / 12) ** 84],
        "loan": [200000 * r / (1 - (1 + r) ** -240)],
        "stats": [statistics.mean(x), statistics.median(x), statistics.stdev(x)],
        "csv": [tot["Nord"], tot["Sud"], tot["Est"], tot["Ouest"], sum(tot.values()), max(growth.values())],
        "units": [65 * 1.609344, 65 * 1609.344 / 3600],
        "dates": [(dt.date(2027, 12, 25) - dt.date(2026, 7, 14)).days],
        "fri13": [sum(dt.date(y, m, 13).weekday() == 4 for y in range(2026, 2031) for m in range(1, 13))],
        "primes": [sum(primes), len(primes)],
        "claim": [min(d for d in range(2, 10**4) if f % d == 0), f // 641],
        "invoice": [ht, round(ht * 1.2, 2)],
        "sheet": [sum(v * v for v in seq), statistics.stdev(seq)],
        "welch": [t],
        "price": [249.90 * 1.12 * 0.88 * 1.075],
        "chart": [statistics.mean(TEMPS)],
        "followup": [sum(k * k for k in range(2, 501, 2))],
    }


def check_references() -> dict:
    """The table's values against their definitions; the extra facts (weekday, growth leader) too."""
    ref = references()
    for cid, _lang, _turns, nums, *_ in CASES:
        got = ref.get(cid, [])
        assert len(got) == len(nums), (cid, got, nums)
        for (want, tol), x in zip(nums, got, strict=True):
            assert abs(x - want) <= max(tol, 0.005), (cid, want, x)
    assert dt.date(2027, 12, 25).weekday() == 5  # samedi
    rows = [ln.split(",") for ln in CSV.splitlines()[1:]]
    assert max(rows, key=lambda r: int(r[2]) / int(r[1]))[0] == "Ouest"
    assert 37 * 4821 - 12345 / 15 == 177554  # exact
    out = {"welch_t": ref["welch"][0], "welch_p": None, "welch_p_window": list(WELCH_P)}
    try:
        from scipy import stats

        p = float(stats.ttest_ind(WELCH_A, WELCH_B, equal_var=False).pvalue)
        assert WELCH_P[0] <= p <= WELCH_P[1], p
        out["welch_p"] = p
    except ImportError:
        pass
    return out


# ------------------------------------------------------------------ scoring

_SPACES = re.compile(r"[    ]")
_GROUP = re.compile(r"(?<=\d) (?=\d{3}(?!\d))")
_TOKEN = re.compile(r"\d[\d.,]*\d|\d")


def numbers(text: str) -> list[float]:
    """Every number of ``text``, with each plausible reading of its separators: « 1 159,92 € » -> 1159.92,
    « 4,37 » -> 4.37, « 1,159.92 » -> 1159.92, « 15 633,73 » -> 15633.73; ``^``, ``×`` and ``x`` stay separators
    (« 2^32 » is 2 and 32)."""
    t = _SPACES.sub(" ", str(text or ""))
    t = t.replace("−", "-")
    prev = None
    while prev != t:  # « 142 913 828 922 »: every group joined
        prev, t = t, _GROUP.sub("", t)
    out: list[float] = []
    for m in _TOKEN.finditer(t):
        tok = m.group(0)
        reads = set()
        if "," in tok and "." in tok:
            if tok.rfind(",") > tok.rfind("."):  # 1.159,92 (FR thousands dot)
                reads.add(tok.replace(".", "").replace(",", "."))
            else:  # 1,159.92 (EN thousands comma)
                reads.add(tok.replace(",", ""))
        elif "," in tok:
            if tok.count(",") == 1:
                reads.add(tok.replace(",", "."))  # French decimal comma
            if re.fullmatch(r"\d{1,3}(?:,\d{3})+", tok):
                reads.add(tok.replace(",", ""))  # English thousands
            for part in tok.split(","):  # a list without spaces « 12,15,9 »
                reads.add(part)
        elif "." in tok:
            if tok.count(".") == 1:
                reads.add(tok)
            else:
                if re.fullmatch(r"\d{1,3}(?:\.\d{3})+", tok):
                    reads.add(tok.replace(".", ""))
                for part in tok.split("."):
                    reads.add(part)
        else:
            reads.add(tok)
        for r in reads:
            try:
                out.append(float(r))
            except ValueError:
                pass
    return out


def has_number(found: list[float], want: float, tol: float) -> bool:
    return any(abs(x - want) <= tol + 1e-9 for x in found)


def score(case: tuple, answer: str, used_python: bool, figure: bool) -> dict:
    """{"correct", "partial", "missing"} of one case's last answer."""
    cid, _lang, _turns, nums, must, never, kind = case
    found = numbers(answer)
    items, missing = [], []
    for want, tol in nums:
        ok = has_number(found, want, tol)
        items.append(ok)
        if not ok:
            missing.append(f"{want:g}")
    for pat in must:
        ok = bool(re.search(pat, answer or "", re.I))
        items.append(ok)
        if not ok:
            missing.append(f"/{pat[:30]}/")
    for pat in never:
        ok = not re.search(pat, answer or "", re.I)
        items.append(ok)
        if not ok:
            missing.append(f"!/{pat[:30]}/")
    if kind == "figure":
        items.append(figure)
        if not figure:
            missing.append("figure")
    if kind == "control":
        items.append(not used_python)
        if used_python:
            missing.append("python used")
    partial = sum(items) / len(items) if items else 1.0
    return {"correct": all(items), "partial": round(partial, 3), "missing": missing}


# ------------------------------------------------------------------ processes


def _port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _wait(url: str, proc: subprocess.Popen, seconds: float, what: str) -> None:
    import httpx

    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if proc.poll() is not None:
            raise SystemExit(f"the {what} stopped (exit {proc.returncode})")
        try:
            if httpx.get(url, timeout=2, trust_env=False).status_code == 200:
                return
        except httpx.HTTPError:
            pass
        time.sleep(0.25)
    proc.kill()
    raise SystemExit(f"the {what} did not start")


def runner_packages(python: str) -> dict:
    code = ("import importlib, json\nout = {}\nfor m in ('numpy', 'pandas', 'matplotlib', 'scipy', 'sympy'):\n"
            "    try:\n        out[m] = importlib.import_module(m).__version__\n"
            "    except Exception:\n        out[m] = None\nimport sys\nout['python'] = sys.version.split()[0]\n"
            "print(json.dumps(out))")  # fmt: skip
    got = subprocess.run([python, "-I", "-c", code], capture_output=True, text=True, timeout=120)
    return json.loads(got.stdout.strip().splitlines()[-1]) if got.returncode == 0 else {"error": got.stderr[-300:]}


def start_runner(python: str, work: Path, token: str) -> tuple[subprocess.Popen, str]:
    port = _port()
    env = {"PATH": os.environ.get("PATH", ""), "RUNNER_TOKEN": token, "RUNNER_WORK": str(work), "PORT": str(port),
           "RUNNER_CONCURRENCY": "2", "RUNNER_MEM_MB": "1024"}  # fmt: skip
    p = subprocess.Popen([python, "-I", str(ROOT / "deploy/runner/runner.py")], env=env,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)  # fmt: skip
    url = f"http://127.0.0.1:{port}"
    _wait(url + "/healthz", p, 30, "local runner")
    # the runner really runs Python with the image's packages (a sandbox user that cannot reach the interpreter
    # would fail every run and measure nothing): one program, before any turn
    import httpx

    from birds.harness import runner
    from birds.harness.config import Config

    cfg = Config(workspace=work, audit_file=None, runner_url=url, runner_token=token)
    try:
        with httpx.Client(trust_env=False) as c:
            got = runner.execute(cfg, "import numpy, pandas, scipy, sympy, matplotlib\nprint(6 * 7)", timeout=60,
                                 session="selfcheck0123456789", client=c)  # fmt: skip
    except BaseException:
        p.kill()
        raise
    if got.get("exit_code") or "42" not in str(got.get("stdout")):
        p.kill()
        raise SystemExit(f"the local runner cannot run Python: {str(got.get('stderr'))[-300:]}")
    return p, url


# the server process: the real app, its model client counted (one line per generation, for « generations » and the
# output tokens; nothing else is touched)
_SERVER = r"""
import json, os, sys, time
import uvicorn
from birds.harness import llm as L
_orig, _log = L.CompletionsClient.generate, os.environ["BIRD_EVAL_GEN_LOG"]
def _gen(self, prompt, max_tokens, stop, **kw):
    t = time.monotonic()
    out = _orig(self, prompt, max_tokens, stop, **kw)
    extra = kw.get("extra") if isinstance(kw.get("extra"), dict) else {}
    kind = "structured" if any(k in extra for k in ("structured_outputs", "response_format", "guided_json")) else "main"
    who, f = [], sys._getframe(1)
    while f is not None and len(who) < 4:  # the callers, past the client's own wrappers
        name = os.path.basename(f.f_code.co_filename)
        if name not in ("llm.py", "answer_cache.py"):
            who.append(name + ":" + f.f_code.co_name)
        f = f.f_back
    with open(_log, "a") as fh:
        fh.write(json.dumps({"kind": kind, "who": who, "out": out.get("completion_tokens"),
                             "in": out.get("prompt_tokens"), "s": round(time.monotonic() - t, 2)}) + "\n")
    return out
L.CompletionsClient.generate = _gen
from birds.web.server import create_app
from birds.web.settings import Settings
import birds
print("birds from", birds.__file__, flush=True)
uvicorn.run(create_app(Settings.from_env()), host="127.0.0.1", port=int(sys.argv[1]), log_level="warning")
"""


def start_server(arm: str, runner_url: str, token: str, gen_log: Path, work: Path) -> tuple[subprocess.Popen, str]:
    state, prompt = ARMS[arm]
    env = {k: v for k, v in os.environ.items() if not k.startswith(("BIRD_", "RUNNER_"))}  # nothing of production
    env.update({
        "BIRD_BASE_URL": BASE_URL, "BIRD_MODEL": SERVED, "BIRD_SERVED_MODEL": SERVED, "BIRD_API_KEY": KEY,
        "BIRD_RUNNER_URL": runner_url, "BIRD_RUNNER_TOKEN": token, "BIRD_RATE_LIMIT": "0", "BIRD_PIN_DNS": "0",
        "BIRD_MAX_SECONDS": "300", "BIRD_ANSWER_CACHE": "off", "BIRD_PY_STATE": state, "BIRD_PY_PROMPT": prompt,
        "BIRD_EVAL_GEN_LOG": str(gen_log), "PYTHONPATH": os.environ.get("PYTHONPATH") or str(ROOT),
    })  # fmt: skip
    if os.environ.get("BIRD_EVAL_LADDER") in ("0", "1"):  # the repetition ladder (repeats.py); else the profile's
        env["BIRD_REPEAT_LADDER"] = os.environ["BIRD_EVAL_LADDER"]
    port = _port()
    log = open(work / f"server-{arm}.log", "w")  # noqa: SIM115 - closed with the process
    p = subprocess.Popen([sys.executable, "-c", _SERVER, str(port)], env=env, cwd=str(work), stdout=log, stderr=log)
    url = f"http://127.0.0.1:{port}"
    _wait(url + "/", p, 90, "server")
    return p, url


def warm_up(minutes: float = 5.5) -> float:
    """One tiny request, retried while the endpoint wakes (it may be paused): seconds it took."""
    import httpx

    t0 = time.monotonic()
    body = {"model": SERVED, "messages": [{"role": "user", "content": "OK"}], "max_tokens": 4,
            "chat_template_kwargs": {"enable_thinking": False}}  # fmt: skip
    while time.monotonic() - t0 < minutes * 60:
        try:
            r = httpx.post(BASE_URL + "/chat/completions", json=body, timeout=60,
                           headers={"Authorization": f"Bearer {KEY}"})  # fmt: skip
            if r.status_code == 200:
                return round(time.monotonic() - t0, 1)
            print(f"warm-up: HTTP {r.status_code}", flush=True)
        except httpx.HTTPError as e:
            print(f"warm-up: {type(e).__name__}", flush=True)
        time.sleep(15)
    raise SystemExit("the endpoint did not answer within the warm-up")


# ------------------------------------------------------------------ one turn


def post(base: str, body: dict) -> list[dict]:
    import urllib.request

    req = urllib.request.Request(base + "/api/chat", data=json.dumps(body).encode(), method="POST",
                                 headers={"Content-Type": "application/json", "x-bird-mode": "server"})  # fmt: skip
    events, buf = [], b""
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))  # loopback: never through the proxy
    with opener.open(req, timeout=400) as r:
        for chunk in iter(lambda: r.read(4096), b""):
            buf += chunk
            while b"\n\n" in buf:
                frame, buf = buf.split(b"\n\n", 1)
                line = frame.decode("utf-8", "replace")
                if line.startswith("data: "):
                    try:
                        ev = json.loads(line[6:])
                    except ValueError:
                        continue
                    if isinstance(ev, dict):
                        ev["_t"] = time.monotonic()  # arrival, for the time to the answer
                        events.append(ev)
    return events


def turn_facts(events: list[dict]) -> dict:
    """What one turn did, from its SSE events alone."""
    steps = [e for e in events if e.get("type") == "step" and e.get("status") != "running"]
    cards = [w for e in events if e.get("type") == "widget" for w in (e.get("widgets") or []) if isinstance(w, dict)]
    answer = next((e for e in reversed(events) if e.get("type") == "answer"), {})
    cards += [w for w in (answer.get("widgets") or []) if isinstance(w, dict) and w not in cards]
    runs = [s for s in steps if s.get("tool") == "run_python" and not (s.get("info") or {}).get("internal")
            and s.get("status") != "denied"]  # fmt: skip
    terms, seen = [], set()
    for w in cards:  # one card per run (the same card may come live and again with the answer)
        key = (w.get("code"), w.get("exit_code"), w.get("stderr"), w.get("stdout"))
        if w.get("type") == "terminal" and w.get("lang", "python") == "python" and key not in seen:
            seen.add(key)
            terms.append(w)
    # a failed run: its card shows a non-zero exit or a timeout, or the step failed (a tool error with no card)
    err_steps = [s for s in runs if s.get("status") == "error"]
    failed = min(len(runs), max(sum(1 for w in terms if w.get("exit_code") or w.get("timed_out")), len(err_steps)))
    name_err = min(failed, max(sum(1 for w in terms if "NameError" in str(w.get("stderr") or "")),
                               sum(1 for s in err_steps if "NameError" in str(s.get("summary") or ""))))
    pictures = any(w.get("images") for w in terms) or any(
        re.search(r"\.(png|svg|jpe?g)$", str(f), re.I) for w in terms for f in (w.get("files") or []))
    usage = next((e for e in reversed(events) if e.get("type") == "usage"), {})
    done = next((e["_t"] for e in events if e.get("type") in ("final", "answer") and "_t" in e), None)
    return {
        "answered_at": done,
        "answer": str(answer.get("content") or ""),
        "stop_reason": answer.get("stop_reason") or (events[-1].get("type") if events else "none"),
        "tools": [s.get("tool") for s in steps],
        "runs": len(runs),
        "failed_runs": failed,
        "name_errors": name_err,
        "denied_cap": sum(1 for s in steps if s.get("status") == "denied" and re.search(
            r"Limite d'actions|Limit of actions", str(s.get("summary") or ""))),  # fmt: skip
        "widgets": sorted({str(w.get("type")) for w in cards}) + (["chart"] if answer.get("charts") else []),
        "figure": bool(answer.get("charts")) or any(w.get("type") == "chart" for w in cards) or pictures,
        "output_tokens": int(usage.get("completion_tokens") or 0),
        "errors": [str(e.get("message") or e.get("code") or "")[:200] for e in events if e.get("type") == "error"],
    }


def run_case(base: str, case: tuple, gen_log: Path, k: int) -> dict:
    cid, lang, turns, *_ = case
    conv = str(uuid.uuid4())
    messages: list[dict] = []
    t0 = time.monotonic()
    agg = {"tools": [], "runs": 0, "failed_runs": 0, "name_errors": 0, "denied_cap": 0, "widgets": set(),
           "figure": False, "output_tokens": 0, "errors": []}  # fmt: skip
    gens0 = len(gen_log.read_text().splitlines()) if gen_log.exists() else 0
    facts: dict = {}
    for text in turns:
        messages.append({"role": "user", "content": text})
        body = {"messages": messages, "lang": lang, "reflexion": "auto", "conversation_id": conv, "agent": "auto"}
        try:
            facts = turn_facts(post(base, body))
            answered = facts.pop("answered_at") or time.monotonic()
        except Exception as e:  # noqa: BLE001 - recorded, the next case runs
            facts = {"answer": "", "stop_reason": f"error: {type(e).__name__}", "tools": [], "runs": 0,
                     "failed_runs": 0, "name_errors": 0, "denied_cap": 0, "widgets": [], "figure": False,
                     "output_tokens": 0, "errors": [str(e)[:200]]}  # fmt: skip
            answered = time.monotonic()
        messages.append({"role": "assistant", "content": facts["answer"]})
        for key in ("runs", "failed_runs", "name_errors", "denied_cap", "output_tokens"):
            agg[key] += facts[key]
        agg["tools"] += facts["tools"]
        agg["widgets"] |= set(facts["widgets"])
        agg["figure"] = agg["figure"] or (facts["figure"] if text is turns[-1] else False)
        agg["errors"] += facts["errors"]
    total = round(time.monotonic() - t0, 1)  # with the late events (next steps), after the answer
    wall = round(answered - t0, 1)  # to the last turn's answer, as the person waits for it
    lines = gen_log.read_text().splitlines()[gens0:] if gen_log.exists() else []
    gens = [json.loads(x) for x in lines]
    used = agg["runs"] > 0 or "run_python" in agg["tools"]
    s = score(case, facts["answer"], used, agg["figure"])
    return {
        "id": cid, "try": k, "kind": case[6], **s, "python_used": used, "runs": agg["runs"],
        "failed_runs": agg["failed_runs"], "name_errors": agg["name_errors"],
        # the agent's own generations (its loop); the others: router, title, next steps, memo…
        "generations": sum(1 for g in gens if (g.get("who") or ["?"])[0].startswith("agent.py")),
        "other_calls": sum(1 for g in gens if not (g.get("who") or ["?"])[0].startswith("agent.py")),
        "callers": sorted({(g.get("who") or ["?"])[0] for g in gens}),
        "tool_steps": len(agg["tools"]), "tools": agg["tools"], "stop_reason": facts["stop_reason"],
        "denied_cap": agg["denied_cap"], "wall_s": wall, "total_s": total,
        "output_tokens": agg["output_tokens"] or sum(int(g.get("out") or 0) for g in gens),
        "widgets": sorted(agg["widgets"]), "errors": agg["errors"][:3], "answer": facts["answer"][:400],
    }  # fmt: skip


# ------------------------------------------------------------------ aggregates and table


def _pct(xs: list[float], q: float) -> float | None:
    if not xs:
        return None
    xs = sorted(xs)
    return round(xs[min(len(xs) - 1, max(0, math.ceil(q * len(xs)) - 1))], 1)


def aggregate(rows: list[dict]) -> dict:
    comp = [r for r in rows if r["kind"] != "control"]
    ctrl = [r for r in rows if r["kind"] == "control"]
    runs = sum(r["runs"] for r in rows)
    walls = [r["wall_s"] for r in rows]
    return {
        "turns": len(rows),
        "accuracy": round(sum(r["correct"] for r in comp) / len(comp), 3) if comp else None,
        "correct": sum(r["correct"] for r in comp), "compute_cases": len(comp),
        "partial": round(sum(r["partial"] for r in comp) / len(comp), 3) if comp else None,
        "python_use": round(sum(r["python_used"] for r in comp) / len(comp), 3) if comp else None,
        "runs": runs, "failed_runs": sum(r["failed_runs"] for r in rows),
        "failed_rate": round(sum(r["failed_runs"] for r in rows) / runs, 3) if runs else 0.0,
        "name_errors": sum(r["name_errors"] for r in rows),
        "wall_median": round(statistics.median(walls), 1) if walls else None, "wall_p90": _pct(walls, 0.9),
        "generations_mean": round(statistics.mean(r["generations"] for r in rows), 2) if rows else None,
        "control_false_use": sum(r["python_used"] for r in ctrl), "controls": len(ctrl),
        "denied_cap": sum(r["denied_cap"] for r in rows),
    }  # fmt: skip


def table(paths: list[str]) -> str:
    data = [json.loads(Path(p).read_text(encoding="utf-8")) for p in paths]
    names = [d.get("meta", {}).get("arm") or Path(p).stem for d, p in zip(data, paths, strict=True)]
    ids = [c[0] for c in CASES]
    head = "| cas | " + " | ".join(f"{n} : juste · exéc. (échecs) · s" for n in names) + " |"
    out = [head, "|---|" + "---|" * len(names)]
    for cid in ids:
        cells = []
        for d in data:
            rs = [r for r in d["rows"] if r["id"] == cid]
            if not rs:
                cells.append("—")
                continue
            ok = "".join("✓" if r["correct"] else "✗" for r in rs)
            runs = "/".join(str(r["runs"]) for r in rs)
            fails = "/".join(str(r["failed_runs"]) for r in rs)
            walls = "/".join(f"{r['wall_s']:.0f}" for r in rs)
            cells.append(f"{ok} · {runs} ({fails}) · {walls}")
        out.append(f"| {cid} | " + " | ".join(cells) + " |")
    out.append("")
    keys = [("accuracy", "exactitude (16 cas de calcul)"), ("partial", "crédit partiel"),
            ("python_use", "usage de Python (calcul)"), ("runs", "exécutions"), ("failed_rate", "taux d'échec"),
            ("name_errors", "NameError"), ("wall_median", "durée médiane (s)"), ("wall_p90", "durée p90 (s)"),
            ("generations_mean", "générations (moyenne)"), ("control_false_use", "Python sur les témoins"),
            ("denied_cap", "plafond d'actions atteint")]  # fmt: skip
    out.append("| agrégat | " + " | ".join(names) + " |")
    out.append("|---|" + "---|" * len(names))
    aggs = [aggregate(d["rows"]) for d in data]
    for k, label in keys:
        out.append(f"| {label} | " + " | ".join(str(a.get(k)) for a in aggs) + " |")
    return "\n".join(out)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--arm", choices=sorted(ARMS), default="after")
    ap.add_argument("--only", help="regex on case ids")
    ap.add_argument("--json", help="write the rows here")
    ap.add_argument("--repeats", type=int, default=1)
    ap.add_argument("--table", nargs="+", metavar="JSON")
    ap.add_argument("--check", action="store_true", help="references and scorer only (offline)")
    ap.add_argument("--runner-python", default=os.environ.get("BIRD_EVAL_RUNNER_PYTHON") or sys.executable)
    a = ap.parse_args(argv)
    if a.table:
        print(table(a.table))
        return 0
    refs = check_references()
    if a.check:
        print(json.dumps(refs))
        return 0
    import signal

    signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))  # stopped: the server and the runner are stopped too
    cases = [c for c in CASES if not a.only or re.search(a.only, c[0])]
    pkgs = runner_packages(a.runner_python)
    print("runner packages:", pkgs, flush=True)
    warm = warm_up()
    print(f"endpoint awake after {warm} s", flush=True)
    rows: list[dict] = []
    with tempfile.TemporaryDirectory(prefix="bird-runner-eval-") as tmp:
        work = Path(tmp)
        (work / "runner").mkdir()
        token = secrets.token_urlsafe(24)
        gen_log = work / "gens.jsonl"
        rp, rurl = start_runner(a.runner_python, work / "runner", token)
        sp, surl = start_server(a.arm, rurl, token, gen_log, work)
        try:
            for k in range(a.repeats):
                for case in cases:
                    row = run_case(surl, case, gen_log, k)
                    rows.append(row)
                    print(json.dumps({x: row[x] for x in ("id", "try", "correct", "partial", "missing", "runs",
                                                          "failed_runs", "name_errors", "generations", "wall_s",
                                                          "stop_reason")}, ensure_ascii=False), flush=True)  # fmt: skip
        finally:
            sp.terminate()
            rp.terminate()
            for p in (sp, rp):
                try:
                    p.wait(10)
                except subprocess.TimeoutExpired:
                    p.kill()
            server_log = (work / f"server-{a.arm}.log").read_text(errors="replace")[-2000:]
    agg = aggregate(rows)
    meta = {"arm": a.arm, "py_state": ARMS[a.arm][0], "py_prompt": ARMS[a.arm][1],
            "repeat_ladder": os.environ.get("BIRD_EVAL_LADDER") or "profile", "model": SERVED,
            "date": dt.date.today().isoformat(), "runner": "local deploy/runner/runner.py", "packages": pkgs,
            "pythonpath": os.environ.get("PYTHONPATH") or "", "references": refs, "warm_up_s": warm,
            "server_log_tail": server_log[-600:]}  # fmt: skip
    print(json.dumps(agg, ensure_ascii=False), flush=True)
    if a.json:
        Path(a.json).parent.mkdir(parents=True, exist_ok=True)
        Path(a.json).write_text(json.dumps({"meta": meta, "aggregate": agg, "rows": rows}, ensure_ascii=False,
                                           indent=1), encoding="utf-8")  # fmt: skip
    return 0


if __name__ == "__main__":
    sys.exit(main())
