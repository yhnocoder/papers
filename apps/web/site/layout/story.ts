import { COLUMNS, element, probe, type Geometry, type Module } from "@papers/press/engine";
import { linesOf, split, type Line } from "@papers/press/galley";
import { esc } from "@papers/press/html";
import { atomsHTML, blockStarts, continued, FIG_FILL, figureCap, figureMarkup, headMarkup, naturalWidth } from "./parts.ts";
import type { FigureSpec, StorySpec } from "./spec.ts";

const NARROWER = [0, 1, COLUMNS];
const TALL = 1350;
const TALL_COST = 6;
const MIN_LINES = 6;
const SLOT_COST = 30;
const FULL_WIDTH_COST = 3000;
const LOOSE_COST = 2000;
const MOVE_COST = 40;
const MAX_MOVE = 3;
const IMBALANCE_COST = 15;
const UNEVEN_COST = 20000;
const LAST_FILL = 0.8;
const LAST_FILL_COST = 3;
const FULL_SHARE = 0.85;
const LAST_SHARE = 0.5;
const LAST_SHARE_TARGET = 0.75;
const STRETCH = 1.35;
const STRETCH_STEPS = 10;
const COLUMN_STEP = 3;
const COLUMN_SLACK = 60;
const MIN_COLUMN = 60;
const FOOT_GAP = 6;
const FALLBACK_LINE = 27;
const FEATURED_WEIGHT = 1.6;

type Slot = "auto" | "top" | "bottom";

interface Fig {
  f: FigureSpec & { aspect: number };
  at: number;
}

interface Sized extends Fig {
  natural: number;
  k: number;
  w: number;
  h: number;
}

interface Wide extends Sized {
  s0: number;
  pos: "top" | "bottom";
  html: string;
  blockH: number;
}

interface Galley {
  html: string;
  lines: Line[];
  lineH: number;
  height: number;
  wide: Wide[];
}

interface Cols {
  kind: "cols";
  from: number;
  to: number;
  last: boolean;
  g: Galley;
}

type Part = Cols | { kind: "band"; html: string; height: number };

interface Body {
  parts: Part[];
}

interface Cut {
  from: number;
  to: number;
  room: number;
}

interface StoryVariant {
  id: string;
  cost: number;
  elastic: boolean;
  slot: Slot;
  strict: boolean;
  figs: Sized[];
  heights: number[];
  slack: number;
  sizes: string;
}

