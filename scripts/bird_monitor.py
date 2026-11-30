#!/usr/bin/env python3
"""bird monitor : le tableau de bord de Bird local, dans le terminal (docs/LOCAL.md).

Il reste ouvert tant qu'on le souhaite et montre, une fois par seconde, redessiné sur place :
  - l'état (Bird prêt, en chargement, arrêté), le modèle, le moteur (vLLM ou llama.cpp), les adresses ;
  - la carte graphique (nvidia-smi) : utilisation, mémoire, température, puissance ; sans carte NVIDIA, la charge du
    processeur et la mémoire de la machine. Une valeur que le système ne donne pas n'est jamais inventée ;
  - l'activité : requêtes en cours et jetons par seconde, lus dans les métriques du serveur du modèle
    (vLLM /metrics, llama.cpp /metrics ou /slots), ou à défaut le débit que Bird a mesuré (/api/health) ;
  - 60 secondes d'historique en caractères, et les touches : [O] ouvrir, [J] journaux, [R] redémarrer le modèle,
    [Q] quitter et arrêter Bird, [D] détacher (Ctrl+C détache aussi : Bird continue, le terminal est restauré).

Bibliothèque standard seulement (Linux, WSL, macOS). Lancé par « bird monitor » ; à la main :
  python scripts/bird_monitor.py --port 8765 --base-url http://127.0.0.1:8000/v1 [--once] [--width 80] [--lang en]

English: the terminal dashboard of Bird local. State, model, engine, links, graphics card (or CPU and memory), running
requests, tokens per second, a 60 s history, and keys: O open, J logs, R restart, Q quit and stop, D detach.
"""

from __future__ import annotations

import argparse
import collections
import json
import os
import re
import select
import shutil
import signal
import subprocess
import sys
import threading
import time
import urllib.request
from dataclasses import dataclass, field

HISTORY = 60  # seconds of history (one sample a second)
COMPACT_BELOW = 60  # columns: under this, the short layout
GPU_QUERY = "name,utilization.gpu,memory.used,memory.total,temperature.gpu,power.draw"
EXIT_NO_TERMINAL = 2

# ---------------------------------------------------------------------------------------------------------------
# collecte : fonctions pures (testées avec de vraies sorties : tests/test_bird_monitor.py)


def _num(text: str) -> float | None:
    """A finite number, or None (« [N/A] », « N/A », « NaN », « +Inf », empty)."""
    try:
        v = float(text.strip())
    except (ValueError, AttributeError):
        return None
    return v if v == v and v not in (float("inf"), float("-inf")) else None


@dataclass
class Gpu:
    name: str = ""
    util: float | None = None  # %
    mem_used: float | None = None  # MiB
    mem_total: float | None = None  # MiB
    temp: float | None = None  # °C
    power: float | None = None  # W


def parse_nvidia_smi(text: str) -> Gpu | None:
    """``nvidia-smi --query-gpu=<GPU_QUERY> --format=csv,noheader,nounits`` -> the first card. A field the driver
    does not report (« [N/A] », usual for the power of a laptop card under WSL) stays None."""
    for line in text.splitlines():
        parts = [p.strip() for p in line.split(",")]
        if len(parts) < 6:
            continue
        values = [_num(p) for p in parts[-5:]]
        name = ", ".join(parts[:-5])
        if not name or all(v is None for v in values):
            continue  # a header line, an error message
        return Gpu(name, *values)
    return None


_PROM_LINE = re.compile(r"^([A-Za-z_:][A-Za-z0-9_:]*)(?:\{.*\})?\s+(\S+)(?:\s+-?\d+)?$")


def parse_prometheus(text: str) -> dict[str, float]:
    """The Prometheus text format -> {metric name: value}, the series of one name (its labels) added up."""
    out: dict[str, float] = {}
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        m = _PROM_LINE.match(line)
        if not m:
            continue
        v = _num(m.group(2))
        if v is None:
            continue
        out[m.group(1)] = out.get(m.group(1), 0.0) + v
    return out


@dataclass
class ModelStats:
    engine: str = ""  # « vLLM », « llama.cpp », or '' when the server has no metrics we know
    running: float | None = None  # requests being generated
    waiting: float | None = None  # requests queued
    tokens: float | None = None  # generated tokens since the server started (a counter)
    responses: float | None = None  # finished requests since the server started (vLLM only)
    mean_speed: float | None = None  # llama.cpp: its own average tokens per second


def model_stats(samples: dict[str, float]) -> ModelStats:
    """What the model server's /metrics says, whichever engine wrote it."""

    def first(*names: str) -> float | None:
        return next((samples[n] for n in names if n in samples), None)

    if any(k.startswith("vllm:") for k in samples):
        return ModelStats(
            "vLLM",
            running=first("vllm:num_requests_running"),
            waiting=first("vllm:num_requests_waiting"),
            tokens=first("vllm:generation_tokens_total", "vllm:generation_tokens"),
            responses=first("vllm:request_success_total", "vllm:request_success"),
        )
    if any(k.startswith("llamacpp:") for k in samples):
        return ModelStats(
            "llama.cpp",
            running=first("llamacpp:requests_processing"),
            waiting=first("llamacpp:requests_deferred"),
            tokens=first("llamacpp:tokens_predicted_total"),
            mean_speed=first("llamacpp:predicted_tokens_seconds"),
        )
    return ModelStats()


