#!/usr/bin/env python3
"""Render a Smoothie comp to MP4: frame-by-frame seek, sub-frame motion blur, ffmpeg encode.

    python3 scripts/render.py comp.html -o out/film.mp4                  # draft: 1080p30
    python3 scripts/render.py comp.html -o out/film.mp4 --audio mix.wav
    python3 scripts/render.py comp.html -o out/film_4k.mp4 --preset final  # 2160p60, more blur samples
    python3 scripts/render.py comp.html -o out/film.mp4 --remux-audio new_mix.wav   # swap audio only

Frames go to a hidden folder next to the output (.<name>.frames/). Re-running with the
same settings resumes: frames already on disk are kept. Use --fresh to start over.
Writes <output>.render.json with timing and per-frame blur samples / on-screen travel.
"""
import argparse
import io
import json
import math
import multiprocessing as mp
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import chromium  # noqa: E402

PRESETS = {
    "draft": dict(height=1080, fps=30, smin=1, smax=4, crf=20, x264="veryfast", px_per_sample=14.0),
    "final": dict(height=2160, fps=60, smin=2, smax=12, crf=14, x264="slow", px_per_sample=8.0),
}


def srgb_to_linear_lut():
    import numpy as np
    c = np.arange(256, dtype=np.float64) / 255.0
    lin = np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)
    return lin.astype(np.float32)


def linear_to_srgb(x):
    import numpy as np
    x = np.clip(x, 0.0, 1.0)
    s = np.where(x <= 0.0031308, x * 12.92, 1.055 * np.power(x, 1 / 2.4) - 0.055)
    return np.clip(np.round(s * 255.0), 0, 255).astype(np.uint8)


def worker(job):
    """Render every frame index in job['frames'] that is not on disk yet."""
    import numpy as np
    from PIL import Image
    from playwright.sync_api import sync_playwright

    lut = srgb_to_linear_lut()
    fdir = Path(job["dir"])
    log = open(fdir / ("samples-%d.jsonl" % job["wid"]), "a")
    fps, shutter = job["fps"], job["shutter"]
    done = 0
    with sync_playwright() as pw:
        browser = chromium.launch(pw)
        page, meta = chromium.open_comp(browser, job["comp"], scale=job["scale"])
        dur = float(meta["duration"])
        for i in job["frames"]:
            target = fdir / ("f%05d.png" % i)
            if target.exists():
                continue
            t = i / float(fps)
            half = shutter / fps / 2.0
            travel = 0.0
            if job["smax"] > 1:
                try:
                    travel = float(page.evaluate("([a,b]) => window.smoothie.travel(a,b)", [max(0, t - half), min(dur, t + half)]))
                except Exception:
                    travel = 0.0
            travel_out = travel * job["scale"]
            n = int(min(job["smax"], max(job["smin"], math.ceil(travel_out / job["pps"]))))
            acc = None
            for j in range(n):
                st = t if n == 1 else t + ((j + 0.5) / n - 0.5) * shutter / fps
                st = min(max(st, 0.0), dur - 1e-4)
                chromium.seek(page, st)
                png = page.screenshot(type="png")
                arr = np.asarray(Image.open(io.BytesIO(png)).convert("RGB"))
                lin = lut[arr]
                acc = lin if acc is None else acc + lin
            img = Image.fromarray(linear_to_srgb(acc / n) if n > 1 else arr)
            tmp = fdir / ("f%05d.tmp.png" % i)
            img.save(tmp, compress_level=1)
            os.replace(tmp, target)
            log.write(json.dumps({"f": i, "n": n, "travel": round(travel_out, 2)}) + "\n")
            log.flush()
            done += 1
            if done % 30 == 0:
                print("  worker %d: %d frames" % (job["wid"], done), flush=True)
        errs = list(page.smoothie_errors)
        browser.close()
    log.close()
    return {"wid": job["wid"], "rendered": done, "errors": errs}


def run(cmd):
    p = subprocess.run(cmd, capture_output=True, text=True)
    if p.returncode != 0:
        sys.stderr.write(p.stderr[-3000:])
        raise SystemExit("ffmpeg failed: " + " ".join(cmd[:6]) + " ...")


