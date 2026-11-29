"""install.sh without an NVIDIA card: llama.cpp and the GGUF build of Bird (Mac with Metal, Mac Intel, Linux and WSL
on the processor, Vulkan on Linux). The functions are run in sh with fake ``uname`` / ``sysctl`` / ``curl``."""

import hashlib
import io
import re
import subprocess
import tarfile
from pathlib import Path

import pytest

SH = (Path(__file__).resolve().parents[1] / "birds" / "web" / "install.sh").read_text()
FNS = SH[SH.index('MODEL_HDR=""') : SH.index("# ---- 3. le modèle (vLLM)")]
PRELUDE = 'say() { echo "say: $*"; }\nok() { echo "ok: $*"; }\ndie() { echo "die: $*"; exit 1; }\n'


def fake(bin_dir: Path, name: str, body: str) -> None:
    p = bin_dir / name
    p.write_text("#!/bin/sh\n" + body + "\n")
    p.chmod(0o755)


def run(tmp_path: Path, script: str, env: dict | None = None) -> str:
    bin_dir = tmp_path / "bin"
    e = {"PATH": f"{bin_dir}:/usr/bin:/bin", "BIRD_HOME": str(tmp_path / "home"), "LOGS": str(tmp_path / "logs")}
    e.update(env or {})
    (tmp_path / "logs").mkdir(exist_ok=True)
    r = subprocess.run(["sh", "-c", PRELUDE + FNS + script], capture_output=True, text=True, env=e)
    return (r.stdout + r.stderr).strip()


def mac(tmp_path: Path, arch: str, mem_gb: int, brand: str) -> None:
    b = tmp_path / "bin"
    b.mkdir(exist_ok=True)
    fake(b, "uname", f'case "$1" in -s) echo Darwin ;; -m) echo {arch} ;; *) echo Darwin ;; esac')
    fake(b, "sysctl", f'case "$2" in hw.memsize) echo {mem_gb * 1073741824} ;; machdep.cpu.brand_string) '
                      f'echo "{brand}" ;; *) exit 1 ;; esac')  # fmt: skip


DETECT = 'llama_detect; echo "$LLAMA_ACCEL|$LLAMA_ASSET|$LLAMA_DEVICE|$RAM_GB|$(llama_quant)|$(llama_ctx)"'


def test_apple_silicon_uses_metal_the_q8_file_and_a_context_sized_to_memory(tmp_path):
    mac(tmp_path, "arm64", 16, "Apple M2")
    assert run(tmp_path, DETECT).splitlines()[-1] == "metal|llama-b12400-bin-macos-arm64.tar.gz|Apple M2|16|Q8_0|16384"
    mac(tmp_path, "arm64", 8, "Apple M1")
    assert run(tmp_path, DETECT).splitlines()[-1] == "metal|llama-b12400-bin-macos-arm64.tar.gz|Apple M1|8|Q8_0|8192"
    out = run(tmp_path, 'llama_detect; llama_on "$LLAMA_ACCEL"')
    assert out.endswith("Apple M1 · Metal")


def test_a_mac_with_little_memory_takes_the_lighter_q5_file(tmp_path):
    mac(tmp_path, "arm64", 4, "Apple M1")
    assert run(tmp_path, DETECT).splitlines()[-1].split("|")[4:] == ["Q5_K_M", "8192"]
    # the person's choice wins
    assert run(tmp_path, DETECT, {"BIRD_GGUF": "Q8_0"}).splitlines()[-1].split("|")[4] == "Q8_0"


def test_an_intel_mac_runs_on_the_processor_and_is_told_it_is_slow(tmp_path):
    mac(tmp_path, "x86_64", 16, "Intel(R) Core(TM) i7-8850H CPU @ 2.60GHz")
    acc, asset, dev, *_ = run(tmp_path, DETECT).splitlines()[-1].split("|")
    assert (acc, asset, dev) == ("cpu", "llama-b12400-bin-macos-x64.tar.gz", "Intel Core i7-8850H")
    assert "processeur (CPU)" in run(tmp_path, 'llama_detect; llama_on "$LLAMA_ACCEL"')
    assert "il marche, mais lentement" in SH and 'if [ "$LLAMA_ACCEL" = cpu ]; then' in SH


