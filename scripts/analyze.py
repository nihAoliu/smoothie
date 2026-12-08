#!/usr/bin/env python3
"""Measure a reference (or your own render) before judging it.

    python3 scripts/analyze.py reference.mp4 -o ref/            # JSON + energy text + contact sheet
    python3 scripts/analyze.py out/film.mp4 -o out/film_analysis/

Reports: hard cuts, shot lengths and their coefficient of variation, motion beats (moves separated
by cuts or by still holds), share of near-still frames, bursts (>=3 cuts inside 1.5 s), an energy
timeline, and whether moves snap (peak early, long settle) or glide (symmetric).
The functions here are also used by check.py.
"""
import argparse
import json
import subprocess
import sys
from pathlib import Path

import numpy as np

STILL = 0.002       # share of the picture that changed visibly (> PIX_DELTA) below which a frame is near-still
PIX_DELTA = 0.03    # luma change (0..1) that counts as a visible change for one pixel
CUT_MIN = 0.09      # a cut is an isolated spike of mean abs luma change at least this big
BUCKET = 0.25       # seconds per energy-timeline bucket


def probe(video):
    out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                          "stream=width,height,r_frame_rate,nb_frames:format=duration", "-of", "json", str(video)],
                         capture_output=True, text=True, check=True).stdout
    d = json.loads(out)
    s = d["streams"][0]
    num, den = s["r_frame_rate"].split("/")
    return {"width": int(s["width"]), "height": int(s["height"]), "fps": float(num) / float(den),
            "duration": float(d["format"]["duration"])}


def gray_frames(video, w=192):
    info = probe(video)
    h = int(round(info["height"] * w / float(info["width"]) / 2)) * 2
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(video), "-vf", "scale=%d:%d:flags=area" % (w, h),
                          "-f", "rawvideo", "-pix_fmt", "gray", "-"], capture_output=True, check=True).stdout
    arr = np.frombuffer(raw, np.uint8)
    n = len(arr) // (w * h)
    return arr[: n * w * h].reshape(n, h, w).astype(np.float32) / 255.0, info


def runs(mask):
    """[(start, end_exclusive)] of True runs."""
    out, start = [], None
    for i, v in enumerate(mask):
        if v and start is None:
            start = i
        elif not v and start is not None:
            out.append((start, i))
            start = None
    if start is not None:
        out.append((start, len(mask)))
    return out


def cv(xs):
    xs = np.asarray(xs, float)
    return float(xs.std() / xs.mean()) if len(xs) > 1 and xs.mean() > 0 else 0.0


def measure(video):
    frames, info = gray_frames(video)
    fps = info["fps"]
    n = len(frames)
    diff = np.zeros(n, np.float32)   # mean abs change (for cuts)
    area = np.zeros(n, np.float32)   # changed-area share (for motion energy): small UI moves on a big
    for i in range(1, n):            # quiet ground would vanish in a plain mean
        d = np.abs(frames[i] - frames[i - 1])
        diff[i] = d.mean()
        area[i] = (d > PIX_DELTA).mean()
    # hard cuts: isolated spikes
    cuts = []
    for i in range(1, n):
        nb = max(diff[i - 1] if i > 1 else 0, diff[i + 1] if i + 1 < n else 0)
        if diff[i] > CUT_MIN and diff[i] > 3.0 * nb:
            cuts.append(i)
    smooth = np.convolve(area, np.ones(3) / 3, mode="same")
    still = smooth < STILL
    for c in cuts:  # a cut frame is not "motion"
        still[c] = smooth[max(0, c - 1)] < STILL
    still_share = float(still[1:].mean()) if n > 1 else 1.0

    # shots
    bounds = [0] + cuts + [n]
    shot_len = [(bounds[k + 1] - bounds[k]) / fps for k in range(len(bounds) - 1)]

    # beats: a new beat starts at each cut and at each move that begins after a hold >= 0.15 s
    min_hold = max(2, int(round(0.15 * fps)))
    starts = set([0] + cuts)
    for s, e in runs(still):
        if e - s >= min_hold and e < n:
            starts.add(e)
    starts = sorted(x for x in starts if x < n)
    beat_bounds = starts + [n]
    beats = [(beat_bounds[k], beat_bounds[k + 1]) for k in range(len(beat_bounds) - 1)]
    beats = [b for b in beats if b[1] - b[0] >= 2]
    beat_len = [(e - s) / fps for s, e in beats]

    # moves: active runs (ignoring cut spikes) and where in each run the energy peaks
    active = ~still
    peaks = []
    for s, e in runs(active):
        if e - s < 4:
            continue
        seg = smooth[s:e]
        peaks.append({"t": round(s / fps, 2), "dur": round((e - s) / fps, 2),
                      "peak_at": round(float(np.argmax(seg)) / max(1, len(seg) - 1), 2),
                      "peakiness": round(float(seg.max() / max(seg.mean(), 1e-6)), 2)})
    snap = float(np.mean([p["peak_at"] < 0.35 for p in peaks])) if peaks else 0.0

    # bursts: >= 3 cuts within 1.5 s
    bursts = []
    ct = [c / fps for c in cuts]
    i = 0
    while i < len(ct):
        j = i
        while j + 1 < len(ct) and ct[j + 1] - ct[i] <= 1.5:
            j += 1
        if j - i + 1 >= 3:
            bursts.append([round(ct[i], 2), round(ct[j], 2), j - i + 1])
            i = j + 1
        else:
            i += 1

    nb = int(np.ceil(n / fps / BUCKET))
    energy = []
    for b in range(nb):
        a0, a1 = int(b * BUCKET * fps), int((b + 1) * BUCKET * fps)
        energy.append(round(float(area[a0:a1].mean()) if a1 > a0 else 0.0, 5))
    holds = [(e - s) / fps for s, e in runs(still) if e - s >= min_hold]

    return {
        "video": str(video), "fps": fps, "duration": round(n / fps, 3), "frames": n,
        "width": info["width"], "height": info["height"],
        "cuts": [round(c / fps, 3) for c in cuts], "shot_lengths": [round(x, 3) for x in shot_len],
        "shot_cv": round(cv(shot_len), 3),
        "beats": [[round(s / fps, 3), round(e / fps, 3)] for s, e in beats],
        "beat_lengths": [round(x, 3) for x in beat_len], "beat_cv": round(cv(beat_len), 3),
        "beat_ratio": round(max(beat_len) / min(beat_len), 2) if beat_len else 0,
        "still_share": round(still_share, 3), "longest_hold": round(max(holds), 2) if holds else 0.0,
        "holds": len(holds), "bursts": bursts, "moves": peaks, "snap_share": round(snap, 2),
        "style": "snap" if snap >= 0.6 else ("glide" if snap <= 0.3 else "mixed"),
        "energy_bucket_s": BUCKET, "energy": energy,
        "_diff": area, "_still": still,
    }


