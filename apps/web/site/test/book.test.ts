import assert from "node:assert/strict";
import { build as bundle } from "esbuild";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import { readEdition } from "@papers/press";
import { measure, readDocument } from "@papers/press/driver";
import { ENTRY } from "@papers/press/engine";
import { buildPages, type Built } from "../build.ts";
import { noteText } from "./notes.ts";

const FIXTURE = new URL("../../../../packages/press/test/fixtures/edition-2026-12-10.json", import.meta.url);
const raw = () => JSON.parse(readFileSync(FIXTURE, "utf8"));
const HALF_EM = 7.25;
const squash = (text: string) => text.replace(/\s+/g, "").replace(/·/g, "");

let once: Promise<Built> | null = null;
const book = () => (once ??= buildPages(raw(), "magazine"));

test("the book carries every Featured and Interested note whole, once, in order, and leaves Dropped papers to their own page", async () => {
  const edition = readEdition(raw());
  const built = await book();
  const shown = await readDocument(built.html, () => {
    const out: Record<string, string> = {};
    let paper: string | null = null;
    for (const page of document.querySelectorAll(".page"))
      for (const el of page.children) {
        if (el.matches(".kick")) paper = null;
        if (el.matches(".st-head")) paper = el.querySelector(".by .links a")!.textContent!.replace(/v\d+$/, "");
        if (!el.matches(".cols") || !paper) continue;
        for (const col of el.querySelectorAll(".col")) {
          const copy = col.cloneNode(true) as HTMLElement;
          for (const math of copy.querySelectorAll(".katex")) math.remove();
          out[paper] = (out[paper] ?? "") + copy.textContent;
        }
      }
    return { notes: out, text: document.getElementById("book")!.textContent! };
  });
  const noted = edition.papers.filter((paper) => paper.tier === "featured" || paper.tier === "interested");
  assert.ok(noted.length > 5);
  for (const paper of noted) assert.equal(squash(shown.notes[paper.basic.id] ?? ""), squash(noteText(edition, (paper.featured ?? paper.interested)!.note.body)), paper.basic.id);
  const dropped = edition.papers.filter((paper) => paper.tier === "out");
  assert.ok(dropped.length > 0);
  for (const paper of dropped) assert.ok(!shown.text.includes(paper.out.summary), paper.basic.id);
  const list = built.extra["dropped/index.html"]!;
  for (const paper of dropped) assert.equal(list.split(`id="p-${paper.basic.id}"`).length, 2, paper.basic.id);
});

test("the contents page and the Interested index give the page each paper's heading is printed on", async () => {
  const built = await book();
  const { listed, printed } = await readDocument(built.html, () => {
    const pages = [...document.querySelectorAll(".page")];
    const printed: Record<string, number> = {};
    pages.forEach((page, i) => {
      for (const head of page.querySelectorAll(".st-head")) printed[head.querySelector(".by .links a")!.textContent!.replace(/v\d+$/, "")] = i + 1;
    });
    const listed = [...document.querySelectorAll(".toc li, .ix")].flatMap((row) => {
      const ref = row.querySelector("a[data-ref]")?.getAttribute("data-ref");
      return ref && !ref.startsWith("@") ? [[ref, Number(row.querySelector("i")!.textContent)] as const] : [];
    });
    return { listed, printed };
  });
  assert.ok(listed.length >= Object.keys(printed).length);
  for (const [id, page] of listed) assert.equal(page, printed[id], id);
});

test("the contents and the bottom bar send the reader to the Interested and Related openers, each followed by its guide", async () => {
  const built = await book();
  const shown = await readDocument(built.html, () => {
    const pages = [...document.querySelectorAll(".page")];
    const opener = (name: string) => pages.findIndex((page) => page.querySelector(".opn h1")?.textContent === name) + 1;
    const guide = (name: string) => pages.findIndex((page) => page.querySelector(".kick")?.textContent === name) + 1;
    const plan = JSON.parse(document.getElementById("book-data")!.textContent!) as { interested: number; related: number };
    const toc = Object.fromEntries([...pages[0]!.querySelectorAll(".toc li")].flatMap((row) => {
      const ref = row.querySelector("a[data-ref]")?.getAttribute("data-ref");
      return ref?.startsWith("@") ? [[ref, Number(row.querySelector("i")!.textContent)]] : [];
    }));
    return { openers: [opener("Interested"), opener("Related")], guides: [guide("Interested 导读"), guide("Related 导读")], toc, plan };
  });
  const [interested, related] = shown.openers;
  assert.ok(interested! > 0 && related! > interested!);
  assert.deepEqual(shown.toc, { "@interested": interested, "@related": related });
  assert.deepEqual([shown.plan.interested, shown.plan.related], shown.openers);
  assert.deepEqual(shown.guides, [interested! + 1, related! + 1]);
});

