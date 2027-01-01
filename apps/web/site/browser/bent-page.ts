import { WIDTH } from "./cover.ts";
import { SEGMENTS, type PageBlock } from "./page-block.ts";
import { paperEdges } from "./leaves.ts";
import { PAGE, smooth } from "./room-camera.ts";

const PX = PAGE / WIDTH;
const BAND = PAGE / SEGMENTS;

export function bentPage(book: HTMLElement) {
  const edges = paperEdges(book);
  const shell = document.createElement("div");
  shell.className = "bent";
  shell.inert = true;
  shell.setAttribute("aria-hidden", "true");
  const slices: HTMLElement[] = [];
  function mount() {
    const page = book.querySelector<HTMLElement>(".spread.onR > .page.right")!;
    for (let i = 0; i < SEGMENTS; i++) {
      const band = document.createElement("div");
      const ink = page.cloneNode(true) as HTMLElement;
      ink.removeAttribute("id");
      for (const child of ink.querySelectorAll("[id]")) child.removeAttribute("id");
      ink.style.left = -i * BAND + "px";
      band.style.width = (i === SEGMENTS - 1 ? BAND : BAND + 2) + "px";
      band.append(ink);
      shell.append(band);
      slices.push(band);
    }
    book.append(shell);
  }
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
  function render(block: PageBlock, matrix: number[], progress: number) {
    const depth = block.leaves.reduce((value, leaf) => Math.max(value, ...leaf.drop, -Math.min(...leaf.drop)), 0) * PX;
    const reading = smooth((progress - 0.81) / 0.17);
    if ((depth < 1 && progress < 0.5) || reading === 1) {
      edges.clear();
      book.classList.remove("flexed");
      return;
    }
    if (!slices.length) mount();
    book.classList.add("flexed");
    book.style.setProperty("--support", String(1 - smooth(depth / 100)));
    book.style.setProperty("--depth", depth + "px");
    book.style.setProperty("--reading", String(reading));
    edges.render(block, matrix, depth, reading);
    const shade = (i: number) => 0.23 * Math.sin(Math.max(0, block.angle[i]));
    for (let i = 0; i < SEGMENTS; i++) {
      const band = slices[i];
      const a = block.angle[i];
      band.style.transform = `translate3d(${block.x[i] * PX}px,0,${-block.drop[i] * PX}px) rotateY(${a}rad)`;
      band.style.setProperty("--shade-in", String((shade(i) + shade(Math.max(0, i - 1))) / 2));
      band.style.setProperty("--shade-out", String((shade(i) + shade(Math.min(SEGMENTS - 1, i + 1))) / 2));
    }
  }
  return { render, clear };
}
