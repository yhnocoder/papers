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
  deck: string;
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

export type BookItem = { kind: "h" | "p"; html: string } | { kind: "fig"; src: string; width: number; height: number; alt: string; caption: string };

export interface BookStory {
  id: string;
  title: string;
  en: string;
  authors: string;
  directions: string[];
  summary: string;
  links: string;
  items: BookItem[];
}

export interface BookRelated {
  id: string;
  en: string;
  directions: string[];
  summary: string;
  links: string;
}

export interface Counts {
  featured: number;
  interested: number;
  skim: number;
  related: number;
  out: number;
}

export interface BookSource {
  day: string;
  label: string;
  front: { cover: string } | { guide: string };
  guides: { interested: string; skim: string; related: string };
  stories: BookStory[];
  notes: BookStory[];
  shorts: BookStory[];
  related: BookRelated[];
  dropped: string[];
  droppedPage: string;
  counts: Counts;
}

export interface Titled {
  id: string;
  page: number;
  title: string;
  summary: string;
  figure: string | null;
}

export interface BookPlan {
  contents: string;
  pages: number;
  stories: Titled[];
  notes: Titled[];
  shorts: Titled[];
  skim: number | null;
  interested: number | null;
  related: number | null;
  last: number;
  refs: Record<string, number>;
}

export interface BookLayout {
  pages: string[];
  plan: BookPlan;
}
