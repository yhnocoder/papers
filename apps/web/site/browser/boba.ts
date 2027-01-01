import { SUN_X, SUN_Y } from "./room-camera.ts";
import { G, RADIUS } from "./liquid.ts";
import { BASE, DT, HEIGHT, LEVEL, PEARL, Tea, radius } from "./tea.ts";

const WIDTH = 216,
  TALL = 248,
  X = 766,
  Y = 536;
const SCALE = 0.688;
const AXIS = 108,
  FLOOR = 205;
const TAU = Math.PI * 2;
const WATER = RADIUS * 1000;
const TOP = HEIGHT * 1000;
const R = radius(HEIGHT) * 1000;
const B = BASE * 1000;
const ELEVATION = 0.405;
const VERTICAL = Math.sqrt(1 - ELEVATION ** 2);

const random = (i: number) => {
  const v = Math.sin(i * 284.87 + 36.2) * 2243.52;
  return v - Math.floor(v);
};

function grain() {
  const paper = document.createElement("canvas");
  paper.width = 256;
  paper.height = 512;
  const brush = paper.getContext("2d")!;
  const layer = document.createElement("canvas");
  for (const size of [16, 6, 2, 1]) {
    layer.width = Math.ceil(paper.width / size);
    layer.height = Math.ceil(paper.height / size);
    const c = layer.getContext("2d")!;
    const noise = c.createImageData(layer.width, layer.height);
    for (let i = 0; i < noise.data.length; i += 4) {
      const v = random(i + size) * 255;
      noise.data[i] = noise.data[i + 1] = noise.data[i + 2] = v;
      noise.data[i + 3] = 255;
    }
    c.putImageData(noise, 0, 0);
    brush.globalAlpha = size === 16 ? 1 : 0.45;
    brush.drawImage(layer, 0, 0, paper.width, paper.height);
  }
  return paper;
}

function optics(photo: HTMLImageElement) {
  const source = document.createElement("canvas");
  source.width = 1280;
  source.height = 720;
  const plate = source.getContext("2d")!;
  plate.drawImage(photo, 0, 0, 1280, 720);
  const pixels = plate.getImageData(0, 0, 1280, 720).data;
  const lens = document.createElement("canvas");
  lens.width = 192;
  lens.height = 384;
  const glass = lens.getContext("2d")!;
  const image = glass.createImageData(lens.width, lens.height);
  const ior = 1.51;
  const reflectance = ((ior - 1) / (ior + 1)) ** 2;
  const rays = Array.from({ length: lens.width }, (_, i) => {
    const x = (i + 0.5) * 0.5 - 48;
    const a = Math.asin(Math.min(1, Math.max(-1, x / R)));
    const b = Math.asin(Math.sin(a) / ior);
    return { x, offset: (4 * Math.sin(a - b)) / Math.cos(b), u: Math.round(640 + 398 * a), fresnel: reflectance + (1 - reflectance) * (1 - Math.cos(a)) ** 5 };
  });
  const mirror = document.createElement("canvas");
  mirror.width = lens.width;
  mirror.height = lens.height;
  const silver = mirror.getContext("2d")!;
  const shine = silver.createImageData(lens.width, lens.height);
  let previous = NaN;
  return (ctx: CanvasRenderingContext2D, angle: number, roll: number, rise: number, reflection: boolean) => {
    if (angle !== previous) {
      previous = angle;
      const c = Math.cos(angle),
        s = Math.sin(angle);
      for (let j = 0; j < lens.height; j++) {
        const y = j * 0.5 - TOP - 20;
        const h = Math.min(719, Math.max(0, Math.round(365 + y * 1.85 + 110 * s)));
        for (let i = 0; i < rays.length; i++) {
          const { x, offset, u, fresnel } = rays[i];
          const sx = Math.round(X + SCALE * (roll + c * (x - offset) - s * y));
          const sy = Math.round(Y + SCALE * VERTICAL * (s * x + c * y - rise));
          const k = 4 * (j * lens.width + i);
          const ref = 4 * (h * 1280 + u),
            through = 4 * (sy * 1280 + sx);
          const spec = Math.min(0.85, fresnel * 1.9);
          for (let channel = 0; channel < 3; channel++) {
            image.data[k + channel] = pixels[through + channel];
            shine.data[k + channel] = pixels[ref + channel];
          }
          image.data[k + 3] = 222;
          shine.data[k + 3] = 255 * spec;
        }
      }
      glass.putImageData(image, 0, 0);
      silver.putImageData(shine, 0, 0);
    }
    ctx.drawImage(reflection ? mirror : lens, -48, -TOP - 20, 96, 192);
  };
}

