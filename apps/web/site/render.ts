import { blocks, esc, mathHTML, plain, sentences, titleInlines, type Article, type Block, type Edition, type Inline, type Note, type Paper, type Tier } from "@papers/press";
import { DIRECTION_NAME, TIER_NAME } from "./labels.ts";
import type { Atom, FigureSpec, Head } from "./layout/spec.ts";

export type Place = "featured" | "interested" | "related" | "dropped";

export const PLACE_OF: Record<Tier, Place> = { featured: "featured", interested: "interested", related: "related", out: "dropped" };

const LONG_HEADING = 8;
const RUN_IN = /^([\u4e00-\u9fa5]{2,4})：/;

type Reference = (id: string) => { title: string; href: string };

export class Markup {
  readonly terms: Edition["terms"];
  readonly reference: Reference;

  constructor(terms: Edition["terms"], reference: Reference) {
    this.terms = terms;
    this.reference = reference;
  }

  inline(content: readonly Inline[], note?: Article): string {
    return content.map((item) => this.#one(item, note)).join("");
  }

  #one(item: Inline, note?: Article): string {
    switch (item.type) {
      case "text":
        return esc(item.text);
      case "code":
        return `<code>${esc(item.text)}</code>`;
      case "strong":
        return `<strong>${this.inline(item.children, note)}</strong>`;
      case "mark":
        return `<mark>${this.inline(item.children, note)}</mark>`;
      case "math":
        return mathHTML(item.tex, item.display);
      case "term": {
        const term = this.terms[item.id];
        if (!term) throw new Error(`术语 ${item.id} 不在本期的 terms 里`);
        const context = note?.contexts[item.id];
        const revision = note?.revision ? ` data-revision="${esc(note.revision)}"` : "";
        const detail = context ? ` data-context="${esc(context)}"` : "";
        return `<span class="term" tabindex="0" role="button" aria-expanded="false" data-g="${esc(item.id)}"${revision}${detail}>${esc(item.label ?? term.term)}</span>`;
      }
      case "link":
        return `<a class="citation" href="${esc(item.href)}" target="_blank" rel="noopener">${esc(item.label)}</a>`;
      case "paper": {
        const paper = this.reference(item.id);
        return `<a class="pref" href="${esc(paper.href)}" data-ref="${esc(item.id)}">${esc(item.label ?? paper.title)}</a>`;
      }
    }
  }

  blocks(list: readonly Block[]): string {
    return list
      .map((block) => {
        switch (block.type) {
          case "paragraph":
            return `<p>${this.inline(block.content)}</p>`;
          case "heading":
            return `<h4>${this.inline(block.content)}</h4>`;
          case "list": {
            const items = block.items.map((item) => `<li>${this.inline(item)}</li>`).join("");
            return block.start === null ? `<ul>${items}</ul>` : `<ol start="${block.start}">${items}</ol>`;
          }
          case "figure":
            throw new Error(`这里不能放图：${block.path}`);
        }
      })
      .join("");
  }

  markdown(text: string): string {
    return this.blocks(blocks(text));
  }
}

export class Renderer extends Markup {
  readonly #edition: Edition;
  readonly #papers: Map<string, Paper>;

  constructor(edition: Edition) {
    super(edition.terms, (id) => ({ title: this.paper(id).basic.title, href: this.href(id) }));
    this.#edition = edition;
    this.#papers = new Map(edition.papers.map((paper) => [paper.basic.id, paper]));
  }

  paper(id: string): Paper {
    const paper = this.#papers.get(id);
    if (!paper) throw new Error(`本期没有论文 ${id}`);
    return paper;
  }

  href(id: string): string {
    return `#/${PLACE_OF[this.paper(id).tier]}/${id}`;
  }

  title(paper: Paper): string {
    return this.inline(titleInlines(paper.basic.title));
  }

  text(paper: Paper): string {
    return plain(titleInlines(paper.basic.title));
  }

