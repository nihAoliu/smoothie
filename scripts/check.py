#!/usr/bin/env python3
"""Verify a render before anyone sees it. Prints PASS / WARN / FAIL per leg and a verdict.

    python3 scripts/check.py out/film.mp4 --comp comp.html
    python3 scripts/check.py out/film.mp4 --comp comp.html --ref ref_analysis/analysis.json
    python3 scripts/check.py out/film.mp4 --comp comp.html --json out/check.json

Legs
  cadence   beat lengths vary (coefficient of variation, longest/shortest)   [vs reference if given]
  rest      share of near-still frames and at least one real hold            [vs reference if given]
  bursts    quick-cut bursts exist when the reference has them
  audio     track present, sample peak < -3 dBFS, no clipping, little dead air, loudness near -16 LUFS
  blur      every fast frame was rendered with sub-frame samples (needs <video>.render.json)
  framing   tracked boxes the page declares in meta.keep stay inside the frame (needs --comp)
  legible   key text (meta.read) is big enough and on screen long enough to read (needs --comp)
Exit code: 0 PASS (warnings allowed), 1 FAIL.
"""
import argparse
import json
import subprocess
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import analyze  # noqa: E402

RESULTS = []


def leg(name, status, msg):
    RESULTS.append({"leg": name, "status": status, "detail": msg})
    print("  %-8s %-4s  %s" % (name, status, msg))


def check_cadence(m, ref):
    cvv, ratio, nb = m["beat_cv"], m["beat_ratio"], len(m["beat_lengths"])
    base = "beats %d, cv %.2f, longest/shortest %.1fx, cuts %d" % (nb, cvv, ratio, len(m["cuts"]))
    if nb < 3:
        leg("cadence", "WARN", base + " — fewer than 3 beats detected; one unbroken move or one long hold")
        return
    if ref:
        rcv = ref.get("beat_cv", 0)
        tol = max(0.15, 0.35 * rcv)
        st = "PASS" if abs(cvv - rcv) <= tol else ("WARN" if abs(cvv - rcv) <= 2 * tol else "FAIL")
        leg("cadence", st, base + " | reference cv %.2f (tolerance ±%.2f)" % (rcv, tol))
        return
    if cvv >= 0.35 and ratio >= 4:
        st = "PASS"
    elif cvv >= 0.25 and ratio >= 3:
        st = "WARN"
    else:
        st = "FAIL"
    leg("cadence", st, base + " | want cv >= 0.35 and >= 4x" + (" — reads as metronome" if st == "FAIL" else ""))


def check_rest(m, ref):
    s, hold = m["still_share"], m["longest_hold"]
    base = "still %.0f%%, holds %d, longest %.2fs" % (s * 100, m["holds"], hold)
    if ref:
        rs = ref.get("still_share", 0)
        d = abs(s - rs)
        st = "PASS" if d <= 0.12 else ("WARN" if d <= 0.2 else "FAIL")
        if hold < 0.25:
            st = "FAIL"
        leg("rest", st, base + " | reference still %.0f%%" % (rs * 100))
        return
    if hold < 0.25:
        st, note = "FAIL", " — no near-still stretch at all"
    elif 0.08 <= s <= 0.55 and hold >= 0.4:
        st, note = "PASS", ""
    else:
        st, note = "WARN", " — want 8–55% still and one hold >= 0.4s"
    leg("rest", st, base + note)


def check_bursts(m, ref):
    if not ref or not ref.get("bursts"):
        leg("bursts", "SKIP", "reference has no bursts" if ref else "no reference given")
        return
    st = "PASS" if m["bursts"] else "FAIL"
    leg("bursts", st, "film %d burst(s), reference %d" % (len(m["bursts"]), len(ref["bursts"])))


