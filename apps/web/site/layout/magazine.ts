import { fill, fits, freezeLines, lineHeight, shrink } from "@papers/press/columns";
import { serve } from "@papers/press/engine";
import { esc } from "@papers/press/html";
import type { BookItem, BookLayout, BookPlan, BookSource, BookStory, Titled } from "./spec.ts";

const JOIN_ROOM = 280;
const FIGURE_LEAD = 5;
const JOINED_FIGURE_LINES = 6;
const JOINED_MIN_LINES = 5;
const GUIDE_LINES = 4;
const TAIL_LINES = 2;
const INDEX_PLACEHOLDER = "000";
const LINED = ".col p, .col h4, .st-head h2, .st-head .en, .st-head .deck, .st-head .by span, figcaption, .rel h5, .rel p, .ix a, .toc a, .kick";

type Label = "Featured" | "Interested";

interface Tail {
  page: HTMLElement;
  box: HTMLElement;
  cols: HTMLElement[];
  label: string;
}

function el(tag: string, cls: string, html?: string): HTMLElement {
  const e = document.createElement(tag);
  if (cls) e.className = cls;
  if (html !== undefined) e.innerHTML = html;
  return e;
}

const children = (html: string) => [...el("div", "", html).children] as HTMLElement[];

function head(s: BookStory, label: Label): HTMLElement {
  const who = s.authors.split(/,\s*/);
  return el(
    "header",
    `st-head${label === "Featured" ? "" : " sm"}`,
    `<div class="kicker"><span class="tier">${label}</span><span>${esc(s.directions)}</span></div><h2>${s.title}</h2><p class="en">${s.en}</p><p class="deck">${s.summary}</p><div class="by"><span title="${esc(s.authors)}">${esc(who[0]!)}${who.length > 1 ? ` 等 ${who.length} 人` : ""}</span><span class="links">${s.links}</span></div>`,
  );
}

function figure(f: Extract<BookItem, { kind: "fig" }>, n: number): HTMLElement {
  return el(
    "figure",
    "fig",
    `<div class="plate"><img src="${esc(f.src)}" width="${f.width}" height="${f.height}" style="aspect-ratio:${f.width}/${f.height}" alt="${f.alt}" decoding="async"></div><figcaption><b>图 ${n}</b>${f.caption}</figcaption>`,
  );
}

class Composer {
  readonly book: HTMLElement;
  readonly pages: HTMLElement[] = [];
  tail: Tail | null = null;

  constructor(book: HTMLElement) {
    this.book = book;
  }

  newPage(label: string): HTMLElement {
    const n = this.pages.length + 1;
    const page = el("section", `page ${n % 2 ? "left" : "right"}`);
    page.append(el("div", "folio", `<span>${n}</span><span>${label}</span>`), el("i", "ghost"));
    page.dataset.sec = label;
    this.pages.push(page);
    this.book.append(page);
    return page;
  }

  colsOf(page: HTMLElement, n = 2): HTMLElement[] {
    const cols = el("div", `cols${n === 3 ? " c3" : ""}`);
    const list: HTMLElement[] = [];
    for (let i = 0; i < n; i++) {
      if (i) cols.append(el("div", "rule"));
      const col = el("div", "col");
      cols.append(col);
      list.push(col);
    }
    page.append(cols);
    return list;
  }

  pageOf(node: Element): number {
    return this.pages.indexOf(node.closest<HTMLElement>(".page")!) + 1;
  }

  settleTail(): number {
    const { box, cols } = this.tail!;
    const nodes = cols.flatMap((col) => [...col.children] as HTMLElement[]);
    if (!nodes.length) return 0;
    const lh = lineHeight(cols[0]!);
    return shrink(box, cols, nodes, { from: lh * TAIL_LINES, step: lh });
  }

