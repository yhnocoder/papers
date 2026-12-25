export const COLUMNS = 4;

const COMPOSITIONS = [[4], [3, 1], [1, 3], [2, 2], [2, 1, 1], [1, 2, 1], [1, 1, 2], [1, 1, 1, 1]];
const MAX_ROW_MODULES = 5;
const STACK_SEP = 41;
const STACK_EXTRA = 40;
const ROW_COST = 150;
const SPAN_COST = 700;
const SHRINK_COST = 0.25;
const HOLE_COST = 4;
const HOLE_TOLERANCE = 60;
const DEEP_HOLE_COST = 0.06;
const COMBO_LIMIT = 4096;
const STACK_CHOICES = 12;
const CROWDED_CHOICES = 3;
const FIT_STEPS = 9;

export interface Geometry {
  readonly width: number;
  readonly gap: number;
  readonly col: number;
  w(columns: number): number;
}

export interface Variant {
  readonly id: string;
  readonly cost: number;
  readonly elastic: boolean;
}

export interface Module<V extends Variant = Variant> {
  readonly kind: string;
  readonly spans: readonly number[];
  readonly preferred: number | null;
  readonly weight: number;
  readonly lock?: boolean;
  readonly rail?: boolean;
  readonly alone?: boolean;
  variants(span: number, geo: Geometry): readonly V[];
  build(span: number, variant: V, t: number, geo: Geometry): HTMLElement;
  flowParts?(geo: Geometry): HTMLElement[];
}

interface Extent {
  min: number;
  max: number;
}

interface Option {
  variant: Variant;
  extent: Extent;
}

interface Combo extends Extent {
  cost: number;
  choice: Option[];
}

interface Stack {
  w: number;
  mods: Placed[];
}

type Row = { kind: "flow"; mods: Placed[]; cost: number } | { kind: "grid"; stacks: Stack[]; H: number; picks: Combo[]; cost: number };

interface Plan {
  cost: number;
  rows: Row[];
}

class Placed {
  readonly extents = new Map<string, Extent>();
  readonly #variants = new Map<string, readonly Variant[]>();

  readonly module: Module<Variant>;

  constructor(module: Module<Variant>) {
    this.module = module;
  }

  variants(span: number, geo: Geometry): readonly Variant[] {
    const key = `${span}|${geo.col}`;
    let list = this.#variants.get(key);
    if (!list) {
      list = this.module.variants(span, geo);
      this.#variants.set(key, list);
    }
    return list;
  }
}

export function geometry(width: number): Geometry {
  const gap = width >= 1560 ? 36 : 30;
  const col = (width - (COLUMNS - 1) * gap) / COLUMNS;
  return { width, gap, col, w: (k) => Math.round(k * col + (k - 1) * gap) };
}

let boxes: { outer: HTMLElement; inner: HTMLElement } | null = null;

function measureBoxes(): { outer: HTMLElement; inner: HTMLElement } {
  if (!boxes) {
    const outer = document.createElement("div");
    outer.className = "measure";
    outer.setAttribute("aria-hidden", "true");
    const inner = outer.cloneNode() as HTMLElement;
    document.body.append(outer, inner);
    boxes = { outer, inner };
  }
  return boxes;
}

export function measure(el: HTMLElement, width: number): number {
  const { outer } = measureBoxes();
  outer.style.width = `${width}px`;
  outer.replaceChildren(el);
  const height = el.getBoundingClientRect().height;
  outer.replaceChildren();
  return height;
}

export function probe<T>(el: HTMLElement, width: number, read: (el: HTMLElement) => T): T {
  const { inner } = measureBoxes();
  inner.style.width = `${width}px`;
  inner.replaceChildren(el);
  const out = read(el);
  inner.replaceChildren();
  return out;
}

export function element(html: string): HTMLElement {
  const template = document.createElement("template");
  template.innerHTML = html.trim();
  const first = template.content.firstElementChild;
  if (!(first instanceof HTMLElement)) throw new Error(`没有生成元素：${html.slice(0, 80)}`);
  return first;
}

function extentOf(placed: Placed, span: number, variant: Variant, geo: Geometry): Extent {
  const key = `${span}|${variant.id}`;
  const known = placed.extents.get(key);
  if (known) return known;
  const width = geo.w(span);
  const low = measure(placed.module.build(span, variant, 0, geo), width);
  const high = variant.elastic ? measure(placed.module.build(span, variant, 1, geo), width) : low;
  const extent = { min: Math.min(low, high), max: Math.max(low, high) };
  placed.extents.set(key, extent);
  return extent;
}