def test_a_rosetta_terminal_on_apple_silicon_still_gets_metal(tmp_path):
    mac(tmp_path, "x86_64", 16, "Apple M3")
    fake(tmp_path / "bin", "sysctl", 'case "$2" in hw.memsize) echo 17179869184 ;; machdep.cpu.brand_string) '
                                     'echo "Apple M3" ;; sysctl.proc_translated) echo 1 ;; *) exit 1 ;; esac')  # fmt: skip
    assert run(tmp_path, DETECT).splitlines()[-1].startswith("metal|llama-b12400-bin-macos-arm64.tar.gz|Apple M3")


def test_linux_without_nvidia_runs_on_the_processor_or_vulkan(tmp_path):
    b = tmp_path / "bin"
    b.mkdir()
    fake(b, "uname", 'case "$1" in -s) echo Linux ;; -m) echo x86_64 ;; *) echo Linux ;; esac')
    acc, asset, *_ = run(tmp_path, DETECT).splitlines()[-1].split("|")
    assert (acc, asset) == ("cpu", "llama-b12400-bin-ubuntu-x64.tar.gz")
    # vulkaninfo --summary: deviceType comes before deviceName; a software renderer (llvmpipe) is no graphics chip
    fake(b, "vulkaninfo", 'printf "GPU0:\\n\tdeviceType = PHYSICAL_DEVICE_TYPE_CPU\\n\tdeviceName = llvmpipe\\n'
                          'GPU1:\\n\tdeviceType = PHYSICAL_DEVICE_TYPE_INTEGRATED_GPU\\n\tdeviceName = AMD Radeon 780M\\n"')  # fmt: skip
    line = run(tmp_path, DETECT + '; llama_on "$LLAMA_ACCEL"').splitlines()
    assert line[-2].split("|")[:2] == ["vulkan", "llama-b12400-bin-ubuntu-vulkan-x64.tar.gz"]
    assert line[-1] == "AMD Radeon 780M · Vulkan"
    # a software renderer only: the processor
    fake(b, "vulkaninfo", 'printf "GPU0:\\n\tdeviceType = PHYSICAL_DEVICE_TYPE_CPU\\n\tdeviceName = llvmpipe\\n"')
    assert run(tmp_path, DETECT).splitlines()[-1].startswith("cpu|llama-b12400-bin-ubuntu-x64")
    # the processor archive is at hand for a Vulkan driver that refuses
    assert 'LLAMA_ASSET_CPU="llama-$LLAMA_TAG-bin-$(printf' in SH


