import { element } from "@papers/press/engine";
import { esc } from "@papers/press/html";
import { anchorAttribute, paginate, type Leaf, type PageBox } from "@papers/press/pages";
import type { BookGeometry } from "../frame.ts";
import { atomsHTML, blockStarts, continued, FIG_FILL, figureCap, figureMarkup, headMarkup, naturalWidth } from "./parts.ts";
import type { BookSpec, StorySpec } from "./spec.ts";

const HEAD_SPAN = 2;
const MIN_LINES = 6;

interface Plan {
  wrap: string;
  cols: string;
  head: string | null;
  galley: string;
  floats: string[];
  id: string | null;
  label: string | null;
  foot: { max: string; real: string } | null;
}

interface Laid {
  leaf: Leaf;
  plan: Plan;
  first: boolean;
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

function storyPlan(spec: StorySpec, box: PageBox, g: BookGeometry, label: string): Plan {
  const starts = blockStarts(spec.atoms).filter((v) => v < spec.atoms.length);
  const nearest = (at: number) => starts.reduce((best, v) => (Math.abs(v - at) < Math.abs(best - at) ? v : best), 0);
  const inserts = new Map<number, string>();
  const put = (at: number, html: string) => inserts.set(at, (inserts.get(at) ?? "") + html);
  const floats: string[] = [];
  spec.figures.forEach((f, rank) => {
    const float = (html: string) => {
      put(nearest(f.at), `<i ${MARK}="${floats.length}"></i>`);
      floats.push(`<div class="wfig pfig">${html}</div>`);
    };
    const natural = naturalWidth(f, figureCap(spec, rank));
    if (box.column >= natural * FIG_FILL) put(f.at, figureMarkup(spec.id, f, Math.min(box.column, natural)));
    else float(figureMarkup(spec.id, f, Math.min(g.page, natural)));
  });
  return {
    wrap: `<div class="story tier-featured leaf-flow">%</div>`,
    cols: "st-cols st-text leaf-cols",
    head: headMarkup(spec, HEAD_SPAN),
    galley: `<div class="st-text"><div class="galley" data-press-galley>${anchored(atomsHTML(spec.atoms, inserts))}${spec.footMax}</div></div>`,
    floats,
    id: spec.id,
    label,
    foot: { max: spec.footMax, real: spec.foot },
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
  return leaves.map((leaf, i) => ({ leaf, plan, first: i === 0 }));
}

function columnsHTML(leaf: Leaf, box: PageBox, cols: string, foot: Plan["foot"]): string {
  const height = leaf.columns[0]?.height ?? 0;
  const cells = leaf.columns.map((column, c) => {
    let html = column.html;
    if (foot && leaf.last && html.includes(foot.max)) html = html.replace(foot.max, foot.real);
    return `<div class="col${c ? " ruled" : ""}"><div class="galley">${html}</div></div>`;
  });
  return `<div class="${cols}" style="grid-template-columns:repeat(${box.columns},${box.column}px);column-gap:${box.gap}px;--rule-gap:${box.gap}px;height:${Math.ceil(height)}px">${cells.join("")}</div>`;
}

function runningHead(spec: BookSpec, n: number, left: boolean, label: string): string {
  const inner = left ? label : `<span>${esc(spec.running.date)}</span>`;
  return `<header class="rh${left ? "" : " rh-r"}"><span class="rh-n">${n}</span><span class="rh-t">${inner}</span></header>`;
}

function leafHTML(g: BookGeometry, n: number, inner: string, rh: string, id: string | null): string {
  const left = n % 2 === 1;
  const sides = left ? `${g.gutter / 2}px ${g.bottom}px ${g.margin}px` : `${g.margin}px ${g.bottom}px ${g.gutter / 2}px`;
  return `<section class="leaf${left ? "" : " leaf-r"}"${id ? ` id="p-${esc(id)}" data-paper="${esc(id)}"` : ""} style="width:${g.width / 2}px;height:${g.height}px;padding:${g.top}px ${sides}">${rh}<div class="leaf-body" style="height:${g.body}px">${inner}</div></section>`;
}

export function layBook(spec: BookSpec, g: BookGeometry): { html: string; spreads: number } {
  const { style } = spec;
  const box: PageBox = { columns: 2, column: g.column, gap: g.gap, height: g.body, minLines: MIN_LINES };
  const label = `<span>${esc(spec.running.title)}</span>${spec.running.count ? `<small>${esc(spec.running.count)}</small>` : ""}`;
  const front = lay(
    {
      wrap: `<div class="front guide">%</div>`,
      cols: "st-cols leaf-cols guide-text",
      head: spec.front,
      galley: `<div class="galley" data-press-galley>${spec.guide}</div>`,
      floats: [],
      id: null,
      label: null,
      foot: null,
    },
    style,
    box,
  );
  const stories = spec.stories.map((story) => lay(storyPlan(story, box, g, label), style, box));
  const leaves: string[] = [...front, ...stories.flat()].map((one, i) => {
    const n = i + 1;
    const { leaf, plan } = one;
    const inner = [
      leaf.head ? plan.head! : "",
      ...leaf.top.map((f) => plan.floats[f]!.replace('class="wfig pfig"', 'class="wfig pfig top"')),
      leaf.columns.some((column) => column.html) ? columnsHTML(leaf, box, plan.cols, plan.foot) : "",
      ...leaf.bottom.map((f) => plan.floats[f]!.replace('class="wfig pfig"', 'class="wfig pfig bottom"')),
    ].join("");
    if (plan.foot && leaf.last && !inner.includes(plan.foot.real)) throw new Error(`${plan.id} 的反馈行没有排进最后一页`);
    const folio = plan.label ?? (one.first ? null : label);
    return leafHTML(g, n, plan.wrap.replace("%", inner), folio === null ? '<div class="rh rh-none"></div>' : runningHead(spec, n, n % 2 === 1, folio), one.first ? plan.id : null);
  });
  if (leaves.length % 2) leaves.push(leafHTML(g, leaves.length + 1, spec.end, runningHead(spec, leaves.length + 1, false, label), null).replace('class="leaf leaf-r"', 'class="leaf leaf-r leaf-end"'));
  const spreads: string[] = [];
  for (let i = 0; i < leaves.length; i += 2) spreads.push(`<div class="spread" data-spread="${i / 2 + 1}" style="width:${g.width}px;height:${g.height}px">${leaves[i]}${leaves[i + 1]}</div>`);
  return {
    html: `<div class="book bk-${style}" data-spreads="${spreads.length}" style="width:${g.width}px;height:${g.height}px;--rh:${g.head}px;--rh-gap:${g.headGap}px;--top:${g.top}px;--bottom:${g.bottom}px"><div class="track">${spreads.join("")}</div></div>`,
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
