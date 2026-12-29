import { count, date, dictionary, EditionError, fail, list, nullable, oneOf, shape, string } from "./checks.ts";
import { DIRECTIONS, type Direction } from "./edition.ts";

export interface Article {
  id: string;
  version: number;
  authors: string;
  directions: Direction[];
  tier: "featured" | "interested" | "skim" | "related";
  title: string;
  original_title: string;
  summary: string | null;
  revision: string | null;
  body: string | null;
  contexts: Record<string, string | null>;
  figures: Record<string, { width: number; height: number }>;
}

export interface Magazine {
  schema: 1;
  date: string;
  guides: { interested: string | null; skim: string | null };
  terms: Record<string, { name: string; english: string; definition: string }>;
  papers: Article[];
}

const article = shape<Article>({
  id: string,
  version: count,
  authors: string,
  directions: list(oneOf(DIRECTIONS)),
  tier: oneOf(["featured", "interested", "skim", "related"]),
  title: string,
  original_title: string,
  summary: nullable(string),
  revision: nullable(string),
  body: nullable(string),
  contexts: dictionary(nullable(string)),
  figures: dictionary(shape({ width: count, height: count })),
});

const magazine = shape<Magazine>({
  schema: (v, at) => v === 1 ? v : fail(at, "格式版本 1", v),
  date,
  guides: shape({ interested: nullable(string), skim: nullable(string) }),
  terms: dictionary(shape({ name: string, english: string, definition: string })),
  papers: list(article),
});

export function readMagazine(raw: unknown): Magazine {
  const issue = magazine(raw, "magazine");
  const papers = new Set<string>();
  for (const p of issue.papers) {
    if (!/^\d{4}\.\d{4,5}$/.test(p.id) || !p.version || papers.has(p.id)) throw new EditionError(`无效或重复的论文 ${p.id}`);
    papers.add(p.id);
    if (p.tier === "related" ? !p.summary : !p.body || !p.revision) throw new EditionError(`${p.id} 缺少阅读内容`);
    for (const [src, size] of Object.entries(p.figures)) {
      if (!/^figures\/[\da-f]{64}\.png$/.test(src) || !size.width || !size.height) throw new EditionError(`${p.id} 配图无效 ${src}`);
    }
  }
  return issue;
}
