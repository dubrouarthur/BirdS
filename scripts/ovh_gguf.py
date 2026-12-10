"""GGUF of a trained Bird adapter on OVHcloud AI Training: merge (shard by shard, scripts/merge_stream_hf.py), convert
with llama.cpp to bf16 GGUF, quantise (Q8_0, Q4_K_M), split in 5 GB parts, into bird-out/runs/<run>/gguf/.

CPU work on a GPU flavor for its RAM, cores and disk (h100-1-gpu: 28 cores, 350 GB RAM, 3 TB of local disk). No
Hugging Face token goes to the job: the base model is public, the adapter comes from the training run's folder.
The job's timeout is the hard cost cap; the ledger guard of scripts/ovh_pipeline.py checks the budget first.

  OVH_AUTH=oauth2 OVH_CLIENT_ID=proxy-injected OVH_CLIENT_SECRET=proxy-injected .venv/bin/python \
      scripts/ovh_gguf.py --sft-run v3-sft-20261210-0208 --extra <dir: tokenizer.json, tokenizer_config.json,
      chat_template.jinja> --name bird-35b-v3 [--dry-run]
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import ovh_pipeline as P  # noqa: E402

from birds import ovh  # noqa: E402

QUANTS = ("Q8_0", "Q4_K_M")


def command(name: str, base: str, quants: tuple[str, ...]) -> list[str]:
    q = " ".join(quants)
    inner = f"""set -euo pipefail; export HOME=/tmp PATH=/tmp/.local/bin:$PATH PIP_BREAK_SYSTEM_PACKAGES=1
test -e /workspace/sft/run/adapter-best/adapter_model.safetensors || {{ echo "missing adapter"; exit 2; }}
test -e /workspace/data/tools/merge_stream_hf.py || {{ echo "missing merge script"; exit 2; }}
df -h /tmp | tail -1; nproc; free -g | head -2
pip install -q --no-cache-dir safetensors huggingface_hub hf_xet 'transformers>=5.2,<6' sentencepiece protobuf numpy cmake
python -c "import urllib.request as u; u.urlretrieve('https://codeload.github.com/ggml-org/llama.cpp/tar.gz/refs/heads/master', '/tmp/llama.tgz')"
mkdir -p /tmp/llama.cpp && tar -xzf /tmp/llama.tgz -C /tmp/llama.cpp --strip-components 1
if ! command -v c++ >/dev/null || ! command -v cc >/dev/null; then  # no compiler in the image: zig's, from PyPI
  pip install -q --no-cache-dir ziglang; mkdir -p /tmp/zig
  printf '#!/bin/sh\\nexec python -m ziglang cc "$@"\\n' > /tmp/zig/cc; printf '#!/bin/sh\\nexec python -m ziglang c++ "$@"\\n' > /tmp/zig/c++
  chmod +x /tmp/zig/cc /tmp/zig/c++; export CC=/tmp/zig/cc CXX=/tmp/zig/c++
fi
echo "compiler: ${{CXX:-$(command -v c++)}}"
cmake -S /tmp/llama.cpp -B /tmp/build -DGGML_CUDA=OFF -DLLAMA_CURL=OFF -DLLAMA_BUILD_TESTS=OFF > /tmp/cmake.log 2>&1 \
  && cmake --build /tmp/build -j "$(nproc)" --target llama-quantize llama-gguf-split > /tmp/build.log 2>&1 \
  || {{ tail -30 /tmp/cmake.log /tmp/build.log; exit 3; }}
echo "llama.cpp tools built"
python /workspace/data/tools/merge_stream_hf.py --base {base} --adapter /workspace/sft/run/adapter-best \
  --out-dir /tmp/merged --extra /workspace/data/tools/extra
