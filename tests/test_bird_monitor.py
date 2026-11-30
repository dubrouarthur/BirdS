"""« bird monitor » (scripts/bird_monitor.py) : le tableau de bord de terminal de Bird local.

The collecting and drawing functions are pure and tested on outputs in the tools' real formats (nvidia-smi CSV, the
Prometheus text of vLLM and llama.cpp, /proc, vm_stat); the monitor itself runs in a pseudo-terminal against fake
servers and a fake nvidia-smi: it draws, answers q / d / o, puts the terminal back, leaves with the right code."""

from __future__ import annotations

import fcntl
import importlib.util
import json
import os
import pty
import re
import select
import signal
import struct
import subprocess
import sys
import termios
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "bird_monitor.py"
spec = importlib.util.spec_from_file_location("bird_monitor", SCRIPT)
bm = importlib.util.module_from_spec(spec)
sys.modules["bird_monitor"] = bm
spec.loader.exec_module(bm)

# nvidia-smi --query-gpu=name,utilization.gpu,memory.used,memory.total,temperature.gpu,power.draw
#   --format=csv,noheader,nounits
SMI_DESKTOP = "NVIDIA GeForce RTX 5070 Laptop GPU, 37, 6144, 8151, 54, 41.26\n"
SMI_WSL_LAPTOP = "NVIDIA GeForce RTX 5070 Laptop GPU, 12, 5632, 8151, 47, [N/A]\n"  # the driver gives no power there
SMI_TWO_CARDS = "NVIDIA RTX A6000, 91, 40120, 49140, 71, 268.90\nNVIDIA RTX A6000, 3, 12, 49140, 38, 21.02\n"
SMI_ERROR = "Unable to determine the device handle for GPU0000:01:00.0: Unknown Error\n"

# vLLM GET /metrics (prometheus_client text format: HELP / TYPE lines, labels, histograms, _created samples)
VLLM_METRICS = """\
# HELP python_gc_objects_collected_total Objects collected during gc
# TYPE python_gc_objects_collected_total counter
python_gc_objects_collected_total{generation="0"} 11934.0
# HELP vllm:num_requests_running Number of requests currently running on GPU.
# TYPE vllm:num_requests_running gauge
vllm:num_requests_running{engine="0",model_name="adubrou/Bird-S-4B-FP8"} 1.0
# HELP vllm:num_requests_waiting Number of requests waiting to be processed.
# TYPE vllm:num_requests_waiting gauge
vllm:num_requests_waiting{engine="0",model_name="adubrou/Bird-S-4B-FP8"} 0.0
# HELP vllm:prompt_tokens_total Number of prefill tokens processed.
# TYPE vllm:prompt_tokens_total counter
vllm:prompt_tokens_total{engine="0",model_name="adubrou/Bird-S-4B-FP8"} 48211.0
# HELP vllm:generation_tokens_total Number of generation tokens processed.
# TYPE vllm:generation_tokens_total counter
vllm:generation_tokens_total{engine="0",model_name="adubrou/Bird-S-4B-FP8"} 5234.0
# HELP vllm:generation_tokens_created Number of generation tokens processed.
# TYPE vllm:generation_tokens_created gauge
vllm:generation_tokens_created{engine="0",model_name="adubrou/Bird-S-4B-FP8"} 1.7646e+09
# HELP vllm:request_success_total Count of successfully processed requests.
# TYPE vllm:request_success_total counter
vllm:request_success_total{engine="0",finished_reason="stop",model_name="adubrou/Bird-S-4B-FP8"} 9.0
vllm:request_success_total{engine="0",finished_reason="length",model_name="adubrou/Bird-S-4B-FP8"} 3.0
vllm:request_success_total{engine="0",finished_reason="abort",model_name="adubrou/Bird-S-4B-FP8"} 0.0
# HELP vllm:time_to_first_token_seconds Histogram of time to first token in seconds.
# TYPE vllm:time_to_first_token_seconds histogram
vllm:time_to_first_token_seconds_bucket{engine="0",le="0.001",model_name="adubrou/Bird-S-4B-FP8"} 0.0
vllm:time_to_first_token_seconds_bucket{engine="0",le="+Inf",model_name="adubrou/Bird-S-4B-FP8"} 12.0
vllm:time_to_first_token_seconds_count{engine="0",model_name="adubrou/Bird-S-4B-FP8"} 12.0
vllm:time_to_first_token_seconds_sum{engine="0",model_name="adubrou/Bird-S-4B-FP8"} 1.9342
"""

