# /// script
# requires-python = ">=3.11"
# dependencies = ["torch", "transformers>=5.2", "peft>=0.17", "accelerate", "flash-linear-attention", "jsonschema"]
# ///
"""Bird job: LoRA fine-tuning and/or benchmark of a causal language model (``--model``). Runs on Hugging Face Jobs or locally.

  bench : python jobs/bird_job.py bench --model Qwen/Qwen3.5-4B --bench /bench/bench.jsonl --out /out/base
  train : python jobs/bird_job.py train --model Qwen/Qwen3.5-4B --data /dataset --out /out/bird-v0 \
              --bench /bench/bench.jsonl

On Jobs, scripts/build_job.py embeds the `birds` package in this file (PAYLOAD) so the job needs no
repository access. Volumes: dataset repos mounted read-only, a bucket mounted at /out for results.
"""

from __future__ import annotations

import argparse
import base64
import io
import json
import math
import os
import random
import shutil
import subprocess
import sys
import threading
import time
import zipfile
from pathlib import Path

PAYLOAD = ""  # filled by scripts/build_job.py (zip of the birds package, base64)
if PAYLOAD:
    zipfile.ZipFile(io.BytesIO(base64.b64decode(PAYLOAD))).extractall("/tmp/birds_pkg")
    sys.path.insert(0, "/tmp/birds_pkg")
else:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

EARLY_LOG_STEPS = (1, 2, 5, 10)  # tokens per second and memory in the first minutes: a slow run is stopped early
# what depends on the base model, set once from the command line (``set_load``): where the tokenizer and its chat
# template come from, whether the repository's own code may run, which Auto class loads the weights
LOAD = {"tokenizer": "", "trust": False, "cls": "causal", "cpu": ""}
# the default LoRA targets (--lora-targets replaces them): every weight matrix of a Qwen3.5 language model; the
# tiny in_proj_a/b gates are left alone
LORA_TARGETS = [
    "in_proj_qkv",
    "in_proj_z",
    "out_proj",
    "q_proj",
    "k_proj",
    "v_proj",
    "o_proj",
    "gate_proj",
    "up_proj",
    "down_proj",
]
T0 = time.time()


def log(*x):
    print(f"[{round(time.time() - T0)}s]", *x, flush=True)


class PowerMeter:
    """Integrates GPU power (nvidia-smi) into watt-hours. Reports None when no GPU is visible."""

    def __init__(self, period: float = 2.0):
        self.period, self.joules, self.samples, self._stop = period, 0.0, 0, threading.Event()
        self._t = threading.Thread(target=self._run, daemon=True)

    def _read(self) -> float | None:
        try:
            out = subprocess.run(
                ["nvidia-smi", "--query-gpu=power.draw", "--format=csv,noheader,nounits"],
                capture_output=True,
                text=True,
                timeout=5,
            ).stdout
            return sum(float(x) for x in out.split())
        except (OSError, ValueError, subprocess.SubprocessError):
            return None

    def _run(self):
        last = time.time()
        while not self._stop.wait(self.period):
            w, now = self._read(), time.time()
            if w is not None:
                self.joules += w * (now - last)
                self.samples += 1
            last = now

    def __enter__(self):
        self._t.start()
        return self

    def __exit__(self, *a):
        self._stop.set()

    @property
    def wh(self) -> float | None:
        return round(self.joules / 3600, 3) if self.samples else None


def save_tree(src: Path, dst: Path):
    """Copy a directory to the mounted bucket, file by file (FUSE-friendly)."""
    for f in sorted(p for p in src.rglob("*") if p.is_file()):
        d = dst / f.relative_to(src)
        d.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(f, d)
        try:
            fd = os.open(d, os.O_RDONLY)
            os.fsync(fd)
            os.close(fd)
        except OSError:
            pass


def write_json(path: Path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = Path("/tmp") / f"{path.name}.{os.getpid()}"
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=1), encoding="utf-8")
    shutil.copyfile(tmp, path)


