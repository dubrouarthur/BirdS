# /// script
# requires-python = ">=3.11"
# dependencies = ["torch", "transformers>=5.2", "peft>=0.17", "accelerate", "flash-linear-attention", "jsonschema"]
# ///
"""Bird preference stage (DPO, or ORPO): a short LoRA pass AFTER the SFT stage of jobs/bird_job.py.

  python jobs/bird_dpo.py --model Qwen/Qwen3.5-4B --sft-adapter /out/bird-v2/adapter-best \
      --data /pref --out /out/bird-v2-dpo [--loss dpo --beta 0.1 --rpo-alpha 0.2] \
      [--bench /bench/bench.jsonl --baseline /out/bird-v2/bench_sft.json]

- ``--data``: pairs_train.jsonl and pairs_dev.jsonl of scripts/build_preference_v2.py;
- the SFT adapter is merged into the base weights first: that merged model is both the starting point and the
  reference of DPO (the new LoRA starts at zero, so the reference is the same network with the adapter disabled:
  no second copy of the model in memory); the reference log-probabilities are computed once, before training;
- loss only on the LAST assistant turn of each side (the turn the pair is about): system, tools, user, the earlier
  tool call and the tool result are context (birds.render.spans, last span kept);
- the checkpoint is chosen on pairs_dev.jsonl (held-out template families, never a benchmark): reward accuracy, then
  margin; the chosen side's log-likelihood is watched too (DPO can push both sides down: « likelihood displacement »);
- at the end, with ``--bench``, the shipped checkpoint (SFT + DPO merged) runs the benchmark through bird_job's own
  ``run_bench``, and with ``--baseline`` the gate of birds/gate.py compares it with the SFT report: the verdict is
  written to gate.json and the job exits 3 when it fails (nothing to ship).

On a job, scripts/build_dpo_job.py embeds the ``birds`` package and jobs/bird_job.py in this file (PAYLOAD).
Recipe, budget and sources: docs/TRAINING_V2.md.
"""

from __future__ import annotations

import argparse
import base64
import io
import json
import math
import random
import shutil
import sys
import time
import zipfile
from pathlib import Path

PAYLOAD = ""  # filled by scripts/build_dpo_job.py (zip of the birds package + bird_job.py, base64)
if PAYLOAD:
    zipfile.ZipFile(io.BytesIO(base64.b64decode(PAYLOAD))).extractall("/tmp/birds_pkg")
    sys.path.insert(0, "/tmp/birds_pkg")
else:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    sys.path.insert(0, str(Path(__file__).resolve().parent))

import bird_job as BJ  # noqa: E402  (log, PowerMeter, save_tree, write_json, read_jsonl, load_model, run_bench)

# DPO LoRA: the same matrices as the SFT stage (jobs/bird_job.LORA_TARGETS), smaller rank: it nudges, it does not teach
LORA_TARGETS = BJ.LORA_TARGETS
log = BJ.log


def encode_last(tok, rec: dict, max_len: int) -> dict | None:
    """Token ids and labels with the loss on the last assistant turn only, or None when too long."""
    from birds.render import IGNORE, spans

    full, sp = spans(tok, rec)
    if not sp:
        return None
    s, e = sp[-1]
    enc = tok(full, add_special_tokens=False, return_offsets_mapping=True)
    ids = enc["input_ids"]
    if len(ids) > max_len:
        return None
    labels = [IGNORE] * len(ids)
    for j, (a, b) in enumerate(enc["offset_mapping"]):
        if b > a and a >= s and b <= e:
            labels[j] = ids[j]
    if all(x == IGNORE for x in labels):
        return None
    return {"input_ids": ids, "labels": labels}


def encode_pairs(tok, path: Path, max_len: int, limit: int, seed: int) -> tuple[list[dict], dict]:
    from birds.synth.preference_v2 import as_record

    rows = BJ.read_jsonl(path)
    if limit:
        rows = random.Random(seed).sample(rows, min(limit, len(rows)))
    out, dropped = [], 0
    for p in rows:
        c = encode_last(tok, as_record(p, "chosen"), max_len)
        r = encode_last(tok, as_record(p, "rejected"), max_len)
        if c is None or r is None:
            dropped += 1
            continue
        out.append({"chosen": c, "rejected": r, "failure": p.get("failure", "?"), "lang": p.get("lang", "?")})
    return out, {"pairs": len(rows), "kept": len(out), "dropped": dropped,
                 "tokens": sum(len(x["chosen"]["input_ids"]) + len(x["rejected"]["input_ids"]) for x in out)}  # fmt: skip


