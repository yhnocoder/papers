const palettes = [
  ["#e7c8ab", "#4d382e", "#b5331c"],
  ["#d5dacc", "#254e49", "#c94725"],
  ["#cddbe0", "#213e55", "#cb5630"],
  ["#e2d7ac", "#4a492a", "#ad3e22"],
  ["#d6d7df", "#373e65", "#b84f34"],
] as const;

function art(pattern: number, phase: number) {
  const repeat = (n: number, draw: (i: number) => string) => Array.from({ length: n }, (_, i) => draw(i)).join("");
  const disk = (x: number, y: number, r: number) => `<circle cx="${x}" cy="${y}" r="${r}" stroke="none" fill="var(--spot)"/>`;
  switch (pattern) {
    case 0:
      return disk(30 + 5 * Math.sin(phase), 43, 32) + repeat(15, (i) => {
        const t = i / 14;
        return `<ellipse rx="23" ry="42" transform="translate(${39 + 31*t} ${46 + 17*t}) rotate(${(phase*.2 - .75 + t*1.42)*180/Math.PI})"/>`;
      });
    case 1:
      return disk(67, 28 + 5 * Math.cos(phase), 20) + repeat(15, (i) =>
        `<path d="M-7 64l31 -24v-18l38 -31" transform="translate(${i * 3.65} ${i * 2.65})"/>`) + disk(18, 76, 5);
    case 2:
      return disk(60, 40, 31) + repeat(27, (i) => {
        const x = 7 + 3.3 * i;
        const y = 50 + 12 * Math.sin(x / 6 + phase);
        const h = 15 + 9 * Math.cos(x / 5) + 8 * Math.sin(x / 2);
        return `<path stroke-width="1.8" d="M${x} ${y-h}V${y+h}"/>`;
      });
    case 3:
      return repeat(12, (i) => `<g transform="translate(50 50) rotate(${phase*180/Math.PI + i*30})">` +
        [41, 45, 49].map((r) => `<path d="M${r} 0Q${r*.6} ${r*.34} 0 0"/>`).join("") + "</g>") + disk(50, 50, 16);
    default:
      return disk(48, 44, 22) + repeat(19, (i) => {
        const t = i / 18;
        return `<path d="M-4 ${68+t*40}C42 ${-86+t*141} ${46+phase*4} ${154+t*48} 115 ${7+t*39}"/>`;
      });
  }
}

export function cover(date: string): string {
  const seed = Number(date.replaceAll("-", ""));
  const pattern = seed % palettes.length;
  const [stock, ink, spot] = palettes[pattern]!;
  const phase = Math.floor(seed / palettes.length) % 13 * .18;
  return `<div class="cover" style="color:${ink};--spot:${spot}">
    <h1>Papers</h1><time datetime="${date}">${date.slice(5).replace("-", " / ")}</time>
    <svg aria-hidden="true" viewBox="0 0 100 100" preserveAspectRatio="none" stroke="currentColor" fill="none" stroke-width="1.25" style="background:${stock}">${art(pattern, phase)}</svg>
  </div>`;
}
