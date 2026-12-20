import type { BookStyle } from "../frame.ts";

export type ShownTier = "featured" | "interested" | "related";

export interface Atom {
  kind: "h" | "p" | "li" | "eq";
  block: number;
  first: boolean;
  lead: boolean;
  long: boolean;
  html: string;
  length: number;
}

export interface FigureSpec {
  at: number;
  file: string;
  src: string;
  width: number;
  height: number;
  alt: string;
  caption: string;
}

export interface Head {
  kicker: string;
  title: string;
  en: string;
  by: string;
}

export interface StorySpec {
  kind: "story";
  id: string;
  tier: "featured" | "interested";
  role: "lead" | "normal";
  span: number;
  lock: boolean;
  besideRail: boolean;
  head: Head;
  atoms: Atom[];
  figures: FigureSpec[];
  foot: string;
  footMax: string;
}

export interface GuideSpec {
  kind: "guide";
  span: number;
  rail: boolean;
  html: string;
}

export interface RelatedSpec {
  kind: "related";
  header: string;
  items: string[];
}

export type ModuleSpec = StorySpec | GuideSpec | RelatedSpec;

export interface Running {
  title: string;
  count: string;
  date: string;
}

export interface BookSpec {
  style: BookStyle;
  front: string;
  guide: string;
  toc: string | null;
  stories: StorySpec[];
  running: Running;
  end: string;
}

export interface PageSpec {
  tier: ShownTier;
  sections: ModuleSpec[][];
  book?: BookSpec;
}

export interface LayoutInput {
  frame: number;
  pages: PageSpec[];
}

export type LayoutOutput = Record<string, string[]>;
