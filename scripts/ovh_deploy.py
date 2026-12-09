"""Serve Bird S on OVHcloud AI Deploy with vLLM (OpenAI-compatible), for the chat's BIRD_BASE_URL.

    .venv/bin/python scripts/ovh_deploy.py create --run v2-20261204-0900 --hours 3 --dry-run
    .venv/bin/python scripts/ovh_deploy.py create --model-prefix models/bird-s-4b --hours 3   # the model in production
    .venv/bin/python scripts/ovh_deploy.py token                 # AI token for the app, stored 0600, never printed
    .venv/bin/python scripts/ovh_deploy.py env APP_ID            # the chat variables to set (no secret printed)
    .venv/bin/python scripts/ovh_deploy.py smoke APP_ID          # one real completion: time to first token, tokens/s
    .venv/bin/python scripts/ovh_deploy.py status|logs|stop|start|delete APP_ID

The app mounts a full checkpoint from Object Storage, read-only and cached: the merged checkpoint of a training run
(``--run``: ``bird-out/runs/<run>/merged/``) or the model already in production, mirrored from the registry by
``ovh_pipeline.py hf-mirror`` (``--model-prefix models/bird-s-4b``, bucket ``bird-data``). No Hugging Face token is
needed on OVH. ``--min 0`` lets it scale to zero (STANDBY): the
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

from ovh_pipeline import DATA_BUCKET, DATASTORE, OUT_BUCKET, PROJECT, STATE  # noqa: E402

from birds import ovh  # noqa: E402

VLLM_IMAGE = "vllm/vllm-openai:v0.34.0"  # Docker Hub, 16/11/2026
SERVED = "bird"
LABEL = {"app": "bird-s"}
BUDGET = float(os.environ.get("BIRD_OVH_DEPLOY_BUDGET_EUR") or 100)


def client(a) -> ovh.Client:
    return ovh.Client(PROJECT, ovh.Auth.from_env(), dry_run=getattr(a, "dry_run", False))


def source(run: str = "", model_prefix: str = "", bucket: str = "") -> tuple[str, str, str]:
    """``(name, bucket, prefix)`` of the checkpoint to serve: a training run's ``merged/`` or a mirrored model."""
    if bool(run) == bool(model_prefix):
        raise ovh.OvhError("donner --run (checkpoint fusionné d'un entraînement) ou --model-prefix (modèle copié "
                           "par hf-mirror), l'un ou l'autre")  # fmt: skip
    if run:
        return run, bucket or OUT_BUCKET, f"runs/{run}/merged/"
    prefix = model_prefix.strip("/") + "/"
    name = "".join(ch if ch.isalnum() else "-" for ch in prefix.strip("/").split("/")[-1].lower()).strip("-")
    return name or "model", bucket or DATA_BUCKET, prefix


