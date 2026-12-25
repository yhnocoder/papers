import { readFileSync } from "node:fs";

export function rawEdition(): Record<string, unknown> & { papers: Record<string, unknown>[] } {
  return JSON.parse(readFileSync(new URL("./fixtures/edition-2026-12-10.json", import.meta.url), "utf8"));
}
