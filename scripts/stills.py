#!/usr/bin/env python3
"""Contact sheet of a comp at chosen times, each tile labelled with its time.

    python3 scripts/stills.py comp.html -o out/stills.png                # 12 even times
    python3 scripts/stills.py comp.html -t 0.5 1.2 3 4.4 -o out/stills.png
    python3 scripts/stills.py comp.html --count 16 --cols 4 --tile 640
    python3 scripts/stills.py comp.html -t 2.5 --full -o out/frame.png   # one full-size frame
"""
import argparse
import io
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import chromium  # noqa: E402
from PIL import Image, ImageDraw, ImageFont  # noqa: E402


def load_font(size):
    for cand in ["/System/Library/Fonts/Menlo.ttc", "/System/Library/Fonts/SFNSMono.ttf",
                 "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf", "C:/Windows/Fonts/consola.ttf"]:
        try:
            return ImageFont.truetype(cand, size)
        except Exception:
            continue
    return ImageFont.load_default()


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("comp")
    ap.add_argument("-t", "--times", type=float, nargs="*")
    ap.add_argument("--count", type=int, default=12)
    ap.add_argument("--cols", type=int, default=4)
    ap.add_argument("--tile", type=int, default=560, help="tile width in px")
    ap.add_argument("--full", action="store_true", help="save frames at full comp size (no sheet when one time)")
    ap.add_argument("-o", "--out", default="stills.png")
    a = ap.parse_args()

    from playwright.sync_api import sync_playwright

    with sync_playwright() as pw:
        browser = chromium.launch(pw)
        page, meta = chromium.open_comp(browser, a.comp)
        dur = float(meta["duration"])
        times = a.times or [round(dur * (i + 0.5) / a.count, 2) for i in range(a.count)]
        shots = []
        for t in times:
            chromium.seek(page, t)
            shots.append((t, Image.open(io.BytesIO(page.screenshot(type="png"))).convert("RGB")))
        if page.smoothie_errors:
            print("page errors:", *page.smoothie_errors, sep="\n  ")
        browser.close()

    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    if a.full and len(shots) == 1:
        shots[0][1].save(out)
        print("wrote", out)
        return
    W, H = shots[0][1].size
    tw = a.tile if not a.full else W
    th = int(round(H * tw / float(W)))
    cols = min(a.cols, len(shots))
    rows = (len(shots) + cols - 1) // cols
    gap, label_h = 8, 26
    sheet = Image.new("RGB", (cols * tw + (cols + 1) * gap, rows * (th + label_h) + (rows + 1) * gap), (24, 24, 24))
    draw = ImageDraw.Draw(sheet)
    font = load_font(16)
    for i, (t, im) in enumerate(shots):
        r, c = divmod(i, cols)
        x = gap + c * (tw + gap)
        y = gap + r * (th + label_h + gap)
        sheet.paste(im.resize((tw, th), Image.LANCZOS), (x, y + label_h))
        draw.text((x + 2, y + 4), "t=%.2fs  f%d" % (t, int(round(t * meta["fps"]))), fill=(230, 230, 230), font=font)
    sheet.save(out)
    print("wrote %s (%d frames, %dx%d)" % (out, len(shots), sheet.size[0], sheet.size[1]))


if __name__ == "__main__":
    main()
