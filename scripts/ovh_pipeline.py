"""Bird S retrain on OVHcloud: data upload, smoke test, training, teacher generation, status, fetch, push to HF.

    .venv/bin/python scripts/ovh_pipeline.py auth-check                     # read-only: project, GPU quota, flavors
    .venv/bin/python scripts/ovh_pipeline.py prices                         # live AI Training prices (€/h excl. VAT)
    .venv/bin/python scripts/ovh_pipeline.py s3-creds                       # S3 user + keys (0600) + job datastore
    .venv/bin/python scripts/ovh_pipeline.py hf-pull --dest DIR             # old adapter + bench from Hugging Face
    .venv/bin/python scripts/ovh_pipeline.py upload-data --mix DIR --assets DIR [--dpo DIR] [--baseline FILE]
    .venv/bin/python scripts/ovh_pipeline.py upload-model --src DIR          # a full checkpoint, for ``bench``
    .venv/bin/python scripts/ovh_pipeline.py smoke  [--dry-run]             # ~45 min H100, measures tokens/s
    .venv/bin/python scripts/ovh_pipeline.py bench  [--dry-run]             # the offline bench of a full checkpoint
    .venv/bin/python scripts/ovh_pipeline.py train  --hours 20 [--dry-run]  # the big run, budget-guarded
    .venv/bin/python scripts/ovh_pipeline.py dpo --sft-run NAME --hours 4 [--dry-run]   # preferences on that SFT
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
Every command takes ``--prefix`` (default ``BIRD_OVH_DATA_PREFIX`` or ``v2/``): the folder of ``bird-data`` a data
set lives in; ``upload-data`` refuses to overwrite an object already there (``--replace`` to allow it).
Procedure and budget: docs/OVH.md ; the v3 retrain: docs/RETRAIN_V3.md.
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import io
import json
import os
import shlex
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
DATA_PREFIX = os.environ.get("BIRD_OVH_DATA_PREFIX") or "v2/"
IMAGE = "pytorch/pytorch:2.14.1-cuda12.6-cudnn9-devel"  # Docker Hub, 30/09/2026
PIP = ("pip install -q --no-cache-dir 'transformers>=5.2,<6' 'peft>=0.17' accelerate flash-linear-attention "
       "jsonschema safetensors huggingface_hub hf_xet")  # fmt: skip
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
    cost = round(ovh.job_cost(price, count, spec["timeout"], spec["resources"]["flavor"]) + extra_cost, 2)
    led = ledger()
    print(f"[budget] {spec['resources']['flavor']} × {count} à {price:.2f} €/h l'unité de gabarit ({src}), timeout "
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
def cmd_auth_check(a):
    c = client(a)
    proj = c.call("GET", "") if c.auth.mode != "token" else {"project_id": PROJECT}
    quota = c.call("GET", "ai/capabilities/quota") if c.auth.mode != "token" else None
    print(json.dumps({"mode": c.auth.mode, "project": (proj or {}).get("project_id"), "status": (proj or {}).get("status"),
                      "ai_quota": quota}, ensure_ascii=False))  # fmt: skip
    if quota and not (quota.get("resources") or {}).get("GPU"):
        print("ATTENTION : quota GPU = 0 pour AI Training. Demander au support OVHcloud d'ouvrir des GPU (H100) "
              "sur ce projet avant smoke/train (docs/OVH.md).")  # fmt: skip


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


def upload_plan(a) -> list[tuple[str, Path]]:
    """(key under the prefix, local file) for everything ``upload-data`` sends besides the code and the train set."""
    plan: list[tuple[str, Path]] = []
    mix = Path(a.mix) if a.mix else None
    for name in ("eval.jsonl", "eval_templates.jsonl", "manifest.json"):
        if mix and (mix / name).exists():
            plan.append((f"{getattr(a, 'data_dir', 'mix')}/" + name, mix / name))
    assets = Path(a.assets) if a.assets else None
    for sub in ("old-adapter", "bench"):
        plan += [(f"{sub}/{f.name}", f) for f in (sorted((assets / sub).glob("*")) if assets else []) if f.is_file()]
    if a.dpo:
        for name in ("pairs_train.jsonl", "pairs_dev.jsonl", "manifest.json"):
            if (Path(a.dpo) / name).exists():
                plan.append(("dpo/" + name, Path(a.dpo) / name))
            elif name != "manifest.json":
                raise SystemExit(f"{a.dpo}: no {name}")
    if a.baseline:
        plan.append(("baseline/bench_old.json", Path(a.baseline)))
    return plan


def refuse_overwrite(st, prefix: str, keys: list[str], replace: bool) -> None:
    """A data set under a prefix is what a past run read: never replaced silently (the code archive excepted)."""
    there = {k for k, _ in st.list(DATA_BUCKET, prefix)}
    hit = sorted(prefix + k for k in keys if prefix + k in there)
    if hit and not replace:
        raise SystemExit(f"déjà dans {DATA_BUCKET} : {', '.join(hit[:6])}{' …' if len(hit) > 6 else ''} ; choisir un autre "
                         "--prefix, ou --replace pour écraser")  # fmt: skip


def cmd_upload_data(a):
    mix = Path(a.mix) if a.mix else None
    if mix:
        bench_gate_check(mix, Path(a.assets) if a.assets else None)
    st = s3(a)
    plan = upload_plan(a)
    train = mix / "train.jsonl" if mix else None
    gz_key = f"{a.data_dir}/train.jsonl.gz"
    keys = [k for k, _ in plan] + ([gz_key] if train and train.exists() else [])
    refuse_overwrite(st, a.prefix, keys, a.replace)
    tar = code_tarball()
    print(f"code.tar.gz {len(tar) // 1024} KiB")
    st.put(DATA_BUCKET, a.prefix + "code.tar.gz", tar)
    for key, f in plan:
        st.put_file(DATA_BUCKET, a.prefix + key, f)
        print("uploaded", key)
    if train and train.exists():
        gz = Path(a.tmp) / "train.jsonl.gz"
        gz.parent.mkdir(parents=True, exist_ok=True)
        with train.open("rb") as fi, gzip.open(gz, "wb", compresslevel=6) as fo:
            shutil.copyfileobj(fi, fo, 1 << 24)
        print(f"train.jsonl {train.stat().st_size >> 20} MiB → gzip {gz.stat().st_size >> 20} MiB")
        st.put_file(DATA_BUCKET, a.prefix + gz_key, gz)
        gz.unlink()
    if not a.dry_run:
        print(json.dumps({k: s for k, s in st.list(DATA_BUCKET, a.prefix)}, indent=1))


def cmd_upload_model(a):
    """A full checkpoint (the model now in production, fetched from Hugging Face on this machine) under
    ``<prefix>models/<name>/``: what ``bench`` loads, so the gate's baseline is measured on the very weights served."""
    st, src = s3(a), Path(a.src)
    files = sorted(f for f in src.iterdir() if f.is_file() and not f.name.startswith("."))
    if not any(f.name == "config.json" for f in files) or not any(f.suffix == ".safetensors" for f in files):
        raise SystemExit(f"{src}: not a checkpoint (config.json and *.safetensors expected)")
    base = f"{a.prefix}models/{a.name}/"
    there = dict(st.list(DATA_BUCKET, base))
    for f in files:
        if there.get(base + f.name) == f.stat().st_size and not a.replace:
            print("already there", f.name)
            continue
        st.put_file(DATA_BUCKET, base + f.name, f)
        print("uploaded", f.name, f.stat().st_size >> 20, "MiB")


