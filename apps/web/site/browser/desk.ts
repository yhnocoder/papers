import { COLS as COVER_X, ROWS as COVER_Y, HEIGHT, WIDTH } from "./cover.ts";
import { SEGMENTS, type PageBlock } from "./page-block.ts";
import { books, SUN_X, SUN_Y, PAGE, HEIGHT_PX, smooth } from "./room-camera.ts";

const TOP = 516;
const EDGE = 696;
const STRIDE = 1280;
const SCALE = 4;
const COLS = STRIDE / SCALE;
const ROWS = (EDGE - TOP) / SCALE;

const outlines = books.map((corners) => {
  const planes: number[] = [];
  for (let i = 0; i < 8; i += 2) {
    const dx = corners[(i + 2) % 8] - corners[i],
      dy = corners[(i + 3) % 8] - corners[i + 1];
    const n = Math.hypot(dx, dy);
    planes.push(-dy / n, dx / n, (dy * corners[i] - dx * corners[i + 1]) / n);
  }
  return (x: number, y: number) => {
    let distance = Infinity;
    for (let i = 0; i < planes.length; i += 3) distance = Math.min(distance, planes[i] * x + planes[i + 1] * y + planes[i + 2]);
    return distance;
  };
});

function lightField(data: Uint8ClampedArray) {
  const field = new Float32Array(COLS * ROWS * 3);
  const holes: number[] = [];
  for (let j = 0; j < ROWS; j++) {
    for (let i = 0; i < COLS; i++) {
      const x = i * SCALE,
        y = j * SCALE;
      const k = (i + j * COLS) * 3;
      if (outlines.some((distance) => distance(x + 5, TOP + y - 2) > -17)) {
        holes.push(k);
        field.set([155, 92, 51], k);
      } else {
        for (let v = y; v < y + SCALE; v++)
          for (let u = x; u < x + SCALE; u++) {
            const p = (v * STRIDE + u) * 4;
            for (let channel = 0; channel < 3; channel++) field[k + channel] += data[p + channel] / SCALE ** 2;
          }
      }
    }
  }
  for (let pass = 0; pass < 55; pass++) {
    for (const k of holes) {
      for (let j = k; j < k + 3; j++) {
        const above = j < COLS * 3 ? j : j - COLS * 3,
          below = j + COLS * 3 >= field.length ? j : j + COLS * 3;
        const average = (field[j - 3] + field[j + 3] + field[above] + field[below]) * 0.25;
        field[j] += 1.78 * (average - field[j]);
      }
    }
  }
  return field;
}

function timber(photo: HTMLImageElement) {
  const source = document.createElement("canvas");
  source.width = STRIDE;
  source.height = EDGE - TOP;
  const ctx = source.getContext("2d", { willReadFrequently: true })!;
  ctx.drawImage(photo, 0, -TOP, STRIDE, 720);
  const pixels = ctx.getImageData(0, 0, source.width, source.height).data;
  const field = lightField(pixels);
  ctx.filter = "blur(5px)";
  ctx.drawImage(source, 0, 0);
  const soft = ctx.getImageData(0, 0, source.width, source.height).data;
  const surface = ctx.createImageData(STRIDE, EDGE - TOP);
  const chair = new Path2D("M0 654 Q25 641 61 646 Q80 623 140 634 Q190 636 239 652 Q349 656 369 681 L393 712 H0Z");
  return (index: number, canvas: HTMLCanvasElement) => {
    const book = books[index];
    const left = Math.floor(Math.min(book[0], book[6])) - 28;
    const right = Math.ceil(Math.max(book[2], book[4])) + 21;
    const top = Math.max(TOP, Math.min(book[1], book[3]) - 14);
    const bottom = Math.min(EDGE, Math.max(book[5], book[7]) + 28);
    const out = canvas.getContext("2d")!;
    out.clearRect(0, 0, STRIDE, 720);
    for (let y = top; y < bottom; y++) {
      for (let x = left; x < right; x++) {
        const p = ((y - TOP) * STRIDE + x) * 4;
        surface.data[p + 3] = 0;
        const amount = smooth((outlines[index](x + 3, y - 4) + 21) / 13);
        if (!amount || outlines.some((distance, i) => i !== index && distance(x, y) > -2)) continue;
        const u = (x + 0.5) / SCALE - 0.5,
          v = Math.max(0, Math.min(ROWS - 1.001, (y - TOP + 0.5) / SCALE - 0.5));
        const k = (Math.floor(u) + Math.floor(v) * COLS) * 3;
        const a = u % 1,
          b = v % 1;
        const row = y - Math.round(0.005 * (x - 640));
        const band = Math.floor((row - 515) / 38);
        const gx = 526 + ((x + 73 * band) % 187),
          gy = 652 + ((row - 515 + 38) % 38);
        const sample = ((gy - TOP) * STRIDE + gx) * 4;
        const seam = Math.min(Math.abs(row - 545), Math.abs(row - 617), Math.abs(row - 665));
        const joint = 1 - 0.33 * Math.exp(-seam * seam * 1.5) + 0.12 * Math.exp(-((seam - 1.4) ** 2));
        for (let c = 0; c < 3; c++) {
          const t = k + c,
            z = t + COLS * 3;
          const color = (field[t] * (1 - a) + field[t + 3] * a) * (1 - b) + (field[z] * (1 - a) + field[z + 3] * a) * b;
          const grain = (pixels[sample + c] - soft[sample + c]) * Math.min(1, color / Math.max(30, soft[sample + c]));
          surface.data[p + c] = (color + grain) * joint;
        }
        surface.data[p + 3] = 255 * amount;
      }
    }
    out.putImageData(surface, 0, TOP, left, top - TOP, right - left, bottom - top);
    if (index < 2) {
      out.save();
      out.clip(chair);
      out.clearRect(0, 0, STRIDE, 720);
      out.restore();
    }
  };
}

