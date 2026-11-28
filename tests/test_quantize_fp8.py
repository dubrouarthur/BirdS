"""scripts/quantize_fp8.py: Bird S 4B in the native FP8 format of vLLM (128×128 blocks), for PCs with an 8 GB card."""

import importlib.util
import sys
from pathlib import Path

import pytest

SPEC = importlib.util.spec_from_file_location("quantize_fp8", Path(__file__).parents[1] / "scripts" / "quantize_fp8.py")
q = importlib.util.module_from_spec(SPEC)
sys.modules["quantize_fp8"] = q
SPEC.loader.exec_module(q)

CONFIG = {
    "vision_config": {"depth": 2},
    "text_config": {"layer_types": ["linear_attention", "full_attention"]},
}


def test_only_the_large_language_layers_are_converted():
    yes = ["model.language_model.layers.0.linear_attn.in_proj_qkv.weight",
           "model.language_model.layers.0.linear_attn.in_proj_z.weight",
           "model.language_model.layers.3.self_attn.o_proj.weight",
           "model.language_model.layers.7.mlp.down_proj.weight"]  # fmt: skip
    no = ["model.language_model.layers.0.linear_attn.in_proj_a.weight", "model.language_model.layers.0.linear_attn.conv1d.weight",
          "model.language_model.embed_tokens.weight", "model.visual.blocks.0.attn.qkv.weight", "lm_head.weight",
          "model.language_model.layers.0.input_layernorm.weight"]  # fmt: skip
    assert all(q.should_convert(n, 2) for n in yes)
    assert not any(q.should_convert(n, 2) for n in no)
    assert not q.should_convert(yes[0], 1)


def test_quantization_config_matches_the_native_vllm_format():
    c = q.quantization_config(CONFIG)
    assert {k: c[k] for k in ("activation_scheme", "fmt", "quant_method", "weight_block_size")} == {
        "activation_scheme": "dynamic", "fmt": "e4m3", "quant_method": "fp8", "weight_block_size": [128, 128]}
    keep = c["modules_to_not_convert"]
    assert "model.visual.blocks.1.attn.qkv" in keep and "visual.blocks.1.attn.qkv_proj" in keep and "lm_head" in keep
    assert "model.language_model.layers.0.linear_attn.in_proj_a" in keep  # linear attention layer
    assert "model.language_model.layers.1.self_attn.q_norm" in keep  # full attention layer
    assert "model.language_model.layers.1.linear_attn.conv1d" not in keep


def test_block_quantization_round_trip():
    torch = pytest.importorskip("torch")
    torch.manual_seed(0)
    w = (torch.randn(300, 260) * 0.02).to(torch.bfloat16)  # not a multiple of 128: padded blocks
    fp8, scale = q.quantize_block(w)
    assert fp8.dtype == torch.float8_e4m3fn and fp8.shape == w.shape and scale.shape == (3, 3)
    back = q.dequantize_block(fp8, scale)
    rel = float((back - w.float()).norm() / w.float().norm())
    assert rel < 0.05