def check_audio(video, quiet_db=-50.0):
    p = subprocess.run(["ffmpeg", "-v", "error", "-i", str(video), "-map", "0:a:0", "-ac", "2", "-ar", "48000",
                        "-f", "f32le", "-"], capture_output=True)
    if p.returncode != 0 or not p.stdout:
        leg("audio", "FAIL", "no audio track")
        return None
    x = np.frombuffer(p.stdout, np.float32).reshape(-1, 2)
    peak = float(np.max(np.abs(x))) if len(x) else 0.0
    pdb = 20 * np.log10(max(peak, 1e-9))
    clips = int(np.sum(np.abs(x) >= 0.999))
    win = 4800
    nwin = len(x) // win
    rms = np.sqrt(np.mean(x[: nwin * win].reshape(nwin, win, 2) ** 2, axis=(1, 2))) if nwin else np.zeros(1)
    quiet = float(np.mean(20 * np.log10(rms + 1e-9) < quiet_db))
    try:
        import pyloudnorm
        lufs = float(pyloudnorm.Meter(48000).integrated_loudness(x.astype(np.float64)))
    except Exception:
        import mix
        lufs = mix.loudness(x)
    st = "PASS"
    notes = []
    if clips or pdb > -1:
        st = "FAIL"; notes.append("clipping / peak above -1 dBFS")
    elif pdb > -3:
        st = "WARN"; notes.append("peak above -3 dBFS")
    if quiet > 0.5:
        st = "FAIL"; notes.append("mostly silent")
    elif quiet > 0.25 and st == "PASS":
        st = "WARN"; notes.append("lots of dead air")
    if not (-22 <= lufs <= -10):
        st = "FAIL"; notes.append("loudness far from -16")
    elif not (-18 <= lufs <= -14) and st == "PASS":
        st = "WARN"; notes.append("loudness off -16 by > 2 LU")
    leg("audio", st, "peak %.1f dBFS, clipped samples %d, quiet %.0f%% (<%d dBFS per 100ms), %.1f LUFS%s" % (
        pdb, clips, quiet * 100, quiet_db, lufs, (" — " + "; ".join(notes)) if notes else ""))
    return {"peak_dbfs": round(pdb, 2), "clipped": clips, "quiet_share": round(quiet, 3), "lufs": round(lufs, 2)}


def check_blur(report, fast_px):
    if not report:
        leg("blur", "WARN", "no render report next to the video; cannot confirm blur on fast frames")
        return
    h = report["height"]
    fast = unblurred = 0
    worst = 0.0
    for n, tr in zip(report["samples"], report["travel_px"]):
        if tr is None or n is None:
            continue
        tr1080 = tr * 1080.0 / h
        if tr1080 > fast_px:
            fast += 1
            if n <= 1:
                unblurred += 1
                worst = max(worst, tr1080)
    hist = report.get("samples_hist", {})
    base = "fast frames (> %dpx travel @1080) %d, without sub-frames %d; samples %s" % (fast_px, fast, unblurred, hist)
    if unblurred == 0:
        leg("blur", "PASS", base)
    elif unblurred <= 3:
        leg("blur", "WARN", base + " (worst %.0fpx)" % worst)
    else:
        leg("blur", "FAIL", base + " (worst %.0fpx) — raise --samples-max" % worst)


