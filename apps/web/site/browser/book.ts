import { currentGlossary, saveOffline } from "./save-offline.ts";
import type { BookPlan, Counts, Titled } from "../layout/spec.ts";
import { esc } from "@papers/press/html";
import { backdrop } from "./backdrop.ts";
import { createFlip, ease, invEase, params } from "./flip.ts";
import { sheetOutline, SPREAD_PX, stackSVG } from "./stack.ts";

interface Data extends BookPlan {
  date: string;
  counts: Counts;
  dropped: string;
  backdrop: string;
  offline: string | null;
}

interface Entry {
  turn: number;
  time: number;
  plan: string | null;
  dates: string[];
  counts: Record<string, Data["counts"]>;
}

interface Swap extends Event {
  viewTransition: { skipTransition(): void; ready: Promise<void> } | null;
}

interface Term {
  term: string;
  en?: string | null;
  def: string;
}

interface Definition extends Term {
  id: string;
  revision: string;
  context: string | null;
}

interface Air {
  t: number;
  x: number;
  dir: number;
  dur: number;
  twist: number;
  flex: number;
  lag: number;
  drag: boolean;
}

interface Drag {
  k: number;
  fwd: boolean;
  gx: number;
  sx: number;
  sy: number;
  moved: boolean;
  id: number;
  hist: [number, number][];
  twist: number;
  ok: boolean;
}

const BOOK = { width: 1456, height: 920, page: 728, top: 460, lift: 12, roomX: 34, roomY: 62 };
const SLIDE_GAP = 70;
const STACK_SEED = { left: 23, right: 7 };
const GRAB = { edge: 690, above: -60, below: 980, start: 5 };
const LAUNCH_GAP = 110;
const QUEUED_SPEED = 0.68;
const LAND_GAP = 60;
const RIFFLE_FROM = 3;
const KEEP_NEAR = 2;
const DROP_FAR = 3;
const GHOST_NEAR = 2;
const INK_RETRY_MS = 400;
const INK_TIMEOUT_MS = 3000;
const SETTLE_MS = 350;
const STACK_SHRINK = 0.62;
const STACK_INSET = 0.6;
const STACK_BELOW = 5.4;
const ARM_MS = 1600;
const FLICK = 0.35;
const FLICK_WINDOW = 90;
const DRAG_TWIST = 0.55;
const TIP_DELAY = 220;
const TIP_FADE_MS = 140;
const NOTE_MS = 1500;
const MAX_FRAME = 50;
const FIRST_FRAME = 16.7;
const STACKED = 0.004;
const POSITION = "book:position:";
const ENTER = "book:enter";
const WEEK = "日一二三四五六";
const WEEK_FROM_MONDAY = "一二三四五六日";
const TRAIL_MOST = 30;
const ZOOM_MAX = 2;
const ZOOM_OUT_MS = 180;
const SWIPE = { turn: 50, quiet: 400, settle: 250, rise: 10 };
const PLAN = { width: 1494, height: 937 };
const PLAN_OUT_MS = 260;
const PART_AHEAD = 140;
const MOST_LEADS = 3;
const LEADS_WHEN_MANY = 2;
const PEEK = { width: 680, height: 520, frame: 48, gap: 12, side: 16, edge: 14 };
const PEEK_DELAY = 180;

const data = JSON.parse(document.getElementById("book-data")!.textContent!) as Data;
if (data.offline && "serviceWorker" in navigator && navigator.onLine) {
  const { offline, date } = data;
  addEventListener("load", () => {
    saveOffline(offline, date).catch((error) => console.warn("无法缓存本期杂志", error));
  });
}
const TERMS = JSON.parse(document.getElementById("terms")!.textContent!) as Record<string, Term>;
const root = document.documentElement;
const book = document.getElementById("book")!;
if (data.offline && Object.keys(TERMS).length) {
  currentGlossary(data.date).then((rows?: Definition[]) => {
    if (!rows) return;
    const contexts = new Map<string, string | null>();
    for (const row of rows) {
      TERMS[row.id] = row;
      contexts.set(row.revision + "/" + row.id, row.context);
    }
    for (const link of book.querySelectorAll<HTMLElement>(".term[data-revision]")) {
      const context = contexts.get(link.dataset.revision + "/" + link.dataset.g);
      if (context === null) delete link.dataset.context;
      else if (context !== undefined) link.dataset.context = context;
    }
  }).catch((error) => console.warn("无法更新本期词典", error));
}
const dots = document.getElementById("dots")!;
const pages = [...book.querySelectorAll<HTMLElement>(".page")];
const spreads = [...book.querySelectorAll<HTMLElement>(".spread")];
const N = spreads.length;
const ID = spreads.map((_, k) => k);
const reduce = matchMedia("(prefers-reduced-motion: reduce)");
const glf = createFlip(document.getElementById("gl") as HTMLCanvasElement);

function el(tag: string, cls: string, html?: string): HTMLElement {
  const e = document.createElement(tag);
  if (cls) e.className = cls;
  if (html !== undefined) e.innerHTML = html;
  return e;
}

function stored(key: string): string | null {
  try {
    return localStorage.getItem(key);
  } catch {
    return null;
  }
}

function store(key: string, value: string): void {
  try {
    localStorage.setItem(key, value);
  } catch {}
}

const two = (n: number) => String(n).padStart(2, "0");

function day(date: string): { y: number; m: number; d: number; w: string } {
  const [y, m, d] = date.split("-").map(Number) as [number, number, number];
  return { y, m, d, w: WEEK[new Date(Date.UTC(y, m - 1, d)).getUTCDay()]! };
}

const dateText = (date: string) => `${day(date).m} 月 ${day(date).d} 日`;

let dates = [data.date];
let issue = 0;
let counts: Record<string, Data["counts"]> = { [data.date]: data.counts };
let busy = false;
let armAt = 0;
let flew = false;

const pageNo = (p: Element) => pages.indexOf(p as HTMLElement) + 1;
const spreadOf = (page: number) => (page - 1) >> 1;
const backOf = (n: number) => (n % 2 ? n - 1 : n + 1);