def parse_slots(text: str) -> ModelStats:
    """llama.cpp ``GET /slots`` (when /metrics is off): how many slots are generating. Nothing else is claimed."""
    try:
        slots = json.loads(text)
    except ValueError:
        return ModelStats()
    if not isinstance(slots, list) or not all(isinstance(s, dict) for s in slots):
        return ModelStats()
    return ModelStats("llama.cpp", running=float(sum(1 for s in slots if s.get("is_processing"))))


def rate(previous: float | None, current: float | None, seconds: float) -> float | None:
    """Tokens per second between two readings of a counter; None when unknown or when the counter restarted."""
    if previous is None or current is None or seconds <= 0 or current < previous:
        return None
    return (current - previous) / seconds


def parse_proc_stat(text: str) -> tuple[float, float] | None:
    """Linux /proc/stat -> (idle, total) jiffies of all processors."""
    for line in text.splitlines():
        if line.startswith("cpu "):
            v = [_num(x) or 0.0 for x in line.split()[1:]]
            if len(v) >= 4:
                return v[3] + (v[4] if len(v) > 4 else 0.0), sum(v[:8])
    return None


def cpu_percent(previous: tuple[float, float] | None, current: tuple[float, float] | None) -> float | None:
    if not previous or not current or current[1] <= previous[1]:
        return None
    busy = 1.0 - (current[0] - previous[0]) / (current[1] - previous[1])
    return max(0.0, min(100.0, busy * 100.0))


def parse_meminfo(text: str) -> tuple[float, float] | None:
    """Linux /proc/meminfo -> (used, total) in MiB (used = total - available, what « free » calls used + shared)."""
    kb = {m.group(1): float(m.group(2)) for m in re.finditer(r"^(\w+):\s+(\d+) kB", text, re.M)}
    if "MemTotal" not in kb or "MemAvailable" not in kb:
        return None
    return (kb["MemTotal"] - kb["MemAvailable"]) / 1024.0, kb["MemTotal"] / 1024.0


def parse_vm_stat(text: str, total_bytes: float) -> tuple[float, float] | None:
    """macOS ``vm_stat`` (+ ``sysctl -n hw.memsize``) -> (used, total) in MiB: active, wired and compressed pages."""
    size = re.search(r"page size of (\d+) bytes", text)
    pages = {m.group(1): float(m.group(2)) for m in re.finditer(r'^"?([A-Za-z -]+)"?:\s+(\d+)\.', text, re.M)}
    keys = ("Pages active", "Pages wired down", "Pages occupied by compressor")
    if not size or total_bytes <= 0 or not all(k in pages for k in keys):
        return None
    used = sum(pages[k] for k in keys) * float(size.group(1))
    return used / 1048576.0, total_bytes / 1048576.0


# ---------------------------------------------------------------------------------------------------------------
# dessin : fonctions pures

SPARK = "▁▂▃▄▅▆▇█"
SPARK_ASCII = "_.:-=+*#"


def sparkline(values, width: int, top: float | None = None, ascii_only: bool = False) -> str:
    """The last ``width`` samples as one character each, the newest on the right; an unknown sample is a blank.
    ``top`` is the value of a full bar (100 for a percentage); without it, the largest sample shown."""
    levels = SPARK_ASCII if ascii_only else SPARK
    shown = list(values)[-width:] if width > 0 else []
    known = [v for v in shown if v is not None]
    scale = max([top or 0.0, *known]) if (top or known) else 0.0
    out = []
    for v in shown:
        if v is None:
            out.append(" ")
        elif scale <= 0:
            out.append(levels[0])
        else:
            out.append(levels[max(0, min(len(levels) - 1, int(v / scale * len(levels))))])
    return "".join(out).rjust(max(width, 0))


def bar(fraction: float | None, width: int, ascii_only: bool = False) -> str:
    full, empty = ("#", "-") if ascii_only else ("█", "░")
    f = 0.0 if fraction is None else max(0.0, min(1.0, fraction))
    n = int(round(f * width))
    return full * n + empty * (width - n)


def fmt(value: float, decimals: int = 0, lang: str = "fr") -> str:
    """12 345,6 (français) ou 12,345.6 (English)."""
    s = f"{value:,.{decimals}f}"
    return s.replace(",", " ").replace(".", ",") if lang == "fr" else s


