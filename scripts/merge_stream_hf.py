# /// script
# requires-python = ">=3.11"
# dependencies = ["torch", "safetensors", "huggingface_hub"]
# ///
"""Merge a LoRA adapter into its base checkpoint shard by shard and publish the standalone model to a private
Hugging Face repo, on a machine with little RAM and disk (one ~5 GB shard at a time).

Every base tensor is kept as it is (multi-token prediction, n-gram embeddings, routed experts) except the adapted
linear weights, which become ``W + (alpha / r) · B @ A`` (computed in float32, stored in the base dtype). Same shard
names and index as the base, so the result loads like the base (transformers, vLLM). The tokenizer, the
conversation template and a model card come from ``--extra`` (the adapter's folder).

  HF_HUB_DISABLE_XET=1 uv run --no-project --with torch --with safetensors --with huggingface_hub \
      python scripts/merge_stream_hf.py --base Qwen/Qwen4-35B-A3B --adapter <adapter dir> --repo <owner/name> \
      --extra <dir with tokenizer and README> --prefix model.language_model.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import tempfile
import time
from pathlib import Path


def lora_pairs(adapter_dir: Path, prefix: str) -> tuple[dict[str, tuple[str, str]], float]:
    """{base tensor name: (lora_A key, lora_B key)} and the scale alpha / r."""
    from safetensors import safe_open

    cfg = json.loads((adapter_dir / "adapter_config.json").read_text())
    if cfg.get("use_dora") or cfg.get("use_rslora") or cfg.get("rank_pattern") or cfg.get("alpha_pattern"):
        raise SystemExit("only plain LoRA (no DoRA, rsLoRA or per-module ranks) is merged here")
    scale = float(cfg["lora_alpha"]) / float(cfg["r"])
    with safe_open(adapter_dir / "adapter_model.safetensors", "pt") as f:
        keys = list(f.keys())
    pairs = {}
    for k in keys:
        m = re.fullmatch(r"base_model\.model\.model\.(.+)\.lora_A\.weight", k)
        if m:
            b = k.replace("lora_A", "lora_B")
            if b not in keys:
                raise SystemExit(f"{k}: no lora_B")
            pairs[prefix + m.group(1) + ".weight"] = (k, b)
    if 2 * len(pairs) != len(keys):
        raise SystemExit(f"unexpected adapter keys: {len(keys)} keys for {len(pairs)} modules")
    return pairs, scale


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", required=True)
    ap.add_argument("--adapter", required=True, type=Path)
    ap.add_argument("--repo", default="", help="private HF repo the shards go to (one at a time)")
    ap.add_argument("--out-dir", type=Path, default=None, help="write the standalone checkpoint here instead of HF")
    ap.add_argument("--extra", required=True, type=Path, help="files copied at the repo's root (tokenizer, README)")
    ap.add_argument("--prefix", default="model.language_model.", help="base name of the adapter's model.<...>")
    ap.add_argument("--base-files", default="config.json,generation_config.json,LICENSE")
    ap.add_argument("--message", default="standalone checkpoint (LoRA merged)")
    a = ap.parse_args()

    import torch
    from huggingface_hub import HfApi, hf_hub_download
    from safetensors import safe_open
    from safetensors.torch import load_file, save_file

    t0 = time.time()

    def log(*x):
        print(f"[{round(time.time() - t0)}s]", *x, flush=True)

    if bool(a.repo) == bool(a.out_dir):
        raise SystemExit("give --repo or --out-dir")
    api = HfApi(token=os.environ.get("HF_TOKEN") or "proxy-injected") if a.repo else None
    pairs, scale = lora_pairs(a.adapter, a.prefix)
    log(len(pairs), "adapted modules, scale", scale)
    work = Path(tempfile.mkdtemp(prefix="merge-"))
    index_path = hf_hub_download(a.base, "model.safetensors.index.json", cache_dir=work / "cache")
    index = json.loads(Path(index_path).read_text())
    missing = [k for k in pairs if k not in index["weight_map"]]
    if missing:
        raise SystemExit(f"adapted modules absent from the base: {missing[:5]}")
    if api:
        api.create_repo(a.repo, private=True, exist_ok=True)
        done_files = {s.rfilename for s in api.model_info(a.repo).siblings}
    else:
        a.out_dir.mkdir(parents=True, exist_ok=True)
        done_files = {p.name for p in a.out_dir.iterdir()}
    shards = sorted(set(index["weight_map"].values()))
    merged_total = 0
    with safe_open(a.adapter / "adapter_model.safetensors", "pt") as lora:
        for i, shard in enumerate(shards, 1):
            names = [k for k, v in index["weight_map"].items() if v == shard and k in pairs]
            if shard in done_files:
                log(f"{i}/{len(shards)} {shard}: already in the repo, skipped")
                merged_total += len(names)
                continue
            path = hf_hub_download(a.base, shard, cache_dir=work / "cache")
            with safe_open(path, "pt") as f:
                meta = f.metadata() or {"format": "pt"}
            tensors = load_file(path)
            for name in names:
                ka, kb = pairs[name]
                w = tensors[name]
                delta = (lora.get_tensor(kb).float() @ lora.get_tensor(ka).float()) * scale
                if delta.shape != w.shape:
                    raise SystemExit(f"{name}: shape {tuple(w.shape)} vs delta {tuple(delta.shape)}")
                new = (w.float() + delta).to(w.dtype)
                if torch.equal(new, w):
                    raise SystemExit(f"{name}: the merge changed nothing")
                tensors[name] = new
            out = (a.out_dir or work) / shard
            save_file(tensors, str(out), metadata=meta)
            del tensors
            shutil.rmtree(work / "cache", ignore_errors=True)  # the base shard is not needed any more
            if api:
                api.upload_file(path_or_fileobj=str(out), path_in_repo=shard, repo_id=a.repo,
                                commit_message=f"{a.message}: {shard}")  # fmt: skip
                out.unlink()
            merged_total += len(names)
            log(f"{i}/{len(shards)} {shard}: {len(names)} merged, uploaded")
    if merged_total != len(pairs):
        raise SystemExit(f"merged {merged_total} of {len(pairs)} modules")
    small = work / "small"
    small.mkdir()
    for f in [x for x in a.base_files.split(",") if x] + ["model.safetensors.index.json"]:
        shutil.copy(hf_hub_download(a.base, f, cache_dir=work / "cache"), small / f)
    for p in a.extra.iterdir():
        if p.is_file() and not p.name.startswith("adapter_"):
            shutil.copy(p, small / p.name)
    if api:
        api.upload_folder(folder_path=str(small), repo_id=a.repo, commit_message=f"{a.message}: config, tokenizer, card")
    else:
        for p in small.iterdir():
            shutil.copy(p, a.out_dir / p.name)
    shutil.rmtree(work, ignore_errors=True)
    log("done:", a.repo or a.out_dir, f"{merged_total} modules merged in {len(shards)} shards")


if __name__ == "__main__":
    main()
