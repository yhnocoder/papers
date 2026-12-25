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
