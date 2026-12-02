"""Soundtrack of the global Bird film: generated here, note by note (no sample, no recording, no licence).

Usage: python audio.py cues.json out.wav
  cues.json = EDIT.audio from edit.js (written by render.js):
    {duration, bpm, montage: [t0, t1], trust: [t0, t1], end: t, ticks: [t, ...], pops: [t, ...], hits: [t, ...]}

The family of the « Brief du matin » and presentation soundtracks (docs/marketing/brief/audio.py,
docs/marketing/deck/audio.py): a warm pad in D major (Dmaj9, Bm9, Gmaj7(#11), A6sus, one chord a bar), here on a
fixed grid of 120 BPM (a beat = 0.5 s, a bar = 2 s) so that every cut of the edit lands on a beat. It builds in
three steps:
  - the idea (motion design): the pad, a sub, a plucked note on each half bar, high bells on the drawn shapes
    (`pops`, D major pentatonic);
  - the montage of the app: a soft felt kick on every beat, a light shaker in eighths and the plucked arpeggio in
    eighths, as things fall into place; a bell on each caption change (`ticks`);
  - trust and the end card: the kick leaves, the arpeggio thins out, the end card settles on the tonic.
`hits` (the start of the montage, of trust, of the end card) get a low boom, a bell chord, and a short filtered-noise
riser in the bar before. Fades in over 0.6 s, out over the last 2.5 s. Mastered with ffmpeg loudnorm to -16 LUFS
integrated, true peak <= -1.5 dBTP. Output: 48 kHz stereo 24-bit WAV. Needs numpy.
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


def hz(m):
    return 440.0 * 2 ** ((m - 69) / 12)


def chord_at(t, bar, end):
    """One chord a bar; from the end card on, the tonic (Dmaj9) only."""
    if end is not None and t >= end - 0.01:
        return CHORDS[0]
    return CHORDS[int(t // bar) % len(CHORDS)]


def pad(dur, bar, end, rng):
    n = int(dur * SR)
    t = np.arange(n) / SR
    out = np.zeros((n, 2))
    starts = [i * bar for i in range(int(dur // bar) + 1) if end is None or i * bar < end]
    if end is not None:
        starts.append(end)
    for i, s in enumerate(starts):
        e = starts[i + 1] if i + 1 < len(starts) else dur
        chord = chord_at(s, bar, end)
        a = int(s * SR)
        b = min(n, int((e + 0.5) * SR))  # a short overlap: the chords melt into each other
        tt = t[a:b] - t[a]
        L = len(tt)
        env = np.minimum(1, tt / 0.4) * np.minimum(1, (L / SR - tt) / 0.6)
        env = np.clip(env, 0, 1) ** 1.5
        for k, m in enumerate(chord):
            f = hz(m)
            for side, det in ((0, -0.0025), (1, 0.0025)):
                ph = rng.uniform(0, 2 * np.pi)
                w = np.sin(2 * np.pi * f * (1 + det) * tt + ph)
                w += 0.16 * np.sin(2 * np.pi * 2 * f * (1 + det) * tt + ph)
                w += 0.04 * np.sin(2 * np.pi * 3 * f * tt + ph)
                out[a:b, side] += w * env * (0.10 if k == 0 else 0.06)
        out[a:b, :] += (0.09 * np.sin(2 * np.pi * hz(chord[0] - 12) * tt) * env)[:, None]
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


def add(mix, sig, t0, gain=1.0, pan=0.5):
    n = mix.shape[0]
    a = int(round(t0 * SR))
    if a >= n or a + len(sig) <= 0:
        return
    s = sig if a >= 0 else sig[-a:]
    a = max(0, a)
    e = min(n, a + len(s))
    if s.ndim == 1:
        mix[a:e, 0] += s[: e - a] * gain * (1 - pan) * 2 * 0.5
        mix[a:e, 1] += s[: e - a] * gain * pan * 2 * 0.5
    else:
        mix[a:e] += s[: e - a] * gain


def kick(d=0.45):
    """A felt kick: a sine that falls from 95 to 48 Hz, a soft knock, no click."""
    n = int(d * SR)
    t = np.arange(n) / SR
    f = 48 + 47 * np.exp(-t * 30)
    ph = 2 * np.pi * np.cumsum(f) / SR
    env = np.exp(-t * 9) * np.minimum(1, t / 0.003)
    return np.sin(ph) * env


def noise_band(n, centre, width, seed):
    rng = np.random.default_rng(seed)
    x = rng.standard_normal(n)
    X = np.fft.rfft(x)
    fr = np.fft.rfftfreq(n, 1 / SR)
    X *= np.exp(-((np.log(fr + 1) - np.log(centre)) ** 2) / (2 * width**2))
    x = np.fft.irfft(X, n)
    return x / (np.max(np.abs(x)) + 1e-9)


def shaker(seed):
    n = int(0.09 * SR)
    t = np.arange(n) / SR
    return noise_band(n, 7500, 0.35, seed) * np.exp(-t * 55) * np.minimum(1, t / 0.004)


def bell(f, d=1.6):
    n = int(d * SR)
    t = np.arange(n) / SR
    env = np.exp(-t * 3.4) * np.minimum(1, t / 0.004)
    w = np.sin(2 * np.pi * f * t) + 0.3 * np.sin(2 * np.pi * 2.76 * f * t) * np.exp(-t * 6)
    w += 0.1 * np.sin(2 * np.pi * 5.4 * f * t) * np.exp(-t * 10)
    return w * env


def boom(d=2.2):
    n = int(d * SR)
    t = np.arange(n) / SR
    f = 38 + 30 * np.exp(-t * 8)
    ph = 2 * np.pi * np.cumsum(f) / SR
    return np.sin(ph) * np.exp(-t * 2.2) * np.minimum(1, t / 0.004)


def riser(d=1.8):
    n = int(d * SR)
    t = np.arange(n) / SR
    x = noise_band(n, 2400, 0.6, 5)
    k = t / d
    return x * k**2.2 * np.clip((d - t) / 0.03, 0, 1)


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
    beat = 60.0 / float(cues.get("bpm", 120))
    bar = 4 * beat
    m0, m1 = cues["montage"]
    t0, t1 = cues["trust"]
    end = float(cues["end"])
    rng = np.random.default_rng(2026)
    mix = pad(dur, bar, end, rng)
    n = mix.shape[0]
    t = np.arange(n) / SR

    # plucks: a note each half bar during the idea (from the second bar), eighths through the montage and trust,
    # quarters under the end card
    step = beat / 2
    j = 0
    while j * step < dur - 1.0:
        x = j * step
        if x >= bar:
            every = 4 if x < m0 else (1 if x < t0 else (2 if x < end else 2))
            if j % every == 0 and (x < end + 2 * bar):
                chord = chord_at(x, bar, end)
                m = chord[ARP[j % len(ARP)]] + 12
                g = 0.055 if j % 2 == 0 else 0.04
                if x < m0:
                    g = 0.05
                add(mix, pluck(hz(m)), x, g, 0.5 + 0.22 * np.sin(j * 0.9))
        j += 1

    # the montage's pulse: a felt kick on every beat, a shaker on the off-beats (and lighter on the beats)
    k = kick()
    b = 0
    while m0 + b * beat < t0 - 0.01:
        x = m0 + b * beat
        add(mix, k, x, 0.32 if b % 4 == 0 else 0.24)
        add(mix, shaker(b), x + beat / 2, 0.05, 0.62)
        add(mix, shaker(b + 999), x, 0.025, 0.38)
        b += 1
    # trust: the kick on the first beat of each bar only
    x = t0
    while x < end - 0.01:
        add(mix, k, x, 0.2)
        x += bar

    for i, x in enumerate(cues.get("ticks", [])):
        add(mix, bell(hz(BELLS[i % len(BELLS)])), x, 0.08, 0.35 + 0.3 * ((i * 0.37) % 1))
    for i, x in enumerate(cues.get("pops", [])):
        add(mix, bell(hz(BELLS[(i * 2) % len(BELLS)]), 1.2), x, 0.07, 0.3 + 0.4 * ((i * 0.53) % 1))
    for x in cues.get("hits", []):
        add(mix, riser(), x - 1.8, 0.07)
        add(mix, boom(), x, 0.42)
        for q, m in enumerate((74, 78, 81, 86)):  # D5 F#5 A5 D6: the chord opens on the hit
            add(mix, bell(hz(m), 2.4), x + 0.02 * q, 0.045)

    # dynamics: the idea a little lower, the montage full, trust -1.5 dB, the end card -2.5 dB before the fade
    g = np.full(n, 10 ** (-2.5 / 20))
    g += (1 - g) * np.clip((t - (m0 - 0.4)) / 0.4, 0, 1)
    g += (10 ** (-1.5 / 20) - g) * np.clip((t - t0) / 0.6, 0, 1)
    g += (10 ** (-2.5 / 20) - g) * np.clip((t - end - 0.4) / 1.2, 0, 1)
    mix *= g[:, None]
    mix *= np.clip(t / 0.6, 0, 1)[:, None] * np.clip((dur - t) / 2.5, 0, 1)[:, None] ** 1.3
    mix /= np.max(np.abs(mix)) + 1e-9
    mix *= 0.7
    with tempfile.TemporaryDirectory() as tmp:
        raw = os.path.join(tmp, "raw.wav")
        write_wav(raw, mix)
        # two passes: measure, then a linear gain to exactly -16 LUFS (one pass of loudnorm lands within about 1 LU)
        target = "I=-16:TP=-1.5:LRA=11"
        probe = subprocess.run(
            ["ffmpeg", "-hide_banner", "-i", raw, "-af", f"loudnorm={target}:print_format=json", "-f", "null", "-"],
            check=True, capture_output=True, text=True,
        )  # fmt: skip
        log = probe.stderr
        m = json.loads(log[log.rindex("{") : log.rindex("}") + 1])
        af = (f"loudnorm={target}:linear=true:measured_I={m['input_i']}:measured_TP={m['input_tp']}"
              f":measured_LRA={m['input_lra']}:measured_thresh={m['input_thresh']}:offset={m['target_offset']}")
        subprocess.run(
            ["ffmpeg", "-y", "-loglevel", "error", "-i", raw, "-af", af, "-ar", str(SR), "-c:a", "pcm_s24le", out],
            check=True,
        )  # fmt: skip
    print(out, f"{dur:.2f} s")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
