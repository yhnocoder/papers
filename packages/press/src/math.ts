import katex from "katex";
import { createRequire } from "node:module";
import { dirname, join } from "node:path";
import { FORMULA, type Inline } from "./markup.ts";

export const KATEX_VERSION = "0.19.1";

if (katex.version !== KATEX_VERSION) throw new Error(`press 需要 KaTeX ${KATEX_VERSION}，装的是 ${katex.version}`);

export function mathHTML(tex: string, display: boolean): string {
  return katex.renderToString(tex, { displayMode: display, throwOnError: true, output: "htmlAndMathml", strict: false });
}

export function katexStylesheet(): string {
  return join(dirname(createRequire(import.meta.url).resolve("katex")), "katex.min.css");
}

const ACCENTS: Record<string, string> = {
  '"': "\u0308",
  "'": "\u0301",
  "`": "\u0300",
  "^": "\u0302",
  "~": "\u0303",
  "=": "\u0304",
  ".": "\u0307",
  u: "\u0306",
  v: "\u030c",
  H: "\u030b",
  c: "\u0327",
  k: "\u0328",
  r: "\u030a",
};

const LETTERS: Record<string, string> = {
  ss: "ß",
  o: "ø",
  O: "Ø",
  ae: "æ",
  AE: "Æ",
  oe: "œ",
  OE: "Œ",
  aa: "å",
  AA: "Å",
  l: "ł",
  L: "Ł",
  i: "ı",
  j: "ȷ",
};

const ACCENTED = /\{?\\(["'`^~=.]|[uvHckr](?=[{\s]))\s*(?:\{\\?([A-Za-z])\}|\\?([A-Za-z]))\}?/g;
const NAMED = /\{?\\(ss|ae|AE|oe|OE|aa|AA|[oOlLij])(?![A-Za-z])\s*(?:\{\})?\}?/g;
const ESCAPED = /\\([&%_#{}$])/g;

export function latexText(source: string): string {
  return source
    .replace(ACCENTED, (_match, accent: string, braced?: string, bare?: string) => `${braced ?? bare}${ACCENTS[accent]}`.normalize("NFC"))
    .replace(NAMED, (_match, name: string) => LETTERS[name]!)
    .replace(/---/g, "—")
    .replace(/--/g, "–")
    .replace(/(?<!\\)[{}]/g, "")
    .replace(ESCAPED, "$1")
    .replace(/~/g, "\u00a0");
}

export function titleInlines(title: string): Inline[] {
  const guarded = title.replace(/\\\$/g, "\u0000");
  const text = (piece: string): Inline[] => (piece ? [{ type: "text", text: latexText(piece).replace(/\u0000/g, "$") }] : []);
  const out: Inline[] = [];
  let at = 0;
  for (const match of guarded.matchAll(FORMULA)) {
    out.push(...text(guarded.slice(at, match.index)));
    at = match.index + match[0].length;
    const display = match[1] !== undefined;
    out.push({ type: "math", tex: display ? match[1]! : match[2]!, display });
  }
  out.push(...text(guarded.slice(at)));
  return out;
}
