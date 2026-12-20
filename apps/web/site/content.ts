import { ASPECTS, esc, type Direction, type Edition, type Note, type Paper } from "@papers/press";
import { DIRECTION_NAME, DROP_GROUP_NAME, STEP_NAME, TIER_NAME, type DropGroup } from "./labels.ts";
import type { BookSpec, GuideSpec, ModuleSpec, PageSpec, RelatedSpec, ShownTier, StorySpec } from "./layout/spec.ts";
import type { BookStyle } from "./frame.ts";
import { dateText, mastHTML } from "./masthead.ts";
import { arxiv, erratum, feedback, footMax, head, headline, links, Renderer } from "./render.ts";

const SHOWN: ShownTier[] = ["featured", "interested", "related"];

export interface Shown {
  note: Note | null;
  pending: boolean;
}

export function shownNote(paper: Paper): Shown {
  if (paper.tier === "featured") {
    if (paper.featured) return { note: paper.featured.note, pending: false };
    return { note: paper.interested?.note ?? null, pending: true };
  }
  if (paper.tier === "interested") return { note: paper.interested?.note ?? null, pending: !paper.interested };
  return { note: null, pending: false };
}

export interface DirectionGroup {
  direction: Direction;
  papers: Paper[];
}

export function relatedGroups(papers: readonly Paper[]): DirectionGroup[] {
  const groups = new Map<Direction, Paper[]>();
  for (const paper of papers.filter((each) => each.tier === "related")) {
    const direction = paper.basic.directions[0] ?? "other";
    groups.set(direction, [...(groups.get(direction) ?? []), paper]);
  }
  return [...groups]
    .map(([direction, list]) => ({ direction, papers: list.toSorted((a, b) => a.basic.id.localeCompare(b.basic.id)) }))
    .sort((a, b) => b.papers.length - a.papers.length || a.direction.localeCompare(b.direction));
}

export interface Dropped {
  paper: Paper;
  group: DropGroup;
  step: keyof typeof STEP_NAME | null;
  why: string | null;
}

export function droppedOf(paper: Paper): Dropped {
  const { tier, abstract, main_text } = paper.pipeline;
  if (tier !== "out") return { paper, group: "feedback", step: null, why: null };
  const [step, judged] = main_text ? (["main_text", main_text] as const) : (["abstract", abstract] as const);
  const group: DropGroup = judged.reason && (ASPECTS as readonly string[]).includes(judged.reason) ? (judged.reason as DropGroup) : "undecided";
  return { paper, group, step, why: judged.why };
}

export interface DroppedGroup {
  group: DropGroup;
  items: Dropped[];
}

export function droppedGroups(papers: readonly Paper[]): DroppedGroup[] {
  const groups = new Map<DropGroup, Dropped[]>();
  for (const paper of papers.filter((each) => each.tier === "out").toSorted((a, b) => a.basic.id.localeCompare(b.basic.id))) {
    const dropped = droppedOf(paper);
    groups.set(dropped.group, [...(groups.get(dropped.group) ?? []), dropped]);
  }
  return [...groups].map(([group, items]) => ({ group, items })).sort((a, b) => b.items.length - a.items.length || a.group.localeCompare(b.group));
}

export function byTier(edition: Edition, tier: ShownTier): Paper[] {
  return edition.papers.filter((paper) => paper.tier === tier).toSorted((a, b) => a.basic.id.localeCompare(b.basic.id));
}

function storySpec(renderer: Renderer, paper: Paper, tier: "featured" | "interested", role: StorySpec["role"], span: number): StorySpec {
  const { note, pending } = shownNote(paper);
  const { atoms, figures } = renderer.story(paper, note);
  const withErratum = tier === "featured" && note !== null;
  return {
    kind: "story",
    id: paper.basic.id,
    tier,
    role,
    span,
    lock: false,
    besideRail: false,
    head: head(renderer, paper, note, pending),
    atoms,
    figures,
    foot: `<footer class="st-foot">${feedback(paper)}${withErratum ? erratum(paper) : ""}</footer>`,
    footMax: footMax(withErratum),
  };
}

function guideSpec(renderer: Renderer, text: string): GuideSpec {
  return { kind: "guide", span: 4, rail: false, html: renderer.markdown(text) };
}

export function relatedItem(renderer: Renderer, paper: Paper): string {
  return `<article class="ri" id="p-${esc(paper.basic.id)}" data-paper="${esc(paper.basic.id)}"><h3 lang="en"><a href="${esc(arxiv(paper))}" target="_blank" rel="noopener">${renderer.title(paper)}</a></h3><p class="ri-s">${esc(paper.related?.summary ?? paper.out.summary)}</p><p class="links">${links(paper)}</p>${feedback(paper)}</article>`;
}

function relatedSpec(renderer: Renderer, group: DirectionGroup): RelatedSpec {
  return {
    kind: "related",
    header: `<h2 class="rg-h"><span>${esc(DIRECTION_NAME[group.direction])}</span><small>${group.papers.length} 篇</small></h2>`,
    items: group.papers.map((paper) => relatedItem(renderer, paper)),
  };
}

function railed(section: ModuleSpec[]): ModuleSpec[] {
  const lead = section.find((module) => module.kind === "story");
  if (!lead || !section.some((module) => module.kind === "guide")) return section;
  return section.map((module): ModuleSpec => {
    if (module === lead) return { ...module, role: "lead", span: 3, lock: true };
    if (module.kind === "guide") return { ...module, span: 1, rail: true };
    if (module.kind === "story") return { ...module, besideRail: true };
    return module;
  });
}

