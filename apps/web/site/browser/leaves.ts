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
  function render(block: PageBlock, m: number[], depth: number, reading: number) {
    const { leaves } = block;
    if (leaves.length < 2) return;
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
    const flat = 1 - smooth(depth / 165);
    for (let k = leaves.length - 1; k > 0; k--) {
      const leaf = leaves[k],
        above = leaves[k - 1];
      const fraction = k / (leaves.length - 1);
      const point = (i: number, bottom: boolean) => {
        const slip = k * CALIPER * (leaf.angle[Math.min(i, SEGMENTS - 1)] - leaf.angle[0]);
        return project(
          PAGE + (leaf.x[i] + slip) * PX + (fraction * flat * 14 * i) / SEGMENTS,
          bottom ? HEIGHT_PX + fraction * flat * 6 : 0,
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
      ctx.strokeStyle = "rgba(60,37,18,.53)";
      ctx.lineWidth = 0.7;
      ctx.stroke(path);
      ctx.strokeStyle = "rgba(255,249,221,.84)";
      ctx.lineWidth = 0.35;
      ctx.stroke(path);
    }
  }
  return { render, clear: () => canvas.remove() };
}