function fit(placed: Placed, span: number, variant: Variant, target: number, geo: Geometry): HTMLElement {
  const { module } = placed;
  if (!variant.elastic) return module.build(span, variant, 0, geo);
  const extent = extentOf(placed, span, variant, geo);
  if (target >= extent.max) return module.build(span, variant, 1, geo);
  if (target <= extent.min) return module.build(span, variant, 0, geo);
  let lo = 0;
  let hi = 1;
  for (let i = 0; i < FIT_STEPS; i++) {
    const mid = (lo + hi) / 2;
    if (measure(module.build(span, variant, mid, geo), geo.w(span)) <= target) lo = mid;
    else hi = mid;
  }
  return module.build(span, variant, lo, geo);
}

function stackCombos(stack: Stack, geo: Geometry): Combo[] {
  const sep = STACK_SEP * (stack.mods.length - 1);
  let combos: Combo[] = [{ min: sep, max: sep, cost: 0, choice: [] }];
  for (const placed of stack.mods) {
    const options = placed.variants(stack.w, geo).map((variant) => ({ variant, extent: extentOf(placed, stack.w, variant, geo) }));
    const next: Combo[] = [];
    for (const combo of combos)
      for (const option of options)
        next.push({ min: combo.min + option.extent.min, max: combo.max + option.extent.max, cost: combo.cost + option.variant.cost, choice: [...combo.choice, option] });
    next.sort((a, b) => a.cost - b.cost);
    combos = next.slice(0, STACK_CHOICES);
  }
  return combos;
}

const holeCost = (h: number) => h * HOLE_COST + Math.max(0, h - HOLE_TOLERANCE) ** 2 * DEEP_HOLE_COST;

function rowCost(picks: Combo[], stacks: Stack[]): { cost: number; H: number } {
  const H = Math.max(...picks.map((pick) => pick.min));
  let cost = 0;
  picks.forEach((pick, i) => {
    const stack = stacks[i]!;
    cost += pick.cost;
    if (pick.max < H) cost += holeCost(H - pick.max) * stack.w;
    const between = H - pick.max - STACK_EXTRA * (stack.mods.length - 1);
    if (stack.mods.length > 1 && between > 0) cost += holeCost(between) * stack.w;
    else cost += (pick.max - H) * stack.w * SHRINK_COST;
  });
  return { cost, H };
}

function evalRow(stacks: Stack[], geo: Geometry): Row {
  const lists = stacks.map((stack) => stackCombos(stack, geo));
  const total = lists.reduce((n, list) => n * list.length, 1);
  const choices = total > COMBO_LIMIT ? lists.map((list) => list.slice(0, CROWDED_CHOICES)) : lists;
  let best = { cost: Infinity, H: 0, picks: [] as Combo[] };
  const walk = (i: number, picks: Combo[]) => {
    if (i === choices.length) {
      const scored = rowCost(picks, stacks);
      if (scored.cost < best.cost) best = { ...scored, picks: [...picks] };
      return;
    }
    for (const combo of choices[i]!) {
      picks.push(combo);
      walk(i + 1, picks);
      picks.pop();
    }
  };
  walk(0, []);
  let spanCost = 0;
  for (const stack of stacks)
    for (const placed of stack.mods) if (placed.module.preferred !== null) spanCost += Math.abs(stack.w - placed.module.preferred) * SPAN_COST * placed.module.weight;
  return { kind: "grid", stacks, H: best.H, picks: best.picks, cost: best.cost + spanCost + ROW_COST };
}

function partitions(n: number, parts: number): number[][] {
  if (parts === 1) return [[n]];
  const out: number[][] = [];
  for (let first = 1; first <= n - parts + 1; first++) for (const rest of partitions(n - first, parts - 1)) out.push([first, ...rest]);
  return out;
}

function packFree(placed: Placed[], geo: Geometry): Plan {
  const n = placed.length;
  const best: Plan[] = new Array(n + 1);
  best[n] = { cost: 0, rows: [] };
  for (let i = n - 1; i >= 0; i--) {
    let choice: Plan | null = null;
    const consider = (row: Row, used: number) => {
      const rest = best[i + used]!;
      const total = row.cost + rest.cost;
      if (!choice || total < choice.cost) choice = { cost: total, rows: [row, ...rest.rows] };
    };
    if (placed[i]!.module.flowParts) {
      let j = i;
      while (j < n && placed[j]!.module.flowParts) j++;
      consider({ kind: "flow", mods: placed.slice(i, j), cost: ROW_COST }, j - i);
    }
    for (const composition of COMPOSITIONS) {
      for (let j = composition.length; j <= Math.min(n - i, MAX_ROW_MODULES); j++) {
        for (const sizes of partitions(j, composition.length)) {
          let k = i;
          const stacks = composition.map((w, s) => {
            const mods = placed.slice(k, k + sizes[s]!);
            k += sizes[s]!;
            return { w, mods };
          });
          if (stacks.some((stack) => stack.mods.some((m) => !m.module.spans.includes(stack.w)))) continue;
          if (stacks.some((stack) => stack.mods.length > 1 && stack.mods.some((m) => m.module.alone))) continue;
          consider(evalRow(stacks, geo), j);
        }
      }
    }
    best[i] = choice ?? { cost: Infinity, rows: [] };
  }
  return best[0]!;
}