# llama.cpp GET /metrics (llama-server --metrics)
LLAMA_METRICS = """\
# HELP llamacpp:prompt_tokens_total Number of prompt tokens processed.
# TYPE llamacpp:prompt_tokens_total counter
llamacpp:prompt_tokens_total 1830
# HELP llamacpp:prompt_seconds_total Prompt process time in seconds.
# TYPE llamacpp:prompt_seconds_total counter
llamacpp:prompt_seconds_total 4.512
# HELP llamacpp:tokens_predicted_total Number of generation tokens processed.
# TYPE llamacpp:tokens_predicted_total counter
llamacpp:tokens_predicted_total 912
# HELP llamacpp:tokens_predicted_seconds_total Predict process time in seconds.
# TYPE llamacpp:tokens_predicted_seconds_total counter
llamacpp:tokens_predicted_seconds_total 31.75
# HELP llamacpp:n_decode_total Total number of llama_decode() calls
# TYPE llamacpp:n_decode_total counter
llamacpp:n_decode_total 941
# HELP llamacpp:n_busy_slots_per_decode Average number of busy slots per llama_decode() call
# TYPE llamacpp:n_busy_slots_per_decode counter
llamacpp:n_busy_slots_per_decode 1
# HELP llamacpp:prompt_tokens_seconds Average prompt throughput in tokens/s.
# TYPE llamacpp:prompt_tokens_seconds gauge
llamacpp:prompt_tokens_seconds 405.585
# HELP llamacpp:predicted_tokens_seconds Average generation throughput in tokens/s.
# TYPE llamacpp:predicted_tokens_seconds gauge
llamacpp:predicted_tokens_seconds 28.7244
# HELP llamacpp:requests_processing Number of requests processing.
# TYPE llamacpp:requests_processing gauge
llamacpp:requests_processing 1
# HELP llamacpp:requests_deferred Number of requests deferred.
# TYPE llamacpp:requests_deferred gauge
llamacpp:requests_deferred 2
"""

LLAMA_SLOTS = json.dumps(
    [
        {"id": 0, "id_task": 135, "n_ctx": 8192, "speculative": False, "is_processing": True, "params": {}},
        {"id": 1, "id_task": -1, "n_ctx": 8192, "speculative": False, "is_processing": False, "params": {}},
    ]
)

PROC_STAT_A = "cpu  10000 200 3000 80000 500 0 100 0 0 0\ncpu0 5000 100 1500 40000 250 0 50 0 0 0\n"
PROC_STAT_B = "cpu  10600 200 3200 80150 550 0 100 0 0 0\ncpu0 5300 100 1600 40075 275 0 50 0 0 0\n"
MEMINFO = "MemTotal:       16303428 kB\nMemFree:         1024000 kB\nMemAvailable:    8151714 kB\nBuffers: 1 kB\n"
VM_STAT = """\
Mach Virtual Memory Statistics: (page size of 16384 bytes)
Pages free:                                3962.
Pages active:                            262144.
Pages inactive:                          250000.
Pages speculative:                         1200.
Pages throttled:                              0.
Pages wired down:                        131072.
Pages purgeable:                           3000.
"Translation faults":                 123456789.
Pages occupied by compressor:             65536.
"""


# ---- collecte