def check_page(comp, min_text, rate):
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import chromium
    from playwright.sync_api import sync_playwright
    out = {}
    with sync_playwright() as pw:
        b = chromium.launch(pw)
        page, meta = chromium.open_comp(b, comp)
        W, H, dur = meta["width"], meta["height"], float(meta["duration"])
        k = 1080.0 / H
        # framing
        keep = meta.get("keep") or []
        if not keep:
            leg("framing", "SKIP", "page declares no meta.keep")
        else:
            bad = {}
            n = int(dur * rate)
            for i in range(n + 1):
                t = min(dur, i / float(rate))
                live = [e for e in keep if e["from"] <= t <= e["to"]]
                if not live:
                    continue
                boxes = {bx["id"]: bx for bx in page.evaluate("t => window.smoothie.boxes(t)", t)}
                for e in live:
                    bx = boxes.get(e["id"])
                    tol = e.get("tolerance", 2)
                    if bx is None:
                        bad.setdefault(e["id"], []).append((round(t, 2), "missing"))
                    elif bx["x"] < -tol or bx["y"] < -tol or bx["x"] + bx["w"] > W + tol or bx["y"] + bx["h"] > H + tol:
                        bad.setdefault(e["id"], []).append((round(t, 2), "out"))
            if not bad:
                leg("framing", "PASS", "%d tracked boxes stayed inside the frame (sampled %d Hz)" % (len(keep), rate))
            else:
                worst = max(len(v) for v in bad.values())
                det = "; ".join("%s %s at %s" % (kid, v[0][1], ",".join(str(x[0]) for x in v[:4])) for kid, v in bad.items())
                leg("framing", "WARN" if worst <= 2 else "FAIL", det)
            out["framing_bad"] = bad
        # legibility
        read = meta.get("read") or []
        if not read:
            leg("legible", "SKIP", "page declares no meta.read")
        else:
            st_all = "PASS"
            parts = []
            for r in read:
                ts = list(np.linspace(r["from"], r["to"], 6))
                sizes, words = [], 0
                for t in ts:
                    for s in page.evaluate("t => window.smoothie.textSizes(t)", float(t)):
                        if s["id"] == r["id"]:
                            sizes.append(s["px"] * k)
                            words = max(words, s["words"])
                mn = min(sizes) if sizes else 0.0
                need = 0.5 + 0.22 * max(words, 1)
                have = r["to"] - r["from"]
                st = "PASS"
                if mn < min_text * 0.8:
                    st = "FAIL"
                elif mn < min_text:
                    st = "WARN"
                if have < need * 0.7:
                    st = "FAIL"
                elif have < need and st == "PASS":
                    st = "WARN"
                if st == "FAIL" or (st == "WARN" and st_all == "PASS"):
                    st_all = st
                parts.append("%s %.0fpx/%.2fs(%dw) %s" % (r["id"], mn, have, words, st if st != "PASS" else "ok"))
            leg("legible", st_all, "min text height @1080 (want >= %dpx) & read time: " % min_text + ", ".join(parts))
        errs = list(page.smoothie_errors)
        b.close()
    if errs:
        leg("page", "FAIL", "page errors: " + " | ".join(errs[:3]))
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("video")
    ap.add_argument("--comp")
    ap.add_argument("--ref", help="analysis.json of the reference (from analyze.py)")
    ap.add_argument("--report", help="render report (default <video>.render.json)")
    ap.add_argument("--min-text", type=float, default=28.0, help="minimum key-text font size in px at 1080p")
    ap.add_argument("--fast-px", type=float, default=20.0, help="per-frame travel at 1080p that needs blur")
    ap.add_argument("--rate", type=float, default=15.0, help="samples per second for page checks")
    ap.add_argument("--json")
    a = ap.parse_args()

    ref = json.loads(Path(a.ref).read_text()) if a.ref else None
    rp = Path(a.report or (a.video + ".render.json"))
    report = json.loads(rp.read_text()) if rp.exists() else None

    print("check", a.video, "(reference: %s)" % (a.ref or "none"))
    m = analyze.measure(a.video)
    check_cadence(m, ref)
    check_rest(m, ref)
    check_bursts(m, ref)
    audio = check_audio(a.video)
    check_blur(report, a.fast_px)
    if a.comp:
        check_page(a.comp, a.min_text, a.rate)
    else:
        leg("framing", "SKIP", "no --comp")
        leg("legible", "SKIP", "no --comp")

    st = [r["status"] for r in RESULTS]
    verdict = "FAIL" if "FAIL" in st else "PASS"
    warns = st.count("WARN")
    print("VERDICT: %s%s" % (verdict, " (%d warning%s)" % (warns, "s" if warns != 1 else "") if warns else ""))
    if a.json:
        Path(a.json).write_text(json.dumps({"verdict": verdict, "legs": RESULTS, "analysis": analyze.public(m),
                                            "audio": audio}, indent=1))
    sys.exit(1 if verdict == "FAIL" else 0)


if __name__ == "__main__":
    main()
