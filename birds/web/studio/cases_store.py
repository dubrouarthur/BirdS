"""Where a signed-in person's **use cases** are kept (docs/STUDIO_WORKFLOWS.md § 13): a use case (its cadrage, the
link to its POC agent, its evaluation set) and its evaluation runs (figures, and the grades sealed).

A cadrage describes internal projects: the server **seals** every body (AES-256-GCM, ``workspace.crypto``, the
associated data binding the owner, the kind and the record's id), like ``ws_projects``; the database only ever holds
ciphertext, the run figures (``metrics``: rates, latencies, Wh, tokens, never an output) and dates. A visitor's use
cases stay in their browser (``localStorage``), the server keeps nothing.

``MemoryCases`` is the same contract in memory (tests, a local deployment); ``SupabaseCases`` calls the single entry
``public.bird_studio_cases(op, owner, args)`` of migration 0024 (``service_role`` only).
"""

from __future__ import annotations

import re
import secrets
import threading
import time
from typing import Protocol

from birds.web.workspace import crypto

from . import cadrage as C
from . import evals
from .spec import ID as AGENT_ID
from .spec import SpecError, _text

OPS = ("list", "get", "put", "delete", "runs_list", "run_put", "wipe")
CASE_ID = re.compile(r"^uc-[a-z0-9]{8,24}$")
RUN_ID = re.compile(r"^r-[a-z0-9]{8,24}$")
MAX_CASES = 30  # per person (also enforced by the SQL function)
MAX_RUNS = 50  # kept per use case: the oldest goes
MAX_BODY = 400_000  # characters of one sealed body (base64)
STATUS = ("pass", "fail", "unverified")
BY = ("code", "model", "human", "none")  # evals.grade_case: the code, the grader, a thumb, nobody
THUMB = ("up", "down")


class CasesError(RuntimeError):
    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def new_id() -> str:
    return "uc-" + secrets.token_hex(6)


def new_run_id() -> str:
    return "r-" + secrets.token_hex(6)


def clean_record(raw, *, now: float | None = None) -> dict:
    """A use case as stored: {v, id, name, cadrage, example, agent_id, evals, version, created, updated}. Raises
    ``SpecError``."""
    if not isinstance(raw, dict):
        raise SpecError("type", "case")
    cid = raw.get("id")
    if not isinstance(cid, str) or not CASE_ID.match(cid):
        raise SpecError("invalid", "id")
    now = time.time() if now is None else now
    cad = C.clean(raw.get("cadrage") if isinstance(raw.get("cadrage"), dict) else {}, now=now)
    ex = raw.get("example") if isinstance(raw.get("example"), str) and re.match(r"^[a-z_]{2,24}$", raw["example"]) else None
    agent = raw.get("agent_id") if isinstance(raw.get("agent_id"), str) and AGENT_ID.match(raw["agent_id"]) else None
    name = _text(str(raw.get("name") or cad["nom"] or "")[:80], 80, "name") or cad["nom"]
    return {"v": 1, "id": cid, "name": name, "cadrage": cad, "example": ex, "agent_id": agent,
            "evals": evals.clean_set(raw.get("evals") if isinstance(raw.get("evals"), dict) else {}),
            "created": C._num(raw.get("created"), 0, 1e11) or now, "updated": now}  # fmt: skip


def _num(v, lo=0.0, hi=1e9):
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) and lo <= v <= hi else None


def clean_metrics(m) -> dict:
    """Figures only (evals.metrics' shape), every value a number or a status word: never an output."""
    m = m if isinstance(m, dict) else {}
    by_crit = {}
    for k, row in (m.get("by_criterion") or {}).items() if isinstance(m.get("by_criterion"), dict) else []:
        if isinstance(k, str) and re.match(r"^(?:c\d{1,3}\.)?k\d{1,2}$", k) and isinstance(row, dict):
            by_crit[k] = {s: int(_num(row.get(s), 0, 1e6) or 0) for s in STATUS}
    by_case = {k: v for k, v in (m.get("by_case") or {}).items()
               if isinstance(k, str) and evals.CASE_ID.match(k) and v in STATUS} if isinstance(m.get("by_case"), dict) else {}  # fmt: skip
    wh = m.get("wh") if isinstance(m.get("wh"), dict) else None
    tok = m.get("tokens") if isinstance(m.get("tokens"), dict) else {}
    agr = m.get("agreement") if isinstance(m.get("agreement"), dict) else {}
    return {
        "cases": int(_num(m.get("cases"), 0, 1000) or 0), "passed": int(_num(m.get("passed"), 0, 1000) or 0),
        "pass_rate": _num(m.get("pass_rate"), 0, 100), "unverified": int(_num(m.get("unverified"), 0, 1000) or 0),
        "by_criterion": dict(list(by_crit.items())[:400]), "by_case": dict(list(by_case.items())[:100]),
        "latency_p50": _num(m.get("latency_p50"), 0, 1e5), "latency_p95": _num(m.get("latency_p95"), 0, 1e5),
        "wh": {k: _num(wh.get(k), 0, 1e6) for k in ("mean", "low", "high")} if wh else None,
        "tokens": {"in": int(_num(tok.get("in"), 0, 1e8) or 0), "out": int(_num(tok.get("out"), 0, 1e8) or 0)},
        "failed_steps": int(_num(m.get("failed_steps"), 0, 1e5) or 0),
        "agreement": {"n": int(_num(agr.get("n"), 0, 1e5) or 0), "agree": int(_num(agr.get("agree"), 0, 1e5) or 0),
                      "rate": _num(agr.get("rate"), 0, 100)},
    }  # fmt: skip