def test_nvidia_smi_is_read_field_by_field_and_a_missing_value_stays_missing():
    g = bm.parse_nvidia_smi(SMI_DESKTOP)
    assert (g.name, g.util, g.mem_used, g.mem_total, g.temp, g.power) == (
        "NVIDIA GeForce RTX 5070 Laptop GPU", 37.0, 6144.0, 8151.0, 54.0, 41.26,
    )  # fmt: skip
    wsl = bm.parse_nvidia_smi(SMI_WSL_LAPTOP)
    assert wsl.power is None and wsl.util == 12.0 and wsl.temp == 47.0  # « [N/A] » : never a made-up figure
    assert bm.parse_nvidia_smi(SMI_TWO_CARDS).util == 91.0  # the first card
    assert bm.parse_nvidia_smi(SMI_ERROR) is None and bm.parse_nvidia_smi("") is None
    assert bm.parse_nvidia_smi("name, utilization.gpu [%], memory.used [MiB], memory.total [MiB], t, p\n") is None
    # the query the monitor sends is the one these fixtures answer
    assert bm.GPU_QUERY == "name,utilization.gpu,memory.used,memory.total,temperature.gpu,power.draw"


def test_vllm_metrics_give_requests_tokens_and_answers():
    samples = bm.parse_prometheus(VLLM_METRICS)
    assert samples["vllm:generation_tokens_total"] == 5234.0
    assert samples["vllm:request_success_total"] == 12.0  # the finished_reason series added up
    assert "vllm:time_to_first_token_seconds_bucket" in samples  # « +Inf » is a label there, the value a number
    s = bm.model_stats(samples)
    assert (s.engine, s.running, s.waiting, s.tokens, s.responses) == ("vLLM", 1.0, 0.0, 5234.0, 12.0)
    # the names without the _total suffix (another prometheus client) are read too
    bare = bm.model_stats(bm.parse_prometheus('vllm:generation_tokens{model_name="m"} 7\nvllm:request_success 2\n'))
    assert (bare.tokens, bare.responses, bare.running) == (7.0, 2.0, None)


def test_llama_cpp_metrics_and_slots():
    s = bm.model_stats(bm.parse_prometheus(LLAMA_METRICS))
    assert (s.engine, s.running, s.waiting, s.tokens) == ("llama.cpp", 1.0, 2.0, 912.0)
    assert s.responses is None and s.mean_speed == pytest.approx(28.7244)  # no answer counter: none is shown
    slots = bm.parse_slots(LLAMA_SLOTS)
    assert (slots.engine, slots.running, slots.tokens) == ("llama.cpp", 1.0, None)
    assert bm.parse_slots("not json").engine == "" and bm.parse_slots('{"error": "x"}').engine == ""


def test_prometheus_parser_ignores_what_is_not_a_sample():
    text = '# HELP x y\n\nbroken line here now\nok_total 3\nwith_ts{a="b c"} 4 1700000000000\nnan_value NaN\ninf +Inf\n'
    assert bm.parse_prometheus(text) == {"ok_total": 3.0, "with_ts": 4.0}
    assert bm.model_stats({}).engine == "" and bm.model_stats({"process_cpu_seconds_total": 3.0}).engine == ""


def test_speed_is_the_difference_of_two_counter_readings():
    assert bm.rate(5234.0, 5318.0, 2.0) == 42.0
    assert bm.rate(5234.0, 5234.0, 1.0) == 0.0
    assert bm.rate(None, 10.0, 1.0) is None and bm.rate(10.0, None, 1.0) is None  # the first reading: unknown
    assert bm.rate(5234.0, 12.0, 1.0) is None  # the server restarted: the counter fell
    assert bm.rate(1.0, 2.0, 0.0) is None


def test_processor_and_memory_without_a_card():
    a, b = bm.parse_proc_stat(PROC_STAT_A), bm.parse_proc_stat(PROC_STAT_B)
    assert a == (80500.0, 93800.0)
    assert bm.cpu_percent(a, b) == pytest.approx(80.0)  # 1000 jiffies, 200 idle
    assert bm.cpu_percent(None, b) is None and bm.cpu_percent(b, b) is None
    used, total = bm.parse_meminfo(MEMINFO)
    assert total == pytest.approx(15921.3, abs=0.1) and used == pytest.approx(total / 2, abs=0.1)
    assert bm.parse_meminfo("MemTotal: 5 kB\n") is None
    used, total = bm.parse_vm_stat(VM_STAT, 16 * 1024**3)  # macOS: active + wired + compressed pages
    assert total == 16384.0 and used == pytest.approx((262144 + 131072 + 65536) * 16384 / 1048576)
    assert bm.parse_vm_stat("nothing", 16 * 1024**3) is None