def test_every_archive_has_a_pinned_sha256_and_a_wrong_one_is_never_opened(tmp_path):
    assets = re.findall(r"^\s+(llama-b12400-bin-[a-z0-9-]+\.tar\.gz)\) echo ([0-9a-f]+) ;;$", SH, re.M)
    names = {a for a, _ in assets}
    assert names == {f"llama-b12400-bin-{p}.tar.gz" for p in ("macos-arm64", "macos-x64", "ubuntu-x64", "ubuntu-arm64",
                                                               "ubuntu-vulkan-x64", "ubuntu-vulkan-arm64")}  # fmt: skip
    assert all(len(s) == 64 for _, s in assets)
    assert re.search(r"^LLAMA_TAG=b12400\b", SH, re.M)
    assert "https://github.com/ggml-org/llama.cpp/releases/download/$LLAMA_TAG/$1" in SH
    # a fake release: a tarball laid out like the official one, served by a fake curl
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as t:
        data = b"#!/bin/sh\necho version: 12400\n"
        info = tarfile.TarInfo("llama-b12400/llama-server")
        info.size, info.mode = len(data), 0o755
        t.addfile(info, io.BytesIO(data))
    tgz = tmp_path / "release.tar.gz"
    tgz.write_bytes(buf.getvalue())
    b = tmp_path / "bin"
    b.mkdir()
    fake(b, "curl", f'while [ $# -gt 0 ]; do [ "$1" = -o ] && {{ cp "{tgz}" "$2"; exit 0; }}; shift; done; exit 1')
    good = hashlib.sha256(tgz.read_bytes()).hexdigest()
    a = "llama-b12400-bin-ubuntu-x64.tar.gz"
    out = run(tmp_path, f'llama_sha() {{ echo {good}; }}; get_llama {a} && echo "bin=$LLAMA_BIN"')
    assert f"bin={tmp_path}/home/llama.cpp/llama-b12400-bin-ubuntu-x64/llama-b12400/llama-server" in out
    # the same archive with another sum: deleted, never extracted, the installer stops
    home2 = tmp_path / "home2"
    out = run(tmp_path, f"llama_sha() {{ echo {'0' * 64}; }}; get_llama {a}; echo after", {"BIRD_HOME": str(home2)})
    assert "die: llama.cpp : l'archive téléchargée n'a pas la somme SHA-256 attendue" in out and "after" not in out
    assert not list((home2 / "llama.cpp").rglob("llama-server")) and not list((home2 / "llama.cpp").glob("*.part"))
    # an archive with no sum in the script is never downloaded
    assert run(tmp_path, "get_llama llama-b12400-bin-win-cpu-x64.zip || echo refused").endswith("refused")


def test_quarantine_is_lifted_from_birds_folder_only_and_nothing_touches_sudo_path_or_shell_files():
    block = SH[SH.index("# ---- 3 bis.") : SH.index("# ---- 3. le modèle (vLLM)")]
    assert 'xattr -dr com.apple.quarantine "$dir"' in block and block.count("xattr ") == 2  # command -v + the call
    code = "\n".join(line.split(" # ")[0] for line in block.splitlines() if not line.lstrip().startswith("#"))
    assert "sudo" not in code
    assert not re.search(r"\bexport PATH|PATH=|\.zshrc|\.bashrc|\.profile|/etc/", code)
    assert "brew install llama.cpp" in block and "command -v brew" in block  # Homebrew only if already there
    assert "--api-key-file" in block and "--api-key " not in block  # the key never on a command line


def test_the_server_is_started_like_vllm_local_only_keyed_and_remembered(tmp_path):
    block = SH[SH.index("# ---- 3 bis.") : SH.index("# ---- 3. le modèle (vLLM)")]
    for flag in ("--host 127.0.0.1", '--port "$LLAMA_PORT"', '--mmproj "$GGUF_DIR/$MMPROJ_FILE"', "--jinja",
                 '-ngl "$ngl"', '-c "$3"', '--alias "$LLAMA_ALIAS"', "--offline"):  # fmt: skip
        assert flag in block, flag
    assert 'echo "$LLAMA_PID" >"$BIRD_HOME/llama.pid"' in block
    assert '"$BIRD_HOME/llama.pid"; do' in SH  # stop.sh stops llama-server too
    assert 'printf \'%s|%s|%s|%s\\n\' "$LLAMA_DEVICE" "$GGUF_FILE" "$accel" "$c" >"$LLAMA_CONF"' in block
    assert 'set -- "$saved|réglages de votre dernier démarrage" "$@"' in block
    assert '"$HF" download "$GGUF_REPO" "$1" "$MMPROJ_FILE" --local-dir "$GGUF_DIR"' in block
    assert 'need_space "$BIRD_HOME" "$gb" "le modèle"' in block
    assert block.index("llama_hf_login") < block.index('need_space "$BIRD_HOME"')
    # the key: a 0600 file, read by curl from a header file and by Bird local from its environment
    out = run(
        tmp_path,
        'mkdir -p "$BIRD_HOME"; llama_key; stat -c %a "$LLAMA_KEY_FILE" "$MODEL_HDR"; wc -c <"$LLAMA_KEY_FILE"',
    )
    assert out.splitlines() == ["600", "600", "48"]
    assert 'BIRD_LOCAL_VLLM_KEY="$(cat "$MODEL_KEY_FILE" || true)"; export BIRD_LOCAL_VLLM_KEY' in SH
    assert (
        'row "Modèle" "${MODEL_LABEL:-' in SH and 'MODEL_LABEL="$LLAMA_ALIAS ($quant) · $(llama_on "$accel")"' in block
    )