test("a reader's browser keeps the build's line breaks even when its letters come out wider or narrower", async () => {
  const built = await book();
  const script = `globalThis[${JSON.stringify(ENTRY)}] = async (spacing) => {
    await document.fonts.ready;
    const style = document.createElement("style");
    style.textContent = ".page{letter-spacing:" + spacing + "px}";
    document.head.append(style);
    const range = document.createRange();
    return [...document.querySelectorAll("[data-lines]")].map((block) => {
      const rows = [];
      const walker = document.createTreeWalker(block, NodeFilter.SHOW_TEXT);
      for (let node = walker.nextNode(); node; node = walker.nextNode()) {
        if (node.parentElement.closest(".katex")) continue;
        for (let i = 0; i < node.data.length; i++) {
          if (/\\s/.test(node.data[i])) continue;
          range.setStart(node, i);
          range.setEnd(node, i + 1);
          const r = range.getClientRects()[0];
          if (r && !rows.some((top) => Math.abs(top - r.top) < r.height / 2)) rows.push(r.top);
        }
      }
      return [Number(block.getAttribute("data-lines")), rows.length];
    });
  };`;
  const page = built.html.replace(/<script src="[^"]+"><\/script>/, "");
  const counted = await measure<number, [number, number][]>({ document: page, script, resolve: (path) => built.assets.served(path), inputs: new Map([[1500, 0.4], [1600, -0.3]]) });
  for (const blocks of counted.values()) {
    assert.ok(blocks.length > 100);
    assert.deepEqual(blocks.filter(([frozen, shown]) => frozen !== shown), []);
  }
});

test("no English word or number is cut in two where a note goes on in the next column or on the next page", async () => {
  const built = await book();
  const joints = await readDocument(built.html, () => {
    const columns = [...document.querySelectorAll(".cols > .col")];
    return columns.flatMap((column, i) => {
      const next = columns.slice(i + 1).find((each) => each.childElementCount)?.firstElementChild;
      return column.lastElementChild && next?.matches("p.cont") ? [[column.lastElementChild.textContent!.slice(-12), next.textContent!.slice(0, 12)] as const] : [];
    });
  });
  assert.ok(joints.length > 20);
  assert.deepEqual(joints.filter(([before, after]) => /[A-Za-z0-9]$/.test(before) && /^[A-Za-z0-9]/.test(after)), []);
});

test("a full line of a note reaches the edge of its column, while the last line of a paragraph and a line left short by a long word keep their natural width", async () => {
  const built = await book();
  const script = `globalThis[${JSON.stringify(ENTRY)}] = async () => {
    await document.fonts.ready;
    for (const unseen of document.querySelectorAll(".katex-mathml")) unseen.remove();
    const range = document.createRange();
    const out = { flush: [], short: [] };
    for (const p of document.querySelectorAll(".cols > .col > p")) {
      const box = p.getBoundingClientRect();
      const ends = [...p.querySelectorAll("br, wbr")];
      const edges = [...ends, null];
      edges.forEach((end, k) => {
        range.setStart(p, 0);
        if (k) range.setStartAfter(ends[k - 1]);
        if (end) range.setEndBefore(end);
        else range.setEnd(p, p.childNodes.length);
        const rects = [...range.getClientRects()].filter((r) => r.width);
        if (!rects.length) return;
        const gap = box.right - Math.max(...rects.map((r) => r.right));
        const full = end ? end.tagName === "WBR" : p.classList.contains("cut");
        out[full ? "flush" : "short"].push([Math.round(gap * 10) / 10, range.toString()]);
      });
    }
    return out;
  };`;
  const page = built.html.replace(/<script src="[^"]+"><\/script>/, "");
  const lines = (await measure<null, Record<"flush" | "short", [number, string][]>>({ document: page, script, resolve: (path) => built.assets.served(path), inputs: new Map([[1500, null]]) })).get(1500)!;
  assert.ok(lines.flush.length > 300 && lines.short.length > 30);
  const blankEnd = (line: string) => (/[，。、；：！？）」』》”’]$/.test(line) ? HALF_EM : 0);
  assert.deepEqual(lines.flush.filter(([gap, line]) => gap > 1.5 || gap < -1.5 - blankEnd(line)), []);
  assert.ok(lines.short.filter(([gap]) => gap > 1.5).length > lines.short.length * 0.9);
});

