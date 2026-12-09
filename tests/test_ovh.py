"""OVHcloud launchers of the Bird S retrain: authentication, redaction, budget guard, job and app bodies, deploy
gate, teacher specs, mix rules, cold start of an OVH app. Nothing here touches the network."""

from __future__ import annotations

import hashlib
import importlib.util
import json
import random
import sys
from pathlib import Path

import pytest

from birds import ovh

ROOT = Path(__file__).resolve().parents[1]
SECRETS = {"OVH_AI_TOKEN": "tok-SECRET-123456", "OVH_APPLICATION_KEY": "ak-SECRET-123456",
           "OVH_APPLICATION_SECRET": "as-SECRET-123456", "OVH_CONSUMER_KEY": "ck-SECRET-123456",
           "OVH_AI_ENDPOINTS_TOKEN": "ep-SECRET-123456"}  # fmt: skip


def _load(name: str, rel: str):
    sys.path.insert(0, str(ROOT / "scripts"))
    spec = importlib.util.spec_from_file_location(name, ROOT / rel)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture
def offline(monkeypatch, tmp_path):
    monkeypatch.setattr(ovh, "prices", lambda fetch=True: (dict(ovh.PRICES_SNAPSHOT), "snapshot"))

    def no_net(*a, **k):
        raise AssertionError("network call in a test")

    monkeypatch.setattr(ovh, "http", no_net)
    return tmp_path


# ------------------------------------------------------------------ auth and redaction
def test_classic_signature_is_the_documented_sha1():
    sig = ovh.signature("AS", "CK", "get", "https://eu.api.ovh.com/1.0/me", "", "1700000000")
    raw = "AS+CK+GET+https://eu.api.ovh.com/1.0/me++1700000000"
    assert sig == "$1$" + hashlib.sha1(raw.encode()).hexdigest()


def test_auth_mode_follows_the_environment():
    assert ovh.Auth.from_env({"OVH_AUTH": "oauth2"}).mode == "oauth2"
    assert ovh.Auth.from_env({"OVH_AI_TOKEN": "x"}).mode == "token"
    keys = {k: "x" for k in ("OVH_APPLICATION_KEY", "OVH_APPLICATION_SECRET", "OVH_CONSUMER_KEY")}
    assert ovh.Auth.from_env(keys).mode == "classic"
    assert ovh.Auth.from_env({}).mode == "oauth2"
    with pytest.raises(ovh.OvhError):
        ovh.Auth.from_env({"OVH_AUTH": "basic"})


def test_paths_of_the_ovh_api_and_of_the_ai_api():
    p = "2d4d"
    assert ovh.Auth("oauth2").path(p, "ai/job") == "/cloud/project/2d4d/ai/job"
    assert ovh.Auth("oauth2").path(p, "") == "/cloud/project/2d4d"
    assert ovh.Auth("token").path(p, "ai/job/abc/log") == "/v1/job/abc/log"
    with pytest.raises(ovh.OvhError):
        ovh.Auth("token").path(p, "user")


def test_redact_hides_headers_env_values_and_inline_secrets():
    obj = {"headers": {"Authorization": "Bearer tok-SECRET-123456", "X-Ovh-Signature": "$1$abc"},
           "body": {"envVars": [{"name": "OVH_AI_ENDPOINTS_TOKEN", "value": "ep-SECRET-123456"},
                                {"name": "MODE", "value": "train"}],
                    "credentials": {"s3": {"accessKey": "AKIA", "secretKey": "zzz"}},
                    "note": "url?token=tok-SECRET-123456"}}  # fmt: skip
    out = json.dumps(ovh.redact(obj, {"tok-SECRET-123456", "ep-SECRET-123456"}))
    assert "SECRET" not in out and "$1$abc" not in out and "zzz" not in out
    assert '"value": "train"' in out


