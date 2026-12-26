import { probe } from "./engine.ts";
import { linesOf, split, type Line } from "./galley.ts";

const GALLEY = "[data-press-galley]";
const ANCHOR = "data-press-anchor";
const FALLBACK_LINE = 27;
const BALANCE_STEP = 2;
const ROOMY_LINES = 4;

export interface PageBox {
  columns: number;
  column: number;
  gap: number;
  height: number;
  minLines: number;
}

export interface Flow {
  head: HTMLElement | null;
  galley: HTMLElement;
  floats: readonly HTMLElement[];
  continued(block: Element): void;
}

export interface Column {
  html: string;
  height: number;
}

export interface Leaf {
  head: boolean;
  top: number[];
  bottom: number[];
  columns: Column[];
  last: boolean;
}

interface Span {
  from: number;
  to: number;
}

interface Measured {
  lines: Line[];
  anchors: Map<number, number>;
  height: number;
  lineH: number;
}

export const anchorAttribute = ANCHOR;

export function pageWidth(box: PageBox): number {
  return box.columns * box.column + (box.columns - 1) * box.gap;
}

function heightOf(el: HTMLElement, width: number): number {
  const box = document.createElement("div");
  box.style.display = "flow-root";
  box.append(el.cloneNode(true));
  return probe(box, width, (wrap) => wrap.getBoundingClientRect().height);
}

function galleyIn(root: HTMLElement): HTMLElement {
  const galley = root.matches(GALLEY) ? root : root.querySelector<HTMLElement>(GALLEY);
  if (!galley) throw new Error("排版内容里没有标出正文（data-press-galley）");
  return galley;
}

function measureGalley(flow: Flow, box: PageBox): Measured {
  return probe(flow.galley.cloneNode(true) as HTMLElement, box.column, (root) => {
    const galley = galleyIn(root);
    const top0 = galley.getBoundingClientRect().top;
    const anchors = new Map<number, number>();
    for (const marker of galley.querySelectorAll<HTMLElement>(`[${ANCHOR}]`))
      for (const f of marker.getAttribute(ANCHOR)!.split(" ")) anchors.set(Number(f), marker.getBoundingClientRect().top - top0);
    const lines = linesOf(galley);
    const text = lines
      .filter((line) => line.kind === "text")
      .map((line) => line.bottom - line.top)
      .sort((a, b) => a - b);
    return { lines, anchors, height: galley.getBoundingClientRect().height, lineH: text[text.length >> 1] ?? FALLBACK_LINE };
  });
}

function breakable(lines: readonly Line[], i: number): boolean {
  const line = lines[i]!;
  if (i + 1 >= lines.length) return true;
  if (i + 2 === lines.length) return false;
  if (line.kind === "heading") return false;
  if (i > 0 && lines[i - 1]!.kind === "heading") return false;
  if (line.kind === "text" && line.count >= 2 && (line.index === 0 || line.index === line.count - 2)) return false;
  return true;
}

export function paginate(flow: Flow, box: PageBox): Leaf[] {
  const width = pageWidth(box);
  const headH = flow.head ? heightOf(flow.head, width) : 0;
  const floatH = flow.floats.map((el) => heightOf(el, width));
  const { lines, anchors, height, lineH } = measureGalley(flow, box);
  const minText = box.minLines * lineH;
  const anchorOf = (f: number) => anchors.get(f) ?? height;
  for (const [f, h] of floatH.entries()) if (h > box.height) throw new Error(`第 ${f + 1} 张整页宽的图比一页还高（${Math.round(h)} > ${box.height}）`);
  if (headH > box.height) throw new Error(`标题区比一页还高（${Math.round(headH)} > ${box.height}）`);

  const pending = floatH.map((_, f) => f).sort((a, b) => anchorOf(a) - anchorOf(b) || a - b);
  const fillColumn = (from: number, li: number, room: number): { span: Span; next: number } => {
    let best: number | null = null;
    let fits: number | null = null;
    for (let i = li; i < lines.length; i++) {
      if (lines[i]!.bottom - from > room) break;
      fits = i;
      if (breakable(lines, i)) best = i;
    }
    if (best === null && fits !== null && room > ROOMY_LINES * lineH) best = fits;
    if (best === null) return { span: { from, to: from }, next: li };
    return { span: { from, to: lines[best]!.bottom }, next: best + 1 };
  };
  const startOf = (li: number, after: number) => {
    const line = lines[li];
    return line && (line.kind !== "text" || line.index === 0) ? Math.max(after, line.top) : after;
  };
  const fillPage = (from: number, li: number, room: number) => {
    const spans: Span[] = [];
    let at = from;
    let next = li;
    for (let c = 0; c < box.columns; c++) {
      const filled = fillColumn(at, next, room);
      spans.push(filled.span);
      next = filled.next;
      if (filled.span.to > filled.span.from) at = startOf(filled.next, filled.span.to);
    }
    return { spans, next, from: at };
  };

  const pages: { head: boolean; top: number[]; bottom: number[]; spans: Span[]; room: number }[] = [];
  let from = 0;
  let li = 0;
  while (li < lines.length || pending.length || (pages.length === 0 && flow.head)) {
    const first = pages.length === 0;
    let avail = box.height - (first ? headH : 0);
    const top: number[] = [];
    const bottom: number[] = [];
    const textLeft = li < lines.length;
    for (const slot of ["top", "bottom"] as const) {
      const f = pending[0];
      if (f === undefined) break;
      const reach = from + box.columns * avail;
      if (textLeft && anchorOf(f) >= reach) break;
      const early = !textLeft || anchorOf(f) - from < (reach - from) / 2;
      if (slot === "top" && !early) continue;
      const after = avail - floatH[f]!;
      const alone = !first && top.length === 0 && bottom.length === 0 && anchorOf(f) < from;
      if (after < (textLeft ? minText : 0) && !(alone && after >= 0)) break;
      (slot === "top" ? top : bottom).push(f);
      pending.shift();
      avail = after;
    }
    let room = avail;
    let filled = fillPage(from, li, room);
    if (filled.next >= lines.length && box.columns > 1) {
      for (let r = Math.min(avail, Math.ceil((height - from) / box.columns)); r < avail; r += BALANCE_STEP) {
        const tried = fillPage(from, li, r);
        if (tried.next >= lines.length) {
          room = r;
          filled = tried;
          break;
        }
      }
    }
    if (filled.next === li && !top.length && !bottom.length && !(first && flow.head) && textLeft) throw new Error(`排不下第 ${li + 1} 行：一页的高度放不下这一行`);
    pages.push({ head: first && flow.head !== null, top, bottom, spans: filled.spans, room });
    from = filled.from;
    li = filled.next;
  }

  const spans = pages.flatMap((page) => page.spans);
  const firstFilled = spans.findIndex((span) => span.to > span.from);
  const html =
    firstFilled < 0
      ? spans.map(() => "")
      : probe(flow.galley.cloneNode(true) as HTMLElement, box.column, (root) => {
          const galley = galleyIn(root);
          for (const marker of galley.querySelectorAll(`[${ANCHOR}]`)) marker.removeAttribute(ANCHOR);
          const pieces = split(
            galley,
            spans.slice(firstFilled + 1).map((span) => (span.to > span.from ? span.from : null)),
            flow.continued,
          );
          return [...spans.slice(0, firstFilled).map(() => ""), ...pieces];
        });
  let k = 0;
  return pages.map((page, p) => ({
    head: page.head,
    top: page.top,
    bottom: page.bottom,
    columns: page.spans.map(() => ({ html: html[k++]!, height: page.room })),
    last: p === pages.length - 1,
  }));
}