  story(paper: Paper, note: Note | null): { atoms: Atom[]; figures: FigureSpec[] } {
    const atoms: Atom[] = [];
    const figures: FigureSpec[] = [];
    const parsed = note ? blocks(note.body) : [{ type: "paragraph" as const, content: [{ type: "text" as const, text: paper.related?.summary ?? paper.out.summary }] }];
    let block = 0;
    let firstParagraph = true;
    const prose = (kind: "p" | "li", content: Inline[]) => {
      let lead = "";
      const head = content[0];
      const runIn = kind === "p" && head?.type === "text" ? RUN_IN.exec(head.text) : null;
      const rest = runIn && head?.type === "text" ? [{ ...head, text: head.text.slice(runIn[0].length) }, ...content.slice(1)] : content;
      if (runIn) lead = `<b class="runin">${esc(runIn[0])}</b>`;
      sentences(rest).forEach((sentence, j) => {
        atoms.push({ kind, block, first: j === 0, lead: firstParagraph && kind === "p", long: false, html: (j === 0 ? lead : "") + this.inline(sentence), length: plain(sentence).length + (j === 0 && runIn ? runIn[0].length : 0) });
      });
      block++;
      if (kind === "p") firstParagraph = false;
    };
    for (const item of parsed) {
      if (item.type === "figure") {
        const figure = note?.figures[item.path];
        if (!figure) throw new Error(`${paper.basic.id} 的笔记引用了不存在的图 ${item.path}`);
        figures.push({
          at: atoms.length,
          file: item.path,
          src: figureSrc(this.#edition.date, item.path, figure.sha256),
          width: figure.width,
          height: figure.height,
          alt: plain(item.caption),
          caption: this.inline(item.caption),
        });
      } else if (item.type === "heading") {
        atoms.push({ kind: "h", block: block++, first: true, lead: false, long: plain(item.content).length > LONG_HEADING, html: this.inline(item.content), length: 0 });
      } else if (item.type === "list") item.items.forEach((entry) => prose("li", entry));
      else if (item.content.length === 1 && item.content[0]!.type === "math" && item.content[0]!.display) {
        atoms.push({ kind: "eq", block: block++, first: true, lead: false, long: false, html: this.inline(item.content), length: item.content[0]!.tex.length });
      } else prose("p", item.content);
    }
    return { atoms, figures };
  }
}

export function figureSrc(date: string, path: string, sha256: string): string {
  return `/editions/${date}/${encodeURIComponent(path)}?v=${sha256.slice(0, 16)}`;
}

export function arxiv(paper: Paper): string {
  return `https://arxiv.org/abs/${paper.basic.id}v${paper.basic.version}`;
}

export function translation(paper: Paper): string | null {
  return paper.featured?.translation ? `/translations/${paper.basic.id}v${paper.basic.version}.zh.pdf` : null;
}

export function links(paper: Paper): string {
  const version = `${paper.basic.id}v${paper.basic.version}`;
  return paperLinks(version, translation(paper));
}

export function paperLinks(version: string, zh: string | null = null): string {
  return [
    [version, `https://arxiv.org/abs/${version}`],
    ["en", `https://arxiv.org/pdf/${version}`],
    ...(zh ? [["zh", zh]] : []),
  ]
    .map(([text, href]) => `<a href="${esc(href!)}" target="_blank" rel="noopener">${esc(text!)}</a>`)
    .join("");
}

export function headline(text: string): string {
  return esc(text).replace(/[A-Za-z0-9][\w.@%×+\-/]*(?: [A-Za-z0-9][\w.@%×+\-/]*)*/g, (run) => `<span class="nw">${run}</span>`);
}

export function directionsText(paper: Paper): string {
  return paper.basic.directions.map((direction) => DIRECTION_NAME[direction]).join(" · ");
}

export function head(renderer: Renderer, paper: Paper, note: Note | null, pending: boolean): Head {
  const link = arxiv(paper);
  const kicker = `<p class="kicker"><span class="tier tier-${paper.tier}">${TIER_NAME[paper.tier]}</span><span class="dirs">${esc(directionsText(paper))}</span>${pending ? '<span class="pending">笔记待补</span>' : ""}</p>`;
  const by = `<span class="au" title="${esc(paper.basic.authors)}">${esc(paper.basic.authors)}</span><span class="links">${links(paper)}</span>`;
  const english = `<a href="${esc(link)}" target="_blank" rel="noopener">${renderer.title(paper)}</a>`;
  return note
    ? { kicker, title: headline(note.title), en: `<p class="en" lang="en">${english}</p>`, deck: "", by: `<p class="by">${by}</p>` }
    : { kicker, title: `<span lang="en">${english}</span>`, en: "", deck: "", by: `<p class="by">${by}</p>` };
}

const FEEDBACK_TIERS: Tier[] = ["featured", "interested", "related", "out"];

export function feedback(paper: Paper): string {
  const buttons = FEEDBACK_TIERS.map((tier) => {
    const classes = [tier === paper.pipeline.tier ? "sys" : "", tier === paper.tier && tier !== paper.pipeline.tier ? "on" : ""].filter(Boolean).join(" ");
    const label = tier === paper.pipeline.tier ? `${TIER_NAME[tier]}（系统给的档位）` : TIER_NAME[tier];
    return `<button type="button"${classes ? ` class="${classes}"` : ""} data-tier="${tier}" aria-pressed="${tier === paper.tier}" aria-label="${label}">${TIER_NAME[tier]}</button>`;
  }).join("");
  const change = paper.tier !== paper.pipeline.tier ? `<span class="fb-change">${TIER_NAME[paper.pipeline.tier]} → <b>${TIER_NAME[paper.tier]}</b></span>` : "";
  return `<div class="fb${change ? " has" : ""}" data-fb="${esc(paper.basic.id)}" data-system="${paper.pipeline.tier}" role="group" aria-label="反馈"><span class="fb-tiers">${buttons}</span><button type="button" class="fb-unsure" data-unsure aria-pressed="false">不确定</button>${change}</div>`;
}

export function erratum(paper: Paper): string {
  return `<div class="erratum" data-erratum="${esc(paper.basic.id)}"><button type="button" class="er-open" data-er-open>笔记有误</button></div>`;
}

export function footMax(withErratum: boolean): string {
  const tiers = FEEDBACK_TIERS.map((tier) => `<button type="button" class="on">${TIER_NAME[tier]}</button>`).join("");
  const erratumMax = withErratum ? `<div class="erratum"><button type="button" class="er-open">笔记有误</button><span class="er-saved">已记下 9 条</span></div>` : "";
  return `<footer class="st-foot"><div class="fb has"><span class="fb-tiers">${tiers}</span><button type="button" class="fb-unsure">不确定 · 待我决定</button><span class="fb-change">Interested → <b>Featured</b></span><label class="fb-why"><input type="text"></label></div>${erratumMax}</footer>`;
}
