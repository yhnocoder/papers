import { Assets, katexStylesheet, readEdition } from "@papers/press";
import { measure } from "@papers/press/driver";
import { build as bundle } from "esbuild";
import { mkdir, readFile, writeFile } from "node:fs/promises";
import { createRequire } from "node:module";
import { dirname, join } from "node:path";
import { parseArgs } from "node:util";
import { droppedHTML, pageSpecs, type FeaturedLayout } from "./content.ts";
import { FRAMES } from "./frame.ts";
import type { LayoutInput, LayoutOutput } from "./layout/spec.ts";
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

async function stylesheet(assets: Assets): Promise<string> {
  const parts: string[] = [];
  for (const font of FONTS) {
    const path = resolveModule(font.file);
    const css = (await readFile(path, "utf8")).replace(/font-family:\s*'[^']+'/g, `font-family: "${font.family}"`);
    parts.push(await assets.stylesheet(css, dirname(path)));
  }
  parts.push(await assets.stylesheetFile(katexStylesheet()));
  parts.push(await readFile(join(HERE, "style.css"), "utf8"));
  return assets.add("site.css", parts.join("\n"));
}

export interface Built {
  date: string;
  html: string;
  assets: Assets;
}

export async function buildPages(raw: unknown, featured: FeaturedLayout = "long"): Promise<Built> {
  const edition = readEdition(raw);
  const renderer = new Renderer(edition);
  const pages = pageSpecs(edition, renderer, featured);
  const dropped = droppedHTML(edition, renderer, pages.at(-1)?.tier ?? null);
  const assets = new Assets(ASSET_PREFIX);
  const css = await stylesheet(assets);
  const runtime = assets.add("page.js", await script("browser/page.ts"));
  const shell = { edition, renderer, pages, dropped, stylesheet: css };
  const frames = await measure<LayoutInput, LayoutOutput>({
    document: shellHTML({ ...shell, script: null, frames: new Map() }),
    script: await script("layout/index.ts"),
    resolve: (path) => assets.served(path),
    inputs: new Map(FRAMES.map((frame) => [frame, { frame, pages }])),
  });
  return { date: edition.date, html: shellHTML({ ...shell, script: runtime, frames }), assets };
}

async function main(): Promise<void> {
  const { values } = parseArgs({ options: { edition: { type: "string" }, out: { type: "string" }, featured: { type: "string", default: "long" } } });
  if (!values.edition || !values.out) throw new Error("用法：npm run build:pages -- --edition <一期的目录> --out <输出目录> [--featured long|broadsheet|magazine]");
  if (!(FEATURED_LAYOUTS as readonly string[]).includes(values.featured)) throw new Error(`--featured 只能是 ${FEATURED_LAYOUTS.join("、")}，收到的是 ${values.featured}`);
  const started = performance.now();
  const built = await buildPages(JSON.parse(await readFile(join(values.edition, "edition.json"), "utf8")), values.featured as FeaturedLayout);
  await mkdir(join(values.out, built.date), { recursive: true });
  await writeFile(join(values.out, built.date, "index.html"), built.html);
  await built.assets.write(join(values.out, ASSET_FOLDER));
  console.log(`${built.date}：${join(values.out, built.date, "index.html")}，${built.assets.size} 个资源，用时 ${((performance.now() - started) / 1000).toFixed(1)} 秒`);
}

if (import.meta.main) await main();
