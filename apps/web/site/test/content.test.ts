import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import { inlines, readEdition, type Edition, type Paper } from "@papers/press";
import { droppedOf, relatedGroups, shownNote } from "../content.ts";
import { links, Renderer } from "../render.ts";

const FIXTURE = new URL("../../../../packages/press/test/fixtures/edition-2026-12-10.json", import.meta.url);

function edition(change: (raw: { papers: Paper[] }) => void = () => {}): Edition {
  const raw = JSON.parse(readFileSync(FIXTURE, "utf8"));
  change(raw);
  return readEdition(raw);
}

function paperIn(raw: { papers: Paper[] }, id: string): Paper {
  return raw.papers.find((paper) => paper.basic.id === id)!;
}

test("a paper raised to Featured before its Featured note exists shows its Interested note, marked as pending", () => {
  const raised = edition((raw) => {
    paperIn(raw, "2612.16206").tier = "featured";
  }).papers.find((paper) => paper.basic.id === "2612.16206")!;
  const shown = shownNote(raised);
  assert.equal(shown.pending, true);
  assert.equal(shown.note, raised.interested!.note);
});

test("an Interested paper without a note is marked as pending", () => {
  const lowered = edition((raw) => {
    const paper = paperIn(raw, "2612.15709");
    paper.tier = "interested";
  }).papers.find((paper) => paper.basic.id === "2612.15709")!;
  assert.deepEqual(shownNote(lowered), { note: null, pending: true });
});

test("Related groups by first direction, biggest group first, papers by id, and no direction counts as other", () => {
  const groups = relatedGroups(
    edition((raw) => {
      paperIn(raw, "2612.15876").basic.directions = [];
    }).papers,
  );
  const sizes = groups.map((group) => group.papers.length);
  assert.deepEqual(sizes, sizes.toSorted((a, b) => b - a));
  assert.ok(groups.some((group) => group.direction === "other" && group.papers.map((paper) => paper.basic.id).join() === "2612.15876"));
  const efficiency = groups.find((group) => group.direction === "efficiency")!;
  assert.deepEqual(
    efficiency.papers.map((paper) => paper.basic.id),
    ["2612.15709", "2612.15728", "2612.15895", "2612.17137"],
  );
  const agent = groups.find((group) => group.direction === "agent")!;
  assert.ok(agent.papers.some((paper) => paper.basic.id === "2612.16090"));
});

test("a dropped paper is shown with the step that dropped it, its aspect and its reasoning", () => {
  const papers = edition().papers;
  const byMainText = droppedOf(papers.find((paper) => paper.basic.id === "2612.15931")!);
  assert.equal(byMainText.step, "main_text");
  assert.equal(byMainText.group, "generality");
  assert.equal(byMainText.why, papers.find((paper) => paper.basic.id === "2612.15931")!.pipeline.main_text!.why);
  const byAbstract = droppedOf(papers.find((paper) => paper.basic.id === "2612.15768")!);
  assert.equal(byAbstract.step, "abstract");
  assert.equal(byAbstract.group, "audience");
});

test("a guide naming a dropped paper links to its entry on the Dropped page", () => {
  const renderer = new Renderer(edition());
  const html = renderer.inline(inlines("[[@2612.15768|这篇只给医疗用的论文]]发现"));
  assert.match(html, /href="#\/dropped\/2612\.15768"/);
});

test("a figure is addressed under its edition with the first 16 characters of its sha256", () => {
  const data = edition();
  const paper = data.papers.find((each) => each.basic.id === "2612.16829")!;
  const { figures } = new Renderer(data).story(paper, paper.featured!.note);
  const drawn = figures.find((figure) => figure.file === "2612.16829-drawn-reward.png")!;
  assert.equal(drawn.src, "/editions/2026-12-10/2612.16829-drawn-reward.png?v=05fcdbca39ae72c5");
});

test("the link line gives the versioned abs page, the English PDF, and the Chinese PDF only when a translation exists", () => {
  const hrefs = (paper: Paper) => [...links(paper).matchAll(/<a href="([^"]+)"[^>]*>([^<]+)<\/a>/g)].map((match) => [match[2], match[1]]);
  const papers = edition((raw) => {
    paperIn(raw, "2612.17319").featured!.translation = false;
  }).papers;
  assert.deepEqual(hrefs(papers.find((paper) => paper.basic.id === "2612.16829")!), [
    ["2612.16829v1", "https://arxiv.org/abs/2612.16829v1"],
    ["en", "https://arxiv.org/pdf/2612.16829v1"],
    ["zh", "/translations/2612.16829v1.zh.pdf"],
  ]);
  assert.deepEqual(hrefs(papers.find((paper) => paper.basic.id === "2612.17319")!), [
    ["2612.17319v1", "https://arxiv.org/abs/2612.17319v1"],
    ["en", "https://arxiv.org/pdf/2612.17319v1"],
  ]);
});