TEXTS = {
    "fr": {
        "tagline": "conçu en France",
        "ready": "Bird prêt",
        "loading": "Bird en chargement",
        "stopped": "Bird arrêté",
        "model": "Modèle",
        "open": "Ouvrir Bird",
        "here": "En local",
        "card": "Carte",
        "use": "Utilisation",
        "memory": "Mémoire",
        "temp": "Température",
        "power": "puissance",
        "cpu": "Processeur",
        "machine": "Machine",
        "no_gpu": "pas de carte NVIDIA lue ici : processeur et mémoire de la machine",
        "activity": "Activité",
        "speed": "Vitesse",
        "total": "Total",
        "energy": "Énergie",
        "energy_note": "carte, depuis l'ouverture du moniteur",
        "running": ("{n} requête en cours", "{n} requêtes en cours"),
        "waiting": "{n} en attente",
        "tps": "jetons/s",
        "bench": "débit mesuré par Bird au démarrage",
        "no_metrics": "le serveur du modèle ne publie pas de métriques",
        "responses": ("{n} réponse", "{n} réponses"),
        "tokens": "{n} jetons générés",
        "tokens_short": "{n} jetons",
        "is_stopped": "Bird est arrêté : [R] le démarre, [D] ferme le moniteur.",
        "is_loading": "le modèle se charge, les mesures arrivent…",
        "gb": "Go",
        "keys": [("O", "Ouvrir Bird"), ("J", "Journaux"), ("R", "Redémarrer le modèle"),
                 ("Q", "Quitter et arrêter Bird"), ("D", "Détacher (Bird continue)")],
        "keys_short": [("O", "Ouvrir"), ("J", "Journaux"), ("R", "Redémarrer"), ("Q", "Quitter"), ("D", "Détacher")],
        "opened": "Bird s'ouvre dans votre navigateur.",
        "open_failed": "Ouvrez ce lien : {link}",
        "restarting": "Redémarrage du modèle…",
        "stopping": "Arrêt de Bird et du modèle…",
        "back": "Retour au moniteur…",
        "logs_hint": "Journaux : Ctrl+C pour revenir au moniteur.",
        "detached": "Moniteur fermé. Bird continue de tourner. Y revenir : {me} monitor · arrêter : {me} stop",
        "detached_windows": "Sous Windows, WSL peut s'arrêter quand plus aucune de ses fenêtres n'est ouverte : les"
        " raccourcis de Bird gardent une session ouverte (docs/LOCAL.md, « La fenêtre et la vitesse »).",
        "no_terminal": "bird monitor demande un terminal interactif. Pour un script : {me} status --json",
    },
    "en": {
        "tagline": "designed in France",
        "ready": "Bird ready",
        "loading": "Bird loading",
        "stopped": "Bird stopped",
        "model": "Model",
        "open": "Open Bird",
        "here": "Local",
        "card": "Card",
        "use": "Utilisation",
        "memory": "Memory",
        "temp": "Temperature",
        "power": "power",
        "cpu": "Processor",
        "machine": "Machine",
        "no_gpu": "no NVIDIA card read here: processor and memory of the machine",
        "activity": "Activity",
        "speed": "Speed",
        "total": "Total",
        "energy": "Energy",
        "energy_note": "card, since the monitor opened",
        "running": ("{n} request running", "{n} requests running"),
        "waiting": "{n} waiting",
        "tps": "tokens/s",
        "bench": "speed measured by Bird at start",
        "no_metrics": "the model server publishes no metrics",
        "responses": ("{n} answer", "{n} answers"),
        "tokens": "{n} tokens generated",
        "tokens_short": "{n} tokens",
        "is_stopped": "Bird is stopped: [R] starts it, [D] closes the monitor.",
        "is_loading": "the model is loading, the figures are coming…",
        "gb": "GB",
        "keys": [("O", "Open Bird"), ("J", "Logs"), ("R", "Restart the model"),
                 ("Q", "Quit and stop Bird"), ("D", "Detach (Bird keeps running)")],
        "keys_short": [("O", "Open"), ("J", "Logs"), ("R", "Restart"), ("Q", "Quit"), ("D", "Detach")],
        "opened": "Bird opens in your browser.",
        "open_failed": "Open this link: {link}",
        "restarting": "Restarting the model…",
        "stopping": "Stopping Bird and the model…",
        "back": "Back to the monitor…",
        "logs_hint": "Logs: Ctrl+C to come back to the monitor.",
        "detached": "Monitor closed. Bird keeps running. Come back: {me} monitor · stop: {me} stop",
        "detached_windows": "On Windows, WSL may stop once none of its windows is open: Bird's shortcuts keep a"
        " session open (docs/LOCAL.md, “The window and the speed”).",
        "no_terminal": "bird monitor needs an interactive terminal. For a script: {me} status --json",
    },
}  # fmt: skip

# SGR codes: Bird's blue for the frame and the bars, green / yellow for the state
STYLES = {"brand": "1;34", "blue": "34", "ok": "1;32", "warn": "1;33", "off": "2", "dim": "2", "bold": "1"}


@dataclass
class Snapshot:
    state: str = "stopped"  # ready | loading | stopped
    model: str = ""
    engine: str = ""
    link: str = ""
    url: str = ""
    gpu: Gpu | None = None
    cpu: float | None = None  # % (no NVIDIA card)
    ram: tuple[float, float] | None = None  # used, total MiB (no NVIDIA card)
    running: float | None = None
    waiting: float | None = None
    speed: float | None = None  # tokens per second, now
    bench_speed: float | None = None  # what Bird measured (/api/health), when the server has no metrics
    responses: float | None = None
    tokens: float | None = None
    energy_wh: float | None = None  # measured on the card since the monitor opened
    use_history: list = field(default_factory=list)  # card (or processor) utilisation, %
    speed_history: list = field(default_factory=list)
    message: str = ""


def _seg(text: str, style: str = "", link: str = "") -> tuple[str, str, str]:
    return (text, style, link)


def _width(line) -> int:
    return sum(len(t) for t, _, _ in line)


def clip(line, width: int, ellipsis: str = "…"):
    """The line cut to ``width`` visible characters (a cut ends on an ellipsis)."""
    if _width(line) <= width:
        return line
    out, room = [], max(width - len(ellipsis), 0)
    for text, style, link in line:
        if room <= 0:
            break
        out.append((text[:room], style, link if len(text) <= room else ""))
        room -= len(text)
    out.append((ellipsis[:width], "dim", ""))
    return out


def paint(line, color: bool = False, links: bool = False) -> str:
    """Segments -> text. Colours and OSC 8 hyperlinks only where asked (a terminal that knows them)."""
    out = []
    for text, style, link in line:
        s = text
        if color and style in STYLES:
            s = f"\033[{STYLES[style]}m{s}\033[0m"
        if links and link:
            s = f"\033]8;;{link}\033\\{s}\033]8;;\033\\"
        out.append(s)
    return "".join(out).rstrip() if not (color or links) else "".join(out)


