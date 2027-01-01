export const LEVEL = 0.117;
export const G = 9.80665;
export const DT = 1 / 180;
export const RADIUS = 0.0404;
const N = 25;
const CELL = (2 * RADIUS) / N;
const CENTER = (N - 1) / 2;
const DEPTH = RADIUS / 1.841;
const STEP = DT / 3;
const CAPILLARY = 0.048 / 1040;
const mask = new Uint8Array(N * N);
const cells: number[] = [];
const horizontal: number[] = [];
const vertical: number[] = [];

for (let i = 0; i < N * N; i++) {
  const x = ((i % N) - CENTER) * CELL,
    z = (Math.floor(i / N) - CENTER) * CELL;
  if (Math.hypot(x, z) > RADIUS || Math.hypot(x - 0.008, z) < 0.005) continue;
  cells.push(i);
  mask[i] = 1;
  if (i % N && mask[i - 1]) horizontal.push(i - 1);
  if (mask[i - N]) vertical.push(i - N);
}
const nearest = Array.from(mask, (active, i) => {
  if (active) return i;
  const d = (j: number) => ((j % N) - (i % N)) ** 2 + (Math.floor(j / N) - Math.floor(i / N)) ** 2;
  return cells.reduce((a, b) => (d(a) < d(b) ? a : b));
});
const clamp = (v: number, max: number) => Math.max(-max, Math.min(max, v));
function sample(field: Float64Array, x: number, z: number) {
  const a = CENTER + clamp(x / CELL, CENTER - 0.0001),
    b = CENTER + clamp(z / CELL, CENTER - 0.0001);
  const i = Math.floor(a) + Math.floor(b) * N;
  const u = a % 1,
    v = b % 1;
  return (field[nearest[i]] * (1 - u) + field[nearest[i + 1]] * u) * (1 - v) + (field[nearest[i + N]] * (1 - u) + field[nearest[i + N + 1]] * u) * v;
}

function cube(x: number, z: number, r: number) {
  return { x, z, r, y: LEVEL, vx: 0, vy: 0, vz: 0, tilt: 0, load: 0 };
}

