import { geometry } from "@papers/press/engine";
export const FRAMES = [1512, 1880] as const;
export const FRAME_SWITCH = 1680;
export const MAX_ZOOM = 1.12;
export const MAX_SHEET = 1680;
const PAD_SHARE = 0.03;
const MIN_PAD = 40;

export type Frame = (typeof FRAMES)[number];

export function frameFor(width: number): Frame {
  return width < FRAME_SWITCH ? FRAMES[0] : FRAMES[1];
}

export function setFrame(root: HTMLElement, frame: Frame): void {
  root.style.setProperty("--frame", `${frame}px`);
  root.style.setProperty("--pad", `${Math.max(MIN_PAD, frame * PAD_SHARE)}px`);
}

export type BookStyle = "broadsheet" | "magazine";

export interface BookGeometry {
  width: number;
  height: number;
  margin: number;
  gutter: number;
  column: number;
  gap: number;
  top: number;
  head: number;
  headGap: number;
  bottom: number;
  body: number;
  page: number;
}

const SHEET_HEIGHT: Record<Frame, number> = { 1512: 820, 1880: 880 };
const BOOK_SPACING: Record<BookStyle, { top: number; head: number; headGap: number; bottom: number }> = {
  broadsheet: { top: 20, head: 24, headGap: 16, bottom: 22 },
  magazine: { top: 26, head: 26, headGap: 22, bottom: 30 },
};
const MAGAZINE_MARGINS: Record<Frame, { margin: number; gutter: number; gap: number }> = {
  1512: { margin: 56, gutter: 96, gap: 40 },
  1880: { margin: 62, gutter: 108, gap: 44 },
};

export function bookGeometry(style: BookStyle, frame: Frame): BookGeometry {
  const width = Math.min(frame, MAX_SHEET);
  const height = SHEET_HEIGHT[frame];
  const pad = Math.max(MIN_PAD, frame * PAD_SHARE);
  const rows = width - 2 * pad;
  const { margin, gutter, gap } = style === "broadsheet" ? { margin: pad, gutter: geometry(rows).gap, gap: geometry(rows).gap } : MAGAZINE_MARGINS[frame];
  const column = (width - 2 * margin - gutter - 2 * gap) / 4;
  const spacing = BOOK_SPACING[style];
  return { width, height, margin, gutter, column, gap, ...spacing, body: height - spacing.top - spacing.head - spacing.headGap - spacing.bottom, page: 2 * column + gap };
}
