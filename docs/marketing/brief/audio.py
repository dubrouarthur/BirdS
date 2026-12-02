"""Soundtrack of the « Brief du matin » promo: generated here, note by note (no sample, no recording, no licence).

Usage: python audio.py cues.json out.wav
  cues.json = window.AUDIO from promo.html (written by render.js): {duration, ticks: [t, ...], swells: [t, ...]}

A calm morning bed: a warm pad (detuned sines with soft harmonics, slow attack) on a four-chord loop in F major
(Fmaj9, Am7, Dm9, B♭maj7, two seconds each), a light sub, a few high, bell-like notes on the caption changes
(`ticks`, pentatonic, very soft) and a gentle swell on the title and end cards (`swells`). Fades in over 1.2 s,
out over the last 2.5 s. Mastered with ffmpeg loudnorm to -16 LUFS integrated, true peak <= -1.5 dBTP.
Output: 48 kHz stereo 24-bit WAV. Needs numpy.
"""

import json
import os
import subprocess
import sys
import tempfile
import wave

import numpy as np

SR = 48000
CHORDS = [  # MIDI notes
    [53, 60, 64, 67, 69],  # Fmaj9 (F3 C4 E4 G4 A4)
    [57, 60, 64, 67, 72],  # Am7
    [50, 57, 60, 64, 65],  # Dm9
    [46, 53, 57, 62, 65],  # B♭maj7
]
BELLS = [81, 84, 86, 88, 91, 93]  # A5 C6 D6 E6 G6 A6 (F major pentatonic, high)
BAR = 2.0


def hz(m):
    return 440.0 * 2 ** ((m - 69) / 12)


def pad(dur, rng):
    n = int(dur * SR)
    t = np.arange(n) / SR
    out = np.zeros((n, 2))
    i = 0
    while i * BAR < dur:
        chord = CHORDS[i % len(CHORDS)]
        a = int(i * BAR * SR)
        b = min(n, int((i + 1) * BAR * SR + 0.6 * SR))  # a short overlap: the chords melt into each other
        tt = t[a:b] - t[a]
        L = len(tt)
        env = np.minimum(1, tt / 0.55) * np.minimum(1, (L / SR - tt) / 0.7)
        env = np.clip(env, 0, 1) ** 1.5
        for k, m in enumerate(chord):
            f = hz(m)
            for side, det in ((0, -0.0022), (1, 0.0022)):
                ph = rng.uniform(0, 2 * np.pi)
                w = np.sin(2 * np.pi * f * (1 + det) * tt + ph)
                w += 0.18 * np.sin(2 * np.pi * 2 * f * (1 + det) * tt + ph)
                w += 0.05 * np.sin(2 * np.pi * 3 * f * tt + ph)
                out[a:b, side] += w * env * (0.11 if k == 0 else 0.075)
        # a light sub under the root
        out[a:b, :] += (0.09 * np.sin(2 * np.pi * hz(chord[0] - 12) * tt) * env)[:, None]
        i += 1
    # slow movement: a gentle tremolo, out of phase left/right
    lfo = 0.9 + 0.1 * np.sin(2 * np.pi * 0.13 * t)
    out[:, 0] *= lfo
    out[:, 1] *= 1.8 - lfo
    return out


def bell(f, d=1.6):
    n = int(d * SR)
    t = np.arange(n) / SR
    env = np.exp(-t * 3.2) * np.minimum(1, t / 0.004)
    w = np.sin(2 * np.pi * f * t) + 0.32 * np.sin(2 * np.pi * 2.76 * f * t) * np.exp(-t * 6) + 0.12 * np.sin(2 * np.pi * 5.4 * f * t) * np.exp(-t * 10)
    return w * env


def swell(d=2.4):
    n = int(d * SR)
    t = np.arange(n) / SR
    rng = np.random.default_rng(7)
    x = rng.standard_normal(n)
    X = np.fft.rfft(x)
    fr = np.fft.rfftfreq(n, 1 / SR)
    X *= np.exp(-((np.log(fr + 1) - np.log(1400)) ** 2) / (2 * 0.7**2))
    x = np.fft.irfft(X, n)
    x /= np.max(np.abs(x)) + 1e-9
    k = t / d
    env = np.where(k < 0.6, np.sin(np.pi / 2 * k / 0.6) ** 2, np.cos(np.pi / 2 * (k - 0.6) / 0.4) ** 2)
    return x * env


def write_wav(path, st):
    st = np.clip(st, -1, 1)
    pcm = (st * (2**23 - 1)).astype(np.int32)
    raw = np.zeros((pcm.shape[0], 2, 3), np.uint8)
    for c in range(2):
        v = pcm[:, c].astype(np.uint32)
        raw[:, c, 0] = v & 0xFF
        raw[:, c, 1] = (v >> 8) & 0xFF
        raw[:, c, 2] = (v >> 16) & 0xFF
    with wave.open(path, "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(3)
        w.setframerate(SR)
        w.writeframes(raw.tobytes())


def main(cues_path, out):
    cues = json.load(open(cues_path))
    dur = float(cues["duration"])
    rng = np.random.default_rng(2026)
    mix = pad(dur, rng)
    n = mix.shape[0]
    for i, t0 in enumerate(cues.get("ticks", [])):
        b = bell(hz(BELLS[i % len(BELLS)])) * 0.10
        a = int(t0 * SR)
        e = min(n, a + len(b))
        if a < n:
            pan = 0.35 + 0.3 * ((i * 0.37) % 1)
            mix[a:e, 0] += b[: e - a] * (1 - pan)
            mix[a:e, 1] += b[: e - a] * pan
    for t0 in cues.get("swells", []):
        s = swell() * 0.05
        a = max(0, int((t0 - 0.6) * SR))
        e = min(n, a + len(s))
        mix[a:e, :] += s[: e - a, None]
    t = np.arange(n) / SR
    mix *= np.clip(t / 1.2, 0, 1)[:, None] * np.clip((dur - t) / 2.5, 0, 1)[:, None] ** 1.3
    mix /= np.max(np.abs(mix)) + 1e-9
    mix *= 0.7
    with tempfile.TemporaryDirectory() as tmp:
        raw = os.path.join(tmp, "raw.wav")
        write_wav(raw, mix)
        subprocess.run(
            ["ffmpeg", "-y", "-loglevel", "error", "-i", raw, "-af", "loudnorm=I=-16:TP=-1.5:LRA=7", "-ar", str(SR),
             "-c:a", "pcm_s24le", out],
            check=True,
        )  # fmt: skip
    print(out, f"{dur:.2f} s")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
