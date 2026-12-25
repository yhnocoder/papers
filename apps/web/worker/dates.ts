const pagesPrefix = "pages/";
const datedFolder = /^pages\/(\d{4}-\d{2}-\d{2})\/$/;

export async function publishedDates(pool: R2Bucket): Promise<string[]> {
  const dates: string[] = [];
  let cursor: string | undefined;
  do {
    const listed = await pool.list({ prefix: pagesPrefix, delimiter: "/", cursor });
    for (const folder of listed.delimitedPrefixes) {
      const date = datedFolder.exec(folder)?.[1];
      if (date) {
        dates.push(date);
      }
    }
    cursor = listed.truncated ? listed.cursor : undefined;
  } while (cursor);
  return dates.sort();
}

export async function issues(pool: R2Bucket): Promise<{ dates: string[]; counts: Record<string, unknown> }> {
  const dates = await publishedDates(pool);
  const counted = await Promise.all(dates.map(async (date) => [date, await (await pool.get(`${pagesPrefix}${date}/counts.json`))?.json()] as const));
  return { dates, counts: Object.fromEntries(counted.filter(([, counts]) => counts !== undefined)) };
}