  lay(s: BookStory, label: Label, join: boolean): number {
    const figs: { at: number; node: HTMLElement }[] = [];
    const queue: HTMLElement[] = [];
    let nfig = 0;
    for (const item of s.items) {
      if (item.kind === "fig") figs.push({ at: queue.length, node: figure(item, ++nfig) });
      else queue.push(el(item.kind === "h" ? "h4" : "p", "", item.html));
    }
    const total = queue.length;
    let first = true;
    let at = 0;
    let reuse: HTMLElement | null = null;
    let last: Tail | null = null;
    if (join && this.tail && this.tail.label === label && this.settleTail() >= JOIN_ROOM) reuse = this.tail.page;
    while (queue.length || first) {
      let page: HTMLElement;
      let cols: HTMLElement[];
      let placedFigure = false;
      if (reuse) {
        page = reuse;
        reuse = null;
        const sep = el("hr", "sep");
        const h = head(s, label);
        page.append(sep, h);
        const added: HTMLElement[] = [sep, h];
        cols = this.colsOf(page);
        const box = cols[0]!.parentElement!;
        const lh = lineHeight(cols[0]!);
        if (figs.length) {
          const f = figs[0]!.node;
          page.insertBefore(f, box);
          if (box.clientHeight >= lh * JOINED_FIGURE_LINES) {
            figs.shift();
            added.push(f);
            placedFigure = true;
          } else f.remove();
        }
        if (box.clientHeight < lh * JOINED_MIN_LINES) {
          for (const node of added) node.remove();
          box.remove();
          continue;
        }
        at = this.pageOf(page);
      } else {
        page = this.newPage(label);
        if (first) {
          page.append(head(s, label));
          at = this.pages.length;
        }
        const done = total - queue.length;
        if (figs.length && (first || figs[0]!.at <= done + FIGURE_LEAD)) {
          page.append(figs.shift()!.node);
          placedFigure = true;
        }
        cols = this.colsOf(page);
      }
      const before = queue.length;
      const wasFirst = first;
      first = false;
      for (const col of cols) fill(col, queue);
      if (queue.length && queue.length === before && !placedFigure && !wasFirst) throw new Error(`${s.id} 有一段在空白页上也排不下`);
      last = { page, box: cols[0]!.parentElement!, cols, label };
    }
    for (const { node } of figs) {
      const page = this.newPage(label);
      page.append(node);
      last = { page, box: this.colsOf(page)[0]!.parentElement!, cols: [], label };
    }
    this.tail = last;
    return at;
  }

  flow(label: string, title: string, queue: HTMLElement[], n = 2): number {
    const start = this.pages.length + 1;
    let first = true;
    this.tail = null;
    while (queue.length) {
      const page = this.newPage(label);
      if (first) {
        page.append(el("h2", "kick", esc(title)));
        first = false;
      }
      const before = queue.length;
      for (const col of this.colsOf(page, n)) fill(col, queue);
      if (queue.length === before) throw new Error(`${label} 有一条在空白页上也排不下`);
    }
    return start;
  }
}

function tocRow(cls: string, tier: string, ref: string, text: string, page: number): HTMLElement {
  return el("li", cls, `<small>${tier}</small><a href="#" data-ref="${esc(ref)}">${text}</a><i>${page}</i>`);
}

function check(pages: readonly HTMLElement[]): void {
  pages.forEach((page, i) => {
    if (page.scrollHeight > page.clientHeight + 0.5) throw new Error(`第 ${i + 1} 页的内容超出页面：${page.scrollHeight} > ${page.clientHeight}`);
    for (const col of page.querySelectorAll<HTMLElement>(".col")) {
      if (!fits(col)) throw new Error(`第 ${i + 1} 页有一栏超出栏高：${col.scrollHeight} > ${col.clientHeight}`);
      if (col.lastElementChild?.tagName === "H4") throw new Error(`第 ${i + 1} 页有一栏以小标题结尾`);
    }
  });
}

