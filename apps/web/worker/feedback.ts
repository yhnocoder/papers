const tiers = new Set(["featured", "interested", "related", "out", "unsure"]);
const datePattern = /^\d{4}-\d{2}-\d{2}$/;
const paperPattern = /^\d{4}\.\d{4,5}$/;
const columns = "seq, id, date, paper, title, kind, tier, comment, created_at";

interface Submitted {
  id: string;
  date: string;
  paper: string;
  title: string;
  kind: "tier" | "note_error";
  tier: string | null;
  comment: string | null;
  created_at: string;
}

function refused(reason: string): Response {
  return Response.json({ error: reason }, { status: 400 });
}

function text(value: unknown): value is string {
  return typeof value === "string" && value.trim().length > 0;
}

function read(body: unknown): Submitted | string {
  if (typeof body !== "object" || body === null) {
    return "the feedback must be a JSON object";
  }
  const { id, date, paper, title, kind, tier = null, comment = null, created_at } = body as Record<string, unknown>;
  if (!text(id)) {
    return "id must be the identifier the device gave this feedback";
  }
  if (!text(date) || !datePattern.test(date)) {
    return "date must be the edition the paper was shown in, as YYYY-MM-DD";
  }
  if (!text(paper) || !paperPattern.test(paper)) {
    return "paper must be an arXiv id without a version";
  }
  if (!text(title)) {
    return "title must be the title the paper was shown with";
  }
  if (!text(created_at) || Number.isNaN(Date.parse(created_at))) {
    return "created_at must be the time of the action in ISO 8601";
  }
  if (comment !== null && typeof comment !== "string") {
    return "comment must be text or null";
  }
  if (kind === "tier") {
    if (typeof tier !== "string" || !tiers.has(tier)) {
      return "a tier feedback must name one of featured, interested, related, out, unsure";
    }
    return { id, date, paper, title, kind, tier, comment, created_at };
  }
  if (kind === "note_error") {
    if (tier !== null) {
      return "a note_error feedback carries no tier";
    }
    if (!text(comment)) {
      return "a note_error feedback must say what is wrong in comment";
    }
    return { id, date, paper, title, kind, tier: null, comment, created_at };
  }
  return "kind must be tier or note_error";
}

export async function record(request: Request, database: D1Database): Promise<Response> {
  let body: unknown;
  try {
    body = await request.json();
  } catch {
    return refused("the feedback must be JSON");
  }
  const feedback = read(body);
  if (typeof feedback === "string") {
    return refused(feedback);
  }
  await database
    .prepare(
      "INSERT INTO feedback (id, date, paper, title, kind, tier, comment, created_at, received_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT (id) DO NOTHING",
    )
    .bind(
      feedback.id,
      feedback.date,
      feedback.paper,
      feedback.title,
      feedback.kind,
      feedback.tier,
      feedback.comment,
      new Date(feedback.created_at).toISOString(),
      new Date().toISOString(),
    )
    .run();
  const kept = await database.prepare(`SELECT ${columns} FROM feedback WHERE id = ?`).bind(feedback.id).first();
  return Response.json(kept);
}

export async function ofDate(date: string | null, database: D1Database): Promise<Response> {
  if (!date || !datePattern.test(date)) {
    return refused("date must be given as YYYY-MM-DD");
  }
  const found = await database.prepare(`SELECT ${columns} FROM feedback WHERE date = ? ORDER BY seq`).bind(date).all();
  return Response.json({ feedback: found.results });
}

export async function undecided(database: D1Database): Promise<Response> {
  const found = await database
    .prepare(
      `SELECT ${columns} FROM (
         SELECT *, ROW_NUMBER() OVER (PARTITION BY paper ORDER BY created_at DESC, seq DESC) AS recency
         FROM feedback WHERE kind = 'tier'
       ) WHERE recency = 1 AND tier = 'unsure' ORDER BY date DESC, paper`,
    )
    .all();
  return Response.json({ feedback: found.results });
}
