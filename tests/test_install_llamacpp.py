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
    assert run(tmp_path, DETECT).splitlines()[-1] == "metal|llama-b12400-bin-macos-arm64.tar.gz|Apple M1|8|Q5_K_M|8192"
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
    # « bird stop » (and stop.sh, which calls it) stops Bird's own llama-server too, never another one
    assert '$(from_pidfile llama.pid llama-server) $(mine "$BIRD_HOME/llama.cpp/")' in SH
    assert 'rm -f "$BIRD_HOME/vllm.pid" "$BIRD_HOME/bird.pid" "$BIRD_HOME/llama.pid"' in SH
    assert (
        'printf \'%s|%s|%s|%s|%s\\n\' "$LLAMA_DEVICE" "$GGUF_FILE" "$accel" "$c" "$LLAMA_PORT" >"$LLAMA_CONF"' in block
    )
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


# ---- red team (b69482d): what broke, then fixed


def _spawn(tmp_path: Path, args: str) -> subprocess.Popen:
    """A process whose command line reads like a llama-server's (a sleeping sh script named llama-server)."""
    b = tmp_path / "srv"
    b.mkdir(exist_ok=True)
    fake(b, "llama-server", "sleep 30")
    return subprocess.Popen(["sh", str(b / "llama-server"), *args.split()])


def test_a_llama_server_that_is_not_birds_is_never_stopped(tmp_path):
    """Before: every llama-server of the account with « --port 8080 » was killed (the person's own, LM Studio's…),
    and so was whatever process had taken the pid in llama.pid. Now only the one started with Bird's key file."""
    home = tmp_path / "home"
    home.mkdir()
    foreign = _spawn(tmp_path, "--host 127.0.0.1 --port 8080 -m /models/other.gguf")
    ours = _spawn(tmp_path, f"--host 127.0.0.1 --port 8080 --api-key-file {home}/llama.key --no-ui")
    try:
        (home / "llama.pid").write_text(f"{foreign.pid}\n")  # a pid file that now names someone else's process
        run(tmp_path, "stop_previous_llama; echo done")
        assert foreign.poll() is None  # still running
        assert ours.wait(timeout=20) is not None  # stopped
        assert run(tmp_path, f"llama_ours {foreign.pid} || echo foreign").endswith("foreign")
    finally:
        for p in (foreign, ours):
            p.kill()
            p.wait()


def test_a_taken_port_moves_bird_to_the_next_free_one_unless_the_person_chose_it(tmp_path):
    import socket

    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    s.listen(1)
    busy = s.getsockname()[1]
    try:
        out = run(
            tmp_path, f'LLAMA_PORT={busy}; LLAMA_PORT_ASKED=""; pick_llama_port; echo "port=$LLAMA_PORT $BASE_URL"'
        )
        assert f"port={busy + 1} http://127.0.0.1:{busy + 1}/v1" in out or f"port={busy + 2}" in out, out
        assert f"Le port {busy} est pris" in out
        out = run(tmp_path, f"LLAMA_PORT={busy}; LLAMA_PORT_ASKED=1; pick_llama_port; echo after")
        assert f"die: Le port {busy} est déjà pris" in out and "after" not in out
    finally:
        s.close()


def test_a_resumed_download_only_asks_for_the_space_still_missing(tmp_path):
    """Before: 6 GB free were required again after a cut at 4 GB, so a nearly full disk refused a download that fit."""
    gg = tmp_path / "home" / "models" / "Bird-S-4B-GGUF"
    part = gg / ".cache" / "huggingface" / "download"
    part.mkdir(parents=True)
    with open(part / "abc.etag.incomplete", "wb") as f:
        f.truncate(4 * 1073741824)  # sparse: 4 GB already there
    b = tmp_path / "bin"
    b.mkdir()
    venv = tmp_path / "venv" / "bin"
    venv.mkdir(parents=True)
    fake(venv, "hf", "exit 0")
    script = ('VENV="' + str(tmp_path / "venv") + '"; HF_TOKEN=x; need_space() { echo "need=$2"; }; '
              'get_gguf Bird-S-4B-Q8_0.gguf')  # fmt: skip
    assert "need=2" in run(tmp_path, script)
    (part / "abc.etag.incomplete").unlink()
    assert "need=6" in run(tmp_path, script)


def test_an_8_gb_machine_takes_q5_so_metal_keeps_the_model_and_its_vision(tmp_path):
    """Q8_0 (4.5 GB) + vision (0.7 GB) + an 8 192-token cache (~1.2 GB) is more than an 8 GB Mac lets Metal use."""
    mac(tmp_path, "arm64", 8, "Apple M1")
    assert run(tmp_path, DETECT).splitlines()[-1].split("|")[4] == "Q5_K_M"
    mac(tmp_path, "arm64", 9, "Apple M1")
    assert run(tmp_path, DETECT).splitlines()[-1].split("|")[4] == "Q8_0"