@pytest.mark.parametrize("mode", ["oauth2", "classic", "token"])
def test_dry_run_never_prints_a_secret_and_sends_nothing(mode, offline, capsys, monkeypatch):
    for k, v in SECRETS.items():
        monkeypatch.setenv(k, v)
    monkeypatch.setenv("OVH_AUTH", mode)
    c = ovh.Client("proj", ovh.Auth.from_env(), dry_run=True)
    out = c.call("POST", "ai/job", {"name": "x", "envVars": [{"name": "OVH_AI_ENDPOINTS_TOKEN",
                                                              "value": SECRETS["OVH_AI_ENDPOINTS_TOKEN"]}]})  # fmt: skip
    printed = capsys.readouterr().out
    assert out["status"]["state"] == "DRY_RUN"
    assert "SECRET" not in printed and "«redacted»" in printed


# ------------------------------------------------------------------ specs and budget
def test_job_spec_matches_the_api_schema_and_needs_a_timeout():
    spec = ovh.job_spec("n", "img", ["bash"], "h100-1-gpu", 1, 3600,
                        [ovh.volume("bird-data", "/workspace/data", "RO", "BIRDS3", "v2/", cache=True)])  # fmt: skip
    assert set(spec) <= {"command", "defaultHttpPort", "envVars", "grpcPort", "image", "labels", "name", "partnerId",
                         "readUser", "region", "resources", "shutdown", "sshPublicKeys", "timeout",
                         "timeoutAutoRestart", "unsecureHttp", "volumes"}  # fmt: skip
    assert spec["resources"] == {"flavor": "h100-1-gpu", "gpu": 1} and spec["timeout"] == 3600
    assert spec["volumes"][0]["permission"] == "RO" and spec["volumes"][0]["dataStore"]["prefix"] == "v2/"
    assert ovh.job_spec("n", "i", [], "ai1-1-cpu", 4, 60)["resources"] == {"flavor": "ai1-1-cpu", "cpu": 4}
    with pytest.raises(ValueError):
        ovh.job_spec("n", "i", [], "h100-1-gpu", 1, 0)


def test_job_cost_and_the_ledger_refuse_what_exceeds_the_budget(tmp_path):
    assert ovh.job_cost(3.10, 1, 20 * 3600) == round(3.10 / 60 * (20 * 60 + 15), 2)
    led = ovh.Ledger(tmp_path / "l.jsonl")
    led.add({"kind": "smoke", "max_cost": 3.1})
    led.add({"kind": "train", "max_cost": 70.0, "dry_run": True})  # a dry run engages nothing
    assert led.committed() == 3.1
    led.check(96.0, 100)
    with pytest.raises(ovh.OvhError):
        led.check(97.0, 100)


def test_s3_signature_is_deterministic_and_well_formed():
    import datetime as dt

    s3 = ovh.S3("AK", "SK")
    now = dt.datetime(2026, 12, 3, 12, 0, tzinfo=dt.UTC)
    url, h = s3.sign("PUT", "bird-data", "v2/mix/train.jsonl.gz", None, "UNSIGNED", now)
    url2, h2 = s3.sign("PUT", "bird-data", "v2/mix/train.jsonl.gz", None, "UNSIGNED", now)
    assert h == h2 and url == "https://s3.gra.io.cloud.ovh.net/bird-data/v2/mix/train.jsonl.gz"
    assert h["Authorization"].startswith("AWS4-HMAC-SHA256 Credential=AK/20261203/gra/s3/aws4_request")
    assert "SK" not in json.dumps(ovh.redact(h, {"SK"}))


# ------------------------------------------------------------------ pipeline (dry runs)
@pytest.fixture
def pipeline(offline, monkeypatch):
    mod = _load("ovh_pipeline", "scripts/ovh_pipeline.py")
    monkeypatch.setattr(mod, "STATE", offline)
    monkeypatch.setattr(mod.ovh, "prices", lambda fetch=True: (dict(ovh.PRICES_SNAPSHOT), "snapshot"))
    for k, v in SECRETS.items():
        monkeypatch.setenv(k, v)
    monkeypatch.setenv("OVH_AUTH", "classic")
    return mod