# ---- dessin


def test_sparkline_scales_keeps_the_newest_on_the_right_and_leaves_unknown_blank():
    assert bm.sparkline([0, 12.5, 25, 37.5, 50, 62.5, 75, 87.5, 100], 9, top=100) == "▁▂▃▄▅▆▇██"[:9]
    assert bm.sparkline([0, 50, 100], 6, top=100) == "   ▁▅█"  # right-aligned: the history fills from the right
    assert bm.sparkline(list(range(100)), 4, top=99) == bm.sparkline([96, 97, 98, 99], 4, top=99) == "████"
    assert bm.sparkline([None, 10, None, 20], 4) == " ▅ █"  # without a top: the largest sample
    assert bm.sparkline([0, 0, 0], 3) == "▁▁▁" and bm.sparkline([], 5) == "     "
    assert bm.sparkline([0, 50, 100], 3, top=100, ascii_only=True) == "_=#"
    assert bm.bar(0.5, 10) == "█████░░░░░" and bm.bar(None, 4) == "░░░░" and bm.bar(2.0, 4, ascii_only=True) == "####"


def _snapshot(**kw) -> bm.Snapshot:
    base = dict(
        state="ready", model="adubrou/Bird-S-4B-FP8", engine="vLLM", link="https://www.askbird.io/#bird-local=8765",
        url="http://127.0.0.1:8765/", gpu=bm.parse_nvidia_smi(SMI_DESKTOP), running=1.0, waiting=0.0, speed=42.3,
        responses=12.0, tokens=5234.0, energy_wh=0.42,
        use_history=[min(100, 3 * i) for i in range(60)], speed_history=[None] * 5 + [float(i % 50) for i in range(55)],
    )  # fmt: skip
    base.update(kw)
    return bm.Snapshot(**base)


@pytest.mark.parametrize("width", [60, 80, 120])
def test_the_screen_fits_the_terminal_width(width):
    lines = bm.render(_snapshot(), width)
    assert all(len(line) <= width - 1 for line in lines), [len(line) for line in lines]
    text = "\n".join(lines)
    assert "\033" not in text  # a capture: no colour, no link code
    assert "Bird · conçu en France" in lines[0] and lines[0].rstrip().endswith("● Bird prêt")
    assert "adubrou/Bird-S-4B-FP8 · vLLM" in text and "https://www.askbird.io/#bird-local=8765" in text
    assert "NVIDIA GeForce RTX 5070 Laptop GPU" in text and "37 %" in text and "6,0 / 8,0 Go" in text
    assert "54 °C · puissance 41 W" in text
    assert "1 requête en cours" in text and "42 jetons/s" in text
    assert "12 réponses · 5 234 jetons générés" in text and "0,42 Wh" in text
    for key in (
        "[O] Ouvrir Bird",
        "[J] Journaux",
        "[R] Redémarrer le modèle",
        "[Q] Quitter et arrêter Bird",
        "[D] Détacher",
    ):
        assert key in text
    # the history: 60 s when there is room, what fits otherwise, and its label says how much
    spark = min(60, width - 1 - 19)
    assert f"{spark} s" in text
    rows = [line for line in lines if re.search(r"[▁▂▃▄▅▆▇█]{8,}", line) and "░" not in line]
    assert len(rows) == 2 and all(len(r) == 19 + spark for r in rows)
    # the two bars are as wide as each other and the labels line up
    bars = [re.search(r"[█░]{10,}", line) for line in lines if "░" in line]
    assert len(bars) == 2 and len({(b.start(), len(b.group())) for b in bars}) == 1