def clean_grades(g) -> dict:
    """{case_id: {status, criteria: {k: {status, by, evidence, auto?}}, thumbs?}}: the evidence is a quote of the
    output (≤ 200 characters), kept sealed."""
    out = {}
    for cid, row in (g.items() if isinstance(g, dict) else []):
        if not (isinstance(cid, str) and evals.CASE_ID.match(cid) and isinstance(row, dict)):
            continue
        crits = {}
        for k, x in (row.get("criteria") or {}).items() if isinstance(row.get("criteria"), dict) else []:
            if isinstance(k, str) and evals.CRIT_ID.match(k) and isinstance(x, dict):
                rec = {"status": x.get("status") if x.get("status") in STATUS else "unverified",
                       "by": x.get("by") if x.get("by") in BY else "none",
                       "evidence": str(x.get("evidence") or "")[:200]}  # fmt: skip
                if x.get("auto") in STATUS:
                    rec["auto"] = x["auto"]
                crits[k] = rec
        th = row.get("thumbs") if isinstance(row.get("thumbs"), dict) else {}
        thumbs = {"case": th.get("case") if th.get("case") in THUMB else None,
                  "criteria": {k: v for k, v in (th.get("criteria") or {}).items()
                               if isinstance(k, str) and evals.CRIT_ID.match(k) and v in THUMB}
                  if isinstance(th.get("criteria"), dict) else {}}  # fmt: skip
        out[cid] = {"status": row.get("status") if row.get("status") in STATUS else "unverified", "criteria": crits,
                    "thumbs": thumbs, "seconds": _num(row.get("seconds"), 0, 1e5), "wh": _num(row.get("wh"), 0, 1e6)}  # fmt: skip
        if len(out) >= 100:
            break
    return out


def clean_run(raw, *, now: float | None = None) -> dict:
    if not isinstance(raw, dict):
        raise SpecError("type", "run")
    rid = raw.get("run_id") if isinstance(raw.get("run_id"), str) and RUN_ID.match(raw["run_id"]) else new_run_id()
    agent = raw.get("agent_id") if isinstance(raw.get("agent_id"), str) and AGENT_ID.match(raw["agent_id"]) else None
    return {"run_id": rid, "agent_id": agent, "agent_version": int(_num(raw.get("agent_version"), 0, 1e6) or 0),
            "label": _text(str(raw.get("label") or "")[:40], 40, "label"),
            "metrics": clean_metrics(raw.get("metrics")), "grades": clean_grades(raw.get("grades")),
            "at": _num(raw.get("at"), 0, 1e11) or (time.time() if now is None else now)}  # fmt: skip


# ---------------------------------------------------------------- the stores (ciphertext in, ciphertext out)


class Cases(Protocol):
    def call(self, op: str, owner: str, args: dict) -> dict: ...