def batches(pairs: list[dict], batch_tokens: int, rng: random.Random | None) -> list[list[int]]:
    """Indices of pairs, length-bucketed: a batch costs 2 rows (chosen, rejected) × its longest sequence."""
    order = sorted(range(len(pairs)), key=lambda i: max(len(pairs[i]["chosen"]["input_ids"]),
                                                       len(pairs[i]["rejected"]["input_ids"])))  # fmt: skip
    out, cur, width = [], [], 0
    for i in order:
        w = max(len(pairs[i]["chosen"]["input_ids"]), len(pairs[i]["rejected"]["input_ids"]))
        if cur and 2 * (len(cur) + 1) * max(width, w) > batch_tokens:
            out.append(cur)
            cur, width = [], 0
        cur.append(i)
        width = max(width, w)
    if cur:
        out.append(cur)
    if rng is not None:
        rng.shuffle(out)
    return out


def seq_logps(model, pairs: list[dict], idx: list[int], pad_id: int, dev):
    """(sum of log-probs of the labelled tokens, number of labelled tokens) for [chosen of idx..., rejected of idx...]."""
    import torch

    from birds.render import IGNORE

    group = [pairs[i]["chosen"] for i in idx] + [pairs[i]["rejected"] for i in idx]
    ids, lab, att = BJ.collate(group, pad_id, dev)
    core = model.get_base_model() if hasattr(model, "get_base_model") else model
    hidden = core.model(input_ids=ids, attention_mask=att).last_hidden_state
    keep = lab[:, 1:] != IGNORE
    rows = keep.nonzero()[:, 0]
    logits = core.lm_head(hidden[:, :-1][keep]).float()
    tok_logp = -torch.nn.functional.cross_entropy(logits, lab[:, 1:][keep], reduction="none")
    sums = torch.zeros(len(group), device=tok_logp.device, dtype=tok_logp.dtype).index_add_(0, rows, tok_logp)
    counts = torch.bincount(rows, minlength=len(group)).clamp(min=1)
    return sums, counts


def pair_loss(a, pol, cnt, ref, n: int):
    """DPO (sigmoid, optional RPO NLL term) or ORPO for n pairs. pol/ref: [2n] sums of log-probs."""
    import torch
    import torch.nn.functional as F

    pc, pr, cc, cr = pol[:n], pol[n:], cnt[:n], cnt[n:]
    if a.loss == "orpo":
        # odds ratio on mean token log-probs (Hong et al. 2024); no reference model
        mc, mr = pc / cc, pr / cr
        log_odds = (mc - torch.log1p(-torch.exp(mc).clamp(max=1 - 1e-6))) - (
            mr - torch.log1p(-torch.exp(mr).clamp(max=1 - 1e-6)))
        loss = (-mc).mean() - a.orpo_lambda * F.logsigmoid(log_odds).mean()
        margin = (mc - mr).detach()
        return loss, margin
    rc, rr = ref[:n], ref[n:]
    logits = a.beta * ((pc - rc) - (pr - rr))
    loss = -F.logsigmoid(logits).mean()
    if a.rpo_alpha > 0:  # keep the chosen side likely (RPO, Pang et al. 2024): against likelihood displacement
        loss = loss + a.rpo_alpha * (-(pc / cc)).mean()
    return loss, logits.detach() / a.beta


def reference(model, pairs, a, pad_id, dev) -> list[float]:
    """Reference log-probs (adapter disabled = the merged SFT model), [chosen, rejected] per pair."""
    import torch

    ref = [[0.0, 0.0] for _ in pairs]
    if a.loss == "orpo":
        return ref
    model.eval()
    with torch.no_grad(), model.disable_adapter():
        for idx in batches(pairs, a.batch_tokens, None):
            s, _ = seq_logps(model, pairs, idx, pad_id, dev)
            for k, i in enumerate(idx):
                ref[i] = [s[k].item(), s[len(idx) + k].item()]
    model.train()
    return ref


