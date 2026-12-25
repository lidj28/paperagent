// Run from the repository root with python -m tests.research_browser.
import assert from 'node:assert/strict'
import { chromium } from 'playwright-core'

const base = 'http://127.0.0.1:' + process.argv[2]
const browser = await chromium.launch({ channel: 'chrome', headless: true })
const page = await browser.newPage({ viewport: { width: 1440, height: 925 } })
page.setDefaultTimeout(10000)
const errors = []
page.on('pageerror', e => errors.push(String(e)))
page.on('response', r => {
  if (r.status() >= 400 && r.url().includes('/api/')) errors.push(r.status() + ' ' + r.url())
})
await page.route('**/*', route => {
  const url = new URL(route.request().url())
  // The detail page also asks for external citation and similar-paper lookups.
  if (/^\/api\/paper\/[^/]+\/(similar|citation-graph)$/.test(url.pathname)) {
    return route.fulfill({ json: { similar_papers: [], nodes: [], edges: [] } })
  }
  return url.origin === base || !url.protocol.startsWith('http') ? route.continue() : route.abort()
})
const button = name => page.getByRole('button', { name, exact: true })
const api = async path => {
  const resp = await page.request.get(base + '/api/' + path)
  assert.equal(resp.status(), 200, path)
  return resp.json()
}
const waitFor = async check => {
  for (let i = 0; i < 80; i++) {
    if (await check()) return
    await new Promise(resolve => setTimeout(resolve, 100))
  }
  assert.fail(String(check))
}

try {
  // Serving the UI must not swallow requests intended for the API.
  const unknown = await page.request.post(base + '/api/no-such-action')
  assert.equal(unknown.status(), 404)
  await page.goto(base + '/papers')
  await page.getByText('PAPER DISCOVERY', { exact: true }).waitFor()
  await page.locator('.paper-card-enhanced').first().waitFor()
  await page.goto(base + '/papers/demo-0')
  const note = page.getByLabel('论文笔记')
  const text = '用表征探测分析注意力头中的句法信息。'
  await note.fill(text)
  await button('保存笔记').click()
  await page.getByText('已保存', { exact: true }).first().waitFor()
  await page.reload()
  assert.equal(await note.inputValue(), text)
  assert.equal((await api('paper/demo-0/user-state')).notes, text)
  console.log('Saved note survives reload')

  const recommendations = base + '/papers?tab=recommended&matched=1'
  await page.goto(recommendations)
  const rows = page.locator('[data-paper-row]')
  await rows.first().waitFor()
  assert.match(await rows.first().innerText(), /Prob/)
  assert.ok(await page.getByLabel('仅看方向匹配').isChecked())
  await button('查看方向依据').click()
  await page.getByText('看相关论文', { exact: true }).first().click()
  await rows.first().waitFor()
  assert.ok(page.url().includes('direction='))
  console.log('Matched methods and opened one research direction')

  await page.getByRole('link', { name: /回到依据页/ }).click()
  await button('记录当前页').waitFor()
  const number = page.locator('.page-input')
  await waitFor(async () => await number.getAttribute('placeholder') === '2')
  await button('标为已读').click()
  await button('改为在读').waitFor()
  assert.equal((await api('research/reading/demo-pdf')).finished, true)
  console.log('Jumped to cited page in PDF.js and marked as read')

  await page.goto(recommendations)
  await rows.first().waitFor()
  const firstTitle = await rows.first().locator('strong').innerText()
  await button('稍后读').click()
  await button('取消稍后读').waitFor()
  await button('收藏').click()
  await waitFor(async () => !(await rows.allInnerTexts()).some(row => row.includes(firstTitle)))
  assert.equal((await api('stats')).favorite_papers, 1)
  assert.equal((await api('stats')).read_later, 0)
  await page.setViewportSize({ width: 600, height: 820 })
  await rows.first().locator('button').click()
  await button('关闭预览').waitFor()
  const title = await page.locator('.preview h2').innerText()
  await button('不再推荐这篇').click()
  await waitFor(async () => !(await rows.allInnerTexts()).some(row => row.includes(title)))
  await page.reload()
  await page.locator('[data-paper-row], .pw-empty strong').first().waitFor()
  assert.ok(!(await rows.allInnerTexts()).some(row => row.includes(title)))
  console.log('Reading status, favorites, narrow layout and dismissal verified')
  await page.setViewportSize({ width: 1440, height: 920 })
  const session = base + '/pdf-reader/demo-pdf'
  await page.goto(session)
  await page.locator('.page-input[placeholder="2"]').waitFor()
  const line = page.locator('[data-page="2"] .textLayer span').filter({ hasText: 'syntactic' }).first()
  await line.scrollIntoViewIfNeeded()
  await line.evaluate(el => {
    const range = document.createRange()
    range.selectNodeContents(el)
    const selection = window.getSelection()
    selection.removeAllRanges()
    selection.addRange(range)
    el.dispatchEvent(new MouseEvent('mouseup', { bubbles: true }))
  })
  await button('摘录到课题').click()
  await page.getByLabel('课题名称', { exact: true }).fill('表征探测')
  await page.getByLabel('我的批注', { exact: true }).fill('核对句法探测的对照组')
  await button('存入课题').click()
  await button('存入课题').waitFor({ state: 'hidden' })
  await page.goto(session + '?page=3')
  await page.locator('.page-input[placeholder="3"]').waitFor()
  await page.goto(base + '/papers?tab=research&view=projects')
  await page.getByText('核对句法探测的对照组', { exact: true }).waitFor()
  await button('定位原文').click()
  await page.locator('.page-input[placeholder="2"]').waitFor()
  await page.locator('[data-page="2"] .highlight-rect.research').first().waitFor()
  console.log('Restored reading position, saved excerpt and highlighted original text')
  assert.deepEqual(errors, [])
} catch (e) {
  console.error(errors, page.url(), (await page.locator('body').innerText()).slice(0, 1300))
  throw e
} finally {
  await browser.close()
}
