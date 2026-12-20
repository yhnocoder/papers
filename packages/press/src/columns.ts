const BAD_START = /^[，。、；：？！）」』》”’…]/;
const BAD_END = /[（「『《“‘]$/;
const MIN_UNITS = 8;
const MIN_LINES = 2;
const PUNCTUATION_TRIES = 6;
const FIT_SLACK = 0.5;

const atomic = (node: Node): node is Element => node instanceof Element && (node.classList.contains("katex") || node.tagName === "CODE");

export function units(node: Node): number {
  let n = 0;
  for (const child of node.childNodes) {
    if (child instanceof Text) n += child.data.length;
    else if (atomic(child)) n += 1;
    else n += units(child);
  }
  return n;
}

export function cut<T extends Element>(block: T, n: number): T {
  const copy = block.cloneNode(true) as T;
  let left = n;
  const walk = (node: Node) => {
    for (const child of [...node.childNodes]) {
      if (left <= 0) child.remove();
      else if (child instanceof Text) {
        if (child.data.length > left) {
          child.data = child.data.slice(0, left);
          left = 0;
        } else left -= child.data.length;
      } else if (atomic(child)) left -= 1;
      else walk(child);
    }
  };
  walk(copy);
  return copy;
}

export function rest<T extends Element>(block: T, n: number): T {
  const copy = block.cloneNode(true) as T;
  let skip = n;
  const walk = (node: Node) => {
    for (const child of [...node.childNodes]) {
      if (skip <= 0) return;
      if (child instanceof Text) {
        if (child.data.length > skip) {
          child.data = child.data.slice(skip);
          skip = 0;
        } else {
          skip -= child.data.length;
          child.remove();
        }
      } else if (atomic(child)) {
        skip -= 1;
        child.remove();
      } else {
        walk(child);
        if (!child.textContent && !(child as Element).querySelector?.(".katex")) child.remove();
      }
    }
  };
  walk(copy);
  copy.classList.add("cont");
  return copy;
}

export const fits = (column: HTMLElement) => column.scrollHeight <= column.clientHeight + FIT_SLACK;

export const lineHeight = (el: Element) => parseFloat(getComputedStyle(el).lineHeight);

function heightIn(column: HTMLElement, node: HTMLElement): number {
  column.append(node);
  const h = node.getBoundingClientRect().height;
  node.remove();
  return h;
}

function avoidBadBreak(block: HTMLElement, k: number): number {
  for (let i = 0; i < PUNCTUATION_TRIES; i++) {
    if (BAD_START.test(rest(block, k).textContent ?? "") || BAD_END.test(cut(block, k).textContent ?? "")) k--;
    else break;
  }
  return k;
}

export function fill(column: HTMLElement, queue: HTMLElement[]): void {
  while (queue.length) {
    const node = queue[0]!;
    column.append(node);
    if (fits(column)) {
      queue.shift();
      continue;
    }
    node.remove();
    if (node.tagName !== "P") break;
    let lo = 0;
    let hi = units(node);
    while (lo < hi) {
      const mid = (lo + hi + 1) >> 1;
      const trial = cut(node, mid);
      column.append(trial);
      const ok = fits(column);
      trial.remove();
      if (ok) lo = mid;
      else hi = mid - 1;
    }
    const lh = lineHeight(column);
    const lines = Math.round(heightIn(column, cut(node, lo)) / lh);
    if (lines < MIN_LINES || lo < MIN_UNITS) break;
    let k = avoidBadBreak(node, lo);
    if (Math.round(heightIn(column, rest(node, k)) / lh) < MIN_LINES) {
      if (lines < MIN_LINES + 1) break;
      const h0 = heightIn(column, cut(node, k));
      while (k > MIN_UNITS && heightIn(column, cut(node, k)) > h0 - lh / 2) k--;
      k = avoidBadBreak(node, k);
    }
    column.append(cut(node, k));
    queue[0] = rest(node, k);
    break;
  }
  const last = column.lastElementChild as HTMLElement | null;
  if (last && last.tagName === "H4" && queue.length) {
    last.remove();
    queue.unshift(last);
  }
}

