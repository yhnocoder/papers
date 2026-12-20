import { esc } from "@papers/press/html";
import type { Atom, FigureSpec, StorySpec } from "./spec.ts";

const MAX_SCALE = 0.62;
const FIG_MAX_H = 360;
const FIG_MINOR_H = 270;
const INTERESTED_FIG_H = 260;
const FRONT_INTERESTED_FIG_H = 320;
export const FIG_FILL = 0.85;

export function figureCap(spec: Pick<StorySpec, "tier" | "role">, rank: number): number {
  if (spec.tier === "interested") return spec.role === "lead" ? FRONT_INTERESTED_FIG_H : INTERESTED_FIG_H;
  return rank === 0 ? FIG_MAX_H : FIG_MINOR_H;
}

export function naturalWidth(f: FigureSpec, cap: number): number {
  return Math.min(f.width * MAX_SCALE, cap * (f.width / f.height));
}

export function figureMarkup(id: string, f: FigureSpec, w: number, label = "", pad = 0): string {
  const width = Math.round(w);
  const h = Math.round(w / (f.width / f.height));
  return `<figure class="fig" style="width:${width + pad}px"><button type="button" class="plate" data-zoom="${esc(id)}" data-file="${esc(f.file)}" aria-label="放大图片" style="width:${width + pad}px;height:${h + pad}px"><img src="${esc(f.src)}" alt="${esc(f.alt)}" width="${f.width}" height="${f.height}" style="width:${width}px;height:${h}px" loading="lazy" decoding="async"></button><figcaption>${label}${f.caption}</figcaption></figure>`;
}

export function headMarkup(spec: Pick<StorySpec, "tier" | "role" | "head">, span: number): string {
  return `<header class="st-head ${headSize(spec.tier, span, spec.role)}">${spec.head.kicker}<h2>${spec.head.title}</h2>${spec.head.en}${spec.head.by}</header>`;
}

export function blockStarts(atoms: readonly Atom[]): number[] {
  return [0, ...atoms.flatMap((a, i) => (i > 0 && (a.kind === "h" || (a.first && a.kind === "p")) ? [i] : [])), atoms.length].filter((v, i, all) => all.indexOf(v) === i);
}

export function headSize(tier: StorySpec["tier"], span: number, role: StorySpec["role"]): string {
  if (role === "lead") return ["", "h-m", "h-l", "h-xl", "h-xxl"][span]!;
  if (tier === "featured") return ["", "h-m", "h-l", "h-l", "h-xl"][span]!;
  return ["", "h-s", "h-m", "h-m", "h-l"][span]!;
}

export function atomsHTML(atoms: readonly Atom[], inserts: ReadonlyMap<number, string>): string {
  let out = "";
  let open: { kind: Atom["kind"]; block: number } | null = null;
  const close = () => {
    if (!open) return;
    out += open.kind === "li" ? "</li></ul>" : open.kind === "eq" ? "</div>" : "</p>";
    open = null;
  };
  atoms.forEach((atom, i) => {
    if (inserts.has(i)) {
      close();
      out += inserts.get(i);
    }
    if (atom.kind === "h") {
      close();
      out += `<h4${atom.long ? ' class="long"' : ""}>${atom.html}</h4>`;
      return;
    }
    const current = open as { kind: Atom["kind"]; block: number } | null;
    if (current && current.block === atom.block) {
      out += atom.html;
      return;
    }
    if (atom.kind === "li" && current?.kind === "li") {
      out += `</li><li>${atom.html}`;
      current.block = atom.block;
      return;
    }
    close();
    if (atom.kind === "eq") out += `<div class="eq">${atom.html}`;
    else if (atom.kind === "li") out += `<ul><li${atom.first ? "" : ' class="cont"'}>${atom.html}`;
    else {
      const classes = [atom.first ? "" : "cont", atom.lead && atom.first ? "lead-p" : ""].filter(Boolean).join(" ");
      out += `<p${classes ? ` class="${classes}"` : ""}>${atom.html}`;
    }
    open = { kind: atom.kind, block: atom.block };
  });
  close();
  if (inserts.has(atoms.length)) out += inserts.get(atoms.length);
  return out;
}

export function continued(block: Element): void {
  block.classList.add("cont");
  block.classList.remove("lead-p");
}