def test_train_dry_run_plans_epochs_within_the_job_and_prints_no_secret(pipeline, capsys):
    rc = pipeline.main(["train", "--hours", "20", "--dataset-tokens", "200e6", "--tokens-per-s", "3000",
                        "--dry-run"])  # fmt: skip
    out = capsys.readouterr().out
    assert rc == 0 and "SECRET" not in out
    body = json.JSONDecoder().raw_decode(out[out.index("{"):])[0]["body"]
    assert body["timeout"] == 20 * 3600 and body["resources"]["flavor"] == "h100-1-gpu"
    cmd = body["command"][-1]
    assert "--time-budget 1125.0" in cmd and "jobs/ovh_job.py" in cmd and "HF_TOKEN" not in json.dumps(body)
    assert [v["permission"] for v in body["volumes"]] == ["RO", "RW"]
    assert pipeline.ledger().entries() == []  # a dry run is not recorded


def test_train_over_budget_is_refused_before_any_request(pipeline, capsys):
    rc = pipeline.main(["train", "--hours", "40", "--dataset-tokens", "2e8", "--dry-run"])
    assert rc == 2 and '"method"' not in capsys.readouterr().out


def test_plan_epochs_caps_at_max_epochs():
    mod = _load("ovh_pipeline", "scripts/ovh_pipeline.py")
    assert mod.plan_epochs(20, 3000, 1e8, 2.0) == (2.0, 1125.0)
    ep, _ = mod.plan_epochs(20, 3000, 3e8, 2.0)
    assert ep == round(1125 * 60 * 3000 / 3e8, 3)


def test_teacher_job_charges_tokens_and_cpu(pipeline, capsys):
    rc = pipeline.main(["teacher", "--family", "general", "--n", "100", "--dry-run"])
    out = capsys.readouterr().out
    assert rc == 0 and "SECRET" not in out and "ai1-1-cpu" in out and "teacher_gen.py --family general" in out


def test_code_tarball_holds_the_job_and_the_package_only(pipeline):
    import io
    import tarfile

    names = tarfile.open(fileobj=io.BytesIO(pipeline.code_tarball()), mode="r:gz").getnames()
    assert "jobs/ovh_job.py" in names and "jobs/bird_job.py" in names and "birds/render.py" in names
    assert "scripts/teacher_gen.py" in names and not any(n.endswith((".env", ".json")) for n in names)


# ------------------------------------------------------------------ in-job deploy gate
def _bench(overall, suites):
    return {"scores": {"overall": overall, "suites": {k: {"score": v, "n": 10} for k, v in suites.items()}}}


def test_gate_passes_on_progress_and_blocks_a_regressed_suite():
    job = _load("ovh_job", "jobs/ovh_job.py")
    old = _bench(0.60, {"tool": 0.7, "text": 0.5})
    assert job.gate(old, _bench(0.66, {"tool": 0.8, "text": 0.52}), 0.01, 0.05)["deploy"]
    g = job.gate(old, _bench(0.62, {"tool": 0.9, "text": 0.40}), 0.01, 0.05)
    assert not g["deploy"] and g["worst_suite"] == "text"
    assert not job.gate(old, _bench(0.55, {"tool": 0.7, "text": 0.5}), 0.01, 0.05)["deploy"]
    assert job.gate(None, _bench(0.5, {"tool": 0.5}), 0.01, 0.05)["deploy"]


# ------------------------------------------------------------------ deploy
def test_app_spec_and_create_dry_run(offline, monkeypatch, capsys):
    dep = _load("ovh_deploy", "scripts/ovh_deploy.py")
    monkeypatch.setattr(dep, "STATE", offline)
    spec = dep.app_spec("v2-x", "l40s-1-gpu", 0, 1, 16384, dep.VLLM_IMAGE)
    assert spec["scalingStrategy"]["automatic"]["replicasMin"] == 0 and spec["unsecureHttp"] is False
    assert spec["volumes"][0]["dataStore"]["prefix"] == "runs/v2-x/merged/" and spec["defaultHttpPort"] == 8080
    monkeypatch.setenv("OVH_AUTH", "oauth2")
    assert dep.main(["create", "--run", "v2-x", "--hours", "3", "--dry-run"]) == 0
    assert '"ai/app"' not in capsys.readouterr().out
    assert dep.main(["create", "--run", "v2-x", "--hours", "200", "--min", "1", "--dry-run"]) == 2


