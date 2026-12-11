"""Bird S retrain inside an OVHcloud AI Training job: train → bench old vs new (deploy gate) → merge → GGUF (option).

Launched by ``scripts/ovh_pipeline.py train`` (or ``smoke``); never by hand on a paid GPU. The job sees two Object
Storage volumes:

- ``/workspace/data`` (read-only, cached): ``code.tar.gz`` (the ``birds`` package and ``jobs/``, extracted to
  /tmp/code before this script runs), ``mix/train.jsonl[.gz]`` + ``mix/eval.jsonl`` (scripts/build_mix_v2.py),
  ``bench/bench.jsonl`` (the offline benchmark), ``old-adapter/`` (the adapter now in production, Bird S v1);
- ``/workspace/output`` (read-write): everything this run writes, synced back to the bucket when the job ends
  (FINALIZING) and on demand (``ovh_pipeline.py sync``: a datasync « push » of the running job, mid-run checkpoints).

Phases, each one logged and written to ``<out>/report.json``:

1. ``train``: ``jobs/bird_job.py train`` (LoRA, best adapter on eval loss, checkpoints every ``--eval-steps``),
   stopped cleanly by ``--time-budget`` minutes, well inside the job's ``timeout`` (the hard cost cap);
2. ``bench``: the same offline benchmark for the old adapter and the new one (``bird_job.py bench``); the gate
   passes when the new overall score is not below the old one by more than ``--tolerance`` and no suite drops more
   than ``--max-suite-drop``. The gate decides whether the run is deployable; it never blocks the training;
3. ``merge``: ``jobs/merge_job.py`` (full checkpoint, same layout as the base) when the gate passes or ``--merge
   always``;
4. ``gguf`` (``--gguf``): llama.cpp's converter at a pinned tag, q8_0; a failure there is reported, never fatal.

Nothing here holds a secret: the base model is public (no Hugging Face token reaches OVH), the old adapter and the
data come from the bucket.
"""

from __future__ import annotations

import argparse
import gzip
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
T0 = time.time()
LLAMA_CPP_TAG = "b6100"  # pinned converter (GGUF step only)


def log(*x):
    print(f"[ovh_job {round(time.time() - T0)}s]", *x, flush=True)


def run(cmd: list[str], env: dict | None = None, timeout: float | None = None) -> int:
    log("$", " ".join(cmd))
    try:
        return subprocess.run(cmd, env=env, timeout=timeout).returncode
    except subprocess.TimeoutExpired:
        log("stopped after", timeout, "s:", cmd[1] if len(cmd) > 1 else cmd[0])
        return 124


def wait(proc, deadline: float | None) -> int:
    """The process's exit code; past the deadline it is stopped and 124 is returned."""
    try:
        return proc.wait(None if deadline is None else max(1.0, deadline - time.time()))
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait()
        return 124


def gpu_count() -> int:
    """The cards this job sees (nvidia-smi: the orchestrator itself never initialises CUDA)."""
    try:
        got = subprocess.run(["nvidia-smi", "--query-gpu=index", "--format=csv,noheader"], capture_output=True,
                             text=True, timeout=30)  # fmt: skip
        return max(1, len([x for x in got.stdout.splitlines() if x.strip()])) if got.returncode == 0 else 1
    except (OSError, subprocess.SubprocessError):
        return 1


def prepare_data(src: Path, dst: Path, head: int = 0) -> Path:
    """train.jsonl(.gz) and eval.jsonl into a local folder (bird_job reads plain JSONL). ``head``: only the first
    lines of the train set (a v3 mix is ordered for it: every addition, then the base in a random order)."""
    dst.mkdir(parents=True, exist_ok=True)
    for name in ("train.jsonl", "eval.jsonl"):
        gz, plain = src / (name + ".gz"), src / name
        if (gz.exists() or plain.exists()) and head and name == "train.jsonl":
            with (gzip.open(gz, "rb") if gz.exists() else plain.open("rb")) as fi, (dst / name).open("wb") as fo:
                for i, line in enumerate(fi):
                    if i >= head:
                        break
                    fo.write(line)
        elif gz.exists():
            with gzip.open(gz, "rb") as fi, (dst / name).open("wb") as fo:
                shutil.copyfileobj(fi, fo, 1 << 24)
        elif plain.exists():
            shutil.copyfile(plain, dst / name)
        elif name == "train.jsonl":
            raise SystemExit(f"no {name}(.gz) in {src}")
    log("data ready", {p.name: p.stat().st_size for p in dst.iterdir()})
    return dst