def energy_text(m, width=48):
    e = np.asarray(m["energy"])
    top = max(float(e.max()), 1e-6)
    lines = []
    cutset = [int(c / BUCKET) for c in m["cuts"]]
    for i, v in enumerate(e):
        bar = "#" * int(round(v / top * width))
        mark = " CUT" if i in cutset else ""
        lines.append("%6.2fs |%-*s|%s" % (i * BUCKET, width, bar if v >= STILL else (bar or "."), mark))
    return "\n".join(lines)


def contact_sheet(video, times, out, tile=360, cols=6):
    from PIL import Image, ImageDraw
    import io
    ims = []
    for t in times:
        png = subprocess.run(["ffmpeg", "-v", "error", "-ss", "%.3f" % t, "-i", str(video), "-frames:v", "1",
                              "-vf", "scale=%d:-2" % tile, "-f", "image2pipe", "-vcodec", "png", "-"],
                             capture_output=True).stdout
        if png:
            ims.append((t, Image.open(io.BytesIO(png)).convert("RGB")))
    if not ims:
        return
    th = ims[0][1].size[1]
    cols = min(cols, len(ims))
    rows = (len(ims) + cols - 1) // cols
    sheet = Image.new("RGB", (cols * (tile + 6) + 6, rows * (th + 24) + 6), (20, 20, 20))
    d = ImageDraw.Draw(sheet)
    for k, (t, im) in enumerate(ims):
        r, c = divmod(k, cols)
        x, y = 6 + c * (tile + 6), 6 + r * (th + 24)
        sheet.paste(im, (x, y + 18))
        d.text((x, y + 2), "%.2fs" % t, fill=(220, 220, 220))
    sheet.save(out)


def public(m):
    return {k: v for k, v in m.items() if not k.startswith("_")}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("video")
    ap.add_argument("-o", "--outdir", default=None)
    a = ap.parse_args()
    m = measure(a.video)
    outdir = Path(a.outdir or (Path(a.video).stem + "_analysis"))
    outdir.mkdir(parents=True, exist_ok=True)
    (outdir / "analysis.json").write_text(json.dumps(public(m), indent=1))
    txt = energy_text(m)
    (outdir / "energy.txt").write_text(txt + "\n")
    mids = [(s + e) / 2 for s, e in m["beats"]][:24] or [m["duration"] / 2]
    contact_sheet(a.video, mids, outdir / "beats.png")
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        fig, ax = plt.subplots(figsize=(10, 2.4), dpi=110)
        t = np.arange(len(m["_diff"])) / m["fps"]
        ax.fill_between(t, m["_diff"], color="#3a6ea5", lw=0)
        ax.axhline(STILL, color="#999", lw=0.6, ls="--")
        for c in m["cuts"]:
            ax.axvline(c, color="#c0392b", lw=0.8)
        ax.set_xlabel("seconds"); ax.set_ylabel("changed area / frame"); ax.set_xlim(0, t[-1] if len(t) else 1)
        fig.tight_layout(); fig.savefig(outdir / "energy.png"); plt.close(fig)
    except Exception:
        pass
    print(txt)
    print()
    print("duration %.2fs @ %.3gfps | cuts %d | shots cv %.2f | beats %d cv %.2f (longest/shortest %.1fx) | still %.0f%% | holds %d (longest %.2fs) | bursts %d | style %s" % (
        m["duration"], m["fps"], len(m["cuts"]), m["shot_cv"], len(m["beats"]), m["beat_cv"], m["beat_ratio"],
        m["still_share"] * 100, m["holds"], m["longest_hold"], len(m["bursts"]), m["style"]))
    print("wrote", outdir / "analysis.json")


if __name__ == "__main__":
    main()