def evaluate(model, pairs, ref, a, pad_id, dev) -> dict:
    """Reward accuracy and margin on the dev pairs, overall and per failure; mean log-prob per token of chosen."""
    import torch

    model.eval()
    acc, margins, chosen_lp, per = [], [], [], {}
    with torch.no_grad():
        for idx in batches(pairs, a.batch_tokens, None):
            s, c = seq_logps(model, pairs, idx, pad_id, dev)
            n = len(idx)
            for k, i in enumerate(idx):
                if a.loss == "orpo":
                    m = (s[k] / c[k] - s[n + k] / c[n + k]).item()
                else:
                    m = (s[k].item() - ref[i][0]) - (s[n + k].item() - ref[i][1])
                acc.append(m > 0)
                margins.append(m)
                chosen_lp.append((s[k] / c[k]).item())
                d = per.setdefault(pairs[i]["failure"], [0, 0])
                d[0], d[1] = d[0] + (m > 0), d[1] + 1
    model.train()
    return {
        "reward_accuracy": round(sum(acc) / max(len(acc), 1), 4),
        "margin": round(sum(margins) / max(len(margins), 1), 4),
        "chosen_logp_per_token": round(sum(chosen_lp) / max(len(chosen_lp), 1), 4),
        "by_failure": {k: round(v[0] / v[1], 3) for k, v in sorted(per.items())},
    }


def better(ev: dict, best: dict | None) -> bool:
    if best is None:
        return True
    return (ev["reward_accuracy"], ev["margin"]) > (best["reward_accuracy"], best["margin"])