let V = ID;
let rest: number[] = new Array(Math.max(0, N - 1)).fill(0);
const air = new Map<number, Air>();
let tgt = 0;
let lastLaunch = -1e9;
let drag: Drag | null = null;
let raf = 0;
let prevAt = 0;
let samples: number[] = [];
let hudOn = false;
let planOn = false;
let readingDate = data.date;
let frames = "翻一页后显示帧间隔";

const leafPages = (j: number) => [pageNo(spreads[V[j]!]!.children[1]!), pageNo(spreads[V[j + 1]!]!.children[0]!)] as const;
const failed = new Set<number>();
function copyOf(n: number): () => HTMLElement {
  return () => {
    const copy = pages[n - 1]!.cloneNode(true) as HTMLElement;
    copy.querySelector(".ghost")?.remove();
    return copy;
  };
}
const take = (n: number) => glf!.load(n, copyOf(n));
const want = (i: number) => {
  if (!glf || i < 0 || i >= N) return;
  for (const p of spreads[i]!.children) {
    const n = pageNo(p);
    take(n).catch(() => failed.add(n));
  }
};

const inks = new Map<HTMLElement, number>();
const whenIdle = (f: () => void) => ("requestIdleCallback" in window ? requestIdleCallback(f, { timeout: INK_TIMEOUT_MS }) : setTimeout(f, INK_RETRY_MS));
let inking = false;
let inkWait = false;
function later(): void {
  if (inking || inkWait || !inks.size) return;
  inkWait = true;
  whenIdle(ink);
}
function ink(): void {
  inkWait = false;
  if (inking || !inks.size || !glf) return;
  if (air.size || drag) {
    inkWait = true;
    setTimeout(() => {
      inkWait = false;
      later();
    }, INK_RETRY_MS);
    return;
  }
  const [g, n] = inks.entries().next().value!;
  inks.delete(g);
  const image = glf.shrink(n);
  if (!image) {
    later();
    return;
  }
  const canvas = document.createElement("canvas");
  canvas.width = image.width;
  canvas.height = image.height;
  canvas.getContext("2d")!.putImageData(image, 0, 0);
  inking = true;
  canvas.toBlob((blob) => {
    inking = false;
    if (blob) {
      const url = URL.createObjectURL(blob);
      const was = g.dataset.url;
      g.dataset.url = url;
      g.style.backgroundImage = `url(${url})`;
      if (was) URL.revokeObjectURL(was);
      requestAnimationFrame(() => g.classList.add("in"));
    }
    later();
  }, "image/webp");
}
function ghostOf(pg: HTMLElement): void {
  const g = pg.querySelector<HTMLElement>(".ghost");
  const back = backOf(pageNo(pg));
  if (!glf || !g || g.dataset.on || back < 1 || back >= pages.length) return;
  g.dataset.on = "1";
  take(back).then(
    () => {
      inks.set(g, back);
      later();
    },
    () => delete g.dataset.on,
  );
}
if (glf)
  glf.onupload = (n, again) => {
    const m = backOf(n);
    const g = again && m >= 1 && m <= pages.length ? pages[m - 1]!.querySelector<HTMLElement>(".ghost") : null;
    if (g?.dataset.on) {
      inks.set(g, n);
      later();
    }
  };

const keep = (c: number) => {
  if (!glf) return;
  for (let i = Math.max(0, c - GHOST_NEAR); i <= Math.min(N - 1, c + GHOST_NEAR); i++) for (const pg of spreads[i]!.children) ghostOf(pg as HTMLElement);
  for (let i = c - KEEP_NEAR; i <= c + KEEP_NEAR; i++) want(i);
  spreads.forEach((sp, i) => {
    if (Math.abs(i - c) > DROP_FAR) for (const p of sp.children) glf.drop(pageNo(p));
  });
};

const stackL = el("i", "stack l");
const stackR = el("i", "stack r");
book.append(stackL, stackR);
stackR.innerHTML = stackSVG(STACK_SEED.right);
stackL.innerHTML = stackSVG(STACK_SEED.left);

let thick: readonly [number, number] = [0, 1];
let thickNow: readonly [number, number] | null = null;
let thickTimer = 0;
const reach = (side: number) => SPREAD_PX * (STACK_SHRINK + (1 - STACK_SHRINK) * side) - STACK_INSET;
function setThick(): void {
  if (thickNow && thickNow[0] === thick[0] && thickNow[1] === thick[1]) return;
  thickNow = thick;
  const [sl, sr] = thick;
  book.style.setProperty("--sl", String(sl));
  book.style.setProperty("--sr", String(sr));
  glf?.reach(reach(sl), reach(sr), STACK_BELOW);
}
function settleThick(): void {
  if (air.size) thickTimer = window.setTimeout(settleThick, SETTLE_MS);
  else setThick();
}

function paint(): void {
  const NL = rest.length;
  let m = 0;
  while (m < NL && rest[m] === 1 && !air.has(m)) m++;
  let r = NL;
  while (r > m && rest[r - 1] === 0 && !air.has(r - 1)) r--;
  spreads.forEach((sp, i) => {
    sp.classList.toggle("onL", i === V[m]);
    sp.classList.toggle("onR", i === V[r]);
  });
  ghostOf(spreads[V[m]!]!.children[0] as HTMLElement);
  ghostOf(spreads[V[r]!]!.children[1] as HTMLElement);
  thick = [N > 1 ? V[m]! / (N - 1) : 0, N > 1 ? 1 - V[r]! / (N - 1) : 0];
  clearTimeout(thickTimer);
  if (thickNow === null) setThick();
  else thickTimer = window.setTimeout(settleThick, SETTLE_MS);
}

const SECS = [
  [data.contents, 1],
  ["Featured", data.stories[0]?.page ?? null],
  ["Interested", data.interested],
  ["Skim", data.skim],
  ["Related", data.related],
].flatMap(([name, page]) => (page === null ? [] : [{ name: name as string, at: spreadOf(page as number) }]));

