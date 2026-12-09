"""Bird S retrain on OVHcloud: data upload, smoke test, training, teacher generation, status, fetch, push to HF.

    .venv/bin/python scripts/ovh_pipeline.py auth-check                     # read-only: project, GPU quota, flavors
    .venv/bin/python scripts/ovh_pipeline.py prices                         # live AI Training prices (€/h excl. VAT)
    .venv/bin/python scripts/ovh_pipeline.py s3-creds                       # S3 user + keys (0600) + job datastore
    .venv/bin/python scripts/ovh_pipeline.py hf-pull --dest DIR             # old adapter + bench from Hugging Face
    .venv/bin/python scripts/ovh_pipeline.py hf-mirror                      # full checkpoint, registry → bucket (stream)
    .venv/bin/python scripts/ovh_pipeline.py upload-data --mix DIR --assets DIR
    .venv/bin/python scripts/ovh_pipeline.py smoke  [--dry-run]             # ~45 min H100, measures tokens/s
    .venv/bin/python scripts/ovh_pipeline.py train  --hours 20 [--dry-run]  # the big run, budget-guarded
    .venv/bin/python scripts/ovh_pipeline.py teacher --family work --n 50 [--dry-run]
    .venv/bin/python scripts/ovh_pipeline.py status|logs|sync|stop JOB_ID
    .venv/bin/python scripts/ovh_pipeline.py fetch --run NAME --dest DIR [--merged]
    .venv/bin/python scripts/ovh_pipeline.py push-hf --src DIR --repo adubrou/Bird-S-4B --path-in-repo v2/adapter
    .venv/bin/python scripts/ovh_pipeline.py ledger

Authentication: ``birds/ovh.py`` (``OVH_AUTH=oauth2|classic|token``; keys from the environment only). Every paying
command (``smoke``, ``train``, ``teacher``) has ``--dry-run`` (the exact request, secrets redacted, nothing sent),
sets a job ``timeout`` (the job stops, billing stops) and goes through the budget guard: the worst-case cost of
every job already submitted from this checkout (``ledger.jsonl``) plus the new one must stay under
``--budget-eur`` (default ``BIRD_OVH_BUDGET_EUR`` or 100 €, teacher + training together). Prices come from the
public OVHcloud catalogue, read live.

Hugging Face stays the system of record; its token never goes to OVH: the job reads everything from Object Storage
(``bird-data``) and writes to ``bird-out``; ``fetch`` brings the results here and ``push-hf`` publishes them.
State (S3 keys, 0600; ledger) lives in ``BIRD_OVH_STATE`` (default ``~/.config/bird-ovh``), never in the repository.
Procedure and budget: docs/OVH.md.
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import io
import json
import os
import shutil
import sys
import tarfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from birds import ovh  # noqa: E402

PROJECT = os.environ.get("OVH_PROJECT_ID", "2d4d1472afc3479f9e61066174832f9e")
STATE = Path(os.environ.get("BIRD_OVH_STATE") or Path.home() / ".config" / "bird-ovh")
BUDGET = float(os.environ.get("BIRD_OVH_BUDGET_EUR") or 100)
DATA_BUCKET, OUT_BUCKET, DATASTORE = "bird-data", "bird-out", "BIRDS3"
DATA_PREFIX = "v2/"
IMAGE = "pytorch/pytorch:2.14.1-cuda12.6-cudnn9-devel"  # Docker Hub, 30/09/2026
PIP = ("pip install -q --no-cache-dir 'transformers>=5.2,<6' 'peft>=0.17' accelerate flash-linear-attention "
       "jsonschema safetensors huggingface_hub")  # fmt: skip
TEACHER_IMAGE = "python:3.12-slim"
HF = "https://huggingface.co"
RESERVE_MIN = 75  # bench old+new and merge after training, minutes inside the job timeout


def client(a) -> ovh.Client:
    return ovh.Client(PROJECT, ovh.Auth.from_env(), dry_run=getattr(a, "dry_run", False))


def ledger() -> ovh.Ledger:
    return ovh.Ledger(STATE / "ledger.jsonl")


def s3(a=None) -> ovh.S3:
    return ovh.S3.from_file(STATE / "s3.json", dry_run=bool(getattr(a, "dry_run", False)))


def price_of(flavor: str) -> tuple[float, str]:
    table, src = ovh.prices()
    if flavor not in table:
        raise SystemExit(f"{flavor}: no price in the OVHcloud catalogue ({', '.join(sorted(table))})")
    return table[flavor], src


def submit(a, spec: dict, kind: str, count: int, extra_cost: float = 0.0) -> dict:
    """Budget guard, then the job (or its dry run). ``extra_cost``: what the job spends outside its own minutes
    (AI Endpoints tokens of a teacher run)."""
    price, src = price_of(spec["resources"]["flavor"])
    cost = round(ovh.job_cost(price, count, spec["timeout"]) + extra_cost, 2)
    led = ledger()
    print(f"[budget] {spec['resources']['flavor']} × {count} à {price:.2f} €/h ({src}), timeout "
          f"{spec['timeout'] / 3600:.2f} h → au plus {cost:.2f} € ; déjà engagé {led.committed():.2f} € ; "
          f"plafond {a.budget_eur:.2f} €")  # fmt: skip
    led.check(cost, a.budget_eur)
    job = client(a).call("POST", "ai/job", spec)
    if not a.dry_run:
        led.add({"kind": kind, "job": job.get("id"), "name": spec["name"], "flavor": spec["resources"]["flavor"],
                 "count": count, "timeout_s": spec["timeout"], "price_h": price, "max_cost": cost})  # fmt: skip
        print(json.dumps({"id": job.get("id"), "state": (job.get("status") or {}).get("state")}))
    return job


# ------------------------------------------------------------------ read-only
def access_diagnosis(c: ovh.Client) -> str:
    """Why the project does not answer, in words the owner can act on: which identity is calling, which projects
    it sees, and the IAM policy to add. Read-only; says only what the API returned."""
    st, who = c.get_abs("auth/details")
    who = who if st == 200 and isinstance(who, dict) else {}
    st, seen = c.get_abs("cloud/project")
    seen = seen if st == 200 and isinstance(seen, list) else []
    ident = ", ".join(who.get("identities") or []) or "identité inconnue"
    lines = [f"Le projet Public Cloud {PROJECT} ne répond pas à cette identité ({ident}, compte "
             f"{who.get('account') or 'inconnu'})."]  # fmt: skip
    if seen:
        lines.append(f"Projets visibles : {', '.join(seen)}. Si l'un d'eux est le bon : OVH_PROJECT_ID=<id>.")
    else:
        lines.append("Aucun projet Public Cloud n'est visible : le compte de service n'a pas de politique IAM. "
                     "Espace client OVHcloud › IAM › Politiques › « Créer une politique » : identité = ce compte de "
                     "service, ressource = le projet Public Cloud de Bird, actions = celles du produit Public Cloud "
                     "(AI Deploy, AI Training, Object Storage, utilisateurs). Puis relancer auth-check.")  # fmt: skip
    return "\n".join(lines)


def cmd_auth_check(a):
    c = client(a)
    if c.auth.mode == "token" or a.dry_run:
        proj, quota = {"project_id": PROJECT}, None
    else:
        try:
            proj = c.call("GET", "")
        except ovh.OvhError as e:
            if "HTTP 404" not in str(e) and "HTTP 403" not in str(e):
                raise
            raise ovh.OvhError(access_diagnosis(c)) from None
        quota = c.call("GET", "ai/capabilities/quota")
    print(json.dumps({"mode": c.auth.mode, "project": (proj or {}).get("project_id"), "status": (proj or {}).get("status"),
                      "ai_quota": quota}, ensure_ascii=False))  # fmt: skip
    if quota and not (quota.get("resources") or {}).get("GPU"):
        print("ATTENTION : quota GPU = 0. Demander au support OVHcloud d'ouvrir des GPU sur ce projet (H100 pour "
              "smoke/train, L40S pour le point d'inférence AI Deploy) : docs/OVH.md.")  # fmt: skip


def cmd_prices(a):
    table, src = ovh.prices()
    print(json.dumps({"source": src, "eur_per_hour_excl_vat": dict(sorted(table.items()))}, indent=1))


# ------------------------------------------------------------------ storage
def cmd_s3_creds(a):
    """S3 user (objectstore_operator) + credentials stored 0600 + an S3 datastore the jobs mount. Idempotent."""
    path = STATE / "s3.json"
    c = client(a)
    if path.exists() and not a.force:
        creds = json.loads(path.read_text("utf-8"))
        print(f"S3 credentials already in {path} (access …{creds['access'][-4:]})")
    else:
        users = c.call("GET", "user")
        users = users if isinstance(users, list) else []
        user = next((u for u in users if u.get("description") == "bird-s3" and u.get("status") != "deleted"), None)
        if user is None:
            user = c.call("POST", "user", {"description": "bird-s3", "role": "objectstore_operator"})
        for _ in range(60):
            if a.dry_run or (user or {}).get("status") == "ok":
                break
            time.sleep(5)
            user = c.call("GET", f"user/{user['id']}")
        uid = (user or {}).get("id", "<user>")
        cred = c.call("POST", f"user/{uid}/s3Credentials")
        if a.dry_run:
            cred = {"access": "<access>", "secret": "<secret>"}
        creds = {"access": cred["access"], "secret": cred["secret"], "user": uid, "endpoint": ovh.S3_ENDPOINT,
                 "region": ovh.S3_REGION}
        if not a.dry_run:
            STATE.mkdir(parents=True, exist_ok=True)
            os.chmod(STATE, 0o700)
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, "w") as f:
                json.dump(creds, f)
            print(f"S3 credentials written to {path} (0600, access …{creds['access'][-4:]})")
    aliases = c.call("GET", f"ai/data/region/{ovh.REGION}/alias")
    aliases = aliases if isinstance(aliases, list) else []
    if any(x.get("alias") == DATASTORE for x in aliases):
        print(f"datastore {DATASTORE} already registered")
    else:
        c.call("POST", f"ai/data/region/{ovh.REGION}/alias",
               {"alias": DATASTORE, "type": "s3", "endpoint": ovh.S3_ENDPOINT, "owner": "customer",
                "credentials": {"s3": {"accessKey": creds["access"], "secretKey": creds["secret"],
                                       "region": ovh.S3_REGION}}})  # fmt: skip
        print(f"datastore {DATASTORE} registered (jobs mount {DATA_BUCKET} and {OUT_BUCKET} through it)")
    if not a.dry_run:
        st = s3()
        for b in (DATA_BUCKET, OUT_BUCKET):
            st.ensure_bucket(b)
        print("buckets ready:", DATA_BUCKET, OUT_BUCKET)


def code_tarball() -> bytes:
    """The ``birds`` package (Python files), ``jobs/`` and the teacher script: what the jobs run, nothing else."""
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as t:
        extra = [ROOT / "scripts" / "teacher_gen.py", ROOT / "requirements.txt", ROOT / "pyproject.toml"]
        for f in sorted([*(ROOT / "birds").rglob("*.py"), *(ROOT / "jobs").glob("*.py"), *extra]):
            if "__pycache__" not in f.parts:
                t.add(f, arcname=str(f.relative_to(ROOT)))
    return buf.getvalue()


def cmd_hf_pull(a):
    """The adapter now in production and the offline benchmark, from the private Hugging Face repos."""
    dest = Path(a.dest)
    auth = {"Authorization": "Bearer " + (os.environ.get("HF_TOKEN") or ovh.PLACEHOLDER)}
    wanted = [(f"{HF}/api/models/{a.model_repo}/tree/main/adapter", f"{HF}/{a.model_repo}/resolve/main/", "old-adapter"),
              (None, f"{HF}/datasets/{a.bench_repo}/resolve/main/", "bench")]  # fmt: skip
    for tree, base, sub in wanted:
        if tree:
            st, _, raw = ovh.http("GET", tree, auth)
            if st != 200:
                raise SystemExit(f"HF tree {a.model_repo}: HTTP {st}")
            files = [x["path"] for x in json.loads(raw) if x["type"] == "file"]
        else:
            files = ["bench.jsonl", "bench_stats.json"]
        for p in files:
            out = dest / sub / Path(p).name
            out.parent.mkdir(parents=True, exist_ok=True)
            st, _, raw = ovh.http("GET", base + p, auth, timeout=1800)
            if st != 200:
                raise SystemExit(f"HF {p}: HTTP {st}")
            out.write_bytes(raw)
            print(f"{out} ({len(raw) // 1024} KiB)")


MIRROR_SKIP = (".gitattributes", "README.md")


def mirror_plan(tree: list[dict], include: list[str], have: dict[str, int], prefix: str) -> list[tuple[str, int, bool]]:
    """``(path, size, already there)`` for the files of a registry tree worth copying: by default the files at the
    root of the repository (a full checkpoint: config, tokenizer, weights), without the adapter folders beside it.
    ``have``: what the bucket holds under ``prefix`` (key → size); same size = already copied."""
    import fnmatch

    out = []
    for x in tree:
        path = x.get("path") or ""
        if x.get("type") != "file" or path in MIRROR_SKIP:
            continue
        if not (any(fnmatch.fnmatch(path, g) for g in include) if include else "/" not in path):
            continue
        size = int((x.get("lfs") or {}).get("size") or x.get("size") or 0)
        out.append((path, size, have.get(prefix + path) == size))
    return out


def cmd_hf_mirror(a):
    """Copy a full checkpoint from the Hugging Face registry into Object Storage, file by file, in a stream (nothing
    on this disk, one part in memory). The Hugging Face token stays on this side: it is sent to huggingface.co only
    (never to the CDN the download is redirected to, never to OVHcloud). Run again to resume: a file already in the
    bucket with the same size is skipped."""
    prefix = a.prefix.strip("/") + "/"
    auth = {"Authorization": "Bearer " + (os.environ.get("HF_TOKEN") or ovh.PLACEHOLDER)}
    st, _, raw = ovh.http("GET", f"{HF}/api/models/{a.repo}/tree/{a.revision}?recursive=true", auth)
    if st != 200:
        raise ovh.OvhError(f"Hugging Face, arborescence de {a.repo} : HTTP {st}"
                           + (" (jeton absent ou sans droit de lecture sur ce dépôt)" if st in (401, 403, 404) else ""))  # fmt: skip
    store = s3(a)
    have = {} if a.dry_run else dict(store.list(a.bucket, prefix))
    plan = mirror_plan(json.loads(raw), a.include or [], have, prefix)
    if not any(p.endswith("config.json") for p, _, _ in plan) or not any(p.endswith(".safetensors") for p, _, _ in plan):
        raise ovh.OvhError(f"{a.repo}@{a.revision} : pas de checkpoint complet à cet endroit (config.json et "
                           f".safetensors attendus ; fichiers retenus : {[p for p, _, _ in plan][:8]})")  # fmt: skip
    total = sum(sz for _, sz, _ in plan)
    print(f"{a.repo}@{a.revision} → s3://{a.bucket}/{prefix} : {len(plan)} fichiers, {total / 2**30:.2f} Gio")
    if not a.dry_run:
        store.ensure_bucket(a.bucket)
    for path, size, there in plan:
        if there:
            print(f"  = {path} (déjà copié)")
            continue
        if a.dry_run:
            print(f"  + {path} ({size / 2**20:.1f} Mio)")
            continue
        t0 = time.time()
        st, _, body = ovh.open_stream(f"{HF}/{a.repo}/resolve/{a.revision}/{path}", auth, timeout=300)
        if st != 200:
            raise ovh.OvhError(f"Hugging Face {path} : HTTP {st}")
        try:
            store.put_stream(a.bucket, prefix + path, body.read, size, part_mb=a.part_mb)
        finally:
            body.close()
        print(f"  + {path} ({size / 2**20:.1f} Mio, {time.time() - t0:.0f} s)", flush=True)
    print(f"servir : ovh_deploy.py create --model-prefix {prefix} --bucket {a.bucket} --hours 3")


def bench_gate_check(mix: Path, assets: Path | None) -> None:
    """The deploy-gate bench shipped with a mix must be the one the mix was contamination-gated against
    (``build_mix_v2.py --bench``): a training set that copies its own bench makes the gate meaningless."""
    bench = assets / "bench" / "bench.jsonl" if assets else None
    if not bench or not bench.exists():
        return
    sha = hashlib.sha256(bench.read_bytes()).hexdigest()
    man = mix / "manifest.json"
    gated = json.loads(man.read_text("utf-8")).get("eval_index", {}).get("bench") or [] if man.exists() else []
    if sha not in {x.get("sha256") for x in gated}:
        raise SystemExit(f"{bench} n'est pas dans la garde de contamination de {mix} : reconstruire le mélange avec "
                         f"build_mix_v2.py --bench {bench}")  # fmt: skip


def cmd_upload_data(a):
    bench_gate_check(Path(a.mix), Path(a.assets) if a.assets else None)
    st = s3(a)
    tar = code_tarball()
    print(f"code.tar.gz {len(tar) // 1024} KiB")
    st.put(DATA_BUCKET, DATA_PREFIX + "code.tar.gz", tar)
    mix = Path(a.mix)
    for name in ("eval.jsonl", "manifest.json"):
        if (mix / name).exists():
            st.put_file(DATA_BUCKET, DATA_PREFIX + "mix/" + name, mix / name)
    train = mix / "train.jsonl"
    if train.exists():
        gz = Path(a.tmp) / "train.jsonl.gz"
        gz.parent.mkdir(parents=True, exist_ok=True)
        with train.open("rb") as fi, gzip.open(gz, "wb", compresslevel=6) as fo:
            shutil.copyfileobj(fi, fo, 1 << 24)
        print(f"train.jsonl {train.stat().st_size >> 20} MiB → gzip {gz.stat().st_size >> 20} MiB")
        st.put_file(DATA_BUCKET, DATA_PREFIX + "mix/train.jsonl.gz", gz)
        gz.unlink()
    assets = Path(a.assets) if a.assets else None
    if assets:
        for sub in ("old-adapter", "bench"):
            for f in sorted((assets / sub).glob("*")):
                st.put_file(DATA_BUCKET, f"{DATA_PREFIX}{sub}/{f.name}", f)
                print("uploaded", f"{sub}/{f.name}")
    if not a.dry_run:
        print(json.dumps({k: s for k, s in st.list(DATA_BUCKET, DATA_PREFIX)}, indent=1))


# ------------------------------------------------------------------ jobs
def volumes(run: str) -> list[dict]:
    return [ovh.volume(DATA_BUCKET, "/workspace/data", "RO", DATASTORE, DATA_PREFIX, cache=True),
            ovh.volume(OUT_BUCKET, "/workspace/output", "RW", DATASTORE, f"runs/{run}/")]  # fmt: skip


def train_command(job_args: list[str]) -> list[str]:
    inner = ("set -euo pipefail; " + PIP + "; mkdir -p /tmp/code && tar xzf /workspace/data/code.tar.gz -C /tmp/code"
             " && cd /tmp/code && python jobs/ovh_job.py " + " ".join(job_args))  # fmt: skip
    return ["bash", "-lc", inner]


def cmd_smoke(a):
    """A short real run: 30 steps on 3 000 examples, a 40-item bench, no merge. Measures tokens/s for ``train``."""
    run = a.run or time.strftime("smoke-%Y%m%d-%H%M")
    args = ["--max-steps", "30", "--max-examples", "3000", "--eval-steps", "15", "--bench-limit", "40",
            "--merge", "never"]  # fmt: skip
    spec = ovh.job_spec(f"bird-s-{run}", IMAGE, train_command(args), a.flavor, 1, int(a.minutes * 60),
                        volumes(run), labels={"run": run, "kind": "smoke"})  # fmt: skip
    submit(a, spec, "smoke", 1)
    print(f"suivi : scripts/ovh_pipeline.py logs <JOB_ID> ; résultats : fetch --run {run}")


def plan_epochs(hours: float, tps: float, dataset_tokens: float, max_epochs: float) -> tuple[float, float]:
    """(epochs, training minutes) that fit ``hours`` of job minus the bench/merge reserve."""
    minutes = max(10.0, hours * 60 - RESERVE_MIN)
    fit = minutes * 60 * tps / max(dataset_tokens, 1)
    return round(min(max_epochs, fit), 3), round(minutes, 1)


def cmd_train(a):
    run = a.run or time.strftime("v2-%Y%m%d-%H%M")
    tokens = a.dataset_tokens
    if not tokens and a.manifest and Path(a.manifest).exists():
        tokens = json.loads(Path(a.manifest).read_text("utf-8"))["totals"]["train_tokens"]
    if not tokens:
        raise SystemExit("--dataset-tokens or --manifest (docs/data/mix_v2/manifest.json) is needed to plan epochs")
    epochs, minutes = plan_epochs(a.hours, a.tokens_per_s, tokens, a.max_epochs)
    print(f"[plan] {tokens / 1e6:.0f} M tokens/epoch à {a.tokens_per_s:.0f} tok/s → {epochs} epoch(s) en "
          f"{minutes / 60:.1f} h d'entraînement (+ {RESERVE_MIN} min bench et fusion)")  # fmt: skip
    args = ["--epochs", str(epochs), "--time-budget", str(minutes), "--merge", a.merge,
            "--bench-limit", str(a.bench_limit)] + (["--gguf"] if a.gguf else [])  # fmt: skip
    spec = ovh.job_spec(f"bird-s-{run}", IMAGE, train_command(args), a.flavor, 1, int(a.hours * 3600),
                        volumes(run), labels={"run": run, "kind": "train"})  # fmt: skip
    submit(a, spec, "train", 1)
    print(f"suivi : logs <JOB_ID> ; points de reprise : sync <JOB_ID> ; résultats : fetch --run {run}")


def cmd_teacher(a):
    """Teacher generation as a CPU job next to OVHcloud AI Endpoints (scripts/teacher_gen.py inside)."""
    sys.path.insert(0, str(ROOT / "scripts"))
    import teacher_gen  # noqa: PLC0415

    mod = teacher_gen.load_family(a.family)
    specs = [s for n, s in mod.SPECS.items() if not a.spec or n in a.spec]
    n_calls = sum((a.n or s.target) for s in specs) * 1.6  # ~35 % rejected by the validators
    teacher = a.teacher or mod.DEFAULT_TEACHER
    model = mod.TEACHERS[teacher]["endpoint_model"]
    pin, pout = ovh.ENDPOINT_PRICES_SNAPSHOT.get(model, (0.6, 3.6))
    tokens_cost = round(n_calls * (a.prompt_tokens * pin + max(s.max_tokens for s in specs) * pout) / 1e6, 2)
    run = a.run or time.strftime(f"teacher-{a.family}-%Y%m%d-%H%M")
    inner = ("set -euo pipefail; mkdir -p /tmp/code && tar xzf /workspace/data/code.tar.gz -C /tmp/code && "
             "cd /tmp/code && pip install -q --no-cache-dir -r requirements.txt && "
             f"python scripts/teacher_gen.py --family {a.family} --teacher {teacher} --n {a.n} --seed {a.seed} "
             "--workers 16 --out /workspace/output " + " ".join(f"--spec {s}" for s in a.spec or []))  # fmt: skip
    env = {"OVH_AI_ENDPOINTS_TOKEN": os.environ.get("OVH_AI_ENDPOINTS_TOKEN", "")}
    if not a.dry_run and not env["OVH_AI_ENDPOINTS_TOKEN"]:
        raise SystemExit("OVH_AI_ENDPOINTS_TOKEN is not set (AI Endpoints API key, docs/OVH.md)")
    spec = ovh.job_spec(f"bird-{run}", TEACHER_IMAGE, ["bash", "-lc", inner], "ai1-1-cpu", 4, int(a.hours * 3600),
                        volumes(run), env=env, labels={"run": run, "kind": "teacher"})  # fmt: skip
    print(f"[teacher] {model} : ~{n_calls:.0f} appels, coût tokens estimé {tokens_cost:.2f} € "
          f"({pin} / {pout} € par M tokens)")  # fmt: skip
    submit(a, spec, "teacher", 4, extra_cost=tokens_cost)


def cmd_status(a):
    job = client(a).call("GET", f"ai/job/{a.job}")
    s = (job or {}).get("status") or {}
    print(json.dumps({k: s.get(k) for k in ("state", "queuedAt", "startedAt", "stoppedAt", "duration", "exitCode",
                                            "monitoringUrl", "timeoutAt")}, ensure_ascii=False, indent=1))  # fmt: skip


def cmd_logs(a):
    seen = 0
    while True:
        raw = client(a).call("GET", f"ai/job/{a.job}/log")
        text = raw.get("logs", "") if isinstance(raw, dict) else str(raw or "")
        print(ovh.redact(text[seen:]), end="", flush=True)
        seen = len(text)
        if not a.follow or a.dry_run:
            return
        st = ((client(a).call("GET", f"ai/job/{a.job}") or {}).get("status") or {}).get("state")
        if st in ("DONE", "FAILED", "ERROR", "TIMEOUT", "INTERRUPTED", "SYNC_FAILED"):
            print(f"\n[{st}]")
            return
        time.sleep(30)


def cmd_sync(a):
    """Push the running job's read-write volume to the bucket now (mid-run checkpoints)."""
    client(a).call("POST", f"ai/job/{a.job}/datasync", {"direction": "push", "manual": True})