def test_a_graphics_chip_that_fails_for_any_reason_falls_back_to_the_processor(tmp_path):
    for why, accel, cont in [("mémoire insuffisante", "cpu", True), ("Segmentation fault", "vulkan", True),
                             ("le programme llama.cpp ne s'ouvre pas", "metal", True),
                             ("le port 8080 est pris", "vulkan", False),
                             ("fichier du modèle illisible", "metal", False), ("Segmentation fault", "cpu", False)]:  # fmt: skip
        out = run(tmp_path, f'llama_retry "{why}" {accel} && echo retry || echo stop')
        assert out.endswith("retry" if cont else "stop"), (why, accel, out)


def test_a_binary_that_does_not_open_is_not_kept_for_the_next_run(tmp_path):
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as t:
        data = b"#!/bin/sh\nexit 1\n"
        info = tarfile.TarInfo("llama-b12400/llama-server")
        info.size, info.mode = len(data), 0o755
        t.addfile(info, io.BytesIO(data))
    tgz = tmp_path / "release.tar.gz"
    tgz.write_bytes(buf.getvalue())
    b = tmp_path / "bin"
    b.mkdir()
    fake(b, "curl", f'while [ $# -gt 0 ]; do [ "$1" = -o ] && {{ cp "{tgz}" "$2"; exit 0; }}; shift; done; exit 1')
    good = hashlib.sha256(tgz.read_bytes()).hexdigest()
    out = run(tmp_path, f"llama_sha() {{ echo {good}; }}; get_llama llama-b12400-bin-ubuntu-x64.tar.gz || echo failed")
    assert out.endswith("failed")
    assert not (tmp_path / "home" / "llama.cpp" / "llama-b12400-bin-ubuntu-x64").exists()


def test_the_homebrew_fallback_does_not_upgrade_the_persons_other_packages():
    block = SH[SH.index("llama_from_brew() {") : SH.index("# llama_hf_login")]
    assert "HOMEBREW_NO_AUTO_UPDATE=1" in block and "HOMEBREW_NO_INSTALL_UPGRADE=1" in block
    assert "HOMEBREW_NO_INSTALLED_DEPENDENTS_CHECK=1" in block


def test_a_download_cut_by_a_full_disk_says_so_not_the_network(tmp_path):
    """Enough room at the check, then the disk fills up during the download (another program, a bigger file)."""
    b = tmp_path / "bin"
    b.mkdir()
    n = tmp_path / "df-calls"
    fake(b, "df", f'c=$(cat "{n}" 2>/dev/null || echo 0); echo $((c + 1)) >"{n}"; echo "Filesystem 1K Used Avail"; '
                  f'if [ "$c" -eq 0 ]; then echo "/dev/x 1 1 99999999 1% /"; else echo "/dev/x 1 1 100 99% /"; fi')  # fmt: skip
    venv = tmp_path / "venv" / "bin"
    venv.mkdir(parents=True)
    fake(venv, "hf", "exit 1")
    out = run(tmp_path, 'VENV="' + str(tmp_path / "venv") + '"; HF_TOKEN=x; get_gguf Bird-S-4B-Q8_0.gguf')
    assert "Go libres pour finir le téléchargement du modèle" in out and "vérifiez votre connexion" not in out, out
    n.unlink()
    fake(b, "df", 'echo "Filesystem 1K Used Avail"; echo "/dev/x 1 1 99999999 1% /"')
    out = run(tmp_path, 'VENV="' + str(tmp_path / "venv") + '"; HF_TOKEN=x; get_gguf Bird-S-4B-Q8_0.gguf')
    assert "die: Téléchargement du modèle impossible : vérifiez votre connexion" in out, out


# ---- Bird 35B (BIRD_SERVED_MODEL=bird-35b): the same llama.cpp path, its GGUF in parts and its vision

B35 = {"BIRD_SERVED_MODEL": "bird-35b"}


def test_bird_35b_takes_its_own_repo_vision_and_alias_and_the_4b_is_unchanged(tmp_path):
    show = 'echo "$GGUF_REPO|$MMPROJ_FILE|$LLAMA_ALIAS|${GGUF_DIR##*/}"'
    assert run(tmp_path, show, B35).splitlines()[-1] == (
        "adubrou/bird-35b-v3-gguf|mmproj-bird-35b-v3-f16.gguf|Bird-35B|bird-35b-v3-gguf"
    )
    assert run(tmp_path, show).splitlines()[-1] == (
        "adubrou/Bird-S-4B-GGUF|mmproj-bird-s-4b-f16.gguf|Bird-S-4B|Bird-S-4B-GGUF"
    )
    assert "die: BIRD_SERVED_MODEL=bird-9000 : modèle inconnu" in run(tmp_path, show, {"BIRD_SERVED_MODEL": "bird-9000"})


