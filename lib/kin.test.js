// Run: node lib/kin.test.js   (no dependencies)
'use strict';
const Kin = require('./kin.js');

let pass = 0, fail = 0;
function ok(name, cond, extra) {
  if (cond) { pass++; } else { fail++; console.log('FAIL', name, extra === undefined ? '' : extra); }
}
const near = (a, b, eps) => Math.abs(a - b) <= (eps == null ? 1e-6 : eps);

// easing endpoints and monotonic shape
for (const [name, fn] of Object.entries(Kin.ease)) {
  ok('ease ' + name + ' starts at 0', near(fn(0), 0, 1e-3), fn(0));
  ok('ease ' + name + ' ends at 1', near(fn(1), 1, 1e-3), fn(1));
}
ok('expoOut is front-loaded', Kin.ease.expoOut(0.3) > 0.85);
ok('cubicInOut symmetric', near(Kin.ease.cubicInOut(0.25) + Kin.ease.cubicInOut(0.75), 1));
ok('sineInOut symmetric', near(Kin.ease.sineInOut(0.2) + Kin.ease.sineInOut(0.8), 1));
ok('expoInOut midpoint', near(Kin.ease.expoInOut(0.5), 0.5));

// spring: starts at 0, ends at 1, overshoots when underdamped, not when overdamped
for (const damp of [0.2, 0.5, 1, 1.6]) {
  const o = { freq: 2, damp };
  ok('spring(' + damp + ') at 0', Kin.spring(0, o) === 0);
  ok('spring(' + damp + ') ends at 1', near(Kin.spring(10, o), 1, 1e-4), Kin.spring(10, o));
  const st = Kin.settleTime(o);
  ok('settleTime(' + damp + ') positive & finite', st > 0 && st < 30, st);
  let after = 0; for (let t = st; t < st + 3; t += 0.01) after = Math.max(after, Math.abs(1 - Kin.spring(t, o)));
  ok('spring(' + damp + ') stays settled after settleTime', after <= 0.0051, after);
}
let peak = 0; for (let t = 0; t < 3; t += 0.001) peak = Math.max(peak, Kin.spring(t, { freq: 2, damp: 0.3 }));
ok('underdamped spring overshoots', peak > 1.2, peak);
peak = 0; for (let t = 0; t < 5; t += 0.001) peak = Math.max(peak, Kin.spring(t, { freq: 2, damp: 1.5 }));
ok('overdamped spring never overshoots', peak <= 1 + 1e-9, peak);
ok('lower damping settles slower', Kin.settleTime({ freq: 2, damp: 0.2 }) > Kin.settleTime({ freq: 2, damp: 0.7 }));
// spring continuity (closed form must be smooth)
let jump = 0; for (let t = 0; t < 2; t += 0.001) jump = Math.max(jump, Math.abs(Kin.spring(t + 0.001, { freq: 3, damp: 0.4 }) - Kin.spring(t, { freq: 3, damp: 0.4 })));
ok('spring continuous', jump < 0.05, jump);

// determinism: same inputs -> same outputs, independent of call order
const sample = (t) => JSON.stringify([
  Kin.riseWord(t, 0.2, 3), Kin.dropLetter(t, 0.1, 2), Kin.bounceIn(t, 0.3), Kin.shake(t, 0.5),
  Kin.slowPush(t), Kin.typewriter(t, 0.1, 'hello world'), Kin.arcHop(t, 0, 1, { x: 0, y: 0 }, { x: 100, y: 0 }),
]);
const ts = [0, 0.13, 0.5, 0.77, 1.2, 2.9];
const forward = ts.map(sample);
const backward = ts.slice().reverse().map(sample).reverse();
ok('seek order does not matter', JSON.stringify(forward) === JSON.stringify(backward));
const r1 = Kin.rng(42), r2 = Kin.rng(42), r3 = Kin.rng(43);
const s1 = [], s2 = [], s3 = [];
for (let i = 0; i < 50; i++) { s1.push(r1.next()); s2.push(r2.next()); s3.push(r3.next()); }
ok('rng deterministic', JSON.stringify(s1) === JSON.stringify(s2));
ok('rng seed changes stream', JSON.stringify(s1) !== JSON.stringify(s3));
ok('rng in [0,1)', s1.every((v) => v >= 0 && v < 1));
let nmax = 0; for (let x = 0; x < 20; x += 0.01) nmax = Math.max(nmax, Math.abs(Kin.noise1(5, x)));
ok('noise1 bounded', nmax <= 1 + 1e-9, nmax);
ok('noise1 continuous', Math.abs(Kin.noise1(5, 3.999) - Kin.noise1(5, 4.001)) < 0.02);

// presim: integration done once, sampled by time; matches analytic free fall
const fall = Kin.presim([0, 0], (s, dt) => [s[0] + s[1] * dt, s[1] + 9.81 * dt], 2, 1000);
ok('presim close to analytic', near(fall(1)[0], 0.5 * 9.81, 0.02), fall(1)[0]);
ok('presim sampling repeatable', fall(1.2345)[0] === fall(1.2345)[0]);