def train(a) -> Path:
    import torch
    from peft import LoraConfig, PeftModel, get_peft_model

    out, local = Path(a.out), Path("/tmp/bird_dpo")
    local.mkdir(parents=True, exist_ok=True)
    dev = "cuda" if torch.cuda.is_available() else "cpu"
    tok = BJ.load_tokenizer(a.model)
    kw = {"trust_remote_code": True} if BJ.LOAD["trust"] else {}
    model = BJ.model_class().from_pretrained(a.model, dtype=torch.bfloat16 if dev == "cuda" else torch.float32,
                                             low_cpu_mem_usage=True, **kw)
    if a.sft_adapter:
        model = PeftModel.from_pretrained(model, a.sft_adapter).merge_and_unload()
        log("SFT adapter merged:", a.sft_adapter)
    model = BJ.place(model, dev)
    model.config.use_cache = False
    if dev == "cuda" and a.grad_checkpointing:
        log("checkpointing:", BJ.checkpointing(model))
    model = get_peft_model(model, LoraConfig(r=a.lora_r, lora_alpha=a.lora_alpha, lora_dropout=a.lora_dropout,
                                             target_modules=BJ.lora_targets(a.lora_targets),
                                             **({"exclude_modules": a.lora_exclude} if a.lora_exclude else {}), task_type="CAUSAL_LM"))  # fmt: skip
    params = [p for p in model.parameters() if p.requires_grad]
    log("trainable params", sum(p.numel() for p in params))

    train_pairs, st = encode_pairs(tok, Path(a.data) / "pairs_train.jsonl", a.max_len, a.max_pairs, a.seed)
    dev_pairs, dst = encode_pairs(tok, Path(a.data) / "pairs_dev.jsonl", a.max_len, a.max_dev, a.seed)
    log("train", st, "dev", dst)
    t0 = time.time()
    ref_train = reference(model, train_pairs, a, tok.pad_token_id, dev)
    ref_dev = reference(model, dev_pairs, a, tok.pad_token_id, dev)
    log("reference log-probs in", round(time.time() - t0), "s")

    opt = torch.optim.AdamW(params, lr=a.lr, weight_decay=0.0, betas=(0.9, 0.999))
    rng = random.Random(a.seed)
    epoch = batches(train_pairs, a.batch_tokens, rng)
    total = math.ceil(len(epoch) / a.grad_accum * a.epochs)
    if a.max_steps > 0:
        total = min(total, a.max_steps)
    warm = max(1, int(total * a.warmup))
    sched = torch.optim.lr_scheduler.LambdaLR(
        opt, lambda s: min(1.0, (s + 1) / warm) * 0.5 * (1 + math.cos(math.pi * min(1.0, s / max(1, total)))))
    plan = {"steps": total, "batches_per_epoch": len(epoch), "warmup": warm, "args": vars(a), "train": st, "dev": dst}
    BJ.write_json(out / "plan.json", plan)
    log("plan", {k: plan[k] for k in ("steps", "batches_per_epoch", "warmup")})

    history, best, step, bi = [], None, 0, 0
    ev = evaluate(model, dev_pairs, ref_dev, a, tok.pad_token_id, dev)
    history.append({"step": 0, "dev": ev})
    log("dev step 0", ev)
    t_train = time.time()
    model.train()
    with BJ.PowerMeter() as pm:
        run, run_n, run_acc = 0.0, 0, 0.0
        while step < total:
            opt.zero_grad(set_to_none=True)
            for _ in range(a.grad_accum):
                if bi >= len(epoch):
                    epoch, bi = batches(train_pairs, a.batch_tokens, rng), 0
                idx = epoch[bi]
                bi += 1
                pol, cnt = seq_logps(model, train_pairs, idx, tok.pad_token_id, dev)
                ref = torch.tensor([ref_train[i][0] for i in idx] + [ref_train[i][1] for i in idx], device=pol.device)
                loss, margin = pair_loss(a, pol, cnt, ref, len(idx))
                (loss / a.grad_accum).backward()
                run, run_n = run + loss.item(), run_n + 1
                run_acc += (margin > 0).float().mean().item()
            torch.nn.utils.clip_grad_norm_(params, 1.0)
            opt.step()
            sched.step()
            step += 1
            if step % a.log_steps == 0 or step == total:
                rec = {"step": step, "loss": round(run / run_n, 4), "train_acc": round(run_acc / run_n, 3),
                       "lr": sched.get_last_lr()[0], "minutes": round((time.time() - t_train) / 60, 1),
                       "energy_wh": pm.wh}  # fmt: skip
                history.append(rec)
                log("train", rec)
                run, run_n, run_acc = 0.0, 0, 0.0
            stop_now = a.time_budget and (time.time() - t_train) / 60 > a.time_budget
            if step % a.eval_steps == 0 or step == total or stop_now:
                ev = evaluate(model, dev_pairs, ref_dev, a, tok.pad_token_id, dev)
                history.append({"step": step, "dev": ev})
                log("dev step", step, ev)
                model.save_pretrained(local / "last")
                BJ.save_tree(local / "last", out / "adapter-last")
                drift = history[0]["dev"]["chosen_logp_per_token"] - ev["chosen_logp_per_token"]
                if drift > a.max_chosen_drift:
                    log(f"chosen log-likelihood fell by {drift:.3f} nats/token: checkpoint not eligible")
                elif better(ev, best):
                    best = {"step": step, **ev}
                    shutil.rmtree(local / "best", ignore_errors=True)
                    shutil.copytree(local / "last", local / "best")
                    BJ.save_tree(local / "best", out / "adapter-best")
                BJ.write_json(out / "history.json", {"history": history, "best": best})
            if stop_now:
                log("time budget reached, stopping cleanly at step", step)
                break
    summary = {"steps_done": step, "best": best, "train_minutes": round((time.time() - t_train) / 60, 1),
               "train_energy_wh": pm.wh}  # fmt: skip
    BJ.write_json(out / "summary.json", summary)
    log("DPO DONE", summary)
    return local / ("best" if best else "last")


