"""Bird S 4B in FP8 for PCs with an 8 to 11 GB NVIDIA card (vLLM), in the exact format of the official FP8 checkpoints of
the same model family: weights in float8 e4m3 by 128×128 blocks (``weight_scale_inv`` per block, the dequantized weight
is ``fp8 × scale``), activations quantized on the fly by vLLM (``activation_scheme: dynamic``). vLLM reads it natively
(``quant_method: fp8``): ``vllm serve adubrou/Bird-S-4B-FP8``. Production keeps the full model.

Only the large linear layers of the language model are converted (attention q/k/v/o, linear attention in_proj_qkv,
in_proj_z, out_proj, MLP gate/up/down). The vision tower, the embeddings (tied to the output), the norms and the small
linear-attention parameters (in_proj_a/b, conv1d, A_log, dt_bias) stay in bf16, as in the official recipe.

  python scripts/quantize_fp8.py SRC_DIR OUT_DIR            (SRC_DIR: a local download of adubrou/Bird-S-4B)
  python scripts/quantize_fp8.py SRC_DIR OUT_DIR --check     (also measures the weight error, layer by layer)

Runs on CPU, shard by shard (peak memory about one shard). Needs torch, safetensors.
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
from pathlib import Path

BLOCK = 128
FP8_MAX = 448.0  # largest finite float8 e4m3fn
# the large linear layers, converted; everything else is copied as is
CONVERT = re.compile(
    r"^model\.language_model\.layers\.\d+\."
    r"(?:self_attn\.(?:q|k|v|o)_proj|linear_attn\.(?:in_proj_qkv|in_proj_z|out_proj)|mlp\.(?:gate|up|down)_proj)"
    r"\.weight$"
)


def should_convert(name: str, ndim: int) -> bool:
    return ndim == 2 and bool(CONVERT.match(name))


def quantize_block(w):
    """(fp8 weight, scale per 128×128 block) with w ≈ fp8 × scale, the scale of each block = its max |w| / 448."""
    import torch

    out_f, in_f = w.shape
    rows, cols = -(-out_f // BLOCK), -(-in_f // BLOCK)
    padded = torch.zeros(rows * BLOCK, cols * BLOCK, dtype=torch.float32)
    padded[:out_f, :in_f] = w.float()
    blocks = padded.view(rows, BLOCK, cols, BLOCK).permute(0, 2, 1, 3)  # rows, cols, 128, 128
    amax = blocks.abs().amax(dim=(2, 3)).clamp(min=1e-12)
    scale = amax / FP8_MAX
    q = (blocks / scale[:, :, None, None]).clamp(-FP8_MAX, FP8_MAX)
    q = q.permute(0, 2, 1, 3).reshape(rows * BLOCK, cols * BLOCK)[:out_f, :in_f]
    return q.to(torch.float8_e4m3fn).contiguous(), scale.float().contiguous()


def dequantize_block(q, scale):
    import torch

    out_f, in_f = q.shape
    s = scale.repeat_interleave(BLOCK, 0).repeat_interleave(BLOCK, 1)[:out_f, :in_f]
    return q.to(torch.float32) * s


def not_converted(config: dict) -> list[str]:
    """The modules left in bf16, named like the official FP8 checkpoints (vLLM skips them by these names)."""
    text = config.get("text_config") or {}
    depth = (config.get("vision_config") or {}).get("depth") or 0
    names: list[str] = []
    for i in range(depth):
        for p in ("model.visual", "visual"):
            qkv = "attn.qkv" if p == "model.visual" else "attn.qkv_proj"
            names += [f"{p}.blocks.{i}.attn.proj", f"{p}.blocks.{i}.{qkv}",
                      f"{p}.blocks.{i}.mlp.linear_fc1", f"{p}.blocks.{i}.mlp.linear_fc2"]  # fmt: skip
    for p in ("model.visual", "visual"):
        names += [f"{p}.merger.linear_fc1", f"{p}.merger.linear_fc2", f"{p}.merger.norm", f"{p}.patch_embed.proj",
                  f"{p}.pos_embed"]  # fmt: skip
    names += ["visual", "model.visual", "lm_head", "model.embed_tokens", "model.language_model.embed_tokens"]
    for i, kind in enumerate(text.get("layer_types") or []):
        base = f"model.language_model.layers.{i}"
        names += [f"{base}.input_layernorm", f"{base}.post_attention_layernorm"]
        if kind == "linear_attention":
            names += [f"{base}.linear_attn.{n}" for n in
                      ("A_log", "conv1d", "dt_bias", "in_proj_ba", "in_proj_b", "in_proj_a", "norm")]  # fmt: skip
        else:
            names += [f"{base}.self_attn.k_norm", f"{base}.self_attn.q_norm"]
    return names


def quantization_config(config: dict) -> dict:
    return {
        "activation_scheme": "dynamic",
        "fmt": "e4m3",
        "quant_method": "fp8",
        "weight_block_size": [BLOCK, BLOCK],
        "modules_to_not_convert": not_converted(config),
    }


def convert(src: Path, out: Path, check: bool = False) -> dict:
    import torch
    from safetensors.torch import load_file, save_file

    out.mkdir(parents=True, exist_ok=True)
    index = json.loads((src / "model.safetensors.index.json").read_text())
    shards = sorted(set(index["weight_map"].values()))
    weight_map: dict[str, str] = {}
    stats = {"converted": 0, "kept": 0, "bytes": 0, "max_rel_err": 0.0, "mean_rel_err": 0.0}
    errs: list[float] = []
    for shard in shards:
        tensors = load_file(str(src / shard))
        new: dict[str, torch.Tensor] = {}
        for name, w in tensors.items():
            if should_convert(name, w.ndim):
                q, s = quantize_block(w)
                new[name], new[name + "_scale_inv"] = q, s
                stats["converted"] += 1
                if check:
                    ref = w.float()
                    err = float((dequantize_block(q, s) - ref).norm() / ref.norm().clamp(min=1e-12))
                    errs.append(err)
            else:
                new[name] = w.contiguous()
                stats["kept"] += 1
        save_file(new, str(out / shard), metadata={"format": "pt"})
        for name in new:
            weight_map[name] = shard
        stats["bytes"] += (out / shard).stat().st_size
        del tensors, new
    (out / "model.safetensors.index.json").write_text(
        json.dumps({"metadata": {"total_size": stats["bytes"]}, "weight_map": dict(sorted(weight_map.items()))},
                   indent=2) + "\n")  # fmt: skip
    config = json.loads((src / "config.json").read_text())
    config["quantization_config"] = quantization_config(config)
    (out / "config.json").write_text(json.dumps(config, indent=2, ensure_ascii=False) + "\n")
    # everything else a user needs to run it: tokenizer, chat template, processors, licence, assets
    for p in src.iterdir():
        if p.name in ("config.json", "model.safetensors.index.json", "README.md", "adapter", ".cache") or \
                p.name.endswith(".safetensors") or p.name.startswith("."):  # fmt: skip
            continue
        dst = out / p.name
        if p.is_dir():
            shutil.copytree(p, dst, dirs_exist_ok=True)
        else:
            shutil.copy2(p, dst)
    if errs:
        stats["max_rel_err"], stats["mean_rel_err"] = max(errs), sum(errs) / len(errs)
    return stats


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("src", type=Path)
    ap.add_argument("out", type=Path)
    ap.add_argument("--check", action="store_true", help="measure the relative weight error of every converted layer")
    a = ap.parse_args()
    print(json.dumps(convert(a.src, a.out, a.check), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
