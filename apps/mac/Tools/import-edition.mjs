import { createHash } from 'node:crypto'
import { mkdir, readFile, writeFile } from 'node:fs/promises'
import { basename, join } from 'node:path'

const [folder, destination] = process.argv.slice(2)
const raw = await readFile(join(folder, 'edition.json'))
const { date, papers } = JSON.parse(raw)
if (!/^\d{4}-\d{2}-\d{2}$/.test(date)) throw new Error('Invalid issue date')
const files = new Map()
for (const paper of papers) {
  const note = (paper.featured ?? paper.interested)?.note
  for (const [file, image] of Object.entries(note?.figures ?? {})) {
    if (basename(file) !== file || file === 'edition.json' || file === 'issue.json') throw new Error(file)
    const data = await readFile(join(folder, file))
    if (createHash('sha256').update(data).digest('hex') !== image.sha256) throw new Error(file)
    files.set(file, data)
  }
}
const output = join(destination, date)
await mkdir(output, { recursive: true })
for (const [file, data] of files) await writeFile(join(output, file), data)
await writeFile(join(output, 'edition.json'), raw)
