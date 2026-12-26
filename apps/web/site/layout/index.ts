import { lay, serve, type Module } from "@papers/press/engine";
import { bookGeometry, setFrame, type Frame } from "../frame.ts";
import { checkBook, layBook } from "./book.ts";
import { guideModule, relatedModule } from "./blocks.ts";
import type { BookSpec, LayoutInput, LayoutOutput, ModuleSpec } from "./spec.ts";
import { storyModule } from "./story.ts";

function moduleOf(spec: ModuleSpec): Module {
  switch (spec.kind) {
    case "story":
      return storyModule(spec);
    case "guide":
      return guideModule(spec);
    case "related":
      return relatedModule(spec);
  }
}

function sampleOf(spec: ModuleSpec): string {
  switch (spec.kind) {
    case "story": {
      const atoms = spec.atoms.map((atom) => (atom.kind === "h" ? `<h4${atom.long ? ' class="long"' : ""}>${atom.html}</h4>` : `<p class="lead-p">${atom.html}</p>`)).join("");
      const captions = spec.figures.map((figure) => `<figure class="fig"><figcaption>${figure.caption}</figcaption></figure>`).join("");
      const { kicker, title, en, deck, by } = spec.head;
      return `<article class="story tier-${spec.tier}"><header class="st-head h-xl">${kicker}<h2>${title}</h2>${en}${deck}${by}</header><div class="st-text"><div class="galley">${atoms}${captions}</div>${spec.foot}${spec.footMax}</div></article>`;
    }
    case "guide":
      return `<section class="guide"><h2 class="kick">今日导读</h2><div class="guide-text">${spec.html}</div></section>`;
    case "related":
      return `<section class="rgroup">${spec.header}${spec.items.join("")}</section>`;
  }
}

function bookSample(book: BookSpec): string[] {
  const wrap = (html: string) => `<div class="bk-${book.style}">${html}</div>`;
  const labels = [book.running.title, book.running.count, book.running.date].map((text) => `<span>${text}</span>`).join("");
  return [
    wrap(`<section class="leaf"><header class="rh"><span class="rh-n">0123456789</span><span class="rh-t">${labels}</span></header></section>`),
    wrap(`<div class="front guide">${book.front}<div class="galley">${book.guide}</div></div>`),
    ...book.stories.map((story) => wrap(sampleOf(story).replace("<figcaption>", '<figcaption><b class="fl">图 0123456789</b>'))),
    wrap(book.end),
  ];
}

serve<LayoutInput, LayoutOutput>({
  texts: (input) => input.pages.flatMap((page) => [...page.sections.flat().map(sampleOf), ...(page.book ? bookSample(page.book) : [])]),
  run(input) {
    setFrame(document.documentElement, input.frame as Frame);
    const page = document.createElement("section");
    page.className = "page";
    const host = document.createElement("div");
    host.className = "rows";
    page.append(host);
    document.getElementById("pages")!.replaceChildren(page);
    const out: LayoutOutput = {};
    for (const spec of input.pages) {
      if (spec.book) {
        const { html } = layBook(spec.book, bookGeometry(input.frame as Frame));
        host.innerHTML = html;
        checkBook(host);
        out[spec.tier] = [html];
        continue;
      }
      out[spec.tier] = spec.sections.map((modules) => {
        host.replaceChildren();
        lay(host, modules.map(moduleOf));
        return host.innerHTML;
      });
    }
    page.remove();
    return out;
  },
});
