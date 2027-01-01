import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { join } from "node:path";
import { after, afterEach, before, beforeEach, test } from "node:test";
import { exportJWK, generateKeyPair, SignJWT } from "jose";
import { getPlatformProxy } from "wrangler";
import worker from "../worker/index.ts";

const site = "https://papers.example";
const teamDomain = "example-team.cloudflareaccess.com";
const audience = "4714c1358e65fe4b408ad6d432a5f878f08194bdb4752441fd56faefa9b2b6f2";

let platform: Awaited<ReturnType<typeof getPlatformProxy<Env>>>;
let signingKey: CryptoKey;
let foreignKey: CryptoKey;
const originalFetch = globalThis.fetch;

before(async () => {
  platform = await getPlatformProxy<Env>({ configPath: join(import.meta.dirname, "../wrangler.jsonc"), persist: false });
  for (const file of ["0001_magazines", "0002_publications"]) {
    const sql = await readFile(join(import.meta.dirname, `../../../packages/axv2/src/axv2/sql/migrations/library/${file}.sql`), "utf8");
    await platform.env.LIBRARY.batch(sql.split(";").map(s => s.trim()).filter(Boolean).map(s => platform.env.LIBRARY.prepare(s)));
  }
  const migration = await readFile(join(import.meta.dirname, "../../../packages/axv2/src/axv2/sql/migrations/feedback/0001_feedback.sql"), "utf8");
  for (const statement of migration.split(";").map((each) => each.replace(/\s+/g, " ").trim()).filter(Boolean)) {
    await platform.env.FEEDBACK.prepare(statement).run();
  }
  const team = await generateKeyPair("RS256");
  signingKey = team.privateKey;
  foreignKey = (await generateKeyPair("RS256")).privateKey;
  const published = { ...(await exportJWK(team.publicKey)), kid: "team-key", alg: "RS256", use: "sig" };
  globalThis.fetch = async (input, init) => {
    const request = new Request(input, init);
    assert.equal(request.url, `https://${teamDomain}/cdn-cgi/access/certs`);
    return Response.json({ keys: [published] });
  };
});

after(async () => {
  globalThis.fetch = originalFetch;
  await platform.dispose();
});

beforeEach(async () => {
  await platform.env.FEEDBACK.prepare("DELETE FROM feedback").run();
  await platform.env.LIBRARY.prepare("DELETE FROM publications").run();
});

afterEach(async () => {
  for (const bucket of [platform.env.POOL, platform.env.TRANSLATIONS, platform.env.ARCHIVE]) {
    const listed = await bucket.list();
    await bucket.delete(listed.objects.map((each) => each.key));
  }
});

function token(key: CryptoKey, claims: { issuer: string; audience: string }): Promise<string> {
  return new SignJWT({ email: "reader@example.com" })
    .setProtectedHeader({ alg: "RS256", kid: "team-key" })
    .setIssuer(claims.issuer)
    .setAudience(claims.audience)
    .setIssuedAt()
    .setExpirationTime("5m")
    .sign(key);
}

function behindAccess(): Env {
  return { ...platform.env, ACCESS_TEAM_DOMAIN: teamDomain, ACCESS_AUD: audience } as unknown as Env;
}

async function ask(path: string, init: RequestInit = {}): Promise<Response> {
  const headers = new Headers(init.headers);
  headers.set("Cf-Access-Jwt-Assertion", await token(signingKey, { issuer: `https://${teamDomain}`, audience }));
  return worker.fetch(new Request(`${site}${path}`, { ...init, headers }), behindAccess());
}

function submit(feedback: Record<string, unknown>): Promise<Response> {
  return ask("/api/feedback", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(feedback) });
}

const moved = {
  id: "0f6f2c1e-58a7-4a55-9d0c-3d8f4a8f1b11",
  date: "2026-12-10",
  paper: "2612.16829",
  title: "What Makes a Good Rubric Reward? Reinforcement Learning for Coding Agents Beyond Correctness",
  kind: "tier",
  tier: "interested",
  comment: null,
  created_at: "2026-12-19T08:00:00+08:00",
};

test("a request that did not come through Access is refused, whatever it carries", async () => {
  await platform.env.POOL.put("pages/2026-12-10/index.html", "<!doctype html>");
  const configured = behindAccess();
  const request = (headers: Record<string, string>) => new Request(`${site}/2026-12-10`, { headers });

  assert.equal((await worker.fetch(request({}), configured)).status, 403);
  const otherAudience = await token(signingKey, { issuer: `https://${teamDomain}`, audience: "another-application" });
  assert.equal((await worker.fetch(request({ "Cf-Access-Jwt-Assertion": otherAudience }), configured)).status, 403);
  const forged = await token(foreignKey, { issuer: `https://${teamDomain}`, audience });
  assert.equal((await worker.fetch(request({ "Cf-Access-Jwt-Assertion": forged }), configured)).status, 403);
});