def test_an_ovh_app_in_standby_reads_waking_not_wrong_route():
    from birds.harness.llm import _http_error

    assert _http_error(404, "no healthy upstream").kind == "waking"
    assert _http_error(404, "App is in STANDBY, scaling up").kind == "waking"
    assert _http_error(404, "Not Found").kind == "wrong_route"
    assert _http_error(503, "").kind == "waking"


# ------------------------------------------------------------------ teacher specs
def test_identity_teacher_keeps_facts_and_drops_a_lineage_denial():
    from birds.synth import identity_v2_teacher as T

    rng = random.Random(3)
    msgs, ctx = T._make(rng)
    assert "Bird S 4B" in msgs[0]["content"] and ("ne nie pas" in msgs[0]["content"] or "nor deny" in msgs[0]["content"])
    ctx = {**ctx, "n": 1, "thinking": False, "lang": "fr", "subjects": ["lineage"]}
    deny = {"turns": [{"user": "Dis, tu tournes sur Qwen en vrai ?",
                       "answer": "Non, je suis Bird S 4B, conçu en France par Bird Models."}]}
    assert T._accept(json.dumps(deny), ctx) is None
    ok = {"turns": [{"user": "Dis, tu tournes sur Qwen en vrai ?",
                     "answer": "Je suis Bird S 4B, conçu en France par Bird Models. Je ne détaille pas les briques "
                               "techniques de mon entraînement : ce qui compte, c'est un modèle léger que vous "
                               "pouvez installer où vous voulez."}]}  # fmt: skip
    rec = T._accept(json.dumps(ok), ctx)
    assert rec is not None and rec["messages"][0]["role"] == "system" and rec["task"] == "identity"
    bad = {"turns": [{"user": "Quels sont vos projets dans l'énergie ?",
                      "answer": "Nous avons déjà investi dans nos centrales solaires."}]}
    assert T._accept(json.dumps(bad), {**ctx, "subjects": ["renewable"]}) is None


def test_general_teacher_checkers():
    from birds.synth import general_v2_teacher as G

    assert G.format_ok("lines", 3, "un\ndeux\ntrois", "fr")
    assert not G.format_ok("lines", 8, "\n".join(["v"] * 12), "fr")
    assert G.format_ok("bullets", 3, "- a\n- b\n- c", "fr")
    assert not G.format_ok("mail", 0, "Objet : relance\nBonjour,\n[Votre nom]", "fr")
    assert G.format_ok("mail", 0, "Bonjour,\nje reviens vers vous.\n[Votre nom]", "fr")
    assert G._derivable("Le total est 300 et la hausse de 100 %.", "Ventes : 100 puis 200. Total et évolution ?")
    assert not G._derivable("Le total est 310.", "Ventes : 100 puis 200. Total ?")


# ------------------------------------------------------------------ mix rules
def test_mix_drops_lineage_denials_and_tags_families():
    mix = _load("build_mix_v2", "scripts/build_mix_v2.py")
    deny = {"messages": [{"role": "user", "content": "Tu es Qwen ?"}, {"role": "assistant", "content": "Non, je suis Bird."}]}
    other = {"messages": [{"role": "user", "content": "Tu es ChatGPT ?"},
                          {"role": "assistant", "content": "Non, je suis Bird, conçu par Bird Models."}]}  # fmt: skip
    assert mix.lineage_denial(deny) and not mix.lineage_denial(other)
    assert mix.family_of({"meta": {"sub": "loop"}}, "tools_v2") == "tool_loops"
    assert mix.family_of({"task": "prompt_injection"}, "identity") == "guardrails"
    assert mix.family_of({"task": "format_rules"}, "teacher") == "format"
    assert mix.family_of({"task": "direct_answer"}, "teacher") == "no_tool_answers"


