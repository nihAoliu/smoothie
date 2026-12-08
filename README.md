# Smoothie

A Claude skill for making 8–30 s product motion films from a single HTML file: every frame is a pure function of time `t`; Python seeks it frame by frame in headless Chromium, averages sub-frames in linear light for real motion blur, and encodes with ffmpeg plus a mixed sound track. No Remotion/React, no build step.

See [SKILL.md](SKILL.md) for the method, and `references/` for the page contract, motion catalog and workflow examples.

## Quick start

```bash
python3 scripts/doctor.py      # check dependencies
node lib/kin.test.js           # library tests
```

## Demo

The rendered demo and its sounds are not in the repo. To rebuild them:

```bash
cd examples/demo
python3 make_test_takes.py     # placeholder sounds (test only)
# then follow the render / events / mix / check steps in SKILL.md
```
