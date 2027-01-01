// python -m tests.discovery_browser --knowledge [--dist]
import assert from 'node:assert/strict'
import { resolve } from 'node:path'
import { chromium } from 'playwright-core'
import { createServer } from 'vite'

const [port, tmp, mode] = process.argv.slice(2)
const backend = 'http://127.0.0.1:' + port
const opts = { host: '127.0.0.1', port: 15143, open: false, proxy: { '/api': { target: backend, changeOrigin: true } } }
const config = {
  root: resolve('frontend'), configFile: resolve('frontend/vite.config.ts'), cacheDir: resolve(tmp, 'vite'),
  logLevel: 'error', server: opts,
}
const dist = mode === '--dist'
const server = dist ? null : await createServer(config)
let browser
try {
  await server?.listen()
  const home = dist ? backend + '/' : server.resolvedUrls.local[0]
  browser = await chromium.launch({ channel: 'chrome', headless: true })
  const page = await browser.newPage({ viewport: { width: 1440, height: 925 } })
  page.setDefaultTimeout(15000)
  page.setDefaultNavigationTimeout(30000)
  const errors = []
  page.on('pageerror', e => errors.push(e.message))
  await page.route('**/*', r => r.request().url().startsWith(home) ? r.continue() : r.abort())
  const requests = []
  page.on('request', r => {
    const path = new URL(r.url()).pathname
    if (path.startsWith('/api/kb/')) requests.push(path)
  })
  await page.goto(home + 'knowledge')
  const row = text => page.locator('.item-card').filter({ hasText: text })
  const completed = async text => row(text).locator('.item-tag.status.completed').waitFor()
  await completed('reference')
  await row('orphan').waitFor()
  assert.equal(await row('orphan').getByTitle('继续处理').count(), 1)
  assert.equal(requests.filter(x => x.endsWith('/orphan/progress')).length, 0)
  await row('orphan').hover()
  await row('orphan').getByTitle('继续处理').click()
  await completed('orphan')
  assert.equal(requests.filter(x => x.endsWith('/orphan/reprocess')).length, 1)
  await row('legacy').hover()
  await row('legacy').getByTitle('重试').click()
  await completed('legacy')
  await page.locator('.action-chip').filter({ hasText: '笔记' }).click()
  await page.getByPlaceholder('标题（可选）').fill('Freshly indexed note')
  await page.getByPlaceholder('输入笔记内容...').fill('New searchable notes')
  await page.locator('.input-card').getByRole('button', { name: '添加', exact: true }).click()
  await completed('Freshly indexed note')
  await page.reload()
  await completed('Freshly indexed note')
  assert.equal(await page.locator('.item-card.completed').count(), 4)
  assert.deepEqual(errors, [])
  console.log('PASS knowledge orphan resume, legacy retry, live note, persisted reload')
} finally {
  await browser?.close()
  await server?.close()
}