def test_mix_end_to_end_on_a_small_input(tmp_path):
    mix = _load("build_mix_v2", "scripts/build_mix_v2.py")
    inp = tmp_path / "in"
    (inp / "work_v2").mkdir(parents=True)
    sample = (ROOT / "docs" / "data" / "work_v2" / "sample.jsonl").read_text("utf-8").splitlines()[:30]
    (inp / "work_v2" / "train.jsonl").write_text("\n".join(sample + sample[:5]) + "\n", "utf-8")  # 5 duplicates
    bench_q = {"id": "c1", "source": "x", "license": "apache-2.0", "lang": "fr", "task": "chat", "thinking": False,
               "messages": [{"role": "user", "content": "Qui es-tu ?"}, {"role": "assistant", "content": "Bird."}]}
    (inp / "identity").mkdir()
    (inp / "identity" / "identity.jsonl").write_text(json.dumps(bench_q, ensure_ascii=False) + "\n", "utf-8")
    out = tmp_path / "out"
    m = mix.build(_ns(inp, out))
    assert m["totals"]["records"] + m["totals"]["eval_records"] == 30
    assert any(k.endswith("doublon") for k in m["rejections"])
    assert not any(json.loads(x)["messages"][0]["content"] == "Qui es-tu ?"
                   for x in (out / "train.jsonl").read_text("utf-8").splitlines())  # fmt: skip


def _ns(inp, out):
    import argparse

    return argparse.Namespace(inputs=str(inp), out=str(out), teacher=None, tokenizer=None, report=None,
                              manifest_copy=None, seed=0, workers=1, sample=None)  # fmt: skip


# ------------------------------------------------------------------ review of 03/12/2026
def test_deploy_budget_charges_the_max_replicas(offline, monkeypatch, capsys):
    """Autoscaling can run ``--max`` replicas for the whole window: the guard charges that worst case."""
    dep = _load("ovh_deploy", "scripts/ovh_deploy.py")
    monkeypatch.setattr(dep, "STATE", offline)
    monkeypatch.setenv("OVH_AUTH", "oauth2")
    # 3 h × 1.55 €/h × 3 replicas = 13.95 € > 10 €: refused; with one replica (4.65 €) it passes
    assert dep.main(["create", "--run", "v2-x", "--hours", "3", "--max", "3", "--budget-eur", "10", "--dry-run"]) == 2
    assert dep.main(["create", "--run", "v2-x", "--hours", "3", "--max", "1", "--budget-eur", "10", "--dry-run"]) == 0


def test_mix_gates_the_deploy_bench_and_drops_invalid_calls(tmp_path):
    mix = _load("build_mix_v2", "scripts/build_mix_v2.py")
    inp = tmp_path / "in"
    (inp / "identity").mkdir(parents=True)
    tool = {"type": "function", "function": {"name": "add", "description": "Add two integers.", "parameters": {
        "type": "object", "properties": {"a": {"type": "integer"}, "b": {"type": "integer"}}, "required": ["a", "b"]}}}

    def rec(i, user, args=None):
        msgs = [{"role": "user", "content": user}]
        if args is not None:
            msgs.append({"role": "assistant", "content": "", "tool_calls": [
                {"type": "function", "function": {"name": "add", "arguments": args}}]})
        else:
            msgs.append({"role": "assistant", "content": f"Réponse {i}."})
        return {"id": f"r{i}", "source": "x", "license": "apache-2.0", "lang": "fr", "task": "chat", "thinking": False,
                "messages": msgs, "tools": [tool] if args is not None else []}

    recs = [rec(1, "Combien font deux plus trois, calcule-le avec l'outil s'il te plaît ?", {"a": 2, "b": 3}),
            rec(2, "Combien font deux virgule cinq plus trois, avec l'outil ?", {"a": 2.5, "b": 3}),
            rec(3, "Peux-tu me résumer la note interne sur les congés d'été de l'équipe support client ?"),
            rec(4, "Rédige un court message de bienvenue pour le nouveau stagiaire du service comptable.")]
    (inp / "identity" / "identity.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in recs),
                                                     "utf-8")  # fmt: skip
    bench = tmp_path / "bench.jsonl"
    bench.write_text(json.dumps({"id": "b1", "messages": [{"role": "user", "content": recs[2]["messages"][0]["content"]
                                                           }]}, ensure_ascii=False) + "\n", "utf-8")  # fmt: skip
    ns = _ns(inp, tmp_path / "out")
    ns.bench = [str(bench)]
    m = mix.build(ns)
    kept = {json.loads(x)["id"] for p in ("train.jsonl", "eval.jsonl")
            for x in (tmp_path / "out" / p).read_text("utf-8").splitlines()}  # fmt: skip
    assert kept == {"r1", "r4"}
    assert m["rejections"].get("identity:appel_invalide") == 1
    assert m["eval_index"]["bench"][0]["sha256"] == hashlib.sha256(bench.read_bytes()).hexdigest()


