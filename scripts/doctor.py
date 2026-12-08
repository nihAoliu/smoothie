#!/usr/bin/env python3
"""Check that everything Smoothie needs is installed. Exit code 0 = ready.

    python3 scripts/doctor.py
"""
import importlib
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

ok_all = True


def line(status, name, note=""):
    print("  [%s] %-22s %s" % (status, name, note))


def need(cond, name, note, hint, required=True):
    global ok_all
    if cond:
        line("ok", name, note)
    else:
        line("!!" if required else "--", name, hint)
        if required:
            ok_all = False


print("Smoothie doctor")
print("python:", sys.executable, sys.version.split()[0])
need(sys.version_info >= (3, 9), "python >= 3.9", "", "use Python 3.9 or newer")

print("python modules")
mods = [
    ("playwright", True, "python3 -m pip install --user playwright && python3 -m playwright install chromium"),
    ("numpy", True, "python3 -m pip install --user numpy"),
    ("scipy", True, "python3 -m pip install --user scipy"),
    ("PIL", True, "python3 -m pip install --user Pillow"),
    ("soundfile", True, "python3 -m pip install --user soundfile"),
    ("pyloudnorm", False, "optional (true LUFS): python3 -m pip install --user pyloudnorm"),
    ("cv2", False, "optional (faster analyze): python3 -m pip install --user opencv-python-headless"),
    ("matplotlib", False, "optional (energy plot in analyze): python3 -m pip install --user matplotlib"),
]
for mod, req, hint in mods:
    try:
        m = importlib.import_module(mod)
        need(True, mod, getattr(m, "__version__", ""), hint, req)
    except Exception:
        need(False, mod, "", hint, req)

print("command line tools")
for tool, req, hint in [
    ("ffmpeg", True, "brew install ffmpeg  /  apt install ffmpeg"),
    ("ffprobe", True, "comes with ffmpeg"),
    ("node", False, "optional (library tests): https://nodejs.org or brew install node"),
]:
    path = shutil.which(tool)
    ver = ""
    if path:
        try:
            out = subprocess.run([tool, "-version" if tool != "node" else "-v"], capture_output=True, text=True, timeout=10).stdout
            ver = out.splitlines()[0][:60] if out else ""
        except Exception:
            pass
    need(bool(path), tool, ver, hint, req)

print("headless chromium")
try:
    from playwright.sync_api import sync_playwright
    import chromium

    with sync_playwright() as pw:
        b = chromium.launch(pw)
        p = b.new_page()
        p.set_content("<canvas id=c></canvas><script>window.gl=!!document.getElementById('c').getContext('webgl')</script>")
        gl = p.evaluate("() => window.gl")
        ver = b.version
        b.close()
    need(True, "chromium launch", "v%s, webgl=%s, flags=%s" % (ver, gl, " ".join(chromium.gpu_flags())), "")
except Exception as e:  # pragma: no cover
    need(False, "chromium launch", "", "python3 -m playwright install chromium  (%s)" % str(e).splitlines()[0][:80])

print()
print("READY" if ok_all else "NOT READY — fix the [!!] lines above")
sys.exit(0 if ok_all else 1)
