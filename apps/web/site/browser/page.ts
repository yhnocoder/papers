import { frameFor, MAX_SHEET, MAX_ZOOM, setFrame, type Frame } from "../frame.ts";

const GRAIN = 220;
const SCROLL_MARGIN = 70;
const PAGES = ["featured", "interested", "related", "dropped"] as const;
type Place = (typeof PAGES)[number];

const root = document.documentElement;
const wrap = document.querySelector<HTMLElement>(".wrap")!;
const pages = document.getElementById("pages")!;
const mast = document.getElementById("mast")!;
const front = wrap.dataset.front as Place;
let mounted: Frame | null = null;
let shown: Place | null = null;

const zoomNow = () => parseFloat(getComputedStyle(root).getPropertyValue("--zoom")) || 1;
const dockWidth = (name: string) => parseFloat(getComputedStyle(root).getPropertyValue(name)) || 0;

function alignGrain(): void {
  const zoom = zoomNow();
  let top = wrap.offsetTop;
  for (const el of wrap.children as HTMLCollectionOf<HTMLElement>) {
    if (!el.offsetParent) continue;
    el.style.setProperty("--gx", `${-(wrap.offsetLeft + parseFloat(getComputedStyle(el).marginLeft)) / zoom}px`);
    el.style.setProperty("--gy", `${-top / zoom}px`);
    top += el.offsetHeight * zoom;
  }
}

function applyZoom(): void {
  const frame = frameFor(innerWidth);
  const room = root.clientWidth - dockWidth("--side") - dockWidth("--sideL");
  const zoom = Math.min(MAX_ZOOM, room / frame);
  setFrame(root, frame);
  root.style.setProperty("--zoom", String(zoom));
  root.style.setProperty("--shift", `${dockWidth("--sideL") + Math.max(0, (room - Math.min(frame, MAX_SHEET) * zoom) / 2)}px`);
  root.style.setProperty("--gs", `${GRAIN / zoom}px`);
  if (mounted !== frame) mount(frame);
  alignGrain();
  placeBook();
}

function mount(frame: Frame): void {
  const template = document.getElementById(`frame-${frame}`) as HTMLTemplateElement;
  for (const old of pages.querySelectorAll("[data-framed]")) old.remove();
  pages.prepend(template.content.cloneNode(true));
  mounted = frame;
  shown = null;
  route();
}