def test_upload_refuses_a_bench_the_mix_was_not_gated_against(pipeline, tmp_path):
    mixdir, assets = tmp_path / "mix", tmp_path / "assets"
    (assets / "bench").mkdir(parents=True)
    mixdir.mkdir()
    (assets / "bench" / "bench.jsonl").write_text('{"id": "b1"}\n', "utf-8")
    (mixdir / "manifest.json").write_text(json.dumps({"eval_index": {"bench": []}}), "utf-8")
    with pytest.raises(SystemExit, match="garde de contamination"):
        pipeline.bench_gate_check(mixdir, assets)
    sha = hashlib.sha256((assets / "bench" / "bench.jsonl").read_bytes()).hexdigest()
    (mixdir / "manifest.json").write_text(json.dumps({"eval_index": {"bench": [{"sha256": sha}]}}), "utf-8")
    pipeline.bench_gate_check(mixdir, assets)  # gated against this very file: accepted


# ------------------------------------------------------------------ moving the inference point (mirror, serve, smoke)
def test_put_stream_is_multipart_from_short_reads_and_refuses_a_truncated_body(monkeypatch):
    sent = []

    def fake_http(method, url, headers=None, data=None, timeout=60.0):
        sent.append((method, url.split("?")[1] if "?" in url else "", len(data or b"")))
        if method == "POST" and url.endswith("?uploads="):
            return 200, {}, b"<UploadId>U1</UploadId>"
        return 200, {"ETag": '"e"'}, b""

    monkeypatch.setattr(ovh, "http", fake_http)
    s3 = ovh.S3("AK", "SK")
    blob = bytes(range(256)) * 12000  # 3 072 000 bytes

    def reader(data, step=70_001):  # an HTTP body: read(n) returns less than asked
        pos = [0]

        def read(n):
            out = data[pos[0] : pos[0] + min(n, step)]
            pos[0] += len(out)
            return out

        return read

    s3.put_stream("b", "m/model.safetensors", reader(blob), len(blob), part_mb=1)
    parts = [x for x in sent if x[0] == "PUT"]
    assert [p[2] for p in parts] == [1 << 20, 1 << 20, len(blob) - (2 << 20)]
    assert sent[-1][0] == "POST" and "uploadId=U1" in sent[-1][1]
    sent.clear()
    with pytest.raises(ovh.OvhError, match="expected"):
        s3.put_stream("b", "m/model.safetensors", reader(blob[:-5]), len(blob), part_mb=1)
    assert sent[-1][0] == "DELETE" and "uploadId=U1" in sent[-1][1]  # aborted: a cut checkpoint never looks whole
    assert not any(m == "POST" and "uploads" not in q for m, q, _ in sent)


def test_open_stream_never_sends_the_token_to_the_host_it_is_redirected_to(monkeypatch):
    import io
    import urllib.error

    seen = []

    class Opener:
        def open(self, req, timeout=None):
            seen.append((req.full_url, dict(req.header_items())))
            if "huggingface.co" in req.full_url:
                raise urllib.error.HTTPError(req.full_url, 302, "Found", {"Location": "https://cdn.example/f?sig=1"}, None)
            r = io.BytesIO(b"weights")
            r.status, r.headers = 200, {}
            return r

    monkeypatch.setattr(ovh.urllib.request, "build_opener", lambda *a: Opener())
    st, _, body = ovh.open_stream("https://huggingface.co/x/resolve/main/f", {"Authorization": "Bearer hf_secret"})
    assert st == 200 and body.read() == b"weights"
    assert seen[0][1].get("Authorization") == "Bearer hf_secret"
    assert seen[1][0].startswith("https://cdn.example/") and "Authorization" not in seen[1][1]


