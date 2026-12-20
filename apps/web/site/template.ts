import { esc, json, type Edition } from "@papers/press";
import { byTier, relatedGroups, shownNote } from "./content.ts";
import { DIRECTION_NAME, TIER_NAME, WEEK } from "./labels.ts";
import { dateText, day, mastHTML } from "./masthead.ts";
import type { LayoutOutput, PageSpec, ShownTier } from "./layout/spec.ts";
import type { Renderer } from "./render.ts";

const THEME_BOOT =
  "try{const t=localStorage.getItem('theme');if(t==='dark'||t==='light')document.documentElement.dataset.theme=t;const p=localStorage.getItem('paper');if(p==='w'||p==='x')document.documentElement.dataset.paper=p}catch(e){}";

export interface Shell {
  edition: Edition;
  renderer: Renderer;
  pages: PageSpec[];
  dropped: string;
  stylesheet: string;
  script: string | null;
  frames: ReadonlyMap<number, LayoutOutput>;
}

function edsHTML(edition: Edition, renderer: Renderer, pages: PageSpec[], counts: Record<ShownTier, number>): string {
  return pages
    .map(({ tier }) => {
      const titles =
        tier === "related"
          ? relatedGroups(edition.papers).map((group) => `<a role="listitem" href="#/related">${esc(DIRECTION_NAME[group.direction])} ${group.papers.length} 篇</a>`)
          : byTier(edition, tier).map((paper) => {
              const note = shownNote(paper).note;
              return `<a role="listitem" href="#/${tier}/${esc(paper.basic.id)}">${note ? esc(note.title) : esc(renderer.text(paper))}</a>`;
            });
      return `<span class="ed"><a href="#/${tier}" data-page="${tier}" aria-label="${TIER_NAME[tier]}，${counts[tier]} 篇"><span class="egn">${TIER_NAME[tier]}</span><b>${counts[tier]}</b></a><span class="edp" role="list">${titles.join("")}</span></span>`;
    })
    .join('<i class="egs" aria-hidden="true"></i>');
}

function barHTML(edition: Edition, eds: string): string {
  const t = day(edition.date);
  return `<div class="bar" id="bar"><div class="bar-in">
<a class="brand" href="#/" lang="en">arXiv Daily</a>
<nav class="rail" id="rail" aria-label="各期"><span class="mo">${t.m}月</span><a class="d" href="/${edition.date}" aria-current="date" aria-label="${dateText(edition.date)}"><b>${t.d}</b><small>周${WEEK[t.w]}</small></a></nav>
<nav class="eds" id="eds" aria-label="版次">${eds}</nav>
<span class="sp"></span>
<span class="folio" id="folio" aria-live="polite" hidden></span>
<button class="tool" id="pendBtn" type="button" aria-haspopup="dialog" aria-expanded="false">待我决定 <span class="ct" id="pendCt">0</span></button>
<label class="find"><svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.4" aria-hidden="true"><circle cx="6.8" cy="6.8" r="4.8"/><path d="m10.5 10.5 4 4"/></svg><input id="q" type="search" placeholder="搜索" aria-label="搜索本期和 Dropped"></label>
<button class="tool" id="theme" type="button" aria-label="切换日间 / 夜间" title="日 / 夜"><svg viewBox="0 0 20 20" aria-hidden="true"><circle cx="10" cy="10" r="8" fill="none" stroke="currentColor" stroke-width="1.5"/><path d="M10 2a8 8 0 0 1 0 16z" fill="currentColor"/></svg></button>
<button class="tool" id="gear" type="button" aria-haspopup="dialog" aria-expanded="false" aria-label="设置" title="设置"><svg viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" aria-hidden="true"><path d="M3 6h7M14 6h3M3 14h3M10 14h7"/><circle cx="12" cy="6" r="2"/><circle cx="8" cy="14" r="2"/></svg></button>
<div class="pop" id="set" role="dialog" aria-label="设置" hidden><h2>设置</h2><div class="srow"><span>纸色</span><p><button type="button" data-paper="y"><i style="background:#f4f0e6"></i>暖黄</button><button type="button" data-paper="x"><i style="background:#faf9f5"></i>宣白</button><button type="button" data-paper="w"><i style="background:#fff"></i>纯白</button></p><small>只在日间生效</small></div><div class="srow"><span>明暗</span><p><button type="button" data-mode="auto">跟随系统</button><button type="button" data-mode="light">日间</button><button type="button" data-mode="dark">夜间</button></p></div></div>
</div></div>`;
}

