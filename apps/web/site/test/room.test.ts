import assert from "node:assert/strict";
import { test } from "node:test";
import { books, projection } from "../browser/room-camera.ts";

function screen(matrix: number[], x: number, y: number, z = 0) {
  const w = matrix[3] * x + matrix[7] * y + matrix[11] * z + matrix[15];
  assert.ok(w > 0);
  return [0, 1].map((i) => (matrix[i] * x + matrix[i + 4] * y + matrix[i + 8] * z + matrix[i + 12]) / w);
}

function aligned(actual: number[], expected: number[]) {
  for (const [i, p] of actual.entries()) assert.ok(Math.abs(p - expected[i]) < 0.01, `${p} vs ${expected[i]}`);
}

test("the resting right page meets each photographed cover even when the desk is scrolled", () => {
  for (const rect of [
    { left: 0, top: 0, width: 1280, height: 720 },
    { left: -555, top: 0, width: 1500, height: 844 },
  ]) {
    for (const [i, cover] of books.entries()) {
      const matrix = projection(i, rect, 1280, 720, 658 / 920, 0);
      const actual = [
        [728, 0],
        [1456, 0],
        [1456, 920],
        [728, 920],
      ].flatMap(([x, y]) => screen(matrix, x, y));
      aligned(
        actual,
        cover.map((p, j) => (j % 2 ? rect.top + (p * rect.height) / 720 : rect.left + (p * rect.width) / 1280)),
      );
    }
  }
});

test("the last moving spread coincides with both edges and gutter of the reader at 1280 × 720", () => {
  const rect = { left: 0, top: 0, width: 1280, height: 720 };
  for (const index of books.keys()) {
    const matrix = projection(index, rect, 1280, 720, 658 / 920, 1);
    aligned(screen(matrix, 0, 0), [119.32, 19]);
    aligned(screen(matrix, 728, 460), [640, 348]);
    aligned(screen(matrix, 1456, 920), [1160.68, 677]);
  }
});

test("the left edge of the open spread clears the portrait viewport while the spine rises", () => {
  const rect = { left: -555, top: 0, width: 1500, height: 844 };
  for (const time of [0.667, 0.75, 0.9, 1.1, 1.42]) {
    const matrix = projection(2, rect, 390, 844, 356 / 1456, time / 1.42);
    for (const x of [0, 1456]) {
      for (const y of [0, 920]) {
        const [left, top] = screen(matrix, x, y);
        assert.ok(left >= 0 && left <= 390 && top >= 0 && top <= 844);
      }
    }
  }
});

test("a fast drag has room for the left page before the hand finishes lifting the spine in portrait", () => {
  const lift = 0.16831;
  const angle = 2.43568;
  for (const [i, cover] of books.entries()) {
    const rect = { left: 195 - ((cover[0] + cover[4]) * 750) / 1280, top: 0, width: 1500, height: 844 };
    const m = projection(i, rect, 390, 844, 356 / 1456, lift, angle);
    const x = 728 * (1 + Math.cos(angle));
    const z = 728 * Math.sin(angle);
    for (const y of [0, 920]) {
      const [left] = screen(m, x, y, z);
      assert.ok(left >= 0 && left <= 390);
    }
  }
});
