"""Soundtrack of the presentations promo: generated here, note by note (no sample, no recording, no licence).

Usage: python audio.py cues.json out.wav
  cues.json = window.AUDIO from promo.html (written by render.js): {duration, ticks: [t, ...], swells: [t, ...]}

The « Brief du matin » soundtrack (docs/marketing/brief/audio.py) rearranged for a film about making things: a
brighter key (D major), a slightly quicker harmonic rhythm (Dmaj9, Bm9, Gmaj7(#11), A6sus, 1.8 s each), and a
soft plucked arpeggio in eighths over the warm pad, like slides falling into place; a light sub, high bell-like
notes on the caption changes (`ticks`, D major pentatonic), a gentle swell on the title and end cards (`swells`).
The payoff lifts (`lift`, the PowerPoint caption): the bed rises about 2.5 dB and a soft bell chord opens it; under
the end card it settles about 3 dB below the body of the film before the fade-out.
Fades in over 1.0 s, out over the last 2.5 s. Mastered with ffmpeg loudnorm to -16 LUFS integrated, true peak
<= -1.5 dBTP. Output: 48 kHz stereo 24-bit WAV. Needs numpy.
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
    [50, 57, 61, 64, 66],  # Dmaj9 (D3 A3 C#4 E4 F#4)
    [47, 54, 57, 61, 62],  # Bm9 (B2 F#3 A3 C#4 D4)
    [43, 50, 54, 59, 61],  # Gmaj7(#11) colour (G2 D3 F#3 B3 C#4)
    [45, 52, 59, 62, 66],  # A6sus (A2 E3 B3 D4 F#4)
]
ARP = [0, 2, 3, 4, 3, 2, 4, 3]  # which chord tones the pluck plays, an octave up, per eighth
BELLS = [86, 88, 90, 93, 95, 98]  # D6 E6 F#6 A6 B6 D7 (D major pentatonic, high)
BAR = 1.8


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
        b = min(n, int((i + 1) * BAR * SR + 0.5 * SR))  # a short overlap: the chords melt into each other
        tt = t[a:b] - t[a]
        L = len(tt)
        env = np.minimum(1, tt / 0.45) * np.minimum(1, (L / SR - tt) / 0.6)
        env = np.clip(env, 0, 1) ** 1.5
        for k, m in enumerate(chord):
            f = hz(m)
            for side, det in ((0, -0.0025), (1, 0.0025)):
                ph = rng.uniform(0, 2 * np.pi)
                w = np.sin(2 * np.pi * f * (1 + det) * tt + ph)
                w += 0.16 * np.sin(2 * np.pi * 2 * f * (1 + det) * tt + ph)
                w += 0.04 * np.sin(2 * np.pi * 3 * f * tt + ph)
                out[a:b, side] += w * env * (0.10 if k == 0 else 0.062)
        out[a:b, :] += (0.085 * np.sin(2 * np.pi * hz(chord[0] - 12) * tt) * env)[:, None]
        i += 1
    lfo = 0.9 + 0.1 * np.sin(2 * np.pi * 0.17 * t)
    out[:, 0] *= lfo
    out[:, 1] *= 1.8 - lfo
    return out


def pluck(f, d=0.7):
    """A soft plucked note: a few decaying partials, a gentle attack (no click)."""
    n = int(d * SR)
    t = np.arange(n) / SR
    env = np.exp(-t * 6.5) * np.minimum(1, t / 0.006)
    w = np.sin(2 * np.pi * f * t) + 0.35 * np.sin(2 * np.pi * 2 * f * t) * np.exp(-t * 9)
    w += 0.12 * np.sin(2 * np.pi * 3 * f * t) * np.exp(-t * 14)
    return w * env


def arpeggio(dur, start=1.2):
    """Eighths (BAR / 8) through the chord, an octave up, from `start` s, panned gently from side to side."""
    n = int(dur * SR)
    out = np.zeros((n, 2))
    step = BAR / 8
    j = 0
    while start + j * step < dur - 1.0:
        t0 = start + j * step
        chord = CHORDS[int(t0 // BAR) % len(CHORDS)]
        m = chord[ARP[j % len(ARP)]] + 12
        p = pluck(hz(m)) * (0.055 if j % 2 == 0 else 0.04)
        a = int(t0 * SR)
        e = min(n, a + len(p))
        pan = 0.5 + 0.22 * np.sin(j * 0.9)
        out[a:e, 0] += p[: e - a] * (1 - pan)
        out[a:e, 1] += p[: e - a] * pan
        j += 1
    return out


def bell(f, d=1.6):
    n = int(d * SR)
    t = np.arange(n) / SR
    env = np.exp(-t * 3.4) * np.minimum(1, t / 0.004)
    w = np.sin(2 * np.pi * f * t) + 0.3 * np.sin(2 * np.pi * 2.76 * f * t) * np.exp(-t * 6) + 0.1 * np.sin(2 * np.pi * 5.4 * f * t) * np.exp(-t * 10)
    return w * env


def swell(d=2.4):
    n = int(d * SR)
    t = np.arange(n) / SR
    rng = np.random.default_rng(11)
    x = rng.standard_normal(n)
    X = np.fft.rfft(x)
    fr = np.fft.rfftfreq(n, 1 / SR)
    X *= np.exp(-((np.log(fr + 1) - np.log(1600)) ** 2) / (2 * 0.7**2))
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
    rng = np.random.default_rng(2027)
    mix = pad(dur, rng)
    n = mix.shape[0]
    # the arpeggio plays under the recording only: from the end of the title card to the start of the end card
    swells = cues.get("swells", [])
    arp = arpeggio(dur)
    t = np.arange(n) / SR
    if len(swells) >= 2:
        gate = np.clip((t - 2.2) / 0.8, 0, 1) * np.clip((swells[1] + 0.6 - t) / 1.2, 0, 1)
        arp *= gate[:, None]
    mix += arp
    for i, t0 in enumerate(cues.get("ticks", [])):
        b = bell(hz(BELLS[i % len(BELLS)])) * 0.09
        a = int(t0 * SR)
        e = min(n, a + len(b))
        if a < n:
            pan = 0.35 + 0.3 * ((i * 0.37) % 1)
            mix[a:e, 0] += b[: e - a] * (1 - pan)
            mix[a:e, 1] += b[: e - a] * pan
    for t0 in swells:
        s = swell() * 0.05
        a = max(0, int((t0 - 0.6) * SR))
        e = min(n, a + len(s))
        mix[a:e, :] += s[: e - a, None]
    lift = cues.get("lift")
    if lift is not None:
        for m in (86, 90, 93):  # D6 F#6 A6: the chord opens on the payoff
            b = bell(hz(m), 2.4) * 0.06
            a = int((lift + 0.03 * (m - 86) / 4) * SR)
            e = min(n, a + len(b))
            if a < n:
                mix[a:e, :] += b[: e - a, None]
    # dynamics: +2.5 dB from the payoff, -3 dB (below the body) under the end card
    g = np.ones(n)
    if lift is not None:
        g += (10 ** (2.5 / 20) - 1) * np.clip((t - lift) / 0.5, 0, 1)
    if len(swells) >= 2:
        g += (10 ** (-3 / 20) - g) * np.clip((t - swells[1] - 0.2) / 1.0, 0, 1)
    mix *= g[:, None]
    mix *= np.clip(t / 1.0, 0, 1)[:, None] * np.clip((dur - t) / 2.5, 0, 1)[:, None] ** 1.3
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