# ------------------------------------------------------------------ jobs
def volumes(run: str, prefix: str = "", sft_run: str = "") -> list[dict]:
    """Data (read-only, cached), this run's output folder, and for the preference stage the SFT run it starts from."""
    vols = [ovh.volume(DATA_BUCKET, "/workspace/data", "RO", DATASTORE, prefix or DATA_PREFIX, cache=True),
            ovh.volume(OUT_BUCKET, "/workspace/output", "RW", DATASTORE, f"runs/{run}/")]  # fmt: skip
    if sft_run:
        vols.append(ovh.volume(OUT_BUCKET, "/workspace/sft", "RO", DATASTORE, f"runs/{sft_run}/", cache=True))
    return vols


# after pip: the image's own torch still sees the cards, and the libraries the jobs import are there
PREFLIGHT = ("python -c \"import torch, transformers, peft; print('torch', torch.__version__, 'transformers', "
             "transformers.__version__, 'peft', peft.__version__, 'cards', torch.cuda.device_count()); "
             "assert torch.cuda.is_available(), 'no CUDA device'\"")  # fmt: skip


def job_command(script: str, job_args: list[str], then: str = "", need: tuple[str, ...] = ()) -> list[str]:
    """The job's shell line. It fails in its first seconds, before any download, when an input file is missing
    (``need``, paths under /workspace), then right after pip when torch lost its cards."""
    files = " ".join(("/workspace/data/code.tar.gz", *need))
    inner = ("set -euo pipefail; export HOME=/tmp PATH=/tmp/.local/bin:$PATH PIP_BREAK_SYSTEM_PACKAGES=1; "
             f"for f in {files}; do test -e \"$f\" || {{ echo \"missing input: $f\"; exit 2; }}; done; "
             "nvidia-smi --query-gpu=name,memory.total --format=csv,noheader; "
             + PIP + "; " + PREFLIGHT + "; mkdir -p /tmp/code && tar xzf /workspace/data/code.tar.gz -C /tmp/code"
             f" && cd /tmp/code && python {script} " + " ".join(job_args) + then)  # fmt: skip
    return ["bash", "-lc", inner]