function parse(): { place: Place; target: string | null } {
  const [place, ...rest] = decodeURIComponent(location.hash.replace(/^#\/?/, "")).split("/");
  const known = PAGES.find((each) => each === place && pages.querySelector(`[data-page="${each}"]`));
  return { place: known ?? front, target: known ? rest.join("/") || null : null };
}

const WHEEL_QUIET = 220;
const WHEEL_MIN = 4;
const MIN_EDGE = 44;
const DOTS_ROOM = 22;
const BAR_REACH = 6;
const bar = document.getElementById("bar")!;
const folio = document.getElementById("folio")!;
let spread = 0;
let wheelLocked = false;
let wheelQuiet = 0;

function openBook(): { section: HTMLElement; book: HTMLElement; track: HTMLElement; count: number } | null {
  const section = pages.querySelector<HTMLElement>("[data-book]:not([hidden])");
  const book = section?.querySelector<HTMLElement>(".book");
  if (!section || !book) return null;
  return { section, book, track: book.querySelector<HTMLElement>(".track")!, count: Number(book.dataset.spreads) };
}

function placeBook(): void {
  const open = openBook();
  if (!open) return;
  const stage = open.section.querySelector<HTMLElement>(".stage")!;
  const width = open.book.offsetWidth;
  const height = open.book.offsetHeight;
  const room = stage.clientHeight - DOTS_ROOM;
  const scale = Math.min(stage.clientWidth / width, room / height);
  const left = (stage.clientWidth - width * scale) / 2;
  open.book.style.transform = `translate(${left}px,${(room - height * scale) / 2}px) scale(${scale})`;
  stage.style.setProperty("--edge", `${Math.max(MIN_EDGE, left)}px`);
}

function display(spreads: readonly HTMLElement[], index: number): void {
  spreads.forEach((el, i) => (el.inert = i !== index));
}

function showSpread(index: number, animate: boolean): void {
  const open = openBook();
  if (!open) return;
  const next = Math.max(0, Math.min(open.count - 1, index));
  const spreads = [...open.track.querySelectorAll<HTMLElement>(":scope > [data-spread]")];
  if (!animate) open.track.style.transition = "none";
  open.track.style.transform = `translateX(${-next * open.book.offsetWidth}px)`;
  if (!animate) {
    void open.track.offsetWidth;
    open.track.style.transition = "";
  }
  display(spreads, next);
  spread = next;
  open.section.querySelector<HTMLButtonElement>(".flip-prev")!.disabled = spread === 0;
  open.section.querySelector<HTMLButtonElement>(".flip-next")!.disabled = spread === open.count - 1;
  folio.textContent = `对开 ${spread + 1} / ${open.count}`;
  const dots = open.section.querySelector<HTMLElement>(".dots")!;
  if (dots.childElementCount !== open.count)
    dots.replaceChildren(
      ...Array.from({ length: open.count }, (_, i) => {
        const dot = document.createElement("button");
        dot.type = "button";
        dot.dataset.spread = String(i);
        dot.setAttribute("aria-label", `对开 ${i + 1}`);
        return dot;
      }),
    );
  dots.querySelectorAll<HTMLElement>("button").forEach((dot, i) => (i === spread ? dot.setAttribute("aria-current", "true") : dot.removeAttribute("aria-current")));
}

function turnTo(index: number): void {
  const open = openBook();
  if (!open) return;
  const next = Math.max(0, Math.min(open.count - 1, index));
  if (next === spread) return;
  showSpread(next, true);
  location.replace(`#/${open.section.dataset.page}/${spread + 1}`);
}

const flip = (step: number) => turnTo(spread + step);

function setBar(open: boolean): void {
  root.classList.toggle("bar-open", open && root.classList.contains("booking"));
}

const barHeld = () => bar.contains(document.activeElement) || !document.getElementById("set")!.hidden;
const barInUse = () => bar.matches(":hover") || barHeld();

function bookRoute(target: string | null, changed: boolean): boolean {
  const open = openBook();
  root.classList.toggle("booking", open !== null);
  if (!open) root.classList.remove("bar-open");
  folio.hidden = open === null;
  if (!open) return false;
  placeBook();
  const numbered = target && /^\d+$/.test(target) ? Number(target) - 1 : null;
  const start = target && numbered === null ? document.getElementById(`p-${target}`)?.closest<HTMLElement>(".spread") : null;
  const index = numbered ?? (start ? Number(start.dataset.spread) - 1 : changed ? 0 : spread);
  showSpread(index, !changed);
  return true;
}

function route(): void {
  const { place, target } = parse();
  const changed = place !== shown;
  shown = place;
  for (const section of pages.querySelectorAll<HTMLElement>("[data-page]")) section.hidden = section.dataset.page !== place;
  const booking = bookRoute(target, changed);
  mast.hidden = place !== front || booking;
  if (booking) {
    for (const link of document.querySelectorAll<HTMLAnchorElement>("#eds .ed > a")) {
      if (link.dataset.page === place) link.setAttribute("aria-current", "page");
      else link.removeAttribute("aria-current");
    }
    return;
  }
  for (const link of document.querySelectorAll<HTMLAnchorElement>("#eds .ed > a")) {
    if (link.dataset.page === place) link.setAttribute("aria-current", "page");
    else link.removeAttribute("aria-current");
  }
  alignGrain();
  const el = target ? document.getElementById(`p-${target}`) : null;
  if (el) {
    scrollTo({ top: el.getBoundingClientRect().top + scrollY - SCROLL_MARGIN, behavior: "auto" });
    el.classList.remove("flash");
    void el.offsetWidth;
    el.classList.add("flash");
  } else if (changed) scrollTo(0, 0);
}

type Mode = "auto" | "light" | "dark";
type Paper = "y" | "x" | "w";

function stored(key: string): string | null {
  try {
    return localStorage.getItem(key);
  } catch {
    return null;
  }
}

function store(key: string, value: string | null): void {
  try {
    if (value === null) localStorage.removeItem(key);
    else localStorage.setItem(key, value);
  } catch {}
}

function syncSettings(): void {
  const paper = (root.dataset.paper ?? "y") as Paper;
  const mode = (root.dataset.theme ?? "auto") as Mode;
  for (const button of document.querySelectorAll<HTMLElement>("#set [data-paper]")) button.classList.toggle("on", button.dataset.paper === paper);
  for (const button of document.querySelectorAll<HTMLElement>("#set [data-mode]")) button.classList.toggle("on", button.dataset.mode === mode);
}

function setMode(mode: Mode): void {
  if (mode === "auto") delete root.dataset.theme;
  else root.dataset.theme = mode;
  store("theme", mode === "auto" ? null : mode);
  syncSettings();
}

function setPaper(paper: Paper): void {
  if (paper === "y") delete root.dataset.paper;
  else root.dataset.paper = paper;
  store("paper", paper);
  syncSettings();
}

function closePops(): void {
  document.getElementById("set")!.hidden = true;
  document.getElementById("gear")!.setAttribute("aria-expanded", "false");
}

document.addEventListener("click", (event) => {
  const target = event.target as Element;
  if (target.closest("#gear")) {
    const panel = document.getElementById("set")!;
    const open = panel.hidden;
    closePops();
    panel.hidden = !open;
    document.getElementById("gear")!.setAttribute("aria-expanded", String(open));
    return;
  }
  const paper = target.closest<HTMLElement>("#set [data-paper]");
  if (paper) return setPaper(paper.dataset.paper as Paper);
  const mode = target.closest<HTMLElement>("#set [data-mode]");
  if (mode) return setMode(mode.dataset.mode as Mode);
  const dot = target.closest<HTMLElement>(".dots [data-spread]");
  if (dot) return turnTo(Number(dot.dataset.spread));
  if (root.classList.contains("bar-open") && !target.closest("#bar")) setBar(false);
  const edge = target.closest<HTMLElement>(".flip");
  if (edge) return flip(edge.classList.contains("flip-prev") ? -1 : 1);
  if (target.closest("#theme")) {
    const dark = root.dataset.theme ? root.dataset.theme === "dark" : matchMedia("(prefers-color-scheme: dark)").matches;
    return setMode(dark ? "light" : "dark");
  }
  const group = target.closest<HTMLElement>("[data-dg]");
  if (group) {
    event.preventDefault();
    document.getElementById(`dg-${group.dataset.dg}`)?.scrollIntoView({ behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth" });
    return;
  }
  if (!target.closest(".pop")) closePops();
});

const FLIP_KEYS: Record<string, number> = { ArrowRight: 1, ArrowLeft: -1, PageDown: 1, PageUp: -1, " ": 1 };

document.addEventListener("keydown", (event) => {
  const booking = root.classList.contains("booking");
  if (event.key === "Escape") {
    closePops();
    if (booking && root.classList.contains("bar-open")) {
      if (bar.contains(document.activeElement)) (document.activeElement as HTMLElement).blur();
      setBar(false);
    }
  }
  if (!booking || event.ctrlKey || event.metaKey || event.altKey) return;
  if ((event.target as Element).closest?.("input,textarea,select,[contenteditable]")) return;
  if (event.key === "/") {
    event.preventDefault();
    setBar(true);
    document.getElementById("q")!.focus({ preventScroll: true });
    return;
  }
  const step = FLIP_KEYS[event.key];
  if (step === undefined) return;
  event.preventDefault();
  flip(event.key === " " && event.shiftKey ? -1 : step);
});

addEventListener(
  "wheel",
  (event) => {
    if (!root.classList.contains("booking") || (event.target as Element).closest?.(".edp,.pop")) return;
    event.preventDefault();
    window.clearTimeout(wheelQuiet);
    wheelQuiet = window.setTimeout(() => (wheelLocked = false), WHEEL_QUIET);
    const delta = Math.abs(event.deltaY) >= Math.abs(event.deltaX) ? event.deltaY : event.deltaX;
    if (wheelLocked || Math.abs(delta) < WHEEL_MIN) return;
    wheelLocked = true;
    flip(Math.sign(delta));
  },
  { passive: false },
);

addEventListener("mousemove", (event) => {
  if (!root.classList.contains("booking")) return;
  if (event.clientY <= BAR_REACH) setBar(true);
  else if (root.classList.contains("bar-open") && event.clientY > bar.getBoundingClientRect().bottom + BAR_REACH && !barInUse()) setBar(false);
});
bar.addEventListener("mouseleave", () => barHeld() || setBar(false));
bar.addEventListener("focusin", () => setBar(true));
bar.addEventListener("focusout", () => window.setTimeout(() => barInUse() || setBar(false)));

const heights = new ResizeObserver((entries) => {
  for (const { target } of entries) (target as HTMLElement).style.setProperty("--h", `${(target as HTMLElement).offsetHeight}px`);
  alignGrain();
});
for (const el of wrap.children) heights.observe(el);

addEventListener("resize", applyZoom);
addEventListener("hashchange", route);
syncSettings();
applyZoom();
