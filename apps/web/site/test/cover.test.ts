import assert from "node:assert/strict";
import { test } from "node:test";
import { COLS, Cover, ROWS, STEP } from "../browser/cover.ts";

test("a lifted cover stays bound, clears the desk and falls on the side reached after release", () => {
  for (const { width, drag, frames, grip, side } of [
    { width: 853 - (722 + (11 * (638 - 558)) / 119), drag: 78, frames: 12, grip: (638 - 558) / 119, side: "closed" },
    { width: 676 - (510 + (19 * (608 - 518)) / 119), drag: 280, frames: 20, grip: (608 - 518) / 119, side: "open" },
  ]) {
    const cover = new Cover();
    const p = cover.position;
    const initial = p.slice();
    const advance = (angle: number | null) => {
      cover.step(angle, grip);
      for (let i = 2; i < p.length; i += 3) assert.ok(p[i] >= 0);
      for (let y = 0; y <= ROWS; y++) {
        const i = y * (COLS + 1) * 3;
        assert.deepEqual(p.subarray(i, i + 3), initial.subarray(i, i + 3));
      }
    };
    const ticks = Math.round(frames / (24 * STEP));
    for (let i = 1; i <= ticks; i++) {
      const t = Math.ceil((i * frames) / ticks) / frames;
      const progress = side === "closed" ? (1 - Math.cos(Math.PI * t)) / 2 : t;
      advance(Math.acos(Math.max(-0.94, 1 - (drag * progress) / width)));
    }
    if (side === "closed") for (let i = 0; i < 7 / (24 * STEP); i++) advance(Math.acos(1 - drag / width));
    assert.equal(cover.landed(), null);
    for (let i = 0; i < 2 / STEP && !cover.landed(); i++) advance(null);
    assert.equal(cover.landed(), side);
  }
});