def read_jsonl(path) -> list[dict]:
    with open(path, encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def set_load(a) -> None:
    """The model-dependent loading options, from the parsed arguments (bird_job and bird_dpo share them)."""
    LOAD.update(tokenizer=getattr(a, "tokenizer", "") or "", trust=bool(getattr(a, "trust_remote_code", False)),
                cls=getattr(a, "model_class", "causal") or "causal", cpu=getattr(a, "cpu_modules", "") or "")  # fmt: skip


def place(model, dev: str):
    """The model on its card, except the modules of ``--cpu-modules`` (dotted names): a huge embedding table that is
    only looked up can stay in RAM when the model's own forward pass moves ids and results between devices. Each
    such module goes to the card never: the rest is moved piece by piece around it."""
    import torch

    names = [x.strip() for x in LOAD["cpu"].split(",") if x.strip()]
    if dev == "cpu" or not names:
        return model.to(dev)
    known = dict(model.named_modules())
    missing = [n for n in names if n not in known]
    if missing:
        raise SystemExit(f"--cpu-modules: no such module: {missing}")
    keep = tuple(names)

    def move(mod, prefix: str):
        if prefix in keep:
            return
        if not any(k.startswith(prefix + ".") for k in keep) and prefix:
            mod.to(dev)
            return
        for key, p in mod._parameters.items():
            if p is not None:
                mod._parameters[key] = torch.nn.Parameter(p.data.to(dev), requires_grad=p.requires_grad)
        for key, b in mod._buffers.items():
            if b is not None:
                mod._buffers[key] = b.to(dev)
        for name, child in mod.named_children():
            move(child, f"{prefix}.{name}" if prefix else name)

    move(model, "")
    log("kept in RAM:", names)
    return model


def checkpointing(model, on: bool = True) -> str:
    """Turn on (or off) the recomputation of activations in the backward pass, whatever the family calls it. It only
    acts on a model in training mode."""
    model = model.get_base_model() if hasattr(model, "get_base_model") else model
    if not on:
        for name in ("activation_checkpointing_disable", "gradient_checkpointing_disable"):
            if hasattr(model, name):
                getattr(model, name)()
                return name
        return ""
    for name in ("activation_checkpointing_enable", "gradient_checkpointing_enable"):
        fn = getattr(model, name, None)
        if fn is None:
            continue
        try:
            fn()
        except Exception as exc:  # noqa: BLE001 - the next name is tried, the failure is logged
            log(name, "failed:", type(exc).__name__, str(exc)[:200])
            continue
        if hasattr(model, "enable_input_require_grads"):
            model.enable_input_require_grads()
        return name
    raise SystemExit("this model has no activation checkpointing: run with --no-grad-checkpointing")


def lora_targets(spec: str = ""):
    """``--lora-targets``: '' is the default list, 'all-linear' PEFT's keyword, else comma-separated module names."""
    spec = (spec or "").strip()
    if not spec:
        return list(LORA_TARGETS)
    if spec == "all-linear":
        return spec
    names = [x.strip() for x in spec.split(",") if x.strip()]
    if not names:
        raise SystemExit("--lora-targets: no module name")
    return names


def load_tokenizer(name: str):
    """The tokenizer and its chat template: the one place that knows where they come from. ``LOAD["tokenizer"]`` is a
    directory or repository of its own, or ``sub:<folder>`` for a folder of the model's repository (a model whose
    main tokenizer needs its own code often ships a plain tokenizer.json + chat_template.jinja beside it)."""
    from transformers import AutoTokenizer

    src, kw = LOAD["tokenizer"], {"trust_remote_code": True} if LOAD["trust"] else {}
    if src.startswith("sub:"):
        tok = AutoTokenizer.from_pretrained(name, subfolder=src[4:], **kw)
    else:
        tok = AutoTokenizer.from_pretrained(src or name, **kw)
    if tok.pad_token is None:
        tok.pad_token = tok.eos_token or "<|endoftext|>"
    if not getattr(tok, "chat_template", None):
        raise SystemExit(f"tokenizer of {src or name}: no chat template (see --tokenizer)")
    return tok


def model_class():
    import transformers

    return getattr(transformers, {"causal": "AutoModelForCausalLM", "image-text": "AutoModelForImageTextToText",
                                  "auto": "AutoModel"}[LOAD["cls"]])  # fmt: skip


def load_model(name: str, adapter: str | None, train: bool):
    import torch

    dev = "cuda" if torch.cuda.is_available() else "cpu"
    tok = load_tokenizer(name)
    kw = {"trust_remote_code": True} if LOAD["trust"] else {}
    # low_cpu_mem_usage: the weights go from the files to memory once (a 100 GB base is never held twice)
    model = model_class().from_pretrained(name, dtype=torch.bfloat16 if dev == "cuda" else torch.float32,
                                          low_cpu_mem_usage=True, **kw)
    if adapter:
        from peft import PeftModel

        model = PeftModel.from_pretrained(model, adapter, is_trainable=train)
        if not train:
            model = model.merge_and_unload()
    model = place(model, dev)
    log("model", name, type(model).__name__, "device", dev, "adapter", adapter)
    return tok, model, dev


# ------------------------------------------------------------------ benchmark
def run_bench(tok, model, dev, items: list[dict], batch_tokens: int, tag: str, out: Path) -> dict:
    """Generate one answer per benchmark item (greedy), score it, write <out>/bench_<tag>.json."""
    import torch

    from birds.parse import parse_output
    from birds.render import prompt
    from birds.scoring import aggregate, score

    stop = [tok.convert_tokens_to_ids("<|im_end|>"), tok.convert_tokens_to_ids("<|endoftext|>")]
    tok.padding_side = "left"
    enc = []
    for it in items:
        ids = tok(prompt(tok, it["messages"], it.get("tools"), bool(it.get("thinking"))), add_special_tokens=False)[
            "input_ids"
        ]
        enc.append((it, ids))
    enc.sort(key=lambda x: (x[0]["max_new_tokens"], len(x[1])))
    batches, cur = [], []
    for it, ids in enc:
        # a batch costs (prompt + generation) tokens per row; rows share the same max_new_tokens
        if cur and (
            cur[0][0]["max_new_tokens"] != it["max_new_tokens"]
            or (len(cur) + 1) * (len(ids) + it["max_new_tokens"]) > batch_tokens
        ):
            batches.append(cur)
            cur = []
        cur.append((it, ids))
    if cur:
        batches.append(cur)
    log(f"bench {tag}: {len(items)} items in {len(batches)} batches")
    model.eval()
    results, gen_tokens, t_start = [], 0, time.time()
    with PowerMeter() as pm, torch.no_grad():
        for bi, batch in enumerate(batches):
            width = max(len(ids) for _, ids in batch)
            inp = torch.full((len(batch), width), tok.pad_token_id, dtype=torch.long)
            att = torch.zeros((len(batch), width), dtype=torch.long)
            for r, (_, ids) in enumerate(batch):
                inp[r, width - len(ids) :] = torch.tensor(ids)
                att[r, width - len(ids) :] = 1
            gen = model.generate(
                input_ids=inp.to(dev),
                attention_mask=att.to(dev),
                do_sample=False,
                max_new_tokens=batch[0][0]["max_new_tokens"],
                eos_token_id=stop,
                pad_token_id=tok.pad_token_id,
            )
            for r, (it, _) in enumerate(batch):
                new = gen[r, width:].tolist()
                cut = next((k for k, t in enumerate(new) if t in stop), len(new))
                gen_tokens += cut
                text = tok.decode(new[:cut], skip_special_tokens=False)
                if it.get("thinking") and "</think>" not in text:
                    text = "<think>" + text + "</think>"  # ran out of budget while reasoning: no answer
                parsed = parse_output(text)
                s = score(it, parsed)
                results.append(
                    {
                        "id": it["id"],
                        "suite": it["suite"],
                        "lang": it["lang"],
                        "score": s["score"],
                        "detail": s.get("detail"),
                        "output": text[-3000:],
                        "tokens": cut,
                    }
                )
            if bi % 10 == 0:
                log(f"  batch {bi + 1}/{len(batches)} rows {len(results)}")
    secs = time.time() - t_start
    report = {
        "tag": tag,
        "n": len(results),
        "seconds": round(secs),
        "generated_tokens": gen_tokens,
        "tokens_per_second": round(gen_tokens / max(secs, 1e-9), 1),
        "energy_wh": pm.wh,
        "wh_per_1k_generated_tokens": round(pm.wh / gen_tokens * 1000, 4) if pm.wh and gen_tokens else None,
        "scores": aggregate(results),
    }
    write_json(out / f"bench_{tag}.json", {**report, "results": results})
    log("BENCH", tag, json.dumps({k: v for k, v in report.items()}, ensure_ascii=False))
    return report


def shard_items(items: list[dict], shard: str) -> list[dict]:
    """The items of shard ``i/n``: sorted by generation budget and prompt size, then every n-th, so the shards cost
    about the same and each card finishes at about the same time."""
    i, n = (int(x) for x in shard.split("/"))
    order = sorted(items, key=lambda it: (it["max_new_tokens"], len(json.dumps(it["messages"])), it["id"]))
    return order[i::n]


def merge_bench(out: Path, tag: str, shards: int) -> dict:
    """bench_<tag>.json from the reports of the shards (every item once, the scores aggregated again)."""
    from birds.scoring import aggregate

    parts = [json.loads((out / f"bench_{tag}.shard{i}.json").read_text("utf-8")) for i in range(shards)]
    results = [r for p in parts for r in p["results"]]
    if len({r["id"] for r in results}) != len(results):
        raise SystemExit("bench shards overlap")
    gen = sum(p["generated_tokens"] for p in parts)
    wh = [p.get("energy_wh") for p in parts]
    report = {"tag": tag, "n": len(results), "seconds": max(p["seconds"] for p in parts), "shards": shards,
              "generated_tokens": gen, "tokens_per_second": round(sum(p["tokens_per_second"] for p in parts), 1),
              "energy_wh": round(sum(wh), 2) if all(isinstance(x, (int, float)) for x in wh) else None,
              "scores": aggregate(results)}  # fmt: skip
    write_json(out / f"bench_{tag}.json", {**report, "results": results})
    log("BENCH", tag, json.dumps(report, ensure_ascii=False))
    return report


# ------------------------------------------------------------------ training
def make_batches(examples: list[dict], batch_tokens: int, rng: random.Random) -> list[list[dict]]:
    """Length-bucketed batches of at most `batch_tokens` padded tokens, in random order."""
    exs = sorted(examples, key=lambda e: len(e["input_ids"]))
    out, cur = [], []
    for e in exs:
        if cur and (len(cur) + 1) * len(e["input_ids"]) > batch_tokens:
            out.append(cur)
            cur = []
        cur.append(e)
    if cur:
        out.append(cur)
    rng.shuffle(out)
    return out


def prioritise(batches: list[list[dict]], sources: set[str], span: float, rng: random.Random) -> list[list[dict]]:
    """The shuffled epoch with the batches of the priority sources spread over its first ``span`` share only (mixed
    with the others, which stay spread over the whole epoch): a run stopped by its time budget after that share
    has seen every priority example and a uniform sample of the rest."""
    if not sources or not 0 < span < 1:
        return batches

    def first(b) -> bool:
        return 2 * sum(1 for e in b if e.get("source") in sources) > len(b)

    flags = [first(b) for b in batches]
    n, p = len(batches), sum(flags)
    # the share of the shuffle keys given to the priority batches so that they end at ``span`` of the positions
    k = (span * n - p) / max(n - p, 1)
    k = k if k > 0 else span  # more priority batches than the span holds: they simply come earlier on average
    keyed = [(rng.random() * (k if f else 1.0), i) for i, f in enumerate(flags)]
    return [batches[i] for _k, i in sorted(keyed)]


def collate(group, pad_id, dev):
    import torch

    from birds.render import IGNORE

    width = max(len(e["input_ids"]) for e in group)
    ids = torch.full((len(group), width), pad_id, dtype=torch.long)
    lab = torch.full((len(group), width), IGNORE, dtype=torch.long)
    att = torch.zeros((len(group), width), dtype=torch.long)
    for i, e in enumerate(group):
        n = len(e["input_ids"])
        ids[i, :n] = torch.tensor(e["input_ids"])
        lab[i, :n] = torch.tensor(e["labels"])
        att[i, :n] = 1
    return ids.to(dev), lab.to(dev), att.to(dev)


_ENC = None  # (tokenizer, max_len), set by encode_file and inherited by the forked workers


def _encode_one(r: dict) -> tuple[list[dict], int]:
    from birds.render import encode, expand

    tok, max_len = _ENC
    encs, dropped = [], 0
    for ex in expand(r):
        e = encode(tok, ex, max_len)
        if e is None:
            dropped += 1
            continue
        e["source"] = r["source"]
        encs.append(e)
    return encs, dropped


def encode_file(tok, path, max_len: int, limit: int, seed: int, workers: int = 0) -> tuple[list[dict], dict]:
    from birds.render import IGNORE

    recs = read_jsonl(path)
    if limit:
        recs = random.Random(seed).sample(recs, min(limit, len(recs)))
    out, dropped = [], 0
    global _ENC
    _ENC = (tok, max_len)
    workers = min(workers or os.cpu_count() or 1, 32)
    if len(recs) > 2000 and workers > 1:
        # tokenizing ~100k conversations through the chat template takes ~10 min on one core while the GPU waits
        import multiprocessing as mp

        os.environ["TOKENIZERS_PARALLELISM"] = "false"
        with mp.get_context("fork").Pool(workers) as pool:
            parts = pool.map(_encode_one, recs, chunksize=256)
    else:
        parts = [_encode_one(r) for r in recs]
    for encs, d in parts:
        out.extend(encs)
        dropped += d
    stats = {
        "records": len(recs),
        "examples": len(out),
        "dropped": dropped,
        "tokens": sum(len(e["input_ids"]) for e in out),
        "label_tokens": sum(sum(x != IGNORE for x in e["labels"]) for e in out),
    }
    return out, stats


def body_and_head(model):
    """(the network that returns the hidden states, the output layer) of a causal model, whatever its family: the
    module named by ``base_model_prefix`` (``model`` for Qwen) and ``get_output_embeddings()``. (model, None) when
    the architecture does not expose them: the caller then runs the plain forward pass."""
    core = model.get_base_model() if hasattr(model, "get_base_model") else model
    body = getattr(core, getattr(core, "base_model_prefix", "") or "model", None)
    if body is None or body is core:
        body = getattr(core, "model", None)
    head = core.get_output_embeddings() if hasattr(core, "get_output_embeddings") else getattr(core, "lm_head", None)
    if body is None or head is None:
        return core, None
    return body, head


def label_losses(model, ids, lab, att):
    """Loss of every label token of the batch: (losses, row index of each).

    The vocabulary has 248k entries, so logits are computed only where there is something to learn
    (the hidden state just before each label token), not for every position of the batch.
    """
    import torch

    from birds.render import IGNORE

    body, head = body_and_head(model)
    keep = lab[:, 1:] != IGNORE
    rows = keep.nonzero()[:, 0]
    if head is None:  # an architecture without a separate output layer: the whole forward pass, then the labels
        logits = body(input_ids=ids, attention_mask=att).logits[:, :-1][keep]
    else:
        hidden = body(input_ids=ids, attention_mask=att).last_hidden_state
        logits = head(hidden[:, :-1][keep])
    return torch.nn.functional.cross_entropy(logits.float(), lab[:, 1:][keep], reduction="none"), rows


def evaluate(model, eval_batches, pad_id, dev, dist=None, rank: int = 0, world: int = 1) -> dict:
    """Mean loss per label token, overall and per source. On several cards every rank scores its share of the
    batches and the sums are added up: no card idles during an evaluation."""
    import torch

    model.eval()
    tot, n, per = 0.0, 0, {}
    sources = sorted({e["source"] for g in eval_batches for e in g})
    with torch.no_grad():
        for g in eval_batches[rank::world] if world > 1 else eval_batches:
            ids, lab, att = collate(g, pad_id, dev)
            losses, rows = label_losses(model, ids, lab, att)
            sums = torch.zeros(len(g), device=losses.device).index_add_(0, rows, losses)
            cnts = torch.bincount(rows, minlength=len(g))
            for i, e in enumerate(g):
                s, c = sums[i].item(), cnts[i].item()
                tot, n = tot + s, n + c
                a = per.setdefault(e["source"], [0.0, 0])
                a[0], a[1] = a[0] + s, a[1] + c
    model.train()
    if world > 1:
        box = torch.zeros(2 + 2 * len(sources), dtype=torch.float64, device=dev)
        box[0], box[1] = tot, n
        for i, src in enumerate(sources):
            box[2 + 2 * i], box[3 + 2 * i] = per.get(src, [0.0, 0])
        dist.all_reduce(box)
        tot, n = box[0].item(), box[1].item()
        per = {src: [box[2 + 2 * i].item(), box[3 + 2 * i].item()] for i, src in enumerate(sources)}
    return {
        "loss": round(tot / max(n, 1), 4),
        "by_source": {k: round(v[0] / max(v[1], 1), 4) for k, v in sorted(per.items())},
    }


def dist_env() -> tuple[int, int]:
    """(rank, world size) of this process: (0, 1) unless started by ``python -m torch.distributed.run`` (torchrun),
    which sets RANK and WORLD_SIZE, one process per GPU."""
    world = int(os.environ.get("WORLD_SIZE", "1") or 1)
    return (int(os.environ.get("RANK", "0") or 0), world) if world > 1 else (0, 1)


def dist_init():
    """Join the process group (NCCL on GPUs, gloo on CPU) and take this rank's own card."""
    import torch
    import torch.distributed as dist

    if not dist.is_initialized():
        dist.init_process_group("nccl" if torch.cuda.is_available() else "gloo")
    if torch.cuda.is_available():
        torch.cuda.set_device(int(os.environ.get("LOCAL_RANK", os.environ.get("RANK", "0"))))
    return dist


def rank_batches(batches: list, start: int, rank: int, world: int, accum: int) -> list:
    """The batches of one optimizer step for this rank: every rank holds the same shuffled list and takes every
    ``world``-th batch of the step's ``accum * world`` consecutive ones, so no batch is seen twice in an epoch."""
    return [batches[start + i * world + rank] for i in range(accum)]


def padded(batch: list[dict]) -> int:
    """Padded tokens of a batch: what its forward pass costs in time and memory."""
    return len(batch) * max(len(e["input_ids"]) for e in batch)


def step_groups(batches: list, per_step: int, window: int = 4) -> list[list]:
    """The epoch as optimizer steps of ``per_step`` batches of about the same cost, so that no card waits for
    another at the gradient average: within windows of ``window`` steps of the shuffled list, the batches are
    sorted by padded tokens and cut into steps. The tail shorter than a step waits for the next shuffle."""
    out = []
    n = len(batches) // per_step * per_step
    if window <= 0:  # the shuffled order as it is (what a single card sees with the same accumulation)
        return [batches[i : i + per_step] for i in range(0, n, per_step)]
    for w in range(0, n, per_step * window):
        chunk = sorted(batches[w : min(w + per_step * window, n)], key=padded)
        out += [chunk[i : i + per_step] for i in range(0, len(chunk), per_step)]
    return out


def gpu_sample() -> list[dict] | None:
    """Utilisation and memory of every card right now (nvidia-smi), for the log: are all the cards working?"""
    if not shutil.which("nvidia-smi"):
        return None
    try:
        got = subprocess.run(["nvidia-smi", "--query-gpu=index,utilization.gpu,memory.used",
                              "--format=csv,noheader,nounits"], capture_output=True, text=True, timeout=10)  # fmt: skip
        rows = [[x.strip() for x in line.split(",")] for line in got.stdout.splitlines() if line.strip()]
        return [{"card": int(r[0]), "util_pct": int(r[1]), "mem_gb": round(int(r[2]) / 1024, 1)} for r in rows]
    except (OSError, ValueError, IndexError, subprocess.SubprocessError):
        return None


def backward_batch(model, batch, pad_id, dev, scale: float, state: dict) -> tuple[float, int]:
    """Forward and backward of one batch: (its loss, its tokens). A batch that does not fit the card is cut in two
    and retried (and so is every later batch of that size: ``state["limit"]``), instead of a job lost to one
    out-of-memory error; a single example that does not fit is skipped and counted."""
    import torch

    limit = state.get("limit")
    if limit and padded(batch) > limit and len(batch) > 1:
        half = len(batch) // 2
        la, ta = backward_batch(model, batch[:half], pad_id, dev, scale * half / len(batch), state)
        lb, tb = backward_batch(model, batch[half:], pad_id, dev, scale * (len(batch) - half) / len(batch), state)
        return (la * half + lb * (len(batch) - half)) / len(batch), ta + tb
    try:
        ids, lab, att = collate(batch, pad_id, dev)
        loss = label_losses(model, ids, lab, att)[0].mean()
        (loss * scale).backward()
        return loss.item(), int(att.sum())
    except torch.OutOfMemoryError:
        ids = lab = att = loss = None
        torch.cuda.empty_cache()
        if len(batch) == 1:
            state["skipped"] = state.get("skipped", 0) + 1
            log("out of memory on a single example of", padded(batch), "tokens: skipped")
            return 0.0, 0
        state["limit"] = min(state.get("limit") or padded(batch), padded(batch)) // 2 + 1
        state["splits"] = state.get("splits", 0) + 1
        log("out of memory on", padded(batch), "padded tokens: batches above", state["limit"], "are now cut in two")
        return backward_batch(model, batch, pad_id, dev, scale, state)


FIT_CAPS = (8192, 6144, 4096, 3072, 2048)
PLAIN_BELOW = 3072  # at this length and under, a card holds the activations: no recomputation, faster steps


def fit_ladder(max_len: int, batch_tokens: int, ckpt: bool) -> list[tuple[int, int, bool]]:
    """The settings tried in order before step 1, (max length, padded tokens per batch, checkpointing): the one asked,
    then one conversation per batch at that length, then shorter lengths; under ``PLAIN_BELOW`` tokens without
    checkpointing. The first that holds on every card is the run's setting."""
    out = [(max_len, max(batch_tokens, max_len), ckpt)]
    if batch_tokens > max_len:
        out.append((max_len, max_len, ckpt))
    for cap in FIT_CAPS:
        if cap < max_len:
            out.append((cap, cap, ckpt and cap > PLAIN_BELOW))
    return out


def fit_setting(ladder, examples: list[dict], fits) -> tuple[tuple[int, int, bool] | None, list[dict]]:
    """(the first setting of the ladder that ``fits(heaviest batch, checkpointing)``, what was tried)."""
    tried = []
    for cap, batch_tokens, ckpt in ladder:
        kept = [e for e in examples if len(e["input_ids"]) <= cap]
        if not kept:
            continue
        heavy = max(make_batches(kept, batch_tokens, random.Random(0)), key=padded)
        ok = bool(fits(heavy, ckpt))
        tried.append({"max_len": cap, "batch_tokens": batch_tokens, "checkpointing": ckpt, "probe_tokens": padded(heavy),
                      "fits": ok})  # fmt: skip
        if ok:
            return (cap, batch_tokens, ckpt), tried
    return None, tried


def sync_grads(params, dist, world: int):
    """Average the gradients of the trainable weights over the ranks (one all_reduce on a flat vector)."""
    import torch

    flat = torch.cat([(p.grad if p.grad is not None else torch.zeros_like(p)).reshape(-1) for p in params])
    dist.all_reduce(flat)
    flat /= world
    i = 0
    for p in params:
        n = p.numel()
        p.grad = flat[i : i + n].view_as(p).to(p.dtype).clone()
        i += n


def train(a):
    import torch
    from peft import LoraConfig, get_peft_model

    rank, world = dist_env()
    main_rank = rank == 0
    out, local = Path(a.out), Path(f"/tmp/bird_run{rank or ''}")
    local.mkdir(parents=True, exist_ok=True)
    dist = None
    if world > 1:
        # several cards: tokenize before any CUDA or process-group state exists (the encoder forks its workers),
        # every rank on its share of the cores; the same seed gives every rank the same examples and batches
        tok = load_tokenizer(a.model)
        workers = max(1, (os.cpu_count() or 1) // world)
        train_ex, st = encode_file(tok, Path(a.data) / "train.jsonl", a.max_len, a.max_examples, a.seed, workers)
        eval_ex, est = encode_file(tok, Path(a.data) / "eval.jsonl", a.max_len, a.max_eval, a.seed, workers)
        dist = dist_init()
        tok, model, dev = load_model(a.model, None, True)
    else:
        tok, model, dev = load_model(a.model, None, True)
        train_ex, st = encode_file(tok, Path(a.data) / "train.jsonl", a.max_len, a.max_examples, a.seed)
        eval_ex, est = encode_file(tok, Path(a.data) / "eval.jsonl", a.max_len, a.max_eval, a.seed)
    rng = random.Random(a.seed)
    log("rank", rank, "of", world, "train", st, "eval", est)

    model.config.use_cache = False
    if dev == "cuda" and a.grad_checkpointing:
        log("checkpointing:", checkpointing(model))
    cfg = LoraConfig(
        r=a.lora_r,
        lora_alpha=a.lora_alpha,
        lora_dropout=a.lora_dropout,
        target_modules=lora_targets(a.lora_targets),
        **({"exclude_modules": a.lora_exclude} if a.lora_exclude else {}),
        use_rslora=False,
        task_type="CAUSAL_LM",
    )
    model = get_peft_model(model, cfg)
    params = [p for p in model.parameters() if p.requires_grad]
    log("trainable params", sum(p.numel() for p in params), "of", sum(p.numel() for p in model.parameters()))
    if world > 1:  # every rank starts from rank 0's adapter, whatever its own random state
        with torch.no_grad():
            flat = torch.cat([p.detach().reshape(-1).float() for p in params])
            dist.broadcast(flat, 0)
            i = 0
            for p in params:
                p.copy_(flat[i : i + p.numel()].view_as(p).to(p.dtype))
                i += p.numel()
    opt = torch.optim.AdamW(params, lr=a.lr, weight_decay=a.weight_decay, betas=(0.9, 0.999))

    # the largest setting the cards hold, found before step 1 (never an out-of-memory stop an hour in): the heaviest
    # batch of each setting of the ladder goes forward and backward on every card, the first that holds everywhere wins
    model.train()
    fit = None
    if dev == "cuda" and a.auto_fit:
        state = {"ckpt": bool(a.grad_checkpointing)}

        def fits(batch, ckpt: bool) -> bool:
            if ckpt != state["ckpt"]:
                log("rank", rank, "checkpointing", "on" if ckpt else "off", checkpointing(model, ckpt))
                state["ckpt"] = ckpt
            ok = 1.0
            try:
                torch.cuda.reset_peak_memory_stats()
                ids, lab, att = collate(batch, tok.pad_token_id, dev)
                label_losses(model, ids, lab, att)[0].mean().backward()
            except torch.OutOfMemoryError:
                ok = 0.0
            ids = lab = att = None
            opt.zero_grad(set_to_none=True)
            peak = torch.cuda.max_memory_allocated() / 2**30
            torch.cuda.empty_cache()
            box = torch.tensor([ok], device=dev)
            if world > 1:
                dist.all_reduce(box, op=dist.ReduceOp.MIN)
            log("rank", rank, "fit probe:", padded(batch), "padded tokens, checkpointing", ckpt, "→",
                "fits" if ok else "OUT OF MEMORY", f"(peak {peak:.1f} GiB)", "all cards:", bool(box.item()))  # fmt: skip
            return bool(box.item())

        chosen, tried = fit_setting(fit_ladder(a.max_len, a.batch_tokens, bool(a.grad_checkpointing)), train_ex, fits)
        if chosen is None:
            raise SystemExit(f"no setting of the ladder fits the card: {tried}")
        cap, batch_tokens, ckpt = chosen
        if ckpt != state["ckpt"]:
            checkpointing(model, ckpt)
        all_ex, all_tok = len(train_ex), sum(len(e["input_ids"]) for e in train_ex)
        train_ex = [e for e in train_ex if len(e["input_ids"]) <= cap]
        eval_ex = [e for e in eval_ex if len(e["input_ids"]) <= cap]
        kept_tok = sum(len(e["input_ids"]) for e in train_ex)
        # the tokens of one optimizer step stay what the recipe asked: more batches per step when they are smaller
        accum = max(1, round(a.batch_tokens * a.grad_accum / batch_tokens))
        fit = {"asked": {"max_len": a.max_len, "batch_tokens": a.batch_tokens, "grad_accum": a.grad_accum,
                         "checkpointing": bool(a.grad_checkpointing)},
               "chosen": {"max_len": cap, "batch_tokens": batch_tokens, "grad_accum": accum, "checkpointing": ckpt},
               "dropped_examples": all_ex - len(train_ex), "dropped_examples_share": round(1 - len(train_ex) / max(all_ex, 1), 4),
               "dropped_tokens_share": round(1 - kept_tok / max(all_tok, 1), 4), "tried": tried}  # fmt: skip
        a.max_len, a.batch_tokens, a.grad_accum = cap, batch_tokens, accum
        if main_rank:
            log("FIT", json.dumps(fit))
        if cap < a.min_max_len:
            # the cards hold too little of the data for the run to be worth its price: stop now, before step 1
            if main_rank:
                write_json(out / "FIT_REFUSED.json", fit)
                log("FIT REFUSED: the largest length that fits,", cap, "is under --min-max-len", a.min_max_len,
                    "→ the run stops here, nothing is trained")  # fmt: skip
            if world > 1:
                dist.barrier()
                dist.destroy_process_group()
            raise SystemExit(4)
    first_sources = {x.strip() for x in a.priority_sources.split(",") if x.strip()}
    epoch_batches = prioritise(make_batches(train_ex, a.batch_tokens, rng), first_sources, a.priority_span, rng)
    eval_batches = make_batches(eval_ex, a.batch_tokens, random.Random(0))
    per_step = a.grad_accum * world  # batches of one optimizer step, all ranks together
    steps_per_epoch = math.ceil(len(epoch_batches) / per_step) if world == 1 else max(1, len(epoch_batches) // per_step)
    total = math.ceil(steps_per_epoch * a.epochs)
    if a.max_steps > 0:
        total = min(total, a.max_steps)
    warm = max(1, int(total * a.warmup))
    sched = torch.optim.lr_scheduler.LambdaLR(
        opt,
        lambda s: (
            min(1.0, (s + 1) / warm)
            * (a.min_lr_ratio + (1 - a.min_lr_ratio) * 0.5 * (1 + math.cos(math.pi * min(1.0, s / max(1, total)))))
        ),
    )
    plan = {
        "steps": total,
        "steps_per_epoch": steps_per_epoch,
        "batches_per_epoch": len(epoch_batches),
        "warmup_steps": warm,
        "world_size": world,
        "fit": fit,
        "args": vars(a),
        "train": st,
        "eval": est,
    }
    if main_rank:
        write_json(out / "plan.json", plan)
        log("plan", {k: plan[k] for k in ("steps", "steps_per_epoch", "batches_per_epoch", "warmup_steps", "world_size")})

    history, best, step, seen_tokens, bi = [], None, 0, 0, 0
    model.train()
    t_train = time.time()
    with PowerMeter() as pm:
        ev = evaluate(model, eval_batches, tok.pad_token_id, dev, dist, rank, world) if eval_batches else None
        history.append({"step": 0, "eval": ev})
        if main_rank:
            log("eval step 0", ev and ev["loss"])
        # the heaviest batch first, on every card: its memory is known before step 1, and a batch size the card
        # cannot hold is cut in two now rather than found an hour in
        mem_state: dict = {}
        opt.zero_grad(set_to_none=True)
        backward_batch(model, max(epoch_batches, key=padded), tok.pad_token_id, dev, 1.0, mem_state)
        opt.zero_grad(set_to_none=True)
        log("rank", rank, "memory probe:", padded(max(epoch_batches, key=padded)), "padded tokens,",
            round(torch.cuda.max_memory_allocated() / 2**30, 1) if dev == "cuda" else None, "GiB peak, split limit",
            mem_state.get("limit"))  # fmt: skip
        steps_q: list = []
        run_loss, run_n = 0.0, 0
        t_train = time.time()  # the first evaluation is not training time (tokens per second, time budget)
        mem = None
        while step < total:
            opt.zero_grad(set_to_none=True)
            if world > 1:
                if not steps_q:
                    if step:  # a new epoch: a new shuffle, the same on every rank
                        epoch_batches = prioritise(make_batches(train_ex, a.batch_tokens, rng), first_sources,
                                                   a.priority_span, rng)  # fmt: skip
                    steps_q = step_groups(epoch_batches, per_step, a.balance_window)[::-1]
                group = rank_batches(steps_q.pop(), 0, rank, world, a.grad_accum)
            else:
                group = []
                for _ in range(a.grad_accum):
                    if bi >= len(epoch_batches):
                        epoch_batches, bi = prioritise(make_batches(train_ex, a.batch_tokens, rng), first_sources,
                                                       a.priority_span, rng), 0  # fmt: skip
                    group.append(epoch_batches[bi])
                    bi += 1
            step_loss, step_tokens = 0.0, 0
            for g in group:
                loss, n_tok = backward_batch(model, g, tok.pad_token_id, dev, 1 / a.grad_accum, mem_state)
                step_loss, step_tokens = step_loss + loss, step_tokens + n_tok
            elapsed = time.time() - t_train
            stop_now = bool(a.time_budget and elapsed / 60 > a.time_budget)
            if world > 1:
                sync_grads(params, dist, world)
                # the step's loss, tokens and the stop decision, shared: every rank logs and stops alike
                box = torch.zeros(4 + world, dtype=torch.float64, device=dev)
                box[0], box[1], box[2] = step_loss, step_tokens, float(stop_now and main_rank)
                box[3] = elapsed if main_rank else 0.0  # rank 0's clock: one learning rate for every rank
                box[4 + rank] = torch.cuda.max_memory_allocated() / 2**30 if dev == "cuda" else 0.0
                dist.all_reduce(box)
                step_loss, step_tokens, stop_now = box[0].item() / world, int(box[1].item()), box[2].item() > 0
                elapsed = box[3].item()
                mem = [round(x, 1) for x in box[4:].tolist()]
            torch.nn.utils.clip_grad_norm_(params, a.max_grad_norm)
            opt.step()
            sched.step()
            step += 1
            if a.time_budget and a.lr_by_time:
                # a run that its time budget will stop before the last planned step still ends its cosine: the decay
                # follows whichever is further, the steps done or the time used
                prog = max(step / max(1, total), elapsed / (a.time_budget * 60))
                lr_now = a.lr * min(1.0, (step + 1) / warm) * (
                    a.min_lr_ratio + (1 - a.min_lr_ratio) * 0.5 * (1 + math.cos(math.pi * min(1.0, prog))))
                for g in opt.param_groups:
                    g["lr"] = lr_now
            run_loss, run_n, seen_tokens = run_loss + step_loss, run_n + a.grad_accum, seen_tokens + step_tokens
            elapsed = time.time() - t_train
            if step % a.log_steps == 0 or step == total or step in EARLY_LOG_STEPS:
                rec = {
                    "step": step,
                    "loss": round(run_loss / run_n, 4),
                    "lr": opt.param_groups[0]["lr"],
                    "tokens_per_second": round(seen_tokens / elapsed),
                    "minutes": round(elapsed / 60, 1),
                    "energy_wh": pm.wh,
                    "gpu_mem_gb": round(torch.cuda.max_memory_allocated() / 2**30, 1) if dev == "cuda" else None,
                }
                if world > 1:
                    rec["world_size"], rec["gpu_mem_gb_per_rank"] = world, mem if dev == "cuda" else None
                    rec["eta_minutes"] = round((total - step) * elapsed / step / 60, 1)
                if main_rank and dev == "cuda":
                    rec["cards"] = gpu_sample()
                if mem_state.get("splits") or mem_state.get("skipped"):
                    rec["oom_splits"], rec["oom_skipped"] = mem_state.get("splits", 0), mem_state.get("skipped", 0)
                history.append(rec)
                if main_rank:
                    log("train", rec)
                run_loss, run_n = 0.0, 0
            if step % a.eval_steps == 0 or step == total or stop_now:
                ev = evaluate(model, eval_batches, tok.pad_token_id, dev, dist, rank, world) if eval_batches else None
                if not main_rank:
                    if stop_now:
                        break
                    continue
                history.append({"step": step, "eval": ev})
                log("eval step", step, ev and ev["loss"])
                model.save_pretrained(local / "last")
                save_tree(local / "last", out / "adapter-last")
                if ev and (best is None or ev["loss"] < best["loss"]):
                    best = {"step": step, "loss": ev["loss"]}
                    shutil.rmtree(local / "best", ignore_errors=True)
                    shutil.copytree(local / "last", local / "best")
                    save_tree(local / "best", out / "adapter-best")
                write_json(out / "history.json", {"history": history, "best": best})
            if stop_now:
                if main_rank:
                    log("time budget reached, stopping cleanly at step", step)
                break
    summary = {
        "steps_done": step,
        "best": best,
        "train_minutes": round((time.time() - t_train) / 60, 1),
        "train_energy_wh": pm.wh,
        "tokens_seen": seen_tokens,
    }
    if world > 1:
        dist.barrier()
        dist.destroy_process_group()
    if not main_rank:
        return
    final = local / ("best" if best else "last")
    tok.save_pretrained(final)
    save_tree(final, out / ("adapter-best" if best else "adapter-last"))
    write_json(out / "summary.json", summary)
    log("TRAIN DONE", summary)
    if a.bench:
        # benchmark the checkpoint we would ship: the best one on eval loss, merged into the base weights
        del model, opt
        if dev == "cuda":
            torch.cuda.empty_cache()
        tok, model, dev = load_model(a.model, str(final), False)
        items = read_jsonl(a.bench)
        if a.bench_limit:
            items = random.Random(0).sample(items, min(a.bench_limit, len(items)))
        run_bench(tok, model, dev, items, a.gen_batch_tokens, a.tag, out)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=["train", "bench", "bench-merge"])
    ap.add_argument("--shard", default="", help="bench: i/n, this process scores every n-th item from the i-th "
                    "(one process per card); bench-merge then adds the shards up")  # fmt: skip
    ap.add_argument("--shards", type=int, default=0, help="bench-merge: number of shard reports to add up")
    ap.add_argument("--model", default="Qwen/Qwen3.5-4B")
    ap.add_argument("--tokenizer", default="", help="tokenizer + chat template from elsewhere: a directory, a "
                    "repository, or sub:<folder> of the model's repository (default: the model itself)")  # fmt: skip
    ap.add_argument("--trust-remote-code", action="store_true", help="let the model repository's own code run")
    ap.add_argument("--model-class", choices=["causal", "image-text", "auto"], default="causal")
    ap.add_argument("--lora-targets", default="", help="comma-separated module names, or all-linear "
                    "(default: the Qwen3.5 list of this file)")  # fmt: skip
    ap.add_argument("--lora-exclude", default="", help="regex of module names never adapted (a vision tower, "
                    "an auxiliary head)")  # fmt: skip
    ap.add_argument("--cpu-modules", default="", help="dotted module names kept in RAM instead of on the card")
    ap.add_argument("--adapter", default=None, help="bench: LoRA adapter directory to evaluate")
    ap.add_argument("--data", default="/dataset", help="directory with train.jsonl and eval.jsonl")
    ap.add_argument("--bench", default="", help="bench.jsonl (train: run at the end; bench: required)")
    ap.add_argument("--bench-limit", type=int, default=0)
    ap.add_argument("--out", required=True)
    ap.add_argument("--tag", default="run")
    ap.add_argument("--epochs", type=float, default=1.0)
    ap.add_argument("--lr", type=float, default=2e-4)
    ap.add_argument("--min-lr-ratio", type=float, default=0.1)
    ap.add_argument("--warmup", type=float, default=0.05)
    ap.add_argument("--weight-decay", type=float, default=0.01)
    ap.add_argument("--max-grad-norm", type=float, default=1.0)
    ap.add_argument("--lora-r", type=int, default=32)
    ap.add_argument("--lora-alpha", type=float, default=32, help="alpha = r (scale 1)")
    ap.add_argument("--lora-dropout", type=float, default=0.0)
    ap.add_argument("--max-len", type=int, default=4096)
    ap.add_argument("--batch-tokens", type=int, default=8192, help="padded tokens per forward pass")
    ap.add_argument("--grad-accum", type=int, default=4)
    ap.add_argument("--no-grad-checkpointing", dest="grad_checkpointing", action="store_false")
    ap.add_argument("--no-auto-fit", dest="auto_fit", action="store_false", help="keep --max-len, --batch-tokens "
                    "and checkpointing as given instead of stepping down to what the card holds before step 1")  # fmt: skip
    ap.add_argument("--min-max-len", type=int, default=0, help="stop before step 1 (exit code 4) when the longest "
                    "conversation the cards hold is shorter than this")  # fmt: skip
    ap.add_argument("--priority-sources", default="", help="comma-separated record sources whose batches all come "
                    "in the first --priority-span share of the epoch, mixed with the rest")  # fmt: skip
    ap.add_argument("--priority-span", type=float, default=0.4)
    ap.add_argument("--balance-window", type=int, default=4, help="several cards: steps over which batches are "
                    "regrouped by cost so the cards finish a step together (0: the shuffled order as it is)")  # fmt: skip
    ap.add_argument("--max-steps", type=int, default=-1)
    ap.add_argument("--max-examples", type=int, default=0)
    ap.add_argument("--max-eval", type=int, default=600)
    ap.add_argument("--eval-steps", type=int, default=250)
    ap.add_argument("--log-steps", type=int, default=25)
    ap.add_argument("--no-lr-by-time", dest="lr_by_time", action="store_false", help="with a time budget, keep the "
                    "learning rate on the planned steps only (default: the cosine also follows the time used)")  # fmt: skip
    ap.add_argument("--time-budget", type=float, default=0, help="training minutes; clean stop beyond (0 = none)")
    ap.add_argument("--gen-batch-tokens", type=int, default=48000)
    ap.add_argument("--seed", type=int, default=0)
    a = ap.parse_args()
    random.seed(a.seed)
    set_load(a)
    if a.mode == "bench-merge":
        merge_bench(Path(a.out), a.tag, a.shards)
        return
    import torch

    torch.manual_seed(a.seed)
    if shutil.which("nvidia-smi"):
        subprocess.run(["nvidia-smi", "--query-gpu=name,memory.total", "--format=csv,noheader"], check=False)
    if a.mode == "train":
        train(a)
    else:
        tok, model, dev = load_model(a.model, a.adapter, False)
        items = read_jsonl(a.bench)
        if a.bench_limit:
            items = random.Random(0).sample(items, min(a.bench_limit, len(items)))
        tag = a.tag
        if a.shard:
            items, tag = shard_items(items, a.shard), f"{a.tag}.shard{a.shard.split('/')[0]}"
        run_bench(tok, model, dev, items, a.gen_batch_tokens, tag, Path(a.out))


if __name__ == "__main__":
    main()
