import { createHash } from "node:crypto";
import { mkdir, readFile, writeFile } from "node:fs/promises";
import { basename, dirname, extname, join, resolve } from "node:path";

export const MEDIA: Record<string, string> = {
  ".css": "text/css; charset=utf-8",
  ".js": "text/javascript; charset=utf-8",
  ".woff2": "font/woff2",
  ".html": "text/html; charset=utf-8",
  ".png": "image/png",
  ".webp": "image/webp",
};

export interface Served {
  body: Buffer;
  type: string;
}

const URL_IN_CSS = /url\(\s*(['"]?)([^'")]+)\1\s*\)/g;
const FONT_SOURCES = /(@font-face\s*\{[^}]*?\bsrc\s*:\s*)([^;}]+)/g;

function contentHash(body: Buffer): string {
  return createHash("sha256").update(body).digest("hex").slice(0, 12);
}

function topLevelCommas(list: string): string[] {
  const parts: string[] = [];
  let depth = 0;
  let start = 0;
  for (let i = 0; i < list.length; i++) {
    if (list[i] === "(") depth++;
    else if (list[i] === ")") depth--;
    else if (list[i] === "," && depth === 0) {
      parts.push(list.slice(start, i));
      start = i + 1;
    }
  }
  parts.push(list.slice(start));
  return parts.map((part) => part.trim());
}

function woff2Only(css: string): string {
  return css.replace(FONT_SOURCES, (_match, head: string, sources: string) => {
    const kept = topLevelCommas(sources).filter((source) => /\.woff2['"]?\s*\)/.test(source));
    if (!kept.length) throw new Error(`@font-face 没有 woff2 字体：${sources}`);
    return head + kept.join(",");
  });
}

export class Assets {
  readonly #files = new Map<string, Buffer>();
  readonly #prefix: string;

  constructor(prefix: string) {
    this.#prefix = prefix;
  }

  add(name: string, body: Buffer | string): string {
    const bytes = Buffer.isBuffer(body) ? body : Buffer.from(body);
    const extension = extname(name);
    const file = `${basename(name, extension)}.${contentHash(bytes)}${extension}`;
    const known = this.#files.get(file);
    if (known && !known.equals(bytes)) throw new Error(`两个不同的资源都叫 ${file}`);
    this.#files.set(file, bytes);
    return this.#prefix + file;
  }

  async addFile(path: string): Promise<string> {
    return this.add(basename(path), await readFile(path));
  }

  async stylesheet(css: string, from: string): Promise<string> {
    const pending = new Map<string, Promise<string>>();
    const text = woff2Only(css);
    for (const [, , target] of text.matchAll(URL_IN_CSS)) {
      if (!target || /^(data:|[a-z]+:\/\/|#|%23)/i.test(target) || pending.has(target)) continue;
      pending.set(target, this.addFile(resolve(from, target.split(/[?#]/)[0]!)));
    }
    const urls = new Map<string, string>();
    for (const [target, url] of pending) urls.set(target, await url);
    return text.replace(URL_IN_CSS, (match, _quote: string, target: string) => (urls.has(target) ? `url(${urls.get(target)})` : match));
  }

  async stylesheetFile(path: string): Promise<string> {
    return this.stylesheet(await readFile(path, "utf8"), dirname(path));
  }

  served(path: string): Served | undefined {
    if (!path.startsWith(this.#prefix)) return undefined;
    const file = this.#files.get(path.slice(this.#prefix.length));
    return file && { body: file, type: MEDIA[extname(path)] ?? "application/octet-stream" };
  }

  get urls(): string[] {
    return [...this.#files.keys()].sort().map((file) => this.#prefix + file);
  }

  get size(): number {
    return this.#files.size;
  }

  async write(folder: string): Promise<void> {
    await mkdir(folder, { recursive: true });
    for (const [file, body] of this.#files) await writeFile(join(folder, file), body);
  }
}
