"""Teacher generation for a data family of the Bird S retrain, on an open-weight model served on OVHcloud.

    .venv/bin/python scripts/teacher_gen.py --family work --dry-run                 # requests shown, secrets redacted
    .venv/bin/python scripts/teacher_gen.py --family work --spec chart_comment --n 300 --out out/teacher_work
    .venv/bin/python scripts/teacher_gen.py --family work --submit-job --dry-run    # the OVH AI Training job

The family's specs live in ``birds.synth.<family>_v2_teacher`` (``SPECS``: make → teacher prompt, accept → a
validated training record or None). Only open-weight teachers with a permissive licence are allowed (``TEACHERS`` of
that module); a closed API is refused by construction: the only endpoint is OVHcloud AI Endpoints (OpenAI-compatible).

Credentials come from the environment only, never from a file in the repository, never printed:

- ``OVH_AI_ENDPOINTS_TOKEN``: API key of AI Endpoints (the generation itself; ``OVH_AI_TOKEN`` still read);
- ``OVH_APPLICATION_KEY`` / ``OVH_APPLICATION_SECRET`` / ``OVH_CONSUMER_KEY`` + ``OVH_PROJECT_ID``: the OVH API, to
  submit the generation as an AI Training job (``--submit-job``); the token goes to the job as a secret variable.

``--dry-run`` builds every request and prints it with secrets redacted, sends nothing. Outputs: ``teacher.jsonl``
(accepted records, same format as jobs/bird_job.py data) and ``teacher_report.json`` (counts, rejection rate).
"""

from __future__ import annotations

import argparse
import hashlib
import importlib
import json
import os
import random
import sys
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for p in (str(ROOT), str(ROOT / "scripts")):
    if p not in sys.path:
        sys.path.insert(0, p)

ENDPOINT = os.environ.get("OVH_AI_ENDPOINT", "https://oai.endpoints.kepler.ai.cloud.ovh.net/v1")
OVH_API = "https://eu.api.ovh.com/1.0"
JOB_IMAGE = "python:3.12-slim"
SECRET_ENV = ("OVH_AI_ENDPOINTS_TOKEN", "OVH_AI_TOKEN", "OVH_APPLICATION_KEY", "OVH_APPLICATION_SECRET", "OVH_CONSUMER_KEY")
REDACTED = "«redacted»"


def redact(obj):
    """A copy with every secret value replaced, whatever the nesting (headers, env lists, bodies)."""
    secrets = {os.environ.get(k) for k in SECRET_ENV} - {None, ""}
    if isinstance(obj, dict):
        return {k: (REDACTED if k.lower() in {"authorization", "x-ovh-application", "x-ovh-consumer",
                                               "x-ovh-signature"} or k in SECRET_ENV else redact(v))
                for k, v in obj.items()}  # fmt: skip
    if isinstance(obj, list):
        return [redact(v) for v in obj]
    if isinstance(obj, str):
        for s in secrets:
            obj = obj.replace(s, REDACTED)
        return obj
    return obj


def load_family(family: str):
    known = sorted(p.name[: -len("_v2_teacher.py")] for p in (ROOT / "birds" / "synth").glob("*_v2_teacher.py"))
    if family not in known:
        raise SystemExit(f"unknown family {family!r}: {', '.join(known)} (a spec goes in --spec)")
    mod = importlib.import_module(f"birds.synth.{family}_v2_teacher")
    for name, t in mod.TEACHERS.items():
        if t["licence"] not in ("apache-2.0", "mit"):
            raise SystemExit(f"teacher {name}: licence {t['licence']} is not permissive")
    return mod


def endpoint_token() -> str:
    """The AI Endpoints API key: ``OVH_AI_ENDPOINTS_TOKEN`` (``OVH_AI_TOKEN`` accepted for older launches; the AI
    Training token of scripts/ovh_pipeline.py is another credential)."""
    return os.environ.get("OVH_AI_ENDPOINTS_TOKEN") or os.environ.get("OVH_AI_TOKEN", "")


