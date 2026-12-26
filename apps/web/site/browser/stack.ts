import { bite, EDGE, EDGE_BLUR, EDGE_STEPS, GUTTER } from "./edge.ts";

const TONES = ["#e3dccf", "#dad2c3", "#dfd8c9", "#d5ccbc", "#dbd2c2", "#d2c8b7"];
const SHEETS = TONES.length;
export const SPREAD_PX = 14.5;
const SPINE = 20;
const TUCK = 1;
const USUAL_SHRINK = 0.81;
const FOOT_WANDER = 0.3;
const EDGE_X = 748;
const TOP = 20;
const BOTTOM = 940;
const CORNER = 9;
const BACKING = { x: 748.6, top: 19.4, bottom: 940.6, corner: 9.6, fill: "#e9e3d6" };

function random(seed: number): () => number {
  let a = seed;
  return () => {
    a |= 0;
    a = (a + 0x6d2b79f5) | 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

export function stackSVG(seed: number): string {
  const rnd = random(seed);
  const jitter = (m: number) => (rnd() * 2 - 1) * m;
  const steps = Array.from({ length: SHEETS }, () => 1.3 + rnd() * rnd() * 4.2);
  const total = steps.reduce((x, y) => x + y, 0);
  const offsets: number[] = [];
  let acc = 0;
  for (const step of steps) {
    acc += (step * SPREAD_PX) / total;
    offsets.push(acc);
  }
  const rough = () => `blur(${(EDGE_BLUR * (0.8 + rnd() * 0.5)).toFixed(2)}px)`;
  const shade = (width: number) =>
    width
      ? `drop-shadow(${Math.min(1, Math.max(0.3, 0.3 * width)).toFixed(2)}px ${(0.15 + rnd() * 0.25).toFixed(2)}px ${Math.min(1.5, Math.max(0.45, 0.4 * width)).toFixed(2)}px rgb(52 40 22 / ${(0.14 + rnd() * 0.2).toFixed(2)}))`
      : `drop-shadow(${(0.5 + rnd() * 0.6).toFixed(2)}px ${(0.2 + rnd() * 0.3).toFixed(2)}px 1.6px rgb(52 40 22 / .55))`;
  const outline = (right: number, top: number, bottom: number, r: number, wander: number, left: number, shift: number) => {
    const strip = EDGE[Math.floor(rnd() * EDGE.length)]!;
    const n = strip.length;
    const start = Math.floor(rnd() * n);
    const mirrored = rnd() < 0.5;
    const ds = 1 / EDGE_STEPS;
    const amplitude = wander * (0.5 + rnd() * 0.6);
    const wavelength = 110 + rnd() * 160;
    const phase = rnd() * 6.28;
    let s = 0;
    let raw = 0;
    let last: number | null = null;
    let held: string | null = null;
    const turn = (x: number) => {
      const q = 1 - Math.min(1, Math.max(0, (x + shift * USUAL_SHRINK - SPINE) / GUTTER.x));
      return { join: 1 - q * q, dip: 1 - Math.sqrt(1 - q * q) };
    };
    const topAt = (x: number, v: number) => {
      const { join, dip } = turn(x);
      return TOP + (top - TOP - v) * join + GUTTER.top * dip;
    };
    const footAt = (x: number, v: number) => {
      const { join, dip } = turn(x);
      return BOTTOM + (bottom - BOTTOM + v) * (FOOT_WANDER + (1 - FOOT_WANDER) * join) - GUTTER.foot * dip;
    };
    const curved = (x: number) => x < SPINE + GUTTER.x;
    let d = `M${left} ${topAt(left, 0).toFixed(2)}`;
    const offset = () => {
      let q = (start + Math.round(s * EDGE_STEPS)) % (2 * n);
      if (q >= n) q = 2 * n - 1 - q;
      if (mirrored) q = n - 1 - q;
      raw = strip[q]!;
      return bite(raw) + amplitude * Math.sin(s / wavelength + phase);
    };
    const put = (x: number, y: number, run: number) => {
      const point = `L${x.toFixed(2)} ${y.toFixed(2)}`;
      if (run === last) {
        held = point;
        return;
      }
      if (held) d += held;
      held = null;
      d += point;
      last = run;
    };
    const end = () => {
      if (held) d += held;
      held = null;
      last = null;
    };
    const arc = r * (Math.PI / 2);
    for (let x = left; x < right - r; x += ds, s += ds) {
      const y = topAt(x, offset());
      put(x, y, curved(x) ? NaN : raw);
    }
    end();
    for (let t = 0; t < arc; t += ds, s += ds) {
      const v = offset();
      const th = -Math.PI / 2 + t / r;
      put(right - r + (r + v) * Math.cos(th), top + r + (r + v) * Math.sin(th), NaN);
    }
    end();
    for (let y = top + r; y < bottom - r; y += ds, s += ds) {
      const v = offset();
      put(right + v, y, raw);
    }
    end();
    for (let t = 0; t < arc; t += ds, s += ds) {
      const v = offset();
      const th = t / r;
      put(right - r + (r + v) * Math.cos(th), bottom - r + (r + v) * Math.sin(th), NaN);
    }
    end();
    for (let x = right - r; x > left; x -= ds, s += ds) {
      const y = footAt(x, offset());
      put(x, y, curved(x) ? NaN : raw);
    }
    end();
    return `${d}L${left} ${footAt(left, 0).toFixed(2)}Z`;
  };
  const paths: string[] = [];
  for (let k = SHEETS; k >= 1; k--) {
    const r = CORNER - 1 + 0.8 * k + jitter(1.6);
    const top = TOP + 1.15 * k + jitter(0.5);
    const bottom = BOTTOM + 1.05 * k + jitter(0.5);
    const d = outline(EDGE_X, top, bottom, r, 1, SPINE - TUCK - offsets[k - 1]!, offsets[k - 1]!);
    paths.push(`<path d="${d}" fill="${TONES[k - 1]}" style="--dx:${offsets[k - 1]!.toFixed(2)}px;filter:${rough()} ${shade(k === SHEETS ? 0 : offsets[k]! - offsets[k - 1]!)}"/>`);
  }
  const backing = outline(BACKING.x, BACKING.top, BACKING.bottom, BACKING.corner, 0, SPINE, 0);
  paths.push(`<path d="${backing}" fill="${BACKING.fill}" style="--dx:0px;filter:blur(${(EDGE_BLUR * 0.7).toFixed(2)}px) ${shade(offsets[0]!)}"/>`);
  return `<svg viewBox="0 0 768 960">${paths.join("")}</svg>`;
}

const SHEET_INSET = 3;

export function sheetOutline(width: number, height: number): string {
  const right = width - SHEET_INSET;
  const bottom = height - SHEET_INSET;
  const across = right - SHEET_INSET;
  const down = bottom - SHEET_INSET;
  const sides: [number, (at: number, v: number) => [number, number]][] = [
    [across, (x, v) => [SHEET_INSET + x, SHEET_INSET - v]],
    [down, (y, v) => [right + v, SHEET_INSET + y]],
    [across, (x, v) => [right - x, bottom + v]],
    [down, (y, v) => [SHEET_INSET - v, bottom - y]],
  ];
  const points = sides.flatMap(([length, place], side) => {
    const strip = EDGE[side % EDGE.length]!;
    const n = strip.length;
    return Array.from({ length }, (_, at) => {
      const q = (at * EDGE_STEPS + side * 997) % (2 * n);
      return place(at, bite(strip[q < n ? q : 2 * n - 1 - q]!));
    });
  });
  return `path("M${points.map(([x, y]) => `${x.toFixed(1)} ${y.toFixed(1)}`).join("L")}Z")`;
}
