import { MEDIA } from "@papers/press";
import { existsSync } from "node:fs";
import { homedir } from "node:os";
import { readFile } from "node:fs/promises";
import { createServer } from "node:http";
import { extname, isAbsolute, join, resolve } from "node:path";
import { DatabaseSync } from "node:sqlite";
import { parseArgs } from "node:util";
import { library } from "../library.ts";

const { positionals, values } = parseArgs({ allowPositionals: true, options: { port: { type: "string", default: "8788" } } });
if (positionals.length > 1) throw new Error("用法：npm run preview -- [本地书库] [--port 8788]");

async function libraryPath() {
  const path = positionals[0] || process.env.AXV_LIBRARY;
  if (path) return resolve(process.env.INIT_CWD ?? process.cwd(), path.replace(/^~\//, homedir() + "/"));
  const config = join(homedir(), ".config/axv/settings.json");
  if (existsSync(config)) {
    const settings = JSON.parse(await readFile(config, "utf8"));
    if (settings.library != null) {
      const folder = settings.library.replace(/^~\//, homedir() + "/");
      if (!isAbsolute(folder)) throw new Error("书库位置需要使用绝对路径");
      return folder;
    }
  }
  return join(homedir(), ".local/share/axv");
}

const root = await libraryPath();
const db = new DatabaseSync(join(root, "library.sqlite"), { readOnly: true });
const port = Number(values.port);
const origin = `http://127.0.0.1:${port}`;

async function read(key: string, immutable: boolean) {
  const body = await readFile(join(root, "objects", key));
  return new Response(body, { headers: {
    "Content-Type": MEDIA[extname(key)] ?? (key.endsWith(".json") ? "application/json" : "application/octet-stream"),
    "Cache-Control": immutable ? "private, max-age=31536000, immutable" : "no-cache",
  } });
}

createServer(async (request, response) => {
  if (request.headers.host !== `127.0.0.1:${port}` || !["GET", "HEAD"].includes(request.method!)) {
    response.writeHead(403).end();
    return;
  }
  try {
    const result = await library(new URL(request.url!, origin), async <T>(sql: string, ...params: string[]) =>
      db.prepare(sql).all(...params) as T[], read);
    if (!result) return void response.writeHead(404).end();
    response.writeHead(result.status, Object.fromEntries(result.headers));
    response.end(Buffer.from(await result.arrayBuffer()));
  } catch (error) {
    console.error(error);
    response.writeHead(500).end();
  }
}).listen(port, "127.0.0.1", () => console.log(origin));
