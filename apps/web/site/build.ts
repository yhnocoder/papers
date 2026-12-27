import { Assets, katexStylesheet, readEdition, readMagazine, type Edition } from "@papers/press";
import { measure } from "@papers/press/driver";
import { build as bundle } from "esbuild";
import { mkdir, readFile, writeFile } from "node:fs/promises";
import { createRequire } from "node:module";
import { dirname, join } from "node:path";
import { parseArgs } from "node:util";
import { droppedHTML, pageSpecs, type FeaturedLayout } from "./content.ts";
import { FRAMES } from "./frame.ts";
import type { BookLayout, BookSource, LayoutInput, LayoutOutput } from "./layout/spec.ts";
import { bookHTML, bookSource, magazineSource, COUNTS, droppedBookHTML, DROPPED, measureHTML } from "./magazine.ts";
import { Renderer } from "./render.ts";
import { shellHTML } from "./template.ts";

const HERE = import.meta.dirname;
const FEATURED_LAYOUTS = ["long", "broadsheet", "magazine"] as const satisfies readonly FeaturedLayout[];
const ASSET_PREFIX = "/assets/";
const ASSET_FOLDER = "_assets";
const FONTS = [
  { file: "@fontsource-variable/noto-serif-sc/wght.css", family: "Noto Serif SC" },
  { file: "@fontsource-variable/noto-sans-sc/wght.css", family: "Noto Sans SC" },
  { file: "@fontsource-variable/newsreader/standard.css", family: "Newsreader" },
  { file: "@fontsource-variable/newsreader/standard-italic.css", family: "Newsreader" },
];

const resolveModule = createRequire(import.meta.url).resolve;

async function script(entry: string): Promise<string> {
  const result = await bundle({
    entryPoints: [join(HERE, entry)],
    bundle: true,
    format: "iife",
    target: "es2022",
    minify: true,
    legalComments: "none",
    write: false,
    logLevel: "silent",
  });
  return result.outputFiles[0]!.text;
}

async function stylesheet(assets: Assets, file: string, name: string): Promise<string> {
  const parts: string[] = [];
  for (const font of FONTS) {
    const path = resolveModule(font.file);
    const css = (await readFile(path, "utf8")).replace(/font-family:\s*'[^']+'/g, `font-family: "${font.family}"`);
    parts.push(await assets.stylesheet(css, dirname(path)));
  }
  parts.push(await assets.stylesheetFile(katexStylesheet()));
  parts.push(await assets.stylesheetFile(join(HERE, file)));
  return assets.add(name, parts.join("\n"));
}

export interface Built {
  date: string;
  html: string;
  assets: Assets;
  extra: Record<string, string>;
}

const MEASURE_WIDTH = 1600;

export function buildMagazine(raw: unknown): Promise<Built> {
  const magazine = readMagazine(raw);
  const { source, terms } = magazineSource(magazine);
  return buildBook(magazine.date, source, terms);
}

async function buildBook(date: string, source: BookSource, terms: Edition["terms"], legacy?: Edition): Promise<Built> {
  const assets = new Assets(legacy ? ASSET_PREFIX : "/press/");
  const css = await stylesheet(assets, "book.css", "book.css");
  const runtime = assets.add("book.js", await script("browser/book.ts"));
  const backdrop = await assets.addFile(join(HERE, "oil.webp"));
  const layouts = await measure<BookSource, BookLayout>({
    document: measureHTML(css),
    script: await script("layout/magazine.ts"),
    resolve: (path) => assets.served(path),
    inputs: new Map([[MEASURE_WIDTH, source]]),
  });
  const layout = layouts.get(MEASURE_WIDTH)!;
  const offline = legacy ? null : await assets.addFile(join(HERE, "browser/offline.js"));
  const figures = [...source.notes, ...source.shorts].flatMap((s) => s.items.flatMap((item) => item.kind === "fig" ? [item.src] : []));
  const resources = offline ? [...assets.urls, ...new Set(figures)] : [];
  return {
    date,
    html: bookHTML({ date, terms, source, layout, offline, resources, stylesheet: css, script: runtime, backdrop }),
    assets,
    extra: {
      ...(legacy ? { [join(DROPPED, "index.html")]: droppedBookHTML(legacy, css) } : {}),
      [COUNTS]: JSON.stringify(source.counts),
    },
  };
}

export async function buildPages(raw: unknown, featured: FeaturedLayout = "magazine"): Promise<Built> {
  const edition = readEdition(raw);
  const renderer = new Renderer(edition);
  if (featured === "magazine") return buildBook(edition.date, bookSource(edition, renderer), edition.terms, edition);
  const pages = pageSpecs(edition, renderer, featured);
  const dropped = droppedHTML(edition, renderer, pages.at(-1)?.tier ?? null);
  const assets = new Assets(ASSET_PREFIX);
  const css = await stylesheet(assets, "style.css", "site.css");
  const runtime = assets.add("page.js", await script("browser/page.ts"));
  const shell = { edition, renderer, pages, dropped, stylesheet: css };
  const frames = await measure<LayoutInput, LayoutOutput>({
    document: shellHTML({ ...shell, script: null, frames: new Map() }),
    script: await script("layout/index.ts"),
    resolve: (path) => assets.served(path),
    inputs: new Map(FRAMES.map((frame) => [frame, { frame, pages }])),
  });
  return { date: edition.date, html: shellHTML({ ...shell, script: runtime, frames }), assets, extra: {} };
}

async function main(): Promise<void> {
  const { values } = parseArgs({ options: { magazine: { type: "string" }, edition: { type: "string" }, out: { type: "string" }, featured: { type: "string", default: "magazine" } } });
  if (Boolean(values.edition) === Boolean(values.magazine) || !values.out) throw new Error("用法：npm run build:pages -- (--magazine <magazine.json> | --edition <一期的目录>) --out <输出目录> [--featured magazine|long|broadsheet]");
  if (!(FEATURED_LAYOUTS as readonly string[]).includes(values.featured)) throw new Error(`--featured 只能是 ${FEATURED_LAYOUTS.join("、")}，收到的是 ${values.featured}`);
  const started = performance.now();
  const built = values.magazine
    ? await buildMagazine(JSON.parse(await readFile(values.magazine, "utf8")))
    : await buildPages(JSON.parse(await readFile(join(values.edition!, "edition.json"), "utf8")), values.featured as FeaturedLayout);
  await mkdir(join(values.out, built.date), { recursive: true });
  await writeFile(join(values.out, built.date, "index.html"), built.html);
  for (const [path, html] of Object.entries(built.extra)) {
    await mkdir(dirname(join(values.out, built.date, path)), { recursive: true });
    await writeFile(join(values.out, built.date, path), html);
  }
  await built.assets.write(join(values.out, ASSET_FOLDER));
  console.log(`${built.date}：${join(values.out, built.date, "index.html")}，${built.assets.size} 个资源，用时 ${((performance.now() - started) / 1000).toFixed(1)} 秒`);
}

if (import.meta.main) await main();