def cmd_stop(a):
    client(a).call("PUT", f"ai/job/{a.job}/kill")


def cmd_list(a):
    for j in client(a).call("GET", "ai/job") or []:
        s = j.get("status") or {}
        print(j.get("id"), j["spec"].get("name"), s.get("state"), s.get("duration"))


def cmd_fetch(a):
    st, dest = s3(a), Path(a.dest)
    prefix = f"runs/{a.run}/"
    items = st.list(OUT_BUCKET, prefix)
    want = [(k, n) for k, n in items if a.merged or "/merged/" not in k and "/gguf/" not in k]
    free = shutil.disk_usage(dest.parent if dest.parent.exists() else Path(".")).free
    need = sum(n for _, n in want)
    if need > free * 0.9:
        raise SystemExit(f"{need >> 20} MiB to fetch, {free >> 20} MiB free: fetch without --merged")
    for k, n in want:
        out = dest / k[len(prefix):]
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(st.get(OUT_BUCKET, k))
        print(f"{out} ({n >> 10} KiB)")


def cmd_push_hf(a):
    """Upload a fetched folder to a private Hugging Face repo (needs huggingface_hub: ``uv run --with
    huggingface_hub``). In the Claude session the proxy injects the token: the placeholder is sent."""
    try:
        from huggingface_hub import HfApi  # noqa: PLC0415
    except ImportError:
        raise SystemExit("huggingface_hub missing: uv run --no-project --with huggingface_hub python "
                         "scripts/ovh_pipeline.py push-hf ...") from None  # fmt: skip
    api = HfApi(token=os.environ.get("HF_TOKEN") or ovh.PLACEHOLDER)
    if a.dry_run:
        print(json.dumps({"repo": a.repo, "path_in_repo": a.path_in_repo, "revision": a.revision,
                          "files": sorted(str(p.relative_to(a.src)) for p in Path(a.src).rglob("*") if p.is_file())}))
        return
    api.create_repo(a.repo, repo_type=a.repo_type, private=True, exist_ok=True)
    api.upload_folder(folder_path=a.src, repo_id=a.repo, repo_type=a.repo_type, path_in_repo=a.path_in_repo.strip("./") or None,
                      revision=a.revision, commit_message=a.message)  # fmt: skip
    print(f"pushed {a.src} → {a.repo}/{a.path_in_repo}")


