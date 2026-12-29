const palettes = [
  ["#e7c8ab", "#4d382e", "#b5331c"],
  ["#d5dacc", "#254e49", "#c94725"],
  ["#cddbe0", "#213e55", "#cb5630"],
  ["#e2d7ac", "#4a492a", "#ad3e22"],
  ["#d6d7df", "#373e65", "#b84f34"],
  ["#eadfbf", "#503350", "#c45531"],
  ["#c6dcd5", "#174353", "#d25d39"],
  ["#d1dbdf", "#193e55", "#e38f34"],
  ["#e5d7c8", "#5a3148", "#b54d25"],
  ["#e1d9b7", "#224a4b", "#d25039"],
  ["#d0dcca", "#284837", "#a8442c"],
  ["#d6d7e2", "#303951", "#d46024"],
  ["#efd3bb", "#763935", "#17616c"],
  ["#d3d7c6", "#233a41", "#e57942"],
  ["#dbced7", "#493349", "#b24d27"],
  ["#efce9d", "#392b3e", "#bd4629"],
  ["#c5d4e0", "#2b3d67", "#d45134"],
  ["#dbe0c7", "#254e43", "#be5422"],
  ["#e6d5ba", "#273958", "#c15432"],
  ["#d3ddd6", "#343253", "#c53e2d"],
] as const;