def test_a_narrow_terminal_gets_the_compact_screen():
    lines = bm.render(_snapshot(), 40)
    text = "\n".join(lines)
    assert all(len(line) <= 39 for line in lines) and "│" not in text and "█░" not in text
    assert "Bird · ● Bird prêt" in lines[0] and "37 % · 6,0/8,0 Go · 54 °C · 41 W" in text
    assert "1 requête en cours · 42 jetons/s" in text and "[Q] Quitter" in text and "[D] Détacher" in text
    assert len(lines) <= 14


def test_ascii_and_colour_are_separate_choices():
    plain = "\n".join(bm.render(_snapshot(), 80, utf8=False))
    assert plain.isascii() is False  # the French labels keep their accents…
    assert not re.search(r"[▁-█░│╭╰●·…]", plain) and "+- Bird - conçu en France" in plain and "* Bird prêt" in plain
    assert re.search(r"#+-+  +37 %", plain) and re.search(r"[_.:\-=+*#]{20,}", plain)
    coloured = "\n".join(bm.render(_snapshot(), 80, color=True, links=True))
    assert "\033[1;34m" in coloured and "\033[1;32m● Bird prêt\033[0m" in coloured
    link = "https://www.askbird.io/#bird-local=8765"
    assert f"\033]8;;{link}\033\\{link}\033]8;;\033\\" in coloured  # OSC 8: the chat's link is clickable
    # the same text under the colours
    assert [s.rstrip() for s in re.sub(r"\033\][^\033]*\033\\|\033\[[0-9;]*m", "", coloured).splitlines()] == bm.render(
        _snapshot(), 80
    )


def test_nothing_is_invented_when_a_value_is_missing():
    # a laptop card under WSL: no power, so no power and no energy on the screen
    text = "\n".join(bm.render(_snapshot(gpu=bm.parse_nvidia_smi(SMI_WSL_LAPTOP), energy_wh=None), 80))
    assert " W" not in text and "Wh" not in text and "47 °C" in text
    # no NVIDIA card (Mac, processor): the machine's processor and memory, no temperature
    mac = "\n".join(bm.render(_snapshot(gpu=None, cpu=23.0, ram=(8192.0, 16384.0), energy_wh=None, engine="llama.cpp",
                                        responses=None), 80))  # fmt: skip
    assert "Processeur" in mac and "23 %" in mac and "8,0 / 16,0 Go" in mac and "°C" not in mac and "Carte" not in mac
    assert "réponse" not in mac and "5 234 jetons générés" in mac  # llama.cpp counts tokens, not answers
    # a model server without metrics (LM Studio, Ollama): said, and Bird's own measure when it has one
    none = "\n".join(bm.render(_snapshot(running=None, waiting=None, speed=None, responses=None, tokens=None), 80))
    assert "ne publie pas de métriques" in none and "jetons/s" not in none
    bench = "\n".join(bm.render(_snapshot(running=None, speed=None, responses=None, tokens=None, bench_speed=38.0), 80))
    assert "≈ 38 jetons/s" in bench and "mesuré par Bird" in bench
    stopped = "\n".join(bm.render(_snapshot(state="stopped", running=None, speed=None), 80))
    assert "○ Bird arrêté" in stopped and "[R] le démarre" in stopped and "requête" not in stopped
    assert "◐" not in stopped and "Bird en chargement" in "\n".join(bm.render(_snapshot(state="loading"), 80))


def test_english_parity():
    text = "\n".join(bm.render(_snapshot(), 80, lang="en"))
    assert "● Bird ready" in text and "1 request running" in text and "42 tokens/s" in text
    assert "12 answers · 5,234 tokens generated" in text and "6.0 / 8.0 GB" in text
    assert "[Q] Quit and stop Bird" in text and "[D] Detach" in text and "designed in France" in text
    assert set(bm.TEXTS["fr"]) == set(bm.TEXTS["en"])


