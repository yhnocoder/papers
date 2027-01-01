export const PAGE = 728;
export const HEIGHT_PX = 920;
export const SUN_X = 0.54;
export const SUN_Y = 0.82;

export const books = [
  [187, 529, 326, 528, 289, 633, 120, 631],
  [345, 564, 495, 559, 508, 680, 315, 687],
  [510, 523, 659, 518, 701, 628, 529, 637],
  [722, 558, 871, 560, 922, 677, 733, 677],
  [890, 535, 1036, 532, 1118, 645, 947, 651],
];

export function smooth(t: number) {
  const x = Math.min(1, Math.max(0, t));
  return x * x * x * (10 + x * (6 * x - 15));
}

export function plane([x0, y0, x1, y1, x2, y2, x3, y3]: number[]) {
  const dx = x0 - x1 + x2 - x3,
    dy = y0 - y1 + y2 - y3;
  const a = x1 - x2,
    b = x3 - x2,
    c = y1 - y2,
    d = y3 - y2;
  const g = (dx * d - dy * b) / (a * d - b * c),
    h = (a * dy - c * dx) / (a * d - b * c);
  return [x1 * (1 + g) - x0, y1 * (1 + g) - y0, g, x3 * (1 + h) - x0, y3 * (1 + h) - y0, h, x0, y0, 1];
}

export function projection(
  index: number,
  rect: { left: number; top: number; width: number; height: number },
  width: number,
  height: number,
  k: number,
  progress: number,
  opening = 0,
) {
  const points = books[index].map((p, i) => (i % 2 ? rect.top + (p * rect.height) / 720 : rect.left + (p * rect.width) / 1280));
  const [a, b, g, c, d, h, x, y] = plane(points);
  const t = smooth(progress);
  const cx = width / 2,
    cy = height / 2 - 12;
  const scale = Math.hypot(a - g * x, b - g * y) / PAGE;
  const narrow = Math.max(smooth((1.45 - k / scale) / 0.45), smooth((1 - width / height) / 0.4));
  const framing = Math.max(progress / 0.3, opening / (Math.PI * 0.74));
  const center = t + (smooth(framing) - t) * narrow;
  const zoom = scale * (k / scale) ** center * (1 - 0.26 * (center - t));
  const tilt = Math.acos(Math.min(1, Math.max(0, (d - h * y) / (scale * HEIGHT_PX * (1 + h * 0.5) ** 2)))) * (1 - t);
  const mix = (u: number, v: number) => u + (v - u) * t;
  const spineX = cx + ((x + c * 0.5) / (1 + h * 0.5) - cx) * (1 - center);
  const spineY = mix((y + d * 0.5) / (1 + h * 0.5), cy) - height * 0.11 * Math.sin(Math.PI * t);
  const q = (1 - t) / (1 + h * 0.5);
  const gx = (g * q) / PAGE,
    gy = (h * q) / HEIGHT_PX;
  const sx = (a - (g * (x + c * 0.5)) / (1 + h * 0.5)) / (scale * PAGE * (1 + h * 0.5));
  const sy = (b - (g * (y + d * 0.5)) / (1 + h * 0.5)) / (scale * PAGE * (1 + h * 0.5));
  const tx = (c - h * x) / (scale * HEIGHT_PX * (1 + h * 0.5) ** 2);
  const ty = (d - h * y) / (scale * HEIGHT_PX * (1 + h * 0.5) ** 2);
  const ax = zoom * mix(sx, 1) + gx * spineX,
    ay = zoom * mix(sy, 0) + gx * spineY;
  const bx = zoom * mix(tx, 0) + gy * spineX,
    by = zoom * (Math.cos(tilt) + (ty - Math.min(ty, 1)) * (1 - t)) + gy * spineY;
  const gz = (-zoom * Math.cos(tilt)) / (2.6 * Math.max(width, height));
  const zx = cx * gz,
    zy = cy * gz - zoom * Math.sin(tilt);
  return [
    ax,
    ay,
    0,
    gx,
    bx,
    by,
    0,
    gy,
    zx,
    zy,
    1,
    gz,
    spineX - PAGE * ax - HEIGHT_PX * 0.5 * bx,
    spineY - PAGE * ay - HEIGHT_PX * 0.5 * by,
    0,
    1 - PAGE * gx - HEIGHT_PX * 0.5 * gy,
  ];
}
