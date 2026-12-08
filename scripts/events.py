#!/usr/bin/env python3
"""Dump a comp's sound-event table (window.smoothie.cues()) to JSON for mix.py.

    python3 scripts/events.py comp.html -o out/cues.json

Each cue: {"t": seconds, "kind": "tick", "pan": -1..1, "vel": 0..1, ...anything else}.
"""
import argparse
import json
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import chromium  # noqa: E402


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("comp")
    ap.add_argument("-o", "--out", default="cues.json")
    a = ap.parse_args()
    from playwright.sync_api import sync_playwright
    with sync_playwright() as pw:
        b = chromium.launch(pw)
        page, meta = chromium.open_comp(b, a.comp)
        cues = page.evaluate("() => window.smoothie.cues()")
        b.close()
    bad = [c for c in cues if not isinstance(c.get("t"), (int, float)) or not c.get("kind")]
    if bad:
        raise SystemExit("cues without t/kind: %r" % bad[:3])
    for c in cues:
        c.setdefault("pan", 0.0)
        c.setdefault("vel", 0.8)
    late = [c for c in cues if c["t"] < 0 or c["t"] > meta["duration"]]
    data = {"duration": meta["duration"], "fps": meta["fps"], "cues": cues}
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    Path(a.out).write_text(json.dumps(data, indent=1))
    counts = Counter(c["kind"] for c in cues)
    print("wrote %s: %d cues  %s" % (a.out, len(cues), "  ".join("%s=%d" % kv for kv in sorted(counts.items()))))
    if late:
        print("warning: %d cues outside 0..duration" % len(late))


if __name__ == "__main__":
    main()
