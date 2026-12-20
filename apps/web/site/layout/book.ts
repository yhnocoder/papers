import { element } from "@papers/press/engine";
import { esc } from "@papers/press/html";
import { anchorAttribute, paginate, type Leaf, type PageBox } from "@papers/press/pages";
import type { BookGeometry } from "../frame.ts";
import { atomsHTML, blockStarts, continued, FIG_FILL, figureCap, figureMarkup, headMarkup, naturalWidth } from "./parts.ts";
import type { BookSpec, StorySpec } from "./spec.ts";

const MIN_LINES = 6;
const HEAD_SPAN = 2;
const PLATE_PAD: Record<string, number> = { broadsheet: 0, magazine: 24 };

interface Laid {
  leaf: Leaf;
  wrap: string;
  cols: string;
  head: string;
  floats: string[];
  id: string | null;
  label: string;
  folio: boolean;
}

interface Plan {
  wrap: string;
  cols: string;
  head: string | null;
  galley: string;
  floats: string[];
  id: string | null;
  label: string;
  folio: boolean;
}

function within(style: string, wrap: string, inner: string): HTMLElement {
  return element(`<div class="bk-${style}">${wrap.replace("%", inner)}</div>`);
}

const MARK = "data-float-at";
const MARKS = new RegExp(`((?:<i ${MARK}="\\d+"></i>)+)<(\\w+)`, "g");

function anchored(html: string): string {
  const out = html.replace(MARKS, (_, marks: string, tag: string) => `<${tag} ${anchorAttribute}="${[...marks.matchAll(/"(\d+)"/g)].map((m) => m[1]).join(" ")}"`);
  if (out.includes(MARK)) throw new Error("整页宽的图没有找到可以挂靠的段落");
  return out;
}

function storyPlan(spec: StorySpec, style: string, box: PageBox, page: number, label: string): Plan {
  const starts = blockStarts(spec.atoms).filter((v) => v < spec.atoms.length);
  const nearest = (at: number) => starts.reduce((best, v) => (Math.abs(v - at) < Math.abs(best - at) ? v : best), 0);
  const inserts = new Map<number, string>();
  const put = (at: number, html: string) => inserts.set(at, (inserts.get(at) ?? "") + html);
  const floats: string[] = [];
  const pad = PLATE_PAD[style]!;
  spec.figures.forEach((f, rank) => {
    const natural = naturalWidth(f, figureCap(spec, rank));
    const number = style === "magazine" ? `<b class="fno">图 ${rank + 1}</b>` : "";
    if (box.column - pad >= natural * FIG_FILL) put(f.at, figureMarkup(spec.id, f, Math.min(box.column - pad, natural), number, pad));
    else {
      put(nearest(f.at), `<i ${MARK}="${floats.length}"></i>`);
      floats.push(`<div class="wfig pfig">${figureMarkup(spec.id, f, Math.min(page - pad, natural), number, pad)}</div>`);
    }
  });
  return {
    wrap: `<div class="story tier-featured leaf-flow">%</div>`,
    cols: "st-cols st-text leaf-cols",
    head: headMarkup(spec, HEAD_SPAN),
    galley: `<div class="st-text"><div class="galley" data-press-galley>${anchored(atomsHTML(spec.atoms, inserts))}${spec.footMax}</div></div>`,
    floats,
    id: spec.id,
    label,
    folio: true,
  };
}

function lay(plan: Plan, style: string, box: PageBox): Laid[] {
  const leaves = paginate(
    {
      head: plan.head === null ? null : within(style, plan.wrap, plan.head),
      galley: within(style, plan.wrap, plan.galley),
      floats: plan.floats.map((html) => within(style, plan.wrap, html)),
      continued,
    },
    box,
  );
  return leaves.map((leaf, i) => ({ leaf, wrap: plan.wrap, cols: plan.cols, head: plan.head ?? "", floats: plan.floats, id: i === 0 ? plan.id : null, label: plan.label, folio: plan.folio || i > 0 }));
}

function columnsHTML(leaf: Leaf, box: PageBox, cols: string, foot: { max: string; real: string } | null): string {
  const height = leaf.columns[0]?.height ?? 0;
  const cells = leaf.columns.map((column, c) => {
    let html = column.html;
    if (foot && leaf.last && html.includes(foot.max)) html = html.replace(foot.max, foot.real);
    return `<div class="col${c ? " ruled" : ""}"><div class="galley">${html}</div></div>`;
  });
  return `<div class="${cols}" style="grid-template-columns:repeat(${box.columns},${box.column}px);column-gap:${box.gap}px;--rule-gap:${box.gap}px;height:${Math.ceil(height)}px">${cells.join("")}</div>`;
}

function runningHead(spec: BookSpec, n: number, left: boolean, label: string): string {
  const inner = left || spec.style === "magazine" ? label : `<span>${esc(spec.running.date)}</span>`;
  return `<header class="rh${left ? "" : " rh-r"}"><span class="rh-n">${n}</span><span class="rh-t">${inner}</span></header>`;
}

