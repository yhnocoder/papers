import { WIDTH } from "./cover.ts";
import { SEGMENTS, type PageBlock } from "./page-block.ts";
import { PAGE, smooth } from "./room-camera.ts";

const PX = PAGE / WIDTH;
const BAND = PAGE / SEGMENTS;
const THICKNESS = 0.0018;

export function bentPage(book: HTMLElement) {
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
      band.style.width = (i === SEGMENTS - 1 ? BAND + 28 : BAND + 2) + "px";
      band.append(ink);
      shell.append(band);
      slices.push(band);
    }
    book.append(shell);
  }
  function clear() {
    book.classList.remove("flexed");
    book.style.removeProperty("--support");
    book.style.removeProperty("--depth");
    shell.remove();
    shell.replaceChildren();
    slices.length = 0;
  }
  function render(block: PageBlock) {
    const depth = Math.max(Math.max(...block.drop), -Math.min(...block.drop)) * PX;
    if (depth < 1) {
      book.classList.remove("flexed");
      return;
    }
    if (!slices.length) mount();
    book.classList.add("flexed");
    book.style.setProperty("--support", String(1 - smooth(depth / 100)));
    book.style.setProperty("--depth", depth + "px");
    const bend = block.angle[SEGMENTS - 1] - block.angle[0];
    const slip = THICKNESS * bend * PX;
    slices[SEGMENTS - 1].style.setProperty("--edge", 14 + slip + "px");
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