function paint(ctx: CanvasRenderingContext2D, tea: Tea, texture: HTMLCanvasElement, light?: ReturnType<typeof optics>) {
  const c = Math.cos(tea.angle),
    s = Math.sin(tea.angle);
  const roll = Math.sign(tea.angle) * B * (1 - c);
  const rise = B * Math.abs(s);
  function fill(path: Path2D, color: string | CanvasGradient) {
    ctx.fillStyle = color;
    ctx.fill(path);
  }
  function line(path: Path2D, color: string | CanvasGradient, width: number) {
    ctx.lineWidth = width;
    ctx.strokeStyle = color;
    ctx.stroke(path);
  }
  function oval(x: number, y: number, w: number, h: number) {
    const path = new Path2D();
    path.ellipse(x, y, w, h, 0, 0, TAU);
    return path;
  }
  function ramp(x: number, y: number, u: number, v: number, colors: string[]) {
    const g = ctx.createLinearGradient(x, y, u, v);
    colors.forEach((color, i) => g.addColorStop(i / (colors.length - 1), color));
    return g;
  }
  ctx.clearRect(0, 0, WIDTH, TALL);
  ctx.save();
  ctx.translate(AXIS, FLOOR);
  ctx.scale(SCALE, SCALE);
  ctx.lineJoin = "round";
  ctx.lineCap = "round";
  const tilt = Math.min(1, rise / 3.2);
  for (const [x, y, w, h, a] of [
    [-SUN_X * 68 + 62 * s, SUN_Y * 62 * ELEVATION, 83, 23, 0.35],
    [roll, 2, 51, 18, 0.66 - 0.16 * tilt],
    [Math.sign(s) * B * tilt * 0.67, 0, 41 - 21 * tilt, 16 - 5 * tilt, 0.87],
  ]) {
    const g = ctx.createRadialGradient(0, 0, 0, 0, 0, 1);
    g.addColorStop(0, `rgba(42,16,4,${a})`);
    g.addColorStop(0.63, `rgba(46,17,3,${0.8 * a})`);
    g.addColorStop(1, "#35170400");
    ctx.save();
    ctx.translate(x, y);
    ctx.scale(w, h);
    fill(oval(0, 0, 1, 1), g);
    ctx.restore();
  }
  ctx.save();
  ctx.translate(roll - 6, 6);
  ctx.rotate(-0.17 + s);
  const bounce = ctx.createRadialGradient(0, 0, 23, 0, 0, 44);
  bounce.addColorStop(0, "#ffc55c00");
  bounce.addColorStop(0.53, `rgba(255,194,97,${0.36 - 0.14 * tilt})`);
  bounce.addColorStop(1, "#fdd18800");
  ctx.scale(1, ELEVATION);
  fill(oval(0, 0, 44, 44), bounce);
  ctx.restore();
  ctx.translate(roll, -rise * VERTICAL);
  ctx.transform(c, s * VERTICAL, -s, c * VERTICAL, 0, 0);
  const point = (x: number, y: number, z: number) => [x + (s * z * ELEVATION) / VERTICAL, -y + (c * z * ELEVATION) / VERTICAL] as const;
  const circle = (y: number, r: number, front = 0, wet = false) => {
    const pts = [];
    for (let j = 0; j <= 72; j++) {
      const t = (front < 0 ? Math.PI : 0) + (j * (front === 0 ? TAU : Math.PI)) / 72;
      const x = Math.cos(t) * (wet ? WATER : r);
      const z = Math.sin(t) * (wet ? WATER : r);
      pts.push(point(x, wet ? tea.surface(x / 1000, z / 1000) * 1000 : y, z));
    }
    return pts;
  };
  const path = (pts: (readonly [number, number])[]) => {
    const p = new Path2D();
    p.moveTo(...pts[0]);
    for (let i = 1; i < pts.length - 1; i++) {
      const [x, y] = pts[i],
        [u, v] = pts[i + 1];
      p.quadraticCurveTo(x, y, (x + u) / 2, (y + v) / 2);
    }
    p.lineTo(...pts[pts.length - 1]);
    return p;
  };
  const rim = R - 6;
  const glass = path(circle(TOP, rim, -1));
  glass.bezierCurveTo(rim, -TOP + 12, R, -TOP + 8, R, -TOP + 24);
  glass.lineTo(B + 1, -7);
  glass.quadraticCurveTo(B + 1, -2, B, 0);
  for (const p of circle(0, B, 1)) glass.lineTo(...p);
  glass.quadraticCurveTo(-B - 1, -2, -B - 1, -7);
  glass.lineTo(-R, -TOP + 24);
  glass.bezierCurveTo(-R, -TOP + 8, -rim, -TOP + 12, -rim, -TOP);
  glass.closePath();
  const patina = () => {
    ctx.save();
    ctx.globalCompositeOperation = "soft-light";
    ctx.globalAlpha = 0.24;
    ctx.drawImage(texture, -56, -216, 112, 244);
    ctx.restore();
  };
  ctx.save();
  ctx.clip(glass);
  light?.(ctx, tea.angle, roll, rise, false);
  ctx.restore();
  fill(glass, ramp(-R, 0, R, 0, ["#d6b48172", "#62452852", "#e7ca982e", "#96734349", "#fff1c850", "#49352270"]));
  line(glass, "#43271578", 1.6);
  const glint = (front: number, y: number, r: number) => {
    const arc = circle(y, r, front);
    const base = y < TOP / 2;
    const colors = base ? ["#562c1abd", "#f4d39686", "#ac794d5c", "#f2bf7488", "#6039228c"] : ["#d6b17c82", "#77522c85", "#ebcc9d74", "#ffebba98", "#74462772"];
    line(path(arc), ramp(-r, 0, r, 0, colors), base ? 3.3 : 2.9);
    const shine = ctx.createLinearGradient(-r, 0, r, 0);
    for (let i = 0; i <= 24; i++) {
      const u = i / 12 - 1;
      const nx = u * c + s * ELEVATION;
      const nz = front * Math.sqrt(Math.max(0, 1 - u * u));
      const facing = nx * SUN_X + nz * (0.42 - SUN_Y);
      const glint = Math.exp(-((facing - 0.5) ** 2) * 60) + 0.55 * Math.exp(-((facing + 0.55) ** 2) * 35);
      shine.addColorStop(i / 24, `rgba(255,239,194,${Math.min(1, glint * (base ? 0.58 : 0.64) + 0.1 * random(i))})`);
    }
    line(path(arc), shine, base ? 1.45 : 1.65);
  };
  glint(-1, TOP, rim);
  const { ice, drops, film } = tea.liquid;
  function wetGlass(front: boolean) {
    const start = front ? 0 : film.length / 2;
    const wet = [];
    const below = [];
    const crest = [];
    let peak = 0;
    for (let i = start; i <= start + film.length / 2; i++) {
      const f = film[i % film.length];
      const prev = film[(i + film.length - 1) % film.length];
      const next = film[(i + 1) % film.length];
      const h = Math.max(f.surface, (f.height * 2 + prev.height + next.height) * 0.25);
      wet.push(point(f.x * 1000, h * 1000, f.z * 1000));
      const speed = Math.max(0, (prev.speed + 2 * f.speed + next.speed) / 4);
      const rise = Math.min(HEIGHT - f.surface - 0.004, 0.008 * Math.tanh(speed ** 2 / (2 * G * 0.008)));
      peak = Math.max(peak, rise);
      crest.push(point(f.x * 1000, (f.surface + rise) * 1000, f.z * 1000));
      below.push(point(f.x * 1000, f.surface * 1000, f.z * 1000));
    }
    below.reverse();
    const stain = path(wet);
    for (const p of below) stain.lineTo(...p);
    fill(stain, ramp(-WATER, 0, WATER, 0, ["#b1723e81", "#f6c48142", "#ffe7b732", "#bd733e78"]));
    ctx.save();
    ctx.clip(stain);
    line(path(wet), "#ffedbf78", 1.1);
    for (let i = 1; i < wet.length - 1; i++) {
      const [x, y] = wet[i],
        base = below[wet.length - 1 - i][1];
      if (base - y < 2 || y < wet[i - 1][1] || y < wet[i + 1][1]) continue;
      const w = 1.5 + random(i + 9) * 1.65;
      const streak = new Path2D();
      streak.moveTo(x - w * 1.8, y - 9);
      streak.bezierCurveTo(x - w, y - 2, x - w * 1.3, y + 2, x, y + 2);
      streak.bezierCurveTo(x + w * 1.2, y + 2, x + w * 0.6, y - 3, x + w * 1.8, y - 9);
      fill(streak, ramp(x, y - 9, x, y + 2, ["#fed79b00", "#ffedbd88", "#e3a25fac"]));
      line(streak, "#fff7cf87", 0.7);
    }
    ctx.restore();
    if (peak < 0.0001) return;
    const edge = path(crest);
    const wave = new Path2D(edge);
    for (const p of below) wave.lineTo(...p);
    wave.closePath();
    ctx.save();
    ctx.globalAlpha = Math.min(1, peak * 500);
    fill(wave, ramp(-WATER, 0, WATER, 0, ["#ebb677c2", "#ffdfa099", "#fff0bed4", "#eaba7aae"]));
    ctx.clip(wave);
    line(edge, "#fffce1ab", 2.3);
    ctx.restore();
  }
  function splatter(front: boolean) {
    for (const d of drops) {
      if (d.z >= 0 !== front) continue;
      const [x, y] = point(d.x * 1000, d.y * 1000, d.z * 1000);
      const r = d.r * 1000;
      const height = Math.min(12, (d.top - d.y) * 1000);
      const wet = Math.min(1, Math.max(0, (d.y - tea.surface(d.x, d.z)) / d.r));
      const length = d.wall ? Math.max(r, height) : r * (1 + Math.abs(d.vy));
      ctx.save();
      ctx.globalAlpha = wet;
      const drop = new Path2D();
      drop.moveTo(x, y - length);
      drop.bezierCurveTo(x - 0.68 * r, y - length * 0.28, x - 1.13 * r, y - 0.66 * r, x - r, y);
      drop.bezierCurveTo(x - 0.93 * r, y + r * 1.55, x + 0.9 * r, y + r * 1.55, x + r, y);
      drop.bezierCurveTo(x + 1.14 * r, y - 0.62 * r, x + 0.4 * r, y - length * 0.46, x, y - length);
      const milk = ramp(x, y - length, x, y + r, [d.wall ? "#f8db9b00" : "#fff3c9", "#fbe1b5cd", "#ffdb95ed", "#bf703e"]);
      fill(drop, milk);
      fill(oval(x + r * 0.22, y - 0.35 * r, 0.42 * r, 0.57 * r), "#fff8dee6");
      ctx.restore();
    }
  }
  const sample = (x: number, z: number) => tea.surface(x / 1000, z / 1000) * 1000;
  function reflections() {
    for (let row = -5; row <= 5; row++) {
      for (let col = -5; col <= 5; col++) {
        const slot = col + row * 17;
        const x = col * 7 + (random(slot) - 0.5) * 6;
        const z = row * 7 + (random(slot + 347) - 0.5) * 6;
        if (x * x + z * z > WATER ** 2) continue;
        const dx = (sample(x + 3, z) - sample(x - 3, z)) / 6,
          dz = (sample(x, z + 3) - sample(x, z - 3)) / 6;
        const slope = 0.65 * dx - 0.76 * dz;
        const shine = Math.exp(-((slope - 0.185) ** 2) * 140) * Math.min(1, Math.abs(dx + dz) * 8);
        const tint = Math.min(0.39, Math.abs(slope) * 0.7 + shine * 0.15);
        const [a, b] = point(x, sample(x, z), z);
        ctx.save();
        ctx.translate(a, b);
        ctx.rotate(-Math.atan(dx));
        ctx.scale(1, 0.52);
        const light = ctx.createRadialGradient(0, 0, 0, 0, 0, 10);
        light.addColorStop(0, slope > 0 ? `rgba(255,253,220,${tint})` : `rgba(113,55,18,${tint})`);
        light.addColorStop(1, "#f8d17700");
        fill(oval(0, 0, 10, 10), light);
        if (shine > 0.34) {
          ctx.globalAlpha = shine * 0.83;
          fill(oval(0, 0, random(col + row * 17) * 4 + 0.4, 0.92), "#fffee0");
        }
        ctx.restore();
      }
    }
  }
  const surface = path(circle(LEVEL * 1000, 0, 0, true));
  const drink = path(circle(LEVEL * 1000, 0, -1, true));
  for (const p of circle(5, B - 2, 1)) drink.lineTo(...p);
  drink.closePath();
  ctx.save();
  ctx.clip(glass);
  wetGlass(false);
  splatter(false);
  ctx.save();
  ctx.clip(drink);
  fill(drink, ramp(-R, 0, R, 0, ["#71402b", "#ac7451", "#d4a67b", "#e8c79e", "#f1d8b5", "#e6c299", "#c38955", "#81482d"]));
  fill(drink, ramp(0, -125, 0, 9, ["#8f481899", "#ffecc33d", "#ffedc110", "#ac653633", "#522916b3"]));
  for (let i = 0; i < 30; i++) {
    const x = random(i + 113) * 80 - 40;
    const y = -random(i + 162) * 96 - 8;
    const r = 6 + 14 * random(i + 39);
    const light = ctx.createRadialGradient(x, y, 0, x, y, r);
    light.addColorStop(0, i % 3 ? "#fff3cd47" : "#96471752");
    light.addColorStop(1, "#ffeabd00");
    fill(oval(x, y, r, r), light);
  }
  for (const pearl of [...tea.pearls].sort((a, b) => a.z - b.z)) {
    const { x, y, z } = pearl;
    const depth = Math.sqrt(Math.max(0, radius(y) ** 2 - x * x)) - z - PEARL;
    if (depth > 0.019) continue;
    const [px, py] = point(x * 1000, y * 1000, z * 1000);
    const r = PEARL * 1000;
    ctx.globalAlpha = Math.exp(-Math.max(depth - 0.0016, 0) * 170);
    const bead = ctx.createRadialGradient(px, py + 1, 0.3, px, py, r * 1.18);
    bead.addColorStop(0, "#1d1313");
    bead.addColorStop(0.59, "#28191a");
    bead.addColorStop(0.79, "#492927");
    bead.addColorStop(1, "#7a402300");
    fill(oval(px, py, r * 1.2, r * 1.35), bead);
    fill(oval(px + 1.8, py - 2.5, 1.7, 1.05), "#fce1bd24");
  }
  ctx.globalAlpha = 1;
  ctx.restore();
  fill(surface, ramp(-42, 0, 40, 0, ["#bf804a", "#f8deb5", "#e6b478", "#f9d399", "#b67437"]));
  ctx.save();
  ctx.clip(surface);
  reflections();
  ctx.restore();
  line(surface, "#9b562c57", 2.5);
  line(surface, ramp(-WATER, 0, WATER, 0, ["#ffeec8a6", "#ffeaba51", "#ffefd49d", "#eab8777a"]), 1.4);
  for (let i = 0; i < 72; i++) {
    const u = random(i + 75) * TAU;
    const x = Math.cos(u) * (37 + random(i) * 3);
    const [a, b] = point(x, sample(x, Math.sin(u) * 39), Math.sin(u) * 39);
    const r = 0.3 + random(i + 8) * 1.15;
    fill(oval(a, b, r, r * 0.74), i % 3 ? "#ffe6b1c2" : "#ae592f82");
  }
  const nearWall = path(circle(0, 0, 1, true));
  nearWall.lineTo(-R, -TOP - 8);
  nearWall.lineTo(R, -TOP - 8);
  for (const piece of [...ice].sort((a, b) => a.z - b.z)) {
    const r = piece.r * 1000;
    const [a, b] = point(piece.x * 1000, piece.y * 1000, piece.z * 1000);
    ctx.save();
    ctx.clip(nearWall);
    const water = sample(piece.x * 1000, piece.z * 1000);
    ctx.globalAlpha = Math.min(1, Math.max(0.15, 1 - (water - piece.y * 1000) * 0.105));
    ctx.save();
    ctx.clip(surface);
    const base = point(piece.x * 1000, water, piece.z * 1000);
    fill(oval(base[0], base[1] + 2, r * 1.15, r * 0.55), "#95491946");
    ctx.restore();
    ctx.translate(a, b);
    ctx.rotate(-piece.tilt + piece.z * 10);
    const submerged = Math.max(-r * 0.42, Math.min(0.48 * r, (piece.y * 1000 - water) * VERTICAL));
    const cube = new Path2D();
    cube.moveTo(-r * 0.93, -r * 0.07);
    cube.quadraticCurveTo(-r * 0.78, -r * 0.59, -r * 0.51, -r * 0.62);
    cube.lineTo(r * 0.27, -r * 0.69);
    cube.quadraticCurveTo(r * 0.57, -r * 0.71, r * 0.86, -r * 0.19);
    cube.quadraticCurveTo(r * 1.08, r * 0.26, r * 0.63, r * 0.49);
    cube.quadraticCurveTo(-r * 1.06, r * 0.65, -r * 0.93, -r * 0.07);
    fill(cube, ramp(0, -r * 0.7, 0, r * 0.64, ["#fff7d4b0", "#f9edd2c7", "#c98e5a7b", "#c37b3d23"]));
    ctx.clip(cube);
    fill(
      path([
        [-r, 0],
        [-r * 0.2, -r * 0.23],
        [r * 0.5, -r * 0.8],
        [r, -r * 0.12],
        [r * 0.2, r * 0.18],
      ]),
      "#fdf1d080",
    );
    fill(
      path([
        [r * 0.19, r * 0.13],
        [r, -r * 0.23],
        [r * 0.68, r * 0.55],
        [r * 0.36, r * 0.64],
      ]),
      "#b67c4543",
    );
    const pool = new Path2D();
    pool.moveTo(-r, submerged);
    pool.quadraticCurveTo(0, submerged + 0.38 * r, r, submerged - 1);
    line(pool, "#fff1be78", 1.2);
    line(cube, ramp(0, -r, 0, 0.45 * r, ["#fff6d6d4", "#fffbe479", "#77381516"]), 1.35);
    ctx.restore();
  }
  ctx.restore();
  const strawX = (y: number) => 4 + (y - 101) * 0.252;
  let dry = LEVEL * 1000;
  for (let i = 0; i < 4; i++) dry = tea.surface(strawX(dry) / 1000) * 1000;
  ctx.save();
  ctx.translate(strawX(dry), -dry);
  ctx.rotate(Math.atan(0.252));
  const length = (208 - dry) * Math.hypot(1, 0.252);
  const stem = new Path2D();
  stem.rect(-5.7, -length, 11.4, length);
  const bronze = ramp(-5.7, 0, 5.7, 0, ["#5e4229", "#977141", "#bb8d54", "#916635", "#d4aa6a", "#e5c887", "#ae7c48", "#654426"]);
  const reflection = new Path2D();
  reflection.rect(-5.7, 0, 11.4, 28);
  fill(reflection, ramp(0, 0, 0, 28, ["#7b421a80", "#8d4b1600"]));
  fill(oval(0, 0, 8, 3.5), "#9158345c");
  line(oval(0, 0, 7, 2.9), "#ffeed085", 0.9);
  fill(stem, bronze);
  fill(stem, ramp(0, -length, 0, 0, ["#fff0c325", "#59311455", "#fff9e121", "#57240673"]));
  fill(oval(0, -length, 5.8, 2.4), "#d5ab69");
  fill(oval(0, -length, 4.65, 1.7), "#48301f");
  ctx.clip(stem);
  ctx.translate(0, -80);
  patina();
  ctx.restore();
  ctx.save();
  ctx.clip(glass);
  light?.(ctx, tea.angle, roll, rise, true);
  wetGlass(true);
  splatter(true);
  for (let i = 0; i < 142; i++) {
    const x = 2 * random(i) - 1;
    const y = random(i + 666) * 137;
    const r = radius(y / 1000) * 1000;
    const [a, b] = point(x * r, y, Math.sqrt(1 - x * x) * r);
    const size = 0.12 + random(i + 777) ** 6 * 1.15;
    fill(oval(a, b, size, size * 1.23), "#571e0b29");
    fill(oval(a + 0.32, b + 0.4, size * 0.7, size * 0.56), "#fff7d950");
  }
  for (const [f, w, color] of [
    [-0.94, 1.3, "#ffe4b78f"],
    [-0.81, 3.5, "#fff5cc56"],
    [-0.67, 0.85, "#ffefb74d"],
    [0.47, 1, "#fff2c943"],
    [0.75, 4.2, "#ffe3b660"],
    [0.91, 1.2, "#ffeab370"],
  ] as const) {
    const ray = new Path2D();
    ray.moveTo(f * B, 6);
    ray.lineTo(f * R - w, -TOP + 22);
    ray.quadraticCurveTo(f * R - w, -TOP + 14, f * rim, -TOP + 8);
    ray.quadraticCurveTo(f * R + w, -TOP + 15, f * R + w, -TOP + 22);
    ray.closePath();
    fill(ray, ramp(0, -TOP, 0, 6, [color, "#ffefd218", color, "#fffae207", color, "#ffefcb15"]));
  }
  for (let i = 0; i < 23; i++) {
    const h = random(i + 224) * 113 + 8;
    const x = radius(h / 1000) * 1000 * (i % 3 ? 0.76 : -0.84) + random(i + 561) * 6 - 3;
    const l = random(i + 871) ** 4 * 9 + 0.5;
    line(
      path([
        [x, -h],
        [x * 1.004, -h - l],
      ]),
      "#fff5c94c",
      random(i + 923) * 1.7 + 0.3,
    );
  }
  line(path(circle(4, B - 2, 1)), "#46241295", 3);
  glint(1, 1, B - 1);
  patina();
  ctx.restore();
  glint(1, TOP, rim);

  ctx.restore();
}