# ---- le moniteur, pour de vrai : faux serveurs, faux nvidia-smi, pseudo-terminal


class _Fake(BaseHTTPRequestHandler):
    started = time.monotonic()

    def log_message(self, *a):  # noqa: D401
        pass

    def do_GET(self):  # noqa: N802
        elapsed = time.monotonic() - type(self).started
        if self.path == "/metrics":
            tokens = 5234 + int(elapsed * 42)  # 42 tokens a second
            body = VLLM_METRICS.replace("} 5234.0", f"}} {tokens}.0")
            ctype = "text/plain; version=0.0.4"
        elif self.path == "/v1/models":
            body, ctype = json.dumps({"data": [{"id": "adubrou/Bird-S-4B-FP8"}]}), "application/json"
        elif self.path == "/api/health":
            body, ctype = (
                json.dumps({"model_state": "ready", "local_model": {"tokens_per_s": 40.0}}),
                "application/json",
            )
        else:
            self.send_error(404)
            return
        data = body.encode()
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


@pytest.fixture
def fake_bird(tmp_path):
    """A fake model server (/metrics, /v1/models) and a fake Bird (/api/health) on one port, a fake nvidia-smi and a
    fake « bird » command that notes what it is asked."""
    _Fake.started = time.monotonic()
    server = ThreadingHTTPServer(("127.0.0.1", 0), _Fake)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    port = server.server_address[1]
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    smi = bin_dir / "nvidia-smi"
    smi.write_text(
        f"#!/bin/sh\ncase \"$*\" in *{bm.GPU_QUERY}*) ;; *) exit 2 ;; esac\nprintf '%s' '{SMI_DESKTOP.strip()}'\necho\n"
    )
    smi.chmod(0o755)
    cli = tmp_path / "bird"
    cli.write_text(
        f'#!/bin/sh\necho "$1 ${{BIRD_NO_MONITOR:-}}" >>"{tmp_path}/calls"\n[ "$1" = stop ] && echo "Modèle arrêté · carte libérée (5,6 Go)"\nexit 0\n'
    )
    env = {"PATH": f"{bin_dir}:/usr/bin:/bin", "HOME": str(tmp_path), "LANG": "C.UTF-8", "TERM": "xterm-256color"}
    args = ["--home", str(tmp_path), "--port", str(port), "--base-url", f"http://127.0.0.1:{port}/v1",
            "--model", "adubrou/Bird-S-4B-FP8", "--link", "https://www.askbird.io/#bird-local=8765",
            "--cli", str(cli), "--interval", "0.25"]  # fmt: skip
    yield {"args": args, "env": env, "calls": tmp_path / "calls", "port": port}
    server.shutdown()
    server.server_close()


class _Term:
    """The monitor in a pseudo-terminal of ``cols`` columns: what it wrote, the last frame as text."""

    def __init__(self, args, env, cols=80, rows=30):
        self.master, self.slave = pty.openpty()
        fcntl.ioctl(self.slave, termios.TIOCSWINSZ, struct.pack("HHHH", rows, cols, 0, 0))
        self.before = termios.tcgetattr(self.slave)
        self.proc = subprocess.Popen(
            [sys.executable, str(SCRIPT), *args], stdin=self.slave, stdout=self.slave, stderr=self.slave, env=env,
            start_new_session=True, preexec_fn=lambda: fcntl.ioctl(0, termios.TIOCSCTTY, 0),
        )  # fmt: skip
        self.raw = b""

    def read(self, until=None, timeout=15.0) -> str:
        end = time.monotonic() + timeout
        drained = False
        while time.monotonic() < end:
            if until is not None and until(self.raw.decode("utf-8", "replace")):
                break
            if until is None and not drained and self.proc.poll() is not None:
                drained, end = True, min(end, time.monotonic() + 0.3)  # what is left to read, then stop
            r, _, _ = select.select([self.master], [], [], 0.1)
            if r:
                try:
                    self.raw += os.read(self.master, 65536)
                except OSError:
                    break
        return self.raw.decode("utf-8", "replace")

    def key(self, k: str) -> None:
        os.write(self.master, k.encode())

    def frame(self) -> str:
        """The last complete frame: from the last « cursor home » to its « erase below », codes removed."""
        text = self.raw.decode("utf-8", "replace")
        frames = re.findall(r"\033\[H((?:(?!\033\[H).)*?)\033\[J", text, re.S)
        last = frames[-1].replace("\033[K\r\n", "\n")
        return re.sub(r"\033\][^\033]*\033\\|\033\[[0-9;?]*[A-Za-z]", "", last)

    def wait(self, timeout=15.0) -> int:
        try:
            return self.proc.wait(timeout)
        finally:
            self.read(timeout=0.5)

    def close(self) -> None:
        if self.proc.poll() is None:
            self.proc.kill()
            self.proc.wait()
        os.close(self.master)
        os.close(self.slave)