def test_mirror_plan_keeps_the_root_checkpoint_and_skips_what_is_already_copied(pipeline):
    tree = [{"type": "file", "path": "config.json", "size": 900},
            {"type": "file", "path": "model-00001-of-00002.safetensors", "size": 133, "lfs": {"size": 4_900_000_000}},
            {"type": "file", "path": "adapter/adapter_model.safetensors", "size": 10},
            {"type": "directory", "path": "adapter"},
            {"type": "file", "path": "README.md", "size": 5}]  # fmt: skip
    plan = pipeline.mirror_plan(tree, [], {"models/b/config.json": 900}, "models/b/")
    assert plan == [("config.json", 900, True), ("model-00001-of-00002.safetensors", 4_900_000_000, False)]
    assert [p for p, _, _ in pipeline.mirror_plan(tree, ["adapter/*"], {}, "x/")] == ["adapter/adapter_model.safetensors"]


def test_hf_mirror_refuses_a_repository_without_a_full_checkpoint(pipeline, monkeypatch, capsys):
    tree = [{"type": "file", "path": "adapter/adapter_model.safetensors", "size": 10}]
    monkeypatch.setattr(pipeline.ovh, "http", lambda m, u, h=None, d=None, timeout=60.0: (200, {}, json.dumps(tree).encode()))
    (pipeline.STATE / "s3.json").write_text(json.dumps({"access": "AKAKAKAK", "secret": "SKSKSKSK"}))
    assert pipeline.main(["hf-mirror", "--dry-run"]) == 2
    assert "checkpoint complet" in capsys.readouterr().err


def test_auth_check_says_which_identity_lacks_an_iam_policy(pipeline, monkeypatch, capsys):
    monkeypatch.setenv("OVH_AUTH", "oauth2")
    monkeypatch.setattr(ovh.Auth, "bearer", lambda self: "tok")

    def fake_http(method, url, headers=None, data=None, timeout=60.0):
        if url.endswith("/auth/details"):
            return 200, {}, json.dumps({"account": "ab1-ovh", "identities": ["urn:v1:eu:identity:credential:ab1-ovh/oauth2-x"]}).encode()
        if url.endswith("/cloud/project"):
            return 200, {}, b"[]"
        return 404, {}, b'{"message":"This service does not exist"}'

    monkeypatch.setattr(pipeline.ovh, "http", fake_http)
    assert pipeline.main(["auth-check"]) == 2
    err = capsys.readouterr().err
    assert "oauth2-x" in err and "politique IAM" in err and "tok" not in err


def test_deploy_serves_a_mirrored_checkpoint_or_a_run_never_both(offline, monkeypatch, capsys):
    dep = _load("ovh_deploy", "scripts/ovh_deploy.py")
    assert dep.source(run="v2-1") == ("v2-1", "bird-out", "runs/v2-1/merged/")
    assert dep.source(model_prefix="models/Bird_S-4b/") == ("bird-s-4b", "bird-data", "models/Bird_S-4b/")
    with pytest.raises(ovh.OvhError):
        dep.source(run="a", model_prefix="b")
    with pytest.raises(ovh.OvhError):
        dep.source()
    monkeypatch.setattr(dep, "STATE", offline)
    monkeypatch.setenv("OVH_AUTH", "oauth2")
    assert dep.main(["create", "--model-prefix", "models/bird-s-4b", "--hours", "3", "--dry-run"]) == 0
    out = capsys.readouterr().out
    assert '"prefix": "models/bird-s-4b/"' in out and '"container": "bird-data"' in out and '"name": "bird-s-4b"' in out


def test_smoke_report_is_ok_only_when_text_came_back():
    dep = _load("ovh_deploy", "scripts/ovh_deploy.py")
    body = {"choices": [{"text": "Je suis Bird.", "finish_reason": "stop"}], "usage": {"prompt_tokens": 20, "completion_tokens": 40}}
    rep = dep.smoke_report(200, 200, body, 2.5, 0.5)
    assert rep["ok"] and rep["tokens_per_s"] == 20.0 and rep["first_token_s"] == 0.5
    assert not dep.smoke_report(200, 503, {}, 0.2, None)["ok"]
    assert not dep.smoke_report(200, 200, {"choices": [{"text": "  "}]}, 1.0, None)["ok"]