python /tmp/llama.cpp/convert_hf_to_gguf.py /tmp/merged --outtype bf16 --outfile /tmp/{name}-bf16.gguf
rm -rf /tmp/merged
for Q in {q}; do
  /tmp/build/bin/llama-quantize /tmp/{name}-bf16.gguf /tmp/{name}-$Q.gguf $Q "$(nproc)" | tail -3
  mkdir -p /workspace/output/gguf/$Q
  /tmp/build/bin/llama-gguf-split --split --split-max-size 5G /tmp/{name}-$Q.gguf /workspace/output/gguf/$Q/{name}-$Q
  rm -f /tmp/{name}-$Q.gguf
  ls -la /workspace/output/gguf/$Q
done
echo GGUF DONE"""
    return ["bash", "-c", inner]


def mmproj_command(name: str, base: str) -> list[str]:
    """The vision projector (image input) as its own GGUF: llama.cpp loads it next to the text model with --mmproj.
    Training adapted the language layers only, so the vision tower is the base's, converted as it is."""
    inner = f"""set -euo pipefail; export HOME=/tmp PATH=/tmp/.local/bin:$PATH PIP_BREAK_SYSTEM_PACKAGES=1
pip install -q --no-cache-dir safetensors huggingface_hub hf_xet 'transformers>=5.2,<6' sentencepiece protobuf numpy
python -c "import urllib.request as u; u.urlretrieve('https://codeload.github.com/ggml-org/llama.cpp/tar.gz/refs/heads/master', '/tmp/llama.tgz')"
mkdir -p /tmp/llama.cpp && tar -xzf /tmp/llama.tgz -C /tmp/llama.cpp --strip-components 1
python -c "from huggingface_hub import snapshot_download as s; s('{base}', local_dir='/tmp/base', allow_patterns=['*.json', '*.safetensors', 'tokenizer-compat/*'])"
cp /tmp/base/tokenizer-compat/* /tmp/base/
mkdir -p /workspace/output/gguf
python /tmp/llama.cpp/convert_hf_to_gguf.py /tmp/base --mmproj --outtype f16 --outfile /workspace/output/gguf/mmproj-{name}-f16.gguf
ls -la /workspace/output/gguf
echo MMPROJ DONE"""
    return ["bash", "-c", inner]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--sft-run", required=True)
    ap.add_argument("--extra", required=True, type=Path)
    ap.add_argument("--name", default="bird-35b-v3")
    ap.add_argument("--base", default="Qwen/Qwen4-35B-A3B")
    ap.add_argument("--prefix", default="v3/")
    ap.add_argument("--flavor", default="h100-1-gpu")
    ap.add_argument("--hours", type=float, default=2.5)
    ap.add_argument("--budget-eur", type=float, default=150.0)
    ap.add_argument("--quants", default=",".join(QUANTS))
    ap.add_argument("--mmproj", action="store_true", help="only the vision projector GGUF (image input)")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()

    prefix = a.prefix.rstrip("/") + "/"
    s3 = P.s3(a)
    here = Path(__file__).resolve().parent
    s3.put_file(P.DATA_BUCKET, prefix + "tools/merge_stream_hf.py", here / "merge_stream_hf.py")
    for f in ("tokenizer.json", "tokenizer_config.json", "chat_template.jinja"):
        s3.put_file(P.DATA_BUCKET, prefix + "tools/extra/" + f, a.extra / f)
    run = f"gguf-{a.name}-{time.strftime('%Y%m%d-%H%M')}"
    quants = tuple(q for q in a.quants.split(",") if q)
    cmd = mmproj_command(a.name, a.base) if a.mmproj else command(a.name, a.base, quants)
    spec = ovh.job_spec(f"bird-{run}", P.IMAGE, cmd, a.flavor, ovh.flavor_gpus(a.flavor),
                        int(a.hours * 3600), P.volumes(run, prefix, sft_run=a.sft_run),
                        labels={"run": run, "kind": "gguf"})  # fmt: skip
    P.submit(a, spec, "gguf", ovh.flavor_gpus(a.flavor))
    print(f"run {run} ; suivi : scripts/ovh_pipeline.py logs <JOB_ID> ; résultats : bird-out/runs/{run}/gguf/")


if __name__ == "__main__":
    main()
