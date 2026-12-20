import { blocks, esc, json, plain, type Edition, type Inline, type Note, type Paper } from "@papers/press";
import { shownNote } from "./content.ts";
import { DIRECTION_NAME } from "./labels.ts";
import { dateText, day } from "./masthead.ts";
import { arxiv, figureSrc, links, Renderer } from "./render.ts";
import type { BookItem, BookLayout, BookSource, BookStory, Counts } from "./layout/spec.ts";

export const PRINTS = "prints";
export const PRINT_TYPE = "webp";
export const SHEET = { name: "sheet", columns: 12, tile: 354 } as const;

export const DROPPED = "dropped";
export const COUNTS = "counts.json";

export const printsFolder = (date: string) => `/${date}/${PRINTS}/`;
export const droppedPage = (date: string) => `/${date}/${DROPPED}`;

const directions = (paper: Paper) => paper.basic.directions.map((direction) => DIRECTION_NAME[direction]).join(" · ");

function items(renderer: Renderer, edition: Edition, note: Note | null): BookItem[] {
  if (!note) return [];
  const inline = (content: readonly Inline[]) => renderer.inline(content);
  return blocks(note.body).map((block): BookItem => {
    switch (block.type) {
      case "figure": {
        const figure = note.figures[block.path];
        if (!figure) throw new Error(`笔记引用了不存在的图 ${block.path}`);
        return { kind: "fig", src: figureSrc(edition.date, block.path, figure.sha256), width: figure.width, height: figure.height, alt: esc(plain(block.caption)), caption: inline(block.caption) };
      }
      case "heading":
        return { kind: "h", html: inline(block.content) };
      case "list":
        return { kind: "p", html: block.items.map((item) => `· ${inline(item)}`).join("<br>") };
      case "paragraph":
        return { kind: "p", html: inline(block.content) };
    }
  });
}

function story(renderer: Renderer, edition: Edition, paper: Paper): BookStory {
  const { note } = shownNote(paper);
  return {
    id: paper.basic.id,
    title: note ? esc(note.title) : renderer.title(paper),
    en: renderer.title(paper),
    authors: paper.basic.authors,
    directions: directions(paper),
    summary: esc(paper.out.summary),
    links: links(paper),
    items: items(renderer, edition, note),
  };
}

export function countsOf(edition: Edition): Counts {
  const count = (tier: Paper["tier"]) => edition.papers.filter((paper) => paper.tier === tier).length;
  return { featured: count("featured"), interested: count("interested"), related: count("related"), out: count("out") };
}

export function bookSource(edition: Edition, renderer: Renderer): BookSource {
  const of = (tier: Paper["tier"]) => edition.papers.filter((paper) => paper.tier === tier);
  const { m, d } = day(edition.date);
  const paragraphs = (text: string | null) => (text ? renderer.markdown(text) : "");
  return {
    label: `arXiv Daily · ${m} 月 ${d} 日`,
    guide: paragraphs(edition.guides.featured),
    guides: { interested: paragraphs(edition.guides.interested), related: paragraphs(edition.guides.related) },
    stories: of("featured").map((paper) => story(renderer, edition, paper)),
    notes: of("interested").map((paper) => story(renderer, edition, paper)),
    related: of("related").map((paper) => ({
      id: paper.basic.id,
      en: renderer.title(paper),
      directions: directions(paper),
      summary: renderer.markdown(paper.related?.summary ?? paper.out.summary).replace(/^<p>|<\/p>\s*$/g, ""),
      links: links(paper),
    })),
    dropped: of("out").map((paper) => paper.basic.id),
    droppedPage: droppedPage(edition.date),
    counts: countsOf(edition),
  };
}

export function spreadsHTML(pages: readonly string[], first: boolean): string {
  const out: string[] = [];
  for (let i = 0; i < pages.length; i += 2) out.push(`<div class="spread${first && i === 0 ? " onL onR" : ""}">${pages[i]}${pages[i + 1] ?? ""}</div>`);
  return out.join("");
}

export interface BookPage {
  edition: Edition;
  layout: BookLayout;
  stylesheet: string;
  script: string;
  backdrop: string;
}

const READY = "ready";

export function bookHTML({ edition, layout, stylesheet, script, backdrop }: BookPage): string {
  const counts = countsOf(edition);
  const data = { date: edition.date, prints: printsFolder(edition.date), dropped: droppedPage(edition.date), backdrop, sheet: { name: SHEET.name, columns: SHEET.columns, rows: Math.ceil(layout.plan.pages / SHEET.columns) }, counts, ...layout.plan };
  return `<!doctype html>
<html lang="zh-CN">
<meta charset="utf-8">
<title>arXiv Daily · ${dateText(edition.date)}</title>
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="robots" content="noindex,nofollow">
<link rel="stylesheet" href="${stylesheet}">
<link rel="expect" href="#${READY}" blocking="render">
<body>
<main id="stage"><div id="book">${spreadsHTML(layout.pages, true)}</div></main>
<canvas id="gl"></canvas>
<nav id="dots" aria-label="版面"></nav>
<script type="application/json" id="terms">${json(edition.terms)}</script>
<script type="application/json" id="book-data">${json(data)}</script>
<script src="${script}"></script>
<template id="${READY}"></template>
`;
}

export function printHTML(stylesheet: string, pages: readonly string[]): string {
  return `<!doctype html><html lang="zh-CN"><meta charset="utf-8"><link rel="stylesheet" href="${stylesheet}"><body class="printing"><div id="book">${spreadsHTML(pages, false)}</div></body></html>`;
}

export function measureHTML(stylesheet: string): string {
  return `<!doctype html><html lang="zh-CN"><meta charset="utf-8"><link rel="stylesheet" href="${stylesheet}"><body class="measuring"><div id="book"></div></body></html>`;
}

export function droppedBookHTML(edition: Edition, stylesheet: string): string {
  const out = edition.papers.filter((paper) => paper.tier === "out");
  const book = `/${edition.date}`;
  const items = out.map((paper) => `<li id="p-${esc(paper.basic.id)}"><span>${esc(paper.out.summary)}</span><a href="${esc(arxiv(paper))}" target="_blank" rel="noopener">${esc(paper.basic.id)}</a></li>`).join("");
  return `<!doctype html>
<html lang="zh-CN">
<meta charset="utf-8">
<title>Dropped · arXiv Daily · ${dateText(edition.date)}</title>
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="robots" content="noindex,nofollow">
<link rel="stylesheet" href="${stylesheet}">
<body>
<section id="drop"><header><a class="back" href="${book}">← 返回</a><h2>Dropped</h2><span>${edition.date} · ${out.length} 篇</span></header><ol>${items}</ol></section>
<script>addEventListener("keydown",(e)=>{if(e.key==="Escape"&&!e.metaKey&&!e.ctrlKey&&!e.altKey)location.assign(${json(book)})})</script>
`;
}
