import type { Edition } from "@papers/press";
import { WEEK } from "./labels.ts";
import type { ShownTier } from "./layout/spec.ts";

const DIGITS = "〇一二三四五六七八九";

export function chineseNumber(n: number): string {
  if (n < 10) return DIGITS[n]!;
  if (n < 20) return "十" + (n % 10 ? DIGITS[n % 10] : "");
  return DIGITS[Math.floor(n / 10)] + "十" + (n % 10 ? DIGITS[n % 10] : "");
}

export function day(date: string): { y: number; m: number; d: number; w: number } {
  const [y, m, d] = date.split("-").map(Number) as [number, number, number];
  return { y, m, d, w: new Date(Date.UTC(y, m - 1, d)).getUTCDay() };
}

export function dateText(date: string): string {
  const { y, m, d } = day(date);
  return `${y} 年 ${m} 月 ${d} 日`;
}

export function mastHTML(edition: Edition, counts: Record<ShownTier, number>, linked: boolean, id: boolean): string {
  const t = day(edition.date);
  const tally = [
    `<span><b>${edition.papers.length}</b>篇新论文</span>`,
    counts.related ? (linked ? `<a href="#/related"><b>${counts.related}</b><span>Related</span></a>` : `<span><b>${counts.related}</b>Related</span>`) : "",
    counts.interested ? `<span><b>${counts.interested}</b>Interested</span>` : "",
    counts.featured ? `<span class="st"><b>${counts.featured}</b>Featured</span>` : "",
  ]
    .filter(Boolean)
    .join("<i>→</i>");
  return `<header class="mast"${id ? ' id="mast"' : ""}><div class="mast-top"><h1 class="np" lang="en">arXiv Daily</h1></div><div class="mast-day"><div class="lock" aria-label="${dateText(edition.date)} 星期${WEEK[t.w]}"><span class="num" aria-hidden="true">${t.d}</span><span class="dv" aria-hidden="true"><span class="v">${chineseNumber(t.m)}月</span><span class="v w">星期${WEEK[t.w]}</span></span></div><p class="tally">${tally}</p></div></header>`;
}

