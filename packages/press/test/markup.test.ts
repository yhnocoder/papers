import assert from "node:assert/strict";
import { test } from "node:test";
import { readEdition, type Inline, type Note } from "../src/index.ts";
import { blocks, inlines, plain, sentences } from "../src/markup.ts";
import { rawEdition } from "./fixture.ts";

const edition = readEdition(rawEdition());

function noteOf(id: string): Note {
  const paper = edition.papers.find((each) => each.basic.id === id)!;
  return (paper.featured ?? paper.interested)!.note;
}

function flat(content: readonly Inline[]): Inline[] {
  return content.flatMap((item) => (item.type === "strong" || item.type === "mark" ? [item, ...flat(item.children)] : [item]));
}

function paragraphWith(note: Note, needle: string): Inline[] {
  const found = blocks(note.body).find((block) => block.type === "paragraph" && plain(block.content).includes(needle));
  assert.ok(found?.type === "paragraph", `no paragraph contains ${needle}`);
  return found.content;
}

test("a formula keeps its TeX even where it looks like other markup", () => {
  const content = flat(paragraphWith(noteOf("2612.16829"), "R = "));
  const formulas = content.filter((item) => item.type === "math").map((item) => item.tex);
  assert.ok(formulas.includes("R = \\alpha\\,c + \\beta\\,c\\,Q"));
  assert.ok(formulas.includes("c\\in\\{0,1\\}"));
});

test("a list right after a line of text starts a list, as in CommonMark", () => {
  const parsed = blocks(noteOf("2612.16644").body);
  const at = parsed.findIndex((block) => block.type === "paragraph" && plain(block.content) === "保留意见：");
  assert.ok(at >= 0);
  const list = parsed[at + 1];
  assert.ok(list?.type === "list");
  assert.equal(list.items.length, 4);
});

test("a code span shows its text literally", () => {
  const content = flat(paragraphWith(noteOf("2612.17319"), "</think>"));
  assert.ok(content.some((item) => item.type === "code" && item.text === "</think>"));
});

test("single asterisks are text, since notes only use ** for emphasis", () => {
  const content = paragraphWith(noteOf("2612.17260"), "2B*");
  assert.ok(plain(content).includes("B*，再在 2B* 到 8B*"));
  assert.ok(flat(content).every((item) => item.type !== "strong" || !plain(item.children).startsWith("，再在")));
});

test("every figure stands as its own block and names a figure of its note", () => {
  for (const paper of edition.papers) {
    for (const holder of [paper.featured, paper.interested]) {
      if (!holder) continue;
      const shown = blocks(holder.note.body).filter((block) => block.type === "figure");
      assert.equal(shown.length, (holder.note.body.match(/^!\[/gm) ?? []).length, paper.basic.id);
      for (const figure of shown) assert.ok(figure.path in holder.note.figures, `${paper.basic.id}: ${figure.path}`);
    }
  }
});

test("terms and papers named in the guides are found with their ids and labels", () => {
  const named = flat(inlines(edition.guides.featured!));
  assert.deepEqual(
    named.filter((item) => item.type === "term").map((item) => [item.id, item.label]),
    [
      ["rubric-reward", "评分细则奖励"],
      ["opsd", "同策略自蒸馏（OPSD）"],
      ["thinking-collapse", "思考崩塌"],
    ],
  );
  assert.deepEqual(
    named.filter((item) => item.type === "paper").map((item) => item.id),
    ["2612.16829", "2612.17319"],
  );
});

test("sentences end at Chinese sentence punctuation and lose nothing", () => {
  const content = paragraphWith(noteOf("2612.16829"), "R = ");
  const pieces = sentences(content);
  assert.equal(pieces.map(plain).join(""), plain(content));
  for (const piece of pieces.slice(0, -1)) assert.match(plain(piece), /[。；！？][」”’）)]*$/);
  assert.ok(pieces.some((piece) => piece.some((item) => item.type === "math" && item.tex === "R = \\alpha\\,c + \\beta\\,c\\,Q")));
});