def cmd_ledger(a):
    led = ledger()
    for e in led.entries():
        print(json.dumps(e, ensure_ascii=False))
    print(f"engagé (pire cas) : {led.committed():.2f} € / plafond {a.budget_eur:.2f} €")


def parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)

    def add(name, fn):
        p = sub.add_parser(name)
        p.set_defaults(fn=fn)
        p.add_argument("--dry-run", action="store_true", help="print the requests (secrets redacted), send nothing")
        p.add_argument("--budget-eur", type=float, default=BUDGET)
        return p

    add("auth-check", cmd_auth_check)
    add("prices", cmd_prices)
    p = add("s3-creds", cmd_s3_creds)
    p.add_argument("--force", action="store_true")
    p = add("hf-pull", cmd_hf_pull)
    p.add_argument("--dest", required=True)
    p.add_argument("--model-repo", default="adubrou/Bird-S-4B")
    p.add_argument("--bench-repo", default="adubrou/birds-bench")
    p = add("hf-mirror", cmd_hf_mirror)
    p.add_argument("--repo", default="adubrou/Bird-S-4B")
    p.add_argument("--revision", default="main")
    p.add_argument("--bucket", default=DATA_BUCKET)
    p.add_argument("--prefix", default="models/bird-s-4b")
    p.add_argument("--include", action="append", help="glob on the repository path (default: files at the root)")
    p.add_argument("--part-mb", type=int, default=64)
    p = add("upload-data", cmd_upload_data)
    p.add_argument("--mix", required=True)
    p.add_argument("--assets", default="", help="folder from hf-pull (old-adapter/, bench/)")
    p.add_argument("--tmp", default="/tmp/bird-upload")
    p = add("smoke", cmd_smoke)
    p.add_argument("--flavor", default="h100-1-gpu")
    p.add_argument("--minutes", type=float, default=45)
    p.add_argument("--run", default="")
    p = add("train", cmd_train)
    p.add_argument("--flavor", default="h100-1-gpu")
    p.add_argument("--hours", type=float, required=True, help="job timeout = hard cost cap")
    p.add_argument("--tokens-per-s", type=float, default=3000, help="measured by smoke (history.json)")
    p.add_argument("--dataset-tokens", type=float, default=0)
    p.add_argument("--manifest", default=str(ROOT / "docs" / "data" / "mix_v2" / "manifest.json"))
    p.add_argument("--max-epochs", type=float, default=2.0)
    p.add_argument("--bench-limit", type=int, default=800)
    p.add_argument("--merge", choices=["gate", "always", "never"], default="gate")
    p.add_argument("--gguf", action="store_true")
    p.add_argument("--run", default="")
    p = add("teacher", cmd_teacher)
    p.add_argument("--family", required=True)
    p.add_argument("--spec", action="append")
    p.add_argument("--teacher", default=None)
    p.add_argument("--n", type=int, default=0)
    p.add_argument("--seed", type=int, default=0)
    p.add_argument("--hours", type=float, default=6)
    p.add_argument("--prompt-tokens", type=int, default=1500)
    p.add_argument("--run", default="")
    for name, fn in (("status", cmd_status), ("logs", cmd_logs), ("sync", cmd_sync), ("stop", cmd_stop)):
        p = add(name, fn)
        p.add_argument("job")
        if name == "logs":
            p.add_argument("--follow", action="store_true")
    add("list", cmd_list)
    p = add("fetch", cmd_fetch)
    p.add_argument("--run", required=True)
    p.add_argument("--dest", required=True)
    p.add_argument("--merged", action="store_true", help="also the merged checkpoint (~9 GB) and GGUF")
    p = add("push-hf", cmd_push_hf)
    p.add_argument("--src", required=True)
    p.add_argument("--repo", default="adubrou/Bird-S-4B")
    p.add_argument("--repo-type", default="model")
    p.add_argument("--path-in-repo", default="v2/adapter")
    p.add_argument("--revision", default="main")
    p.add_argument("--message", default="Bird S 4B v2 (OVHcloud retrain)")
    add("ledger", cmd_ledger)
    return ap


def main(argv=None) -> int:
    a = parser().parse_args(argv)
    try:
        a.fn(a)
    except ovh.OvhError as e:
        print(f"erreur : {e}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
