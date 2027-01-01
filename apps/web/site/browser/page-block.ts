import { STEP, WIDTH, HEIGHT } from "./cover.ts";

export const SEGMENTS = 14;
const LENGTH = WIDTH / SEGMENTS;
const MASS = 0.006 / SEGMENTS;
const STIFFNESS = 0.0045 / 17 / LENGTH;
const BINDING_ANGLE = 0.5;
const GRAVITY = 9.80665;
const LIFT = 0.34;
const DAMPING = 8;
const RELAXATION = 0.028;
const AIR_VISCOSITY = 1.81e-5;
const SURFACE_DENSITY = MASS / (LENGTH * HEIGHT);

export class Leaf {
  readonly angle = new Float64Array(SEGMENTS);
  readonly x = new Float64Array(SEGMENTS + 1);
  readonly drop = new Float64Array(SEGMENTS + 1);
  private speed = new Float64Array(SEGMENTS);
  private system = Array.from({ length: SEGMENTS }, () => new Float64Array(SEGMENTS + 1));
  private binding: number;
  private stiffness: number;
  private damping: number;

  constructor(binding: number, index: number) {
    this.binding = binding;
    this.stiffness = STIFFNESS * (1 + 0.046 * Math.sin(index * 2.4));
    this.damping = DAMPING * (1 + 0.25 * Math.sin(index * 1.76));
    for (let i = 1; i <= SEGMENTS; i++) this.x[i] = i * LENGTH;
  }

  private angleAt(r2: number, index: number) {
    const x = this.x[index],
      y = this.drop[index];
    const cos = Math.cos(this.angle[index]),
      sin = Math.sin(this.angle[index]);
    const normal = y * cos - x * sin;
    const along = Math.sqrt(Math.max(0, r2 - normal * normal));
    return this.angle[index] + Math.atan2(normal, along);
  }

  gap(below: Leaf, i: number) {
    const a = this.angle[Math.min(i, SEGMENTS - 1)];
    return Math.max(0, (below.drop[i] - this.drop[i]) * Math.cos(a) - (below.x[i] - this.x[i]) * Math.sin(a));
  }

  cushion(below: Leaf) {
    for (let i = 0; i < SEGMENTS; i++) {
      const gap = this.gap(below, i + 1);
      const resistance = (AIR_VISCOSITY * LENGTH ** 2) / (gap + 0.00038) ** 3;
      const fraction = (STEP * resistance) / (SURFACE_DENSITY + 2 * STEP * resistance);
      const transfer = (this.speed[i] - below.speed[i]) * fraction;
      this.speed[i] -= transfer;
      below.speed[i] += transfer;
    }
  }

  private contact(below: Leaf) {
    let a = 0,
      b = 0,
      correction = 0;
    while (a < SEGMENTS && b < SEGMENTS) {
      const u = this.x[a + 1] ** 2 + this.drop[a + 1] ** 2;
      const v = below.x[b + 1] ** 2 + below.drop[b + 1] ** 2;
      const r2 = Math.min(u, v);
      correction = Math.max(correction, this.angleAt(r2, a) - below.angleAt(r2, b));
      if (u <= v) a++;
      if (v <= u) b++;
    }
    if (correction <= 0) return;
    for (let i = 0; i < SEGMENTS; i++) {
      this.angle[i] -= correction;
      const impact = Math.max(0, this.speed[i] - below.speed[i]) * 0.5;
      this.speed[i] -= impact;
      below.speed[i] += impact;
      this.x[i + 1] = this.x[i] + LENGTH * Math.cos(this.angle[i]);
      this.drop[i + 1] = this.drop[i] + LENGTH * Math.sin(this.angle[i]);
    }
  }

