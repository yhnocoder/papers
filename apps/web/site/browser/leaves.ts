import type { Profile } from "./lining.ts";
import { WIDTH } from "./cover.ts";
import { SEGMENTS, type PageBlock } from "./page-block.ts";
import { PAGE, HEIGHT_PX, SUN_X, SUN_Y, smooth } from "./room-camera.ts";

const PX = PAGE / WIDTH;
const CALIPER = 0.0001;

export function paperEdges(book: HTMLElement) {
  const canvas = document.createElement("canvas");
  canvas.className = "paper-edges";
  canvas.setAttribute("aria-hidden", "true");
  const ctx = canvas.getContext("2d")!;
  function render(block: PageBlock, m: number[], depth: number, reading: number, lining?: Profile) {
    const { leaves } = block;
    if (leaves.length < 2 && !lining) {
      canvas.remove();
      return;
    }
    if (!canvas.parentElement) book.before(canvas);
    canvas.style.opacity = String(1 - reading);
    const ratio = Math.min(devicePixelRatio, 2);
    const w = Math.round(innerWidth * ratio),
      h = Math.round(innerHeight * ratio);
    if (canvas.width !== w || canvas.height !== h) {
      canvas.width = w;
      canvas.height = h;
    }
    ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
    ctx.clearRect(0, 0, innerWidth, innerHeight);
    const project = (x: number, y: number, z: number) => {
      const d = m[3] * x + m[7] * y + m[11] * z + m[15];
      return [(m[0] * x + m[4] * y + m[8] * z + m[12]) / d, (m[1] * x + m[5] * y + m[9] * z + m[13]) / d] as const;
    };
    if (lining) {
      const side = new Path2D();
      const edge = new Path2D();
      const point = (i: number, y: number) => project(PAGE * (1 + lining.x[i]), y, lining.z[i] * PAGE);
      for (let i = 0; i < lining.x.length; i++) side.lineTo(...point(i, 0));
      for (let i = lining.x.length - 1; i >= 0; i--) {
        side.lineTo(...point(i, HEIGHT_PX));
        edge.lineTo(...point(i, HEIGHT_PX));
      }
      ctx.fillStyle = "#e5d9c5";
      ctx.fill(side);
      ctx.lineWidth = 1.8;
      ctx.strokeStyle = "#a1835e";
      ctx.stroke(edge);
      ctx.lineWidth = 0.8;
      ctx.strokeStyle = "#f8edd9";
      ctx.stroke(edge);
    }
    const flat = 1 - smooth(depth / 165);
    const contact = 1 - smooth(block.height / 0.052);
    const outlines = leaves.map((leaf, k) => {
      const fraction = k / Math.max(1, leaves.length - 1);
      const point = (i: number, bottom: boolean) => {
        const slip = k * CALIPER * (leaf.angle[Math.min(i, SEGMENTS - 1)] - leaf.angle[0]);
        return project(
          PAGE + (leaf.x[i] + slip) * PX + (fraction * flat * (1 - contact) * 14 * i) / SEGMENTS,
          bottom ? HEIGHT_PX + fraction * flat * (6 + 14 * contact) : 0,
          -(leaf.drop[i] + k * CALIPER) * PX,
        );
      };
      return { edge: Array.from(leaf.x, (_, i) => point(i, true)).concat([point(SEGMENTS, false)]), point };
    });
    const lightLength = Math.hypot(1, SUN_X, SUN_Y);
    for (let k = leaves.length - 1; k > 0; k--) {
      const leaf = leaves[k],
        above = leaves[k - 1];
      const bottom = outlines[k].edge,
        top = outlines[k - 1].edge;
      const face = new Path2D();
      const edge = new Path2D();
      for (const point of bottom) {
        face.lineTo(...point);
        edge.lineTo(...point);
      }
      for (let i = SEGMENTS - 1; i >= 0; i--) face.lineTo(...outlines[k].point(i, false));
      face.closePath();
      const stops = () => ctx.createLinearGradient(...bottom[0], ...bottom[SEGMENTS]);
      const paper = stops(),
        cut = stops(),
        shade = stops();
      const exposure: number[] = [];
      for (let i = 0; i <= SEGMENTS; i++) {
        const angle = leaf.angle[Math.min(i, SEGMENTS - 1)];
        const cosine = Math.max(0, (Math.cos(angle) + SUN_X * Math.sin(angle)) / lightLength);
        const gap = above.gap(leaf, i);
        const open = gap / (gap + 0.002);
        const light = (0.57 + 0.43 * cosine) * (0.81 + 0.19 * open) * (1 - 0.45 * contact);
        const t = i / SEGMENTS;
        paper.addColorStop(t, `rgb(${254 * light} ${247 * light} ${227 * light})`);
        cut.addColorStop(t, `rgba(255,248,224,${(0.13 + 0.57 * open) * light})`);
        shade.addColorStop(t, `rgba(61,37,19,${0.14 + 0.47 * open})`);
        exposure.push(open);
      }
      ctx.fillStyle = paper;
      ctx.fill(face);
      ctx.save();
      ctx.clip(face);
      ctx.fillStyle = shade;
      const band = (p: Path2D, i: number, t: number) => {
        const f = t * (0.9 - 0.29 * exposure[Math.min(i, SEGMENTS)]);
        p.lineTo(top[i][0] + (bottom[i][0] - top[i][0]) * f, top[i][1] + (bottom[i][1] - top[i][1]) * f);
      };
      for (let j = 0; j < 5; j++) {
        const shadow = new Path2D();
        for (let i = 0; i < top.length; i++) band(shadow, i, 0);
        for (let i = top.length - 1; i >= 0; i--) band(shadow, i, (j + 1) / 5);
        ctx.globalAlpha = 0.25;
        ctx.fill(shadow);
      }
      ctx.restore();
      ctx.strokeStyle = "rgba(59,39,25,.37)";
      ctx.lineWidth = 0.64;
      ctx.stroke(edge);
      ctx.strokeStyle = cut;
      ctx.lineWidth = 0.48;
      ctx.stroke(edge);
    }
  }
  return { render, clear: () => canvas.remove() };
}