function pager(pages: PageSpec[], i: number): string {
  const previous = pages[i - 1];
  const next = pages[i + 1];
  const back = previous ? `<a href="#/${previous.tier}">← ${TIER_NAME[previous.tier]}</a>` : "<span></span>";
  const forward = next ? `<a href="#/${next.tier}">${TIER_NAME[next.tier]} →</a>` : `<a href="#/dropped">Dropped →</a>`;
  return `<nav class="pager" aria-label="翻版">${back}<span class="mid">${TIER_NAME[pages[i]!.tier]}</span>${forward}</nav>`;
}

function framedHTML(edition: Edition, pages: PageSpec[], layout: LayoutOutput, counts: Record<ShownTier, number>, outCount: number): string {
  return pages
    .map((page, i) => {
      if (page.book)
        return `<section class="page" data-page="${page.tier}" data-framed data-book="${page.book.style}" hidden><div class="stage">${(layout[page.tier] ?? []).join("")}<button type="button" class="flip flip-prev" aria-label="上一个对开"><span aria-hidden="true">‹</span></button><button type="button" class="flip flip-next" aria-label="下一个对开"><span aria-hidden="true">›</span></button><nav class="dots" aria-label="对开"></nav></div></section>`;
      const header = i === 0 ? "" : `<header class="ph"><span class="pht">${TIER_NAME[page.tier]}</span><span>${counts[page.tier]} 篇</span><span class="phd">${dateText(edition.date)}</span></header>`;
      const rows = (layout[page.tier] ?? []).join('<hr class="sec-rule">');
      const toDropped =
        i === pages.length - 1 && outCount
          ? `<p class="to-dropped"><a href="#/dropped"><b>Dropped</b>筛掉的 ${outCount} 篇，按没满足的方面分组 →</a></p>`
          : "";
      return `<section class="page" data-page="${page.tier}" data-framed hidden><div class="rows">${header}${rows}${toDropped}${pager(pages, i)}</div></section>`;
    })
    .join("");
}

export function shellHTML(shell: Shell): string {
  const { edition, renderer, pages } = shell;
  const counts = { featured: byTier(edition, "featured").length, interested: byTier(edition, "interested").length, related: byTier(edition, "related").length };
  const outCount = edition.papers.filter((paper) => paper.tier === "out").length;
  const abstracts = Object.fromEntries(
    byTier(edition, "related").map((paper) => [paper.basic.id, { zh: paper.related?.abstract_zh ?? null, en: paper.related?.abstract ?? null }]),
  );
  const templates = [...shell.frames].map(([frame, layout]) => `<template id="frame-${frame}">${framedHTML(edition, pages, layout, counts, outCount)}</template>`).join("\n");
  return `<!doctype html>
<html lang="zh-CN">
<meta charset="utf-8">
<title>arXiv Daily · ${dateText(edition.date)}</title>
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="robots" content="noindex,nofollow">
<meta name="color-scheme" content="light dark">
<script>${THEME_BOOT}</script>
<link rel="stylesheet" href="${shell.stylesheet}">
<div class="wrap" data-front="${pages[0]?.tier ?? "dropped"}">
${mastHTML(edition, counts, pages.some((page) => page.tier === "related"), true)}
${barHTML(edition, edsHTML(edition, renderer, pages, counts))}
<main id="sheet"><div id="pages"><section class="page" data-page="dropped" hidden><div class="rows">${shell.dropped}</div></section></div></main>
</div>
${templates}
<script type="application/json" id="terms">${json(edition.terms)}</script>
<script type="application/json" id="abstracts">${json(abstracts)}</script>
${shell.script ? `<script src="${shell.script}" defer></script>` : ""}
`;
}