export interface Shrink {
  from: number;
  step: number;
}

export function shrink(box: HTMLElement, columns: readonly HTMLElement[], nodes: readonly HTMLElement[], { from, step }: Shrink): number {
  const full = box.clientHeight;
  box.style.flex = "none";
  for (let h = from; ; h += step) {
    box.style.height = `${Math.min(h, full)}px`;
    columns.forEach((column) => column.replaceChildren());
    const queue = nodes.map((node) => node.cloneNode(true) as HTMLElement);
    for (const column of columns) fill(column, queue);
    if (!queue.length) return full - Math.min(h, full);
    if (h >= full) {
      columns.forEach((column) => column.replaceChildren());
      box.style.flex = "";
      box.style.height = "";
      const again = nodes.slice();
      for (const column of columns) fill(column, again);
      if (again.length) throw new Error(`栏里的内容在原来的高度下也放不下了（还剩 ${again.length} 段）`);
      return 0;
    }
  }
}

export const FROZEN = "data-lines";
const SPACE = /\s/;

type Unit = { node: Text; at: number } | { node: Element; at: null };

function unitsOf(block: Element): Unit[] {
  const out: Unit[] = [];
  const walk = (node: Node) => {
    for (const child of node.childNodes) {
      if (child instanceof Text) for (let i = 0; i < child.data.length; i++) out.push({ node: child, at: i });
      else if (atomic(child) && child.classList.contains("katex")) out.push({ node: child, at: null });
      else walk(child);
    }
  };
  walk(block);
  return out;
}

function rectOf(unit: Unit, range: Range): DOMRect | null {
  if (unit.at === null) return unit.node.getBoundingClientRect();
  const { node, at } = unit;
  const ch = node.data[at]!;
  if (SPACE.test(ch) || (ch >= "\udc00" && ch <= "\udfff")) return null;
  range.setStart(node, at);
  range.setEnd(node, Math.min(node.data.length, at + (ch >= "\ud800" && ch <= "\udbff" ? 2 : 1)));
  return [...range.getClientRects()].find((r) => r.width || r.height) ?? null;
}

function lineStarts(block: Element): Unit[] {
  const range = document.createRange();
  const starts: Unit[] = [];
  let line: { top: number; bottom: number } | null = null;
  for (const unit of unitsOf(block)) {
    const r = rectOf(unit, range);
    if (!r || (!r.width && !r.height)) continue;
    const middle = r.top + r.height / 2;
    if (line && middle < line.bottom) continue;
    starts.push(unit);
    line = { top: r.top, bottom: r.bottom };
  }
  return starts;
}

function previousContent(node: Node): Node | null {
  let previous = node.previousSibling;
  while (previous instanceof Text && !previous.data.trim()) previous = previous.previousSibling;
  return previous;
}

function afterBreak(unit: Unit, block: Element): boolean {
  if (unit.at !== null && unit.node.data.slice(0, unit.at).trim()) return false;
  let node: Node | null = unit.node;
  while (node && node !== block) {
    const previous = previousContent(node);
    if (previous) return previous instanceof HTMLBRElement;
    node = node.parentNode;
  }
  return false;
}

function outermostOpening(node: ChildNode, block: Element): ChildNode {
  let outer = node;
  while (outer.parentElement && outer.parentElement !== block && !previousContent(outer)) outer = outer.parentElement;
  return outer;
}

export function freezeLines(root: Element, selector: string): void {
  for (const block of root.querySelectorAll(selector)) {
    if (block.closest(`[${FROZEN}]`)) continue;
    const starts = lineStarts(block);
    for (const unit of starts.slice(1).reverse()) {
      if (afterBreak(unit, block)) continue;
      const first = unit.at === null || unit.at === 0 ? unit.node : unit.node.splitText(unit.at);
      outermostOpening(first, block).before(document.createElement("br"));
    }
    block.setAttribute(FROZEN, String(starts.length));
    const after = lineStarts(block).length;
    if (after !== starts.length) throw new Error(`定死断行后行数变了（${starts.length} → ${after}）：${block.textContent?.slice(0, 40)}`);
  }
}
