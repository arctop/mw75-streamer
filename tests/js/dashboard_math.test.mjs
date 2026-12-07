// Unit tests for the dashboard's signal math (display filters, smooth playout). They load
// the page's pure-helper script (the MW75 namespace) from dashboard.html.
// Run: node --test tests/js/   (tests/test_dashboard_js.py runs them under pytest)
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';
import vm from 'node:vm';

const html = readFileSync(new URL('../../mw75_streamer/web/dashboard.html', import.meta.url), 'utf8');
const src = html.match(/<script>\s*(\/\/ Pure helpers[\s\S]*?)<\/script>/)[1];
const M = vm.runInNewContext(`${src}\nMW75`, { globalThis: {} });
const FS = M.FS;

/** |H(f)| of a cascade of biquad sections. */
function gain(sections, f) {
  const w = (2 * Math.PI * f) / FS;
  let g = 1;
  for (const [b0, b1, b2, a1, a2] of sections) {
    const re = (c0, c1, c2) => c0 + c1 * Math.cos(w) + c2 * Math.cos(2 * w);
    const im = (c1, c2) => -c1 * Math.sin(w) - c2 * Math.sin(2 * w);
    g *= Math.hypot(re(b0, b1, b2), im(b1, b2)) / Math.hypot(re(1, a1, a2), im(a1, a2));
  }
  return g;
}

/** Amplitude of the f Hz component of y (least squares over whole cycles). */
function amplitude(y, f, n0 = 0) {
  let c = 0, s = 0, n = 0;
  for (let i = 0; i < y.length; i++) {
    if (!Number.isFinite(y[i])) continue;
    const ph = (2 * Math.PI * f * (n0 + i)) / FS;
    c += y[i] * Math.cos(ph); s += y[i] * Math.sin(ph); n++;
  }
  return (2 * Math.hypot(c, s)) / n;
}

// A headset whose sample clock runs at 498.04 Hz, as measured on a real MW75: 60 Hz mains
// then repeats every 500 / 60.236 samples.
const HUM = (60 * FS) / 498.04;

/** EEG-like test signal: DC offset, 10 Hz rhythm, mains hum and its second harmonic. */
const signal = (i, hum = HUM) => -126000 + 20 * Math.sin((2 * Math.PI * 10 * i) / FS)
  + 500 * Math.sin((2 * Math.PI * hum * i) / FS + 1) + 80 * Math.sin((2 * Math.PI * 2 * hum * i) / FS + 2);

/** Run a ChannelFilter over n samples, dropping those where drop(i) is true. */
function run(filter, n, drop = () => false, hum = HUM) {
  const y = new Float64Array(n).fill(NaN), bridged = new Uint8Array(n);
  const out = (i, v, b) => { y[i] = v; bridged[i] = b ? 1 : 0; };
  for (let i = 0; i < n; i++) if (!drop(i)) filter.push(i, signal(i, hum), out);
  return { y, bridged };
}

test('band-pass presets have Butterworth responses', () => {
  const [hpHz, lpHz] = M.FILTERS.bp45;
  const lp = M.butterworth('lp', 4, lpHz, FS), hp = M.butterworth('hp', 2, hpHz, FS);
  assert.ok(Math.abs(gain(lp, 10) - 1) < 0.005);
  assert.ok(Math.abs(gain(lp, 45) - Math.SQRT1_2) < 0.01);
  assert.ok(gain(lp, 60) < 0.3); // -11 dB: the mains canceller does the rest
  assert.ok(gain(lp, 120) < 0.01); // -41 dB
  assert.ok(gain(hp, 0.01) < 0.001);
  assert.ok(Math.abs(gain(hp, 0.5) - Math.SQRT1_2) < 0.01);
  assert.ok(Math.abs(gain(hp, 10) - 1) < 0.001);
});

for (const [name, hum] of [['exactly 60 Hz', 60], ['60 Hz on a slow headset clock', HUM], ['50 Hz on a fast clock', (50 * FS) / 501.5]]) {
  test(`the mains canceller removes hum (${name}) and keeps the EEG`, () => {
    const { y } = run(new M.ChannelFilter(FS, 0.5, 0, M.MAINS.both), 8 * FS, () => false, hum);
    const last = y.slice(5 * FS); // after it has locked on
    // 500 µV in, well under 1 µV out (a mean taken before cancelling once left 0.5%)
    assert.ok(amplitude(last, hum, 5 * FS) < 0.5, `hum left: ${amplitude(last, hum, 5 * FS)}`);
    assert.ok(amplitude(last, 2 * hum, 5 * FS) < 0.5);
    assert.ok(Math.abs(amplitude(last, 10, 5 * FS) - 20) < 1);
    assert.ok(Math.abs(last.reduce((a, b) => a + b, 0) / last.length) < 2, 'the high-pass removes the offset');
  });
}