export function boba(room: HTMLElement, scene: HTMLElement, photo: HTMLImageElement) {
  const canvas = document.createElement("canvas");
  const button = document.createElement("button");
  const tea = new Tea();
  const reduce = matchMedia("(prefers-reduced-motion: reduce)");
  const size = 3;
  canvas.width = WIDTH * size;
  canvas.height = TALL * size;
  const position = (el: HTMLElement, x: number, y: number, w: number, h: number) => {
    Object.assign(el.style, { left: x / 12.8 + "%", top: y / 7.2 + "%", width: w / 12.8 + "%", height: h / 7.2 + "%" });
  };
  position(canvas, X - AXIS, Y - FLOOR, WIDTH, TALL);
  position(button, X - 36, Y - 139, 72, 154);
  canvas.setAttribute("aria-hidden", "true");
  button.className = "boba";
  button.setAttribute("aria-label", "摇一摇珍珠奶茶");
  button.title = "拖动或轻点，摇一摇珍珠奶茶";
  room.append(canvas);
  scene.append(button);
  const ctx = canvas.getContext("2d")!;
  ctx.scale(size, size);
  const texture = grain();
  let light: ReturnType<typeof optics> | undefined;
  photo.addEventListener("load", () => {
    light = optics(photo);
    paint(ctx, tea, texture, light);
  });
  let frame = 0,
    last = 0,
    elapsed = 0,
    quiet = 0;
  let hold: number | null = null;
  let pointer: number | null = null,
    start = 0,
    distance = 0;
  function animate(now: number) {
    elapsed += Math.min(0.05, Math.max(0, (now - last) / 1000));
    last = now;
    while (elapsed >= DT) {
      tea.step(hold);
      elapsed -= DT;
      quiet += DT;
    }
    paint(ctx, tea, texture, light);
    frame = quiet < 3 || tea.liquid.drops.length ? requestAnimationFrame(animate) : 0;
  }
  function wake() {
    quiet = 0;
    if (frame) return;
    last = performance.now();
    frame = requestAnimationFrame(animate);
  }
  function tap() {
    tea.tap(reduce.matches);
    wake();
  }
  button.onpointerdown = (e) => {
    if (e.button || !e.isPrimary || button.disabled) return;
    if (pointer !== null) return;
    pointer = e.pointerId;
    button.setPointerCapture(pointer);
    start = e.clientX;
    distance = 0;
    hold = tea.angle;
    wake();
  };
  button.onpointermove = (e) => {
    if (pointer !== e.pointerId) return;
    const dx = ((e.clientX - start) * 1280) / scene.getBoundingClientRect().width;
    distance = Math.max(distance, Math.abs(dx));
    hold = Math.atan2(dx, 260);
    wake();
  };
  button.onlostpointercapture = (e) => {
    if (pointer !== e.pointerId) return;
    pointer = null;
    hold = null;
    wake();
  };
  button.onclick = (e) => {
    if (!button.disabled && (e.detail === 0 || distance < 4)) tap();
  };
  return (busy: boolean) => {
    button.disabled = busy;
    if (busy && pointer !== null) {
      hold = null;
      pointer = null;
      wake();
    }
  };
}