def _full(text: str) -> bool:
    return "jetons/s" in text and "12 réponses" in text and "NVIDIA GeForce RTX 5070 Laptop GPU" in text


def test_monitor_draws_in_place_and_q_stops_bird_and_restores_the_terminal(fake_bird):
    term = _Term(fake_bird["args"], fake_bird["env"])
    try:
        out = term.read(lambda t: _full(t) and re.search(r"Vitesse +\d+ jetons/s", t) and t.count("\033[H") >= 4)
        assert out.startswith("\033[?1049h\033[?25l")  # the alternate screen, the cursor hidden
        assert "\n" not in out.split("\033[H", 2)[1].replace("\r\n", "")  # lines end on « erase, next line »
        frame = term.frame()
        assert "● Bird prêt" in frame and "adubrou/Bird-S-4B-FP8 · vLLM" in frame
        assert "37 %" in frame and "6,0 / 8,0 Go" in frame and "54 °C · puissance 41 W" in frame
        speed = int(re.search(r"Vitesse +(\d+) jetons/s", frame).group(1))
        assert 30 <= speed <= 55, frame  # the fake server makes 42 tokens a second
        assert "1 requête en cours" in frame and "Wh" in frame
        assert all(len(line) <= 79 for line in frame.splitlines())
        assert "\033]8;;https://www.askbird.io/#bird-local=8765\033\\" in out and "\033[1;34m" in out
        assert termios.tcgetattr(term.slave)[3] & termios.ICANON == 0  # key by key while it runs
        term.key("o")
        term.read(lambda t: "Bird s'ouvre dans votre navigateur." in t)
        assert fake_bird["calls"].read_text().split()[0] == "open"
        term.key("q")
        assert term.wait() == 0
        out = term.read(timeout=0.5)
        assert "\033[?25h\033[?1049l" in out  # the cursor back, the normal screen back
        tail = out.rsplit("\033[?1049l", 1)[1]
        assert "Modèle arrêté · carte libérée (5,6 Go)" in tail and "\033[" not in tail
        assert [c.split()[0] for c in fake_bird["calls"].read_text().splitlines()] == ["open", "stop"]
        assert termios.tcgetattr(term.slave) == term.before  # the terminal exactly as it was
    finally:
        term.close()


@pytest.mark.parametrize("how", ["d", "ctrl-c", "sigterm"])
def test_detaching_leaves_bird_running_and_the_terminal_clean(fake_bird, how):
    term = _Term(fake_bird["args"], fake_bird["env"])
    try:
        term.read(_full)
        if how == "d":
            term.key("d")
        elif how == "ctrl-c":
            term.key("\x03")  # the terminal turns it into SIGINT, as a real one does
        else:
            term.proc.send_signal(signal.SIGTERM)
        code = term.wait()
        out = term.read(timeout=0.5)
        assert code == (143 if how == "sigterm" else 0)
        assert out.rstrip().count("\033[?1049l") == 1 and "\033[?25h" in out and "Traceback" not in out
        tail = out.rsplit("\033[?1049l", 1)[1]
        if how != "sigterm":
            assert "Bird continue de tourner" in tail and "bird stop" in tail
        assert not fake_bird["calls"].exists()  # nothing was stopped
        assert termios.tcgetattr(term.slave) == term.before
    finally:
        term.close()


