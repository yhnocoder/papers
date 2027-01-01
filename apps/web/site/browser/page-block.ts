import { STEP, WIDTH } from "./cover.ts";

export const SEGMENTS = 14;
const LENGTH = WIDTH / SEGMENTS;
const MASS = 0.102 / SEGMENTS;
const STIFFNESS = 0.0045 / LENGTH;
const BINDING_ANGLE = 0.5;
const GRAVITY = 9.80665;
const LIFT = 0.34;
const DAMPING = 8;
const RELAXATION = 0.028;

export class PageBlock {
  readonly angle = new Float64Array(SEGMENTS);
  readonly x = new Float64Array(SEGMENTS + 1);
  readonly drop = new Float64Array(SEGMENTS + 1);
  private speed = new Float64Array(SEGMENTS);
  private system = Array.from({ length: SEGMENTS }, () => new Float64Array(SEGMENTS + 1));
  private height: number;
  private velocity = 0;

  constructor(reading = false) {
    this.height = reading ? LIFT : 0;
    for (let i = 1; i <= SEGMENTS; i++) this.x[i] = i * LENGTH;
  }

  step(lift: number, opening = 0) {
    const height = LIFT * lift;
    const velocity = (height - this.height) / STEP;
    const acceleration = (velocity - this.velocity) / STEP;
    this.height = height;
    this.velocity = velocity;
    const normal = Math.cos((lift * Math.PI) / 2);
    const gravity = (GRAVITY + acceleration) * normal;
    const binding = -BINDING_ANGLE * normal * Math.sin(opening / 2) ** 2;
    const { system, angle, speed } = this;
    for (let i = 0; i < SEGMENTS; i++) {
      const row = system[i];
      let impulse = STEP * gravity * MASS * LENGTH * (SEGMENTS - i - 0.5) * Math.cos(angle[i]);
      if (i === 0) impulse += STEP * 2 * STIFFNESS * binding;
      for (let j = 0; j < SEGMENTS; j++) {
        const inertia = MASS * LENGTH ** 2 * (SEGMENTS - 1 - Math.max(i, j) + (i === j ? 1 / 3 : 0.5));
        const mass = inertia * Math.cos(angle[i] - angle[j]);
        const stiffness = STIFFNESS * (i === j ? (i === 0 ? 3 : i === SEGMENTS - 1 ? 1 : 2) : Math.abs(i - j) === 1 ? -1 : 0);
        row[j] = mass * (1 + DAMPING * STEP) + stiffness * STEP * (RELAXATION + STEP);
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
    const limit = height / Math.max(normal, 1e-6);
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
  }
}
