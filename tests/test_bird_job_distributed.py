"""Training on several cards (jobs/bird_job.py under torchrun): two CPU processes on the gloo backend, a tiny model.

What is exercised for real: the shards of the token-bucketed batches, the gradient average at every step, the
learning-rate schedule by global step, evaluation and saving on rank 0 only, history.json with the global tokens
per second. Skipped where torch, transformers or peft are not installed (the application's own environment).
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "jobs"))


def test_rank_batches_partition_a_step():
    pytest.importorskip("torch")
    import bird_job as J

    batches = list(range(40))
    for world, accum in ((2, 1), (4, 2), (3, 3)):
        per_step = world * accum
        seen = []
        for start in range(0, len(batches) - per_step + 1, per_step):
            step = [J.rank_batches(batches, start, r, world, accum) for r in range(world)]
            assert all(len(x) == accum for x in step)
            flat = sorted(b for x in step for b in x)
            assert flat == batches[start : start + per_step]  # every batch of the step, once, on one rank
            seen += flat
        assert len(seen) == len(set(seen))  # no batch twice in an epoch


def test_dist_env_reads_torchrun(monkeypatch):
    pytest.importorskip("torch")
    import bird_job as J

    monkeypatch.delenv("WORLD_SIZE", raising=False)
    assert J.dist_env() == (0, 1)
    monkeypatch.setenv("WORLD_SIZE", "4")
    monkeypatch.setenv("RANK", "3")
    assert J.dist_env() == (3, 4)


CHATML = ("{% for m in messages %}<|im_start|>{{ m['role'] }}\n{{ m['content'] }}<|im_end|>\n{% endfor %}"
          "{% if add_generation_prompt %}<|im_start|>assistant\n{% endif %}")  # fmt: skip


def _tiny(tmp: Path) -> Path:
    """A two-layer model with the attributes the trainer reads (``.model``, ``.lm_head``, the projection names)
    and a byte-level tokenizer with a ChatML template."""
    import torch
    from tokenizers import Tokenizer, models, pre_tokenizers, trainers
    from tokenizers import decoders as D
    from transformers import PreTrainedTokenizerFast, Qwen2Config, Qwen2ForCausalLM

    tk = Tokenizer(models.BPE())
    tk.pre_tokenizer = pre_tokenizers.ByteLevel(add_prefix_space=False)
    tk.decoder = D.ByteLevel()
    tk.train_from_iterator(["bonjour le monde", "la météo à Lyon demain"], trainers.BpeTrainer(
        vocab_size=300, initial_alphabet=pre_tokenizers.ByteLevel.alphabet(),
        special_tokens=["<|endoftext|>", "<|im_start|>", "<|im_end|>"]))  # fmt: skip
    tok = PreTrainedTokenizerFast(tokenizer_object=tk, pad_token="<|endoftext|>", eos_token="<|im_end|>")
    tok.chat_template = CHATML
    torch.manual_seed(0)
    model = Qwen2ForCausalLM(Qwen2Config(vocab_size=len(tok), hidden_size=32, intermediate_size=64, num_hidden_layers=2,
                                         num_attention_heads=2, num_key_value_heads=2, max_position_embeddings=512))  # fmt: skip
    path = tmp / "tiny"
    model.save_pretrained(path)
    tok.save_pretrained(path)
    return path


def _data(tmp: Path) -> Path:
    d = tmp / "data"
    d.mkdir()

    def rec(i: int) -> dict:
        return {"id": f"t-{i}", "source": "test", "license": "apache-2.0", "lang": "fr", "task": "chat", "thinking": False,
                "messages": [{"role": "user", "content": "question " + "mot " * (i % 13 + 1)},
                             {"role": "assistant", "content": "réponse " + "oui " * (i % 7 + 1)}]}  # fmt: skip

    (d / "train.jsonl").write_text("".join(json.dumps(rec(i), ensure_ascii=False) + "\n" for i in range(96)), "utf-8")
    (d / "eval.jsonl").write_text("".join(json.dumps(rec(i), ensure_ascii=False) + "\n" for i in range(100, 112)), "utf-8")
    return d


def _train(model: Path, data: Path, out: Path, world: int, accum: int, steps: int, extra=()) -> dict:
    args = [str(ROOT / "jobs" / "bird_job.py"), "train", "--model", str(model), "--data", str(data), "--out", str(out),
            "--batch-tokens", "160", "--grad-accum", str(accum), "--max-steps", str(steps), "--eval-steps", "2",
            "--log-steps", "2", "--lora-r", "4", "--lora-alpha", "4", "--lr", "1e-2", "--max-len", "256", *extra]  # fmt: skip
    launcher = [sys.executable, "-m", "torch.distributed.run", "--nproc_per_node", str(world)] if world > 1 else [sys.executable]
    env = {**os.environ, "CUDA_VISIBLE_DEVICES": "", "TOKENIZERS_PARALLELISM": "false", "OMP_NUM_THREADS": "1"}
    got = subprocess.run(launcher + args, env=env, capture_output=True, text=True, timeout=600)
    assert got.returncode == 0, got.stdout[-2000:] + got.stderr[-2000:]
    return {name: json.loads((out / f"{name}.json").read_text("utf-8")) for name in ("plan", "history", "summary")}


def test_two_processes_train_like_one(tmp_path):
    pytest.importorskip("torch")
    pytest.importorskip("peft")
    pytest.importorskip("transformers")
    model, data = _tiny(tmp_path), _data(tmp_path)
    # the same batches reach every optimizer step: two ranks with one batch each, or one process with two
    one = _train(model, data, tmp_path / "one", world=1, accum=2, steps=6)
    two = _train(model, data, tmp_path / "two", world=2, accum=1, steps=6, extra=("--balance-window", "0"))

    assert two["plan"]["world_size"] == 2 and one["plan"]["world_size"] == 1
    assert two["plan"]["steps"] == 6
    assert two["plan"]["steps_per_epoch"] == two["plan"]["batches_per_epoch"] // 2  # a step takes a batch per rank
    evals = lambda h: [(x["step"], x["eval"]["loss"]) for x in h["history"]["history"] if "eval" in x]  # noqa: E731
    e1, e2 = evals(one), evals(two)
    assert [s for s, _ in e2] == [0, 2, 4, 6]  # evaluated once per eval step: rank 0 only writes the history
    for (s1, l1), (s2, l2) in zip(e1, e2, strict=True):
        assert s1 == s2 and abs(l1 - l2) < 2e-3, (e1, e2)  # averaged gradients = the same training
    assert e2[-1][1] < e2[0][1]  # and it learns
    logs = lambda h: [x for x in h["history"]["history"] if "lr" in x]  # noqa: E731
    l1, l2 = logs(one), logs(two)
    assert [x["step"] for x in l2] == [x["step"] for x in l1]
    for a, b in zip(l1, l2, strict=True):
        assert a["lr"] == pytest.approx(b["lr"])  # the schedule follows the global step
        assert abs(a["loss"] - b["loss"]) < 2e-3
    assert all(x["world_size"] == 2 and x["tokens_per_second"] > 0 for x in l2)
    # the tokens of both ranks are counted (the same batches as the single process saw)
    assert two["summary"]["tokens_seen"] == one["summary"]["tokens_seen"]
    assert two["summary"]["steps_done"] == 6
    out = tmp_path / "two"
    assert (out / "adapter-best" / "adapter_config.json").exists()
    assert (out / "adapter-best" / "tokenizer_config.json").exists()


def test_step_groups_balance_the_ranks():
    pytest.importorskip("torch")
    import random

    import bird_job as J

    rng = random.Random(0)
    examples = [{"input_ids": [0] * rng.choice([20, 40, 80, 300, 900, 2500])} for _ in range(600)]
    batches = J.make_batches(examples, 4096, rng)
    world = 4
    plain = J.step_groups(batches, world, 0)
    even = J.step_groups(batches, world, 4)
    assert sorted(map(id, (b for g in even for b in g))) == sorted(map(id, (b for g in plain for b in g)))  # same batches
    spread = lambda groups: sum(max(map(J.padded, g)) - min(map(J.padded, g)) for g in groups) / len(groups)  # noqa: E731
    assert spread(even) < 0.6 * spread(plain)  # the cards of a step get batches of closer cost: less waiting


def test_bench_shards_cover_every_item_once(tmp_path):
    pytest.importorskip("torch")
    import bird_job as J

    items = [{"id": f"i{i}", "max_new_tokens": 64 * (1 + i % 3), "messages": [{"role": "user", "content": "x" * (i % 17)}]}
             for i in range(41)]  # fmt: skip
    shards = [J.shard_items(items, f"{i}/4") for i in range(4)]
    assert sorted(it["id"] for s in shards for it in s) == sorted(it["id"] for it in items)
    assert max(map(len, shards)) - min(map(len, shards)) <= 1
    for i, part in enumerate(shards):
        J.write_json(tmp_path / f"bench_new.shard{i}.json", {
            "seconds": 10 + i, "generated_tokens": 100, "tokens_per_second": 10.0, "energy_wh": None,
            "results": [{"id": it["id"], "suite": "s", "lang": "fr", "score": 1.0, "detail": None, "output": "", "tokens": 3}
                        for it in part]})  # fmt: skip
    rep = J.merge_bench(tmp_path, "new", 4)
    assert rep["n"] == 41 and rep["shards"] == 4 and rep["seconds"] == 13 and rep["generated_tokens"] == 400
    assert json.loads((tmp_path / "bench_new.json").read_text())["scores"]["overall"] == 1.0


def test_default_balancing_trains_on_two_processes(tmp_path):
    pytest.importorskip("torch")
    pytest.importorskip("peft")
    pytest.importorskip("transformers")
    got = _train(_tiny(tmp_path), _data(tmp_path), tmp_path / "out", world=2, accum=2, steps=5)
    evals = [x["eval"]["loss"] for x in got["history"]["history"] if "eval" in x]
    assert len(evals) == 4 and evals[-1] < evals[0]  # steps 0, 2, 4 and the last one; sharded evaluation adds up
    assert got["summary"]["steps_done"] == 5 and got["plan"]["steps_per_epoch"] == got["plan"]["batches_per_epoch"] // 4