def test_r_restarts_without_opening_a_second_monitor_and_comes_back(fake_bird):
    term = _Term(fake_bird["args"], fake_bird["env"])
    try:
        term.read(_full)
        term.key("r")
        term.read(lambda t: t.count("\033[?1049h") == 2 and _full(t.rsplit("\033[?1049h", 1)[1]), timeout=20)
        assert fake_bird["calls"].read_text().splitlines() == ["stop ", "start 1"]  # start with BIRD_NO_MONITOR=1
        term.key("d")
        assert term.wait() == 0 and termios.tcgetattr(term.slave) == term.before
    finally:
        term.close()


def test_no_colour_ascii_and_a_dumb_terminal(fake_bird):
    env = {**fake_bird["env"], "NO_COLOR": "1", "LANG": "C"}
    term = _Term([*fake_bird["args"], "--ascii"], env)  # « bird » passes --ascii when the locale is not UTF-8
    try:
        out = term.read(_full)
        term.key("d")
        assert term.wait() == 0
        assert "\033[1;" not in out and "\033[34m" not in out and "\033]8;;" not in out  # no colour, no link code
        assert "+- Bird - conçu en France" in out and not re.search(r"[▁-█░│╭●]", out)
    finally:
        term.close()
    dumb = _Term(fake_bird["args"], {**fake_bird["env"], "TERM": "dumb"})
    try:
        out = dumb.read(lambda t: "Bird prêt" in t)
        dumb.key("d")
        assert dumb.wait() == 0
        out = dumb.read(timeout=0.5)
        assert "\033" not in out and out.count("Bird prêt") == 1  # no cursor code, and no scrolling repeat
        assert termios.tcgetattr(dumb.slave) == dumb.before
    finally:
        dumb.close()


def test_without_a_terminal_the_monitor_never_starts(fake_bird):
    run = subprocess.run([sys.executable, str(SCRIPT), *fake_bird["args"]], capture_output=True, text=True,
                         stdin=subprocess.DEVNULL, env=fake_bird["env"], timeout=20, start_new_session=True)  # fmt: skip
    assert run.returncode == 2 and run.stdout == "" and "status --json" in run.stderr and "\033" not in run.stderr
    # « --once »: one frame as text, for a capture or a bug report
    once = subprocess.run([sys.executable, str(SCRIPT), *fake_bird["args"], "--once", "--width", "80"],
                          capture_output=True, text=True, stdin=subprocess.DEVNULL, env=fake_bird["env"], timeout=20)  # fmt: skip
    assert once.returncode == 0 and "\033" not in once.stdout and "● Bird prêt" in once.stdout
    assert re.search(r"Vitesse +\d+ jetons/s", once.stdout) and "12 réponses" in once.stdout


def test_a_stopped_bird_is_shown_stopped(fake_bird, tmp_path):
    args = [a if not a.startswith("http://127.0.0.1") else "http://127.0.0.1:9/v1" for a in fake_bird["args"]]
    args[args.index("--port") + 1] = "9"
    run = subprocess.run([sys.executable, str(SCRIPT), *args, "--once", "--samples", "1", "--width", "80"],
                         capture_output=True, text=True, stdin=subprocess.DEVNULL, env=fake_bird["env"], timeout=20)  # fmt: skip
    assert run.returncode == 0 and "○ Bird arrêté" in run.stdout and "jetons/s" not in run.stdout
    (tmp_path / "vllm.pid").write_text(str(os.getpid()))  # the model server's process is there: loading
    run = subprocess.run([sys.executable, str(SCRIPT), *args, "--once", "--samples", "1", "--width", "80"],
                         capture_output=True, text=True, stdin=subprocess.DEVNULL, env=fake_bird["env"], timeout=20)  # fmt: skip
    assert "● Bird en chargement" in run.stdout and "le modèle se charge" in run.stdout