function pack(placed: Placed[], geo: Geometry): Row[] {
  const rail = placed.filter((p) => p.module.rail);
  if (!rail.length || !placed[0]!.module.lock) return packFree(placed, geo).rows;
  const rest = placed.filter((p) => !rail.includes(p));
  const railSpan = rail[0]!.module.spans[0]!;
  const width = COLUMNS - railSpan;
  let best: Plan | null = null;
  for (let k = 1; k <= Math.min(MAX_ROW_MODULES, rest.length); k++) {
    const column = rest.slice(0, k);
    if (column.some((p) => !p.module.spans.includes(width))) break;
    const row = evalRow([{ w: railSpan, mods: rail }, { w: width, mods: column }], geo);
    const after = packFree(rest.slice(k), geo);
    if (!best || row.cost + after.cost < best.cost) best = { cost: row.cost + after.cost, rows: [row, ...after.rows] };
  }
  return best ? best.rows : packFree(placed, geo).rows;
}

function wrap(el: HTMLElement, placed: Placed): HTMLElement {
  const mod = document.createElement("div");
  mod.className = `mod mod-${placed.module.kind}`;
  mod.append(el);
  return mod;
}

function realize(rows: Row[], geo: Geometry): HTMLElement[] {
  return rows.map((row) => {
    const rowEl = document.createElement("div");
    rowEl.style.columnGap = `${geo.gap}px`;
    if (row.kind === "flow") {
      rowEl.className = "row row-flow";
      for (const placed of row.mods) rowEl.append(...placed.module.flowParts!(geo));
      return rowEl;
    }
    rowEl.className = "row row-grid";
    row.stacks.forEach((stack, s) => {
      const pick = row.picks[s]!;
      const stackEl = document.createElement("div");
      stackEl.className = "stack";
      stackEl.style.gridColumn = `span ${stack.w}`;
      stackEl.style.setProperty("--gap", `${geo.gap}px`);
      const slack = Math.max(0, row.H - pick.min);
      const capacity = pick.choice.reduce((n, option) => n + (option.extent.max - option.extent.min), 0) || 1;
      stack.mods.forEach((placed, m) => {
        const option = pick.choice[m]!;
        const share = Math.min(option.extent.max, option.extent.min + (slack * (option.extent.max - option.extent.min)) / capacity);
        stackEl.append(wrap(fit(placed, stack.w, option.variant, share, geo), placed));
      });
      rowEl.append(stackEl);
    });
    return rowEl;
  });
}

function settle(scope: HTMLElement): void {
  for (const stack of scope.querySelectorAll<HTMLElement>(".row-grid > .stack")) {
    const mods = [...stack.children] as HTMLElement[];
    if (mods.length < 2) continue;
    const last = mods.at(-1)!;
    const used = last.offsetTop + last.offsetHeight - mods[0]!.offsetTop;
    const free = stack.clientHeight - used;
    if (free <= 0) continue;
    const each = Math.min(free / (mods.length - 1), STACK_EXTRA);
    for (const mod of mods.slice(1)) mod.style.marginTop = `${parseFloat(getComputedStyle(mod).marginTop) + each}px`;
  }
}

export function lay(host: HTMLElement, modules: readonly Module<Variant>[]): void {
  const geo = geometry(host.clientWidth);
  const rows = realize(pack(modules.map((module) => new Placed(module)), geo), geo);
  host.append(...rows);
  settle(host);
}

function loadedFaces(): Set<FontFace> {
  return new Set([...document.fonts].filter((face) => face.status === "loaded"));
}

async function settleFonts(html: readonly string[]): Promise<void> {
  const sample = document.createElement("div");
  sample.className = "measure";
  sample.innerHTML = html.join("");
  document.body.append(sample);
  for (;;) {
    sample.getBoundingClientRect();
    await document.fonts.ready;
    if ([...document.fonts].every((face) => face.status !== "loading")) break;
  }
  sample.remove();
}

export interface Job<I, O> {
  texts(input: I): readonly string[];
  run(input: I): O;
}

export const ENTRY = "__press";
const RUNS = 3;

export function serve<I, O>(job: Job<I, O>): void {
  Object.assign(globalThis, {
    [ENTRY]: async (input: I): Promise<O> => {
      await settleFonts(job.texts(input));
      const late: string[] = [];
      for (let run = 0; run < RUNS; run++) {
        const before = loadedFaces();
        const out = job.run(input);
        await document.fonts.ready;
        const added = [...loadedFaces()].filter((face) => !before.has(face));
        if (!added.length) return out;
        late.push(...added.map((face) => `${face.family} ${face.style} ${face.unicodeRange.slice(0, 40)}`));
      }
      throw new Error(`排版 ${RUNS} 次后仍有字体在排版过程中才加载，量出的高度不可信：${late.join("；")}`);
    },
  });
}
