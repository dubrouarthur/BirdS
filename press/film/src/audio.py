"""Bande-son du film « Petit par conviction » : entièrement synthétisée (numpy), aucun échantillon tiers.

    python3 press/film/src/audio.py sortie.wav

Les temps suivent la chronologie de film.html (T1…T8). Une marche lourde pour les robots, un thème pincé et léger
pour Bird, quelques bruitages (chutes, bips, pépiements, carillon).
"""

from __future__ import annotations

import sys
import wave

import numpy as np

SR = 44100
T2, T3, T4, T5, T6, T7, T8, DUR = 6.5, 11.5, 20.0, 29.0, 37.0, 46.0, 52.0, 59.5
buf = np.zeros(int(SR * (DUR + 1)))
rs = np.random.RandomState(4)


def hz(n: float) -> float:  # MIDI note -> Hz
    return 440.0 * 2 ** ((n - 69) / 12)


def add(t0: float, sig: np.ndarray, amp: float = 1.0) -> None:
    i = int(t0 * SR)
    if i >= len(buf):
        return
    sig = sig[: len(buf) - i]
    buf[i : i + len(sig)] += sig * amp


def tt(d: float) -> np.ndarray:
    return np.arange(int(d * SR)) / SR


def pluck(n: float, d: float = 0.5, bright: float = 0.5) -> np.ndarray:
    t, f = tt(d), hz(n)
    s = sum(np.sin(2 * np.pi * f * k * t) * bright ** (k - 1) * np.exp(-t * (5 + 3 * k)) for k in range(1, 6))
    return s * np.minimum(1, t / 0.004)


def tuba(n: float, d: float = 0.45) -> np.ndarray:
    t, f = tt(d), hz(n)
    s = np.sin(2 * np.pi * f * t) + 0.5 * np.sin(4 * np.pi * f * t) + 0.22 * np.sin(6 * np.pi * f * t)
    return s * np.minimum(1, t / 0.02) * np.exp(-t * 3.5) * np.minimum(1, (d - t) / 0.03)


def pad(n: float, d: float) -> np.ndarray:
    t, f = tt(d), hz(n)
    s = np.sin(2 * np.pi * f * t) + 0.3 * np.sin(2 * np.pi * f * 2.003 * t)
    return s * np.minimum(1, t / 0.4) * np.minimum(1, (d - t) / 0.6)


def thud(d: float = 0.5) -> np.ndarray:
    t = tt(d)
    return np.sin(2 * np.pi * (48 + 60 * np.exp(-t * 18)) * t) * np.exp(-t * 9) + rs.randn(len(t)) * 0.12 * np.exp(-t * 30)


def blips(notes: list[float], step: float = 0.085) -> np.ndarray:  # robot voice : square-ish beeps
    out = np.zeros(int((len(notes) * step + 0.1) * SR))
    for i, n in enumerate(notes):
        t = tt(step * 0.8)
        s = np.tanh(3 * np.sin(2 * np.pi * hz(n) * t)) * np.minimum(1, t / 0.005) * np.minimum(1, (step * 0.8 - t) / 0.01)
        j = int(i * step * SR)
        out[j : j + len(s)] += s
    return out


def chirp(k: int = 2) -> np.ndarray:  # bird voice : quick rising sweeps
    out = np.zeros(int((k * 0.11 + 0.1) * SR))
    for i in range(k):
        t = tt(0.085)
        f = 2300 + 1500 * (t / 0.085) ** 0.6 + 260 * (i % 2)
        s = np.sin(2 * np.pi * np.cumsum(f) / SR) * np.sin(np.pi * t / 0.085) ** 1.5
        j = int(i * 0.11 * SR)
        out[j : j + len(s)] += s
    return out


def sweep(f0: float, f1: float, d: float, noise: float = 0.0) -> np.ndarray:
    t = tt(d)
    f = f0 * (f1 / f0) ** (t / d)
    s = np.sin(2 * np.pi * np.cumsum(f) / SR) + noise * rs.randn(len(t))
    return s * np.sin(np.pi * t / d)


BEAT = 0.6
# ---- robots' march (C minor), heavier once the third one shows up
t = 0.0
bar = 0
while t < T3 - 0.3:
    root = [36, 36, 32, 34][bar % 4]
    heavy = 1.0 if t >= T2 else 0.75
    for b in range(4):
        if b % 2 == 0:
            add(t + b * BEAT, tuba(root if b == 0 else root + 7), 0.5 * heavy)
        else:
            for n in (root + 24 + 3, root + 24 + 7):
                add(t + b * BEAT, pluck(n, 0.25, 0.7), 0.11 * heavy)
    t += 4 * BEAT
    bar += 1

