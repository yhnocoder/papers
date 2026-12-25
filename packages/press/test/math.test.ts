import assert from "node:assert/strict";
import { test } from "node:test";
import { mathHTML, titleInlines } from "../src/math.ts";

test("text-mode accents in an arXiv title become the accented letter", () => {
  assert.deepEqual(titleInlines('Simulation-Free Schr\\"odinger Bridges on Riemannian Manifolds'), [
    { type: "text", text: "Simulation-Free Schrödinger Bridges on Riemannian Manifolds" },
  ]);
});

test("math in an arXiv title is kept for KaTeX between the plain words", () => {
  assert.deepEqual(titleInlines("C$^{3}$-Edit: Rethinking Complex Instruction-Guided Image Editing"), [
    { type: "text", text: "C" },
    { type: "math", tex: "^{3}", display: false },
    { type: "text", text: "-Edit: Rethinking Complex Instruction-Guided Image Editing" },
  ]);
});

test("KaTeX renders the formulas of real titles", () => {
  assert.match(mathHTML("\\mathcal{E\\mkern-2mu L}", false), /class="katex"/);
  assert.match(mathHTML("T^{-4}", false), /class="katex"/);
});