// entrances end where they should
ok('riseWord lands', near(Kin.riseWord(5, 0, 2).y, 0, 1e-3) && Kin.riseWord(5, 0, 2).opacity === 1);
ok('riseWord hidden before start', Kin.riseWord(0, 1, 0).opacity === 0);
const ld = Kin.dropLetter(10, 0, 0);
ok('dropLetter settles', near(ld.y, 0) && near(ld.sy, 1, 1e-3) && near(ld.sx, 1, 1e-3));
const land = Kin.dropLetter(0.33, 0, 0, { fall: 0.32 });
ok('dropLetter squashes on landing', land.sy < 1 && land.sx > 1, land);
ok('bounceIn ends at scale 1', near(Kin.bounceIn(10, 0).scale, 1, 1e-4));
ok('exitUp gone', Kin.exitUp(5, 0).opacity === 0);
ok('maskReveal full', Kin.maskReveal(5, 0).reveal === 1);
const ty = Kin.typewriter(0.5, 0, 'abcdefghij', { cps: 10 });
ok('typewriter count', ty.count === 5 && ty.text === 'abcde', ty);
ok('typewriter done', Kin.typewriter(5, 0, 'abc').done);
ok('typewriterTimes skip spaces', Kin.typewriterTimes(0, 'a b', { cps: 10 }).length === 2);

// carries
const A = { x: 0, y: 0, w: 10, h: 10, r: 0 }, B = { x: 100, y: 50, w: 200, h: 100, r: 20 };
const bm = Kin.boxMorph(2, 0, 1, A, B);
ok('boxMorph reaches target', near(bm.x, 100) && near(bm.w, 200) && near(bm.r, 20));
ok('boxMorph starts at source', near(Kin.boxMorph(0, 0, 1, A, B).w, 10));
const cr = Kin.circleReveal(1, 0, 1, 0, 0, 300, 400);
ok('circleReveal covers frame', near(cr.r, 500));
const zi = Kin.zoomInto(1, 0, 1, { x: 100, y: 100, w: 192, h: 108 }, { w: 1920, h: 1080 }, { fill: 1 });
ok('zoomInto fills', near(zi.zoom, 10) && near(zi.x, 196) && near(zi.y, 154), zi);
const ah = Kin.arcHop(0.5, 0, 1, { x: 0, y: 0 }, { x: 100, y: 0 }, { height: 50 });
ok('arcHop apex', near(ah.y, -50) && near(ah.x, 50), ah);
const g = Kin.converge(5, 0, 1, [{ x: 0, y: 0 }, { x: 10, y: 10 }], { x: 5, y: 5 }, { keep: true });
ok('converge converges', g.every((p) => near(p.x, 5) && near(p.y, 5)));
ok('ringSeal closes', Kin.ringSeal(5, 0, 1).sweep === 1);

// contact
ok('impact rests', near(Kin.impact(5, 0).sx, 1, 1e-6) && Kin.impact(-1, 0).ringOpacity === 0);
ok('press dips then returns', Kin.press(0.07, 0).scale < 0.96 && near(Kin.press(5, 0).scale, 1, 1e-3));

// camera
const keys = [{ t: 0, x: 0, y: 0, zoom: 1 }, { t: 1, x: 100, y: 0, zoom: 4, ease: 'linear' }];
const c = Kin.camAt(keys, 0.5);
ok('camAt interpolates x', near(c.x, 50));
ok('camAt zoom in log space', near(c.zoom, 2), c.zoom);
ok('camAt clamps', Kin.camAt(keys, 9).zoom === 4 && Kin.camAt(keys, -1).x === 0);
const px = Kin.parallax({ x: 1060, y: 540, zoom: 4, rot: 0 }, 0.5, { w: 1920, h: 1080 });
ok('parallax halves the move', near(px.x, 1010) && near(px.zoom, 2));
ok('shake decays to zero', Kin.shake(10, 0).x === 0);
const pr = Kin.camProject({ x: 960, y: 540, zoom: 2 }, { x: 960, y: 540, w: 10, h: 10 }, { w: 1920, h: 1080 });
ok('camProject centre', near(pr.x, 960) && near(pr.w, 20));
ok('camCSS string', /scale\(2\)/.test(Kin.camCSS({ x: 0, y: 0, zoom: 2 }, { w: 100, h: 100 })));

// no Math.random anywhere in the library source
const src = require('fs').readFileSync(__dirname + '/kin.js', 'utf8') + require('fs').readFileSync(__dirname + '/stage.js', 'utf8');
ok('library never calls Math.random', !/Math\.random/.test(src));

console.log(`kin tests: ${pass} passed, ${fail} failed`);
process.exit(fail ? 1 : 0);