const count = el("span", "count");

function mark(): void {
  const at = V[tgt]!;
  const cur = SECS.findLastIndex((q) => q.at <= at);
  [...dots.querySelectorAll("button.d")].forEach((d, k) => d.classList.toggle("on", k === cur));
  count.textContent = `${2 * at + 1}–${2 * at + 2} / ${pages.length}`;
}

function draw(): void {
  if (!glf) return;
  const list = [...air.keys()]
    .sort((a, b) => a - b)
    .map((k) => {
      const l = air.get(k)!;
      const [front, back] = leafPages(k);
      return { front, back, t: l.t, twist: l.twist, flex: l.flex, lag: l.lag };
    });
  for (let k = 1; k < list.length; k++) list[k]!.t = Math.min(list[k]!.t, list[k - 1]!.t - STACKED);
  if (list.length) glf.render(list);
  else glf.clear();
}

function launch(at: number): void {
  if (drag || !glf) return;
  for (const [k, l] of air) {
    const d = k < tgt ? 1 : -1;
    if (l.dir !== d) {
      l.dir = d;
      l.x = invEase(d > 0 ? l.t : 1 - l.t);
    }
  }
  if (air.size >= glf.slots || at - lastLaunch < LAUNCH_GAP) return;
  let k = -1;
  let dir = 0;
  const f = rest.findIndex((v, q) => v === 0 && !air.has(q));
  const b = rest.findLastIndex((v, q) => v === 1 && !air.has(q));
  if (f >= 0 && f < tgt) {
    k = f;
    dir = 1;
  } else if (b >= 0 && b >= tgt) {
    k = b;
    dir = -1;
  }
  if (k < 0) return;
  const [pf, pb] = leafPages(k);
  if (failed.has(pf) || failed.has(pb)) {
    rest[k] = dir > 0 ? 1 : 0;
    paint();
    return;
  }
  if (!glf.has(pf) || !glf.has(pb)) {
    want(V[k]!);
    want(V[k + 1]!);
    return;
  }
  let ahead = 0;
  for (const l of air.values()) if (!l.drag) ahead = Math.max(ahead, (1 - l.x) * l.dur);
  const vary = (m: number) => 1 + (Math.random() * 2 - 1) * m;
  air.set(k, {
    t: dir > 0 ? 0 : 1,
    x: 0,
    dir,
    dur: Math.max(params.duration * (air.size ? QUEUED_SPEED : 1), ahead + LAND_GAP),
    twist: params.twist * vary(params.rTwist),
    flex: vary(params.rBend),
    lag: (Math.random() * 2 - 1) * params.rLag,
    drag: false,
  });
  lastLaunch = at;
  paint();
}

const pending = () => rest.some((v, k) => !air.has(k) && v !== (k < tgt ? 1 : 0));

function tick(at: number): void {
  raf = 0;
  const first = !prevAt;
  const dt = first ? FIRST_FRAME : Math.min(MAX_FRAME, at - prevAt);
  prevAt = at;
  if (!first && !drag) samples.push(dt);
  launch(at);
  let landed = false;
  for (const [k, l] of [...air]) {
    if (l.drag) continue;
    l.x += dt / l.dur;
    const e = ease(Math.min(1, l.x));
    l.t = l.dir > 0 ? e : 1 - e;
    if (l.x >= 1) {
      air.delete(k);
      rest[k] = l.dir > 0 ? 1 : 0;
      landed = true;
    }
  }
  if (landed) {
    paint();
    flew = true;
  }
  draw();
  if ([...air.values()].some((l) => !l.drag) || (!drag && pending())) raf = requestAnimationFrame(tick);
  else {
    prevAt = 0;
    if (!air.size) idle();
  }
}

const kick = () => {
  if (!raf) raf = requestAnimationFrame(tick);
};

const hud = el("div", "");
hud.id = "hud";
hud.hidden = true;
document.body.append(hud);

const endBox = book.querySelector<HTMLElement>(".end")!;

function arm(): void {
  armAt = performance.now();
  endBox.classList.remove("arm");
  void endBox.offsetWidth;
  endBox.classList.add("arm");
}

function idle(): void {
  if (V !== ID) {
    const r = V[tgt]!;
    V = ID;
    tgt = r;
    rest = ID.slice(1).map((_, k) => (k < r ? 1 : 0));
    paint();
    draw();
    mark();
  }
  history.replaceState(null, "", `#${tgt + 1}`);
  store(POSITION + data.date, String(tgt));
  keep(tgt);
  if (flew && tgt === N - 1 && issue + 1 < dates.length) arm();
  else armAt = 0;
  flew = false;
  if (hudOn && samples.length > 3) {
    const q = [...samples].sort((a, b) => a - b);
    const at = (f: number) => q[Math.min(q.length - 1, Math.floor(q.length * f))]!;
    frames = `帧间隔 p50 ${at(0.5).toFixed(1)} ms · p95 ${at(0.95).toFixed(1)} · 最大 ${q[q.length - 1]!.toFixed(1)} · ${q.length} 帧 · 约 ${Math.round(1000 / at(0.5))} fps`;
  }
  showHud();
  samples = [];
}

function showHud(): void {
  if (!hudOn) return;
  const taken = glf?.taken;
  const q = taken ? [...taken.ms].sort((a, b) => a - b) : [];
  const line = !taken
    ? "贴图 接口不可用"
    : q.length
      ? `贴图 已取 ${taken.n} 张 · 每张 中位 ${q[q.length >> 1]!.toFixed(1)} ms · 最大 ${q[q.length - 1]!.toFixed(1)} ms · ${taken.w}×${taken.h} px`
      : "贴图 尚未取";
  hud.textContent = `${frames}\n${line}`;
}

const noteBox = el("div", "");
noteBox.id = "note";
document.body.append(noteBox);
let noteTimer = 0;
function note(text: string): void {
  noteBox.textContent = text;
  noteBox.classList.add("show");
  clearTimeout(noteTimer);
  noteTimer = window.setTimeout(() => noteBox.classList.remove("show"), NOTE_MS);
}

