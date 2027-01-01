import type { Profile } from "./lining.ts";
import { WIDTH } from "./cover.ts";
import { SEGMENTS, type PageBlock } from "./page-block.ts";
import { PAGE, HEIGHT_PX, smooth } from "./room-camera.ts";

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
    for (let k = leaves.length - 1; k > 0; k--) {
      const leaf = leaves[k],
        above = leaves[k - 1];
      const fraction = k / (leaves.length - 1);
      const point = (i: number, bottom: boolean) => {
        const slip = k * CALIPER * (leaf.angle[Math.min(i, SEGMENTS - 1)] - leaf.angle[0]);
        return project(
          PAGE + (leaf.x[i] + slip) * PX + (fraction * flat * (1 - contact) * 14 * i) / SEGMENTS,
          bottom ? HEIGHT_PX + fraction * flat * (6 + 14 * contact) : 0,
          -(leaf.drop[i] + k * CALIPER) * PX,
        );
      };
      const path = new Path2D();
      path.moveTo(...point(0, false));
      for (let i = 1; i <= SEGMENTS; i++) path.lineTo(...point(i, false));
      for (let i = SEGMENTS; i >= 0; i--) path.lineTo(...point(i, true));
      path.closePath();
      const gap = Math.max(0, leaf.drop[SEGMENTS] - above.drop[SEGMENTS]);
      const shade = ctx.createLinearGradient(...point(0, true), ...point(SEGMENTS, true));
      shade.addColorStop(0, "#daceb9");
      shade.addColorStop(0.55, "#c5b79f");
      shade.addColorStop(1, `hsl(39 34% ${71 + smooth(gap / 0.009) * 13 + flat * 9}%)`);
      ctx.fillStyle = shade;
      ctx.fill(path);
      if (contact) {
        ctx.fillStyle = `rgba(63,34,19,${0.62 * contact})`;
        ctx.fill(path);
      }
      ctx.strokeStyle = "rgba(60,37,18,.53)";
      ctx.lineWidth = 0.7;
      ctx.stroke(path);
      ctx.strokeStyle = `rgba(255,249,221,${0.84 - 0.65 * contact})`;
      ctx.lineWidth = 0.35;
      ctx.stroke(path);
    }
  }
  return { render, clear: () => canvas.remove() };
}