def chat_request(model: str, messages: list[dict], max_tokens: int, temperature: float, seed: int) -> dict:
    token = endpoint_token()
    return {"method": "POST", "url": ENDPOINT.rstrip("/") + "/chat/completions",
            "headers": {"Content-Type": "application/json", "Authorization": f"Bearer {token}"},
            "body": {"model": model, "messages": messages, "max_tokens": max_tokens, "temperature": temperature,
                     "seed": seed}}  # fmt: skip


def send(req: dict, retries: int = 4, timeout: float = 120.0) -> str:
    data = json.dumps(req["body"]).encode()
    for attempt in range(retries):
        try:
            r = urllib.request.Request(req["url"], data=data, headers=req["headers"], method=req["method"])
            with urllib.request.urlopen(r, timeout=timeout) as resp:
                out = json.loads(resp.read())
            return out["choices"][0]["message"].get("content") or ""
        except Exception as exc:  # noqa: BLE001 - rate limits and transient errors: back off, then give up
            if attempt == retries - 1:
                print(f"request failed: {type(exc).__name__}", file=sys.stderr)
                return ""
            time.sleep(2 ** attempt)
    return ""


def ovh_signed(method: str, path: str, body: dict | None) -> dict:
    """An OVH API request signed with the application secret and consumer key (« $1$ » + SHA1)."""
    ak, as_, ck = (os.environ.get(k, "") for k in ("OVH_APPLICATION_KEY", "OVH_APPLICATION_SECRET", "OVH_CONSUMER_KEY"))
    url = OVH_API + path
    text = json.dumps(body) if body is not None else ""
    ts = str(int(time.time()))
    sig = "$1$" + hashlib.sha1("+".join([as_, ck, method, url, text, ts]).encode()).hexdigest()
    return {"method": method, "url": url,
            "headers": {"Content-Type": "application/json", "X-Ovh-Application": ak, "X-Ovh-Consumer": ck,
                        "X-Ovh-Timestamp": ts, "X-Ovh-Signature": sig}, "body": body}  # fmt: skip