def train_command(job_args: list[str], data_dir: str = "mix") -> list[str]:
    need = [f"/workspace/data/{data_dir}/train.jsonl.gz", "/workspace/data/bench/bench.jsonl"]
    for flag in ("--old-model", "--baseline"):
        if flag in job_args:
            v = job_args[job_args.index(flag) + 1]
            need.append(v + "/config.json" if flag == "--old-model" else v)
    return job_command("jobs/ovh_job.py", job_args, need=tuple(need))


def _without(args: list[str], flag: str) -> list[str]:
    """``args`` minus ``flag`` and its value."""
    out, skip = [], False
    for x in args:
        if skip:
            skip = False
        elif x == flag:
            skip = True
        else:
            out.append(x)
    return out


def recipe_args(a) -> list[str]:
    """The SFT recipe flags given on the command line, passed to jobs/ovh_job.py (its defaults otherwise)."""
    out: list[str] = []
    for flag in ("max_len", "batch_tokens", "grad_accum", "lr", "warmup", "lora_r", "lora_alpha", "eval_steps"):
        v = getattr(a, flag, None)
        if v is not None:
            out += ["--" + flag.replace("_", "-"), str(v)]
    if getattr(a, "no_grad_checkpointing", False):
        out.append("--no-grad-checkpointing")
    if getattr(a, "baseline", False):
        out += ["--baseline", "/workspace/data/baseline/bench_old.json"]
    if getattr(a, "old_model", ""):
        out += ["--old-model", f"/workspace/data/{a.old_model.strip('/')}"]
    if getattr(a, "gpus", 0):
        out += ["--gpus", str(a.gpus)]
    if getattr(a, "base_model", ""):
        m = a.base_model
        out += ["--model", f"/workspace/data/{m.strip('/')}" if m.startswith("models/") else m]
    if getattr(a, "data_dir", "mix") != "mix":
        out += ["--data", f"/workspace/data/{a.data_dir.strip('/')}"]
    if getattr(a, "log_steps", None):
        out += ["--log-steps", str(a.log_steps)]
    if getattr(a, "min_max_len", 0):
        out += ["--min-max-len", str(a.min_max_len)]
    if getattr(a, "priority_sources", ""):
        out += ["--priority-sources", a.priority_sources, "--priority-span", str(a.priority_span)]
    if getattr(a, "bench_minutes", 0):
        out += ["--bench-minutes", str(a.bench_minutes)]
    if getattr(a, "skip_bench", False):
        out.append("--skip-bench")
    return out + base_args(a, model=False)


def base_args(a, model: bool = True) -> list[str]:
    """What depends on the base model (the same flags for jobs/ovh_job.py, bird_job.py and bird_dpo.py): where the
    tokenizer comes from, the model class, the LoRA targets, whether the repository's own code may run."""
    out: list[str] = []
    m = getattr(a, "base_model", "")
    if model and m:
        out += ["--model", f"/workspace/data/{m.strip('/')}" if m.startswith("models/") else m]
    t = getattr(a, "tokenizer", "")
    if t:
        out += ["--tokenizer", f"/workspace/data/{t.strip('/')}" if t.startswith("models/") else t]
    if getattr(a, "model_class", ""):
        out += ["--model-class", a.model_class]
    if getattr(a, "lora_targets", ""):
        out += ["--lora-targets", a.lora_targets]
    if getattr(a, "lora_exclude", ""):
        out += ["--lora-exclude", shlex.quote(a.lora_exclude)]
    if getattr(a, "cpu_modules", ""):
        out += ["--cpu-modules", a.cpu_modules]
    if getattr(a, "trust_remote_code", False):
        out.append("--trust-remote-code")
    return out