export type FeaturedLayout = "long" | BookStyle;

function bookSpec(edition: Edition, renderer: Renderer, style: BookStyle, papers: readonly Paper[]): BookSpec {
  const counts = { featured: papers.length, interested: byTier(edition, "interested").length, related: byTier(edition, "related").length };
  const text = edition.guides.featured;
  const row = (href: string, tier: ShownTier, title: string) => `<li class="toc-${tier}"><a href="${href}"><span class="toc-t tier-${tier}">${TIER_NAME[tier]}</span><span class="toc-n">${title}</span></a></li>`;
  const later = (["interested", "related"] as const).filter((tier) => counts[tier]).map((tier) => row(`#/${tier}`, tier, `${counts[tier]} 篇，在长页里读 →`));
  const next = later.length ? `<a href="#/${counts.interested ? "interested" : "related"}">${TIER_NAME[counts.interested ? "interested" : "related"]} →</a>` : "";
  return {
    style,
    front: `${mastHTML(edition, counts, counts.related > 0, false)}${text ? '<h2 class="kick">今日导读</h2>' : ""}`,
    guide: text ? renderer.markdown(text) : "",
    toc:
      style === "magazine"
        ? `<h2 class="toc-h">目 录</h2><ol class="toc-l">${papers.map((paper) => row(`#/featured/${esc(paper.basic.id)}`, "featured", headline(shownNote(paper).note?.title ?? renderer.text(paper)))).join("")}${later.join("")}</ol>`
        : null,
    stories: papers.map((paper) => storySpec(renderer, paper, "featured", "lead", 2)),
    running: { title: TIER_NAME.featured, count: `${papers.length} 篇`, date: dateText(edition.date) },
    end: `<div class="book-end"><p>Featured 到此为止</p>${next ? `<p>${next}</p>` : ""}</div>`,
  };
}

export function pageSpecs(edition: Edition, renderer: Renderer, featured: FeaturedLayout = "long"): PageSpec[] {
  const pages: PageSpec[] = [];
  for (const tier of SHOWN) {
    const papers = byTier(edition, tier);
    if (!papers.length) continue;
    if (tier === "featured" && featured !== "long") {
      pages.push({ tier, sections: [], book: bookSpec(edition, renderer, featured, papers) });
      continue;
    }
    const text = edition.guides[tier];
    const guide = text ? [guideSpec(renderer, text)] : [];
    const front = pages.length === 0;
    if (tier === "related") {
      pages.push({ tier, sections: [[...guide, ...relatedGroups(papers).map((group) => relatedSpec(renderer, group))]] });
      continue;
    }
    const stories = papers.map((paper, i) =>
      tier === "featured" ? storySpec(renderer, paper, tier, "lead", i === 0 ? 3 : 4) : storySpec(renderer, paper, tier, "normal", 2),
    );
    const modules: ModuleSpec[] = front && stories.length ? [stories[0]!, ...guide, ...stories.slice(1)] : [...guide, ...stories];
    const sections: ModuleSpec[][] = [];
    for (const module of modules) {
      const startsSection = tier === "featured" && module.kind === "story" && sections.at(-1)?.some((each) => each.kind === "story");
      if (!sections.length || startsSection) sections.push([]);
      sections.at(-1)!.push(module);
    }
    if (front) sections[0] = railed(sections[0]!);
    pages.push({ tier, sections });
  }
  return pages;
}

export function droppedHTML(edition: Edition, renderer: Renderer, back: string | null): string {
  const groups = droppedGroups(edition.papers);
  const total = groups.reduce((n, group) => n + group.items.length, 0);
  const byStep = (step: Dropped["step"]) => groups.reduce((n, group) => n + group.items.filter((item) => item.step === step).length, 0);
  const counts = [`摘要筛掉 ${byStep("abstract")} 篇`, `正文筛掉 ${byStep("main_text")} 篇`, byStep(null) ? `按反馈移出 ${byStep(null)} 篇` : ""].filter(Boolean).join("，");
  const item = ({ paper, step, why }: Dropped) =>
    `<article class="dr" id="p-${esc(paper.basic.id)}" tabindex="0" data-paper="${esc(paper.basic.id)}"><h3 lang="en"><a href="${esc(arxiv(paper))}" target="_blank" rel="noopener">${renderer.title(paper)}</a></h3><p class="s">${esc(paper.out.summary)}</p>${why ? `<p class="w"><b>${STEP_NAME[step!]}</b>${esc(why)}</p>` : ""}<p class="links">${links(paper)}</p>${feedback(paper)}</article>`;
  return [
    back ? `<p class="dback"><a href="#/${back}">← 回到 ${TIER_NAME[back as ShownTier]}</a></p>` : "",
    `<header class="dh"><h1>Dropped<small>筛掉的 ${total} 篇（${counts}），按没满足的方面分组</small></h1></header>`,
    `<div class="dtools"><input type="search" placeholder="搜索标题、总结、依据" aria-label="搜索 Dropped"><nav class="didx" aria-label="原因">${groups.map(({ group, items }) => `<a href="#/dropped" data-dg="${group}">${esc(DROP_GROUP_NAME[group])}<b>${items.length}</b></a>`).join("")}</nav></div>`,
    ...groups.map(({ group, items }) => `<section class="dgroup"><h2 id="dg-${group}">${esc(DROP_GROUP_NAME[group])}<small>${items.length} 篇</small></h2><div class="dlist">${items.map(item).join("")}</div></section>`),
  ].join("");
}
