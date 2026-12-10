"""Shared helpers for every Smoothie script that drives headless Chromium.

- launch flags per OS (GPU path), overridable with env vars:
    SMOOTHIE_CHROME_FLAGS        replaces the GPU flags entirely (space separated)
    SMOOTHIE_CHROME_FLAGS_EXTRA  appended after everything else
    SMOOTHIE_HEADFUL=1           show the browser window (debugging)
- safe file:// URLs (spaces, unicode, query flags)
- open a comp page, wait for window.smoothie.ready, seek, read metadata
"""
import os
import shlex
import sys
from pathlib import Path
from urllib.parse import urlencode

BASE_FLAGS = [
    "--hide-scrollbars",
    "--force-color-profile=srgb",
    "--disable-background-timer-throttling",
    "--disable-renderer-backgrounding",
    "--disable-backgrounding-occluded-windows",
    "--font-render-hinting=none",
    "--allow-file-access-from-files",
    "--autoplay-policy=no-user-gesture-required",
]


def gpu_flags():
    env = os.environ.get("SMOOTHIE_CHROME_FLAGS")
    if env is not None:
        return shlex.split(env)
    if sys.platform == "darwin":
        return ["--use-angle=metal", "--enable-gpu-rasterization", "--ignore-gpu-blocklist"]
    if sys.platform.startswith("win"):
        return ["--use-angle=d3d11", "--enable-gpu-rasterization", "--ignore-gpu-blocklist"]
    # Linux / containers: software GL is the safe default; set SMOOTHIE_CHROME_FLAGS for a real GPU
    return ["--use-gl=angle", "--use-angle=swiftshader", "--enable-unsafe-swiftshader"]


def launch_args():
    extra = shlex.split(os.environ.get("SMOOTHIE_CHROME_FLAGS_EXTRA", ""))
    return BASE_FLAGS + gpu_flags() + extra


def file_url(path, query=None):
    """Absolute, percent-encoded file:// URL with optional query flags."""
    url = Path(path).expanduser().resolve().as_uri()
    if query:
        url += "?" + urlencode(query)
    return url


def launch(pw):
    headful = os.environ.get("SMOOTHIE_HEADFUL") == "1"
    return pw.chromium.launch(headless=not headful, args=launch_args())


def open_comp(browser, comp_path, scale=1.0, query=None, timeout_ms=60000):
    """Open a comp at its own size × scale. Returns (page, meta)."""
    probe = browser.new_page(viewport={"width": 1920, "height": 1080})
    probe.goto(file_url(comp_path, query), wait_until="load", timeout=timeout_ms)
    meta = _wait_ready(probe, timeout_ms)
    w, h = int(meta["width"]), int(meta["height"])
    probe.close()
    ctx = browser.new_context(viewport={"width": w, "height": h}, device_scale_factor=scale)
    page = ctx.new_page()
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.goto(file_url(comp_path, query), wait_until="load", timeout=timeout_ms)
    meta = _wait_ready(page, timeout_ms)
    page.smoothie_errors = errors  # type: ignore[attr-defined]
    return page, meta


def _wait_ready(page, timeout_ms):
    try:
        page.wait_for_function("() => window.smoothie && window.smoothie.ready", timeout=timeout_ms)
    except Exception:
        raise SystemExit("page never defined window.smoothie — is Kin.mount(...) called? (see references/contract.md)")
    page.evaluate("() => window.smoothie.ready.then(() => true)")
    return page.evaluate("() => window.smoothie.meta")


def seek(page, t):
    page.evaluate("t => window.smoothie.seek(t).then(() => 1)", float(t))


def frame_times(meta, fps=None):
    fps = fps or meta["fps"]
    n = int(round(meta["duration"] * fps))
    return [i / float(fps) for i in range(n)]


# ---------------- async variants (one browser, many pages: used by render.py) ----------------

async def a_launch(pw):
    headful = os.environ.get("SMOOTHIE_HEADFUL") == "1"
    return await pw.chromium.launch(headless=not headful, args=launch_args())


async def a_read_meta(browser, comp_path, query=None, timeout_ms=60000):
    page = await browser.new_page(viewport={"width": 1920, "height": 1080})
    try:
        await page.goto(file_url(comp_path, query), wait_until="load", timeout=timeout_ms)
        return await _a_wait_ready(page, timeout_ms)
    finally:
        await page.close()


async def a_open_comp(browser, comp_path, meta, scale=1.0, query=None, timeout_ms=60000):
    """Open a comp in its own context (own renderer process) at its size × scale. Returns (context, page)."""
    w, h = int(meta["width"]), int(meta["height"])
    ctx = await browser.new_context(viewport={"width": w, "height": h}, device_scale_factor=scale)
    page = await ctx.new_page()
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    await page.goto(file_url(comp_path, query), wait_until="load", timeout=timeout_ms)
    await _a_wait_ready(page, timeout_ms)
    page.smoothie_errors = errors  # type: ignore[attr-defined]
    return ctx, page


async def _a_wait_ready(page, timeout_ms):
    try:
        await page.wait_for_function("() => window.smoothie && window.smoothie.ready", timeout=timeout_ms)
    except Exception:
        raise SystemExit("page never defined window.smoothie — is Kin.mount(...) called? (see references/contract.md)")
    await page.evaluate("() => window.smoothie.ready.then(() => true)")
    return await page.evaluate("() => window.smoothie.meta")


async def a_seek(page, t):
    await page.evaluate("t => window.smoothie.seek(t).then(() => 1)", float(t))