test("a deployment whose Access settings were never filled in serves nobody", async () => {
  await platform.env.POOL.put("pages/2026-12-10/index.html", "<!doctype html>");
  const unconfigured = platform.env;

  assert.equal((await worker.fetch(new Request(`${site}/2026-12-10`), unconfigured)).status, 403);
  assert.equal((await worker.fetch(new Request("http://localhost:8787/2026-12-10"), unconfigured)).status, 200);
});

test("the front door leads to the latest published day, the dates are the days that have a page, and each day built with its counts brings them along", async () => {
  await platform.env.POOL.put("pages/2026-12-10/index.html", "<!doctype html><title>10</title>");
  await platform.env.POOL.put("pages/2026-12-10/counts.json", '{"featured":2,"interested":40,"related":77,"out":593}');
  await platform.env.POOL.put("pages/2026-12-11/index.html", "<!doctype html><title>11</title>");
  await platform.env.POOL.put("pages/_assets/site.3f9a1c0b7d2e4a65.css", "body{}");
  await platform.env.POOL.put("editions/2026-12-14/edition.json", "{}");

  assert.deepEqual(await (await ask("/api/dates")).json(), {
    dates: ["2026-12-10", "2026-12-11"],
    counts: { "2026-12-10": { featured: 2, interested: 40, related: 77, out: 593 } },
  });
  const front = await ask("/");
  assert.equal(front.status, 302);
  assert.equal(front.headers.get("Location"), `${site}/2026-12-11`);
  const page = await ask("/2026-12-10");
  assert.equal(await page.text(), "<!doctype html><title>10</title>");
  assert.match(page.headers.get("Content-Type") ?? "", /^text\/html/);
  assert.equal(page.headers.get("X-Robots-Tag"), "noindex, nofollow");
});

test("a page is fetched again only when it was rebuilt, while hashed assets are kept for good", async () => {
  await platform.env.POOL.put("pages/2026-12-10/index.html", "<!doctype html><title>first build</title>");
  await platform.env.POOL.put("pages/_assets/site.3f9a1c0b7d2e4a65.css", "body{}");

  const first = await ask("/2026-12-10");
  assert.equal(first.headers.get("Cache-Control"), "no-cache");
  const etag = first.headers.get("ETag") ?? "";
  assert.equal((await ask("/2026-12-10", { headers: { "If-None-Match": etag } })).status, 304);
  await platform.env.POOL.put("pages/2026-12-10/index.html", "<!doctype html><title>rebuilt after feedback</title>");
  const rebuilt = await ask("/2026-12-10", { headers: { "If-None-Match": etag } });
  assert.equal(rebuilt.status, 200);
  assert.match(await rebuilt.text(), /rebuilt after feedback/);

  const asset = await ask("/assets/site.3f9a1c0b7d2e4a65.css");
  assert.match(asset.headers.get("Cache-Control") ?? "", /immutable/);
  assert.match(asset.headers.get("Content-Type") ?? "", /^text\/css/);
});

const registeredTypes: Record<string, string> = {
  html: "text/html",
  css: "text/css",
  js: "text/javascript",
  json: "application/json",
  woff2: "font/woff2",
  webp: "image/webp",
};

function addressOf(built: string): string {
  return `/${built.replace(/^_assets\//, "assets/").replace(/\/?index\.html$/, "")}`;
}

test("every file a magazine build writes is served at the address its pages ask for, as its registered type", async () => {
  const built = (await readFile(join(import.meta.dirname, "fixtures/magazine-build-2026-12-10.txt"), "utf8")).split("\n").filter(Boolean);
  for (const file of built) await platform.env.POOL.put(`pages/${file}`, file);

  const unserved: string[] = [];
  for (const file of built) {
    const response = await ask(addressOf(file));
    const type = (response.headers.get("Content-Type") ?? "").split(";")[0];
    const body = await response.text();
    if (response.status !== 200 || body !== file || type !== registeredTypes[file.slice(file.lastIndexOf(".") + 1)]) {
      unserved.push(`${addressOf(file)} → ${response.status} ${type}`);
    }
  }
  assert.deepEqual(unserved, []);
});

