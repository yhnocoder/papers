import { paperBands, paperShade } from "./bent-page.ts";
import { COLS, ROWS, WIDTH, HEIGHT, type Cover } from "./cover.ts";
import { PAGE, smooth } from "./room-camera.ts";

export type Profile = ReturnType<typeof lining>;
const STRIDE = (COLS + 1) * 3;

export function lining(cover: Cover, travel: number) {
  const position = cover.position;
  const angle = cover.angle();
  const supported = smooth((angle - 0.42) / 0.68);
  const root = 0.6 * Math.sin(angle / 2) ** 4 * Math.cos((travel * Math.PI) / 2);
  const x = [0],
    z = [0],
    angles = [];
  for (let i = 0; i < COLS; i++) {
    let dx = 0,
      dz = 0;
    for (let j = 0; j <= ROWS; j++) {
      const k = j * STRIDE + 3 * i;
      dx += position[k + 3] - position[k];
      dz += position[k + 5] - position[k + 2];
    }
    const tangent = Math.atan2(dz, dx);
    const u = (i + 0.5) / COLS;
    const bend = root * (Math.exp(-4 * u) - (1 - Math.exp(-4)) / 4);
    const rotation = Math.atan2(Math.sin(tangent - angle), Math.cos(tangent - angle));
    const a = angle + rotation - bend;
    angles.push(a);
    x.push(x[i] + Math.cos(a) / COLS);
    z.push(z[i] + Math.sin(a) / COLS);
  }
  const mesh = position.slice();
  for (let j = 0; j <= ROWS; j++)
    for (let i = 0; i <= COLS; i++) {
      const k = j * STRIDE + 3 * i;
      mesh[k] += supported * (WIDTH * x[i] - mesh[k]);
      mesh[k + 1] += supported * ((HEIGHT * j) / ROWS - mesh[k + 1]);
      mesh[k + 2] += supported * (WIDTH * z[i] - mesh[k + 2]);
    }
  return { angles, x, z, mesh };
}

export function leftPage(book: HTMLElement) {
  const shell = document.createElement("div");
  shell.className = "lining";
  shell.inert = true;
  shell.setAttribute("aria-hidden", "true");
  const slices: HTMLElement[] = [];
  function clear() {
    book.classList.remove("curved");
    shell.remove();
    shell.replaceChildren();
    slices.length = 0;
  }
  function render(shape: Profile, opening: number, travel: number) {
    const { x, z, angles } = shape;
    if (opening < 0.63 || (Math.max(...z) < 0.0004 && opening > 3.14)) {
      book.classList.remove("curved");
      return;
    }
    if (!slices.length) slices.push(...paperBands(book, shell, "left", COLS));
    book.classList.add("curved");
    const shade = angles.map((a, i) => paperShade(Math.PI - a, travel) + (1 - travel) * 0.19 * Math.exp(-i * 0.52));
    for (let i = 0; i < COLS; i++) {
      const band = slices[i];
      band.style.transform = `translate3d(${x[i + 1] * PAGE}px,0,${z[i + 1] * PAGE}px) rotateY(${Math.PI - angles[i]}rad)`;
      band.style.setProperty("--shade-in", String((shade[i] + shade[Math.min(i + 1, COLS - 1)]) * 0.5));
      band.style.setProperty("--shade-out", String((shade[i] + shade[Math.max(i - 1, 0)]) * 0.5));
    }
    return shape;
  }
  return { render, clear };
}