# ---- Bird's theme (C major, pizzicato)
THEME = [(76, 0), (79, 0.5), (81, 1), (79, 1.5), (76, 2), (74, 2.5), (72, 3), (None, 3.5),
         (76, 4), (79, 4.5), (84, 5), (81, 5.5), (79, 6), (76, 6.5), (79, 7), (None, 7.5)]
CH = [(48, 52, 55), (45, 48, 52), (41, 45, 48), (43, 47, 50)]  # C  Am  F  G


def section(t0: float, t1: float, melody: float, arp: float, bass: float) -> None:
    t, bar = t0, 0
    while t < t1 - 0.2:
        ch = CH[bar % 4]
        if bass:
            add(t, tuba(ch[0] - 12, 0.5), bass)
            add(t + 2 * BEAT, tuba(ch[0] - 5, 0.4), bass * 0.7)
        if arp:
            for i in range(8):
                add(t + i * BEAT / 2, pluck(ch[i % 3] + 12 + (12 if i % 4 == 3 else 0), 0.35, 0.45), arp)
        if melody:
            for n, b in THEME:
                bt = (bar % 2) * 4
                if n and bt <= b < bt + 4 and t + (b - bt) * BEAT < t1:
                    add(t + (b - bt) * BEAT, pluck(n, 0.5, 0.55), melody)
        t += 4 * BEAT
        bar += 1


section(T3 + 0.5, T4, 0.22, 0.0, 0.16)
section(T4, T5, 0.0, 0.12, 0.12)
section(T5, T6, 0.16, 0.07, 0.2)
section(T6, T7, 0.24, 0.13, 0.24)
section(T7, T8, 0.24, 0.14, 0.24)
for n in (48, 55, 64, 72, 76):
    add(T8 + 0.2, pad(n, 6.8), 0.07)
for i, n in enumerate((72, 76, 79, 84)):
    add(T8 + 0.2 + i * 0.15, pluck(n, 1.6, 0.5), 0.22)

# ---- sound effects
for x in (1.0, 1.65):
    add(x, thud(), 0.9)
add(T2 + 0.1, sweep(30, 55, 1.1, 0.25), 0.35)
add(T2 + 1.0, thud(0.7), 0.8)
add(T2 + 2.0, sweep(700, 70, 1.4), 0.16)  # the lights go out
LOW, MID = [45, 48, 45, 43, 45, 48, 43], [57, 60, 57, 62, 60, 57]
for x, notes in ((2.2, LOW), (5.0, LOW[:3]), (T4 + 6.5, LOW), (T5 + 0.5, LOW[:5]), (T5 + 5.6, LOW[:4]), (T6 + 0.5, LOW[:5]), (T8 + 4.3, [45, 48, 52])):
    add(x, blips(notes), 0.13)
for x, notes in ((3.6, MID), (T3 + 4.3, MID + [64, 67])):
    add(x, blips(notes), 0.11)
add(T2 + 1.3, blips([33, 36, 33, 31], 0.14), 0.2)
add(T3 + 5.5, blips([57, 45, 55, 43, 53, 41, 52, 40], 0.14), 0.12)  # laughter
for x, k in ((T3 + 1.9, 2), (T3 + 2.2, 3), (T3 + 6.7, 3), (T5 + 2.9, 3), (T4 + 7.2, 2), (T8 + 2.9, 2), (T8 + 5.6, 1)):
    add(x, chirp(k), 0.16)
add(T4 + 2.7, pluck(84, 1.2, 0.3), 0.3)
add(T4 + 2.7, pluck(91, 1.2, 0.3), 0.22)  # same word : ding
add(T4 + 4.9, sweep(90, 220, 0.5), 0.25)
add(T4 + 5.6, pluck(88, 0.3, 0.3), 0.2)
add(T5 + 2.8, pluck(86, 0.8, 0.3), 0.22)
add(T6 + 0.6, sweep(300, 1400, 0.7, 0.5), 0.06)  # take-off
for i in range(6):
    add(T7 + 0.5 + i * 0.32, pluck(72 + [0, 2, 4, 7, 9, 12][i], 0.25, 0.3), 0.2)
add(T7 + 3.1, pluck(84, 0.8, 0.3), 0.22)

# ---- master : gentle saturation, fades, 16-bit stereo
out = np.tanh(buf[: int(DUR * SR)] * 1.5)
out /= np.max(np.abs(out)) / 0.82
out[: int(0.02 * SR)] *= np.linspace(0, 1, int(0.02 * SR))
out[-int(1.5 * SR) :] *= np.linspace(1, 0, int(1.5 * SR)) ** 1.5
pcm = (np.stack([out, out], 1) * 32767).astype("<i2")
with wave.open(sys.argv[1], "wb") as w:
    w.setnchannels(2)
    w.setsampwidth(2)
    w.setframerate(SR)
    w.writeframes(pcm.tobytes())
print("wrote", sys.argv[1], f"{DUR:.1f}s")