type Drop = { x: number; y: number; z: number; vx: number; vy: number; vz: number; r: number; wall: boolean; top: number };
const SEGMENTS = 96;
function film(_: unknown, i: number) {
  const phi = (2 * Math.PI * i) / SEGMENTS;
  const thickness = 0.00018 + 0.00019 * (0.5 + 0.33 * Math.sin(phi * 9) + 0.17 * Math.sin(phi * 16 + 2)) ** 2;
  return { x: RADIUS * Math.cos(phi), z: RADIUS * Math.sin(phi), height: LEVEL, surface: LEVEL, thickness, speed: 0, delay: 0 };
}
const makeField = () => new Float64Array(N * N);
export class Liquid {
  private height = makeField();
  private pressure = makeField();
  private u = makeField();
  private v = makeField();
  private change = makeField();
  readonly film = Array.from({ length: SEGMENTS }, film);
  readonly drops: Drop[] = [];
  private loss = 0;
  private seed = 0;
  readonly ice = [cube(-0.023, -0.006, 0.01), cube(0.001, -0.02, 0.009), cube(0.022, 0.009, 0.009), cube(-0.007, 0.017, 0.01)];
  surface(x: number, z = 0) {
    return LEVEL - this.loss + sample(this.height, x, z);
  }
  velocity(x: number, z: number) {
    return sample(this.u, x - CELL / 2, z);
  }
  private flux(edges: number[], stride: number, flow: Float64Array, drive: number) {
    const { height, pressure, change } = this;
    for (const i of edges) {
      const j = i + stride;
      const depth = DEPTH + 0.25 * (height[i] + height[j]);
      const speed = flow[i] + STEP * (drive - (pressure[j] - pressure[i]) / CELL - (5 + Math.abs(flow[i]) * 13) * flow[i]);
      flow[i] = speed;
      const transfer = (STEP / CELL) * (speed * depth + 0.013 * (height[i] - height[j]));
      change[i] -= transfer;
      change[j] += transfer;
    }
  }
  private advance(drive: number, normal: number, slope: number) {
    const { height, pressure, change } = this;
    for (const i of cells) {
      const h = height[i];
      const laplace =
        (i % N && mask[i - 1] ? height[i - 1] - h : -CELL * slope) +
        ((i + 1) % N && mask[i + 1] ? height[i + 1] - h : CELL * slope) +
        (mask[i - N] ? height[i - N] - h : 0) +
        (mask[i + N] ? height[i + N] - h : 0);
      pressure[i] = normal * h - (CAPILLARY * laplace) / (CELL * CELL);
      change[i] = 0;
    }
    for (const piece of this.ice) {
      const x = CENTER + piece.x / CELL,
        z = CENTER + piece.z / CELL;
      for (let j = Math.max(0, Math.floor(z) - 3); j <= Math.min(N - 1, z + 3); j++) {
        for (let k = Math.max(0, Math.floor(x) - 3); k <= Math.min(N - 1, x + 3); k++) {
          const weight = Math.max(0, 1 - (((j - z) ** 2 + (k - x) ** 2) * CELL * CELL) / (piece.r * piece.r));
          pressure[j * N + k] += piece.load * weight;
        }
      }
    }
    this.flux(horizontal, 1, this.u, drive);
    this.flux(vertical, N, this.v, 0);
    let excess = 0;
    for (const i of cells) {
      const h = height[i] + change[i];
      height[i] = clamp(h, 0.021);
      excess += h - height[i];
    }
    if (excess) for (const i of cells) height[i] += excess / cells.length;
  }
  private float() {
    for (const piece of this.ice) {
      const { x, z, r } = piece;
      const left = this.surface(x - r, z),
        right = this.surface(x + r, z);
      const buoyancy = (left + right + this.surface(x, z - r) + this.surface(x, z + r)) * 0.25 - piece.y;
      piece.load = G * 0.48 * buoyancy;
      piece.vy += DT * ((G * buoyancy) / (r * 1.55) - 15 * piece.vy);
      piece.y += piece.vy * DT;
      piece.tilt += DT * 16 * (Math.atan2(right - left, 2 * r) - piece.tilt);
      piece.vx += DT * 11 * (this.velocity(x, z) - piece.vx);
      piece.vz += DT * 11 * (sample(this.v, x, z - CELL / 2) - piece.vz);
      piece.x += DT * piece.vx;
      piece.z += DT * piece.vz;
    }
    for (let pass = 0; pass < 4; pass++) {
      for (const [i, a] of this.ice.entries()) {
        for (let j = 0; j < i; j++) {
          const b = this.ice[j];
          const dx = a.x - b.x,
            dz = a.z - b.z,
            d = Math.hypot(dx, dz);
          if (d >= a.r + b.r) continue;
          const push = (a.r + b.r - d) / (2 * d);
          a.x += push * dx;
          a.z += push * dz;
          b.x -= push * dx;
          b.z -= push * dz;
        }
        const d = Math.hypot(a.x - 0.008, a.z);
        if (d < a.r + 0.006) {
          a.x = 0.008 + ((a.x - 0.008) * (a.r + 0.006)) / d;
          a.z *= (a.r + 0.006) / d;
        }
        const len = Math.hypot(a.x, a.z);
        if (len > RADIUS - a.r) {
          a.x *= (RADIUS - a.r) / len;
          a.z *= (RADIUS - a.r) / len;
          const outward = Math.max(0, a.x * a.vx + a.z * a.vz) / (RADIUS - a.r) ** 2;
          a.vx -= outward * a.x;
          a.vz -= outward * a.z;
        }
      }
    }
  }
  private splash(angle: number, angular: number, omega: number) {
    const r = RADIUS;
    let volume = 0;
    for (const [i, f] of this.film.entries()) {
      const h = this.surface(f.x, f.z);
      const arrival = (h - f.surface) / DT;
      f.speed += 0.48 * (arrival - f.speed);
      f.surface = h;
      const speed = (1040 * G * Math.cos(angle) * f.thickness ** 2) / (3 * 0.008);
      f.height = Math.max(h, f.height - speed * DT);
      volume += (f.height - h) * f.thickness * ((2 * Math.PI * r) / SEGMENTS);
      f.delay -= DT;
      if (f.delay > 0 || f.speed < 0.198 || arrival < 0.16 || h < LEVEL - 0.002 || this.drops.length >= 28) continue;
      const phase = Math.sin(++this.seed * 14.13);
      const size = 0.0014 + 0.00055 * phase;
      const launch = Math.min(0.65, Math.max(arrival, f.speed) * (1.29 + 0.29 * phase), Math.sqrt(2 * G * (0.144 - h)));
      const tangent = 0.065 * Math.sin(this.seed * 17);
      const radial = 0.053 + 0.092 * Math.cos(this.seed * 8);
      const offset = (r - size - 0.002) / r;
      this.drops.push({
        x: f.x * offset,
        z: f.z * offset,
        y: h,
        vx: (f.x * radial - f.z * tangent) / r,
        vz: (f.z * radial + f.x * tangent) / r,
        vy: launch,
        r: size,
        top: h,
        wall: false,
      });
      for (let j = -6; j <= 6; j++) this.film[(i + j + SEGMENTS) % SEGMENTS].delay = 0.095;
    }
    for (let i = this.drops.length - 1; i >= 0; i--) {
      const d = this.drops[i];
      if (!d.wall) {
        const ax = G * Math.sin(angle) - angular * d.y - 2 * omega * d.vy + omega * omega * d.x;
        const ay = -G * Math.cos(angle) + angular * d.x + 2 * omega * d.vx + omega * omega * d.y;
        d.vx += ax * DT;
        d.vy += ay * DT;
        d.x += d.vx * DT;
        d.z += d.vz * DT;
        d.y += d.vy * DT;
        if (d.y + d.r > 0.145) {
          d.y = 0.145 - d.r;
          d.vy = 0;
        }
        const dist = Math.hypot(d.x, d.z);
        if (dist + d.r >= r) {
          d.x *= (r - d.r) / dist;
          d.z *= (r - d.r) / dist;
          d.y = Math.min(0.145 - d.r, d.y);
          d.top = d.y;
          d.wall = true;
          d.vy *= 0.62;
          d.vx = d.vz = 0;
        }
      } else {
        const terminal = (1040 * G * Math.cos(angle) * (0.17 * d.r) ** 2) / (3 * 0.008);
        d.vy = Math.max(-terminal, d.vy - DT * (G * Math.cos(angle) + d.vy * 23));
        d.y = Math.min(0.145 - d.r, d.y + DT * d.vy);
        d.top = Math.max(d.top, d.y);
      }
      if (d.y <= this.surface(d.x, d.z)) {
        if (!d.wall) {
          const cell = nearest[Math.round(CENTER + d.x / CELL) + N * Math.round(CENTER + d.z / CELL)];
          if (cell !== undefined) {
            const depth = Math.min(0.002, (4 * Math.PI * d.r ** 3) / (3 * CELL * CELL));
            this.height[cell] -= depth;
            for (const j of [cell + 1, cell - 1, cell - N, cell + N]) this.height[mask[j] && Math.abs((j % N) - (cell % N)) <= 1 ? j : cell] += depth * 0.25;
          }
        }
        this.drops.splice(i, 1);
      } else {
        volume += (4 * Math.PI * d.r ** 3) / 3;
      }
    }
    this.loss = volume / (cells.length * CELL * CELL);
  }
  step(angle: number, angular: number, omega: number) {
    const drive = G * Math.sin(angle) - 0.066 * angular;
    for (let j = 0; j < 3; j++) this.advance(drive, G * Math.cos(angle), Math.tan(angle));
    this.float();
    this.splash(angle, angular, omega);
  }
}
