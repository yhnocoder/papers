import { bite, EDGE, EDGE_BLUR, EDGE_STEPS } from "./edge.ts";

const TONES = ["#e3dccf", "#dad2c3", "#dfd8c9", "#d5ccbc", "#dbd2c2", "#d2c8b7"];
const SHEETS = TONES.length;
export const SPREAD_PX = 14.5;
const SPINE = 24;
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
  const outline = (right: number, top: number, bottom: number, r: number, wander: number) => {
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
    let d = `M${SPINE} ${top.toFixed(2)}`;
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
    for (let x = SPINE; x < right - r; x += ds, s += ds) put(x, top - offset(), raw);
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
    for (let x = right - r; x > SPINE; x -= ds, s += ds) put(x, bottom + offset(), raw);
    end();
    return `${d}L${SPINE} ${bottom.toFixed(2)}Z`;
  };
  const paths: string[] = [];
  for (let k = SHEETS; k >= 1; k--) {
    const r = CORNER - 1 + 0.8 * k + jitter(1.6);
    const top = TOP + 1.15 * k + jitter(0.5);
    const bottom = BOTTOM + 1.05 * k + jitter(0.5);
    const d = outline(EDGE_X, top, bottom, r, 1);
    paths.push(`<path d="${d}" fill="${TONES[k - 1]}" style="--dx:${offsets[k - 1]!.toFixed(2)}px;filter:${rough()} ${shade(k === SHEETS ? 0 : offsets[k]! - offsets[k - 1]!)}"/>`);
  }
  const backing = outline(BACKING.x, BACKING.top, BACKING.bottom, BACKING.corner, 0);
  paths.push(`<path d="${backing}" fill="${BACKING.fill}" style="--dx:0px;filter:blur(${(EDGE_BLUR * 0.7).toFixed(2)}px) ${shade(offsets[0]!)}"/>`);
  return `<svg viewBox="0 0 768 960">${paths.join("")}</svg>`;
}