def bench_and_gate(a, dpo_adapter: Path) -> int:
    """Benchmark the checkpoint to ship (base + SFT + DPO, merged) and gate it against the SFT report."""
    import torch
    from peft import PeftModel

    from birds.gate import compare, table

    dev = "cuda" if torch.cuda.is_available() else "cpu"
    tok = BJ.load_tokenizer(a.model)
    kw = {"trust_remote_code": True} if BJ.LOAD["trust"] else {}
    model = BJ.model_class().from_pretrained(a.model, dtype=torch.bfloat16 if dev == "cuda" else torch.float32,
                                             low_cpu_mem_usage=True, **kw)
    if a.sft_adapter:
        model = PeftModel.from_pretrained(model, a.sft_adapter).merge_and_unload()
    model = PeftModel.from_pretrained(model, str(dpo_adapter)).merge_and_unload()
    model = BJ.place(model, dev)
    if a.merged_out:
        model.save_pretrained(Path("/tmp/bird_dpo_merged"))
        tok.save_pretrained(Path("/tmp/bird_dpo_merged"))
        BJ.save_tree(Path("/tmp/bird_dpo_merged"), Path(a.merged_out))
    items = BJ.read_jsonl(a.bench)
    if a.bench_limit:
        items = random.Random(0).sample(items, min(a.bench_limit, len(items)))
    report = BJ.run_bench(tok, model, dev, items, a.gen_batch_tokens, a.tag, Path(a.out))
    if not a.baseline:
        return 0
    base = json.loads(Path(a.baseline).read_text(encoding="utf-8"))
    v = compare(base, report)
    BJ.write_json(Path(a.out) / "gate.json", v)
    (Path("/tmp") / "gate.md").write_text(table(v), encoding="utf-8")
    shutil.copyfile(Path("/tmp") / "gate.md", Path(a.out) / "gate.md")
    log("GATE", "pass" if v["pass"] else "FAIL", v["failed"])
    return 0 if v["pass"] else 3


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default="Qwen/Qwen3.5-4B")
    ap.add_argument("--tokenizer", default="", help="see jobs/bird_job.py")
    ap.add_argument("--trust-remote-code", action="store_true")
    ap.add_argument("--model-class", choices=["causal", "image-text", "auto"], default="causal")
    ap.add_argument("--lora-targets", default="", help="see jobs/bird_job.py (default: its list)")
    ap.add_argument("--lora-exclude", default="")
    ap.add_argument("--cpu-modules", default="")
    ap.add_argument("--sft-adapter", default="", help="adapter of the SFT stage (merged before DPO)")
    ap.add_argument("--data", default="/pref", help="directory with pairs_train.jsonl and pairs_dev.jsonl")
    ap.add_argument("--out", required=True)
    ap.add_argument("--tag", default="dpo")
    ap.add_argument("--loss", choices=["dpo", "orpo"], default="dpo")
    ap.add_argument("--beta", type=float, default=0.1)
    ap.add_argument("--rpo-alpha", type=float, default=0.2, help="weight of the chosen NLL term (0 = plain DPO)")
    ap.add_argument("--orpo-lambda", type=float, default=0.1)
    ap.add_argument("--lr", type=float, default=5e-6)
    ap.add_argument("--warmup", type=float, default=0.1)
    ap.add_argument("--epochs", type=float, default=1.0)
    ap.add_argument("--lora-r", type=int, default=16)
    ap.add_argument("--lora-alpha", type=float, default=32)
    ap.add_argument("--lora-dropout", type=float, default=0.0)
    ap.add_argument("--max-len", type=int, default=4096)
    ap.add_argument("--batch-tokens", type=int, default=16384, help="padded tokens per forward (both sides)")
    ap.add_argument("--grad-accum", type=int, default=4)
    ap.add_argument("--no-grad-checkpointing", dest="grad_checkpointing", action="store_false")
    ap.add_argument("--max-steps", type=int, default=-1)
    ap.add_argument("--max-pairs", type=int, default=0)
    ap.add_argument("--max-dev", type=int, default=800)
    ap.add_argument("--eval-steps", type=int, default=50)
    ap.add_argument("--log-steps", type=int, default=10)
    ap.add_argument("--max-chosen-drift", type=float, default=0.5,
                    help="a checkpoint whose chosen log-prob per token fell more than this is not eligible")
    ap.add_argument("--time-budget", type=float, default=0, help="training minutes; clean stop beyond (0 = none)")
    ap.add_argument("--bench", default="")
    ap.add_argument("--bench-limit", type=int, default=0)
    ap.add_argument("--baseline", default="", help="bench report of the SFT checkpoint (same bench file)")
    ap.add_argument("--merged-out", default="", help="also write the merged weights (base + SFT + DPO) here")
    ap.add_argument("--gen-batch-tokens", type=int, default=48000)
    ap.add_argument("--seed", type=int, default=0)
    a = ap.parse_args()
    BJ.set_load(a)
    import torch

    random.seed(a.seed)
    torch.manual_seed(a.seed)
    adapter = train(a)
    if a.bench:
        raise SystemExit(bench_and_gate(a, adapter))


if __name__ == "__main__":
    main()
