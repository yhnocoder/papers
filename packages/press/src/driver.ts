import { chromium, type Browser } from "playwright-core";
import type { Served } from "./assets.ts";
import { ENTRY } from "./engine.ts";

const ORIGIN = "http://press.invalid";
const VIEWPORT_HEIGHT = 1000;
const BLANK_PNG = Buffer.from("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNkYAAAAAYAAjCB0C8AAAAASUVORK5CYII=", "base64");

export interface Stage<I> {
  document: string;
  script: string;
  resolve(path: string): Served | undefined;
  inputs: ReadonlyMap<number, I>;
}

export function chromiumPath(): string | undefined {
  return process.env.CHROMIUM_EXECUTABLE || undefined;
}

async function runFrame<I, O>(browser: Browser, stage: Stage<I>, width: number, input: I): Promise<O> {
  const problems: string[] = [];
  const context = await browser.newContext({ viewport: { width, height: VIEWPORT_HEIGHT }, deviceScaleFactor: 1, locale: "zh-CN" });
  const page = await context.newPage();
  page.on("console", (message) => {
    if (message.type() === "error" || message.type() === "warning") problems.push(`console ${message.type()}: ${message.text()}`);
  });
  page.on("pageerror", (error) => problems.push(`page error: ${error.message}`));
  await page.route("**/*", async (route) => {
    const request = route.request();
    const url = new URL(request.url());
    if (url.origin !== ORIGIN) {
      problems.push(`request outside the stage: ${request.url()}`);
      return route.abort();
    }
    if (request.resourceType() === "image") return route.fulfill({ body: BLANK_PNG, contentType: "image/png" });
    if (url.pathname === "/") return route.fulfill({ body: stage.document, contentType: "text/html; charset=utf-8" });
    const served = stage.resolve(url.pathname);
    if (!served) {
      problems.push(`nothing served at ${url.pathname}`);
      return route.fulfill({ status: 404, body: "" });
    }
    return route.fulfill({ body: served.body, contentType: served.type });
  });
  try {
    await page.goto(`${ORIGIN}/`, { waitUntil: "load" });
    await page.addScriptTag({ content: stage.script });
    const out = (await page.evaluate(([entry, given]) => (globalThis as unknown as Record<string, (input: unknown) => Promise<unknown>>)[entry]!(given), [ENTRY, input] as const)) as O;
    if (problems.length) throw new Error(`排版 ${width} 时出了问题：\n${problems.join("\n")}`);
    return out;
  } finally {
    await context.close();
  }
}

export async function measure<I, O>(stage: Stage<I>): Promise<Map<number, O>> {
  const browser = await chromium.launch({ executablePath: chromiumPath() });
  try {
    const out = new Map<number, O>();
    for (const [width, input] of stage.inputs) out.set(width, await runFrame<I, O>(browser, stage, width, input));
    return out;
  } finally {
    await browser.close();
  }
}

export async function readDocument<T>(html: string, read: () => T): Promise<T> {
  const browser = await chromium.launch({ executablePath: chromiumPath() });
  try {
    const page = await browser.newPage();
    await page.route("**/*", (route) => route.abort());
    await page.setContent(html, { waitUntil: "domcontentloaded" });
    return await page.evaluate(read);
  } finally {
    await browser.close();
  }
}

export interface Sheet {
  columns: number;
  tile: number;
}

export interface Shots {
  document: string;
  resolve(path: string): Promise<Served | undefined>;
  selector: string;
  scale: number;
  quality: number;
  sheet: Sheet | null;
}

export interface Shot {
  prints: Buffer[];
  sheet: Buffer | null;
}

const SHOT_VIEWPORT = { width: 1600, height: 1000 };
const SHEET_CANVAS = "__pressSheet";

export async function shoot(shots: Shots): Promise<Shot> {
  const browser = await chromium.launch({ executablePath: chromiumPath() });
  const problems: string[] = [];
  try {
    const context = await browser.newContext({ viewport: SHOT_VIEWPORT, deviceScaleFactor: shots.scale, locale: "zh-CN" });
    const page = await context.newPage();
    page.on("console", (message) => {
      if (message.type() === "error" || message.type() === "warning") problems.push(`console ${message.type()}: ${message.text()}`);
    });
    page.on("pageerror", (error) => problems.push(`page error: ${error.message}`));
    await page.route("**/*", async (route) => {
      const url = new URL(route.request().url());
      if (url.origin !== ORIGIN) {
        problems.push(`request outside the stage: ${url.href}`);
        return route.abort();
      }
      if (url.pathname === "/") return route.fulfill({ body: shots.document, contentType: "text/html; charset=utf-8" });
      const served = await shots.resolve(url.pathname);
      if (!served) {
        problems.push(`nothing served at ${url.pathname}`);
        return route.fulfill({ status: 404, body: "" });
      }
      return route.fulfill({ body: served.body, contentType: served.type });
    });
    await page.goto(`${ORIGIN}/`, { waitUntil: "load" });
    await page.evaluate(async () => {
      for (;;) {
        document.body.getBoundingClientRect();
        await document.fonts.ready;
        if ([...document.fonts].every((face) => face.status !== "loading")) break;
      }
      await Promise.all([...document.images].map((img) => img.decode()));
    });
    const boxes = await page.evaluate((selector) => [...document.querySelectorAll(selector)].map((el) => {
      const r = el.getBoundingClientRect();
      return { x: r.left + scrollX, y: r.top + scrollY, width: r.width, height: r.height };
    }), shots.selector);
    const cdp = await context.newCDPSession(page);
    const prints: Buffer[] = [];
    for (const [i, box] of boxes.entries()) {
      const { data } = await cdp.send("Page.captureScreenshot", { format: "webp", quality: Math.round(shots.quality * 100), clip: { ...box, scale: shots.scale }, captureBeyondViewport: true });
      prints.push(Buffer.from(data, "base64"));
      if (shots.sheet)
        await page.evaluate(
          async ([image, sheet, at, total, name]) => {
            const bitmap = await createImageBitmap(await (await fetch(`data:image/webp;base64,${image}`)).blob());
            const height = Math.round((sheet.tile * bitmap.height) / bitmap.width);
            const store = globalThis as unknown as Record<string, OffscreenCanvas>;
            store[name] ??= new OffscreenCanvas(sheet.columns * sheet.tile, Math.ceil(total / sheet.columns) * height);
            const context = store[name].getContext("2d")!;
            context.imageSmoothingQuality = "high";
            context.drawImage(bitmap, (at % sheet.columns) * sheet.tile, Math.floor(at / sheet.columns) * height, sheet.tile, height);
          },
          [data, shots.sheet, i, boxes.length, SHEET_CANVAS] as const,
        );
    }
    const sheet =
      shots.sheet && boxes.length
        ? Buffer.from(
            await page.evaluate(
              async ([name, quality]) => {
                const blob = await (globalThis as unknown as Record<string, OffscreenCanvas>)[name]!.convertToBlob({ type: "image/webp", quality });
                if (blob.type !== "image/webp") throw new Error(`浏览器没有编出 WebP，编出的是 ${blob.type}`);
                const url = await new Promise<string>((done) => {
                  const reader = new FileReader();
                  reader.onload = () => done(String(reader.result));
                  reader.readAsDataURL(blob);
                });
                return url.slice(url.indexOf(",") + 1);
              },
              [SHEET_CANVAS, shots.quality] as const,
            ),
            "base64",
          )
        : null;
    if (problems.length) throw new Error(`渲染页面图片时出了问题：\n${problems.join("\n")}`);
    return { prints, sheet };
  } finally {
    await browser.close();
  }
}