class MemoryCases:
    """The SQL function's contract, in memory: limits, versions (lost update), the oldest run dropped past 50."""

    def __init__(self):
        self._lock = threading.Lock()
        self.cases: dict[str, dict[str, dict]] = {}
        self.runs: dict[str, dict[str, list[dict]]] = {}

    def call(self, op: str, owner: str, args: dict) -> dict:  # noqa: C901 - one branch per operation, like the SQL
        if op not in OPS or not owner:
            raise CasesError("bad_request")
        with self._lock:
            mine = self.cases.setdefault(owner, {})
            runs = self.runs.setdefault(owner, {})
            if op == "list":
                return {"items": [{k: r[k] for k in ("id", "key_id", "body", "version", "updated")} for r in
                                  sorted(mine.values(), key=lambda r: -r["updated"])]}  # fmt: skip
            if op == "get":
                r = mine.get(args.get("id"))
                if r is None:
                    raise CasesError("not_found")
                return dict(r)
            if op == "put":
                cid = args.get("id")
                if not isinstance(cid, str) or not CASE_ID.match(cid) or len(str(args.get("body") or "")) > MAX_BODY:
                    raise CasesError("bad_request")
                cur = mine.get(cid)
                if cur is None and len(mine) >= MAX_CASES:
                    raise CasesError("limit_cases")
                expected = args.get("expected_version")
                if cur is not None and expected is not None and expected != cur["version"]:
                    raise CasesError("version_conflict")
                rec = {"id": cid, "key_id": args["key_id"], "body": args["body"],
                       "version": (cur["version"] + 1) if cur else 1, "updated": time.time()}  # fmt: skip
                mine[cid] = rec
                return {"ok": True, "version": rec["version"]}
            if op == "delete":
                mine.pop(args.get("id"), None)
                runs.pop(args.get("id"), None)
                return {"ok": True}
            if op == "runs_list":
                return {"items": [dict(r) for r in runs.get(args.get("case_id"), [])][::-1]}
            if op == "run_put":
                cid = args.get("case_id")
                if cid not in mine:
                    raise CasesError("not_found")
                lst = [r for r in runs.setdefault(cid, []) if r["run_id"] != args.get("run_id")]
                lst.append({k: args.get(k) for k in ("run_id", "agent_id", "agent_version", "metrics", "key_id", "grades")}
                           | {"created": time.time()})  # fmt: skip
                runs[cid] = lst[-MAX_RUNS:]
                return {"ok": True}
            if op == "wipe":
                self.cases.pop(owner, None)
                self.runs.pop(owner, None)
                return {"ok": True}
        raise CasesError("bad_request")


class SupabaseCases:
    def __init__(self, url: str, key: str, *, client=None, timeout: float = 6.0):
        if not url.lower().startswith("https://") or not key:
            raise ValueError("the cases store needs an https URL and a secret key")
        self.url, self._key, self.timeout, self._client = url.rstrip("/"), key, timeout, client

    def _http(self):
        if self._client is None:
            import httpx

            self._client = httpx.Client(timeout=self.timeout, follow_redirects=False, trust_env=False)
        return self._client

    def call(self, op: str, owner: str, args: dict) -> dict:
        if op not in OPS:
            raise CasesError("bad_request")
        r = self._http().post(self.url + "/rest/v1/rpc/bird_studio_cases", json={"op": op, "owner": owner, "args": args},
                              headers={"apikey": self._key, "Authorization": f"Bearer {self._key}"}, timeout=self.timeout)  # fmt: skip
        if r.status_code != 200:
            code = "store_error"
            try:
                msg = str((r.json() or {}).get("message") or "")
            except ValueError:
                msg = ""
            for known in ("limit_cases", "version_conflict", "not_found", "bad_request"):
                if known in msg:
                    code = known
            raise CasesError(code)
        out = r.json()
        if not isinstance(out, dict):
            raise CasesError("store_error")
        return out


def from_settings(s) -> Cases | None:
    if getattr(s, "supabase_url", None) and getattr(s, "supabase_secret_key", None):
        try:
            return SupabaseCases(s.supabase_url, s.supabase_secret_key)
        except ValueError:
            return None
    return None


# ---------------------------------------------------------------- sealing


def seal_case(ring: crypto.Keyring, owner: str, rec: dict) -> dict:
    kid, blob = crypto.seal(ring, rec, uid=owner, kind="case", rid=rec["id"])
    return {"id": rec["id"], "key_id": kid, "body": crypto.b64(blob)}


def open_case(ring: crypto.Keyring, owner: str, row: dict) -> dict:
    rec = crypto.open_(ring, row["key_id"], crypto.unb64(row["body"]), uid=owner, kind="case", rid=row["id"])
    return {**clean_record(rec, now=rec.get("updated")), "version": int(row.get("version") or 1)}


def seal_run(ring: crypto.Keyring, owner: str, case_id: str, run: dict) -> dict:
    kid, blob = crypto.seal(ring, run["grades"], uid=owner, kind="eval", rid=f"{case_id}/{run['run_id']}")
    return {"case_id": case_id, "run_id": run["run_id"], "agent_id": run["agent_id"],
            "agent_version": run["agent_version"], "metrics": {**run["metrics"], "label": run["label"], "at": run["at"]},
            "key_id": kid, "grades": crypto.b64(blob)}  # fmt: skip


def open_run(ring: crypto.Keyring, owner: str, case_id: str, row: dict) -> dict:
    try:
        grades = crypto.open_(ring, row["key_id"], crypto.unb64(row["grades"]), uid=owner, kind="eval",
                              rid=f"{case_id}/{row['run_id']}")  # fmt: skip
    except crypto.SealError:
        grades = {}
    m = row.get("metrics") if isinstance(row.get("metrics"), dict) else {}
    return clean_run({"run_id": row.get("run_id"), "agent_id": row.get("agent_id"), "agent_version": row.get("agent_version"),
                      "label": m.get("label"), "at": m.get("at"), "metrics": m, "grades": grades})  # fmt: skip