def test_bird_35b_picks_its_file_and_context_from_memory_and_says_honestly_when_it_does_not_fit(tmp_path):
    for mem, line in [(128, "Q8_0|32768"), (64, "Q4_K_M|32768"), (48, "Q4_K_M|16384")]:
        mac(tmp_path, "arm64", mem, "Apple M3 Max")
        assert run(tmp_path, DETECT, B35).splitlines()[-1].split("|")[4:] == line.split("|"), mem
    fits = 'llama_detect; llama_fits "$(llama_quant)" && echo fits'
    mac(tmp_path, "arm64", 48, "Apple M3 Max")
    assert run(tmp_path, fits, B35).endswith("fits")
    mac(tmp_path, "arm64", 32, "Apple M2 Pro")
    out = run(tmp_path, fits, B35)
    assert "die: Bird 35B demande 48 Go de mémoire ou plus ; cette machine en a 32" in out and "fits" not in out
    assert "relancez sans BIRD_SERVED_MODEL" in out
    mac(tmp_path, "arm64", 64, "Apple M3 Max")
    out = run(tmp_path, fits, {**B35, "BIRD_GGUF": "Q8_0"})
    assert "Q8_0 demande 72 Go de mémoire ; cette machine en a 64" in out and "BIRD_GGUF=Q4_K_M" in out
    # the 4B never asks for that much
    mac(tmp_path, "arm64", 8, "Apple M1")
    assert run(tmp_path, fits).endswith("fits")
    # the check comes before any download
    block = SH[SH.index("run_llamacpp() {") :]
    assert block.index('llama_fits "$quant"') < block.index('get_gguf_parts "$quant"')


def test_bird_35b_downloads_every_part_and_its_vision_and_llama_cpp_opens_the_first_part(tmp_path):
    venv = tmp_path / "venv" / "bin"
    venv.mkdir(parents=True)
    calls = tmp_path / "hf-calls"
    # a fake « hf download »: records its arguments and writes the parts and the vision projector
    fake(venv, "hf", f'echo "$*" >>"{calls}"; d=""; while [ $# -gt 0 ]; do [ "$1" = --local-dir ] && d="$2"; shift; done; '
                     'mkdir -p "$d/Q4_K_M"; for i in 1 2 3; do echo x >"$d/Q4_K_M/bird-35b-v3-Q4_K_M-0000$i-of-00003.gguf"; done; '
                     'echo x >"$d/mmproj-bird-35b-v3-f16.gguf"')  # fmt: skip
    script = ('VENV="' + str(tmp_path / "venv") + '"; HF_TOKEN=x; need_space() { echo "need=$2"; }; '
              'get_gguf_parts Q4_K_M; echo "file=$GGUF_FILE"')  # fmt: skip
    out = run(tmp_path, script, B35)
    assert "need=40" in out and "36 Go en plusieurs morceaux" in out
    assert out.splitlines()[-1] == "file=Q4_K_M/bird-35b-v3-Q4_K_M-00001-of-00003.gguf"
    got = calls.read_text().splitlines()
    assert got[0].startswith("download adubrou/bird-35b-v3-gguf --include *Q4_K_M* --local-dir ")
    assert got[1].startswith("download adubrou/bird-35b-v3-gguf mmproj-bird-35b-v3-f16.gguf --local-dir ")
    # already there: a quick check, and the same first part
    out = run(tmp_path, script, B35)
    assert "need=" not in out and out.splitlines()[-1] == "file=Q4_K_M/bird-35b-v3-Q4_K_M-00001-of-00003.gguf"
    # a single-file layout works too
    gg = tmp_path / "home" / "models" / "bird-35b-v3-gguf"
    for p in (gg / "Q4_K_M").iterdir():
        p.unlink()
    (gg / "bird-35b-v3-Q8_0.gguf").write_text("x")
    assert run(tmp_path, "gguf_first Q8_0", B35).splitlines()[-1] == "bird-35b-v3-Q8_0.gguf"
    # llama.cpp is started on that first part with the 35B's vision projector, and Bird local serves the 35B
    block = SH[SH.index("# ---- 3 bis.") : SH.index("# ---- 3. le modèle (vLLM)")]
    assert '-m "$GGUF_DIR/$GGUF_FILE" --mmproj "$GGUF_DIR/$MMPROJ_FILE"' in block
    assert "export BIRD_SERVED_MODEL" in block
    assert 'echo "SERVED_MODEL=$(q "${BIRD_SERVED_MODEL:-}")"' in SH
    assert '[ -z "$SERVED_MODEL" ] || export BIRD_SERVED_MODEL="$SERVED_MODEL"' in SH
    # with or without an NVIDIA card, the 35B goes through llama.cpp
    step3 = SH[SH.index("# ---- 3. le modèle (vLLM)") :]
    assert step3.index("elif is_35b; then") < step3.index('BASE_URL="http://127.0.0.1:$VLLM_PORT/v1"')


