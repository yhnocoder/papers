export const COLS = 16;
export const ROWS = 20;
export const WIDTH = 0.21;
export const HEIGHT = 0.265;
export const STEP = 1 / 180;
const DX = WIDTH / COLS;
const DY = HEIGHT / ROWS;
const STRIDE = COLS + 1;
const COUNT = (ROWS + 1) * STRIDE;
const GRAVITY = 9.80665;
const MASS = DX * DY * 0.28;
const BENDING = 0.004;
const DAMPING = Math.exp(-4 * STEP);

export class Cover {
  readonly position = new Float64Array(COUNT * 3);
  private target = 0;
  private previous = new Float64Array(COUNT * 3);
  private links: [number, number, number][] = [];
  private bends: [number, number, number, number][] = [];
  private weight = new Float64Array(COUNT * 3);

  constructor(open = false) {
    this.target = open ? Math.PI : 0;
    for (let y = 0; y <= ROWS; y++) {
      for (let x = 0; x <= COLS; x++) {
        const i = (y * STRIDE + x) * 3;
        this.position[i] = (open ? -1 : 1) * x * DX;
        this.position[i + 1] = y * DY;
        this.weight[i] = x ? (x === COLS ? 2 : 1) * (y === 0 || y === ROWS ? 2 : 1) : 0;
        if (x) this.links.push([i - 3, i, DX]);
        if (y) this.links.push([i - 3 * STRIDE, i, DY]);
        if (x && y) {
          const d = Math.hypot(DX, DY);
          this.links.push([i - 3 * STRIDE - 3, i, d], [i - 3 * STRIDE, i - 3, d]);
        }
        if (x > 1) this.bends.push([i - 6, i - 3, i, (MASS * DX ** 3) / (BENDING * DY * STEP ** 2)]);
        if (y > 1 && x) this.bends.push([i - 6 * STRIDE, i - 3 * STRIDE, i, (MASS * DY ** 3) / (BENDING * DX * STEP ** 2)]);
      }
    }
    this.previous.set(this.position);
  }

  angle() {
    let x = 0,
      z = 0;
    for (let i = 3 * COLS; i < this.position.length; i += 3 * STRIDE) {
      x += this.position[i];
      z += this.position[i + 2];
    }
    return Math.atan2(z, x);
  }

  landed(): "open" | "closed" | null {
    let x = 0;
    for (let i = 3 * COLS; i < this.position.length; i += 3 * STRIDE) {
      if (this.position[i + 2] > 0.002) return null;
      x += this.position[i];
    }
    if (Math.abs(x) < 0.94 * WIDTH * (ROWS + 1)) return null;
    return x < 0 ? "open" : "closed";
  }

  step(angle: number | null, grip = 0.72) {
    const p = this.position;
    const w = this.weight;
    for (let i = 0; i < p.length; i++) {
      const old = p[i];
      p[i] += (old - this.previous[i]) * DAMPING;
      this.previous[i] = old;
    }
    for (let i = 0; i < p.length; i += 3) if (w[i]) p[i + 2] -= GRAVITY * STEP ** 2;
    if (angle !== null) this.target += Math.max(-8 * STEP, Math.min(8 * STEP, angle - this.target));
    for (let pass = 0; pass < 22; pass++) {
      if (angle !== null && pass < 5) {
        for (let y = 0; y <= ROWS; y++) {
          const i = (y * STRIDE + COLS) * 3;
          const strength = 0.4 * Math.exp(-((y / ROWS - grip) ** 2) / 0.205);
          p[i] += (WIDTH * Math.cos(this.target) - p[i]) * strength;
          p[i + 2] += (WIDTH * Math.sin(this.target) - p[i + 2]) * strength;
        }
      }
      if (pass < 10)
        for (const bend of this.bends) {
          const a = bend[0],
            b = bend[1],
            c = bend[2],
            compliance = bend[3];
          const scale = 1 / (w[a] + 4 * w[b] + w[c] + compliance);
          for (let k = 0; k < 3; k++) {
            const delta = (p[a + k] - 2 * p[b + k] + p[c + k]) * scale;
            p[a + k] -= w[a] * delta;
            p[b + k] += 2 * w[b] * delta;
            p[c + k] -= w[c] * delta;
          }
        }
      for (let i = 3; i < p.length; i += 3) {
        const spine = i - (i % (STRIDE * 3));
        if (spine === i) continue;
        const x = p[i],
          y = p[i + 1] - p[spine + 1],
          z = p[i + 2];
        const reach = ((i - spine) * DX) / 3;
        const d2 = x * x + y * y + z * z;
        if (d2 > reach * reach) {
          const scale = reach / Math.sqrt(d2);
          p[i] = x * scale;
          p[i + 1] = p[spine + 1] + y * scale;
          p[i + 2] = z * scale;
        }
      }
      for (let j = 0; j < this.links.length; j++) {
        const link = this.links[pass % 2 ? j : this.links.length - j - 1];
        const a = link[0],
          b = link[1],
          length = link[2];
        if (!w[a] && !w[b]) continue;
        const x = p[b] - p[a],
          y = p[b + 1] - p[a + 1],
          z = p[b + 2] - p[a + 2];
        const scale = (1 - length / Math.sqrt(x * x + y * y + z * z + 1e-20)) / (w[a] + w[b]);
        for (let k = 0; k < 3; k++) {
          const correction = (p[b + k] - p[a + k]) * scale;
          p[a + k] += correction * w[a];
          p[b + k] -= correction * w[b];
        }
      }
      for (let i = 2; i < p.length; i += 3) p[i] = Math.max(0, p[i]);
    }
  }
}