test('without frequency tracking the hum would leak (guards the test signal)', () => {
  // A plain 0.8 Hz-wide canceller at 60.000 Hz leaves much of a 60.24 Hz hum.
  const f = new M.ChannelFilter(FS, 0.5, 0, M.MAINS[60]);
  f.track = () => {};
  const { y } = run(f, 8 * FS);
  assert.ok(amplitude(y.slice(5 * FS), HUM, 5 * FS) > 100);
});

test('the canceller stays in phase across dropped packets', () => {
  // Like a lossy Bluetooth link: about 20% of samples lost, in runs of 2 to 45.
  const lost = new Uint8Array(12 * FS);
  let seed = 7;
  const rnd = () => ((seed = (seed * 1103515245 + 12345) % 2147483648) / 2147483648);
  for (let i = 0; i < lost.length;) {
    i += 10 + Math.floor(rnd() * 120);
    const len = 2 + Math.floor(rnd() * 44);
    for (let k = 0; k < len && i < lost.length; k++, i++) lost[i] = 1;
  }
  const { y } = run(new M.ChannelFilter(FS, 0.5, 45, M.MAINS.both), lost.length, (i) => lost[i]);
  const tail = y.slice(6 * FS);
  assert.ok(amplitude(tail, HUM, 6 * FS) < 3, `hum left: ${amplitude(tail, HUM, 6 * FS)}`);
  assert.ok(Math.abs(amplitude(tail, 10, 6 * FS) - 20) < 2.5);
});

test('short gaps are bridged and flagged, long ones are not', () => {
  const gapAt = 2 * FS;
  for (const [len, expectBridged] of [[10, true], [M.BRIDGE_MAX, true], [M.BRIDGE_MAX + 5, false], [400, false]]) {
    const { y, bridged } = run(new M.ChannelFilter(FS, 0.5, 45, M.MAINS.both), 4 * FS, (i) => i >= gapAt && i < gapAt + len);
    for (let i = gapAt; i < gapAt + len; i++) {
      assert.equal(Number.isFinite(y[i]), expectBridged, `gap ${len}, sample ${i}`);
      assert.equal(bridged[i], expectBridged ? 1 : 0);
    }
    assert.equal(bridged[gapAt + len], 0);
    assert.ok(Number.isFinite(y[gapAt + len]));
  }
});

test('a restart after a long gap settles at once', () => {
  const { y } = run(new M.ChannelFilter(FS, 0.5, 45, M.MAINS.off), 3 * FS, (i) => i >= FS && i < 2 * FS);
  // The high-pass restarts from its steady state, so the 126 mV offset never shows up.
  for (let i = 2 * FS; i < 3 * FS; i++) assert.ok(Math.abs(y[i]) < 700, `sample ${i}: ${y[i]}`);
});

test('raw and DC presets pass values through', () => {
  const { y } = run(new M.ChannelFilter(FS, ...M.FILTERS.raw, M.MAINS.off), FS);
  for (let i = 0; i < FS; i++) assert.ok(Math.abs(y[i] - signal(i)) < 1e-6);
});

test('playout scrolls evenly when data arrives in bursts', () => {
  const p = M.newPlayout(FS), frame = 1000 / 60;
  let head = 0, nextBurst = 0, seed = 3, prev = null, dry = 0, frames = 0;
  const rnd = () => ((seed = (seed * 1103515245 + 12345) % 2147483648) / 2147483648);
  for (let t = 0; t < 30000; t += frame) {
    while (nextBurst <= t) { // bursts of 2 to 22 packets after 2 to 67 ms, 500 per second on average
      const wait = 2 + rnd() * 65;
      head += Math.round((wait * FS) / 1000);
      nextBurst += wait;
    }
    M.stepPlayout(p, head, frame / 1000, FS, true);
    assert.ok(p.x <= head, 'never draws samples that have not arrived');
    if (t > 3000) {
      frames++;
      if (p.dry) dry++;
      const step = p.x - prev, nominal = (FS * frame) / 1000;
      assert.ok(step >= 0.85 * nominal && step <= 1.15 * nominal, `step ${step.toFixed(2)} at ${t.toFixed(0)} ms`);
    }
    prev = p.x;
  }
  assert.ok(dry < frames * 0.002, `${dry} of ${frames} frames ran out of data`);
  assert.ok(p.lat <= 0.3 * FS, `delay ${p.lat / FS} s`);
});

test('playout jumps after a pause and holds when the stream stops', () => {
  const p = M.newPlayout(FS);
  M.stepPlayout(p, 1000, 0.016, FS, true);
  assert.equal(p.x, 1000 - p.lat);
  M.stepPlayout(p, 5000, 0.016, FS, true); // far behind: jump
  assert.equal(p.x, 5000 - p.lat);
  for (let i = 0; i < 100; i++) M.stepPlayout(p, 5000, 0.016, FS, false);
  assert.equal(p.x, 5000);
  assert.ok(p.dry);
});