def test_the_start_is_followed_on_llama_servers_real_log_and_a_stop_names_its_cause(tmp_path):
    lines = (Path(__file__).parent / "fixtures" / "llama_start.log").read_text().splitlines()
    log, text, seen = tmp_path / "llama.log", "", []
    for line in lines:
        text += line + "\n"
        log.write_text(text)
        seen.append(int(run(tmp_path, f'llama_stage "{log}"').split("|")[0]))
    assert seen == sorted(seen) and seen[0] == 5 and seen[-1] == 97, seen
    assert len(set(seen)) >= 4, seen  # several readable steps, one line each
    (tmp_path / "logs").mkdir(exist_ok=True)
    for line, words in [("main: couldn't bind HTTP server socket, hostname: 127.0.0.1, port: 8080", "le port 8080"),
                        ("ggml_metal_buffer: error: failed to allocate buffer, size = 6000 MiB", "mémoire insuffisante"),
                        ("dyld: Library not loaded: @rpath/libggml.dylib", "ne s'ouvre pas"),
                        ("gguf_init_from_file_impl: invalid magic characters", "fichier du modèle illisible")]:  # fmt: skip
        (tmp_path / "logs" / "llama.log").write_text("x\n" + line + "\n")
        assert words in run(tmp_path, "llama_reason"), line
    (tmp_path / "logs" / "llama.log").write_text("x\n")
    assert "faute de mémoire vive" in run(tmp_path, "LLAMA_EXIT=137; RAM_GB=8; llama_reason")


@pytest.mark.parametrize("script", ["birds/web/install.sh"])
def test_install_sh_parses(script):
    path = Path(__file__).resolve().parents[1] / script
    assert subprocess.run(["sh", "-n", str(path)], capture_output=True).returncode == 0


def test_bird_local_finds_llama_cpps_structured_outputs_first(monkeypatch):
    """llama.cpp ignores the fields it does not know: asked with vLLM's ``structured_outputs`` first, it wrote freely
    to the limit and, on a processor, the 6 s probe ran out (« Sorties structurées : non détectées », measured on
    llama-server b12400). Recognised by its /v1/models answer, it is asked with its own ``json_schema`` first."""
    import json

    import httpx

    from birds.harness import router
    from birds.web import local

    monkeypatch.setattr(router, "_cache", {})
    asked = []

    def handler(request):
        if request.url.path.endswith("/models"):
            return httpx.Response(200, json={"object": "list", "data": [{"id": "Bird-S-4B", "owned_by": "llamacpp"}]})
        body = json.loads(request.content)
        asked.append(next((k for k in router.STRUCTURED_KINDS if k in body), ""))
        text = '{"probe": "bird-router-ok"}' if "json_schema" in body else "Bonjour, je suis un assistant…"
        return httpx.Response(200, json={"choices": [{"text": text, "finish_reason": "stop"}], "usage": {}})

    st = local.probe_vllm("http://127.0.0.1:8080/v1", transport=httpx.MockTransport(handler))
    assert st.ok and st.model == "Bird-S-4B" and st.structured == "json_schema" and asked == ["json_schema"]
    assert local.is_llamacpp({"data": [{"id": "x", "owned_by": "vllm"}]}) is False
    assert local.is_llamacpp([]) is False
