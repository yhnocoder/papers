import assert from "node:assert/strict";
import { test } from "node:test";
import { STEP, WIDTH } from "../browser/cover.ts";
import { PageBlock, SEGMENTS } from "../browser/page-block.ts";
import { smooth } from "../browser/room-camera.ts";

test("the unsupported paper bends away from the binding and meets the desk without stretching", () => {
  const block = new PageBlock();
  for (const back of [false, true]) {
    for (let i = 0; i <= 256; i++) {
      const lift = smooth((back ? 256 - i : i) / 256);
      block.step(lift, Math.PI * smooth(lift / 0.5));
      assert.equal(block.x[0], 0);
      assert.equal(block.drop[0], 0);
      for (let j = 1; j <= SEGMENTS; j++) {
        const length = Math.hypot(block.x[j] - block.x[j - 1], block.drop[j] - block.drop[j - 1]);
        assert.ok(Math.abs(length - WIDTH / SEGMENTS) < 1e-10);
        assert.ok(block.drop[j] * Math.cos((lift * Math.PI) / 2) <= 0.34 * lift + 1e-10);
      }
      if (i === 128) {
        assert.ok(block.drop[1] < 0);
        assert.ok(block.drop[SEGMENTS] > 0);
        assert.ok(block.drop[SEGMENTS] > 2 * block.drop[SEGMENTS / 2]);
      }
    }
  }
  const sheetThickness = 0.0001;
  assert.ok(block.drop.every((offset) => Math.abs(offset) < sheetThickness));
});

test("under a small steady normal load the tip approaches the Euler–Bernoulli cantilever deflection", () => {
  const block = new PageBlock(true);
  const load = 0.102 * 9.80665 * Math.cos((0.98 * Math.PI) / 2);
  const expected = (load * WIDTH ** 3) / (8 * 0.0045);
  for (let t = 0; t < 3; t += STEP) block.step(1 - 0.02 * smooth(t));
  assert.ok(Math.abs(block.drop[SEGMENTS] / expected - 1) < 0.02);
});