def mux_audio(video, audio, out):
    tmp = str(out) + ".tmp.mp4"
    run(["ffmpeg", "-y", "-v", "error", "-i", str(video), "-i", str(audio), "-map", "0:v:0", "-map", "1:a:0",
         "-c:v", "copy", "-af", "apad", "-shortest", "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", tmp])
    os.replace(tmp, out)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("comp")
    ap.add_argument("-o", "--out", required=True)
    ap.add_argument("--preset", choices=sorted(PRESETS), default="draft")
    ap.add_argument("--height", type=int, help="output height (width follows the comp aspect)")
    ap.add_argument("--fps", type=float)
    ap.add_argument("--samples-min", type=int)
    ap.add_argument("--samples-max", type=int, help="1 = no motion blur")
    ap.add_argument("--px-per-sample", type=float, help="one extra sub-frame per this many px of travel")
    ap.add_argument("--shutter", type=float, default=0.5, help="fraction of a frame the shutter is open (0.5 = 180 deg)")
    ap.add_argument("--workers", type=int, default=max(1, min(6, (os.cpu_count() or 2) // 2)))
    ap.add_argument("--audio", help="WAV/AAC to mux")
    ap.add_argument("--remux-audio", metavar="AUDIO", help="only replace the audio of an existing --out video")
    ap.add_argument("--frames", type=int, nargs=2, metavar=("FIRST", "LAST"), help="render only this frame range (testing)")
    ap.add_argument("--fresh", action="store_true", help="discard frames from an earlier run")
    ap.add_argument("--keep-frames", action="store_true")
    a = ap.parse_args()

    out = Path(a.out).resolve()
    if a.remux_audio:
        if not out.exists():
            raise SystemExit("no video at %s to remux" % out)
        mux_audio(out, a.remux_audio, out)
        print("audio replaced in", out)
        return

    p = dict(PRESETS[a.preset])
    for k, v in [("height", a.height), ("fps", a.fps), ("smin", a.samples_min), ("smax", a.samples_max), ("px_per_sample", a.px_per_sample)]:
        if v is not None:
            p[k] = v
    p["smin"] = max(1, min(p["smin"], p["smax"]))

    from playwright.sync_api import sync_playwright
    with sync_playwright() as pw:
        b = chromium.launch(pw)
        page, meta = chromium.open_comp(b, a.comp)
        b.close()
    fps = float(p["fps"])
    scale = p["height"] / float(meta["height"])
    out_w = int(round(meta["width"] * scale)) // 2 * 2
    out_h = int(round(meta["height"] * scale)) // 2 * 2
    n_frames = int(round(float(meta["duration"]) * fps))
    frames = list(range(n_frames))
    if a.frames:
        frames = [f for f in frames if a.frames[0] <= f <= a.frames[1]]

    fdir = out.parent / (".%s.frames" % out.stem)
    sig = {"comp": str(Path(a.comp).resolve()), "w": out_w, "h": out_h, "fps": fps, "smin": p["smin"], "smax": p["smax"],
           "pps": p["px_per_sample"], "shutter": a.shutter, "comp_mtime": os.path.getmtime(a.comp)}
    sig_file = fdir / "settings.json"
    if fdir.exists() and (a.fresh or not sig_file.exists() or json.loads(sig_file.read_text()) != sig):
        if not a.fresh:
            print("settings or comp changed since the last run: starting fresh")
        shutil.rmtree(fdir)
    fdir.mkdir(parents=True, exist_ok=True)
    sig_file.write_text(json.dumps(sig, indent=1))
    have = sum(1 for f in frames if (fdir / ("f%05d.png" % f)).exists())
    print("render %s -> %s  %dx%d @%gfps  %d frames (%d on disk)  blur %d..%d  workers %d" % (
        a.comp, out, out_w, out_h, fps, len(frames), have, p["smin"], p["smax"], a.workers))

    t0 = time.time()
    nw = max(1, min(a.workers, len(frames)))
    jobs = [dict(wid=k, frames=frames[k::nw], dir=str(fdir), comp=str(Path(a.comp).resolve()), scale=scale, fps=fps,
                 shutter=a.shutter, smin=p["smin"], smax=p["smax"], pps=p["px_per_sample"]) for k in range(nw)]
    ctx = mp.get_context("spawn")
    with ctx.Pool(nw) as pool:
        results = pool.map(worker, jobs)
    t_frames = time.time() - t0
    errors = sorted(set(e for r in results for e in r["errors"]))
    for e in errors:
        print("page error:", e)

    # per-frame log (latest entry wins on resume)
    per = {}
    for f in fdir.glob("samples-*.jsonl"):
        for ln in f.read_text().splitlines():
            if ln.strip():
                d = json.loads(ln)
                per[d["f"]] = d

    t1 = time.time()
    first = frames[0]
    silent = out.with_suffix(".video.mp4") if a.audio else out
    run(["ffmpeg", "-y", "-v", "error", "-framerate", "%g" % fps, "-start_number", str(first), "-i", str(fdir / "f%05d.png"),
         "-frames:v", str(len(frames)), "-vf", "scale=out_color_matrix=bt709:out_range=tv,format=yuv420p",
         "-c:v", "libx264", "-preset", p["x264"], "-crf", str(p["crf"]),
         "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709",
         "-movflags", "+faststart", str(silent)])
    if a.audio:
        mux_audio(silent, a.audio, out)
        silent.unlink()
    t_enc = time.time() - t1

    samples = [per.get(f, {}).get("n") for f in frames]
    hist = {}
    for s in samples:
        hist[str(s)] = hist.get(str(s), 0) + 1
    report = {
        "comp": str(Path(a.comp).resolve()), "output": str(out), "preset": a.preset, "width": out_w, "height": out_h,
        "fps": fps, "frames": len(frames), "first_frame": first, "duration": float(meta["duration"]),
        "shutter": a.shutter, "samples_hist": hist, "samples": samples,
        "travel_px": [per.get(f, {}).get("travel") for f in frames],
        "seconds_frames": round(t_frames, 1), "seconds_encode": round(t_enc, 1), "seconds_total": round(time.time() - t0, 1),
        "workers": nw, "audio": a.audio, "page_errors": errors,
        "bytes": out.stat().st_size,
    }
    rep = Path(str(out) + ".render.json")
    rep.write_text(json.dumps(report, indent=1))
    if not a.keep_frames and not a.frames:
        shutil.rmtree(fdir)
    print("done in %.1fs (frames %.1fs, encode %.1fs)  %s  %.1f MB  report %s" % (
        report["seconds_total"], t_frames, t_enc, out.name, report["bytes"] / 1e6, rep.name))


if __name__ == "__main__":
    main()