def _help_rows(keys, width: int, first: int, indent: int, sep: str):
    """The key legend, wrapped by whole items."""
    rows, cur, used = [], [], first
    for key, label in keys:
        item = [_seg(f"[{key}]", "bold"), _seg(f" {label}")]
        need = _width(item) + (len(sep) if cur else 0)
        if cur and used + need > width:
            rows.append(cur)
            cur, used, need = [], indent, _width(item)
        if cur:
            cur.append(_seg(sep, "dim"))
        cur.extend(item)
        used += need
    if cur:
        rows.append(cur)
    return rows


def _plural(pair, n: float, lang: str) -> str:
    return (pair[0] if n < 2 else pair[1]).format(n=fmt(n, 0, lang))


def _activity(s: Snapshot, t: dict, lang: str) -> tuple[str, str]:
    """(what is running, the speed) as text; '' when unknown."""
    running = ""
    if s.running is not None:
        running = _plural(t["running"], s.running, lang)
        if s.waiting:
            running += " · " + t["waiting"].format(n=fmt(s.waiting, 0, lang))
    speed = ""
    if s.speed is not None:
        speed = f"{fmt(s.speed, 0 if s.speed >= 10 else 1, lang)} {t['tps']}"
    return running, speed


def layout(s: Snapshot, width: int, lang: str = "fr", utf8: bool = True):
    """The whole screen as lines of (text, style, link) segments, never wider than ``width`` - 1."""
    t = TEXTS.get(lang, TEXTS["fr"])
    room = max(width - 1, 20)  # the last column stays free: no terminal wraps the line
    dot = "·" if utf8 else "-"
    on, off = ("●", "○") if utf8 else ("*", "-")
    state_style = {"ready": "ok", "loading": "warn"}.get(s.state, "off")
    state = [_seg(f"{on if s.state != 'stopped' else off} {t[s.state]}", state_style)]
    running, speed = _activity(s, t, lang)
    gb = t["gb"]
    ell = "…" if utf8 else "."
    fix = (lambda x: x) if utf8 else (lambda x: x.replace("·", "-").replace("…", "...").replace("≈", "~"))

    if width < COMPACT_BELOW:
        lines = [[_seg(" Bird", "bold"), _seg(f" {dot} "), *state]]
        if s.model or s.engine:
            lines.append([_seg(" " + f" {dot} ".join(x for x in (s.model, s.engine) if x))])
        if s.link:
            lines.append([_seg(" "), _seg(s.link, "", s.link)])
        if s.url and s.url != s.link:
            lines.append([_seg(" "), _seg(s.url, "", s.url)])
        if s.gpu:
            g, bits = s.gpu, []
            if g.util is not None:
                bits.append(f"{fmt(g.util, 0, lang)} %")
            if g.mem_used is not None and g.mem_total:
                bits.append(f"{fmt(g.mem_used / 1024, 1, lang)}/{fmt(g.mem_total / 1024, 1, lang)} {gb}")
            if g.temp is not None:
                bits.append(f"{fmt(g.temp, 0, lang)} °C")
            if g.power is not None:
                bits.append(f"{fmt(g.power, 0, lang)} W")
            lines.append([_seg(f" {t['card']} ", "dim"), _seg(f" {dot} ".join(bits))])
        else:
            bits = []
            if s.cpu is not None:
                bits.append(f"{fmt(s.cpu, 0, lang)} %")
            if s.ram:
                bits.append(f"{fmt(s.ram[0] / 1024, 1, lang)}/{fmt(s.ram[1] / 1024, 1, lang)} {gb}")
            if bits:
                lines.append([_seg(f" {t['cpu']} ", "dim"), _seg(f" {dot} ".join(bits))])
        if s.use_history:
            lines.append([_seg(" "), _seg(sparkline(s.use_history, min(HISTORY, room - 1), 100, not utf8), "blue")])
        if s.state == "stopped":
            lines.append([_seg(" " + t["is_stopped"], "dim")])
        else:
            act = f" {dot} ".join(x for x in (running, speed) if x)
            if act:
                lines.append([_seg(" " + act)])
                if s.speed is not None:
                    lines.append(
                        [_seg(" "), _seg(sparkline(s.speed_history, min(HISTORY, room - 1), None, not utf8), "blue")]
                    )
            total = []
            if s.responses is not None:
                total.append(_plural(t["responses"], s.responses, lang))
            if s.tokens is not None:
                total.append(t["tokens_short"].format(n=fmt(s.tokens, 0, lang)))
            if total:
                lines.append([_seg(" " + f" {dot} ".join(total))])
        for row in _help_rows(t["keys_short"], room, 1, 1, f" {dot} "):
            lines.append([_seg(" "), *row])
        if s.message:
            lines.append([_seg(" " + s.message, "dim")])
        return [clip([(fix(a), b, c) for a, b, c in line], room, ell) for line in lines]

    top, side, bottom = ("╭─", "│", "╰─") if utf8 else ("+-", "|", "+-")
    label_w = 14
    start = 2 + 1 + 2 + label_w  # where the values begin
    lines = []

    def row(label: str, *segs, label_style: str = "dim"):
        lines.append([_seg("  "), _seg(side, "brand"), _seg("  "), _seg(label.ljust(label_w), label_style), *segs])

    def blank():
        lines.append([_seg("  "), _seg(side, "brand")])

    head = [_seg("  "), _seg(top, "brand"), _seg(" "), _seg("Bird", "bold"), _seg(f" {dot} {t['tagline']}", "dim")]
    gap = room - _width(head) - _width(state)
    lines.append([*head, _seg(" " * max(gap, 2)), *state])
    blank()
    if s.model or s.engine:
        row(t["model"], _seg(f" {dot} ".join(x for x in (s.model, s.engine) if x)))
    if s.link:
        row(t["open"], _seg(s.link, "", s.link))
    if s.url and s.url != s.link:
        row(t["here"], _seg(s.url, "", s.url))
    blank()

    bar_w = max(10, min(30, room - start - 24))
    spark_w = max(10, min(HISTORY, room - start))
    spark_label = f"{spark_w} s"

    def gauge(label: str, fraction: float | None, text: str):
        row(label, _seg(bar(fraction, bar_w, not utf8), "blue"), _seg("  " + text))

    if s.gpu:
        g = s.gpu
        row(t["card"], _seg(g.name))
        if g.util is not None:
            gauge(t["use"], g.util / 100.0, f"{fmt(g.util, 0, lang):>3} %")
            row(spark_label, _seg(sparkline(s.use_history, spark_w, 100, not utf8), "blue"))
        if g.mem_used is not None and g.mem_total:
            gauge(t["memory"], g.mem_used / g.mem_total,
                  f"{fmt(g.mem_used / 1024, 1, lang)} / {fmt(g.mem_total / 1024, 1, lang)} {gb}")  # fmt: skip
        if g.temp is not None and g.power is not None:
            row(t["temp"], _seg(f"{fmt(g.temp, 0, lang)} °C {dot} {t['power']} {fmt(g.power, 0, lang)} W"))
        elif g.temp is not None:
            row(t["temp"], _seg(f"{fmt(g.temp, 0, lang)} °C"))
        elif g.power is not None:
            row(t["power"].capitalize(), _seg(f"{fmt(g.power, 0, lang)} W"))
    else:
        row(t["machine"], _seg(t["no_gpu"], "dim"))
        if s.cpu is not None:
            gauge(t["cpu"], s.cpu / 100.0, f"{fmt(s.cpu, 0, lang):>3} %")
            row(spark_label, _seg(sparkline(s.use_history, spark_w, 100, not utf8), "blue"))
        if s.ram:
            gauge(t["memory"], s.ram[0] / s.ram[1] if s.ram[1] else None,
                  f"{fmt(s.ram[0] / 1024, 1, lang)} / {fmt(s.ram[1] / 1024, 1, lang)} {gb}")  # fmt: skip
    blank()

    if s.state == "stopped":
        row(t["activity"], _seg(t["is_stopped"], "dim"))
    else:
        if running:
            row(t["activity"], _seg(running))
        elif s.state == "loading":
            row(t["activity"], _seg(t["is_loading"], "dim"))
        elif s.bench_speed:
            row(t["activity"], _seg(f"≈ {fmt(s.bench_speed, 0, lang)} {t['tps']}"), _seg(f"  {t['bench']}", "dim"))
        else:
            row(t["activity"], _seg(t["no_metrics"], "dim"))
        if speed:
            row(t["speed"], _seg(speed, "bold"))
            row(spark_label, _seg(sparkline(s.speed_history, spark_w, None, not utf8), "blue"))
        total = []
        if s.responses is not None:
            total.append(_plural(t["responses"], s.responses, lang))
        if s.tokens is not None:
            total.append(t["tokens"].format(n=fmt(s.tokens, 0, lang)))
        if total:
            row(t["total"], _seg(f" {dot} ".join(total)))
    if s.energy_wh is not None:
        row(t["energy"], _seg(f"{fmt(s.energy_wh, 2, lang)} Wh"), _seg(f"  {t['energy_note']}", "dim"))
    blank()
    rows = _help_rows(t["keys"], room, 5, 5, f" {dot} ")
    for i, r in enumerate(rows):
        lines.append([_seg("  "), _seg(bottom if i == 0 else "  ", "brand"), _seg(" "), *r])
    if s.message:
        lines.append([_seg("     " + s.message, "dim")])
    return [clip([(fix(a), b, c) for a, b, c in line], room, ell) for line in lines]


