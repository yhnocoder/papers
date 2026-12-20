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

export type BookStyle = "broadsheet";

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

const BROADSHEET_HEIGHT: Record<Frame, number> = { 1512: 946, 1880: 945 };
const BROADSHEET_SPACING = { top: 20, head: 24, headGap: 16, bottom: 22 };

function assemble(width: number, height: number, margin: number, gutter: number, gap: number, spacing: { top: number; head: number; headGap: number; bottom: number }): BookGeometry {
  const column = (width - 2 * margin - gutter - 2 * gap) / 4;
  return { width, height, margin, gutter, column, gap, ...spacing, body: height - spacing.top - spacing.head - spacing.headGap - spacing.bottom, page: 2 * column + gap };
}

export function bookGeometry(frame: Frame): BookGeometry {
  const width = Math.min(frame, MAX_SHEET);
  const pad = Math.max(MIN_PAD, frame * PAD_SHARE);
  const { gap } = geometry(width - 2 * pad);
  return assemble(width, BROADSHEET_HEIGHT[frame], pad, gap, gap, BROADSHEET_SPACING);
}