function art(pattern: number, phase: number) {
  const repeat = (n: number, draw: (i: number) => string) => Array.from({ length: n }, (_, i) => draw(i)).join("");
  const ink = "currentColor", spot = "var(--spot)";
  const solid = (d: string, fill = ink) => `<path d="${d}" fill="${fill}" stroke="none"/>`;
  const disk = (x: number, y: number, r: number, fill = spot) => `<circle cx="${x}" cy="${y}" r="${r}" stroke="none" fill="${fill}"/>`;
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
    case 4:
      return disk(48, 44, 22) + repeat(19, (i) => {
        const t = i / 18;
        return `<path d="M-4 ${68+t*40}C42 ${-86+t*141} ${46+phase*4} ${154+t*48} 115 ${7+t*39}"/>`;
      });
    case 5:
      return disk(49 + 6 * Math.sin(phase), 86, 22) + repeat(9, (i) => {
        const r = 47 - i * 4.4;
        return `<path stroke-width="2.4" d="M${50-r} 100V52a${r} ${r} 0 0 1 ${2*r} 0V100"/>`;
      });
    case 6:
      return repeat(15, (j) => repeat(15, (i) => {
        const x = i * 7 + 1, y = j * 7 + 1;
        const r = Math.hypot(x - 34, y - 57);
        const size = 1.96 + 1.45 * Math.cos(r * .17 - phase);
        return disk(x, y, size, Math.hypot(x - 63, y - 39) < 31 ? spot : ink);
      }));
    case 7:
      return disk(32 + phase * 4, 31, 22) + repeat(10, (i) => {
        const x = i * 11 - 10, y = 88 - i * 8;
        return `<path d="M${x} ${y}h11V100h-11Z" fill="currentColor" stroke="none"/>` +
          repeat(3, (j) => `<path d="M${x + j * 3 + .5} ${y}l-30 12" stroke-width=".9"/>`);
      });
    case 8:
      return repeat(240, (i) => {
        const t = Math.sqrt(i / 240), angle = i * 2.39996323 + phase;
        return disk(50 + 48 * t * Math.cos(angle), 50 + 48 * t * Math.sin(angle), .6 + 1.64 * t, i < 54 ? spot : ink);
      });
    case 9:
      return repeat(16, (i) => {
        const x = i % 4, y = Math.floor(i / 4);
        const turn = (x * y + y + Math.round(phase * 3)) % 2;
        return `<g transform="translate(${12.5+x*25} ${12.5+y*25}) rotate(${turn*90})">
          <path stroke-width="7" d="M-12.5 0A12.5 12.5 0 0 0 0 -12.5M12.5 0A12.5 12.5 0 0 0 0 12.5"/>
          ${(i + y) % 3 === 0 ? disk(0, 0, 4.5) : ""}</g>`;
      });
    case 10:
      return repeat(17, (i) => {
        const points = repeat(112, (j) => {
          const a = j * Math.PI / 56;
          const r = (8 + i * 3.4) * (1 + .14 * Math.cos(3*a + phase) + .07 * Math.cos(5*a + i*.08));
          return `${j ? "L" : "M"}${41+i*.55+r*Math.cos(a)} ${54+r*Math.sin(a)}`;
        });
        return `<path d="${points}Z" stroke="${i < 4 ? spot : ink}" stroke-width="${i % 5 ? .8 : 2}"/>`;
      });
    case 11:
      return `<g transform="translate(50 51) rotate(${-36+phase*9})">
        ${repeat(5, (i) => `<ellipse rx="${38*Math.cos(i*Math.PI/10)}" ry="38"/>`)}
        ${repeat(9, (i) => {
          const a = (i-4)*Math.PI/10, x = 38*Math.cos(a);
          return `<path d="M${-x} ${38*Math.sin(a)}h${2*x}"/>`;
        })}
        <ellipse rx="63" ry="13" stroke-width="2.3"/>
        ${disk(44, -9, 8)}</g>`;
    case 12:
      return repeat(16, (i) => {
        const side = 97 * Math.pow(.9, i);
        return `<rect x="${-side/2}" y="${-side/2}" width="${side}" height="${side}" transform="translate(50 50) rotate(${i*6+phase*12})"/>`;
      }) + disk(50, 50, 7);
    case 13:
      return disk(70 - 9 * phase, 29, 21) +
        solid("M-1 86L27 31L53 73L74 48L101 85V101H-1Z") +
        repeat(10, (i) => `<path stroke="${spot}" stroke-width="1.8" d="M${10+i*5} 101l24 -40 25 40"/>`);
    case 14:
      return repeat(6, (i) => `<path stroke="${spot}" stroke-width="10" d="M0 ${i*18+5}H100"/>`) +
        repeat(6, (i) => repeat(3, (j) => `<path stroke-width="2.6" d="M${i*18+1.4+j*3.6} 0V100"/>`)) +
        repeat(36, (i) => (i + Math.floor(i/6) + Math.round(phase)) % 2 ?
          `<path stroke="${spot}" stroke-width="10" d="M${i%6*18-1} ${Math.floor(i/6)*18+5}h12"/>` : "");
    case 15:
      return repeat(9, (i) => {
        const x = 18 + i%3*32, y = 18 + Math.floor(i/3)*32;
        const bend = Math.cos(i * .73 + phase) * 18;
        return disk(x,y,13.5,ink) +
          `<path fill="${spot}" stroke="none" d="M${x} ${y-13.5}a13.5 13.5 0 0 1 0 27c${bend} 0 ${bend} -27 0 -27"/>`;
      });
    case 16:
      return disk(50, 50, 23 + 6*Math.sin(phase)) +
        repeat(4, (i) => `<g transform="rotate(${i*90} 50 50)">` +
          repeat(25, (j) => `<path stroke-width=".7" d="M0 ${j*4}L${96-j*4} 0"/>`) + "</g>");
    case 17:
      return `<g transform="translate(50 50) rotate(${18+phase*8})">
        <path stroke-width="2" d="M0 -45V64"/>
        ${repeat(10, (i) => {
          const w = (21 + 15 * Math.sin(i*.31)) * (i%2 ? 1 : -1);
          return solid(`M0 ${i*8-29}q0 -14 ${w} -21q0 15 ${-w} 21`, i%2 ? ink : spot);
        })}</g>`;
    case 18:
      return repeat(5, (j) => repeat(5, (i) => {
        const x = 50 + (i-j)*12, y = 35 + (i+j)*7;
        const h = 22 + 12 * Math.sin(i*1.3 + phase) + 10 * Math.cos(j*1.4);
        return `<g transform="translate(${x} ${y-h})" stroke-width=".8">
          <path fill="var(--paper)" d="M0 -7l12 7 -12 7 -12 -7Z"/>
          <path fill="${ink}" d="M-12 0l12 7v${h}l-12 -7Z"/>
          <path fill="${spot}" d="M12 0l-12 7v${h}l12 -7Z"/></g>`;
      }));
    default:
      return repeat(32, (i) => {
        const a = i * Math.PI / 16, r = 33 + 12*Math.sin(a*3 + phase);
        return `<g transform="translate(50 50) rotate(${11.25*i})">` +
          solid(`M15 0L${r} -3L${r+6} 1Z`, i%4 ? ink : spot) + "</g>";
      }) + disk(50,50,10);
  }
}

export function cover(date: string): string {
  const day = (Date.parse(date) - Date.UTC(2026, 11, 10)) / 86400000;
  const n = palettes.length;
  const cycle = Math.floor(day / n);
  const pattern = day - cycle * n;
  const [stock, ink, spot] = palettes[((pattern + cycle * 7) % n + n) % n]!;
  const phase = Math.floor(Number(date.replaceAll("-", "")) / 5) % 13 * .18;
  return `<div class="cover" style="color:${ink};--spot:${spot}">
    <h1>Papers</h1><time datetime="${date}">${date.slice(5).replace("-", " / ")}</time>
    <svg aria-hidden="true" viewBox="0 0 100 100" preserveAspectRatio="none" stroke="currentColor" fill="none" stroke-width="1.25" style="background:${stock};--paper:${stock}">${art(pattern, phase)}</svg>
  </div>`;
}
