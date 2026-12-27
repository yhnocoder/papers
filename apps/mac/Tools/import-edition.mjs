import { createHash } from 'node:crypto'
import { mkdir, readFile, writeFile } from 'node:fs/promises'
import { basename, join } from 'node:path'

const [input, figures, output] = process.argv.slice(2)
const { date, papers, terms, guides } = JSON.parse(await readFile(input))
if (!/^\d{4}-\d{2}-\d{2}$/.test(date)) throw new Error('Invalid issue date')
await mkdir(output, { recursive: true })
const articles = []
for (const { basic, tier, featured, interested, related, out } of papers) {
  const note = (featured ?? interested)?.note
  for (const [file, image] of Object.entries(note?.figures ?? {})) {
    if (basename(file) !== file || !file.endsWith('.png')) throw new Error(file)
    const data = await readFile(join(figures, file))
    if (createHash('sha256').update(data).digest('hex') !== image.sha256) throw new Error(file)
    await writeFile(join(output, file), data)
  }
  articles.push({ ...basic, tier, original_title: basic.title, ...note, summary: related?.summary ?? out.summary,
                  figures: note?.figures ?? {}, contexts: {} })
}
const glossary = Object.fromEntries(Object.entries(terms).map(([id, t]) =>
  [id, { name: t.term, english: t.en, definition: t.def }]))
await writeFile(join(output, 'magazine.json'), JSON.stringify({ schema: 1, date, papers: articles, guides, terms: glossary }))
