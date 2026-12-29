import { blocks, esc, inlines, json, plain, type Edition, type Inline, titleInlines, type Article, type Magazine, type Paper } from "@papers/press";
import { cover } from "./cover.ts";
import { shownNote } from "./content.ts";
import { DIRECTION_NAME } from "./labels.ts";
import { dateText, day } from "./masthead.ts";
import { arxiv, figureSrc, links, Markup, paperLinks, Renderer } from "./render.ts";
import type { BookItem, BookLayout, BookSource, BookStory, Counts } from "./layout/spec.ts";

export const DROPPED = "dropped";
export const COUNTS = "counts.json";

export const droppedPage = (date: string) => `/${date}/${DROPPED}`;

const directions = (paper: Paper) => paper.basic.directions.map((direction) => DIRECTION_NAME[direction]);

type Picture = { width: number; height: number; src: string };

function items(body: string, inline: (content: readonly Inline[]) => string, picture: (path: string) => Picture | undefined): BookItem[] {
  return blocks(body).map((block): BookItem => {
    switch (block.type) {
      case "figure": {
        const figure = picture(block.path);
        if (!figure) throw new Error(`笔记引用了不存在的图 ${block.path}`);
        return { kind: "fig", src: figure.src, width: figure.width, height: figure.height, alt: esc(plain(block.caption)), caption: inline(block.caption) };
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
    items: note ? items(note.body, (text) => renderer.inline(text), (path) => {
      const fig = note.figures[path];
      return fig && { ...fig, src: figureSrc(edition.date, path, fig.sha256) };
    }) : [],
  };
}

export function countsOf(edition: Edition): Counts {
  const count = (tier: Paper["tier"]) => edition.papers.filter((paper) => paper.tier === tier).length;
  return { skim: 0, featured: count("featured"), interested: count("interested"), related: count("related"), out: count("out") };
}

export function bookSource(edition: Edition, renderer: Renderer): BookSource {
  const of = (tier: Paper["tier"]) => edition.papers.filter((paper) => paper.tier === tier);
  const { m, d } = day(edition.date);
  const paragraphs = (text: string | null) => (text ? renderer.markdown(text) : "");
  return {
    day: `${m} 月 ${d} 日`,
    label: `arXiv Daily · ${m} 月 ${d} 日`,
    front: { guide: paragraphs(edition.guides.featured) },
    shorts: [],
    guides: { skim: "", interested: paragraphs(edition.guides.interested), related: paragraphs(edition.guides.related) },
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

export function magazineSource(issue: Magazine) {
  const terms = Object.fromEntries(Object.entries(issue.terms).map(([id, term]) => [
    id, { term: term.name, en: term.english, def: term.definition },
  ]));
  const name = (p: Article) => `${p.id}v${p.version}`;
  const index = new Map(issue.papers.map((p) => [name(p), p]));
  const markup = new Markup(terms, (id) => {
    const paper = index.get(id);
    if (!paper) throw new Error(`导读指向本期不存在的论文 ${id}`);
    return { title: paper.title, href: `#${id}` };
  });
  const common = (p: Article) => ({
    id: name(p),
    en: markup.inline(titleInlines(p.original_title)),
    directions: p.directions.map((d) => DIRECTION_NAME[d]),
    links: paperLinks(name(p)),
  });
  const notesOf = (tier: Article["tier"]) => issue.papers.filter((p) => p.tier === tier).map((p) => ({
    ...common(p),
    authors: p.authors,
    title: esc(p.title),
    summary: esc(p.original_title),
    items: items(p.body!, (text) => markup.inline(text, p), (src) => {
      const image = p.figures[src];
      return image && { ...image, src: "/" + src };
    }),
  }));
  const stories = notesOf("featured");
  const notes = notesOf("interested");
  const shorts = notesOf("skim");
  const related = issue.papers.filter((p) => p.tier === "related").map((p) => ({
    ...common(p),
    summary: markup.inline(inlines(p.summary!)),
  }));
  const { m, d } = day(issue.date);
  const source: BookSource = {
    day: `${m} 月 ${d} 日`,
    label: `arXiv Daily · ${m} 月 ${d} 日`,
    front: { cover: cover(issue.date) },
    guides: {
      interested: markup.markdown(issue.guides.interested ?? ""),
      skim: markup.markdown(issue.guides.skim ?? ""),
      related: "",
    },
    stories, notes, shorts, related, dropped: [], droppedPage: "",
    counts: { featured: stories.length, interested: notes.length, skim: shorts.length, related: related.length, out: 0 },
  };
  return { source, terms };
}

export function spreadsHTML(pages: readonly string[], first: boolean): string {
  const out: string[] = [];
  for (let i = 0; i < pages.length; i += 2) out.push(`<div class="spread${first && i === 0 ? " onL onR" : ""}">${pages[i]}${pages[i + 1] ?? ""}</div>`);
  return out.join("");
}

export interface BookPage {
  date: string;
  terms: Edition["terms"];
  source: BookSource;
  layout: BookLayout;
  stylesheet: string;
  script: string;
  backdrop: string;
  offline: string | null;
  resources: string[];
}

const READY = "ready";

export function bookHTML({ date, terms, source, layout, offline, resources, stylesheet, script, backdrop }: BookPage): string {
  const data = { date, offline, dropped: source.droppedPage, backdrop, counts: source.counts, ...layout.plan };
  return `<!doctype html>
<html lang="zh-CN">
<meta charset="utf-8">
<title>arXiv Daily · ${dateText(date)}</title>
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="robots" content="noindex,nofollow">
<link rel="stylesheet" href="${stylesheet}">
<link rel="expect" href="#${READY}" blocking="render">
<body>
<main id="stage"><div id="book">${spreadsHTML(layout.pages, true)}</div></main>
<canvas id="gl" content="drawable"></canvas>
<nav id="dots" aria-label="版面"></nav>
<script type="application/json" id="terms">${json(terms)}</script>
<script type="application/json" id="book-data">${json(data)}</script>
${offline ? `<script type="application/json" id="resources">${json(resources)}</script>` : ""}
<div hidden id="${READY}"></div>
<script src="${script}"></script>
`;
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
