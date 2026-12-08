/*
 * stage.js — installs the Smoothie page contract (window.smoothie) and offers
 * small DOM measuring helpers (Kin.ui). Load after kin.js.
 *
 *   Kin.mount({ duration, fps, width, height, draw(t), keep, read, boxes(t), cues, travel(t0,t1), ready })
 *
 * Query flags understood by the mounted page:
 *   ?live=1           play in real time, looping, scaled to the window
 *   ?t=2.4            pin one frame (also scaled to fit)
 *   ?from=2&to=5      loop only that range in live mode
 *   ?rate=0.25        slow motion in live mode
 *   ?hud=1            show a time readout (never shown while rendering)
 */
(function (root) {
  'use strict';
  var Kin = root.Kin || (root.Kin = {});

  /* ---------------- DOM measuring ---------------- */
  function stageScale(stage) {
    var r = stage.getBoundingClientRect();
    return stage.offsetWidth ? r.width / stage.offsetWidth : 1;
  }
  var ui = {
    /** element box in stage pixels (what the camera and checker reason in) */
    box: function (el, stage) {
      if (typeof el === 'string') el = document.querySelector(el);
      stage = stage || document.getElementById('stage');
      if (!el || !stage) return null;
      var s = stageScale(stage), r = el.getBoundingClientRect(), o = stage.getBoundingClientRect();
      return { x: (r.left - o.left) / s, y: (r.top - o.top) / s, w: r.width / s, h: r.height / s };
    },
    /** box of characters [from, to) of the first text node inside el */
    textBox: function (el, from, to, stage) {
      if (typeof el === 'string') el = document.querySelector(el);
      stage = stage || document.getElementById('stage');
      var node = el && el.firstChild;
      while (node && node.nodeType !== 3) node = node.firstChild;
      if (!node) return null;
      var range = document.createRange();
      range.setStart(node, Math.max(0, from || 0));
      range.setEnd(node, Math.min(node.length, to == null ? node.length : to));
      var s = stageScale(stage), r = range.getBoundingClientRect(), o = stage.getBoundingClientRect();
      return { x: (r.left - o.left) / s, y: (r.top - o.top) / s, w: r.width / s, h: r.height / s };
    },
    /** font size as it lands on screen after every ancestor transform, in stage px */
    fontPx: function (el, stage) {
      if (typeof el === 'string') el = document.querySelector(el);
      stage = stage || document.getElementById('stage');
      if (!el) return 0;
      var cs = getComputedStyle(el);
      if (cs.visibility === 'hidden' || cs.display === 'none') return 0;
      var r = el.getBoundingClientRect();
      if (!el.offsetHeight) return 0;
      return parseFloat(cs.fontSize) * (r.height / el.offsetHeight) / stageScale(stage);
    },
    pad: function (r, p) { return { x: r.x - p, y: r.y - p, w: r.w + 2 * p, h: r.h + 2 * p }; },
    center: function (r) { return { x: r.x + r.w / 2, y: r.y + r.h / 2 }; },
  };
  Kin.ui = ui;

  /* ---------------- the contract ---------------- */
  function query() {
    var out = {}, q = (root.location && root.location.search || '').replace(/^\?/, '');
    q.split('&').forEach(function (kv) {
      if (!kv) return;
      var p = kv.split('=');
      out[decodeURIComponent(p[0])] = p.length > 1 ? decodeURIComponent(p[1]) : '1';
    });
    return out;
  }

  function waitImages() {
    var imgs = Array.prototype.slice.call(document.images || []);
    return Promise.all(imgs.map(function (im) {
      if (im.complete && im.naturalWidth) return im.decode ? im.decode().catch(function () {}) : null;
      return new Promise(function (res) { im.addEventListener('load', res, { once: true }); im.addEventListener('error', res, { once: true }); })
        .then(function () { return im.decode ? im.decode().catch(function () {}) : null; });
    }));
  }

  function boxList(spec, t) {
    if (!spec.boxes) return [];
    var b = spec.boxes(t) || [];
    if (Array.isArray(b)) return b;
    return Object.keys(b).map(function (id) { var r = b[id]; return r && { id: id, x: r.x, y: r.y, w: r.w, h: r.h }; }).filter(Boolean);
  }

  /** default on-screen travel: biggest move of any tracked box between t0 and t1 */
  function travelFromBoxes(spec, t0, t1) {
    var steps = 4, total = 0, prev = null, i;
    for (i = 0; i <= steps; i++) {
      var t = t0 + (t1 - t0) * i / steps, cur = {};
      boxList(spec, t).forEach(function (b) { cur[b.id] = b; });
      if (prev) {
        var best = 0;
        Object.keys(cur).forEach(function (id) {
          var a = prev[id], b = cur[id];
          if (!a) return;
          var d = Math.hypot(b.x + b.w / 2 - a.x - a.w / 2, b.y + b.h / 2 - a.y - a.h / 2) + Math.abs(b.w - a.w) / 2 + Math.abs(b.h - a.h) / 2;
          best = Math.max(best, d);
        });
        total += best;
      }
      prev = cur;
    }
    return total; // path length of the fastest box per segment, summed
  }

  Kin.mount = function (spec) {
    var W = spec.width || 1920, H = spec.height || 1080;
    var stage = document.getElementById(spec.stage || 'stage');
    var flags = query();
    stage.style.width = W + 'px'; stage.style.height = H + 'px';
    stage.style.position = 'relative'; stage.style.overflow = 'hidden';
    document.documentElement.style.margin = document.body.style.margin = '0';
    document.body.style.overflow = 'hidden';

    var meta = {
      duration: spec.duration, fps: spec.fps || 30, width: W, height: H,
      keep: spec.keep || [], read: spec.read || [],
      hasBoxes: !!spec.boxes, hasTravel: true, hasCues: !!spec.cues,
    };
    var fontsReady = document.fonts && document.fonts.ready ? document.fonts.ready : Promise.resolve();
    var ready = Promise.all([fontsReady, waitImages(), spec.ready || null]).then(function () { spec.draw(0); return true; });

    var api = {
      version: 1,
      meta: meta,
      ready: ready,
      seek: function (t) {
        spec.draw(t);
        return waitImages().then(function () { return t; });
      },
      boxes: function (t) { return boxList(spec, t); },
      travel: function (t0, t1) { return spec.travel ? spec.travel(t0, t1) : travelFromBoxes(spec, t0, t1); },
      cues: function () {
        var c = typeof spec.cues === 'function' ? spec.cues() : (spec.cues || []);
        return c.slice().sort(function (a, b) { return a.t - b.t; });
      },
      /** rendered text size of every read window's element at time t (stage px) */
      textSizes: function (t) {
        spec.draw(t);
        return meta.read.filter(function (r) { return t >= r.from && t <= r.to; }).map(function (r) {
          var el = document.querySelector(r.selector || ('#' + r.id));
          var words = el ? (el.textContent || '').trim().split(/\s+/).filter(Boolean).length : 0;
          return { id: r.id, px: ui.fontPx(el, stage), words: words, found: !!el };
        });
      },
    };
    root.smoothie = api;

    // live preview / pinned frame
    var live = flags.live === '1', pin = flags.t != null ? parseFloat(flags.t) : null;
    if (live || pin != null) {
      var fit = function () {
        var s = Math.min(root.innerWidth / W, root.innerHeight / H);
        stage.style.transformOrigin = '0 0';
        stage.style.transform = 'translate(' + (root.innerWidth - W * s) / 2 + 'px,' + (root.innerHeight - H * s) / 2 + 'px) scale(' + s + ')';
        document.body.style.background = '#111';
      };
      root.addEventListener('resize', fit); fit();
      var hud = null;
      if (flags.hud === '1') {
        hud = document.createElement('div');
        hud.style.cssText = 'position:fixed;left:8px;bottom:8px;font:12px/1 ui-monospace,monospace;color:#fff;background:rgba(0,0,0,.6);padding:4px 6px;border-radius:4px;z-index:9999';
        document.body.appendChild(hud);
      }
      ready.then(function () {
        if (pin != null) { spec.draw(pin); if (hud) hud.textContent = 't=' + pin.toFixed(3); return; }
        var from = parseFloat(flags.from || 0), to = parseFloat(flags.to || spec.duration), rate = parseFloat(flags.rate || 1);
        var t0 = null;
        var tick = function (now) {
          if (t0 == null) t0 = now;
          var t = from + ((now - t0) / 1000 * rate) % Math.max(0.001, to - from);
          spec.draw(t);
          if (hud) hud.textContent = 't=' + t.toFixed(2);
          requestAnimationFrame(tick);
        };
        requestAnimationFrame(tick);
      });
    }
    return api;
  };
})(typeof window !== 'undefined' ? window : globalThis);
