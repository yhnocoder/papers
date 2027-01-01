type Query = <T>(sql: string, ...params: string[]) => Promise<T[]>;
type Read = (key: string, immutable: boolean) => Promise<Response>;

const dated = /^\/(\d{4}-\d{2}-\d{2})(?:\/index\.html|\/)?$/;
const content = /^\/(?:magazines\/[a-f0-9]{64}\/magazine\.json|figures\/[a-f0-9]{64}\.png)$/;
const asset = /^\/press\/([\w.-]+\.[a-f0-9]{12}\.\w+)$/;

export async function library(url: URL, query: Query, read: Read): Promise<Response | null> {
  const path = url.pathname;
  if (path === "/api/magazines") {
    const issues = await query("SELECT day AS date, magazine_revision AS revision FROM publications ORDER BY day DESC");
    return Response.json({ issues }, { headers: { "Cache-Control": "no-cache" } });
  }
  const glossary = /^\/api\/glossary\/(\d{4}-\d{2}-\d{2})$/.exec(path);
  if (glossary) {
    const rows = await query(
      `SELECT ref.id, t.name AS term, t.english AS en, t.definition AS def, p.revision, r.context
       FROM papers p JOIN paper_terms r ON p.paper=r.paper AND p.revision=r.revision JOIN terms t ON r.term_id=t.id
       JOIN terms ref ON ref.id=t.id OR ref.redirect_to=t.id WHERE p.day=?`,
      glossary[1]!,
    );
    return Response.json(rows, { headers: { "Cache-Control": "private, no-cache" } });
  }
  if (content.test(path)) return read(path.slice(1), true);
  const file = asset.exec(path)?.[1];
  if (file) {
    const response = await read(`assets/${file}`, true);
    if (/^offline\.[a-f0-9]{12}\.js$/.test(file)) response.headers.set("Service-Worker-Allowed", "/");
    return response;
  }
  const day = dated.exec(path)?.[1];
  if (day) {
    const [issue] = await query<{ web_revision: string }>("SELECT web_revision FROM publications WHERE day=?", day);
    if (issue?.web_revision) return read(`web/${issue.web_revision}/index.html`, false);
  }
  if (path === "/") {
    const [latest] = await query<{ day: string }>("SELECT day FROM publications WHERE web_revision IS NOT NULL ORDER BY day DESC LIMIT 1");
    if (latest) return Response.redirect(new URL(`/${latest.day}`, url).href, 302);
  }
  if (path === "/api/dates") {
    const results = await query<{ day: string; web_counts: string }>("SELECT day, web_counts FROM publications WHERE web_revision IS NOT NULL ORDER BY day");
    if (results.length) {
      const dates = results.map((row) => row.day);
      const counts = Object.fromEntries(results.map((row) => [row.day, JSON.parse(row.web_counts)]));
      return Response.json({ dates, counts }, { headers: { "Cache-Control": "no-cache" } });
    }
  }
  return null;
}