function bump(dir: number, text: string): void {
  if (!reduce.matches) book.animate([{ translate: "0 0" }, { translate: `${-dir * 22}px 0`, offset: 0.35 }, { translate: "0 0" }], { duration: 380, easing: "cubic-bezier(.3,.6,.3,1)" });
  note(text);
}

function stamp(): void {
  endBox.classList.remove("arm");
  const next = dates[issue + 1];
  const previous = dates[issue - 1];
  const c = next ? counts[next] : undefined;
  endBox.innerHTML =
    '<p class="fin">本期完</p>' +
    (next
      ? `<a href="/${next}#1" class="nx" data-issue="1"><small>下一期</small><b>${dateText(next)}</b><span>${c ? [c.featured && `Featured ${c.featured}`, c.interested && `Interested ${c.interested}`, c.skim && `Skim ${c.skim}`, c.related && `Related ${c.related}`].filter(Boolean).join(" · ") : ""}</span></a>`
      : '<div class="nx none"><small>下一期</small><b>已是最新一期</b></div>') +
    (previous ? `<a href="/${previous}" class="pv" data-issue="-1">← 上一期 · ${dateText(previous)}</a>` : "");
  drawDates();
}

function switchIssue(k: number, fresh: boolean): void {
  if (busy || V !== ID || air.size || drag) return;
  if (k < 0 || k >= dates.length) {
    bump(k < 0 ? -1 : 1, k < 0 ? "已是最早一期" : "已是最新一期");
    return;
  }
  const dir = k > issue ? 1 : -1;
  busy = true;
  hideTip();
  store(POSITION + data.date, String(tgt));
  try {
    sessionStorage.setItem(ENTER, JSON.stringify({ turn: dir, time: clock(), plan: planOn ? readingDate : null, dates, counts } satisfies Entry));
  } catch {}
  location.assign(`/${dates[k]}${fresh ? "#1" : ""}`);
}

function jump(i: number): void {
  V = ID;
  tgt = i;
  air.clear();
  rest = ID.slice(1).map((_, k) => (k < i ? 1 : 0));
  paint();
  draw();
  mark();
  idle();
}

function riffle(i: number): void {
  const a = tgt;
  const d = i - a;
  const seq = [a, a + Math.round(d / 3), a + Math.round((2 * d) / 3), i];
  const order = d > 0 ? seq : seq.slice().reverse();
  order.forEach(want);
  const need: number[] = [];
  for (let k = 0; k < 3; k++) need.push(pageNo(spreads[order[k]!]!.children[1]!), pageNo(spreads[order[k + 1]!]!.children[0]!));
  Promise.all(need.map(take)).then(
    () => {
      if (V !== ID || tgt !== a || air.size || drag) return;
      V = order;
      rest = [0, 0, 0].map(() => (d > 0 ? 0 : 1));
      tgt = d > 0 ? 3 : 0;
      mark();
      paint();
      kick();
    },
    () => jump(i),
  );
}

function go(i: number): void {
  if (busy) return;
  if (i > N - 1 && V === ID && tgt === N - 1 && !air.size) {
    if (performance.now() - armAt < ARM_MS && issue + 1 < dates.length) {
      armAt = 0;
      switchIssue(issue + 1, true);
    } else if (issue + 1 >= dates.length) bump(1, "已是最新一期");
    else arm();
    return;
  }
  if (i < 0 && V === ID && tgt === 0 && !air.size) {
    bump(-1, issue > 0 ? "按 [ 回到上一期" : "已是最早一期");
    return;
  }
  i = Math.max(0, Math.min(N - 1, i));
  if (V === ID && i === tgt) return;
  hideTip();
  if (V !== ID) return;
  if (!glf || reduce.matches) {
    jump(i);
    return;
  }
  if (Math.abs(i - tgt) > RIFFLE_FROM) {
    if (air.size) jump(i);
    else riffle(i);
    return;
  }
  tgt = i;
  mark();
  kick();
}

const trail: number[] = [];
const backButton = el("button", "back");
backButton.hidden = true;
backButton.title = "返回 (Backspace)";

function showTrail(): void {
  const at = trail.at(-1);
  backButton.hidden = at === undefined;
  if (at !== undefined) backButton.textContent = `← 返回 ${2 * at + 1}–${2 * at + 2}`;
}

function leap(i: number): void {
  if (busy) return;
  const at = V[tgt]!;
  if (V !== ID && !planOn) return;
  if (i !== at) {
    trail.push(at);
    if (trail.length > TRAIL_MOST) trail.shift();
    showTrail();
    if (planOn) jump(i);
    else go(i);
  }
  setPlan(false);
}

function goBack(): void {
  if (busy || V !== ID || !trail.length) return;
  const i = trail.pop()!;
  showTrail();
  if (planOn) jump(i);
  else go(i);
  setPlan(false);
}
backButton.onclick = goBack;

const K = () => parseFloat(root.style.getPropertyValue("--k")) || 1;
const toBook = (e: PointerEvent) => {
  const k = K();
  return [(e.clientX - innerWidth / 2) / k, (e.clientY - innerHeight / 2 + BOOK.lift) / k + BOOK.top] as const;
};
const inZone = (bx: number, by: number) => Math.abs(bx) >= GRAB.edge && by > GRAB.above && by < GRAB.below;

addEventListener("pointerdown", (e) => {
  if (e.button || planOn || busy || (e.target as Element).closest("a,button")) return;
  const [bx, by] = toBook(e);
  if (!inZone(bx, by)) return;
  const fwd = bx > 0;
  const k = fwd ? tgt : tgt - 1;
  e.preventDefault();
  drag = {
    k,
    fwd,
    gx: Math.min(Math.abs(bx), BOOK.page),
    sx: e.clientX,
    sy: e.clientY,
    moved: false,
    id: e.pointerId,
    hist: [],
    twist: DRAG_TWIST * (1 - 2 * Math.min(1, Math.max(0, by / BOOK.height))),
    ok: !!glf && V === ID && k >= 0 && k < N - 1 && !air.size && leafPages(k).every((n) => glf.has(n)),
  };
  hideTip();
});

