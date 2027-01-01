export const DT = 1 / 180;
export const BASE = 0.035;
export const HEIGHT = 0.148;
export const LEVEL = 0.117;
export const PEARL = 0.0058;
const TAPER = 0.062;
export const radius = (y: number) => BASE + TAPER * y;
const G = 9.80665;
const MAX = 0.104;
const clamp = (x: number, limit: number) => Math.max(-limit, Math.min(limit, x));

class Mode {
  value = 0;
  velocity = 0;
  private omega: number;
  private drag: number;
  constructor(root: number, drag: number) {
    const k = root / radius(LEVEL);
    this.omega = Math.sqrt(G * k * Math.tanh(k * LEVEL));
    this.drag = drag;
  }
  step(target: number) {
    this.velocity += DT * (this.omega ** 2 * (target - this.value) - this.drag * this.velocity);
    this.value += DT * this.velocity;
  }
}

function pearl(i: number) {
  const ring = i % 22;
  const layer = Math.floor(i / 22);
  const distance = ring < 14 ? 0.028 : ring < 21 ? 0.014 : 0;
  const phase = 2 * Math.PI * (ring < 14 ? ring / 14 : ring / 7) + layer * 0.23;
  const x = Math.cos(phase) * distance,
    z = Math.sin(phase) * distance,
    y = 0.012 + layer * 0.012;
  return { x, y, z, oldX: x, oldY: y, oldZ: z };
}

export class Tea {
  angle = 0;
  velocity = 0;
  private pressure = 0;
  private contact = 0;
  private wave = new Mode(1.841, 5.8);
  private ripple = new Mode(5.331, 11);
  readonly pearls = Array.from({ length: 56 }, (_, i) => pearl(i));
  constructor() {
    for (let i = 0; i < 90; i++) this.roll(0);
  }

  surface(x: number) {
    const slope = clamp(this.wave.value, 0.2) + 0.158 * Math.tanh((this.wave.value - clamp(this.wave.value, 0.2)) / 0.158);
    const r = radius(LEVEL);
    const head = LEVEL - 0.5 * r * TAPER * slope * slope;
    return head + x * (slope + 0.065 * Math.tanh(this.ripple.value / 0.065) * (2 * (x / r) ** 2 - 1.5));
  }

  tap(reduced = false) {
    this.pressure = (this.angle > 0 ? -1 : 1) * (reduced ? 0.012 : 0.032);
    this.contact = 0.12;
  }

  step(hold: number | null) {
    if (hold !== null) this.contact = 0;
    if (this.contact > 0) {
      hold = this.pressure * Math.sin(Math.PI * this.contact / 0.12);
      this.contact -= DT;
    }
    const old = this.velocity;
    const tilt = Math.abs(this.angle);
    const lever = BASE * Math.cos(tilt) - 0.061 * Math.sin(tilt);
    const force = hold === null ? (-Math.sign(this.angle) * G * lever) / 0.0072 - 2 * old : 620 * (clamp(hold, MAX) - this.angle) - 39 * old;
    this.velocity += force * DT;
    const next = this.angle + this.velocity * DT;
    if (Math.abs(next) > MAX) this.velocity = 0;
    if (hold === null && this.angle * next < 0) {
      this.velocity *= 0.15;
      if (Math.abs(this.velocity) < 0.28) this.velocity = 0;
      this.angle = 0;
    } else this.angle = clamp(next, MAX);
    const angular = (this.velocity - old) / DT;
    const drive = Math.tan(this.angle) - (0.063 * angular) / G;
    this.wave.step(drive);
    this.ripple.step(0.09 * (drive - this.wave.value));
    this.roll(angular);
  }

  private roll(angular: number) {
    const balls = this.pearls;
    for (const p of balls) {
      const { x, y, z } = p;
      const drift = 0.008 * this.wave.velocity;
      p.x += (x - p.oldX) * 0.94 + DT ** 2 * (1.65 * Math.sin(this.angle) - angular * y * 0.5 + drift * 10);
      p.y += (y - p.oldY) * 0.94 + DT ** 2 * (-1.65 * Math.cos(this.angle) + angular * x * 0.5);
      p.z += (z - p.oldZ) * 0.94;
      p.oldX = x;
      p.oldY = y;
      p.oldZ = z;
    }
    for (let pass = 0; pass < 24; pass++) {
      let overlap = 0;
      for (let i = 0; i < balls.length; i++) {
        const a = balls[i];
        for (let j = i + 1; j < balls.length; j++) {
          const b = balls[j],
            dx = b.x - a.x,
            dy = b.y - a.y,
            dz = b.z - a.z;
          const d2 = dx * dx + dy * dy + dz * dz;
          if (d2 >= 4 * PEARL * PEARL) continue;
          const d = Math.sqrt(d2);
          overlap = Math.max(overlap, 2 * PEARL - d);
          const t = PEARL / d - 0.5;
          a.x -= t * dx;
          a.y -= t * dy;
          a.z -= t * dz;
          b.x += t * dx;
          b.y += t * dy;
          b.z += t * dz;
        }
      }
      for (const p of balls) {
        overlap = Math.max(overlap, 0.003 + PEARL - p.y);
        p.y = Math.max(0.003 + PEARL, p.y);
        const limit = radius(p.y) - PEARL - 0.0015;
        const d = Math.hypot(p.x, p.z);
        if (d > limit) {
          overlap = Math.max(overlap, d - limit);
          p.x *= limit / d;
          p.z *= limit / d;
        }
      }
      if (overlap < 0.00012) break;
    }
  }
}