def app_spec(run: str, flavor: str, replicas_min: int, replicas_max: int, max_len: int, image: str,
             bucket: str = OUT_BUCKET, prefix: str | None = None) -> dict:  # fmt: skip
    """``AppSpecInput`` (API schema of 03/12/2026). ``run`` names the app and its label; ``bucket`` / ``prefix``
    say where the checkpoint is (default: the run's merged checkpoint)."""
    prefix = prefix or f"runs/{run}/merged/"
    args = ["--model", "/workspace/model", "--served-model-name", SERVED, "--port", "8080",
            "--max-model-len", str(max_len), "--gpu-memory-utilization", "0.9", "--enable-prefix-caching"]  # fmt: skip
    return {
        "name": run if run.startswith("bird-") else f"bird-s-{run}",
        "image": image,
        "region": ovh.REGION,
        "command": args,
        "defaultHttpPort": 8080,
        "resources": {"flavor": flavor, "gpu": 1},
        "volumes": [ovh.volume(bucket, "/workspace/model", "RO", DATASTORE, prefix, cache=True)],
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
    name, bucket, prefix = source(a.run, a.model_prefix, a.bucket)
    spec = app_spec(name, a.flavor, a.min, a.max, a.max_len, a.image, bucket, prefix)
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


def app_token() -> str:
    path = STATE / "deploy_token.json"
    if not path.exists():
        raise ovh.OvhError(f"{path} : pas de jeton d'application (lancer : ovh_deploy.py token)")
    return json.loads(path.read_text("utf-8")).get("token") or ""


def smoke_report(models_status: int, status: int, body: dict, seconds: float, first: float | None) -> dict:
    """What one real completion says of the inference point; ``ok`` only when text came back."""
    choice = ((body or {}).get("choices") or [{}])[0]
    usage = (body or {}).get("usage") or {}
    out = usage.get("completion_tokens") or 0
    gen = seconds - (first or 0)
    return {"ok": status == 200 and bool((choice.get("text") or "").strip()), "models_http": models_status,
            "http": status, "seconds": round(seconds, 2), "first_token_s": round(first, 2) if first is not None else None,
            "prompt_tokens": usage.get("prompt_tokens"), "completion_tokens": out or None,
            "tokens_per_s": round(out / gen, 1) if out and gen > 0 else None, "finish": choice.get("finish_reason")}  # fmt: skip


def cmd_smoke(a):
    """One real request through the private app, as the chat server sends it: ``/v1/models``, then a streamed
    ``/v1/completions`` on the model's own chat template. Prints figures only (never the token, never the text)."""
    import urllib.error
    import urllib.request

    from birds import render
    from birds.harness.template import TemplateTokenizer

    app = client(a).call("GET", f"ai/app/{a.app}")
    if a.dry_run:
        return
    url = app_url(app)
    if not url:
        raise ovh.OvhError(f"{a.app} : pas d'adresse (état {((app or {}).get('status') or {}).get('state')})")
    auth = {"Authorization": "Bearer " + app_token(), "Content-Type": "application/json"}
    ms, _, _ = ovh.http("GET", url + "/v1/models", auth, timeout=30)
    prompt = render.prompt(TemplateTokenizer(), [{"role": "user", "content": "Présente-toi en deux phrases."}], None, False)
    data = json.dumps({"model": SERVED, "prompt": prompt, "max_tokens": a.max_tokens, "temperature": 0,
                       "stream": True, "stream_options": {"include_usage": True}}).encode()  # fmt: skip
    t0, first, text, usage, finish, st = time.time(), None, [], {}, None, 0
    req = urllib.request.Request(url + "/v1/completions", data=data, headers=auth, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=a.timeout) as r:
            st = r.status
            for line in r:
                line = line.decode("utf-8", "replace").strip()
                if not line.startswith("data:") or line.endswith("[DONE]"):
                    continue
                obj = json.loads(line[5:])
                for ch in obj.get("choices") or []:
                    if ch.get("text"):
                        first = first if first is not None else time.time() - t0
                        text.append(ch["text"])
                    finish = ch.get("finish_reason") or finish
                usage = obj.get("usage") or usage
    except urllib.error.HTTPError as e:
        st = e.code
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        raise ovh.OvhError(f"{a.app} : injoignable ({type(e).__name__})") from None
    body = {"choices": [{"text": "".join(text), "finish_reason": finish}], "usage": usage}
    rep = smoke_report(ms, st, body, time.time() - t0, first)
    print(json.dumps(rep, ensure_ascii=False))
    if not rep["ok"]:
        raise ovh.OvhError("le point d'inférence n'a pas répondu de texte (503 = réveil en cours : relancer smoke)")


def cmd_wait(a):
    """Poll until RUNNING (or a final state)."""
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
    p.add_argument("--run", default="", help="training run whose merged/ checkpoint is served")
    p.add_argument("--model-prefix", default="", help="or: bucket prefix of a mirrored checkpoint (hf-mirror)")
    p.add_argument("--bucket", default="", help="default: bird-out with --run, bird-data with --model-prefix")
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
    p = add("smoke", cmd_smoke)
    p.add_argument("--max-tokens", type=int, default=96)
    p.add_argument("--timeout", type=float, default=120)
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
