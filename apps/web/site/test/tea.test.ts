import assert from "node:assert/strict";
import { test } from "node:test";
import { Tea, HEIGHT, DT, PEARL, LEVEL, radius } from "../browser/tea.ts";

const slope = (tea: Tea) => (tea.surface(0.04) - tea.surface(-0.04)) / 0.08;

test("tea stays level in the room under sustained tilt and keeps oscillating after the glass has landed", () => {
  const tea = new Tea();
  const tilt = Math.atan2(25, 260);
  for (let t = 0; t < 3; t += DT) tea.step(tilt);
  assert.ok(Math.abs(slope(tea) - Math.tan(tea.angle)) < 0.005);
  const free = [];
  for (let t = 0; t < 3; t += DT) {
    tea.step(null);
    if (!tea.angle && !tea.velocity) free.push(slope(tea));
  }
  assert.ok(Math.max(...free) > 0.04 && Math.min(...free) < -0.04);
  assert.equal(tea.angle, 0);
  assert.ok(Math.abs(slope(tea)) < 0.005);
});

test("repeated taps set the pearls rolling inside the glass without spilling or letting beads through each other", () => {
  const tea = new Tea();
  const start = tea.pearls.map((p) => p.x);
  let travel = 0;
  for (let tick = 0; tick < 540; tick++) {
    if (tick % 30 === 0) tea.tap();
    tea.step(null);
    for (const x of [-radius(LEVEL), 0, radius(LEVEL)]) assert.ok(tea.surface(x) < HEIGHT);
    for (const [i, a] of tea.pearls.entries()) {
      travel = Math.max(travel, Math.abs(a.x - start[i]));
      assert.ok(a.y >= PEARL && a.y < tea.surface(a.x) - PEARL);
      assert.ok(Math.hypot(a.x, a.z) + PEARL <= radius(a.y));
      for (let j = 0; j < i; j++) {
        const b = tea.pearls[j];
        assert.ok(Math.hypot(a.x - b.x, a.y - b.y, a.z - b.z) >= 2 * PEARL - 0.0003);
      }
    }
  }
  assert.ok(travel > PEARL);
});

test("one tap gives the glass a small single rock and leaves the motion in the milk", () => {
  const tea = new Tea();
  tea.tap();
  let duration = 0,
    peak = 0,
    wave = 0;
  for (let t = 0; t < 0.5; t += DT) {
    tea.step(null);
    if (tea.angle > 0.005) duration += DT;
    peak = Math.max(peak, Math.abs(tea.angle));
    if (t > 0.17) {
      assert.equal(tea.angle, 0);
      wave = Math.max(wave, Math.abs(tea.surface(0.04) - tea.surface(-0.04)));
    }
  }
  assert.ok(duration > 2 / 24);
  assert.ok(peak > 0.01 && peak < 0.03);
  assert.ok(wave > 0.003 && wave < 0.01);
});

test("a quick reversal sends a wave around the straw, throws drops and leaves a film that drains into the drink", () => {
  const tea = new Tea();
  let relief = 0,
    clearance = 0,
    trail = 0,
    wet = 0;
  const { film, drops } = tea.liquid;
  for (let tick = 0; tick < 900; tick++) {
    const frame = Math.floor(tick / 6) + 1;
    tea.step(frame <= 27 ? Math.atan2(36 * Math.sin((Math.PI * frame) / 5.3), 260) : null);
    relief = Math.max(relief, Math.abs(tea.surface(-0.025, 0.02) - tea.surface(-0.025, -0.02)));
    for (const d of drops) {
      assert.ok(Math.hypot(d.x, d.z) + d.r < radius(d.y));
      assert.ok(d.y + d.r < HEIGHT);
      if (d.wall) trail = Math.max(trail, d.top - d.y);
      else clearance = Math.max(clearance, d.y - tea.surface(d.x, d.z));
    }
    for (const f of film) wet = Math.max(wet, f.height - f.surface);
    if (tick === 90) assert.ok(film.some((f) => f.height > f.surface + 0.001));
  }
  assert.ok(relief > 0.001);
  assert.ok(clearance > 0.003);
  assert.ok(trail > 0.003);
  assert.ok(wet > 0.005);
  assert.equal(drops.length, 0);
  for (const f of film) assert.ok(Math.abs(f.height - LEVEL) < 0.0001);
});

test("holding the glass still creates neither new drops nor a permanent ripple", () => {
  const tea = new Tea();
  for (let i = 0; i < 540; i++) tea.step(0);
  assert.equal(tea.liquid.drops.length, 0);
  for (const f of tea.liquid.film) assert.equal(f.height, LEVEL);
});
