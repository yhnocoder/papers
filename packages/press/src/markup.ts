export type Inline =
  | { type: "text"; text: string }
  | { type: "strong"; children: Inline[] }
  | { type: "mark"; children: Inline[] }
  | { type: "term"; id: string; label: string | null }
  | { type: "paper"; id: string; label: string | null }
  | { type: "link"; label: string; href: string }
  | { type: "math"; tex: string; display: boolean }
  | { type: "code"; text: string };

export type Block =
  | { type: "paragraph"; content: Inline[] }
  | { type: "heading"; content: Inline[] }
  | { type: "list"; start: number | null; items: Inline[][] }
  | { type: "figure"; path: string; caption: Inline[] };

export const FORMULA = /\$\$(.+?)\$\$|\$([^$\n]+)\$/gs;
const IMAGE = /^!\[((?:\[\[.*?\]\]|[^\]])*)\]\(([^)\s]*)\)$/;
const HEADING = /^#{1,6}[ \t]+(.+?)[ \t#]*$/;
const ITEM = /^ {0,3}(?:([-*+])|(\d{1,9})[.)])[ \t]+(.*)$/;
const TOKEN = /(`+)([\s\S]*?[^`])\1(?!`)|\[\[@([^\]|]*)(?:\|([^\]]*))?\]\]|\[\[(?!@)([^\]|]+)(?:\|([^\]]+))?\]\]|\[([^\]\n]+)\]\((https:\/\/[^\s)]+)\)|(\*\*|==)|\\([!-/:-@[-`{-~])/g;
const SENTENCE_END = /[。；！？]+[」”’）)]*/g;
const WIDE = /[\u2e80-\u9fff\uf900-\ufaff\uff00-\uffef\u3000-\u303f]/;

type Delimiter = "**" | "==";
type Token = Inline | { type: "delimiter"; mark: Delimiter };

function joined(lines: string[]): string {
  return lines.reduce((text, line) => {
    const next = line.trim();
    if (!text) return next;
    const glue = WIDE.test(text.at(-1) ?? "") && WIDE.test(next[0] ?? "") ? "" : " ";
    return text + glue + next;
  }, "");
}

function tokens(text: string): Token[] {
  const out: Token[] = [];
  const pushText = (piece: string) => {
    if (!piece) return;
    const last = out.at(-1);
    if (last?.type === "text") last.text += piece;
    else out.push({ type: "text", text: piece });
  };
  let at = 0;
  for (const match of text.matchAll(TOKEN)) {
    pushText(text.slice(at, match.index));
    at = match.index + match[0].length;
    const [, ticks, code, paper, paperLabel, term, termLabel, label, href, delimiter, escaped] = match;
    if (ticks) {
      const inner = code ?? "";
      out.push({ type: "code", text: /^ .* $/s.test(inner) && inner.trim() ? inner.slice(1, -1) : inner });
    } else if (paper !== undefined) out.push({ type: "paper", id: paper.trim(), label: paperLabel || null });
    else if (term !== undefined) out.push({ type: "term", id: term.trim(), label: termLabel || null });
    else if (href) out.push({ type: "link", label: label!, href });
    else if (delimiter) out.push({ type: "delimiter", mark: delimiter as Delimiter });
    else pushText(escaped ?? "");
  }
  pushText(text.slice(at));
  return out;
}

function tokenized(text: string): Token[] {
  const out: Token[] = [];
  let at = 0;
  for (const match of text.matchAll(FORMULA)) {
    out.push(...tokens(text.slice(at, match.index)));
    at = match.index + match[0].length;
    const display = match[1] !== undefined;
    out.push({ type: "math", tex: display ? match[1]! : match[2]!, display });
  }
  out.push(...tokens(text.slice(at)));
  return out;
}

function appendText(into: Inline[], text: string): void {
  const last = into.at(-1);
  if (last?.type === "text") last.text += text;
  else if (text) into.push({ type: "text", text });
}

function appendAll(into: Inline[], items: Inline[]): void {
  for (const item of items) {
    if (item.type === "text") appendText(into, item.text);
    else into.push(item);
  }
}

