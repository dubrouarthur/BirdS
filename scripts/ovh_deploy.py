"""Serve Bird S on OVHcloud AI Deploy with vLLM (OpenAI-compatible), for the chat's BIRD_BASE_URL.

    .venv/bin/python scripts/ovh_deploy.py create --run v2-20261204-0900 --hours 3 --dry-run
    .venv/bin/python scripts/ovh_deploy.py token                 # AI token for the app, stored 0600, never printed
    .venv/bin/python scripts/ovh_deploy.py env APP_ID            # the chat variables to set (no secret printed)
    .venv/bin/python scripts/ovh_deploy.py status|logs|stop|start|delete APP_ID

The app mounts the merged checkpoint of a training run from Object Storage (``bird-out/runs/<run>/merged/``,
read-only, cached), so no Hugging Face token is needed on OVH. ``--min 0`` lets it scale to zero (STANDBY): the
chat then reads the cold start as « waking » (calm card, the message is sent again once the model is up; see
``birds/harness/llm.py``). Access is private: the chat server sends ``Authorization: Bearer <BIRD_API_KEY>``, an AI
token scoped to the label ``app=bird-s``; the browser never sees it.

An app has no timeout: it runs (and bills) until it is stopped. The guard here charges ``--hours`` × price ×
``max(max replicas, 1)`` (the worst case of autoscaling) against the INFERENCE budget (``--budget-eur``, default ``BIRD_OVH_DEPLOY_BUDGET_EUR`` or
100 €), separate from the training budget; ``stop`` when the test is over.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from ovh_pipeline import DATASTORE, OUT_BUCKET, PROJECT, STATE  # noqa: E402

from birds import ovh  # noqa: E402

VLLM_IMAGE = "vllm/vllm-openai:v0.34.0"  # Docker Hub, 16/11/2026
SERVED = "bird"
LABEL = {"app": "bird-s"}
BUDGET = float(os.environ.get("BIRD_OVH_DEPLOY_BUDGET_EUR") or 100)


def client(a) -> ovh.Client:
    return ovh.Client(PROJECT, ovh.Auth.from_env(), dry_run=getattr(a, "dry_run", False))


def app_spec(run: str, flavor: str, replicas_min: int, replicas_max: int, max_len: int, image: str) -> dict:
    """``AppSpecInput`` (API schema of 03/12/2026)."""
    args = ["--model", "/workspace/model", "--served-model-name", SERVED, "--port", "8080",
            "--max-model-len", str(max_len), "--gpu-memory-utilization", "0.9", "--enable-prefix-caching"]  # fmt: skip
    return {
        "name": f"bird-s-{run}",
        "image": image,
        "region": ovh.REGION,
        "command": args,
        "defaultHttpPort": 8080,
        "resources": {"flavor": flavor, "gpu": 1},
        "volumes": [ovh.volume(OUT_BUCKET, "/workspace/model", "RO", DATASTORE, f"runs/{run}/merged/", cache=True)],
        "envVars": [],
        "labels": {**LABEL, "run": run},
        "unsecureHttp": False,
        "probe": {"path": "/health", "port": 8080},
        "scalingStrategy": {"automatic": {"replicasMin": replicas_min, "replicasMax": replicas_max,
                                          "resourceType": "CPU", "averageUsageTarget": 75}}
        if replicas_max > replicas_min else {"fixed": {"replicas": replicas_max}},
    }  # fmt: skip


def app_url(app: dict) -> str:
    url = ((app or {}).get("status") or {}).get("url") or ""
    return url.rstrip("/")


def cmd_create(a):
    spec = app_spec(a.run, a.flavor, a.min, a.max, a.max_len, a.image)
    table, src = ovh.prices()
    price = table.get(a.flavor)
    if price is None:
        raise SystemExit(f"{a.flavor}: no price in the catalogue")
    replicas = max(a.max, a.min, 1)  # worst case: autoscaling up to replicasMax for the whole window
    cost = round(price * a.hours * replicas, 2)
    led = ovh.Ledger(STATE / "ledger_deploy.jsonl")
    print(f"[budget inférence] {a.flavor} à {price:.2f} €/h ({src}) × {a.hours} h × {replicas} réplique(s) au plus "
          f"→ {cost:.2f} € ; déjà engagé {led.committed():.2f} € ; plafond {a.budget_eur:.2f} €")  # fmt: skip
    led.check(cost, a.budget_eur)
    app = client(a).call("POST", "ai/app", spec)
    if not a.dry_run:
        led.add({"kind": "deploy", "app": app.get("id"), "flavor": a.flavor, "hours": a.hours, "max_cost": cost})
        print(json.dumps({"id": app.get("id"), "url": app_url(app), "state": (app.get("status") or {}).get("state")}))
        print(f"⚠ l'application tourne jusqu'à « ovh_deploy.py stop {app.get('id')} » (aucun arrêt automatique)")


def cmd_token(a):
    """An AI token (role ai_training_operator, scoped to the app label) for the chat server, stored 0600."""
    body = {"name": "bird-s-chat", "region": ovh.REGION, "role": "ai_training_operator",
            "labelSelector": ",".join(f"{k}={v}" for k, v in LABEL.items())}  # fmt: skip
    tok = client(a).call("POST", "ai/token", body)
    if a.dry_run:
        return
    path = STATE / "deploy_token.json"
    STATE.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        json.dump({"id": tok.get("id"), "token": (tok.get("status") or {}).get("value") or tok.get("value", "")}, f)
    print(f"token {tok.get('id')} written to {path} (0600). Set it as BIRD_API_KEY on the chat server, never in the browser.")


def cmd_env(a):
    app = client(a).call("GET", f"ai/app/{a.app}")
    url = app_url(app) if not a.dry_run else "https://<APP_ID>.app.gra.ai.cloud.ovh.net"
    print(f"BIRD_BASE_URL={url}/v1")
    print(f"BIRD_MODEL={SERVED}")
    print(f"BIRD_API_KEY=<contenu de « token » dans {STATE / 'deploy_token.json'}>")


def cmd_simple(method: str, suffix: str):
    def run(a):
        out = client(a).call(method, f"ai/app/{a.app}{suffix}")
        if out and not a.dry_run:
            s = out.get("status") if isinstance(out, dict) else None
            print(json.dumps({"state": (s or {}).get("state"), "url": (s or {}).get("url"),
                              "replicas": (s or {}).get("availableReplicas")} if s else out, ensure_ascii=False))
    return run


def cmd_logs(a):
    out = client(a).call("GET", f"ai/app/{a.app}/log")
    print(ovh.redact(out.get("logs", "") if isinstance(out, dict) else str(out or "")))


def cmd_wait(a):
    """Poll until RUNNING (or a final state), then GET /v1/models through the app with the stored token."""
    for _ in range(int(a.minutes * 2)):
        app = client(a).call("GET", f"ai/app/{a.app}")
        st = ((app or {}).get("status") or {}).get("state")
        print(time.strftime("%H:%M:%S"), st, flush=True)
        if st in ("RUNNING", "FAILED", "ERROR", "STOPPED", "DELETED"):
            return
        time.sleep(30)


def parser():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)

    def add(name, fn, app=True):
        p = sub.add_parser(name)
        p.set_defaults(fn=fn)
        p.add_argument("--dry-run", action="store_true")
        p.add_argument("--budget-eur", type=float, default=BUDGET)
        if app:
            p.add_argument("app")
        return p

    p = add("create", cmd_create, app=False)
    p.add_argument("--run", required=True, help="training run whose merged/ checkpoint is served")
    p.add_argument("--flavor", default="l40s-1-gpu")
    p.add_argument("--min", type=int, default=0, help="0 = scale to zero (STANDBY, cold start)")
    p.add_argument("--max", type=int, default=1)
    p.add_argument("--hours", type=float, required=True, help="planned running time, charged to the budget")
    p.add_argument("--max-len", type=int, default=16384)
    p.add_argument("--image", default=VLLM_IMAGE)
    add("token", cmd_token, app=False)
    add("env", cmd_env)
    add("status", cmd_simple("GET", ""))
    add("stop", cmd_simple("PUT", "/stop"))
    add("start", cmd_simple("PUT", "/start"))
    add("delete", cmd_simple("DELETE", ""))
    add("logs", cmd_logs)
    p = add("wait", cmd_wait)
    p.add_argument("--minutes", type=float, default=20)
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
