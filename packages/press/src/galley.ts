const SPLIT_TOLERANCE = 4;
const INLINE_MARKS = "mark,strong,em,b,i,code";

export type LineKind = "text" | "heading" | "figure" | "block";

export interface Line {
  top: number;
  bottom: number;
  ok: boolean;
  fig: boolean;
  kind: LineKind;
  index: number;
  count: number;
}

interface Boundary {
  container: Node;
  offset: number;
  block: HTMLElement | null;
}

function rowsOf(rects: { top: number; bottom: number }[]): { top: number; bottom: number }[] {
  const rows: { top: number; bottom: number }[] = [];
  for (const r of rects.sort((a, b) => a.top - b.top)) {
    const last = rows.at(-1);
    if (last && r.top < last.bottom - SPLIT_TOLERANCE) {
      last.top = Math.min(last.top, r.top);
      last.bottom = Math.max(last.bottom, r.bottom);
    } else rows.push({ ...r });
  }
  return rows;
}

function textNodes(block: Element): Text[] {
  const walker = document.createTreeWalker(block, NodeFilter.SHOW_TEXT, {
    acceptNode: (node) => (node.parentElement?.closest(".katex") ? NodeFilter.FILTER_REJECT : NodeFilter.FILTER_ACCEPT),
  });
  const out: Text[] = [];
  for (let node = walker.nextNode(); node; node = walker.nextNode()) out.push(node as Text);
  return out;
}

function textRects(block: Element, top0: number): { top: number; bottom: number }[] {
  const range = document.createRange();
  const rects: { top: number; bottom: number }[] = [];
  for (const node of textNodes(block)) {
    range.selectNodeContents(node);
    for (const r of range.getClientRects()) if (r.height && r.width) rects.push({ top: r.top - top0, bottom: r.bottom - top0 });
  }
  for (const math of block.querySelectorAll(".katex")) {
    const r = math.getBoundingClientRect();
    if (r.height && r.width) rects.push({ top: r.top - top0, bottom: r.bottom - top0 });
  }
  return rects;
}

const PROSE = new Set(["P", "LI"]);
const LISTS = new Set(["UL", "OL"]);
const HEADINGS = new Set(["H1", "H2", "H3", "H4", "H5", "H6"]);

function blocksOf(galley: HTMLElement): HTMLElement[] {
  return [...galley.children].flatMap((el) => (LISTS.has(el.tagName) ? [...el.children] : [el])) as HTMLElement[];
}

export function linesOf(galley: HTMLElement): Line[] {
  const top0 = galley.getBoundingClientRect().top;
  const out: Line[] = [];
  for (const el of blocksOf(galley)) {
    const box = el.getBoundingClientRect();
    if (!box.height) continue;
    if (!PROSE.has(el.tagName)) {
      const kind: LineKind = el.tagName === "FIGURE" ? "figure" : HEADINGS.has(el.tagName) ? "heading" : "block";
      out.push({ top: box.top - top0, bottom: box.bottom - top0, ok: kind !== "heading", fig: kind === "figure", kind, index: 0, count: 1 });
      continue;
    }
    const rows = rowsOf(textRects(el, top0));
    const use = rows.length ? rows : [{ top: box.top - top0, bottom: box.bottom - top0 }];
    use.forEach((r, i) => {
      const prevBottom = i ? use[i - 1]!.bottom : box.top - top0;
      const nextTop = i + 1 < use.length ? use[i + 1]!.top : box.bottom - top0;
      out.push({
        top: i ? (prevBottom + r.top) / 2 : prevBottom,
        bottom: i + 1 < use.length ? (r.bottom + nextTop) / 2 : nextTop,
        ok: !(use.length >= 3 && (i === 0 || i === use.length - 2)),
        fig: false,
        kind: "text",
        index: i,
        count: use.length,
      });
    });
  }
  return out.sort((a, b) => a.top - b.top);
}

function charCenter(node: Text, i: number): number | null {
  const range = document.createRange();
  range.setStart(node, i);
  range.setEnd(node, i + 1);
  const r = [...range.getClientRects()].find((x) => x.width || x.height);
  return r ? r.top + r.height / 2 : null;
}

function lineStartIn(block: HTMLElement, y: number): Boundary | null {
  const units: (Text | Element)[] = [...textNodes(block), ...block.querySelectorAll(".katex")];
  units.sort((a, b) => (a.compareDocumentPosition(b) & Node.DOCUMENT_POSITION_FOLLOWING ? -1 : 1));
  for (const unit of units) {
    if (unit instanceof Element) {
      const r = unit.getBoundingClientRect();
      if (r.top + r.height / 2 < y) continue;
      const parent = unit.parentNode!;
      return { container: parent, offset: [...parent.childNodes].indexOf(unit as ChildNode), block };
    }
    let last = unit.data.length - 1;
    while (last >= 0 && charCenter(unit, last) == null) last--;
    if (last < 0 || charCenter(unit, last)! < y) continue;
    let lo = 0;
    let hi = last;
    while (lo < hi) {
      const mid = (lo + hi) >> 1;
      const at = charCenter(unit, mid);
      if (at != null && at >= y) hi = mid;
      else lo = mid + 1;
    }
    return { container: unit, offset: lo, block };
  }
  return null;
}

function splitPoint(container: Element, y: number): Boundary | null {
  for (const el of container.children) {
    if (LISTS.has(el.tagName)) {
      const inner = splitPoint(el, y);
      if (inner) return inner;
      continue;
    }
    if (!PROSE.has(el.tagName)) {
      if (el.getBoundingClientRect().top >= y - 1) return { container, offset: [...container.childNodes].indexOf(el), block: null };
      continue;
    }
    const at = lineStartIn(el as HTMLElement, y);
    if (!at) continue;
    const lead = document.createRange();
    lead.setStart(el, 0);
    lead.setEnd(at.container, at.offset);
    return lead.toString().trim() ? at : { container, offset: [...container.childNodes].indexOf(el), block: null };
  }
  return null;
}

export function split(galley: HTMLElement, starts: readonly (number | null)[], continued: (block: Element) => void): string[] {
  const top0 = galley.getBoundingClientRect().top;
  const points = starts.map((y) => (y === null ? null : splitPoint(galley, top0 + y)));
  const pieces: string[] = [];
  for (let c = points.length - 1; c >= 0; c--) {
    const at = points[c];
    if (!at) {
      pieces.unshift("");
      continue;
    }
    const range = document.createRange();
    range.setStart(at.container, at.offset);
    range.setEnd(galley, galley.childNodes.length);
    const box = document.createElement("div");
    box.append(range.extractContents());
    if (at.block) {
      const cont = box.querySelector(at.block.tagName);
      if (cont) continued(cont);
    }
    for (const el of [...box.querySelectorAll(INLINE_MARKS), ...galley.querySelectorAll(INLINE_MARKS)])
      if (!el.closest(".katex") && !el.textContent?.trim() && !el.querySelector("img,.katex")) el.remove();
    pieces.unshift(box.innerHTML);
  }
  pieces.unshift(galley.innerHTML);
  return pieces;
}
