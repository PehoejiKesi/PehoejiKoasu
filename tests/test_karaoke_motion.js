'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');
const {
  createPlaybackClock,
  computeKaraokeDotPosition,
} = require('../js/karaoke-motion.js');

test('createPlaybackClock interpolates smoothly across 220ms stepped YouTube updates', () => {
  const clock = createPlaybackClock();
  const frameMs = 1000 / 60;
  let lastRaw = 10.0;
  let lastStepMs = 0;
  const outputs = [];

  for (let frame = 0; frame <= 180; frame++) {
    const perfMs = frame * frameMs;
    const trueSec = 10.0 + perfMs / 1000;
    if (perfMs - lastStepMs >= 220) {
      lastRaw = trueSec;
      lastStepMs = perfMs;
    }
    const sec = clock.sample({ rawSec: lastRaw, playing: true, rate: 1, perfMs });
    outputs.push({ sec, trueSec });
  }

  let stagnant = 0;
  let backwards = 0;
  let maxStep = 0;
  let maxErr = 0;
  for (let i = 1; i < outputs.length; i++) {
    const dt = outputs[i].sec - outputs[i - 1].sec;
    if (Math.abs(dt) < 1e-4) stagnant++;
    if (dt < -1e-6) backwards++;
    if (dt > maxStep) maxStep = dt;
    const err = Math.abs(outputs[i].sec - outputs[i].trueSec);
    if (err > maxErr) maxErr = err;
  }

  assert.equal(stagnant, 0, 'expected zero stagnant frames during playback');
  assert.equal(backwards, 0, 'expected strictly monotonic forward playback');
  assert.ok(maxStep < 0.025, `max single-frame step ${maxStep} should stay < 25ms`);
  assert.ok(maxErr < 0.02, `max tracking error ${maxErr} should stay < 20ms`);
});

test('createPlaybackClock slews minor jitter without backwards jumps and snaps on large seeks', () => {
  const clock = createPlaybackClock();
  const frameMs = 1000 / 60;
  let prev = clock.sample({ rawSec: 20.0, playing: true, rate: 1, perfMs: 0 });

  // Advance 240 ms, then inject a YouTube update that is 40 ms behind prediction
  for (let f = 1; f <= 30; f++) {
    const perfMs = f * frameMs;
    const rawSec = f < 14 ? 20.0 : 20.0 + (14 * frameMs) / 1000 - 0.04;
    const cur = clock.sample({ rawSec, playing: true, rate: 1, perfMs });
    assert.ok(cur >= prev - 1e-9, `must not jump backward on minor drift at frame ${f}: ${cur} < ${prev}`);
    prev = cur;
  }

  // External seek backwards by 5 seconds (> snapThresholdSec) must snap immediately
  const snapped = clock.sample({ rawSec: 15.0, playing: true, rate: 1, perfMs: 31 * frameMs });
  assert.ok(Math.abs(snapped - 15.0) < 0.05, `expected immediate snap to 15.0, got ${snapped}`);
});

test('createPlaybackClock notifySeek ignores stale pre-seek YouTube timestamps', () => {
  const clock = createPlaybackClock();
  clock.sample({ rawSec: 45.0, playing: true, rate: 1, perfMs: 0 });

  // Loop or user seek back to 40.0s; YouTube still returns 45.0s for 150ms
  clock.notifySeek(40.0, 100);
  assert.equal(clock.isSeekPending(100), true);

  for (let ms = 116; ms <= 240; ms += 16) {
    const t = clock.sample({ rawSec: 45.0, playing: true, rate: 1, perfMs: ms });
    assert.ok(t >= 40.0 && t < 40.3, `stale 45.0 must not snap clock back; got ${t}`);
  }

  // Once YouTube reports ~40.16s, seek settles cleanly
  const settled = clock.sample({ rawSec: 40.16, playing: true, rate: 1, perfMs: 260 });
  assert.equal(clock.isSeekPending(260), false);
  assert.ok(Math.abs(settled - 40.16) < 0.06, `expected settled time near 40.16, got ${settled}`);
});

test('createPlaybackClock respects playbackRate changes and clamps runaway stalls', () => {
  const clock = createPlaybackClock({ maxExtrapolationSec: 0.45 });
  clock.sample({ rawSec: 5.0, playing: true, rate: 0.75, perfMs: 0 });
  const t1 = clock.sample({ rawSec: 5.0, playing: true, rate: 0.75, perfMs: 200 });
  assert.ok(Math.abs(t1 - 5.15) < 0.02, `expected 0.75x advance to ~5.15, got ${t1}`);

  // Switch to 1.25x mid-playback without discontinuity
  clock.setRate(1.25, 200);
  const t2 = clock.sample({ rawSec: 5.0, playing: true, rate: 1.25, perfMs: 360 });
  assert.ok(t2 > t1 && t2 <= 5.45 + 1e-6, `expected smooth 1.25x advance, got ${t2}`);

  // Freeze rawSec for 2 seconds -> must clamp at lastRaw + maxExtrapolationSec (5.45)
  let stalled = t2;
  for (let ms = 400; ms <= 2000; ms += 16) {
    stalled = clock.sample({ rawSec: 5.0, playing: true, rate: 1.25, perfMs: ms });
  }
  assert.ok(stalled <= 5.45 + 1e-6, `clock must clamp during stall, got ${stalled}`);
  assert.ok(stalled >= 5.40, `clock should reach clamp smoothly, got ${stalled}`);
});

