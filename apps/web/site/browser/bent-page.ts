import type { Profile } from "./lining.ts";
import { WIDTH } from "./cover.ts";
import { SEGMENTS, type PageBlock } from "./page-block.ts";
import { paperEdges } from "./leaves.ts";
import { PAGE, SUN_X, SUN_Y, smooth } from "./room-camera.ts";

const PX = PAGE / WIDTH;
export function paperShade(tilt: number, travel: number) {
  const cosine = (Math.cos(tilt) + SUN_X * Math.sin(tilt)) / Math.hypot(1, SUN_X, SUN_Y);
  const sky = (1 - Math.cos(tilt)) * 0.5;
  return (1 - smooth((travel - 0.58) / 0.42)) * (0.31 * (1 - Math.max(0, cosine)) + 0.14 * sky - 0.046);
}

export function paperBands(book: HTMLElement, shell: HTMLElement, side: "left" | "right", count: number) {
  const left = side === "left";
  const page = book.querySelector<HTMLElement>(left ? ".spread.onL > .page.left" : ".spread.onR > .page.right")!;
  const width = PAGE / count;
  const strips = Array.from({ length: count }, (_, i) => {
    const band = document.createElement("div");
    const ink = page.cloneNode(true) as HTMLElement;
    ink.removeAttribute("id");
    for (const child of ink.querySelectorAll("[id]")) child.removeAttribute("id");
    const column = left ? count - 1 - i : i;
    ink.style.left = -column * width + "px";
    band.style.width = width + (column === count - 1 ? 0 : 3) + "px";
    band.append(ink);
    shell.append(band);
    return band;
  });
  book.append(shell);
  return strips;
}

export function bentPage(book: HTMLElement) {
  const edges = paperEdges(book);
  const shell = document.createElement("div");
  shell.className = "bent";
  shell.inert = true;
  shell.setAttribute("aria-hidden", "true");
  const slices: HTMLElement[] = [];
  function clear() {
    book.classList.remove("flexed");
    book.style.removeProperty("--support");
    book.style.removeProperty("--reading");
    book.style.removeProperty("--depth");
    edges.clear();
    shell.remove();
    shell.replaceChildren();
    slices.length = 0;
  }
  function render(block: PageBlock, matrix: number[], progress: number, lining?: Profile) {
    const depth = block.leaves.reduce((value, leaf) => Math.max(value, ...leaf.drop, -Math.min(...leaf.drop)), 0) * PX;
    const reading = smooth((progress - 0.71) / 0.27);
    if ((depth < 1 && progress < 0.5) || reading === 1) {
      edges.clear();
      book.classList.remove("flexed");
      return;
    }
    if (!slices.length) slices.push(...paperBands(book, shell, "right", SEGMENTS));
    book.classList.add("flexed");
    book.style.setProperty("--support", String(1 - smooth(depth / 100)));
    book.style.setProperty("--depth", depth + "px");
    book.style.setProperty("--reading", String(reading));
    edges.render(block, matrix, depth, reading, lining);
    const travel = smooth(progress);
    const shade = Array.from(block.angle, (a, i) => {
      if (!lining) return paperShade(a, travel);
      const end = lining.x.length - 1;
      const x = (block.x[i] + block.x[i + 1]) / (2 * WIDTH);
      const z = -(block.drop[i] + block.drop[i + 1]) / (2 * WIDTH);
      const elevation = Math.atan2(lining.z[end] - z, lining.x[end] - x);
      const visible = Math.min(Math.PI, Math.max(0, elevation + a));
      const obscured = (1 + Math.cos(visible)) / 2;
      let horizon = 0;
      for (let j = 1; j <= end; j++) {
        if (lining.z[j] > z) horizon = Math.max(horizon, Math.atan2(lining.z[j] - z, x - lining.x[j]));
      }
      const blocked = smooth((horizon - 0.79) / 0.94) * smooth(lining.z[end] / 0.52);
      const contact = 0.13 * Math.exp(-i * 0.52) + 0.15 * obscured;
      return paperShade(a, travel) + (contact + 0.16 * blocked) * (1 - travel);
    });
    for (let i = 0; i < SEGMENTS; i++) {
      const band = slices[i];
      const a = block.angle[i];
      band.style.transform = `translate3d(${block.x[i] * PX}px,0,${-block.drop[i] * PX}px) rotateY(${a}rad)`;
      band.style.setProperty("--shade-in", String((shade[i] + shade[Math.max(0, i - 1)]) / 2));
      band.style.setProperty("--shade-out", String((shade[i] + shade[Math.min(SEGMENTS - 1, i + 1)]) / 2));
    }
  }
  return { render, clear };
}