  step(gravity: number, opening: number, limit: number, below?: Leaf) {
    if (limit === 0 && opening === 0) {
      this.angle.fill(0);
      this.speed.fill(0);
      this.drop.fill(0);
      for (let i = 1; i <= SEGMENTS; i++) this.x[i] = i * LENGTH;
      return;
    }
    const binding = -this.binding * opening;
    const { system, angle, speed } = this;
    for (let i = 0; i < SEGMENTS; i++) {
      const row = system[i];
      let impulse = STEP * gravity * MASS * LENGTH * (SEGMENTS - i - 0.5) * Math.cos(angle[i]);
      if (i === 0) impulse += STEP * 2 * this.stiffness * binding;
      for (let j = 0; j < SEGMENTS; j++) {
        const inertia = MASS * LENGTH ** 2 * (SEGMENTS - 1 - Math.max(i, j) + (i === j ? 1 / 3 : 0.5));
        const mass = inertia * Math.cos(angle[i] - angle[j]);
        const stiffness = this.stiffness * (i === j ? (i === 0 ? 3 : i === SEGMENTS - 1 ? 1 : 2) : Math.abs(i - j) === 1 ? -1 : 0);
        row[j] = mass * (1 + this.damping * STEP) + stiffness * STEP * (RELAXATION + STEP);
        impulse += mass * speed[j] - STEP * (inertia * Math.sin(angle[i] - angle[j]) * speed[j] ** 2 + stiffness * angle[j]);
      }
      row[SEGMENTS] = impulse;
    }
    for (let i = 0; i < SEGMENTS; i++) {
      for (let j = i + 1; j < SEGMENTS; j++) {
        const factor = system[j][i] / system[i][i];
        for (let k = i + 1; k <= SEGMENTS; k++) system[j][k] -= factor * system[i][k];
      }
    }
    for (let i = SEGMENTS - 1; i >= 0; i--) {
      const row = system[i];
      let rhs = row[SEGMENTS];
      for (let j = i + 1; j < SEGMENTS; j++) rhs -= row[j] * speed[j];
      speed[i] = rhs / row[i];
    }

    for (let i = 0; i < SEGMENTS; i++) {
      angle[i] += STEP * speed[i];
      const available = limit - this.drop[i];
      if (LENGTH * Math.sin(angle[i]) > available) {
        angle[i] = Math.asin(Math.max(-1, Math.min(1, available / LENGTH)));
        speed[i] = Math.min(speed[i], 0);
      }
      this.x[i + 1] = this.x[i] + LENGTH * Math.cos(angle[i]);
      this.drop[i + 1] = this.drop[i] + LENGTH * Math.sin(angle[i]);
    }
    if (below) this.contact(below);
  }
}

export class PageBlock {
  readonly leaves: Leaf[];
  height: number;
  private velocity = 0;

  constructor(reading = false, count = 1) {
    this.height = reading ? LIFT : 0;
    this.leaves = Array.from({ length: count }, (_, i) => {
      const depth = i / Math.max(1, count - 1);
      const binding = 0.24 + 0.46 * Math.exp(-4.2 * depth);
      return new Leaf(count === 1 ? BINDING_ANGLE : binding, i);
    });
  }

  get x() {
    return this.leaves[0].x;
  }
  get drop() {
    return this.leaves[0].drop;
  }
  get angle() {
    return this.leaves[0].angle;
  }

  step(lift: number, opening = 0) {
    const height = LIFT * lift;
    const velocity = (height - this.height) / STEP;
    const acceleration = (velocity - this.velocity) / STEP;
    this.height = height;
    this.velocity = velocity;
    const normal = Math.cos((lift * Math.PI) / 2);
    const gravity = (GRAVITY + acceleration) * normal;
    const release = normal * Math.sin(opening / 2) ** 2;
    const limit = height / Math.max(normal, 1e-6);
    for (let i = 1; i < this.leaves.length; i++) this.leaves[i - 1].cushion(this.leaves[i]);
    for (let i = this.leaves.length - 1; i >= 0; i--) this.leaves[i].step(gravity, release, limit, this.leaves[i + 1]);
  }
}