addEventListener("pointermove", (e) => {
  const [bx, by] = toBook(e);
  if (!drag) {
    root.classList.toggle("grab", inZone(bx, by) && !planOn);
    return;
  }
  if (e.pointerId !== drag.id || !drag.ok) return;
  if (!drag.moved) {
    if (Math.hypot(e.clientX - drag.sx, e.clientY - drag.sy) < GRAB.start) return;
    drag.moved = true;
    air.set(drag.k, { t: drag.fwd ? 0 : 1, x: 0, dir: drag.fwd ? 1 : -1, dur: params.duration, twist: drag.twist, flex: 1, lag: 0, drag: true });
    paint();
    root.classList.add("dragging");
  }
  air.get(drag.k)!.t = Math.min(0.999, Math.max(0.001, Math.acos(Math.min(1, Math.max(-1, bx / drag.gx))) / Math.PI));
  drag.hist.push([e.timeStamp, bx]);
  if (drag.hist.length > 8) drag.hist.shift();
  kick();
});

function release(e: PointerEvent): void {
  if (!drag || e.pointerId !== drag.id) return;
  const d = drag;
  drag = null;
  root.classList.remove("dragging");
  if (!d.moved) {
    if (e.type === "pointerup" && V === ID) go(tgt + (d.fwd ? 1 : -1));
    return;
  }
  const l = air.get(d.k)!;
  const h = d.hist;
  const last = h[h.length - 1]!;
  const a = h.find((p) => last[0] - p[0] <= FLICK_WINDOW) ?? h[0]!;
  const v = last[0] > a[0] ? (last[1] - a[1]) / (last[0] - a[0]) : 0;
  const dir = Math.abs(v) > FLICK ? (v < 0 ? 1 : -1) : l.t > 0.5 ? 1 : -1;
  l.drag = false;
  l.dir = dir;
  l.x = invEase(dir > 0 ? l.t : 1 - l.t);
  tgt = dir > 0 ? d.k + 1 : d.k;
  mark();
  kick();
}
addEventListener("pointerup", release);
addEventListener("pointercancel", release);

const tip = el("div", "");
tip.id = "tip";
tip.hidden = true;
document.body.append(tip);
let tipFor: HTMLElement | null = null;
let tipTimer = 0;
let tipGone = 0;

function hideTip(now = false): void {
  clearTimeout(tipTimer);
  clearTimeout(tipGone);
  if (tipFor) {
    tipFor.setAttribute("aria-expanded", "false");
    tipFor = null;
  }
  tip.classList.remove("open");
  if (now) tip.hidden = true;
  else tipGone = window.setTimeout(() => (tip.hidden = true), TIP_FADE_MS);
}

function showTip(t: HTMLElement): void {
  const g = TERMS[t.dataset.g ?? ""];
  if (!g || tipFor === t) return;
  hideTip(true);
  tipFor = t;
  t.setAttribute("aria-expanded", "true");
  const [b, i, p] = [el("b", ""), el("i", ""), el("p", "")];
  b.textContent = g.term;
  i.textContent = g.en ?? "";
  p.textContent = g.def;
  tip.replaceChildren(b);
  if (i.textContent && i.textContent !== b.textContent) tip.append(i);
  tip.append(p);
  if (t.dataset.context) {
    const context = el("p", "context");
    context.textContent = t.dataset.context;
    tip.append(context);
  }
  tip.hidden = false;
  const r = t.getBoundingClientRect();
  const w = tip.offsetWidth;
  const h = tip.offsetHeight;
  const x = Math.max(12, Math.min(innerWidth - w - 12, r.left + r.width / 2 - w / 2));
  const below = r.bottom + 10 + h < innerHeight - 10;
  tip.style.left = `${x}px`;
  tip.style.top = `${Math.max(10, below ? r.bottom + 10 : r.top - 10 - h)}px`;
  tip.dataset.side = below ? "below" : "above";
  void tip.offsetWidth;
  tip.classList.add("open");
}