def render(s: Snapshot, width: int, lang: str = "fr", utf8: bool = True, color: bool = False, links: bool = False):
    """The screen as plain lines of text (what a capture shows)."""
    return [paint(line, color, links) for line in layout(s, width, lang, utf8)]


# ---------------------------------------------------------------------------------------------------------------
# collecte : la machine et les serveurs (rien n'est écrit, rien ne sort de la machine : boucle locale seulement)


@dataclass
class Config:
    home: str = ""
    url: str = "http://127.0.0.1:8765/"
    base_url: str = "http://127.0.0.1:8000/v1"
    model: str = ""
    engine: str = ""
    link: str = ""
    key: str = ""
    cli: str = ""
    me: str = "bird"
    windows: bool = False
    lang: str = "fr"
    interval: float = 1.0
    ascii: bool = False  # the terminal's locale is not UTF-8 (« bird » says so: Python may have coerced the locale)


def _nvidia_smi() -> str:
    return shutil.which("nvidia-smi") or next(
        (p for p in ("/usr/lib/wsl/lib/nvidia-smi",) if os.access(p, os.X_OK)), ""
    )


def _alive(pid_file: str) -> bool:
    try:
        with open(pid_file, encoding="ascii", errors="ignore") as f:
            pid = int(re.sub(r"\D", "", f.read()) or 0)
        if pid <= 0:
            return False
        os.kill(pid, 0)
    except (OSError, ValueError):
        return False
    return True


