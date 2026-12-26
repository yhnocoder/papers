import { createHash } from 'node:crypto'
import { mkdir, readFile, writeFile } from 'node:fs/promises'
import { createRequire } from 'node:module'
import { join, resolve, basename } from 'node:path'
import { blocks, plain } from '../../../packages/press/src/markup.ts'

const [site, editionPath, figures, output, icon] = process.argv.slice(2)
if (!output) throw new Error('capture.mjs <built site> <edition.json> <figures> <output> [icon.svg]')
const { chromium } = createRequire(resolve(import.meta.dirname, '../../../packages/press/package.json'))('playwright-core')
const issue = JSON.parse(await readFile(editionPath))
const papers = new Map(issue.papers.map(p => [p.basic.id, p]))
const images = new Map()
for (const paper of issue.papers) {
  const note = (paper.featured ?? paper.interested)?.note
  for (const [file, image] of Object.entries(note?.figures ?? {})) {
    const body = await readFile(join(figures, file))
    if (createHash('sha256').update(body).digest('hex') !== image.sha256) throw new Error(file)
    images.set(file, body)
  }
}
const html = await readFile(join(site, issue.date, 'index.html'))
const pages = join(output, icon ? 'Pages' : issue.date)
const web = join(output, 'Web')
await mkdir(pages, { recursive: true })
if (icon) await mkdir(web, { recursive: true })
const browser = await chromium.launch({ args: ['--enable-unsafe-swiftshader'] })
try {
  const page = await browser.newPage({ viewport: { width: 1512, height: 982 }, deviceScaleFactor: 2, reducedMotion: 'reduce', locale: 'zh-CN' })
  const origin = 'http://magazine.invalid'
  const errors = []
  page.on('pageerror', e => errors.push(e.message))
  await page.route('**/*', async route => {
    const url = new URL(route.request().url())
    if (url.origin !== origin) return route.abort()
    const name = basename(url.pathname)
    if (url.pathname === '/') return route.fulfill({ body: html, contentType: 'text/html; charset=utf-8' })
    if (url.pathname === '/api/dates') return route.fulfill({ json: { dates: [issue.date], counts: {} } })
    if (url.pathname.startsWith('/assets/')) return route.fulfill({ path: join(site, '_assets', name) })
    if (images.has(name)) return route.fulfill({ body: images.get(name), contentType: 'image/png' })
    errors.push(url.pathname)
    return route.abort()
  })
  async function openSpread(first) {
    await page.goto(origin + '/?spread=' + first + '#' + ((first + 1) / 2))
    await page.evaluate(async () => {
      await document.fonts.ready
      await Promise.all([...document.images].filter(i => i.src).map(i => i.decode().catch(() => { throw Error(i.src) })))
    })
    await page.waitForSelector('#bg.on', { timeout: 8000 })
    await page.waitForFunction(first => document.querySelector('.onL .folio span')?.textContent === String(first), first)
    await page.waitForFunction(() => !document.querySelector('.ghost[data-on]') ||
      [...document.querySelectorAll('.onL .left .ghost[data-on],.onR .right .ghost[data-on]')].every(g=>g.classList.contains('in')))
    if (errors.length) throw new Error(errors.join('\n'))
  }
  for (const first of icon ? [3, 1, 9, 19, 21, 33] : []) {
    await openSpread(first)
    await page.screenshot({ path: join(web, first + '.png'), animations: 'disabled' })
    if (first === 3) {
      await page.keyboard.press('g')
      await page.waitForSelector('#plan.open')
      await page.evaluate(async () => {
        await document.fonts.ready
        await Promise.all([...document.querySelectorAll('#plan img[src]')].map(img => img.decode()))
      })
      await page.screenshot({ path: join(web, 'Overview.png'), animations: 'disabled' })
    }
    console.log('Web', first, await page.locator('.ghost.in').count())
  }
  await page.setViewportSize({ width: 1280, height: 800 })
  await openSpread(icon ? 3 : 1)
  if (icon) await page.screenshot({ path: join(web, '3-small.png'), animations: 'disabled' })
  const plan = await page.evaluate(() => JSON.parse(document.getElementById('book-data').textContent))
  const metadata = {
    pages: plan.pages, date: issue.date,
    paperPages: Object.fromEntries(Object.entries(plan.refs).filter(([id, page]) => page > 0 && !id.startsWith('@'))),
    sections: { Briefing: 1, Featured: plan.stories[0]?.page, Interested: plan.interested ?? undefined, Related: plan.related ?? undefined },
    featuredCount: plan.stories.length, relatedCount: plan.counts.related, relatedLast: plan.last,
    articles: [...plan.stories, ...plan.notes].map(({id, page, title, summary, figure}) => ({
      id, page, title, summary, figure: figure ? basename(new URL(figure, origin).pathname) : null
    })),
    plates: {}, links: {}, references: {}, dropped: issue.papers.filter(p=>p.tier==='out').map(p=>({title:p.basic.title,id:p.basic.id}))
  }
  for (const [name, image] of images) await writeFile(join(pages, name), image)
  await page.setViewportSize({ width: 728, height: 920 })
  await page.addStyleTag({content: `
  html, body, #stage, .page { background:transparent!important }
  #stage > :not(#book), #book::before, #book::after, .stack, .ghost, .page::before, .page::after, body > :not(#stage) {display:none!important}
  #book, .spread, .page {transform:none!important;left:0!important;top:0!important;position:absolute!important}
  .plate img{opacity:0!important}
  .end .nx,.end .pv{display:none!important}
  #book .page {visibility:hidden!important} #book .page.capture {visibility:visible!important}
  `})
  for (let i=0; i<plan.pages; i++) {
    const { plates, links, heads, references } = await page.evaluate(i => {
      document.querySelector('.capture')?.classList.remove('capture')
      const sheet = document.querySelectorAll('.page')[i]
      sheet.classList.add('capture')
      const box = element => {
        const {x,y,width,height} = element.getBoundingClientRect()
        return [[x,y],[width,height]]
      }
      return {
        heads: [...sheet.querySelectorAll('.st-head.sm')].map(head => ({
          heading: box(head.querySelector('h2')),
          authors: head.querySelector('.by span').textContent,
          category: head.querySelector('.dir').textContent
        })),
        references: [...sheet.querySelectorAll('.ix i, .toc i')].filter(n => Number(n.textContent) > 0).map(n => ({
          frame: box(n), target: Number(n.textContent),
          section: n.closest('li')?.querySelector('small').textContent
        })),
        plates: [...sheet.querySelectorAll('.plate img')].map(img => ({
          file:new URL(img.src).pathname.split('/').pop(), frame:box(img),
          label:img.closest('figure').querySelector('figcaption b').textContent, caption:img.alt
        })),
        links: [...sheet.querySelectorAll('a[data-ref]')].map(a => ({
          frame:box(a), target:JSON.parse(document.getElementById('book-data').textContent).refs[a.dataset.ref]
        })).filter(l=>l.target>0)
      }
    }, i)
    const notes = metadata.articles.slice(plan.stories.length).filter(a => a.page === i+1)
    if (heads.length !== notes.length) throw Error(`Missing article heading on page ${i+1}`)
    notes.forEach((article, index) => {
      const paper = papers.get(article.id)
      const body = blocks(paper.interested.note.body).flatMap(block => {
        if (block.type === 'figure') return []
        if (block.type === 'list') return block.items.map(item => '· ' + plain(item))
        return [plain(block.content)]
      })
      article.note = { ...heads[index], english: paper.basic.title, body }
    })
    if (references.length) metadata.references[i+1] = references
    metadata.plates[i+1] = plates
    metadata.links[i+1] = links
    await page.screenshot({path:join(pages,(i+1) + '.png'), omitBackground:true, animations:'disabled'})
  }
  await writeFile(join(pages,'issue.json'), JSON.stringify(metadata))
  console.log('Pages', plan.pages)
  if (icon) {
    await page.setViewportSize({width:512,height:512})
    await page.setContent('<style>body{margin:0}svg{width:512px;height:512px}</style>'+await readFile(icon,'utf8'))
    await page.screenshot({path:join(output,'Icon.png'),omitBackground:true})
  }
} finally {
  await browser.close()
}
