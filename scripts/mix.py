#!/usr/bin/env python3
"""Mix a film's sound from the page's event table.

    python3 scripts/mix.py --cues out/cues.json --sounds sounds/ -o out/mix.wav
    python3 scripts/mix.py --cues out/cues.json --sounds sounds/ --music bed.wav --voice vo.wav -o out/mix.wav

--sounds holds one folder per cue kind with recorded takes (sounds/tick/*.wav, sounds/press/*.wav ...).
A file sounds/<kind>.wav or sounds/<kind>_*.wav also counts as a take for <kind>.

Per cue: pick a take (never the same one twice in a row), small pitch/level variation from a
fixed seed, velocity -> level, constant-power pan. All effects share ONE room reverb.
Music ducks under voice (deep) and under hits (short, shallow).
Master: loudness to --lufs (default -16) and a look-ahead peak limiter to --ceiling (default -3 dBFS).
With --voice (or --no-boost) the master gain may only go DOWN: the voice-over's level is never
raised and the limiter never adds make-up gain.
"""
import argparse
import json
import math
import sys
import zlib
from pathlib import Path

import numpy as np
import soundfile as sf
from scipy.ndimage import minimum_filter1d, uniform_filter1d
from scipy.signal import butter, fftconvolve, resample_poly, sosfilt

SR = 48000
AUDIO_EXT = {".wav", ".aif", ".aiff", ".flac", ".ogg", ".mp3"}