class Sampler:
    """One reading a second of the machine and the two local servers; ``snapshot()`` is what the screen shows."""

    def __init__(self, cfg: Config, on_sample=None):
        self.cfg = cfg
        self.on_sample = on_sample
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))  # loopback: never a proxy
        self._smi = _nvidia_smi()
        self._use = collections.deque(maxlen=HISTORY)
        self._speeds = collections.deque(maxlen=HISTORY)
        self._tokens: float | None = None
        self._cpu_prev = None
        self._last = 0.0
        self._n = 0
        self._energy: float | None = None
        self._up = (False, False)
        self._bench: float | None = None
        self._snap = Snapshot(model=cfg.model, engine=cfg.engine, link=cfg.link, url=cfg.url)
        self.message = ""
        self.paused = False

    # -- reading
    def _get(self, url: str, key: bool = False, limit: int = 2_000_000) -> str | None:
        req = urllib.request.Request(url)
        if key and self.cfg.key:
            req.add_header("Authorization", f"Bearer {self.cfg.key}")
        try:
            with self._opener.open(req, timeout=1.5) as r:
                return r.read(limit).decode("utf-8", "replace")
        except (OSError, ValueError):
            return None

    def _gpu(self) -> Gpu | None:
        if not self._smi:
            return None
        try:
            out = subprocess.run(
                [self._smi, f"--query-gpu={GPU_QUERY}", "--format=csv,noheader,nounits"],
                capture_output=True, text=True, timeout=4, stdin=subprocess.DEVNULL,
            )  # fmt: skip
        except (OSError, subprocess.SubprocessError):
            return None
        return parse_nvidia_smi(out.stdout) if out.returncode == 0 else None

    def _machine(self) -> tuple[float | None, tuple[float, float] | None]:
        try:
            with open("/proc/stat", encoding="ascii") as f:
                cur = parse_proc_stat(f.read())
            with open("/proc/meminfo", encoding="ascii") as f:
                ram = parse_meminfo(f.read())
            cpu = cpu_percent(self._cpu_prev, cur)
            self._cpu_prev = cur
            return cpu, ram
        except OSError:
            pass
        cpu = ram = None  # macOS: the load of the last minute over the processors, vm_stat for the memory
        try:
            cpu = max(0.0, min(100.0, os.getloadavg()[0] / (os.cpu_count() or 1) * 100.0))
            total = float(
                subprocess.run(["sysctl", "-n", "hw.memsize"], capture_output=True, text=True, timeout=3).stdout
            )
            ram = parse_vm_stat(subprocess.run(["vm_stat"], capture_output=True, text=True, timeout=3).stdout, total)
        except (OSError, ValueError, subprocess.SubprocessError):
            pass
        return cpu, ram

    def _model(self) -> tuple[ModelStats, bool]:
        """(the model server's figures, it answers)."""
        root = self.cfg.base_url.rstrip("/")
        root = root[: -len("/v1")] if root.endswith("/v1") else root
        text = self._get(root + "/metrics", key=True)
        if text is not None:
            stats = model_stats(parse_prometheus(text))
            if stats.engine:
                return stats, True
        slots = self._get(root + "/slots", key=True, limit=200_000) if "llama" in self.cfg.engine.lower() else None
        if slots is not None:
            stats = parse_slots(slots)
            if stats.engine:
                return stats, True
        return ModelStats(), self._get(self.cfg.base_url.rstrip("/") + "/models", key=True, limit=200_000) is not None

    def _bird(self) -> bool:
        text = self._get(self.cfg.url.rstrip("/") + "/api/health", limit=400_000)
        if text is None:
            return False
        try:
            data = json.loads(text)
            lm = data.get("local_model") or (data.get("bird_local") or {}).get("local_model") or {}
            speed = lm.get("tokens_per_s")
            self._bench = float(speed) if isinstance(speed, (int, float)) and speed > 0 else self._bench
        except (ValueError, AttributeError):
            pass
        return True

    # -- one sample
    def sample(self) -> Snapshot:
        now = time.monotonic()
        dt = now - self._last if self._last else 0.0
        self._last = now
        gpu = self._gpu()
        cpu, ram = (None, None) if gpu else self._machine()
        stats, model_up = self._model()
        bird_up = self._bird() if self._n % 3 == 0 or not self._up[0] else self._up[0]
        self._n += 1
        self._up = (bird_up, model_up)
        speed = rate(self._tokens, stats.tokens, dt)
        if stats.mean_speed is not None and stats.running is not None:
            # llama.cpp counts a request's tokens when it ends: its own average while it generates, 0 at rest
            speed = stats.mean_speed if stats.running > 0 else 0.0
        self._tokens = stats.tokens
        if gpu and gpu.power is not None and 0 < dt < 10:
            self._energy = (self._energy or 0.0) + gpu.power * dt / 3600.0
        use = gpu.util if gpu else cpu
        self._use.append(use)
        self._speeds.append(speed if model_up else None)
        if bird_up and model_up:
            state = "ready"
        elif (
            bird_up
            or model_up
            or any(
                _alive(os.path.join(self.cfg.home, p)) for p in ("vllm.pid", "llama.pid", "bird.pid") if self.cfg.home
            )
        ):
            state = "loading"
        else:
            state = "stopped"
        snap = Snapshot(
            state=state, model=self.cfg.model, engine=stats.engine or self.cfg.engine, link=self.cfg.link,
            url=self.cfg.url, gpu=gpu, cpu=cpu, ram=ram, running=stats.running, waiting=stats.waiting,
            speed=speed if model_up else None, bench_speed=self._bench if model_up else None,
            responses=stats.responses, tokens=stats.tokens, energy_wh=self._energy,
            use_history=list(self._use), speed_history=list(self._speeds), message=self.message,
        )  # fmt: skip
        with self._lock:
            self._snap = snap
        return snap

    def snapshot(self) -> Snapshot:
        with self._lock:
            self._snap.message = self.message
            return self._snap

    def run(self) -> None:
        while not self._stop.is_set():
            started = time.monotonic()
            if not self.paused:
                try:
                    self.sample()
                except Exception:  # noqa: BLE001  # a reading that fails never takes the screen down
                    pass
                if self.on_sample:
                    self.on_sample()
            self._stop.wait(max(0.05, self.cfg.interval - (time.monotonic() - started)))

    def start(self) -> None:
        threading.Thread(target=self.run, name="bird-monitor-sampler", daemon=True).start()

    def stop(self) -> None:
        self._stop.set()