@pytest.fixture
def q8_cache(tmp_path):
    root = tmp_path / "home" / "models" / "bird-35b-v3-gguf"
    parts = root / "Q8_0"
    parts.mkdir(parents=True)
    for i in range(1, 11):
        (parts / f"bird-35b-v3-Q8_0-{i:05d}-of-00010.gguf").write_bytes(b"GGUF")
    (root / "mmproj-bird-35b-v3-f16.gguf").write_bytes(b"vision")
    (tmp_path / "venv" / "bin").mkdir(parents=True)
    return parts


def _download_q8(tmp_path, hf):
    if hf:
        fake(tmp_path / "venv" / "bin", "hf", hf)
    script = (
        f'set -eu; VENV="{tmp_path / "venv"}"; HF_TOKEN=x; need_space() {{ echo "need=$2"; }}; '
        'get_gguf_parts Q8_0; echo "file=$GGUF_FILE"'
    )
    return run(tmp_path, script, B35)


@pytest.mark.parametrize(("part", "empty"), [(1, False), (2, False), (8, True), (10, False)])
def test_bird_35b_rejects_missing_or_empty_q8_parts_even_if_hf_reports_success(tmp_path, q8_cache, part, empty):
    piece = q8_cache / f"bird-35b-v3-Q8_0-{part:05d}-of-00010.gguf"
    if empty:
        piece.write_bytes(b"")
    else:
        piece.unlink()
    # Neither a different model nor HF's temporary cache can complete this set.
    (q8_cache / f"other-Q8_0-{part:05d}-of-00010.gguf").write_bytes(b"GGUF")
    (q8_cache.parent / ".cache").mkdir()
    (q8_cache.parent / ".cache" / "bird-35b-v3-Q8_0.gguf").write_bytes(b"GGUF")
    assert not run(tmp_path, "gguf_first Q8_0", B35)
    out = _download_q8(tmp_path, "exit 0")
    assert "die: Bird 35B (Q8_0) incomplet" in out and "file=" not in out
    if part > 1:
        assert f"Morceau {part}/10 manquant ou vide" in out


def test_bird_35b_resumes_q8_after_missing_second_part_and_works_offline(tmp_path, q8_cache):
    missing = q8_cache / "bird-35b-v3-Q8_0-00002-of-00010.gguf"
    missing.unlink()
    out = _download_q8(tmp_path, "exit 1")
    assert "die:" in out and "file=" not in out
    expected = "file=Q8_0/bird-35b-v3-Q8_0-00001-of-00010.gguf"
    out = _download_q8(tmp_path, f'printf GGUF >"{missing}"')
    assert "need=64" in out and out.endswith(expected)
    out = _download_q8(tmp_path, "exit 1")
    assert "need=" not in out and out.endswith(expected)
    # A failed refresh must not cause the installer to trust its check from before the refresh.
    out = _download_q8(tmp_path, f': >"{missing}"; exit 1')
    assert "die: Bird 35B (Q8_0) incomplet" in out and "file=" not in out


def test_bird_35b_checks_the_projector_after_download(tmp_path, q8_cache):
    (q8_cache.parent / "mmproj-bird-35b-v3-f16.gguf").write_bytes(b"")
    out = _download_q8(tmp_path, "exit 0")
    assert "fichier de vision" in out and "file=" not in out


def test_bird_35b_accepts_complete_q8_cache_or_a_real_single_file_without_hf(tmp_path, q8_cache):
    assert _download_q8(tmp_path, None) == "file=Q8_0/bird-35b-v3-Q8_0-00001-of-00010.gguf"
    (q8_cache / "bird-35b-v3-Q8_0-00001-of-00010.gguf").unlink()
    single = q8_cache.parent / "bird-35b-v3-Q8_0.gguf"
    single.touch()
    assert not run(tmp_path, "gguf_first Q8_0", B35)
    single.write_bytes(b"GGUF")
    assert _download_q8(tmp_path, None) == "file=bird-35b-v3-Q8_0.gguf"