export function inlines(text: string): Inline[] {
  const list = tokenized(text);
  const root: Inline[] = [];
  const open: { mark: Delimiter; children: Inline[] }[] = [];
  const current = () => open.at(-1)?.children ?? root;
  list.forEach((token, i) => {
    if (token.type !== "delimiter") {
      if (token.type === "text") appendText(current(), token.text);
      else current().push(token);
      return;
    }
    const depth = open.findLastIndex((frame) => frame.mark === token.mark);
    if (depth >= 0) {
      while (open.length > depth + 1) {
        const stray = open.pop()!;
        appendText(current(), stray.mark);
        appendAll(current(), stray.children);
      }
      const frame = open.pop()!;
      if (frame.children.length) current().push({ type: token.mark === "**" ? "strong" : "mark", children: frame.children });
      else appendText(current(), frame.mark + token.mark);
      return;
    }
    const closes = list.slice(i + 1).some((later) => later.type === "delimiter" && later.mark === token.mark);
    if (closes) open.push({ mark: token.mark, children: [] });
    else appendText(current(), token.mark);
  });
  while (open.length) {
    const stray = open.pop()!;
    appendText(current(), stray.mark);
    appendAll(current(), stray.children);
  }
  return root;
}

interface Pending {
  paragraph: string[] | null;
  list: { start: number | null; items: string[][] } | null;
}

function flush(pending: Pending, out: Block[]): void {
  if (pending.paragraph) out.push({ type: "paragraph", content: inlines(joined(pending.paragraph)) });
  if (pending.list) {
    const { start } = pending.list;
    const items = pending.list.items.map((lines) => inlines(joined(lines)));
    const previous = out.at(-1);
    if (previous?.type === "list" && (previous.start === null) === (start === null)) previous.items.push(...items);
    else out.push({ type: "list", start, items });
  }
  pending.paragraph = null;
  pending.list = null;
}

export function blocks(text: string): Block[] {
  const out: Block[] = [];
  for (const chunk of text.split(/\n[ \t]*\n/)) {
    const pending: Pending = { paragraph: null, list: null };
    for (const line of chunk.split("\n")) {
      if (!line.trim()) continue;
      const heading = HEADING.exec(line.trim());
      const item = ITEM.exec(line);
      const figure = IMAGE.exec(line.trim());
      if (heading) {
        flush(pending, out);
        out.push({ type: "heading", content: inlines(heading[1]!) });
      } else if (figure && !pending.paragraph && !pending.list) {
        out.push({ type: "figure", path: figure[2]!, caption: inlines(figure[1]!.trim()) });
      } else if (item) {
        const start = item[2] === undefined ? null : Number(item[2]);
        if (pending.list && (pending.list.start === null) === (start === null)) pending.list.items.push([item[3]!]);
        else {
          flush(pending, out);
          pending.list = { start, items: [[item[3]!]] };
        }
      } else if (pending.list) pending.list.items.at(-1)!.push(line);
      else (pending.paragraph ??= []).push(line);
    }
    flush(pending, out);
  }
  return out;
}

export function sentences(content: Inline[]): Inline[][] {
  const out: Inline[][] = [];
  let current: Inline[] = [];
  const close = () => {
    if (current.length) out.push(current);
    current = [];
  };
  for (const item of content) {
    if (item.type !== "text") {
      current.push(item);
      continue;
    }
    let at = 0;
    for (const end of item.text.matchAll(SENTENCE_END)) {
      const stop = end.index + end[0].length;
      appendText(current, item.text.slice(at, stop));
      at = stop;
      close();
    }
    appendText(current, item.text.slice(at));
  }
  close();
  return out;
}

export function plain(content: readonly Inline[]): string {
  return content
    .map((item) => {
      switch (item.type) {
        case "text":
        case "code":
          return item.text;
        case "strong":
        case "mark":
          return plain(item.children);
        case "link":
          return item.label;
        case "term":
        case "paper":
          return item.label ?? item.id;
        case "math":
          return item.tex;
      }
    })
    .join("");
}
