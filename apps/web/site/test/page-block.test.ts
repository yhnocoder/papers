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

test("loose leaves open at different rates, stay ordered between nodes and settle back on the desk", () => {
  const block = new PageBlock(false, 17);
  let largest = 0;
  const above = (a: (typeof block.leaves)[number], b: (typeof block.leaves)[number], order: number) => {
    let j = 1;
    for (let i = 1; i <= SEGMENTS; i++) {
      while (j <= SEGMENTS && b.x[j] < a.x[i]) j++;
      if (j > SEGMENTS) break;
      const at = b.drop[j - 1] + (a.x[i] - b.x[j - 1]) * Math.tan(b.angle[j - 1]);
      assert.ok((a.drop[i] - at) * order < 1e-9);
    }
  };
  for (const back of [false, true]) {
    for (let tick = 1; tick <= 256; tick++) {
      const t = tick * STEP;
      const travel = Math.min(t / 1.42, 1);
      const open = smooth((t - (back ? 0.56 : 0.1)) / 0.68);
      block.step(smooth(back ? 1 - travel : travel), Math.PI * (back ? 1 - open : open));
      if (!back && tick === 144) {
        const front = block.leaves[0],
          middle = block.leaves[Math.floor(block.leaves.length / 3)];
        const last = block.leaves.at(-1)!;
        assert.ok(middle.drop[SEGMENTS] - front.drop[SEGMENTS] > last.drop[SEGMENTS] - middle.drop[SEGMENTS]);
        for (let j = 1; j < block.leaves.length; j++) {
          const over = block.leaves[j - 1],
            under = block.leaves[j];
          assert.equal(over.gap(under, 0), 0);
          for (let i = 1; i <= SEGMENTS; i++) {
            const separation = Math.hypot(under.x[i] - over.x[i], under.drop[i] - over.drop[i]);
            assert.ok(over.gap(under, i) <= separation + 1e-12);
          }
        }
      }
      for (const [k, page] of block.leaves.entries()) {
        assert.equal(page.x[0], 0);
        assert.equal(page.drop[0], 0);
        for (let i = 1; i <= SEGMENTS; i++)
          assert.ok(Math.abs(Math.hypot(page.x[i] - page.x[i - 1], page.drop[i] - page.drop[i - 1]) - WIDTH / SEGMENTS) < 1e-10);
        if (!k) continue;
        const upper = block.leaves[k - 1];
        above(upper, page, 1);
        above(page, upper, -1);
        largest = Math.max(largest, page.drop[SEGMENTS] - upper.drop[SEGMENTS]);
      }
    }
  }
  assert.ok(largest > 0.001);
  for (const leaf of block.leaves) assert.ok(leaf.drop.every((h) => Math.abs(h) < 0.0001));
});