# ---------------------------------------------------------------------------------------------------------------
# l'écran et le clavier


def is_utf8(stream=None) -> bool:
    loc = os.environ.get("LC_ALL") or os.environ.get("LC_CTYPE") or os.environ.get("LANG") or ""
    enc = getattr(stream or sys.stdout, "encoding", "") or ""
    return "utf" in loc.lower().replace("-", "") or (not loc and "utf" in enc.lower())


class Screen:
    """The alternate screen, the cursor hidden, the keyboard read key by key; ``leave`` always puts everything back."""

    def __init__(self, out_fd: int, in_fd: int, plain: bool):
        self.out_fd, self.in_fd, self.plain = out_fd, in_fd, plain
        self.saved = None
        self.active = False

    def write(self, text: str) -> None:
        data = text.encode("utf-8", "replace")
        while data:
            try:
                data = data[os.write(self.out_fd, data) :]
            except InterruptedError:
                continue
            except OSError:
                return

    def enter(self) -> None:
        import termios
        import tty

        if self.saved is None:
            self.saved = termios.tcgetattr(self.in_fd)
        tty.setcbreak(self.in_fd)  # key by key, no echo; Ctrl+C still arrives as a signal
        if not self.plain:
            self.write("\033[?1049h\033[?25l\033[H\033[2J")
        self.active = True

    def leave(self) -> None:
        import termios

        if self.active and not self.plain:
            self.write("\033[?25h\033[?1049l")
        self.active = False
        if self.saved is not None:
            try:
                termios.tcsetattr(self.in_fd, termios.TCSADRAIN, self.saved)
            except termios.error:
                pass

    def size(self) -> tuple[int, int]:
        try:
            sz = os.get_terminal_size(self.out_fd)
            return max(sz.columns, 20), max(sz.lines, 5)
        except OSError:
            return 80, 24

    def draw(self, lines: list[str]) -> None:
        if self.plain:
            self.write("\n".join(lines) + "\n\n")
        else:  # one write: the cursor home, each line then « erase to the end », then « erase below »: no flicker
            self.write("\033[H" + "".join(line + "\033[K\n" for line in lines) + "\033[J")