def job_request(a) -> dict:
    """The AI Training job that runs this same script (without --submit-job) next to the endpoint: the code is a
    read-only Object Storage container (``bird-code``, a snapshot of this checkout), the output another one."""
    project = os.environ.get("OVH_PROJECT_ID", "<OVH_PROJECT_ID>")
    cmd = (f"cd /workspace/bird && pip install -q -r requirements.txt && python scripts/teacher_gen.py --family {a.family} "
           f"--teacher {a.teacher} --n {a.n} --seed {a.seed} --out /workspace/out "
           + " ".join(f"--spec {s}" for s in a.spec or []))  # fmt: skip
    body = {"image": JOB_IMAGE, "name": f"bird-teacher-{a.family}-{a.seed}",
            "resources": {"cpu": 4}, "command": ["bash", "-lc", cmd],
            "envVars": [{"name": "OVH_AI_TOKEN", "value": os.environ.get("OVH_AI_TOKEN", "")}],
            "volumes": [{"dataStore": {"alias": "GRA", "container": "bird-code"}, "mountPath": "/workspace/bird",
                         "permission": "RO"},
                        {"dataStore": {"alias": "GRA", "container": "bird-data", "prefix": f"teacher/{a.family}"},
                         "mountPath": "/workspace/out", "permission": "RW"}]}  # fmt: skip
    return ovh_signed("POST", f"/cloud/project/{project}/ai/job", body)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--family", required=True)
    ap.add_argument("--spec", action="append", help="one spec (repeatable); all by default")
    ap.add_argument("--teacher", default=None)
    ap.add_argument("--n", type=int, default=0, help="accepted records per spec (0: the spec's target)")
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--out", type=Path, default=ROOT / "out" / "teacher")
    ap.add_argument("--dry-run", action="store_true", help="print the requests (secrets redacted), send nothing")
    ap.add_argument("--submit-job", action="store_true", help="submit the run as an OVH AI Training job")
    a = ap.parse_args(argv)
    mod = load_family(a.family)
    a.teacher = a.teacher or mod.DEFAULT_TEACHER
    if a.teacher not in mod.TEACHERS:
        ap.error(f"unknown teacher {a.teacher}: {', '.join(mod.TEACHERS)}")
    model = mod.TEACHERS[a.teacher]["endpoint_model"]
    specs = {k: v for k, v in mod.SPECS.items() if not a.spec or k in a.spec}
    if a.spec and set(a.spec) - set(specs):
        ap.error(f"unknown spec: {', '.join(set(a.spec) - set(specs))}")
    if a.submit_job:
        req = job_request(a)
        if a.dry_run:
            print(json.dumps(redact(req), ensure_ascii=False, indent=2))
            return 0
        if not all(os.environ.get(k) for k in ("OVH_APPLICATION_KEY", "OVH_APPLICATION_SECRET", "OVH_CONSUMER_KEY",
                                                "OVH_PROJECT_ID", "OVH_AI_TOKEN")):  # fmt: skip
            raise SystemExit("missing OVH credentials in the environment (see --help)")
        r = urllib.request.Request(req["url"], data=json.dumps(req["body"]).encode(), headers=req["headers"],
                                   method="POST")  # fmt: skip
        with urllib.request.urlopen(r, timeout=60) as resp:
            job = json.loads(resp.read())
        print(json.dumps({"id": job.get("id"), "state": (job.get("status") or {}).get("state")}))
        return 0
    if not a.dry_run and not endpoint_token():
        raise SystemExit("OVH_AI_ENDPOINTS_TOKEN is not set (AI Endpoints API key)")
    a.out.mkdir(parents=True, exist_ok=True)
    report: dict = {"family": a.family, "teacher": a.teacher, "model": model, "seed": a.seed, "specs": {}}
    out_path = a.out / "teacher.jsonl"
    with out_path.open("a" if not a.dry_run else "w", encoding="utf-8") as fh:
        for name, spec in specs.items():
            want = a.n or spec.target
            rng = random.Random(f"{a.seed}-{name}")
            if a.dry_run:
                msgs, _ctx = spec.make(rng)
                req = chat_request(model, msgs, spec.max_tokens, spec.temperature, a.seed)
                print(f"== {name}: {want} records wanted; first request:")
                print(json.dumps(redact(req), ensure_ascii=False, indent=2)[:4000])
                continue
            kept = tried = 0
            seen: set[str] = set()
            while kept < want and tried < want * 4:
                batch = [spec.make(rng) for _ in range(min(a.workers * 4, (want - kept) * 2))]
                reqs = [chat_request(model, m, spec.max_tokens, spec.temperature, a.seed + tried + i)
                        for i, (m, _c) in enumerate(batch)]  # fmt: skip
                with ThreadPoolExecutor(a.workers) as pool:
                    raws = list(pool.map(send, reqs))
                for (_m, ctx), raw in zip(batch, raws, strict=True):
                    tried += 1
                    rec = spec.accept(raw, ctx) if raw else None
                    if rec is None:
                        continue
                    h = hashlib.sha1(json.dumps(rec["messages"], ensure_ascii=False).encode()).hexdigest()
                    if h in seen or kept >= want:
                        continue
                    seen.add(h)
                    rec["id"] = f"{rec['source']}-{name}-{a.seed}-{kept:06d}"
                    fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
                    kept += 1
            report["specs"][name] = {"wanted": want, "kept": kept, "tried": tried,
                                     "acceptance": round(kept / tried, 3) if tried else 0}  # fmt: skip
            print(name, report["specs"][name], file=sys.stderr)
    if not a.dry_run:
        (a.out / "teacher_report.json").write_text(json.dumps(report, indent=2) + "\n", "utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