def gate(old: dict | None, new: dict, tolerance: float, max_drop: float) -> dict:
    """Deploy decision from two ``bench_<tag>.json`` reports (``scores`` of birds.scoring.aggregate)."""
    n = new["scores"]
    if old is None:
        return {"deploy": n.get("overall") is not None, "reason": "no old adapter to compare with",
                "new_overall": n.get("overall")}  # fmt: skip
    o = old["scores"]
    drops = {s: round(n["suites"][s]["score"] - v["score"], 4) for s, v in o["suites"].items()
             if s in n["suites"] and v["score"] is not None and n["suites"][s]["score"] is not None}  # fmt: skip
    worst = min(drops.items(), key=lambda kv: kv[1]) if drops else (None, 0.0)
    delta = round((n.get("overall") or 0) - (o.get("overall") or 0), 4)
    ok = delta >= -tolerance and worst[1] >= -max_drop
    reason = "ok" if ok else (f"overall {delta:+.4f} < -{tolerance}" if delta < -tolerance
                              else f"suite {worst[0]} {worst[1]:+.4f} < -{max_drop}")  # fmt: skip
    return {"deploy": ok, "reason": reason, "old_overall": o.get("overall"), "new_overall": n.get("overall"),
            "delta_overall": delta, "suite_deltas": drops, "worst_suite": worst[0]}  # fmt: skip


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--data", default="/workspace/data/mix")
    ap.add_argument("--bench", default="/workspace/data/bench/bench.jsonl")
    ap.add_argument("--old-adapter", default="/workspace/data/old-adapter")
    ap.add_argument("--out", default="/workspace/output")
    ap.add_argument("--model", default="Qwen/Qwen3.5-4B")
    ap.add_argument("--tokenizer", default="", help="see jobs/bird_job.py")
    ap.add_argument("--trust-remote-code", action="store_true")
    ap.add_argument("--model-class", default="causal")
    ap.add_argument("--lora-targets", default="")
    ap.add_argument("--lora-exclude", default="")
    ap.add_argument("--cpu-modules", default="")
    ap.add_argument("--min-max-len", type=int, default=0)
    ap.add_argument("--priority-sources", default="")
    ap.add_argument("--priority-span", type=float, default=0.4)
    ap.add_argument("--bench-minutes", type=float, default=0, help="wall-clock cap of the bench phase: the "
                    "processes are stopped beyond it and the gate says the bench is incomplete (0: no cap)")  # fmt: skip
    ap.add_argument("--gguf-name", default="", help="file name of the GGUF (default: from --model)")
    ap.add_argument("--epochs", type=float, default=1.0)
    ap.add_argument("--time-budget", type=float, default=0, help="training minutes (clean stop)")
    ap.add_argument("--max-steps", type=int, default=-1)
    ap.add_argument("--max-examples", type=int, default=0)
    ap.add_argument("--max-len", type=int, default=6144)
    ap.add_argument("--batch-tokens", type=int, default=16384)
    ap.add_argument("--grad-accum", type=int, default=4)
    ap.add_argument("--lr", type=float, default=2e-4)
    ap.add_argument("--warmup", type=float, default=0.05)
    ap.add_argument("--no-grad-checkpointing", action="store_true", help="faster, far more GPU memory")
    ap.add_argument("--baseline", default="", help="bench report of the model in production, on the same bench "
                    "file: the gate's « old » side, instead of benching --old-adapter")  # fmt: skip
    ap.add_argument("--old-model", default="", help="a full checkpoint (the weights in production): benched in "
                    "this job as the gate's « old » side, on another card while the new adapter is benched")  # fmt: skip
    ap.add_argument("--head-records", type=int, default=0, help="train on the first N records of the file (0: all)")
    ap.add_argument("--gpus", type=int, default=0, help="training processes, one per card (0: every card seen)")
    ap.add_argument("--log-steps", type=int, default=25)
    ap.add_argument("--lora-r", type=int, default=64)
    ap.add_argument("--lora-alpha", type=float, default=64)
    ap.add_argument("--eval-steps", type=int, default=400)
    ap.add_argument("--bench-limit", type=int, default=800, help="items per adapter (0: all)")
    ap.add_argument("--tolerance", type=float, default=0.01)
    ap.add_argument("--max-suite-drop", type=float, default=0.05)
    ap.add_argument("--merge", choices=["gate", "always", "never"], default="gate")
    ap.add_argument("--gguf", action="store_true")
    ap.add_argument("--skip-bench", action="store_true")
    a = ap.parse_args(argv)

    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    report: dict = {"args": vars(a), "phases": {}}

    def save():
        (out / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), "utf-8")

    py = sys.executable
    # what depends on the base model, passed as is to every training and bench process
    base = ["--model-class", a.model_class] + (["--tokenizer", a.tokenizer] if a.tokenizer else []) + (
        ["--trust-remote-code"] if a.trust_remote_code else []) + (
        ["--cpu-modules", a.cpu_modules] if a.cpu_modules else [])
    gpus = a.gpus or gpu_count()
    missing = [x for x in (a.bench, a.old_model and str(Path(a.old_model) / "config.json"), a.baseline) if x
               and not a.skip_bench and not Path(x).exists()]  # fmt: skip
    if missing:  # before the model is loaded: a job that cannot be gated is not paid for
        log("missing input:", missing)
        return 2
    data = prepare_data(Path(a.data), Path("/tmp/bird_data"), a.head_records)
    if not Path(a.model).exists():  # the base weights, fetched once: the training processes then read the cache
        t = time.time()
        rc = run([py, "-c", "import sys; from huggingface_hub import snapshot_download; snapshot_download(sys.argv[1], max_workers=32)",
                  a.model])  # fmt: skip
        log("base weights", a.model, "rc", rc, "seconds", round(time.time() - t))
        if rc != 0:
            return 2
    t = time.time()
    # several cards: one training process per card (torchrun), gradients averaged at every step (jobs/bird_job.py)
    launcher = [py, "-m", "torch.distributed.run", "--nproc_per_node", str(gpus)] if gpus > 1 else [py]
    log("training on", gpus, "card(s)")
    cmd = launcher + [str(HERE / "bird_job.py"), "train", "--model", a.model, "--data", str(data), "--out", str(out / "run"),
           "--epochs", str(a.epochs), "--time-budget", str(a.time_budget), "--max-steps", str(a.max_steps),
           "--max-examples", str(a.max_examples), "--max-len", str(a.max_len), "--batch-tokens", str(a.batch_tokens),
           "--grad-accum", str(a.grad_accum), "--lr", str(a.lr), "--lora-r", str(a.lora_r),
           "--lora-alpha", str(a.lora_alpha), "--eval-steps", str(a.eval_steps), "--warmup", str(a.warmup),
           "--log-steps", str(a.log_steps), "--tag", "v2"] + base + (
               ["--lora-targets", a.lora_targets] if a.lora_targets else []) + (
               ["--lora-exclude", a.lora_exclude] if a.lora_exclude else []) + (
               ["--min-max-len", str(a.min_max_len)] if a.min_max_len else []) + (
               ["--priority-sources", a.priority_sources, "--priority-span", str(a.priority_span)]
               if a.priority_sources else []) + (["--no-grad-checkpointing"] if a.no_grad_checkpointing else [])  # fmt: skip
    rc = run(cmd)
    report["phases"]["train"] = {"rc": rc, "minutes": round((time.time() - t) / 60, 1)}
    save()
    if (out / "run" / "FIT_REFUSED.json").exists():
        log("the cards do not hold conversations of --min-max-len tokens: stopped before step 1 (exit 4)")
        return 4
    best = out / "run" / "adapter-best"
    if not best.exists():
        best = out / "run" / "adapter-last"
    if rc != 0 or not best.exists():
        log("training failed: no adapter")
        return 1

    deploy = a.merge == "always"
    if not a.skip_bench and Path(a.bench).exists():
        t = time.time()
        reports = {}
        deadline = t + a.bench_minutes * 60 if a.bench_minutes else None
        baseline = Path(a.baseline) if a.baseline else None
        if baseline and baseline.exists() and not a.bench_limit:  # a sampled bench does not compare with a full report
            reports["old"] = json.loads(baseline.read_text("utf-8"))
            shutil.copyfile(baseline, out / "bench_old.json")
            log("baseline report", baseline, reports["old"].get("scores", {}).get("overall"))
        todo = []
        for tag, adapter in (("old", Path(a.old_adapter)), ("new", best)):
            if tag in reports:
                continue
            bcmd = [py, str(HERE / "bird_job.py"), "bench", "--bench", a.bench, "--bench-limit", str(a.bench_limit),
                    "--out", str(out), "--tag", tag] + base  # fmt: skip
            if tag == "old" and a.old_model:  # the weights in production, whole: no adapter to load
                bcmd += ["--model", a.old_model]
            elif tag == "old" and not (adapter / "adapter_config.json").exists():
                log("no old adapter at", adapter)
                continue
            else:
                bcmd += ["--model", a.model, "--adapter", str(adapter)]
            todo.append((tag, bcmd))
        if gpus > 1 and todo:
            # every card works: the sides share the cards, each side cut in shards (one process per card)
            per = max(1, gpus // len(todo))
            procs, card = [], 0
            for tag, c in todo:
                for i in range(per):
                    procs.append((tag, subprocess.Popen(c + ["--shard", f"{i}/{per}"],
                                                        env={**os.environ, "CUDA_VISIBLE_DEVICES": str(card % gpus)})))  # fmt: skip
                    card += 1
            codes: dict = {}
            for tag, p in procs:
                codes[tag] = max(codes.get(tag, 0), wait(p, deadline))
            done = []
            for tag, _c in todo:
                rc = codes[tag] or run([py, str(HERE / "bird_job.py"), "bench-merge", "--out", str(out), "--tag", tag,
                                        "--shards", str(per)])  # fmt: skip
                done.append((tag, rc))
        else:
            done = [(tag, run(c, timeout=None if deadline is None else max(1.0, deadline - time.time()))) for tag, c in todo]
        for tag, rc in done:
            if rc == 0 and (out / f"bench_{tag}.json").exists():
                reports[tag] = json.loads((out / f"bench_{tag}.json").read_text("utf-8"))
        if "new" in reports:
            g = gate(reports.get("old"), reports["new"], a.tolerance, a.max_suite_drop)
            deploy = deploy or (a.merge == "gate" and g["deploy"])
            report["gate"] = g
            (out / "gate.json").write_text(json.dumps(g, ensure_ascii=False, indent=1), "utf-8")
            log("GATE", json.dumps(g, ensure_ascii=False))
        report["phases"]["bench"] = {"minutes": round((time.time() - t) / 60, 1), "tags": sorted(reports),
                                     "stopped_at_cap": [tag for tag, rc in done if rc == 124]}  # fmt: skip
        save()

    if deploy and a.merge != "never":
        t = time.time()
        rc = run([py, str(HERE / "merge_job.py"), "--base", a.model, "--adapter", str(best), "--out",
                  str(out / "merged")], env={**os.environ, "FLUSH_WAIT": "0"})  # fmt: skip
        report["phases"]["merge"] = {"rc": rc, "minutes": round((time.time() - t) / 60, 1)}
        save()
        if rc == 0 and a.gguf:
            t = time.time()
            ok = (run(["git", "clone", "--depth", "1", "--branch", LLAMA_CPP_TAG,
                       "https://github.com/ggml-org/llama.cpp", "/tmp/llama.cpp"]) == 0
                  and run([py, "-m", "pip", "install", "-q", "gguf", "sentencepiece"]) == 0)  # fmt: skip
            (out / "gguf").mkdir(exist_ok=True)
            rc = run([py, "/tmp/llama.cpp/convert_hf_to_gguf.py", str(out / "merged"), "--outtype", "q8_0",
                      "--outfile", str(out / "gguf" / (a.gguf_name or Path(a.model).name.lower() + "-q8_0.gguf"))]) if ok else 1  # fmt: skip
            report["phases"]["gguf"] = {"rc": rc, "minutes": round((time.time() - t) / 60, 1)}
            save()
    else:
        log("merge skipped:", "gate failed" if a.merge == "gate" else a.merge)
    log("DONE", json.dumps(report["phases"]))
    save()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