test("a formula that wraps between its parts stays inside the column at any width once its line breaks are frozen", async () => {
  const built = await book();
  const bundled = await bundle({
    stdin: { contents: `import { freezeLines } from "@papers/press/columns"; globalThis.freezeLines = freezeLines;`, resolveDir: import.meta.dirname },
    bundle: true,
    format: "iife",
    write: false,
  });
  const script = `${bundled.outputFiles[0]!.text};globalThis[${JSON.stringify(ENTRY)}] = async () => {
    await document.fonts.ready;
    const stage = document.querySelector(".cols > .col");
    const out = { formulas: 0, over: [] };
    for (const source of [...document.querySelectorAll(".cols > .col > p")].filter((p) => p.querySelector(".katex"))) {
      for (const added of source.querySelectorAll("br, wbr, .room")) added.remove();
      source.removeAttribute("data-lines");
      for (let width = 180; width <= 330; width += 3) {
        const p = source.cloneNode(true);
        p.normalize();
        p.style.width = width + "px";
        document.body.classList.add("measuring");
        stage.replaceChildren(p);
        globalThis.freezeLines(stage, "p", ".col>p");
        document.body.classList.remove("measuring");
        const right = p.getBoundingClientRect().right;
        for (const base of p.querySelectorAll(".katex .katex-base")) {
          out.formulas++;
          const over = base.getBoundingClientRect().right - right;
          if (over > 1) out.over.push([width, Math.round(over), base.textContent]);
        }
      }
    }
    return out;
  };`;
  const page = built.html.replace(/<script src="[^"]+"><\/script>/, "");
  const { formulas, over } = (await measure<null, { formulas: number; over: [number, number, string][] }>({ document: page, script, resolve: (path) => built.assets.served(path), inputs: new Map([[1500, null]]) })).get(1500)!;
  assert.ok(formulas > 100);
  assert.deepEqual(over, []);
});

test("a frozen line break leaves a link or highlight that opens the next line whole on that line", async () => {
  const built = await book();
  const stranded = await readDocument(built.html, () =>
    [...document.querySelectorAll("[data-lines] :is(br, wbr)")].flatMap((br) => {
      let previous = br.previousSibling;
      while (previous instanceof Text && !previous.data.trim()) previous = previous.previousSibling;
      return br.parentElement!.hasAttribute("data-lines") || previous ? [] : [br.parentElement!.outerHTML.slice(0, 80)];
    }),
  );
  assert.deepEqual(stranded, []);
});

test("a page never shows before its figures are decoded, which would flash an empty plate", async () => {
  const figures = [...(await book()).html.matchAll(/<div class="plate"><img [^>]*>/g)].map(([tag]) => tag);
  assert.ok(figures.length > 5);
  assert.deepEqual(figures.filter((tag) => !tag.includes('decoding="sync"')), []);
});

test("the book's stylesheet refers only to files the build ships, so the paper grain is not left at a path nothing serves", async () => {
  const built = await book();
  const sheet = /<link rel="stylesheet" href="([^"]+)">/.exec(built.html)![1]!;
  const css = built.assets.served(sheet)!.body.toString("utf8");
  const urls = [...css.matchAll(/url\(\s*(['"]?)([^'")]+)\1\s*\)/g)].map((match) => match[2]!).filter((url) => !url.startsWith("data:"));
  for (const name of ["paper", "crease"]) assert.ok(urls.some((url) => new RegExp(`/${name}\\.[0-9a-f]+\\.webp$`).test(url)), name);
  for (const url of urls) assert.ok(built.assets.served(url), url);
});

test("building the same edition twice gives the same page", async () => {
  const again = await buildPages(raw(), "magazine");
  const first = await book();
  assert.equal(again.html, first.html);
  assert.deepEqual(again.extra, first.extra);
});

test("the right page visibly drops below the spine during pickup and gives the reader its original text back", async () => {
  const built = await book();
  const bundled = await bundle({
    stdin: {
      resolveDir: import.meta.dirname,
      contents: `
        import { bentPage } from "../browser/bent-page.ts";
        import { PageBlock } from "../browser/page-block.ts";
        import { STEP } from "../browser/cover.ts";
        import { projection, smooth } from "../browser/room-camera.ts";
        globalThis[${JSON.stringify(ENTRY)}] = () => {
          const book = document.querySelector("#book");
          const page = book.querySelector(".onR > .right");
          const block = new PageBlock(false, book.querySelectorAll(".spread").length);
          const paper = bentPage(book);
          document.documentElement.classList.add("carrying");
          for (let t = 0; t <= .56; t += STEP) block.step(smooth(t / 1.42), Math.PI * smooth((t - .1) / .68));
          const rect = { left: 0, top: 0, width: 1280, height: 720 };
          const matrix = projection(2, rect, 1280, 720, 658 / 920, .56 / 1.42);
          book.style.transform = "matrix3d(" + matrix.join(",") + ")";
          paper.render(block, matrix, .56 / 1.42);
          const top = selector => book.querySelector(selector).getBoundingClientRect().top;
          const drop = top(".bent > :last-child") - top(".bent > :first-child");
          paper.clear();
          return { drop, restored: !book.querySelector(".bent") && page.checkVisibility({visibilityProperty:true}) };
        };`,
    },
    bundle: true,
    format: "iife",
    write: false,
  });
  const result = await measure<null, { drop: number; restored: boolean }>({
    document: built.html.replace(/<script src="[^"]+"><\/script>/, ""),
    script: bundled.outputFiles[0]!.text,
    resolve: (path) => built.assets.served(path),
    inputs: new Map([[1280, null]]),
  });
  const { drop, restored } = result.get(1280)!;
  assert.ok(drop > 0);
  assert.ok(restored);
});