export function compose(src: BookSource, book: HTMLElement): BookLayout {
  book.replaceChildren();
  const c = new Composer(book);
  const gp = c.newPage(src.label);
  gp.querySelector(".folio span:last-child")!.innerHTML = `<button type="button" class="date">${esc(src.label)}</button>`;
  gp.append(el("h2", "kick", "今日导读"));
  const gcols = c.colsOf(gp);
  const gbox = gcols[0]!.parentElement!;
  const gq = children(src.guide);
  if (gq.length) shrink(gbox, gcols, gq, { from: lineHeight(gbox) * GUIDE_LINES, step: lineHeight(gbox) / 2 });
  const tp = c.newPage("目录");
  const stories: Titled[] = src.stories.map((s) => ({ id: s.id, title: s.title, page: c.lay(s, "Featured", false) }));
  let interested: number | null = null;
  let notes: Titled[] = [];
  if (src.notes.length) {
    interested = c.flow("Interested", "Interested 导读", children(src.guides.interested));
    const idx = src.notes.map((n) => el("div", "ix", `<a href="#" data-ref="${esc(n.id)}">${n.title}</a><i>${INDEX_PLACEHOLDER}</i>`));
    c.flow("Interested", `本版 ${src.notes.length} 篇`, idx.slice());
    notes = src.notes.map((n) => ({ id: n.id, title: n.title, page: c.lay(n, "Interested", true) }));
    if (c.tail) c.settleTail();
    idx.forEach((row, k) => (row.querySelector("i")!.textContent = String(notes[k]!.page)));
  }
  const refs: Record<string, number> = {};
  let related: number | null = null;
  if (src.related.length) {
    related = c.flow("Related", "Related 导读", children(src.guides.related));
    const rel = src.related.map((r) => el("article", "rel", `<h5 lang="en">${r.en}</h5><p>${r.summary}</p><div class="by"><span>${esc(r.directions)}</span><span class="links">${r.links}</span></div>`));
    c.flow("Related", `Related · ${src.related.length} 篇`, rel.slice());
    rel.forEach((node, k) => (refs[src.related[k]!.id] = c.pageOf(node)));
  }
  for (const id of src.dropped) refs[id] = 0;
  for (const q of [...stories, ...notes]) refs[q.id] = q.page;
  if (interested !== null) refs["@interested"] = interested;
  if (related !== null) refs["@related"] = related;
  const counts = src.counts;
  const sections = (list: HTMLElement) => {
    if (interested !== null) list.append(tocRow("sec", "Interested", "@interested", `${counts.interested} 篇`, interested));
    if (related !== null) list.append(tocRow("sec", "Related", "@related", `${counts.related} 篇`, related));
    if (counts.out) list.append(el("li", "sec", `<small>Dropped</small><a href="${esc(src.droppedPage)}">${counts.out} 篇</a><i>↗</i>`));
  };
  tp.append(el("h2", "kick", "目 录"));
  const toc = el("ol", "toc");
  for (const q of stories) toc.append(tocRow("tier-featured", "Featured", q.id, q.title, q.page));
  sections(toc);
  tp.append(toc);
  const last = c.pages.length;
  if (c.pages.length % 2 === 0) {
    const cp = c.newPage("本期");
    cp.append(el("h2", "kick", "本 期"), el("p", "big", `${counts.featured + counts.interested + counts.related + counts.out}<small>篇新论文</small>`));
    const ol = el("ol", "toc");
    if (stories.length) ol.append(tocRow("sec", "Featured", stories[0]!.id, `${counts.featured} 篇`, stories[0]!.page));
    sections(ol);
    cp.append(ol);
  }
  const bp = c.newPage("");
  bp.append(el("div", "end", '<p class="fin">本期完</p>'));
  check(c.pages);
  for (const page of c.pages) freezeLines(page, LINED);
  check(c.pages);
  const plan: BookPlan = { pages: c.pages.length, stories, notes, interested, related, last, refs };
  return { pages: c.pages.map((page) => page.outerHTML), plan };
}

function sample(src: BookSource): string[] {
  const story = (s: BookStory, label: Label) =>
    `<section class="page left">${head(s, label).outerHTML}<div class="cols"><div class="col">${s.items.map((item) => (item.kind === "fig" ? `<figure class="fig"><figcaption><b>图 0123456789</b>${item.caption}</figcaption></figure>` : item.kind === "h" ? `<h4>${item.html}</h4>` : `<p>${item.html}</p>`)).join("")}</div></div></section>`;
  const folio = `<div class="folio"><span>0123456789</span><span>${esc(src.label)}目录本期 Featured Interested Related Dropped</span></div>`;
  return [
    `<section class="page left">${folio}<h2 class="kick">今日导读目 录本 期 Interested 导读本版篇 Related · Dropped</h2><div class="cols"><div class="col">${src.guide}${src.guides.interested}${src.guides.related}</div></div><ol class="toc"><li class="tier-featured"><small>Featured</small><a>0123456789 篇</a><i>0123456789</i></li><li class="sec"><small>Interested Related Dropped</small><a>篇</a></li></ol><p class="big">0123456789<small>篇新论文</small></p><div class="end"><p class="fin">本期完</p></div></section>`,
    ...src.stories.map((s) => story(s, "Featured")),
    ...src.notes.map((s) => story(s, "Interested")),
    `<section class="page left"><div class="cols"><div class="col">${src.notes.map((n) => `<div class="ix"><a>${n.title}</a><i>0123456789</i></div>`).join("")}${src.related.map((r) => `<article class="rel"><h5 lang="en">${r.en}</h5><p>${r.summary}</p><div class="by"><span>${esc(r.directions)}</span><span class="links">${r.links}</span></div></article>`).join("")}</div></div></section>`,
  ];
}

serve<BookSource, BookLayout>({
  texts: (src) => sample(src),
  run: (src) => compose(src, document.getElementById("book")!),
});
