import { boolean, count, date, dictionary, EditionError, fail, list, nullable, oneOf, record, shape, string } from "./checks.ts";

export { EditionError };

export const SCHEMA = 1;

export const TIERS = ["featured", "interested", "related", "out"] as const;
export type Tier = (typeof TIERS)[number];

export const GUIDED = ["featured", "interested", "related"] as const;
export type Guided = (typeof GUIDED)[number];

export const DIRECTIONS = ["model", "efficiency", "behavior", "agent", "retrieval", "safety", "other"] as const;
export type Direction = (typeof DIRECTIONS)[number];

export const ASPECTS = ["field", "audience", "genre", "direction", "generality"] as const;
export const UNJUDGED = ["unclear", "conflict", "uncovered", "questionable", "other"] as const;
export const INTERESTING = ["technical_report", "solid", "interesting"] as const;
export type Reason = (typeof ASPECTS)[number] | (typeof UNJUDGED)[number] | (typeof INTERESTING)[number];

export interface Figure {
  sha256: string;
  width: number;
  height: number;
  drawn: boolean;
}

export interface Note {
  title: string;
  body: string;
  figures: Record<string, Figure>;
}

export interface Basic {
  id: string;
  version: number;
  title: string;
  authors: string;
  directions: Direction[];
}

export interface AbstractStep {
  interest: "want" | "no" | "unsure" | "cannot_judge";
  reason: Reason | null;
  why: string;
  question: string | null;
}

export interface MainTextStep {
  tier: "interested" | "related" | "out";
  reason: Reason | null;
  why: string;
  answer: string | null;
  featured_candidate: boolean | null;
}

export interface CurateStep {
  tier: "featured" | "interested";
  why: string;
  read_main_text: boolean;
}

export interface TranslateStep {
  translated: boolean;
  reason: string | null;
}

export interface Pipeline {
  tier: Tier;
  abstract: AbstractStep;
  main_text: MainTextStep | null;
  curate: CurateStep | null;
  translate: TranslateStep | null;
}

export interface Related {
  summary: string;
  abstract: string | null;
  abstract_zh: string | null;
}

export interface Paper {
  basic: Basic;
  tier: Tier;
  pipeline: Pipeline;
  out: { summary: string };
  related: Related | null;
  interested: { note: Note } | null;
  featured: { note: Note; translation: boolean } | null;
}

export interface Term {
  term: string;
  en: string;
  def: string;
}

export interface Edition {
  schema: typeof SCHEMA;
  date: string;
  built_at: string;
  feedback_seq: number;
  sources: Record<string, string[]>;
  guides: Record<Guided, string | null>;
  terms: Record<string, Term>;
  papers: Paper[];
}

const reason = oneOf<Reason>([...ASPECTS, ...UNJUDGED, ...INTERESTING]);

const note = shape<Note>({
  title: string,
  body: string,
  figures: dictionary(shape<Figure>({ sha256: string, width: count, height: count, drawn: boolean })),
});

const paper = shape<Paper>({
  basic: shape<Basic>({ id: string, version: count, title: string, authors: string, directions: list(oneOf(DIRECTIONS)) }),
  tier: oneOf(TIERS),
  pipeline: shape<Pipeline>({
    tier: oneOf(TIERS),
    abstract: shape<AbstractStep>({ interest: oneOf(["want", "no", "unsure", "cannot_judge"]), reason: nullable(reason), why: string, question: nullable(string) }),
    main_text: nullable(
      shape<MainTextStep>({ tier: oneOf(["interested", "related", "out"]), reason: nullable(reason), why: string, answer: nullable(string), featured_candidate: nullable(boolean) }),
    ),
    curate: nullable(shape<CurateStep>({ tier: oneOf(["featured", "interested"]), why: string, read_main_text: boolean })),
    translate: nullable(shape<TranslateStep>({ translated: boolean, reason: nullable(string) })),
  }),
  out: shape({ summary: string }),
  related: nullable(shape<Related>({ summary: string, abstract: nullable(string), abstract_zh: nullable(string) })),
  interested: nullable(shape({ note })),
  featured: nullable(shape({ note, translation: boolean })),
});

const edition = shape<Edition>({
  schema: (value, at) => (value === SCHEMA ? SCHEMA : fail(at, `本程序认识的格式版本 ${SCHEMA}`, value)),
  date,
  built_at: string,
  feedback_seq: count,
  sources: dictionary(list(string)),
  guides: shape<Record<Guided, string | null>>({ featured: nullable(string), interested: nullable(string), related: nullable(string) }),
  terms: dictionary(shape<Term>({ term: string, en: string, def: string })),
  papers: list(paper),
});

export function readEdition(raw: unknown): Edition {
  const schema = record(raw, "edition").schema;
  if (schema !== SCHEMA) throw new EditionError(`edition.json 的格式版本是 ${JSON.stringify(schema)}，本程序只认识 ${SCHEMA}`);
  return edition(raw, "edition");
}
