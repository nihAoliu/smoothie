#!/usr/bin/env python3
"""TEST ONLY: generate placeholder takes so the demo pipeline can be exercised end to end.

The method asks for recorded sounds and a real (royalty-free or supplied) music track. These
procedural takes exist only so mix.py has something per cue kind; replace sounds/ with real
recordings before using this for anything that will be shown.

    python3 make_test_takes.py        # writes sounds/<kind>/take_N.wav and sounds/music/bed.wav
"""
from pathlib import Path

import numpy as np
import soundfile as sf
from scipy.signal import butter, sosfilt

SR = 48000
HERE = Path(__file__).resolve().parent / "sounds"


def env(n, attack, decay):
    t = np.arange(n) / SR
    return np.minimum(1, t / max(attack, 1e-4)) * np.exp(-t / decay)


def band(x, lo, hi):
    return sosfilt(butter(2, [lo, hi], "bandpass", fs=SR, output="sos"), x)


def tick(rng):
    n = int(0.06 * SR)
    x = band(rng.standard_normal(n), 2500 + rng.uniform(-400, 400), 7000) * env(n, 0.0005, 0.008)
    x += 0.3 * np.sin(2 * np.pi * rng.uniform(1700, 2100) * np.arange(n) / SR) * env(n, 0.0005, 0.004)
    return x


def press(rng):
    n = int(0.25 * SR)
    t = np.arange(n) / SR
    f = 140 * np.exp(-t * 18) + 55
    x = np.sin(2 * np.pi * np.cumsum(f) / SR) * env(n, 0.001, 0.07)
    x += 0.5 * band(rng.standard_normal(n), 800, 4000) * env(n, 0.0005, 0.01)
    return x


def pop(rng):
    n = int(0.16 * SR)
    t = np.arange(n) / SR
    f0 = rng.uniform(620, 760)
    f = f0 * (1 + 0.8 * np.exp(-t * 60))
    return np.sin(2 * np.pi * np.cumsum(f) / SR) * env(n, 0.001, 0.035)


def swell(rng):
    n = int(0.7 * SR)
    t = np.arange(n) / SR
    x = band(rng.standard_normal(n), 300, 2500 + rng.uniform(-300, 300))
    shape = np.sin(np.pi * np.clip(t / 0.7, 0, 1)) ** 2
    return x * shape * 0.6


def seal(rng):
    n = int(1.4 * SR)
    t = np.arange(n) / SR
    base = rng.uniform(520, 540)
    x = sum(a * np.sin(2 * np.pi * base * r * t) * np.exp(-t * d) for a, r, d in [(1, 1, 3), (0.5, 2.01, 5), (0.3, 2.76, 7), (0.2, 4.07, 10)])
    x += 0.6 * np.sin(2 * np.pi * 70 * t) * np.exp(-t * 14)
    return x * env(n, 0.002, 10)


def music(rng, seconds=10.0):
    """Quiet pad bed: two slow chords, A major-ish, soft pulse."""
    n = int(seconds * SR)
    t = np.arange(n) / SR
    out = np.zeros((n, 2))
    chords = [[220, 277.2, 329.6, 440], [196, 246.9, 329.6, 392]]
    for ci, ch in enumerate(chords):
        seg = ((t // 2.5) % 2 == ci).astype(float)
        seg = np.convolve(seg, np.ones(4800) / 4800, mode="same")
        for k, f in enumerate(ch):
            det = 1 + 0.002 * (k - 1.5)
            out[:, 0] += seg * np.sin(2 * np.pi * f * det * t + k)
            out[:, 1] += seg * np.sin(2 * np.pi * f / det * t + 2 * k)
    pulse = 0.6 + 0.4 * np.cos(2 * np.pi * t * 2.0) ** 8
    out *= pulse[:, None]
    out = sosfilt(butter(2, 1800, "lowpass", fs=SR, output="sos"), out, axis=0)
    return out / np.max(np.abs(out)) * 0.5


def main():
    rng = np.random.default_rng(5)
    for name, fn in [("tick", tick), ("press", press), ("pop", pop), ("swell", swell), ("seal", seal)]:
        d = HERE / name
        d.mkdir(parents=True, exist_ok=True)
        for k in range(3):
            x = fn(rng)
            x = x / np.max(np.abs(x)) * 0.8
            sf.write(str(d / ("take_%d.wav" % (k + 1))), x.astype(np.float32), SR, subtype="PCM_16")
    m = HERE / "music"  # not a cue kind, so mix.py never places it as an effect
    m.mkdir(exist_ok=True)
    sf.write(str(m / "bed.wav"), music(rng).astype(np.float32), SR, subtype="PCM_16")
    print("wrote test takes to", HERE, "and music bed to", m)


if __name__ == "__main__":
    main()
