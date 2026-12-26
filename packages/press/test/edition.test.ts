import assert from "node:assert/strict";
import { test } from "node:test";
import { EditionError, readEdition } from "../src/edition.ts";
import { rawEdition } from "./fixture.ts";

test("a real edition of schema 1 is read", () => {
  const edition = readEdition(rawEdition());
  assert.equal(edition.date, "2026-12-10");
  assert.ok(edition.papers.some((paper) => paper.tier === "out"));
});

test("an edition of a schema this program does not know is refused", () => {
  assert.throws(() => readEdition({ ...rawEdition(), schema: 2 }), EditionError);
});