def monitor(cfg: Config, width: int | None = None) -> int:
    out_fd = sys.stdout.fileno()
    t = TEXTS[cfg.lang]
    try:
        in_fd = sys.stdin.fileno() if sys.stdin.isatty() else os.open("/dev/tty", os.O_RDONLY)  # « curl | sh »
    except OSError:
        in_fd = -1
    if in_fd < 0 or not os.isatty(out_fd) or not os.isatty(in_fd):
        print(t["no_terminal"].format(me=cfg.me), file=sys.stderr)
        return EXIT_NO_TERMINAL

    dumb = os.environ.get("TERM", "") in ("", "dumb")
    color = not dumb and not os.environ.get("NO_COLOR")
    utf8 = is_utf8() and not cfg.ascii
    screen = Screen(out_fd, in_fd, plain=dumb)
    wake_r, wake_w = os.pipe()
    for fd in (wake_r, wake_w):
        os.set_blocking(fd, False)

    def wake() -> None:
        try:
            os.write(wake_w, b".")
        except OSError:
            pass

    sampler = Sampler(cfg, on_sample=wake)
    flags = {"detach": False, "term": 0, "child": False}

    def on_int(*_):
        if not flags["child"]:  # during « journaux », Ctrl+C belongs to tail
            flags["detach"] = True
        wake()

    def on_term(signum, *_):
        flags["term"] = signum
        wake()

    previous = {}
    for sig, handler in ((signal.SIGINT, on_int), (signal.SIGTERM, on_term), (signal.SIGHUP, on_term),
                         (signal.SIGWINCH, lambda *_: wake())):  # fmt: skip
        previous[sig] = signal.signal(sig, handler)

    def cli(*args: str, quiet: bool = False, **env: str) -> int:
        if not cfg.cli:
            return 1
        kw = {"stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL} if quiet else {}
        try:
            return subprocess.call(["sh", cfg.cli, *args], stdin=in_fd, env={**os.environ, **env}, **kw)
        except OSError:
            return 1

    def outside(action) -> int:
        """Run ``action`` on the normal screen (the terminal as it was), then come back."""
        screen.leave()
        sampler.paused = True
        flags["child"] = True
        try:
            return action()
        finally:
            flags["child"] = False
            flags["detach"] = False
            sampler.paused = False
            screen.enter()

    def restart() -> int:
        print(t["restarting"], flush=True)
        cli("stop")
        rc = cli("start", BIRD_NO_MONITOR="1")
        print(t["back"], flush=True)
        time.sleep(1.5 if rc == 0 else 6)  # a failure stays readable
        return rc

    def logs() -> int:
        print(t["logs_hint"], flush=True)
        return cli("logs")

    code = 0
    shown_state = None
    try:
        sampler.sample()  # the first screen already says what is there
        screen.enter()
        sampler.start()
        while True:
            snap = sampler.snapshot()
            cols, rows = screen.size()
            if not dumb or snap.state != shown_state or snap.message:
                lines = [paint(line, color, color) for line in layout(snap, width or cols, cfg.lang, utf8)]
                screen.draw(lines[: rows - 1] if not dumb else lines)
                shown_state = snap.state
                if dumb:
                    sampler.message = ""
            ready, _, _ = select.select([in_fd, wake_r], [], [], 5.0)
            if wake_r in ready:
                try:
                    os.read(wake_r, 4096)
                except OSError:
                    pass
            if flags["term"]:
                code = 128 + int(flags["term"])
                break
            if flags["detach"]:
                break
            if in_fd not in ready:
                continue
            data = os.read(in_fd, 64)
            if not data:
                break  # the terminal went away: detach
            key = data.decode("utf-8", "ignore")[:1].lower()
            sampler.message = ""
            if key == "q":
                screen.leave()
                sampler.stop()
                print(t["stopping"], flush=True)
                return cli("stop") if cfg.cli else 0
            if key in ("d", "\x04") or data == b"\x1b":  # Échap seul ; une flèche (« ESC [ A ») ne détache pas
                break
            if key == "o":
                ok = cli("open", quiet=True) == 0 if cfg.cli else False
                sampler.message = t["opened"] if ok else t["open_failed"].format(link=cfg.link or cfg.url)
            elif key == "j" and cfg.cli:
                outside(logs)
            elif key == "r" and cfg.cli:
                outside(restart)
    finally:
        sampler.stop()
        screen.leave()
        for sig, handler in previous.items():
            signal.signal(sig, handler)
        for fd in (wake_r, wake_w):
            os.close(fd)
        if in_fd != sys.stdin.fileno():
            os.close(in_fd)
    if code == 0:
        print(t["detached"].format(me=cfg.me))
        if cfg.windows:
            print(t["detached_windows"])
    return code


def once(cfg: Config, width: int, samples: int) -> int:
    """« --once » : a frame as text on the standard output (a capture, a bug report), no keyboard, no escape code."""
    sampler = Sampler(cfg)
    snap = sampler.sample()
    for _ in range(max(samples - 1, 0)):
        time.sleep(cfg.interval)
        snap = sampler.sample()
    print("\n".join(render(snap, width, cfg.lang, is_utf8() and not cfg.ascii)))
    return 0


def parse_args(argv=None) -> argparse.Namespace:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--home", default=os.environ.get("BIRD_HOME") or os.path.expanduser("~/.bird"))
    p.add_argument("--port", type=int, default=8765, help="Bird local (127.0.0.1)")
    p.add_argument("--base-url", default="http://127.0.0.1:8000/v1", help="the model server (OpenAI-compatible)")
    p.add_argument("--model", default="")
    p.add_argument("--engine", default="", help="vLLM, llama.cpp… (read in the metrics when they say it)")
    p.add_argument("--link", default="", help="the chat's link, already connected to this machine")
    p.add_argument("--key-file", default="", help="the model server's key (llama.cpp), read from this file")
    p.add_argument("--cli", default="", help="the « bird » command the keys call (open, logs, stop, start)")
    p.add_argument("--me", default="bird", help="how the person types that command")
    p.add_argument("--windows", action="store_true", help="started from Windows, in WSL")
    p.add_argument("--lang", choices=("fr", "en"), default=os.environ.get("BIRD_LANG") or "fr")
    p.add_argument("--ascii", action="store_true", help="no box-drawing nor block characters")
    p.add_argument("--interval", type=float, default=1.0)
    p.add_argument("--width", type=int, default=None)
    p.add_argument("--once", action="store_true", help="print one frame as text and leave")
    p.add_argument("--samples", type=int, default=2, help="with --once: readings before the frame")
    a = p.parse_args(argv)
    if a.lang not in TEXTS:
        a.lang = "fr"
    return a


def main(argv=None) -> int:
    a = parse_args(argv)
    key = ""
    if a.key_file:
        try:
            with open(a.key_file, encoding="ascii", errors="ignore") as f:
                key = f.read().strip()
        except OSError:
            key = ""
    cfg = Config(
        home=a.home, url=f"http://127.0.0.1:{a.port}/", base_url=a.base_url, model=a.model, engine=a.engine,
        link=a.link, key=key, cli=a.cli, me=a.me, windows=a.windows, lang=a.lang, interval=max(a.interval, 0.1), ascii=a.ascii,
    )  # fmt: skip
    if a.once:
        return once(cfg, a.width or shutil.get_terminal_size((80, 24)).columns, a.samples)
    return monitor(cfg, a.width)


if __name__ == "__main__":
    sys.exit(main())