export function storyModule(spec: StorySpec): Module<StoryVariant> {
  const { tier, role } = spec;
  const featuredLike = tier === "featured" || role === "lead";
  const spans = spec.lock ? [spec.span] : featuredLike || spec.besideRail ? [2, 3, 4] : [2, 4];
  const figs: Fig[] = spec.figures.map((f) => ({ f: { ...f, aspect: f.width / f.height }, at: f.at }));
  const atoms = spec.atoms;
  const shell = (inner: string) => element(`<div class="story tier-${tier}">${inner}</div>`);

  const figureHTML = (f: FigureSpec, w: number) => figureMarkup(spec.id, f, w);
  const head = (span: number) => headMarkup(spec, span);

  const atomLength = atoms.map((atom) => atom.length);
  const textBefore = (i: number) => atomLength.slice(0, i).reduce((n, x) => n + x, 0);

  const capOf = (rank: number) => figureCap(spec, rank);

  const starts = blockStarts(atoms);
  const nearestStart = (at: number) => starts.reduce((best, v, i) => (Math.abs(v - at) < Math.abs(starts[best]! - at) ? i : best), 0);
  const bandStarts = starts.filter((v) => v < atoms.length);
  const bandAt = (at: number) => bandStarts.reduce((best, v) => (Math.abs(v - at) < Math.abs(best - at) ? v : best), 0);

  function sized(x: Fig, rank: number, span: number, geo: Geometry, narrower: number): Sized {
    const natural = naturalWidth(x.f, capOf(rank));
    let k = 1;
    while (k < span && geo.w(k) < natural * FIG_FILL) k++;
    k = Math.max(1, k - narrower);
    const w = Math.min(geo.w(k), natural);
    return { ...x, natural, k, w, h: w / x.f.aspect, at: k === span ? bandAt(x.at) : x.at };
  }

  const plan = (span: number, geo: Geometry, narrower: number) => figs.map((x, rank) => sized(x, rank, span, geo, narrower));

  function slotFigures(list: readonly Sized[], span: number, slot: Slot, from: number, to: number, last: boolean): { placed: Omit<Wide, "html" | "blockH">[]; left: Sized[] } {
    const taken = new Set<string>();
    const placed: Omit<Wide, "html" | "blockH">[] = [];
    const left: Sized[] = [];
    const share = Math.max(1, textBefore(to) - textBefore(from));
    for (const x of list.toSorted((a, b) => a.at - b.at)) {
      const f = ((textBefore(x.at) - textBefore(from)) / share) * span;
      const col = Math.min(Math.floor(f), span - 1);
      const prefer = slot !== "auto" ? slot : f - col < 0.5 || x.at === from ? "top" : "bottom";
      const clamp = (s0: number) => Math.max(0, Math.min(s0, span - x.k));
      const candidates = [clamp(col), clamp(col - x.k + 1)];
      for (let s0 = 0; s0 <= span - x.k; s0++) candidates.push(s0);
      const cells = (s0: number) => Array.from({ length: x.k }, (_, i) => s0 + i);
      let done: { s0: number; pos: "top" | "bottom" } | null = null;
      for (const pos of [prefer, prefer === "top" ? "bottom" : "top"] as const) {
        done = candidates.map((s0) => ({ s0, pos })).find(({ s0 }) => !(pos === "bottom" && last && s0 + x.k === span) && cells(s0).every((c) => !taken.has(`${pos}${c}`))) ?? null;
        if (done) break;
      }
      if (!done) {
        left.push(x);
        continue;
      }
      for (const c of cells(done.s0)) taken.add(`${done.pos}${c}`);
      placed.push({ ...x, ...done });
    }
    return { placed, left };
  }

  const bodies = new Map<string, Body>();
  function bodyOf(variant: Pick<StoryVariant, "id" | "slot" | "figs">, span: number, geo: Geometry): Body {
    const key = `${span}|${variant.id}|${variant.slot}|${geo.col}`;
    const known = bodies.get(key);
    if (known) return known;
    const promoted = new Set<string>();
    let parts: Part[] = [];
    for (;;) {
      const bands = variant.figs.flatMap((x) => (x.k === span ? [x] : promoted.has(x.f.file) ? [{ ...x, at: bandAt(x.at), w: Math.min(geo.w(span), x.natural) }] : []));
      const before = promoted.size;
      parts = [];
      const bounds = [...new Set([0, ...bands.map((x) => x.at), atoms.length])].sort((a, b) => a - b);
      for (let i = 0; i + 1 < bounds.length; i++) {
        const from = bounds[i]!;
        const to = bounds[i + 1]!;
        const last = i + 2 === bounds.length;
        const inside = (x: Sized) => x.at >= from && (x.at < to || (last && x.at === to));
        const slotted = variant.figs.filter((x) => x.k > 1 && x.k < span && !promoted.has(x.f.file) && inside(x));
        const { placed, left } = slotFigures(slotted, span, variant.slot, from, to, last);
        for (const x of left) promoted.add(x.f.file);
        const banded = bands.filter((x) => x.at === from);
        if (banded.length) {
          const html = `<div class="wfig band">${banded.map((x) => figureHTML(x.f, x.w)).join("")}</div>`;
          parts.push({ kind: "band", html, height: probe(shell(`<div class="st-body">${html}</div>`), geo.w(span), (el) => el.querySelector(".wfig")!.getBoundingClientRect().height) });
        }
        if (from === to && !last) continue;
        const inserts = new Map<number, string>();
        for (const x of variant.figs.filter((y) => y.k === 1 && inside(y))) inserts.set(x.at - from, (inserts.get(x.at - from) ?? "") + figureHTML(x.f, x.w));
        const html = `<div class="galley">${atomsHTML(atoms.slice(from, to), inserts)}</div>`;
        const info = probe(shell(`<div class="st-text">${html}</div>`), geo.col, (wrap) => {
          const g = wrap.querySelector<HTMLElement>(".galley")!;
          const lines = linesOf(g);
          const text = lines
            .filter((line) => !line.fig)
            .map((line) => line.bottom - line.top)
            .sort((a, b) => a - b);
          return { lines, lineH: text[text.length >> 1] ?? FALLBACK_LINE, height: g.getBoundingClientRect().height };
        });
        const wide = placed.map((x) => {
          const html = `<div class="wfig ${x.pos}">${figureHTML(x.f, x.w)}</div>`;
          const blockH = probe(shell(`<div class="st-cols">${html}</div>`), geo.w(x.k), (el) => el.querySelector(".wfig")!.getBoundingClientRect().height);
          return { ...x, html, blockH };
        });
        parts.push({ kind: "cols", from, to, last, g: { html, ...info, wide } });
      }
      if (promoted.size === before) break;
    }
    const value = { parts };
    bodies.set(key, value);
    return value;
  }

  function runsOk(lines: readonly Line[], a: number, b: number, framed: boolean, strict: boolean): boolean {
    if (!strict) return true;
    let run = 0;
    let figured = framed;
    const runs: number[] = [];
    for (let i = a; i <= b; i++) {
      if (lines[i]!.fig) {
        figured = true;
        runs.push(run);
        run = 0;
      } else run++;
    }
    runs.push(run);
    return !figured || runs.every((n) => n === 0 || n >= MIN_LINES);
  }

  const wideIn = (g: Galley, c: number) => g.wide.filter((x) => c >= x.s0 && c < x.s0 + x.k);

  function fill(g: Galley, span: number, H: number, footH: number, strict: boolean): Cut[] | null {
    const cuts: Cut[] = [];
    let from = 0;
    let li = 0;
    for (let c = 0; c < span; c++) {
      const wide = wideIn(g, c);
      const reserved = wide.reduce((n, x) => n + x.blockH, 0);
      const room = H - reserved - (c === span - 1 ? footH : 0);
      const framed = wide.length > 0;
      if (c === span - 1) {
        const need = g.height - from;
        cuts.push({ from, to: g.height, room });
        if (li >= g.lines.length) return need <= room + 1 ? cuts : null;
        return need <= room + 1 && runsOk(g.lines, li, g.lines.length - 1, framed, strict) ? cuts : null;
      }
      let best: number | null = null;
      for (let i = li; i < g.lines.length; i++) {
        const line = g.lines[i]!;
        if (line.bottom - from > room) break;
        if (line.ok && i + 1 < g.lines.length && runsOk(g.lines, li, i, framed, strict)) best = i;
      }
      if (best === null) {
        if (strict && framed && room > 1.5 * g.lineH) return null;
        cuts.push({ from, to: from, room });
        continue;
      }
      cuts.push({ from, to: g.lines[best]!.bottom, room });
      from = g.lines[best + 1]!.top;
      li = best + 1;
    }
    return cuts;
  }

  function columnsFor(g: Galley, span: number, footH: number, strict: boolean): number | null {
    const lo = Math.max(MIN_COLUMN, g.height / span - 40);
    const hi = g.height + g.wide.reduce((n, x) => n + x.blockH, 0) + footH + COLUMN_SLACK;
    for (let H = lo; H <= hi; H += COLUMN_STEP) if (fill(g, span, H, footH, strict)) return H;
    return null;
  }

  const footHeights = new Map<number, number>();
  const footH = (geo: Geometry) => {
    let h = footHeights.get(geo.col);
    if (h === undefined) {
      h = probe(shell(spec.footMax), geo.col, (el) => el.querySelector(".st-foot")!.getBoundingClientRect().height) + FOOT_GAP;
      footHeights.set(geo.col, h);
    }
    return h;
  };
  const tailOf = (part: Cols, geo: Geometry) => (part.last ? footH(geo) : 0);

  function imbalance(g: Galley, span: number, cuts: Cut[] | null): { short: number; slack: number } {
    if (!cuts || span < 2) return { short: 0, slack: 0 };
    const heights = cuts.map((cut, c) => cut.to - cut.from + wideIn(g, c).reduce((n, x) => n + x.blockH, 0));
    const top = Math.max(...heights);
    return {
      short: heights.reduce((n, h, c) => n + Math.max(0, (c === span - 1 ? LAST_SHARE : FULL_SHARE) * top - h), 0),
      slack: Math.max(0, LAST_FILL * top - heights[span - 1]!),
    };
  }

  function variants(span: number, geo: Geometry): StoryVariant[] {
    const out: StoryVariant[] = [];
    const seen = new Set<string>();
    const extra = tier === "interested" && span === 4 ? FULL_WIDTH_COST : 0;
    const add = (id: string, list: Sized[], cost: number, strict: boolean) => {
      for (const slot of list.some((x) => x.k > 1 && x.k < span) ? (["auto", "top", "bottom"] as const) : (["auto"] as const)) {
        const variant: StoryVariant = {
          id,
          slot,
          strict,
          figs: list,
          cost: cost + extra + (slot === "auto" ? 0 : SLOT_COST) + (strict ? 0 : LOOSE_COST),
          elastic: true,
          heights: [],
          slack: 0,
          sizes: "",
        };
        const body = bodyOf(variant, span, geo);
        const layout = body.parts.map((part) => (part.kind === "band" ? "band" : `${part.from}-${part.to}:${part.g.wide.map((x) => `${x.pos}${x.s0}`).join(",")}`)).join("/");
        const sig = `${strict}#${list.map((x) => `${x.f.file}:${x.k}:${Math.round(x.w)}:${x.at}`).join("|")}#${layout}`;
        if (seen.has(sig)) continue;
        seen.add(sig);
        let total = 0;
        let short = 0;
        let slack = 0;
        const heights: number[] = [];
        for (const part of body.parts) {
          if (part.kind === "band") {
            total += part.height;
            continue;
          }
          const H = columnsFor(part.g, span, tailOf(part, geo), strict);
          if (H == null || (strict && !part.last && part.g.lines.length && H < MIN_LINES * part.g.lineH)) {
            heights.length = 0;
            break;
          }
          heights.push(H);
          total += H;
          const balance = imbalance(part.g, span, fill(part.g, span, H, tailOf(part, geo), strict));
          short += balance.short;
          if (part.last) slack = balance.slack;
        }
        if (heights.length !== body.parts.filter((part) => part.kind === "cols").length) continue;
        variant.heights = heights;
        if (total > TALL) variant.cost += (total - TALL) * TALL_COST;
        variant.cost += short * IMBALANCE_COST + (short > 1 ? UNEVEN_COST : 0);
        variant.slack = slack;
        variant.sizes = `${strict}#${list.map((x) => `${x.f.file}:${x.k}:${Math.round(x.w)}`).join("|")}`;
        out.push(variant);
      }
    };
    for (const narrower of NARROWER) {
      const list = plan(span, geo, narrower);
      for (const strict of [true, false]) {
        add(`n${narrower}`, list, 0, strict);
        for (const [j, x] of list.entries()) {
          if (x.k !== 1 && x.k !== span) continue;
          const home = nearestStart(x.at);
          for (let d = -MAX_MOVE; d <= MAX_MOVE; d++) {
            const at = starts[home + d];
            if (!d || at === undefined || (x.k === span && at === atoms.length)) continue;
            add(
              `n${narrower}@${j}:${at}`,
              list.map((y, i) => (i === j ? { ...y, at } : y)),
              Math.abs(d) * MOVE_COST,
              strict,
            );
          }
        }
      }
      if (out.length) break;
    }
    const leastSlack = new Map<string, number>();
    for (const v of out) leastSlack.set(v.sizes, Math.min(leastSlack.get(v.sizes) ?? Infinity, v.slack));
    for (const v of out) v.cost += (v.slack - leastSlack.get(v.sizes)!) * LAST_FILL_COST;
    return out;
  }

  function splitGalley(g: Galley, cuts: Cut[], geo: Geometry): string[] {
    return probe(shell(`<div class="st-text">${g.html}</div>`), geo.col, (wrap) =>
      split(
        wrap.querySelector<HTMLElement>(".galley")!,
        cuts.slice(1).map((cut) => (cut.to > cut.from && cut.from < g.height ? cut.from : null)),
        continued,
      ),
    );
  }

  function columns(part: Cols, span: number, Hmin: number, strict: boolean, t: number, geo: Geometry): string {
    const { g } = part;
    const tail = tailOf(part, geo);
    let H = Hmin;
    if (t > 0 && part.last) {
      let lo = Hmin;
      let hi = Hmin * STRETCH;
      const lastShare = (h: number) => {
        const cuts = fill(g, span, h, tail, strict);
        return cuts ? (cuts[span - 1]!.to - cuts[span - 1]!.from) / Math.max(1, cuts[span - 1]!.room) : 0;
      };
      for (let i = 0; i < STRETCH_STEPS && span > 1; i++) {
        const mid = (lo + hi) / 2;
        if (lastShare(mid) >= LAST_SHARE_TARGET) lo = mid;
        else hi = mid;
      }
      H = Hmin + t * (lo - Hmin);
    }
    const cuts = fill(g, span, H, tail, strict) ?? fill(g, span, Hmin, tail, strict)!;
    const pieces = splitGalley(g, cuts, geo);
    const cells = cuts.map((_cut, c) => {
      const covers = (pos: Wide["pos"]) => g.wide.some((x) => x.pos === pos && c >= x.s0 && c < x.s0 + x.k);
      const foot = part.last && c === span - 1 ? spec.foot : "";
      return `<div class="col${c ? " ruled" : ""}" style="grid-column:${c + 1};grid-row:${covers("top") ? 2 : 1} / ${covers("bottom") ? 3 : 4}"><div class="galley">${pieces[c]}</div>${foot}</div>`;
    });
    for (const x of g.wide) cells.push(x.html.replace('">', `" style="grid-column:${x.s0 + 1} / span ${x.k};grid-row:${x.pos === "top" ? 1 : 3}">`));
    return `<div class="st-cols st-text" style="grid-template-columns:repeat(${span},${geo.col}px);column-gap:${geo.gap}px;--rule-gap:${geo.gap}px;grid-template-rows:auto minmax(0,1fr) auto;min-height:${Math.ceil(H)}px">${cells.join("")}</div>`;
  }

  function build(span: number, variant: StoryVariant, t: number, geo: Geometry): HTMLElement {
    const body = bodyOf(variant, span, geo);
    let j = 0;
    const html = body.parts.map((part) => (part.kind === "band" ? part.html : columns(part, span, variant.heights[j++]!, variant.strict, t, geo))).join("");
    return element(`<article class="story tier-${tier} span-${span}" id="p-${esc(spec.id)}" data-paper="${esc(spec.id)}">${head(span)}<div class="st-body">${html}</div></article>`);
  }

  return { kind: "story", spans, preferred: spec.span, weight: tier === "featured" ? FEATURED_WEIGHT : 1, lock: spec.lock, variants, build };
}