def run_name(a, kind: str) -> str:
    return a.run or time.strftime(f"{a.prefix.strip('/').replace('/', '-')}-{kind}-%Y%m%d-%H%M")


def cmd_smoke(a):
    """A short real run: 30 steps on 3 000 examples, a 40-item bench, no merge. Measures tokens/s for ``train``."""
    run = run_name(a, "smoke")
    args = ["--max-steps", str(a.steps), "--max-examples", "3000", "--eval-steps", str(max(1, a.steps // 2)),
            "--bench-limit", "40", "--merge", "never"] + _without(recipe_args(a), "--eval-steps")  # fmt: skip
    spec = ovh.job_spec(f"bird-s-{run}", IMAGE, train_command(args), a.flavor, ovh.flavor_gpus(a.flavor), int(a.minutes * 60),
                        volumes(run, a.prefix), labels={"run": run, "kind": "smoke"})  # fmt: skip
    submit(a, spec, "smoke", ovh.flavor_gpus(a.flavor))
    print(f"suivi : scripts/ovh_pipeline.py logs <JOB_ID> ; résultats : fetch --run {run}")


def plan_epochs(hours: float, tps: float, dataset_tokens: float, max_epochs: float,
                reserve: float = RESERVE_MIN) -> tuple[float, float]:  # fmt: skip
    """(epochs, training minutes) that fit ``hours`` of job minus the bench/merge reserve."""
    minutes = max(10.0, hours * 60 - reserve)
    fit = minutes * 60 * tps / max(dataset_tokens, 1)
    return round(min(max_epochs, fit), 3), round(minutes, 1)


def cmd_train(a):
    run = run_name(a, "sft")
    tokens, head = a.dataset_tokens, 0
    if not tokens and a.manifest and Path(a.manifest).exists():
        man = json.loads(Path(a.manifest).read_text("utf-8"))
        tokens = man["totals"]["train_tokens"]
        if a.base_fraction < 1:  # a v3 mix: every added record, then this share of the (shuffled) base
            if "added" not in man or "base" not in man:
                raise SystemExit("--base-fraction needs a manifest of scripts/build_mix_v3.py (added, base)")
            head = man["added"]["records"] + int(man["base"]["records_kept"] * a.base_fraction)
            tokens = man["added"]["tokens"] + man["base"]["tokens"] * a.base_fraction
            print(f"[plan] {a.base_fraction:.0%} de la base : les {head} premiers enregistrements du fichier")
        cut = man.get("by_max_len")
        if cut and a.max_len and a.max_len < man.get("args", {}).get("max_len", 0):
            # a smaller --max-len drops the longer examples: the shares counted when the mix was built
            cap = max((int(c) for c in cut["added"] if int(c) <= a.max_len), default=0)
            if not cap:
                raise SystemExit(f"--max-len {a.max_len}: below the smallest length counted in the manifest")
            f = 1.0 if a.base_fraction >= 1 else a.base_fraction
            tokens = (man["added"]["tokens"] * cut["added"][str(cap)]["tokens"]
                      + man["base"]["tokens"] * f * cut["base_sample"][str(cap)]["tokens"])
            print(f"[plan] --max-len {a.max_len} : compte à {cap} tokens, "
                  f"{cut['base_sample'][str(cap)]['examples']:.1%} des exemples de la base gardés "
                  f"({cut['base_sample'][str(cap)]['tokens']:.1%} de ses tokens)")
    if not tokens:
        raise SystemExit("--dataset-tokens or --manifest (docs/data/mix_v2/manifest.json) is needed to plan epochs")
    epochs, minutes = plan_epochs(a.hours, a.tokens_per_s, tokens, a.max_epochs, a.reserve_min)
    need = tokens * epochs / max(minutes * 60, 1)
    print(f"[plan] {tokens / 1e6:.0f} M tokens/epoch à {a.tokens_per_s:.0f} tok/s → {epochs} epoch(s) en "
          f"{minutes / 60:.1f} h d'entraînement au plus (+ {a.reserve_min:.0f} min démarrage, bancs et fusion) ; "
          f"en dessous de {need:.0f} tok/s l'epoch ne finit pas (arrêt propre au budget de temps)")  # fmt: skip
    args = ["--epochs", str(epochs), "--time-budget", str(minutes), "--merge", a.merge,
            "--bench-limit", str(a.bench_limit)] + (["--gguf"] if a.gguf else []) + recipe_args(a)  # fmt: skip
    if head:
        args += ["--head-records", str(head)]
    spec = ovh.job_spec(f"bird-s-{run}", IMAGE, train_command(args, a.data_dir), a.flavor, ovh.flavor_gpus(a.flavor), int(a.hours * 3600),
                        volumes(run, a.prefix), labels={"run": run, "kind": "train"})  # fmt: skip
    submit(a, spec, "train", ovh.flavor_gpus(a.flavor))
    print(f"suivi : logs <JOB_ID> ; points de reprise : sync <JOB_ID> ; résultats : fetch --run {run}")


def cmd_bench(a):
    """The offline bench of a full checkpoint under ``<prefix>models/`` (``upload-model``), or of a public hub model
    with an adapter of the data folder: writes ``bench_<tag>.json`` in ``bird-out/runs/<run>/``. With the weights now
    in production, that report is the baseline of the gate (scripts/bench_gate.py)."""
    run = run_name(a, "bench")
    model = f"/workspace/data/{a.model}" if a.model.startswith("models/") else a.model
    args = ["bench", "--model", model, "--bench", "/workspace/data/bench/bench.jsonl", "--bench-limit",
            str(a.bench_limit), "--out", "/workspace/output", "--tag", a.tag] + base_args(a, model=False)  # fmt: skip
    if a.adapter:
        args += ["--adapter", f"/workspace/data/{a.adapter}"]
    spec = ovh.job_spec(f"bird-s-{run}", IMAGE, job_command("jobs/bird_job.py", args), a.flavor, ovh.flavor_gpus(a.flavor),
                        int(a.minutes * 60), volumes(run, a.prefix), labels={"run": run, "kind": "bench"})  # fmt: skip
    submit(a, spec, "bench", ovh.flavor_gpus(a.flavor))
    print(f"résultat : fetch --run {run} → bench_{a.tag}.json")


def cmd_dpo(a):
    """The preference stage (jobs/bird_dpo.py) on the adapter of an SFT run: pairs from ``<prefix>dpo/``, the SFT
    run's folder mounted read-only, the bench at the end and the gate of birds/gate.py against ``--baseline``
    (default: the SFT run's own ``bench_new.json``). The job exits 3 when the gate refuses; the full checkpoint
    (SFT then DPO stacked) is only merged after a pass."""
    run = run_name(a, "dpo")
    minutes = max(10.0, a.hours * 60 - a.reserve_min)
    baseline = "/workspace/data/baseline/bench_old.json" if a.baseline == "data" else f"/workspace/sft/{a.baseline}"
    args = ["--sft-adapter", f"/workspace/sft/{a.sft_adapter}", "--data", "/workspace/data/dpo", "--out",
            "/workspace/output", "--beta", str(a.beta), "--rpo-alpha", str(a.rpo_alpha), "--lr", str(a.lr),
            "--lora-r", str(a.lora_r), "--lora-alpha", str(a.lora_alpha), "--max-len", str(a.max_len),
            "--max-pairs", str(a.max_pairs), "--max-steps", str(a.max_steps), "--epochs", str(a.epochs),
            "--time-budget", str(round(minutes, 1)), "--bench", "/workspace/data/bench/bench.jsonl",
            "--bench-limit", str(a.bench_limit), "--baseline", baseline] + base_args(a)  # fmt: skip
    then = ""
    if a.merge:
        model = base_args(a)[1] if a.base_model else "Qwen/Qwen3.5-4B"
        then = (f" && FLUSH_WAIT=0 python jobs/merge_job.py --base {model} --adapter "
                f"/workspace/sft/{a.sft_adapter} --adapter /workspace/output/adapter-best --out /workspace/output/merged")
    spec = ovh.job_spec(f"bird-s-{run}", IMAGE, job_command("jobs/bird_dpo.py", args, then), a.flavor, ovh.flavor_gpus(a.flavor),
                        int(a.hours * 3600), volumes(run, a.prefix, a.sft_run), labels={"run": run, "kind": "dpo"})  # fmt: skip
    print(f"[plan] DPO sur runs/{a.sft_run}/{a.sft_adapter} : {minutes / 60:.1f} h d'entraînement au plus "
          f"(+ {a.reserve_min} min banc, porte et fusion)")  # fmt: skip
    submit(a, spec, "dpo", ovh.flavor_gpus(a.flavor))
    print(f"suivi : logs <JOB_ID> ; résultats : fetch --run {run} (gate.md, bench_dpo.json, adapter-best)")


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
    inner = ("set -euo pipefail; export HOME=/tmp PATH=/tmp/.local/bin:$PATH PIP_BREAK_SYSTEM_PACKAGES=1; mkdir -p /tmp/code && tar xzf /workspace/data/code.tar.gz -C /tmp/code && "
             "cd /tmp/code && pip install -q --no-cache-dir -r requirements.txt && "
             f"python scripts/teacher_gen.py --family {a.family} --teacher {teacher} --n {a.n} --seed {a.seed} "
             "--workers 16 --out /workspace/output " + " ".join(f"--spec {s}" for s in a.spec or []))  # fmt: skip
    env = {"OVH_AI_ENDPOINTS_TOKEN": os.environ.get("OVH_AI_ENDPOINTS_TOKEN", "")}
    if not a.dry_run and not env["OVH_AI_ENDPOINTS_TOKEN"]:
        raise SystemExit("OVH_AI_ENDPOINTS_TOKEN is not set (AI Endpoints API key, docs/OVH.md)")
    spec = ovh.job_spec(f"bird-{run}", TEACHER_IMAGE, ["bash", "-lc", inner], "ai1-1-cpu", 4, int(a.hours * 3600),
                        volumes(run, a.prefix), env=env, labels={"run": run, "kind": "teacher"})  # fmt: skip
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


FINAL_STATES = ("DONE", "FAILED", "ERROR", "TIMEOUT", "INTERRUPTED", "SYNC_FAILED")


def settle_entry(entry: dict, job: dict, price_h: float) -> dict | None:
    """The ledger line that replaces a finished job's worst case by what it can have cost at most: every started
    minute from its first PENDING (else QUEUED) state to its final one, at the flavor's price. None while the job
    is not over. The line's ``max_cost`` is the (negative) difference, so the guard's sum stays an upper bound."""
    import datetime as dt
    import math

    st = job.get("status") or {}
    if st.get("state") not in FINAL_STATES:
        return None
    hist = {h.get("state"): h.get("date") for h in reversed(st.get("history") or [])}  # first date of each state
    start = hist.get("PENDING") or hist.get("QUEUED")
    end = hist.get(st["state"]) or st.get("finalizedAt")
    if not start or not end:
        return None
    parse = lambda x: dt.datetime.fromisoformat(x.replace("Z", "+00:00"))  # noqa: E731
    minutes = max(1, math.ceil((parse(end) - parse(start)).total_seconds() / 60))
    flavor = entry.get("flavor", "")
    units = -(-int(entry.get("count") or ovh.flavor_gpus(flavor)) // ovh.flavor_gpus(flavor))
    actual = round(price_h / 60 * units * minutes, 2)
    return {"kind": "settle", "job": entry["job"], "flavor": flavor, "state": st["state"], "billed_minutes_max": minutes,
            "actual_max": actual, "reserved": entry.get("max_cost", 0),
            "max_cost": round(actual - entry.get("max_cost", 0), 2)}  # fmt: skip


def cmd_settle(a):
    """Finished jobs: their reservation (timeout + 15 min) is brought down to the minutes they really lasted.
    Read-only on OVHcloud (GET ai/job/<id>); the ledger is append-only: one « settle » line per job."""
    led = ledger()
    entries = led.entries()
    done = {e["job"] for e in entries if e.get("kind") == "settle"}
    c = client(a)
    for e in entries:
        if not e.get("job") or e.get("kind") == "settle" or e["job"] in done or e.get("dry_run"):
            continue
        line = settle_entry(e, c.call("GET", f"ai/job/{e['job']}"), e.get("price_h") or price_of(e["flavor"])[0])
        if line is None:
            print(f"{e['job']} : pas terminé, réservation gardée ({e.get('max_cost', 0):.2f} €)")
            continue
        print(json.dumps(line, ensure_ascii=False))
        if not a.dry_run:
            led.add(line)
    print(f"engagé après rapprochement : {ledger().committed():.2f} € / plafond {a.budget_eur:.2f} €")


def parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)

    def add(name, fn):
        p = sub.add_parser(name)
        p.set_defaults(fn=fn)
        p.add_argument("--dry-run", action="store_true", help="print the requests (secrets redacted), send nothing")
        p.add_argument("--budget-eur", type=float, default=BUDGET)
        p.add_argument("--prefix", default=DATA_PREFIX, help="folder of bird-data this data set lives in (v2/, v3/)")
        return p

    def base(p):
        p.add_argument("--tokenizer", default="", help="tokenizer + chat template when they are not the model's "
                       "own: a hub name, models/<name> under the prefix, or sub:<folder> of the model's repository")  # fmt: skip
        p.add_argument("--model-class", default="", choices=["", "causal", "image-text", "auto"])
        p.add_argument("--lora-targets", default="", help="comma-separated module names or all-linear "
                       "(default: the Qwen3.5 list of jobs/bird_job.py)")  # fmt: skip
        p.add_argument("--trust-remote-code", action="store_true", help="let the model repository's code run")
        p.add_argument("--lora-exclude", default="", help="regex of module names never adapted")
        p.add_argument("--cpu-modules", default="", help="dotted module names kept in RAM, off the card")

    def recipe(p):
        for flag, typ in (("max-len", int), ("batch-tokens", int), ("grad-accum", int), ("lr", float),
                          ("warmup", float), ("lora-r", int), ("lora-alpha", float), ("eval-steps", int)):  # fmt: skip
            p.add_argument("--" + flag, type=typ, default=None, help="jobs/ovh_job.py default when absent")
        p.add_argument("--no-grad-checkpointing", action="store_true", help="faster, far more GPU memory")
        p.add_argument("--old-model", default="", help="a full checkpoint under the prefix (models/bird-s-4b, "
                       "upload-model): benched in the job as the gate's « old » side")  # fmt: skip
        p.add_argument("--gpus", type=int, default=0, help="training processes, one per card (0: every card)")
        p.add_argument("--base-model", default="", help="weights the adapter is trained on: a hub name, or "
                       "models/<name> under the prefix (default: jobs/ovh_job.py's base)")  # fmt: skip
        p.add_argument("--data-dir", default="mix", help="folder of the prefix that holds train.jsonl.gz")
        base(p)
        p.add_argument("--log-steps", type=int, default=None)
        p.add_argument("--min-max-len", type=int, default=4096, help="the job stops before step 1 (exit 4) when "
                       "the cards hold no conversation of this length (0: never)")  # fmt: skip
        p.add_argument("--priority-sources", default="", help="record sources seen first, mixed with the rest "
                       "(the additions of a v3 mix), within --priority-span of the epoch")  # fmt: skip
        p.add_argument("--priority-span", type=float, default=0.4)
        p.add_argument("--bench-minutes", type=float, default=0, help="wall-clock cap of the bench phase")
        p.add_argument("--skip-bench", action="store_true", help="no generation bench in the job")
        p.add_argument("--reserve-min", type=float, default=RESERVE_MIN,
                       help="minutes of the timeout kept for start-up, the benches and the merge")  # fmt: skip
        p.add_argument("--baseline", action="store_true",
                       help="gate against <prefix>baseline/bench_old.json (upload-data --baseline) instead of "
                            "benching an old adapter")  # fmt: skip

    add("auth-check", cmd_auth_check)
    add("prices", cmd_prices)
    p = add("s3-creds", cmd_s3_creds)
    p.add_argument("--force", action="store_true")
    p = add("hf-pull", cmd_hf_pull)
    p.add_argument("--dest", required=True)
    p.add_argument("--model-repo", default="adubrou/Bird-S-4B")
    p.add_argument("--bench-repo", default="adubrou/birds-bench")
    p = add("upload-data", cmd_upload_data)
    p.add_argument("--mix", default="", help="folder of the mix (train.jsonl, eval.jsonl, manifest.json)")
    p.add_argument("--assets", default="", help="folder from hf-pull (old-adapter/, bench/)")
    p.add_argument("--dpo", default="", help="folder of the preference pairs (pairs_train.jsonl, pairs_dev.jsonl)")
    p.add_argument("--baseline", default="", help="bench report of the model in production (the gate's baseline)")
    p.add_argument("--replace", action="store_true", help="allow overwriting objects already under the prefix")
    p.add_argument("--data-dir", default="mix", help="folder of the prefix the mix goes to (mix, mix_b…)")
    p.add_argument("--tmp", default="/tmp/bird-upload")
    p = add("upload-model", cmd_upload_model)
    p.add_argument("--src", required=True)
    p.add_argument("--name", default="bird-s-4b")
    p.add_argument("--replace", action="store_true")
    p = add("smoke", cmd_smoke)
    p.add_argument("--flavor", default="h100-1-gpu")
    p.add_argument("--minutes", type=float, default=45)
    p.add_argument("--steps", type=int, default=30)
    p.add_argument("--run", default="")
    recipe(p)
    p = add("bench", cmd_bench)
    p.add_argument("--flavor", default="h100-1-gpu")
    p.add_argument("--minutes", type=float, default=60)
    p.add_argument("--model", default="models/bird-s-4b", help="folder under the prefix, or a public hub id")
    p.add_argument("--adapter", default="", help="adapter folder under the prefix (with a hub id as --model)")
    p.add_argument("--bench-limit", type=int, default=0)
    p.add_argument("--tag", default="old")
    p.add_argument("--run", default="")
    base(p)
    p = add("dpo", cmd_dpo)
    p.add_argument("--sft-run", required=True, help="the SFT run in bird-out/runs/ the pairs are trained on")
    p.add_argument("--sft-adapter", default="run/adapter-best")
    p.add_argument("--baseline", default="bench_new.json",
                   help="report inside the SFT run, or « data » for <prefix>baseline/bench_old.json")
    p.add_argument("--flavor", default="h100-1-gpu")
    p.add_argument("--hours", type=float, required=True, help="job timeout = hard cost cap")
    p.add_argument("--reserve-min", type=int, default=60, help="bench, gate and merge inside the timeout")
    p.add_argument("--beta", type=float, default=0.1)
    p.add_argument("--rpo-alpha", type=float, default=0.2)
    p.add_argument("--lr", type=float, default=5e-6)
    p.add_argument("--lora-r", type=int, default=16)
    p.add_argument("--lora-alpha", type=float, default=32)
    p.add_argument("--max-len", type=int, default=4096)
    p.add_argument("--max-pairs", type=int, default=0)
    p.add_argument("--max-steps", type=int, default=-1)
    p.add_argument("--epochs", type=float, default=1.0)
    p.add_argument("--bench-limit", type=int, default=0)
    p.add_argument("--no-merge", dest="merge", action="store_false")
    p.add_argument("--base-model", default="", help="hub name or models/<name> (default: jobs/bird_dpo.py's)")
    base(p)
    p.add_argument("--run", default="")
    p = add("train", cmd_train)
    p.add_argument("--flavor", default="h100-1-gpu")
    p.add_argument("--hours", type=float, required=True, help="job timeout = hard cost cap")
    p.add_argument("--tokens-per-s", type=float, default=3000, help="measured by smoke (history.json)")
    p.add_argument("--dataset-tokens", type=float, default=0)
    p.add_argument("--manifest", default=str(ROOT / "docs" / "data" / "mix_v2" / "manifest.json"))
    p.add_argument("--max-epochs", type=float, default=2.0)
    p.add_argument("--base-fraction", type=float, default=1.0,
                   help="share of the base mix to train on, every added record kept (a v3 mix; no rebuild, no upload)")  # fmt: skip
    p.add_argument("--bench-limit", type=int, default=800)
    p.add_argument("--merge", choices=["gate", "always", "never"], default="never",
                   help="full checkpoint in the job: never by default (the adapter is the result; a merge of a "
                        "large base is a separate, explicit decision)")  # fmt: skip
    p.add_argument("--gguf", action="store_true")
    p.add_argument("--run", default="")
    recipe(p)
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
    add("settle", cmd_settle)
    return ap


def main(argv=None) -> int:
    a = parser().parse_args(argv)
    a.prefix = a.prefix.strip("/") + "/"
    try:
        a.fn(a)
    except ovh.OvhError as e:
        print(f"erreur : {e}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