book.addEventListener("click", (e) => {
  const target = e.target as Element;
  const t = target.closest<HTMLElement>(".term");
  if (t) {
    if (tipFor === t) hideTip();
    else showTip(t);
    return;
  }
  const q = target.closest<HTMLElement>("a[data-issue]");
  if (q) {
    e.preventDefault();
    const step = Number(q.dataset.issue);
    switchIssue(issue + step, step > 0);
    return;
  }
  if (target.closest("button.date")) {
    setPlan(true);
    return;
  }
  const a = target.closest<HTMLElement>("a[data-ref]");
  if (!a || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
  e.preventDefault();
  const ref = a.dataset.ref ?? "";
  const pg = data.refs[ref];
  if (pg) leap(spreadOf(pg));
  else if (pg === 0) location.assign(`${data.dropped}#p-${ref}`);
});
book.addEventListener("keydown", (e) => {
  const t = (e.target as Element).closest?.<HTMLElement>(".term");
  if (t && (e.key === "Enter" || e.key === " ")) {
    e.preventDefault();
    e.stopPropagation();
    if (tipFor === t) hideTip();
    else showTip(t);
  }
});
book.addEventListener("pointerover", (e) => {
  const t = (e.target as Element).closest<HTMLElement>(".term");
  if (!t || e.pointerType === "touch") return;
  clearTimeout(tipTimer);
  tipTimer = window.setTimeout(() => showTip(t), TIP_DELAY);
});
book.addEventListener("pointerout", (e) => {
  if ((e.target as Element).closest(".term")) clearTimeout(tipTimer);
});
addEventListener("pointerdown", (e) => {
  if (tipFor && !(e.target as Element).closest(".term,#tip")) hideTip();
});

const zoom = el("div", "");
zoom.id = "zoom";
zoom.hidden = true;
document.body.append(zoom);
let zoomFrom: HTMLImageElement | null = null;
let zoomGone = 0;

function zoomPose(card: HTMLElement, from: HTMLElement): string {
  const a = from.getBoundingClientRect();
  const b = card.querySelector("img")!.getBoundingClientRect();
  const c = card.getBoundingClientRect();
  card.style.transformOrigin = `${b.left + b.width / 2 - c.left}px ${b.top + b.height / 2 - c.top}px`;
  return `translate(${a.left + a.width / 2 - b.left - b.width / 2}px,${a.top + a.height / 2 - b.top - b.height / 2}px) scale(${a.width / b.width})`;
}

function openZoom(img: HTMLImageElement): void {
  hideTip();
  clearTimeout(zoomGone);
  zoomFrom = img;
  const big = document.createElement("img");
  big.src = img.src;
  big.alt = img.alt;
  big.decoding = "sync";
  big.style.setProperty("--ar", String(img.naturalWidth / img.naturalHeight));
  big.style.setProperty("--max", `${ZOOM_MAX * img.naturalWidth}px`);
  const card = el("div", "card");
  const bed = el("div", "bed");
  const caption = el("p", "", img.closest("figure")!.querySelector("figcaption")!.innerHTML);
  for (const br of caption.querySelectorAll("br")) br.remove();
  bed.append(big);
  card.append(bed, caption);
  zoom.replaceChildren(card);
  zoom.hidden = false;
  void zoom.offsetWidth;
  zoom.classList.add("open");
  if (!reduce.matches) card.animate([{ transform: zoomPose(card, img), opacity: 0 }, { opacity: 1, offset: 0.35 }, { transform: "none" }], { duration: 260, easing: "cubic-bezier(.2,.7,.2,1)" });
}

function closeZoom(): void {
  if (!zoomFrom) return;
  const card = zoom.firstElementChild as HTMLElement;
  const from = zoomFrom;
  zoomFrom = null;
  zoom.classList.remove("open");
  if (!reduce.matches) card.animate([{ transform: "none" }, { opacity: 1, offset: 0.6 }, { transform: zoomPose(card, from), opacity: 0 }], { duration: ZOOM_OUT_MS, easing: "ease-in", fill: "forwards" });
  zoomGone = window.setTimeout(
    () => {
      zoom.hidden = true;
      zoom.replaceChildren();
    },
    reduce.matches ? 0 : ZOOM_OUT_MS,
  );
}
zoom.onclick = closeZoom;
for (const type of ["pointerdown", "pointermove", "pointerup"]) zoom.addEventListener(type, (e) => e.stopPropagation());
book.addEventListener("click", (e) => {
  const img = (e.target as Element).closest<HTMLImageElement>(".plate img");
  if (img && !air.size) openZoom(img);
});

const swipe = { sum: 0, last: 0, fired: 0, held: false, floor: 0 };
addEventListener(
  "wheel",
  (e) => {
    if (e.ctrlKey || planOn || zoomFrom || Math.abs(e.deltaX) <= Math.abs(e.deltaY)) return;
    e.preventDefault();
    const now = e.timeStamp;
    const size = Math.abs(e.deltaX);
    const settled = now - swipe.fired > SWIPE.settle;
    if (now - swipe.last > SWIPE.quiet || (swipe.held && settled && size > swipe.floor * 2 + SWIPE.rise)) {
      swipe.sum = 0;
      swipe.held = false;
    }
    swipe.floor = settled ? Math.min(swipe.floor, size) : size;
    swipe.last = now;
    if (swipe.held) return;
    swipe.sum += e.deltaX;
    if (Math.abs(swipe.sum) < SWIPE.turn) return;
    swipe.held = true;
    swipe.fired = now;
    go(tgt + (swipe.sum > 0 ? 1 : -1));
  },
  { passive: false },
);

const plan = el("div", "");
plan.id = "plan";
plan.hidden = true;
const leaf = el("div", "leaf");
const calendar = el("nav", "dates");
calendar.setAttribute("aria-label", "刊期");
const resume = el("button", "resume", `<b>${data.date.slice(5)}</b> 周${day(data.date).w} <span>打开本期 →</span>`);
resume.onclick = () => setPlan(false);
const jumps = el("nav", "jumps");
const sheet = el("div", "sc");
const papers = el("div", "in");
const peek = el("div", "peek", '<div><img decoding="sync" alt=""></div>');
{
  const header = el("header", "");
  header.append(resume, jumps);
  sheet.tabIndex = -1;
  sheet.append(papers);
  leaf.append(calendar, header, sheet);
  leaf.style.clipPath = sheetOutline(PLAN.width, PLAN.height);
  plan.append(el("i", "cast"), leaf, peek);
  document.body.append(plan);
}

const spots: { at: number; b: HTMLElement | null }[] = [{ at: 0, b: null }];
const parts: { sec: HTMLElement; b: HTMLElement }[] = [];
let planGone = 0;

function markPart(): void {
  const y = sheet.scrollTop + PART_AHEAD;
  const end = sheet.scrollTop + sheet.clientHeight >= sheet.scrollHeight - 2;
  const at = Math.max(0, end ? parts.length - 1 : parts.findLastIndex((p) => p.sec.offsetTop <= y));
  parts.forEach((p, k) => p.b.classList.toggle("on", k === at));
}

function entry(cls: string, q: Titled): HTMLElement {
  const figure = q.figure ? `<span class="pl"><img src="${esc(q.figure)}" decoding="sync" alt=""></span>` : "";
  const b = el("button", `${cls}${figure ? "" : " no"}`, `${figure}<span class="tx"><b>${q.title}</b><span>${q.summary}</span></span>`);
  const at = spreadOf(q.page);
  b.onclick = () => leap(at);
  spots.push({ at, b });
  return b;
}

function rows(cls: string, list: HTMLElement[]): HTMLElement {
  const box = el("div", cls);
  box.append(...list);
  return box;
}

function part(name: string, n: number, titled: boolean, ...nodes: HTMLElement[]): void {
  const sec = el("section", "");
  if (titled) sec.append(el("h3", "", `${name}<i>${n} 篇</i>`));
  sec.append(...nodes);
  papers.append(sec);
  const b = el("button", "", `${name}<small>${n}</small>`);
  const first = !parts.length;
  b.onclick = () => {
    sheet.scrollTo({ top: first ? 0 : sec.offsetTop, behavior: reduce.matches ? "auto" : "smooth" });
  };
  jumps.append(b);
  parts.push({ sec, b });
}

if (data.stories.length) {
  const leads = data.stories.length > MOST_LEADS ? LEADS_WHEN_MANY : data.stories.length;
  const top = rows(`lead n${leads}`, data.stories.slice(0, leads).map((q) => entry("f", q)));
  const more = data.stories.slice(leads).map((q) => entry("t", q));
  part("Featured", data.stories.length, false, top, ...(more.length ? [rows("two", more)] : []));
}
if (data.interested !== null) {
  spots.push({ at: spreadOf(data.interested), b: null });
  part("Interested", data.notes.length, true, rows("notes", data.notes.map((q) => entry("t", q))));
}
if (data.skim !== null) {
  spots.push({ at: spreadOf(data.skim), b: null });
  part("Skim", data.shorts.length, true, rows("notes", data.shorts.map((q) => entry("t", q))));
}
if (data.related !== null) {
  const pips: HTMLElement[] = [];
  for (let at = spreadOf(data.related); at <= spreadOf(data.last); at++) {
    const b = el("button", "pip");
    b.title = `${2 * at + 1}–${2 * at + 2}`;
    b.onclick = () => leap(at);
    spots.push({ at, b });
    pips.push(b);
  }
  part("Related", data.counts.related, true, rows("pips", pips));
}
if (data.counts.out) {
  const b = el("button", "out", `Dropped<small>${data.counts.out} ↗</small>`);
  b.onclick = () => location.assign(data.dropped);
  jumps.append(b);
}

const isRead = (date: string) => date === data.date || stored(POSITION + date) !== null;

function revealDate(): void {
  const current = calendar.querySelector<HTMLElement>(".cur");
  if (current) calendar.scrollTop = Math.max(0, current.offsetTop - calendar.clientHeight / 2);
}

function drawDates(): void {
  const available = new Set(dates);
  const months = new Set(dates.toReversed().map((date) => date.slice(0, 7)));
  const sections = [];
  for (const month of months) {
    const { y, m } = day(month + "-01");
    const days = el("div", "dd", [...WEEK_FROM_MONDAY].map((name) => `<em>${name}</em>`).join(""));
    const blanks = (new Date(Date.UTC(y, m - 1, 1)).getUTCDay() + 6) % 7;
    for (let k = 0; k < blanks; k++) days.append(el("span", ""));
    const length = new Date(Date.UTC(y, m, 0)).getUTCDate();
    for (let d = 1; d <= length; d++) {
      const date = `${month}-${two(d)}`;
      if (!available.has(date)) {
        days.append(el("span", "", String(d)));
        continue;
      }
      const b = el("button", date === data.date ? "cur" : isRead(date) ? "" : "new", String(d));
      b.setAttribute("aria-label", date);
      if (date === data.date) b.setAttribute("aria-current", "date");
      b.onclick = () => { if (date !== data.date) switchIssue(dates.indexOf(date), false); };
      days.append(b);
    }
    const box = el("div", "mo", `<h4>${y} 年 ${m} 月</h4>`);
    box.append(days);
    sections.push(box);
  }
  calendar.replaceChildren(...sections);
  if (planOn) revealDate();
}

function fadeIn(box: HTMLElement, duration: number): void {
  if (!reduce.matches) box.animate([{ opacity: 0 }, { opacity: 1 }], { duration, easing: "ease-out" });
}

let peekAt: Element | null = null;
let peekWait = 0;

function hidePeek(): void {
  clearTimeout(peekWait);
  peekAt = null;
  peek.classList.remove("show");
}

function showPeek(plate: Element): void {
  const src = plate.querySelector("img")!;
  const ratio = src.naturalWidth / src.naturalHeight;
  if (!ratio) return;
  const w = Math.min(PEEK.width, PEEK.height * ratio);
  const h = w / ratio;
  const outer = { w: w + PEEK.frame, h: h + PEEK.frame };
  const k = K();
  const o = plan.getBoundingClientRect();
  const r = plate.getBoundingClientRect();
  const left = (r.left - o.left) / k;
  const right = (r.right - o.left) / k;
  const middle = ((r.top + r.bottom) / 2 - o.top) / k;
  const big = peek.querySelector("img")!;
  big.src = src.src;
  big.style.width = `${w}px`;
  big.style.height = `${h}px`;
  peek.style.left = `${right + PEEK.gap + outer.w <= PLAN.width - PEEK.side ? right + PEEK.gap : left - PEEK.gap - outer.w}px`;
  peek.style.top = `${Math.max(PEEK.edge, Math.min(PLAN.height - PEEK.edge - outer.h, middle - outer.h / 2))}px`;
  peek.classList.add("show");
}
sheet.addEventListener("pointerover", (e) => {
  const plate = e.pointerType === "touch" ? null : (e.target as Element).closest(".t .pl");
  if (plate === peekAt) return;
  const open = peek.classList.contains("show");
  clearTimeout(peekWait);
  if (!plate) {
    hidePeek();
    return;
  }
  peekAt = plate;
  if (open) showPeek(plate);
  else peekWait = window.setTimeout(() => showPeek(plate), PEEK_DELAY);
});
sheet.addEventListener("pointerleave", hidePeek);
sheet.addEventListener("click", hidePeek);
sheet.addEventListener(
  "scroll",
  () => {
    hidePeek();
    markPart();
  },
  { passive: true },
);

function setPlan(on: boolean): void {
  if (on === planOn) return;
  planOn = on;
  clearTimeout(planGone);
  hideTip();
  hidePeek();
  if (on) {
    const cur = spots.findLast((q) => q.at <= V[tgt]!);
    for (const q of spots) q.b?.classList.toggle("here", q === cur);
    plan.hidden = false;
    revealDate();
    markPart();
    sheet.focus({ preventScroll: true });
  } else {
    readingDate = data.date;
    planGone = window.setTimeout(() => { plan.hidden = true; }, reduce.matches ? 0 : PLAN_OUT_MS);
  }
  plan.classList.toggle("open", on);
}

const pb = el("button", "grid", "<i></i>");
pb.title = "版面总览 (G)";
pb.setAttribute("aria-label", "版面总览");
function togglePlan(): void {
  const origin = dates.indexOf(readingDate);
  setPlan(!planOn);
  if (!planOn && origin >= 0 && origin !== issue) switchIssue(origin, false);
}
pb.onclick = togglePlan;
dots.append(pb);
const fullscreen = () => void (document.fullscreenElement ? document.exitFullscreen() : root.requestFullscreen()).catch(() => {});
if (document.fullscreenEnabled) {
  const fb = el("button", "fs", "<i></i>");
  fb.title = "全屏 (Shift+F)";
  fb.setAttribute("aria-label", "全屏");
  fb.onclick = fullscreen;
  dots.append(fb);
}
for (const q of SECS) {
  const b = el("button", "d", q.name);
  b.onclick = () => leap(q.at);
  dots.append(b);
}
if (data.counts.out) {
  const b = el("button", "x", "Dropped ↗");
  b.onclick = () => location.assign(data.dropped);
  dots.append(b);
}
dots.append(count, backButton);

addEventListener("keydown", (e) => {
  if (e.metaKey || e.ctrlKey || e.altKey) return;
  if (zoomFrom) {
    if (e.key === "Escape" || e.key === " " || e.key === "Enter") {
      e.preventDefault();
      closeZoom();
    }
    return;
  }
  if (e.key === "Escape" && tipFor) hideTip();
  else if ((e.key === "Escape" && planOn) || e.key === "g" || e.key === "G") togglePlan();
  else if (e.key === "[") switchIssue(issue - 1, false);
  else if (e.key === "]") switchIssue(issue + 1, false);
  else if (e.key === "F" && e.shiftKey && document.fullscreenEnabled) fullscreen();
  else if (e.key === "f" || e.key === "F") {
    hudOn = !hudOn;
    hud.hidden = !hudOn;
    showHud();
  } else if (e.key === "Backspace") {
    e.preventDefault();
    goBack();
  } else if (planOn) return;
  else if (e.key === "ArrowRight" || e.key === " ") {
    e.preventDefault();
    go(tgt + 1);
  } else if (e.key === "ArrowLeft") go(tgt - 1);
});

function fit(): void {
  const k = Math.min((innerWidth - BOOK.roomX) / BOOK.width, (innerHeight - BOOK.roomY) / BOOK.height);
  root.style.setProperty("--k", String(k));
  root.style.setProperty("--span", `${(innerWidth + BOOK.width * k) / 2 + SLIDE_GAP}px`);
}
addEventListener("resize", () => {
  fit();
  if (glf) {
    glf.resize();
    draw();
  }
});
addEventListener("pageshow", (e) => {
  if (e.persisted) busy = false;
});
function skipTransition(e: Event): void {
  const transition = (e as Swap).viewTransition;
  if (!transition) return;
  transition.ready.catch(() => {});
  transition.skipTransition();
}
addEventListener("pageswap", (e) => {
  if (!busy || planOn) skipTransition(e);
});
fit();
glf?.resize();

function issueOf(list: readonly string[]): void {
  dates = [...new Set([...list, data.date])].sort();
  issue = dates.indexOf(data.date);
  stamp();
}

fetch("/api/dates")
  .then((response) => (response.ok ? (response.json() as Promise<{ dates: string[]; counts: typeof counts }>) : null))
  .then((answer) => {
    if (!answer) return;
    counts = { ...answer.counts, [data.date]: data.counts };
    issueOf(answer.dates);
  })
  .catch(() => {});

function linkedSpread(): number | null {
  const ref = location.hash.slice(1);
  const page = data.refs[ref];
  if (page && page > 0) return spreadOf(page);
  return /^[1-9]\d*$/.test(ref) ? Math.min(N, Number(ref)) - 1 : null;
}

addEventListener("hashchange", () => {
  const spread = linkedSpread();
  if (spread !== null) leap(spread);
});
const start = linkedSpread() ?? Number(stored(POSITION + data.date));
let entered: Entry | null = null;
try {
  entered = JSON.parse(sessionStorage.getItem(ENTER) ?? "null") as Entry | null;
  sessionStorage.removeItem(ENTER);
} catch {}
if (entered) counts = { ...entered.counts, [data.date]: data.counts };
issueOf(entered?.dates ?? []);
jump(Math.max(0, Math.min(N - 1, start || 0)));
if (entered) root.style.setProperty("--turn", String(entered.turn));
if (entered?.plan) {
  readingDate = entered.plan;
  plan.style.transition = "none";
  setPlan(true);
  void plan.offsetWidth;
  plan.style.transition = "";
}
let slides = entered !== null && !entered.plan;
addEventListener("pagereveal", (e) => {
  if (entered?.plan) fadeIn(papers, 260);
  if (!slides) skipTransition(e);
  slides = false;
});
const clock = backdrop(document.getElementById("stage")!, data.backdrop, () => air.size > 0 || !!drag, reduce.matches, entered?.time ?? 0);

async function warmFigures(): Promise<void> {
  for (const img of [...document.images]) if (img.src) await img.decode().catch(() => {});
}
void warmFigures();

if (glf)
  new MutationObserver((records) => {
    const hit = new Set<number>();
    for (const record of records) {
      const target = record.target instanceof Element ? record.target : record.target.parentElement;
      const page = target?.closest<HTMLElement>(".page");
      if (page && !target!.closest(".ghost")) hit.add(pageNo(page));
    }
    for (const n of hit) glf.refresh(n);
  }).observe(book, { subtree: true, childList: true, attributes: true, characterData: true });