export function desk(photo: HTMLImageElement, room: HTMLElement) {
  const patch = document.createElement("canvas");
  const shade = document.createElement("canvas");
  for (const part of [patch, shade]) {
    part.width = 1280;
    part.height = 720;
    part.hidden = true;
    room.append(part);
  }
  const ctx = shade.getContext("2d")!;
  let restore: ReturnType<typeof timber>;
  let current = -1;
  function prepare() {
    restore ??= timber(photo);
  }
  function reveal(index: number) {
    if (current !== index) {
      prepare();
      restore(index, patch);
      current = index;
    }
    patch.hidden = shade.hidden = false;
  }
  const tabletop = new Path2D("M0 612 L118 519 L1071 516 L1268 693 L0 702Z");
  function cast(block: PageBlock, mesh: Float64Array, m: number[], rect: DOMRect, travel: number) {
    ctx.clearRect(0, 0, STRIDE, 720);
    const lifted = smooth(travel / 0.011);
    patch.style.opacity = String(lifted);
    const fade = lifted * (1 - smooth((travel - 0.115) / 0.46));
    shade.style.opacity = String(fade);
    if (!fade) return;
    const zoom = 1 + 0.45 * travel;
    const leaf = block.leaves[block.leaves.length - 1];
    const normal = Math.cos(travel * Math.PI * 0.5);
    function project(u: number, v: number, altitude: number) {
      const x = PAGE * (1 + u / WIDTH),
        y = (HEIGHT_PX * v) / HEIGHT,
        z = (PAGE * altitude) / WIDTH;
      const w = m[3] * x + m[7] * y + m[11] * z + m[15];
      const sx = (m[0] * x + m[4] * y + m[8] * z + m[12]) / w;
      const sy = (m[1] * x + m[5] * y + m[9] * z + m[13]) / w;
      const h = Math.max(0, block.height + altitude * normal);
      const scale = ((((PAGE / WIDTH / zoom) * Math.hypot(m[0] - sx * m[3], m[1] - sy * m[3])) / w) * 1280) / rect.width;
      return {
        x: 640 + (((sx - rect.left) * 1280) / rect.width - 640) / zoom - 1,
        y: 360 + (((sy - rect.top) * 720) / rect.height - 360) / zoom + 4,
        h: h * scale,
      };
    }
    const page = [],
      jacket = [];
    for (let i = 0; i <= SEGMENTS; i++) page.push(project(leaf.x[i], 0, -leaf.drop[i]));
    for (let i = SEGMENTS; i >= 0; i--) page.push(project(leaf.x[i], HEIGHT, -leaf.drop[i]));
    const corner = (col: number, row: number) => {
      const k = 3 * (row * (COVER_X + 1) + col);
      const p = mesh;
      return project(p[k], p[k + 1], p[k + 2]);
    };
    for (let i = 0; i <= COVER_X; i++) jacket.push(corner(i, 0));
    for (let j = 1; j < COVER_Y; j++) jacket.push(corner(COVER_X, j));
    for (let i = COVER_X; i >= 0; i--) jacket.push(corner(i, COVER_Y));
    ctx.save();
    ctx.clip(tabletop);
    ctx.globalCompositeOperation = "lighter";
    ctx.fillStyle = "rgba(36,15,6,.0196)";
    for (let ray = 0; ray < 24; ray++) {
      const extent = 0.34 * Math.sqrt((ray + 0.5) / 24);
      const angle = ray * Math.PI * (3 - Math.sqrt(5));
      const dx = -SUN_X + extent * Math.cos(angle);
      const dy = 0.82 + 0.55 * (SUN_Y + extent * Math.sin(angle));
      const path = new Path2D();
      for (const face of [page, jacket]) {
        const pts = face.map((p) => [p.x + dx * p.h, p.y + dy * p.h] as const);
        let area = 0;
        for (let i = 0; i < pts.length; i++) {
          const [x, y] = pts[i],
            [u, v] = pts[(i + 1) % pts.length];
          area += x * v - y * u;
        }
        if (area < 0) pts.reverse();
        path.moveTo(...pts[0]);
        for (let i = 1; i < pts.length; i++) path.lineTo(...pts[i]);
        path.closePath();
      }
      ctx.fill(path);
    }
    ctx.restore();
    shade.style.filter = `blur(${2.4 + block.height * 53}px)`;
  }
  function reset() {
    patch.hidden = shade.hidden = true;
  }
  return { prepare, reveal, cast, reset };
}
