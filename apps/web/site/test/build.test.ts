import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import { blocks, readEdition, type Edition, type Inline } from "@papers/press";
import { readDocument } from "@papers/press/driver";
import { buildPages } from "../build.ts";

const FIXTURE = new URL("../../../../packages/press/test/fixtures/edition-2026-12-10.json", import.meta.url);
const MAX_SCALE = 0.62;
const WIDEST_COLUMN = 365;

test("a built page shows no figure wider than 0.62 of its pixels, spreads wide figures over several columns, and refers only to assets it ships", async () => {
  const raw = JSON.parse(readFileSync(FIXTURE, "utf8"));
  const built = await buildPages(raw);
  const figures = [...built.html.matchAll(/<img [^>]*width="(\d+)"[^>]*style="width:(\d+)px/g)];
  assert.ok(figures.length > 0);
  for (const [tag, natural, shown] of figures) assert.ok(Number(shown) <= Number(natural) * MAX_SCALE + 0.5, tag);
  const wide = [...built.html.matchAll(/<img [^>]*width="(\d+)" height="(\d+)"[^>]*style="width:(\d+)px/g)].filter(([, width, height]) => Number(width) >= 2400 && Number(width) / Number(height) > 2);
  assert.ok(wide.length > 0);
  for (const [tag, , , shown] of wide) assert.ok(Number(shown) > WIDEST_COLUMN, tag);
  const assets = [...built.html.matchAll(/"(\/assets\/[^"]+)"/g)].map((match) => match[1]!);
  assert.ok(assets.length >= 2);
  for (const path of assets) assert.ok(built.assets.served(path), path);
  for (const frame of [1512, 1880]) assert.match(built.html, new RegExp(`<template id="frame-${frame}">.*?class="row`, "s"));
});

function noteText(edition: Edition, body: string): string {
  const inline = (items: readonly Inline[]): string =>
    items
      .map((item) => {
        switch (item.type) {
          case "text":
          case "code":
            return item.text;
          case "strong":
          case "mark":
            return inline(item.children);
          case "term":
            return item.label ?? edition.terms[item.id]?.term ?? item.id;
          case "paper":
            return item.label ?? item.id;
          case "math":
            return "";
        }
      })
      .join("");
  return blocks(body)
    .map((block) => (block.type === "paragraph" || block.type === "heading" ? inline(block.content) : block.type === "list" ? block.items.map(inline).join("") : ""))
    .join("")
    .replace(/\s+/g, "");
}

test("a Featured paper split across the pages of the spread layout loses no text and repeats none", async () => {
  const raw = JSON.parse(readFileSync(FIXTURE, "utf8"));
  const edition = readEdition(raw);
  const built = await buildPages(raw, "broadsheet");
  const shown = await readDocument(built.html, () =>
    [...document.querySelectorAll("template")].map((template) => {
      const out: Record<string, string> = {};
      let paper: string | null = null;
      for (const leaf of template.content.querySelectorAll<HTMLElement>(".leaf")) {
        paper = leaf.dataset.paper ?? paper;
        if (!paper) continue;
        for (const galley of leaf.querySelectorAll(".leaf-cols .galley")) {
          const copy = galley.cloneNode(true) as HTMLElement;
          for (const skipped of copy.querySelectorAll("figure,.st-foot,.katex")) skipped.remove();
          out[paper] = (out[paper] ?? "") + copy.textContent;
        }
      }
      return out;
    }),
  );
  const featured = edition.papers.filter((paper) => paper.tier === "featured");
  assert.equal(shown.length, 2);
  for (const frame of shown)
    for (const paper of featured) assert.equal((frame[paper.basic.id] ?? "").replace(/\s+/g, ""), noteText(edition, paper.featured!.note.body), paper.basic.id);
});
