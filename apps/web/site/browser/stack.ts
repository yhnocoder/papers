type Point = readonly [number, number];

const TONES = ["#e3dccf", "#dad2c3", "#dfd8c9", "#d5ccbc", "#dbd2c2", "#d2c8b7"];
const SHEETS = TONES.length;
const SPREAD_PX = 14.5;
const SPINE = 24;
const EDGE = 748;
const TOP = 20;
const BOTTOM = 940;
const CORNER = 9;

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

function smooth(points: readonly Point[]): string {
  let d = `M${points[0]!.join(",")}`;
  for (let q = 1; q < points.length - 1; q++) {
    const [x, y] = points[q]!;
    const [nx, ny] = points[q + 1]!;
    d += `Q${x},${y} ${(x + nx) / 2},${(y + ny) / 2}`;
  }
  return `${d}L${points.at(-1)!.join(",")}Z`;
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
  const rough = () => `blur(${(0.2 + rnd() * 0.18).toFixed(2)}px)`;
  const shade = (strong: boolean) => {
    const x = (0.4 + rnd() * 0.8).toFixed(2);
    const y = (0.3 + rnd() * 0.5).toFixed(2);
    const blur = (0.45 + rnd() * 0.6).toFixed(2);
    const alpha = (strong ? 0.85 : 0.4 + rnd() * 0.45).toFixed(2);
    return `drop-shadow(${x}px ${y}px ${blur}px rgb(52 40 22 / ${alpha}))`;
  };
  const paths: string[] = [];
  for (let k = SHEETS; k >= 1; k--) {
    const r = CORNER - 1 + 0.8 * k + jitter(1.6);
    const top = TOP + 1.15 * k + jitter(0.5);
    const bottom = BOTTOM + 1.05 * k + jitter(0.5);
    const amplitude = 0.5 + rnd() * 0.6;
    const wavelength = 110 + rnd() * 160;
    const phase = rnd() * 6.28;
    const wave = (v: number) => amplitude * Math.sin(v / wavelength + phase);
    const points: Point[] = [[SPINE, top]];
    for (let x = 60 + rnd() * 60; x < EDGE - r - 30; x += 12 + rnd() * 30) points.push([x, top + 0.6 * wave(x) + jitter(0.38)]);
    points.push([EDGE - r, top + jitter(0.25)], [EDGE - 0.12 * r + jitter(0.3), top + 0.12 * r], [EDGE + jitter(0.3), top + r]);
    for (let y = top + r + 50 + rnd() * 50; y < bottom - r - 40; y += 10 + rnd() * 30) points.push([EDGE + wave(y) + jitter(0.42), y]);
    points.push([EDGE + jitter(0.3), bottom - r], [EDGE - 0.12 * r, bottom - 0.12 * r + jitter(0.3)], [EDGE - r, bottom + jitter(0.25)]);
    for (let x = EDGE - r - 60 - rnd() * 60; x > 60; x -= 12 + rnd() * 30) points.push([x, bottom + 0.6 * wave(x) + jitter(0.4)]);
    points.push([SPINE, bottom]);
    paths.push(`<path d="${smooth(points)}" fill="${TONES[k - 1]}" style="--dx:${offsets[k - 1]!.toFixed(2)}px;filter:${rough()} ${shade(k === SHEETS)}"/>`);
  }
  const page = `M${SPINE} 19.3H739Q748.7 19.3 748.7 29V931Q748.7 940.7 739 940.7H${SPINE}Z`;
  paths.push(`<path d="${page}" fill="#e9e3d6" style="--dx:0px;filter:${rough()} ${shade(false)}"/>`);
  return `<svg viewBox="0 0 768 960">${paths.join("")}</svg>`;
}