def load(path):
    x, sr = sf.read(str(path), always_2d=True, dtype="float32")
    if x.shape[1] == 1:
        x = np.repeat(x, 2, axis=1)
    x = x[:, :2]
    if sr != SR:
        g = math.gcd(int(sr), SR)
        x = resample_poly(x, SR // g, int(sr) // g, axis=0).astype(np.float32)
    return x


def db(x):
    return 20 * math.log10(max(x, 1e-12))


def loudness(x):
    """Integrated LUFS (pyloudnorm if present, otherwise a gated K-weighting approximation)."""
    try:
        import pyloudnorm
        return float(pyloudnorm.Meter(SR).integrated_loudness(x.astype(np.float64)))
    except ImportError:
        pass
    # K-weighting approximation: high shelf + high pass, 400 ms blocks, -70 abs / -10 rel gates
    sos_hp = butter(2, 60, "highpass", fs=SR, output="sos")
    y = sosfilt(sos_hp, x, axis=0)
    sos_sh = butter(1, 1500, "highpass", fs=SR, output="sos")
    y = y + 0.58 * sosfilt(sos_sh, y, axis=0)
    blk, hop = int(0.4 * SR), int(0.1 * SR)
    ms = np.array([np.mean(np.sum(y[i:i + blk] ** 2, axis=1)) for i in range(0, max(1, len(y) - blk), hop)])
    lk = -0.691 + 10 * np.log10(ms + 1e-12)
    ms = ms[lk > -70]
    if not len(ms):
        return -120.0
    rel = -0.691 + 10 * np.log10(ms.mean()) - 10
    ms = ms[-0.691 + 10 * np.log10(ms) > rel]
    return float(-0.691 + 10 * np.log10(ms.mean()))


def true_peak(x):
    return float(np.max(np.abs(resample_poly(x, 4, 1, axis=0)))) if len(x) else 0.0


def find_takes(root):
    takes = {}
    root = Path(root)
    for p in sorted(root.rglob("*")):
        if p.suffix.lower() not in AUDIO_EXT or not p.is_file():
            continue
        if p.parent != root:
            kind = p.relative_to(root).parts[0]
        else:
            kind = p.stem.split("_")[0]
        takes.setdefault(kind, []).append(p)
    return takes


def room_ir(seconds=1.4, rt60=1.0, seed=11):
    """One synthetic small-room impulse: decorrelated decaying noise, darker over time."""
    rng = np.random.default_rng(seed)
    n = int(seconds * SR)
    t = np.arange(n) / SR
    env = np.exp(-6.91 * t / rt60)
    ir = rng.standard_normal((n, 2)) * env[:, None]
    sos = butter(2, 5000, "lowpass", fs=SR, output="sos")
    dark = sosfilt(sos, ir, axis=0)
    mixk = np.clip(t / seconds * 2, 0, 1)[:, None]
    ir = ir * (1 - mixk) + dark * mixk
    ir[: int(0.012 * SR)] = 0  # pre-delay
    ir /= np.sqrt(np.sum(ir ** 2, axis=0, keepdims=True))
    return ir.astype(np.float32)


def follower(key, attack, release):
    """Peak envelope follower on a mono key (0..1 gate-like values)."""
    a = math.exp(-1.0 / (attack * SR))
    r = math.exp(-1.0 / (release * SR))
    out = np.empty_like(key)
    e = 0.0
    for i, v in enumerate(key):
        c = a if v > e else r
        e = c * e + (1 - c) * v
        out[i] = e
    return out


def limiter(x, ceiling_lin, look_ms=5.0, release_ms=120.0):
    """Look-ahead peak limiter that only ever reduces gain. Returns (y, max_reduction_db)."""
    peak = np.max(np.abs(x), axis=1)
    req = np.minimum(1.0, ceiling_lin / np.maximum(peak, 1e-12))
    if req.min() >= 1.0:
        return x, 0.0
    L = max(2, int(look_ms * SR / 1000))
    m = minimum_filter1d(req, size=2 * L + 1, mode="nearest")
    s = uniform_filter1d(m, size=L + 1, mode="nearest")
    s = np.minimum(s, m)
    rel = 1 - math.exp(-1.0 / (release_ms * SR / 1000))
    g = np.empty_like(s)
    cur = 1.0
    for i, v in enumerate(s):
        cur = v if v < cur else cur + (v - cur) * rel
        g[i] = cur
    y = x * g[:, None]
    return y, -db(float(g.min()))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--cues", required=True)
    ap.add_argument("--sounds", required=True)
    ap.add_argument("--music")
    ap.add_argument("--voice")
    ap.add_argument("--voice-offset", type=float, default=0.0)
    ap.add_argument("--duration", type=float)
    ap.add_argument("-o", "--out", default="mix.wav")
    ap.add_argument("--lufs", type=float, default=-16.0)
    ap.add_argument("--ceiling", type=float, default=-3.0, help="sample-peak ceiling in dBFS")
    ap.add_argument("--codec-headroom", type=float, default=0.7, help="dB kept below --ceiling for AAC overshoot")
    ap.add_argument("--music-rel", type=float, default=-4.0, help="music loudness relative to --lufs before ducking")
    ap.add_argument("--duck-voice", type=float, default=10.0, help="dB of music reduction under voice")
    ap.add_argument("--duck-hits", type=float, default=4.0, help="dB of music reduction under a full-velocity hit")
    ap.add_argument("--reverb", type=float, default=0.22, help="room send level")
    ap.add_argument("--pitch-var", type=float, default=0.6, help="semitones of random pitch spread per cue")
    ap.add_argument("--gain-var", type=float, default=1.5, help="dB of random level spread per cue")
    ap.add_argument("--fx-db", type=float, default=-6.0, help="effects bus trim")
    ap.add_argument("--no-boost", action="store_true", help="master gain may only go down (implied by --voice)")
    ap.add_argument("--seed", type=int, default=1)
    a = ap.parse_args()

    data = json.loads(Path(a.cues).read_text())
    cues = sorted(data["cues"] if isinstance(data, dict) else data, key=lambda c: c["t"])
    dur = a.duration or (data.get("duration") if isinstance(data, dict) else None) or (cues[-1]["t"] + 2 if cues else 5)
    N = int(round(dur * SR))
    takes = find_takes(a.sounds)
    cache = {}
    fx = np.zeros((N + SR * 3, 2), np.float32)
    last_take = {}
    missing = {}
    rng = np.random.default_rng(a.seed)
    placed = 0
    hit_env = np.zeros(N + SR * 3, np.float32)
    for c in cues:
        kind = c["kind"]
        pool = takes.get(kind)
        if not pool:
            missing[kind] = missing.get(kind, 0) + 1
            continue
        # deterministic per-cue stream so adding a cue elsewhere does not reshuffle this one
        r = np.random.default_rng([a.seed, zlib.crc32(kind.encode()), int(round(c["t"] * 1000))])
        idx = int(r.integers(len(pool)))
        if len(pool) > 1 and idx == last_take.get(kind):
            idx = (idx + 1 + int(r.integers(len(pool) - 1))) % len(pool)
        if "take" in c:
            idx = int(c["take"]) % len(pool)
        last_take[kind] = idx
        path = pool[idx]
        if path not in cache:
            cache[path] = load(path)
        x = cache[path]
        semis = float(r.uniform(-0.5, 0.5)) * a.pitch_var + float(c.get("pitch", 0))
        if abs(semis) > 1e-3:
            f = 2 ** (semis / 12.0)
            pos = np.arange(0, len(x) - 1, f)
            x = np.stack([np.interp(pos, np.arange(len(x)), x[:, ch]) for ch in range(2)], axis=1).astype(np.float32)
        vel = float(np.clip(c.get("vel", 0.8), 0, 1))
        gain_db = a.fx_db + 20 * math.log10(max(vel, 1e-3)) * 0.75 + float(r.uniform(-1, 1)) * a.gain_var + float(c.get("gain", 0))
        mono = x.mean(axis=1)
        pan = float(np.clip(c.get("pan", 0), -1, 1))
        th = (pan + 1) * math.pi / 4
        g = 10 ** (gain_db / 20)
        st = int(round(c["t"] * SR))
        if st >= len(fx):
            continue
        n = min(len(mono), len(fx) - st)
        fx[st:st + n, 0] += mono[:n] * g * math.cos(th) * math.sqrt(2)
        fx[st:st + n, 1] += mono[:n] * g * math.sin(th) * math.sqrt(2)
        hit_env[st:st + int(0.06 * SR)] = np.maximum(hit_env[st:st + int(0.06 * SR)], vel)
        placed += 1

    ir = room_ir(seed=a.seed + 10)
    wet = np.stack([fftconvolve(fx[:, ch], ir[:, ch])[: len(fx)] for ch in range(2)], axis=1).astype(np.float32)
    bus = fx + wet * a.reverb
    bus = bus[:N]

    voice = None
    if a.voice:
        v = load(a.voice)
        voice = np.zeros((N, 2), np.float32)
        st = int(round(a.voice_offset * SR))
        n = max(0, min(len(v), N - st))
        voice[st:st + n] = v[:n]
        vwet = np.stack([fftconvolve(voice[:, ch], ir[:, ch])[:N] for ch in range(2)], axis=1)
        voice = voice + vwet * (a.reverb * 0.15)

    music = None
    duck_db = np.zeros(N, np.float32)
    if a.music:
        m = load(a.music)
        if len(m) < N:  # loop with a short crossfade
            xf = int(0.5 * SR)
            out = m.copy()
            while len(out) < N:
                ramp = np.linspace(0, 1, xf, dtype=np.float32)[:, None]
                out[-xf:] = out[-xf:] * (1 - ramp) + m[:xf] * ramp
                out = np.concatenate([out, m[xf:]])
            m = out
        m = m[:N].copy()
        fi, fo = int(0.03 * SR), int(min(1.5, dur / 4) * SR)
        m[:fi] *= np.linspace(0, 1, fi)[:, None]
        m[-fo:] *= np.linspace(1, 0, fo)[:, None] ** 2
        ml = loudness(m)
        if ml > -70:
            m *= 10 ** ((a.lufs + a.music_rel - ml) / 20)
        # duck under hits: short shallow dips shaped by velocity
        hk = follower(hit_env[:N], 0.01, 0.35)
        duck_db -= a.duck_hits * np.clip(hk, 0, 1)
        if voice is not None:
            blk = int(0.02 * SR)
            mono = np.abs(voice.mean(axis=1))
            rms = np.sqrt(uniform_filter1d(mono ** 2, size=blk))
            active = (20 * np.log10(rms + 1e-9) > -45).astype(np.float32)
            gate = follower(active, 0.06, 0.4)
            duck_db = np.minimum(duck_db, -a.duck_voice * gate)
        music = m * (10 ** (duck_db / 20))[:, None]

    mix = bus.copy()
    if music is not None:
        mix += music
    if voice is not None:
        mix += voice

    pre_lufs = loudness(mix)
    gain = a.lufs - pre_lufs if pre_lufs > -70 else 0.0
    no_boost = a.no_boost or voice is not None
    if no_boost:
        gain = min(gain, 0.0)
    mix *= 10 ** (gain / 20)
    # aim below the ceiling: lossy encoders (AAC) overshoot sample peaks by a few tenths of a dB
    aim = a.ceiling - a.codec_headroom
    mix, gr = limiter(mix, 10 ** (aim / 20))
    tp = true_peak(mix)
    if db(tp) > aim:  # inter-sample overs: pull the whole thing down a hair (never up)
        mix *= 10 ** ((aim - db(tp)) / 20)
    post_lufs = loudness(mix)
    peak = float(np.max(np.abs(mix)))

    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    sf.write(str(out), mix, SR, subtype="PCM_24")
    rep = {
        "output": str(out), "duration": round(dur, 3), "cues": len(cues), "placed": placed, "missing_kinds": missing,
        "takes": {k: len(v) for k, v in takes.items()}, "music": a.music, "voice": a.voice,
        "pre_master_lufs": round(pre_lufs, 2), "master_gain_db": round(gain, 2), "no_boost": no_boost,
        "limiter_max_reduction_db": round(gr, 2), "lufs": round(post_lufs, 2),
        "sample_peak_dbfs": round(db(peak), 2), "true_peak_dbfs": round(db(true_peak(mix)), 2),
    }
    Path(str(out) + ".mix.json").write_text(json.dumps(rep, indent=1))
    print("wrote %s  %.2fs  %d/%d cues  LUFS %.1f  peak %.1f dBFS (true %.1f)  master %+.1f dB  limiter -%.1f dB" % (
        out, dur, placed, len(cues), post_lufs, rep["sample_peak_dbfs"], rep["true_peak_dbfs"], gain, gr))
    if missing:
        print("no takes for:", ", ".join("%s (%d cues)" % kv for kv in sorted(missing.items())))
    if gr > 6:
        print("warning: limiter reduced %.1f dB — effects too hot or music too quiet; lower --fx-db or raise --music-rel" % gr)
    if no_boost and post_lufs < a.lufs - 2:
        print("note: master is %.1f LUFS; gain was not raised because the voice-over must not be boosted" % post_lufs)


if __name__ == "__main__":
    main()
