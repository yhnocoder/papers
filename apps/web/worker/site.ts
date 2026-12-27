import { cameThroughAccess } from "./access.ts";
import { issues, publishedDates } from "./dates.ts";
import { ofDate, record, undecided } from "./feedback.ts";
import { library } from "../library.ts";
import { notFound, revalidated, stored, unchanging } from "./stored.ts";

const published = /^\/(\d{4}-\d{2}-\d{2}(?:\/[\w-][\w.-]*)*)\/?$/;
const named = /\.\w+$/;
const asset = /^\/assets\/([\w.-]+)$/;
const figure = /^\/editions\/(\d{4}-\d{2}-\d{2})\/([\w.-]+\.png)$/;
const translation = /^\/translations\/(\d{4}\.\d{4,5}v\d+)\.zh\.pdf$/;

async function answer(request: Request, env: Env): Promise<Response> {
  const url = new URL(request.url);
  const path = url.pathname;
  if (path === "/api/feedback" && request.method === "POST") {
    return record(request, env.FEEDBACK);
  }
  if (request.method !== "GET" && request.method !== "HEAD") {
    return new Response("Method not allowed\n", { status: 405, headers: { Allow: "GET, HEAD" } });
  }
  const issue = await library(
    url,
    async <T>(sql: string, ...params: string[]) => (await env.LIBRARY.prepare(sql).bind(...params).all<T>()).results,
    (key, immutable) => stored(request, env.ARCHIVE, key, immutable ? unchanging : revalidated),
  );
  if (issue) return issue;
  if (path === "/") {
    const latest = (await publishedDates(env.POOL)).at(-1);
    return latest ? Response.redirect(new URL(`/${latest}`, url).href, 302) : notFound();
  }
  if (path === "/api/dates") {
    return Response.json(await issues(env.POOL));
  }
  if (path === "/api/feedback") {
    return ofDate(url.searchParams.get("date"), env.FEEDBACK);
  }
  if (path === "/api/feedback/undecided") {
    return undecided(env.FEEDBACK);
  }
  let found = published.exec(path);
  if (found) {
    const file = named.test(found[1]!) ? found[1] : `${found[1]}/index.html`;
    return stored(request, env.POOL, `pages/${file}`, revalidated);
  }
  found = asset.exec(path);
  if (found) {
    return stored(request, env.POOL, `pages/_assets/${found[1]}`, unchanging);
  }
  found = figure.exec(path);
  if (found) {
    return stored(request, env.POOL, `editions/${found[1]}/${found[2]}`, url.searchParams.has("v") ? unchanging : revalidated);
  }
  found = translation.exec(path);
  if (found) {
    return stored(request, env.TRANSLATIONS, `papers/${found[1]}/${found[1]}.zh.pdf`, revalidated);
  }
  return notFound();
}

export async function serve(request: Request, env: Env): Promise<Response> {
  if (!(await cameThroughAccess(request, env))) {
    return new Response("Forbidden\n", { status: 403, headers: { "Content-Type": "text/plain; charset=utf-8" } });
  }
  const response = await answer(request, env);
  const headers = new Headers(response.headers);
  headers.set("X-Robots-Tag", "noindex, nofollow");
  headers.set("X-Content-Type-Options", "nosniff");
  return new Response(response.body, { status: response.status, headers });
}
