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