export function layBook(spec: BookSpec, g: BookGeometry): { html: string; spreads: number } {
  const stories = spec.stories;
  const box: PageBox = { columns: 2, column: g.column, gap: g.gap, height: g.body, minLines: MIN_LINES };
  const { style } = spec;
  const label = `<span>${esc(spec.running.title)}</span>${spec.running.count ? `<small>${esc(spec.running.count)}</small>` : ""}`;
  const plans: Plan[] = [
    {
      wrap: `<div class="front guide">%</div>`,
      cols: "st-cols leaf-cols guide-text",
      head: spec.front,
      galley: `<div class="galley" data-press-galley>${spec.guide}</div>`,
      floats: [],
      id: null,
      label,
      folio: false,
    },
    ...(spec.toc ? [{ wrap: `<div class="toc">%</div>`, cols: "st-cols leaf-cols", head: spec.toc, galley: `<div class="galley" data-press-galley></div>`, floats: [], id: null, label: "<span>目录</span>", folio: true }] : []),
    ...stories.map((story) => storyPlan(story, style, box, g.page, label)),
  ];
  const feet = new Map(stories.map((story) => [story.id, { max: story.footMax, real: story.foot }]));
  const laid: Laid[] = [];
  let currentFoot: { max: string; real: string } | null = null;
  const leafHTML: string[] = [];
  for (const plan of plans) {
    currentFoot = plan.id ? feet.get(plan.id)! : null;
    for (const one of lay(plan, style, box)) {
      laid.push(one);
      const n = laid.length;
      const left = n % 2 === 1;
      const { leaf } = one;
      const inner = [
        leaf.head ? one.head : "",
        ...leaf.top.map((f) => one.floats[f]!.replace('class="wfig pfig"', 'class="wfig pfig top"')),
        leaf.columns.some((column) => column.html) ? columnsHTML(leaf, box, one.cols, currentFoot) : "",
        ...leaf.bottom.map((f) => one.floats[f]!.replace('class="wfig pfig"', 'class="wfig pfig bottom"')),
      ].join("");
      if (currentFoot && leaf.last && !inner.includes(currentFoot.real)) throw new Error(`${plan.id} 的反馈行没有排进最后一页`);
      leafHTML.push(
        `<section class="leaf${left ? "" : " leaf-r"}"${one.id ? ` id="p-${esc(one.id)}" data-paper="${esc(one.id)}"` : ""} style="width:${g.page}px">${one.folio ? runningHead(spec, n, left, one.label) : '<div class="rh rh-none"></div>'}<div class="leaf-body" style="height:${g.body}px">${one.wrap.replace("%", inner)}</div></section>`,
      );
    }
  }
  if (leafHTML.length % 2) leafHTML.push(`<section class="leaf leaf-r leaf-end" style="width:${g.page}px">${runningHead(spec, leafHTML.length + 1, false, label)}<div class="leaf-body" style="height:${g.body}px">${spec.end}</div></section>`);
  const spreads: string[] = [];
  for (let i = 0; i < leafHTML.length; i += 2)
    spreads.push(`<div class="spread" data-spread="${i / 2 + 1}" style="width:${g.width}px;height:${g.height}px;padding:${g.top}px ${g.margin}px ${g.bottom}px;column-gap:${g.gutter}px;--gutter:${g.gutter}px">${leafHTML[i]}${leafHTML[i + 1]}</div>`);
  return {
    html: `<div class="book bk-${style}" data-spreads="${spreads.length}" style="width:${g.width}px;height:${g.height}px;--rh:${g.head}px;--rh-gap:${g.headGap}px"><div class="track">${spreads.join("")}</div></div>`,
    spreads: spreads.length,
  };
}

export function checkBook(host: HTMLElement): void {
  for (const leaf of host.querySelectorAll<HTMLElement>(".leaf")) {
    const body = leaf.querySelector<HTMLElement>(".leaf-body")!;
    const flow = body.firstElementChild as HTMLElement | null;
    const n = leaf.querySelector(".rh-n")?.textContent ?? "?";
    if (flow && flow.scrollHeight > body.clientHeight + 1)
      throw new Error(`第 ${n} 页的内容超出页面：${flow.scrollHeight} > ${body.clientHeight}（${[...flow.children].map((el) => `${el.className} ${(el as HTMLElement).offsetHeight}`).join("，")}）`);
    for (const col of leaf.querySelectorAll<HTMLElement>(".leaf-cols > .col")) {
      const galley = col.firstElementChild as HTMLElement;
      if (galley.offsetHeight > col.clientHeight + 1) throw new Error(`第 ${n} 页有一栏的文字超出栏高：${galley.offsetHeight} > ${col.clientHeight}`);
    }
  }
}
