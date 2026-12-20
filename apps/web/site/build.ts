import { Assets, katexStylesheet, readEdition, type Edition } from "@papers/press";
import { measure, shoot, type Shot } from "@papers/press/driver";
import { build as bundle } from "esbuild";
import { mkdir, readFile, rm, writeFile } from "node:fs/promises";
import { createRequire } from "node:module";
import { dirname, extname, join } from "node:path";
import { parseArgs } from "node:util";
import { droppedHTML, pageSpecs, type FeaturedLayout } from "./content.ts";
import { FRAMES } from "./frame.ts";
import type { BookLayout, BookSource, LayoutInput, LayoutOutput } from "./layout/spec.ts";
import { bookHTML, bookSource, countsOf, COUNTS, droppedBookHTML, DROPPED, measureHTML, PRINT_TYPE, PRINTS, printHTML, SHEET } from "./magazine.ts";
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
  parts.push(await readFile(join(HERE, file), "utf8"));
  return assets.add(name, parts.join("\n"));
}

export interface Built {
  date: string;
  html: string;
  assets: Assets;
  prints: string | null;
  extra: Record<string, string>;
}

const PRINT_SCALE = 2;
const PRINT_QUALITY = 0.82;
const MEASURE_WIDTH = 1600;
const IMAGE_TYPES: Record<string, string> = { ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp" };

export async function printPages(built: Built, editionFolder: string): Promise<Shot | null> {
  if (!built.prints) return null;
  const figures = `/editions/${built.date}/`;
  return shoot({
    document: built.prints,
    resolve: async (path) => {
      const served = built.assets.served(path);
      if (served || !path.startsWith(figures)) return served;
      const file = decodeURIComponent(path.slice(figures.length));
      return { body: await readFile(join(editionFolder, file)), type: IMAGE_TYPES[extname(file)] ?? "application/octet-stream" };
    },
    selector: ".page",
    scale: PRINT_SCALE,
    quality: PRINT_QUALITY,
    sheet: { columns: SHEET.columns, tile: SHEET.tile },
  });
}

async function buildBook(edition: Edition, renderer: Renderer): Promise<Built> {
  const assets = new Assets(ASSET_PREFIX);
  const css = await stylesheet(assets, "book.css", "book.css");
  const runtime = assets.add("book.js", await script("browser/book.ts"));
  const backdrop = await assets.addFile(join(HERE, "oil.webp"));
  const layouts = await measure<BookSource, BookLayout>({
    document: measureHTML(css),
    script: await script("layout/magazine.ts"),
    resolve: (path) => assets.served(path),
    inputs: new Map([[MEASURE_WIDTH, bookSource(edition, renderer)]]),
  });
  const layout = layouts.get(MEASURE_WIDTH)!;
  return {
    date: edition.date,
    html: bookHTML({ edition, layout, stylesheet: css, script: runtime, backdrop }),
    assets,
    prints: printHTML(css, layout.pages),
    extra: { [join(DROPPED, "index.html")]: droppedBookHTML(edition, css), [COUNTS]: JSON.stringify(countsOf(edition)) },
  };
}

export async function buildPages(raw: unknown, featured: FeaturedLayout = "magazine"): Promise<Built> {
  const edition = readEdition(raw);
  const renderer = new Renderer(edition);
  if (featured === "magazine") return buildBook(edition, renderer);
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
  return { date: edition.date, html: shellHTML({ ...shell, script: runtime, frames }), assets, prints: null, extra: {} };
}

async function main(): Promise<void> {
  const { values } = parseArgs({ options: { edition: { type: "string" }, out: { type: "string" }, featured: { type: "string", default: "magazine" } } });
  if (!values.edition || !values.out) throw new Error("用法：npm run build:pages -- --edition <一期的目录> --out <输出目录> [--featured magazine|long|broadsheet]");
  if (!(FEATURED_LAYOUTS as readonly string[]).includes(values.featured)) throw new Error(`--featured 只能是 ${FEATURED_LAYOUTS.join("、")}，收到的是 ${values.featured}`);
  const started = performance.now();
  const built = await buildPages(JSON.parse(await readFile(join(values.edition, "edition.json"), "utf8")), values.featured as FeaturedLayout);
  await mkdir(join(values.out, built.date), { recursive: true });
  await writeFile(join(values.out, built.date, "index.html"), built.html);
  for (const [path, html] of Object.entries(built.extra)) {
    await mkdir(dirname(join(values.out, built.date, path)), { recursive: true });
    await writeFile(join(values.out, built.date, path), html);
  }
  await built.assets.write(join(values.out, ASSET_FOLDER));
  const shot = await printPages(built, values.edition);
  if (shot) {
    const folder = join(values.out, built.date, PRINTS);
    await rm(folder, { recursive: true, force: true });
    await mkdir(folder, { recursive: true });
    await Promise.all(shot.prints.map((print, i) => writeFile(join(folder, `${i + 1}.${PRINT_TYPE}`), print)));
    if (shot.sheet) await writeFile(join(folder, `${SHEET.name}.${PRINT_TYPE}`), shot.sheet);
  }
  console.log(`${built.date}：${join(values.out, built.date, "index.html")}，${built.assets.size} 个资源，用时 ${((performance.now() - started) / 1000).toFixed(1)} 秒`);
}

if (import.meta.main) await main();
