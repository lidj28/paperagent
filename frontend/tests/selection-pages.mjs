// Use the same text items and line breaks as the PDF.js reader.
// From the repo root run: node frontend/tests/selection-pages.mjs [target.json] [<arxiv-id>:<p1>,<p2> ...]
import { mkdir, readFile, writeFile } from 'node:fs/promises'
import { getDocument } from 'pdfjs-dist/legacy/build/pdf.mjs'
import { dirname, resolve } from 'node:path'

const [out = '.scratch/selection-live/pages.json', ...sources] = process.argv.slice(2)
if (!sources.length) {
  const needed = new Map()
  for (const fixture of ['cases', 'holdout', 'independent']) {
    const questions = JSON.parse(await readFile(`tests/fixtures/pdf_selection_${fixture}.json`, 'utf8'))
    for (const q of questions) {
      const [id, page] = q.page.split(':')
      if (!needed.has(id)) needed.set(id, new Set())
      needed.get(id).add(page)
    }
  }
  for (const [id, numbers] of needed) sources.push(id + ':' + [...numbers].join(','))
}
const pages = {}
for (const source of sources) {
  const [id, pageList] = source.split(':')
  if (!/^\d{4}\.\d{4,5}v\d+$/.test(id) || !/^\d+(,\d+)*$/.test(pageList)) {
    throw new Error('Expected arXiv id and one-based page numbers')
  }
  const file = resolve('data/pdfs/arxiv', 'arxiv_' + id + '.pdf')
  const pdf = await getDocument({
    data: new Uint8Array(await readFile(file)), isEvalSupported: false, verbosity: 0,
  }).promise
  try {
    const { info } = await pdf.getMetadata()
    for (const number of pageList.split(',').map(Number)) {
      const page = await pdf.getPage(number)
      const content = await page.getTextContent()
      const text = content.items.map(x => (x.str || '') + (x.hasEOL ? '\n' : '')).join('')
      pages[id + ':' + number] = { title: info.Title || id, text }
      page.cleanup()
    }
  } finally {
    await pdf.destroy()
  }
}
await mkdir(dirname(out), { recursive: true })
await writeFile(out, JSON.stringify(pages, null, 2))
console.log('Extracted', Object.keys(pages).length, 'PDF.js pages')