test('computeKaraokeDotPosition hops continuously across inter-syllable gaps and SOFA stubs', () => {
  const syllables = [
    // Legacy SOFA 30ms stub followed by 370ms gap
    { text: 'hō͘', start: 10.0, end: 10.03 },
    // Normal consonant gap (150ms)
    { text: 'góa', start: 10.40, end: 10.65 },
    // Contiguous syllable (0ms gap)
    { text: 'pài', start: 10.80, end: 11.10 },
    { text: 'thok', start: 11.10, end: 11.40 },
  ];
  const layoutItems = [
    { centerX: 100, restY: 40, arcHeight: 11, rowIndex: 0 },
    { centerX: 180, restY: 41, arcHeight: 11, rowIndex: 0 },
    { centerX: 260, restY: 40, arcHeight: 11, rowIndex: 0 },
    { centerX: 340, restY: 40, arcHeight: 11, rowIndex: 0 },
  ];

  // Sample at 60 fps across all 4 syllables and verify zero teleports or backwards x jumps
  let prevPos = null;
  let maxDx = 0;
  let peakedAboveRest = false;

  for (let t = 10.0; t <= 11.35; t += 1 / 60) {
    const idx = syllables.findLastIndex((u) => u.start <= t);
    const pos = computeKaraokeDotPosition({
      syllables,
      layoutItems,
      index: idx,
      clockSec: t,
      isPlaying: true,
      reducedMotion: false,
    });
    assert.ok(pos && Number.isFinite(pos.x) && Number.isFinite(pos.y));
    if (pos.y < 33) peakedAboveRest = true;
    if (prevPos) {
      const dx = pos.x - prevPos.x;
      assert.ok(dx >= -0.01, `dot must not move backward on same row at t=${t.toFixed(3)}: dx=${dx}`);
      if (dx > maxDx) maxDx = dx;
    }
    prevPos = pos;
  }

  assert.ok(peakedAboveRest, 'dot should lift in a parabolic arc between syllables');
  assert.ok(maxDx < 8, `max single-frame dx (${maxDx.toFixed(2)}px) must have zero teleports`);
});

test('computeKaraokeDotPosition holds calmly on long pauses then lands on beat without teleporting', () => {
  const syllables = [
    { text: 'niû', start: 1.0, end: 1.1 },
    { text: 'hō͘', start: 3.0, end: 3.3 },
  ];
  const layoutItems = [
    { centerX: 100, restY: 50, arcHeight: 11, rowIndex: 0 },
    { centerX: 200, restY: 50, arcHeight: 11, rowIndex: 0 },
  ];

  // Mid-pause at t=1.8s: held calmly on syllable 0 and marked resting
  const midPause = computeKaraokeDotPosition({
    syllables,
    layoutItems,
    index: 0,
    clockSec: 1.8,
    isPlaying: true,
    reducedMotion: false,
  });
  assert.equal(midPause.x, 100);
  assert.equal(midPause.y, 50);
  assert.equal(midPause.resting, true);

  // Pre-landing hop right before t=3.0s reaches next syllable smoothly
  const preLand = computeKaraokeDotPosition({
    syllables,
    layoutItems,
    index: 0,
    clockSec: 2.98,
    isPlaying: true,
    reducedMotion: false,
  });
  assert.ok(preLand.x > 190 && preLand.x < 200, `expected smooth arrival near 200, got ${preLand.x}`);
  assert.equal(preLand.resting, false);
});

test('computeKaraokeDotPosition handles rests, row wraps, zero-duration, paused, and reduced-motion', () => {
  const syllables = [
    { text: 'ah', start: 1.0, end: 2.5, rests: [{ start: 1.4, end: 2.0 }] },
    { text: 'lâi', start: 2.5, end: 2.5 }, // degenerate zero-duration edge case
    { text: 'khì', start: 2.5, end: 2.8 },
  ];
  const layoutItems = [
    { centerX: 300, restY: 40, arcHeight: 10, rowIndex: 0 },
    { centerX: 60, restY: 110, arcHeight: 10, rowIndex: 1 },
    { centerX: 140, restY: 110, arcHeight: 10, rowIndex: 1 },
  ];

  // Inside explicit rest -> rests calmly on syllable 0
  const inRest = computeKaraokeDotPosition({
    syllables,
    layoutItems,
    index: 0,
    clockSec: 1.7,
    isPlaying: true,
    reducedMotion: false,
  });
  assert.deepEqual(inRest, { x: 300, y: 40, resting: true });

  // Row wrap on syllable 0 after rest -> stays at centerX=300 (no backward sweep across row 0)
  const beforeWrap = computeKaraokeDotPosition({
    syllables,
    layoutItems,
    index: 0,
    clockSec: 2.2,
    isPlaying: true,
    reducedMotion: false,
  });
  assert.equal(beforeWrap.x, 300);
  assert.ok(beforeWrap.y < 40, 'should perform gentle local arc before row wrap');

  // Degenerate zero-duration syllable -> finite coordinates, no NaN
  const zeroDur = computeKaraokeDotPosition({
    syllables,
    layoutItems,
    index: 1,
    clockSec: 2.5,
    isPlaying: true,
    reducedMotion: false,
  });
  assert.deepEqual(zeroDur, { x: 60, y: 110, resting: false });

  // Paused and reduced-motion stay pinned at restY
  const paused = computeKaraokeDotPosition({
    syllables,
    layoutItems,
    index: 0,
    clockSec: 1.2,
    isPlaying: false,
    reducedMotion: false,
  });
  assert.deepEqual(paused, { x: 300, y: 40, resting: true });

  const reduced = computeKaraokeDotPosition({
    syllables,
    layoutItems,
    index: 0,
    clockSec: 1.2,
    isPlaying: true,
    reducedMotion: true,
  });
  assert.deepEqual(reduced, { x: 300, y: 40, resting: false });
});
