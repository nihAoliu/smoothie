/*
 * kin.js — Smoothie motion library.
 * Every function here is a pure function of its arguments (usually a time in
 * seconds). No clock reads, no unseeded randomness, no hidden state: the same t always
 * gives the same value, which is what makes frame-by-frame seeking safe.
 *
 * Classic script: <script src="kin.js"></script> defines window.Kin.
 * Node: const Kin = require('./kin.js').
 */
(function (root, factory) {
  var api = factory();
  if (typeof module === 'object' && module.exports) module.exports = api;
  if (root) root.Kin = api;
})(typeof window !== 'undefined' ? window : (typeof globalThis !== 'undefined' ? globalThis : this), function () {
  'use strict';

  /* ------------------------------------------------------------------ */
  /* small helpers                                                       */
  /* ------------------------------------------------------------------ */
  function clamp(v, lo, hi) { return v < lo ? lo : (v > hi ? hi : v); }
  function lerp(a, b, k) { return a + (b - a) * k; }
  /** progress of t through [a, b], clamped to 0..1 */
  function span(t, a, b) { return b === a ? (t >= b ? 1 : 0) : clamp((t - a) / (b - a), 0, 1); }
  function remap(v, a0, a1, b0, b1) { return lerp(b0, b1, span(v, a0, a1)); }
  function smoothstep(a, b, v) { var k = span(v, a, b); return k * k * (3 - 2 * k); }
  function lerpPt(p, q, k) { return { x: lerp(p.x, q.x, k), y: lerp(p.y, q.y, k) }; }
  function lerpRect(r, s, k) {
    return { x: lerp(r.x, s.x, k), y: lerp(r.y, s.y, k), w: lerp(r.w, s.w, k), h: lerp(r.h, s.h, k) };
  }
  /** 1 inside [a, b] with soft edges of length fade, else 0 */
  function window01(t, a, b, fade) {
    fade = fade == null ? 0.2 : fade;
    return Math.min(span(t, a - fade, a), 1 - span(t, b, b + fade));
  }
  function round(v, d) { var m = Math.pow(10, d == null ? 2 : d); return Math.round(v * m) / m; }

  /* ------------------------------------------------------------------ */
  /* easing: k in 0..1 -> 0..1                                            */
  /* ------------------------------------------------------------------ */
  var ease = {
    linear: function (k) { return k; },
    quadOut: function (k) { return 1 - (1 - k) * (1 - k); },
    cubicOut: function (k) { var u = 1 - k; return 1 - u * u * u; },
    cubicIn: function (k) { return k * k * k; },
    cubicInOut: function (k) { return k < 0.5 ? 4 * k * k * k : 1 - Math.pow(-2 * k + 2, 3) / 2; },
    quartOut: function (k) { var u = 1 - k; return 1 - u * u * u * u; },
    /** snappy: most of the travel in the first third, long soft landing */
    expoOut: function (k) { return k >= 1 ? 1 : 1 - Math.pow(2, -10 * k); },
    expoIn: function (k) { return k <= 0 ? 0 : Math.pow(2, 10 * k - 10); },
    expoInOut: function (k) {
      if (k <= 0) return 0; if (k >= 1) return 1;
      return k < 0.5 ? Math.pow(2, 20 * k - 10) / 2 : (2 - Math.pow(2, -20 * k + 10)) / 2;
    },
    /** symmetric glide */
    sineInOut: function (k) { return -(Math.cos(Math.PI * k) - 1) / 2; },
    backOut: function (k) { var s = 1.70158, u = k - 1; return 1 + (s + 1) * u * u * u + s * u * u; },
  };
  /** look up an easing by name or pass a function through */
  function easeFn(e) { return typeof e === 'function' ? e : (ease[e] || ease.cubicInOut); }
  /** eased progress of t through [a, a+dur] */
  function tween(t, a, dur, e) { return easeFn(e)(span(t, a, a + dur)); }

  /* ------------------------------------------------------------------ */
  /* damped spring, closed form                                          */
  /* x(0)=0, v(0)=0, target 1. freq in Hz (undamped), damp = zeta.       */
  /* ------------------------------------------------------------------ */
  function spring(t, opts) {
    opts = opts || {};
    var f = opts.freq == null ? 2 : opts.freq, z = opts.damp == null ? 0.5 : opts.damp;
    var v0 = opts.v0 || 0; // initial velocity in units/s (target distance = 1)
    if (t <= 0) return 0;
    var w = 2 * Math.PI * f;
    var x0 = -1; // displacement from target
    var e, x;
    if (z < 1) {
      var wd = w * Math.sqrt(1 - z * z);
      e = Math.exp(-z * w * t);
      x = e * (x0 * Math.cos(wd * t) + ((v0 + z * w * x0) / wd) * Math.sin(wd * t));
    } else if (z === 1) {
      e = Math.exp(-w * t);
      x = e * (x0 + (v0 + w * x0) * t);
    } else {
      var s = w * Math.sqrt(z * z - 1);
      var r1 = -z * w + s, r2 = -z * w - s;
      var c2 = (v0 - r1 * x0) / (r2 - r1), c1 = x0 - c2;
      x = c1 * Math.exp(r1 * t) + c2 * Math.exp(r2 * t);
    }
    return 1 + x;
  }
  /** spring started at time a, mapped from value from to value to */
  function springAt(t, a, from, to, opts) { return lerp(from, to, spring(t - a, opts)); }
  /** seconds until the spring stays within tol of the target (scan at 1 ms) */
  function settleTime(opts, tol) {
    tol = tol || 0.005;
    var last = 0, t;
    for (t = 0; t < 30; t += 0.001) {
      if (Math.abs(1 - spring(t, opts)) > tol) last = t;
      else if (t - last > 2) break;
    }
    return round(last + 0.001, 3);
  }

  /* ------------------------------------------------------------------ */
  /* entrances                                                           */
  /* ------------------------------------------------------------------ */
  /** word i of a line rises in. returns {y, opacity, blur} (y in px, blur in px) */
  function riseWord(t, a, i, o) {
    o = o || {};
    var k = tween(t, a + (i || 0) * (o.stagger == null ? 0.06 : o.stagger), o.dur || 0.5, o.ease || 'expoOut');
    var d = o.dist == null ? 28 : o.dist;
    return { y: (1 - k) * d, opacity: clamp(k * 1.6, 0, 1), blur: (1 - k) * (o.blur == null ? 6 : o.blur), k: k };
  }
  /** letter i falls from above and lands with a squash. returns {y, sx, sy, opacity} */
  function dropLetter(t, a, i, o) {
    o = o || {};
    var start = a + (i || 0) * (o.stagger == null ? 0.05 : o.stagger);
    var fall = o.fall || 0.32, h = o.height == null ? 90 : o.height;
    var lt = t - start;
    if (lt <= 0) return { y: -h, sx: 1, sy: 1, opacity: 0 };
    if (lt < fall) {
      var k = ease.cubicIn(lt / fall);
      return { y: -h * (1 - k), sx: 1 - 0.06 * k, sy: 1 + 0.1 * k, opacity: clamp(lt / (fall * 0.4), 0, 1) };
    }
    // landing: damped squash wave around 1
    var s = lt - fall;
    var amt = (o.squash == null ? 0.22 : o.squash) * Math.exp(-s * 9) * Math.cos(s * 26);
    return { y: 0, sx: 1 + amt * 0.6, sy: 1 - amt, opacity: 1 };
  }
  /** pop in with a spring overshoot. returns {scale, opacity} */
  function bounceIn(t, a, o) {
    o = o || {};
    var s = spring(t - a, { freq: o.freq || 3.2, damp: o.damp == null ? 0.45 : o.damp });
    return { scale: Math.max(0, s), opacity: clamp((t - a) / 0.08, 0, 1) };
  }
  /** leave upward and fade. returns {y, opacity, scale} */
  function exitUp(t, a, o) {
    o = o || {};
    var k = tween(t, a, o.dur || 0.4, o.ease || 'cubicIn');
    return { y: -k * (o.dist == null ? 40 : o.dist), opacity: 1 - k, scale: 1 - 0.04 * k };
  }
  /** reveal through a moving mask edge. returns {reveal 0..1, offset px for the content} */
  function maskReveal(t, a, o) {
    o = o || {};
    var k = tween(t, a, o.dur || 0.6, o.ease || 'expoOut');
    return { reveal: k, offset: (1 - k) * (o.slide == null ? 24 : o.slide), clipPath: clipFor(o.dir || 'left', k) };
  }
  function clipFor(dir, k) {
    var r = round((1 - k) * 100, 3) + '%';
    if (dir === 'left') return 'inset(0 ' + r + ' 0 0)';
    if (dir === 'right') return 'inset(0 0 0 ' + r + ')';
    if (dir === 'up') return 'inset(' + r + ' 0 0 0)';
    return 'inset(0 0 ' + r + ' 0)';
  }
  /** typing at cps characters per second. returns {text, count, caretOn, done} */
  function typewriter(t, a, text, o) {
    o = o || {};
    var cps = o.cps || 14;
    var n = clamp(Math.floor((t - a) * cps), 0, text.length);
    var done = n >= text.length;
    var blink = o.blink == null ? 1.1 : o.blink; // blinks per second when idle
    var idleT = done ? t - (a + text.length / cps) : (t < a ? t : 0);
    var caretOn = (!done && t >= a) ? true : (Math.floor(Math.max(0, idleT) * blink * 2) % 2 === 0);
    return { text: text.slice(0, n), count: n, caretOn: caretOn, done: done };
  }
  /** the times at which each character of typewriter appears (for sound cues) */
  function typewriterTimes(a, text, o) {
    var cps = (o && o.cps) || 14, out = [], i;
    for (i = 1; i <= text.length; i++) if (text[i - 1] !== ' ') out.push(round(a + i / cps, 4));
    return out;
  }

  /* ------------------------------------------------------------------ */
  /* carries: something survives a section boundary and becomes the next */
  /* ------------------------------------------------------------------ */
  /** rect A grows/shrinks into rect B with radius change. returns {x,y,w,h,r,k} */
  function boxMorph(t, a, dur, from, to, o) {
    o = o || {};
    var k = tween(t, a, dur, o.ease || 'expoInOut');
    var rect = lerpRect(from, to, k);
    rect.r = lerp(from.r || 0, to.r || 0, k);
    rect.k = k;
    return rect;
  }
  /** circle opening from (cx,cy) until it covers the w×h frame. returns {cx, cy, r, clipPath} */
  function circleReveal(t, a, dur, cx, cy, w, h, o) {
    o = o || {};
    var far = Math.max(Math.hypot(cx, cy), Math.hypot(w - cx, cy), Math.hypot(cx, h - cy), Math.hypot(w - cx, h - cy));
    var r = far * tween(t, a, dur, o.ease || 'cubicInOut') + (o.r0 || 0);
    return { cx: cx, cy: cy, r: r, clipPath: 'circle(' + round(r, 2) + 'px at ' + round(cx, 2) + 'px ' + round(cy, 2) + 'px)' };
  }
  /** camera values that bring rect `target` to fill `fill` of the view. returns {x, y, zoom, k} */
  function zoomInto(t, a, dur, target, view, o) {
    o = o || {};
    var fill = o.fill || 0.9;
    var zEnd = Math.min(view.w * fill / target.w, view.h * fill / target.h);
    var k = tween(t, a, dur, o.ease || 'expoInOut');
    // zoom geometrically so the dive feels constant-speed in scale
    var z = Math.exp(lerp(Math.log(o.zoom0 || 1), Math.log(zEnd), k));
    var c0 = o.center0 || { x: view.w / 2, y: view.h / 2 };
    var c1 = { x: target.x + target.w / 2, y: target.y + target.h / 2 };
    // keep the target centre path consistent with the scale change
    var kp = (z - (o.zoom0 || 1)) / (zEnd - (o.zoom0 || 1) || 1);
    var c = lerpPt(c0, c1, clamp(kp, 0, 1));
    return { x: c.x, y: c.y, zoom: z, k: k };
  }
  /** hop from p0 to p1 along a parabola. returns {x, y, angle (deg along path), k} */
  function arcHop(t, a, dur, p0, p1, o) {
    o = o || {};
    var k = tween(t, a, dur, o.ease || 'cubicInOut');
    var h = o.height == null ? 120 : o.height;
    var x = lerp(p0.x, p1.x, k), y = lerp(p0.y, p1.y, k) - 4 * h * k * (1 - k);
    var dx = p1.x - p0.x, dy = (p1.y - p0.y) - 4 * h * (1 - 2 * k);
    return { x: x, y: y, angle: Math.atan2(dy, dx) * 180 / Math.PI, k: k };
  }
  /** pieces converge to one point. returns [{x, y, scale, opacity, k}] */
  function converge(t, a, dur, points, target, o) {
    o = o || {};
    var st = o.stagger == null ? 0.03 : o.stagger, out = [], i;
    for (i = 0; i < points.length; i++) {
      var k = tween(t, a + i * st, dur, o.ease || 'expoIn');
      var p = lerpPt(points[i], target, k);
      out.push({ x: p.x, y: p.y, scale: lerp(1, o.endScale == null ? 0.2 : o.endScale, k), opacity: k >= 1 ? (o.keep ? 1 : 0) : 1, k: k });
    }
    return out;
  }
  /** a ring drawing itself closed. returns {sweep 0..1, dash (for stroke-dasharray), r, width} */
  function ringSeal(t, a, dur, o) {
    o = o || {};
    var r = o.r || 60, k = tween(t, a, dur, o.ease || 'expoOut');
    var c = 2 * Math.PI * r;
    var swell = 1 + 0.12 * Math.exp(-Math.max(0, t - a - dur) * 10) * (k >= 1 ? 1 : 0);
    return { sweep: k, r: r * swell, width: (o.width || 6) * swell, dash: (c * k) + ' ' + c, circumference: c };
  }

  /* ------------------------------------------------------------------ */
  /* contact                                                             */
  /* ------------------------------------------------------------------ */
  /** impact at time at: squash on the body plus an expanding ring. returns {sx, sy, ringR, ringOpacity} */
  function impact(t, at, o) {
    o = o || {};
    var lt = t - at;
    if (lt < 0) return { sx: 1, sy: 1, ringR: 0, ringOpacity: 0 };
    var amp = o.amp == null ? 0.12 : o.amp;
    var wob = amp * Math.exp(-lt * 12) * Math.cos(lt * 30);
    var rk = ease.expoOut(clamp(lt / (o.dur || 0.6), 0, 1));
    return { sx: 1 + wob, sy: 1 - wob, ringR: (o.r0 || 0) + rk * (o.reach || 80), ringOpacity: (1 - rk) * (o.opacity == null ? 0.6 : o.opacity) };
  }
  /** a button press: dip then spring back. returns {scale, depth 0..1} */
  function press(t, at, o) {
    o = o || {};
    var down = o.down || 0.07, lt = t - at;
    if (lt < 0) return { scale: 1, depth: 0 };
    var d = lt < down ? ease.quadOut(lt / down) : 1 - spring(lt - down, { freq: 4, damp: 0.5 });
    return { scale: 1 - (o.depth == null ? 0.05 : o.depth) * d, depth: d };
  }

  /* ------------------------------------------------------------------ */
  /* seeded randomness                                                   */
  /* ------------------------------------------------------------------ */
  function hash32(n) {
    n = (n ^ 61) ^ (n >>> 16); n = n + (n << 3); n = n ^ (n >>> 4);
    n = Math.imul(n, 0x27d4eb2d); n = n ^ (n >>> 15);
    return n >>> 0;
  }
  /** mulberry-style generator. rng(seed).next() -> [0,1) */
  function rng(seed) {
    var s = (seed >>> 0) || 1;
    function next() {
      s = (s + 0x6D2B79F5) >>> 0;
      var x = s;
      x = Math.imul(x ^ (x >>> 15), x | 1);
      x ^= x + Math.imul(x ^ (x >>> 7), x | 61);
      return ((x ^ (x >>> 14)) >>> 0) / 4294967296;
    }
    return {
      next: next,
      range: function (lo, hi) { return lo + (hi - lo) * next(); },
      int: function (lo, hi) { return lo + Math.floor(next() * (hi - lo + 1)); },
      pick: function (arr) { return arr[Math.floor(next() * arr.length)]; },
    };
  }
  /** value in [-1, 1] at gridField index i for a seed */
  function gridField(seed, i) { return hash32((seed * 7919) ^ (i * 104729) ^ 0x9e37) / 2147483647.5 - 1; }
  /** smooth 1D value noise in [-1, 1] */
  function noise1(seed, x) {
    var i = Math.floor(x), f = x - i, u = f * f * (3 - 2 * f);
    return lerp(gridField(seed, i), gridField(seed, i + 1), u);
  }
  /**
   * Pre-simulate anything that needs integration once, at a fixed rate, then
   * sample it by time. stepFn(state, dt, i) returns the next state (a number or
   * an array of numbers). Linear interpolation between stored steps.
   */
  function presim(init, stepFn, duration, rate) {
    rate = rate || 240;
    var n = Math.ceil(duration * rate) + 1, dt = 1 / rate, frames = [init], s = init, i;
    for (i = 1; i < n; i++) { s = stepFn(s, dt, i); frames.push(s); }
    return function sample(t) {
      var x = clamp(t * rate, 0, n - 1), j = Math.floor(x), f = x - j;
      var A = frames[j], B = frames[Math.min(j + 1, n - 1)];
      if (typeof A === 'number') return lerp(A, B, f);
      var out = [], m;
      for (m = 0; m < A.length; m++) out.push(lerp(A[m], B[m], f));
      return out;
    };
  }

  /* ------------------------------------------------------------------ */
  /* camera                                                              */
  /* ------------------------------------------------------------------ */
  /**
   * keys: [{t, x, y, zoom, rot, ease}] sorted by t. `ease` on a key shapes the
   * move that ARRIVES at that key. x/y are the world point at frame centre.
   * Zoom is interpolated in log space.
   */
  function camAt(keys, t) {
    if (!keys.length) return { x: 0, y: 0, zoom: 1, rot: 0 };
    if (t <= keys[0].t) return camVals(keys[0]);
    var i;
    for (i = 1; i < keys.length; i++) {
      if (t <= keys[i].t) {
        var A = keys[i - 1], B = keys[i];
        var k = easeFn(B.ease || 'cubicInOut')(span(t, A.t, B.t));
        var a = camVals(A), b = camVals(B);
        return {
          x: lerp(a.x, b.x, k), y: lerp(a.y, b.y, k),
          zoom: Math.exp(lerp(Math.log(a.zoom), Math.log(b.zoom), k)), rot: lerp(a.rot, b.rot, k),
        };
      }
    }
    return camVals(keys[keys.length - 1]);
  }
  function camVals(k) { return { x: k.x, y: k.y, zoom: k.zoom == null ? 1 : k.zoom, rot: k.rot || 0 }; }
  /** a layer at depth d (1 = camera plane, 0 = infinitely far) sees a weaker camera */
  function parallax(cam, depth, view) {
    var cx = view.w / 2, cy = view.h / 2;
    return {
      x: lerp(cx, cam.x, depth), y: lerp(cy, cam.y, depth),
      zoom: Math.pow(cam.zoom, depth), rot: cam.rot * depth,
    };
  }
  /** decaying handheld shake after an impact. returns {x, y, rot} */
  function shake(t, at, o) {
    o = o || {};
    var lt = t - at;
    if (lt < 0 || lt > (o.dur || 0.5) * 3) return { x: 0, y: 0, rot: 0 };
    var env = (o.amp == null ? 6 : o.amp) * Math.exp(-lt / (o.dur || 0.5) * 4);
    var f = o.freq || 18, seed = o.seed || 7;
    return { x: env * noise1(seed, lt * f), y: env * noise1(seed + 11, lt * f), rot: env * 0.06 * noise1(seed + 23, lt * f) };
  }
  /** slow floating slowPush so a still frame is never dead. returns {x, y, rot} */
  function slowPush(t, o) {
    o = o || {};
    var amp = o.amp == null ? 4 : o.amp, p = o.period || 7, seed = o.seed || 3;
    return { x: amp * noise1(seed, t / p * 2), y: amp * 0.7 * noise1(seed + 5, t / p * 2), rot: (o.rot || 0) * noise1(seed + 9, t / p) };
  }
  /** sum several {x,y,rot} offsets onto a camera */
  function camAdd(cam) {
    var out = { x: cam.x, y: cam.y, zoom: cam.zoom, rot: cam.rot || 0 }, i;
    for (i = 1; i < arguments.length; i++) {
      var o = arguments[i]; if (!o) continue;
      out.x += o.x || 0; out.y += o.y || 0; out.rot += o.rot || 0;
    }
    return out;
  }
  /** CSS transform that places world point (cam.x, cam.y) at the view centre */
  function camCSS(cam, view) {
    return 'translate(' + round(view.w / 2, 3) + 'px,' + round(view.h / 2, 3) + 'px) rotate(' + round(cam.rot || 0, 4) +
      'deg) scale(' + round(cam.zoom, 5) + ') translate(' + round(-cam.x, 3) + 'px,' + round(-cam.y, 3) + 'px)';
  }
  /** project a world rect through the camera into view pixels */
  function camProject(cam, rect, view) {
    // rotation ignored for boxes (used for framing checks and hand-offs)
    var z = cam.zoom;
    return { x: view.w / 2 + (rect.x - cam.x) * z, y: view.h / 2 + (rect.y - cam.y) * z, w: rect.w * z, h: rect.h * z };
  }
  /** follow a moving subject with lag (seconds): sample the subject's path earlier */
  function follow(pathFn, t, lag) { return pathFn(t - (lag || 0)); }
  /** lead: look ahead of the subject */
  function lead(pathFn, t, ahead) { return pathFn(t + (ahead || 0)); }

  return {
    clamp: clamp, lerp: lerp, span: span, remap: remap, smoothstep: smoothstep, lerpPt: lerpPt, lerpRect: lerpRect,
    window01: window01, round: round,
    ease: ease, easeFn: easeFn, tween: tween,
    spring: spring, springAt: springAt, settleTime: settleTime,
    riseWord: riseWord, dropLetter: dropLetter, bounceIn: bounceIn, exitUp: exitUp, maskReveal: maskReveal,
    typewriter: typewriter, typewriterTimes: typewriterTimes,
    boxMorph: boxMorph, circleReveal: circleReveal, zoomInto: zoomInto, arcHop: arcHop, converge: converge, ringSeal: ringSeal,
    impact: impact, press: press,
    rng: rng, hash32: hash32, noise1: noise1, presim: presim,
    camAt: camAt, parallax: parallax, shake: shake, slowPush: slowPush, camAdd: camAdd, camCSS: camCSS, camProject: camProject,
    follow: follow, lead: lead,
  };
});