test("figures come from the edition of their day and translations from the bucket of translations", async () => {
  await platform.env.POOL.put("editions/2026-12-10/2612.16829-drawn-reward.png", "png bytes");
  await platform.env.TRANSLATIONS.put("papers/2612.16829v1/2612.16829v1.zh.pdf", "0123456789");

  const figure = await ask("/editions/2026-12-10/2612.16829-drawn-reward.png?v=05fcdbca39ae72c5");
  assert.equal(await figure.text(), "png bytes");
  assert.equal(figure.headers.get("Content-Type"), "image/png");
  assert.match(figure.headers.get("Cache-Control") ?? "", /immutable/);
  assert.equal((await ask("/editions/2026-12-10/edition.json")).status, 404);

  const translation = await ask("/translations/2612.16829v1.zh.pdf");
  assert.equal(translation.headers.get("Content-Type"), "application/pdf");
  assert.equal(await translation.text(), "0123456789");
  const part = await ask("/translations/2612.16829v1.zh.pdf", { headers: { Range: "bytes=2-5" } });
  assert.equal(part.status, 206);
  assert.equal(part.headers.get("Content-Range"), "bytes 2-5/10");
  assert.equal(await part.text(), "2345");
  assert.equal((await ask("/translations/2612.17319v2.zh.pdf")).status, 404);
});

test("a feedback sent twice by a device that did not hear the answer is kept once", async () => {
  const first = await submit(moved);
  assert.equal(first.status, 200);
  const again = await submit(moved);
  assert.deepEqual(await again.json(), await first.json());

  const kept = (await (await ask("/api/feedback?date=2026-12-10")).json()) as { feedback: Record<string, unknown>[] };
  assert.equal(kept.feedback.length, 1);
  assert.deepEqual(kept.feedback[0], { ...moved, seq: kept.feedback[0].seq, created_at: "2026-12-19T00:00:00.000Z" });
  assert.deepEqual((await (await ask("/api/feedback?date=2026-12-11")).json()) as unknown, { feedback: [] });
});

test("feedback that Compose could not read is refused", async () => {
  assert.equal((await submit({ ...moved, tier: "dropped" })).status, 400);
  assert.equal((await submit({ ...moved, kind: "note_error", tier: null, comment: "  " })).status, 400);
  assert.equal((await submit({ ...moved, kind: "note_error", tier: "related", comment: "第二节的数字抄错了" })).status, 400);
  assert.equal((await submit({ ...moved, paper: "2612.16829v1" })).status, 400);
  assert.equal((await submit({ ...moved, created_at: "yesterday" })).status, 400);
  assert.equal((await submit({ ...moved, kind: "note_error", tier: null, comment: "第二节的数字抄错了" })).status, 200);
});

test("a paper waits for a decision only while its last move, by the time of the action, is unsure", async () => {
  const unsure = { ...moved, tier: "unsure" };
  await submit({ ...unsure, id: "a", paper: "2612.16829", created_at: "2026-12-19T01:00:00Z" });
  await submit({ ...unsure, id: "b", paper: "2612.17319", title: "Thinking collapse", created_at: "2026-12-19T03:00:00Z" });
  await submit({ ...moved, id: "c", paper: "2612.17319", tier: "related", created_at: "2026-12-19T02:00:00Z" });
  await submit({ ...unsure, id: "d", paper: "2612.15688", date: "2026-12-11", title: "AgentsOS", created_at: "2026-12-19T01:00:00Z" });
  await submit({ ...moved, id: "e", paper: "2612.15688", date: "2026-12-11", tier: "out", created_at: "2026-12-19T04:00:00Z" });
  await submit({ ...moved, id: "f", paper: "2612.16829", kind: "note_error", tier: null, comment: "图注和正文对不上", created_at: "2026-12-19T05:00:00Z" });

  const waiting = (await (await ask("/api/feedback/undecided")).json()) as { feedback: { paper: string }[] };
  assert.deepEqual(waiting.feedback.map((each) => each.paper), ["2612.16829", "2612.17319"]);
});

test("the Mac can download the current magazine while Web serves its last complete build", async () => {
  const { ARCHIVE, LIBRARY } = platform.env;
  const day = "2026-12-11";
  const revision = "c".repeat(64);
  const image = "a".repeat(64);
  const page = "b".repeat(64);
  const counts = { interested: 31, skim: 35, related: 52 };
  await LIBRARY.prepare("INSERT INTO publications(day,magazine_revision,web_revision,web_counts) VALUES(?,?,?,?)")
    .bind(day, revision, page, JSON.stringify(counts)).run();
  await ARCHIVE.put(`magazines/${revision}/magazine.json`, JSON.stringify({ date: day }));
  await ARCHIVE.put(`figures/${image}.png`, image);
  await ARCHIVE.put(`web/${page}/index.html`, "published");
  assert.deepEqual(await (await ask("/api/magazines")).json(), { issues: [{ date: day, revision }] });
  assert.deepEqual(await (await ask(`/magazines/${revision}/magazine.json`)).json(), { date: day });
  assert.equal(await (await ask(`/figures/${image}.png`)).text(), image);
  assert.equal((await ask("/")).headers.get("Location"), `${site}/${day}`);
  assert.equal(await (await ask(`/${day}`)).text(), "published");
  assert.deepEqual(await (await ask("/api/dates")).json(), { dates: [day], counts: { [day]: counts } });
  assert.equal((await ask(`/papers/2612.17319v1/${revision}.json`)).status, 404);
});
