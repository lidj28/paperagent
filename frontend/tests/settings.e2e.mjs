// python -m tests.discovery_browser --settings [--dist]
import assert from 'node:assert/strict'
import { resolve } from 'node:path'
import { chromium } from 'playwright-core'
import { createServer } from 'vite'

const [port, tmp, mode] = process.argv.slice(2)
const backend = 'http://127.0.0.1:' + port
const opts = { host: '127.0.0.1', port: 15139, open: false, proxy: { '/api': { target: backend, changeOrigin: true } } }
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
  const retiredRequests = []
  page.on('request', req => {
    const { pathname } = new URL(req.url())
    if (pathname === '/api/settings' || pathname === '/api/export' ||
        (pathname.startsWith('/api/agent-profiles') && req.method() !== 'GET')) {
      retiredRequests.push([req.method(), pathname])
    }
  })
  const expectedTabs = ['模型提供商', '联网搜索', '提示词库', '全局记忆']
  for (const path of ['settings', 'settings?tab=general']) {
    await page.goto(home + path)
    const tabs = page.locator('.settings-tabs')
    await tabs.waitFor()
    assert.equal(await tabs.locator('a, button').count(), expectedTabs.length)
    for (const label of expectedTabs) {
      assert.equal(await tabs.getByRole('button', { name: new RegExp(label) }).count(), 1)
    }
    assert.doesNotMatch(await tabs.innerText(), /通用设置|分析管线/)
    assert.equal(await page.locator('.settings-grid, .health-check, a[href="/pipeline"]').count(), 0)
    const header = page.locator('.settings-view > .view-header')
    assert.equal(await header.locator('.header-actions, button').count(), 0)
    assert.equal(await page.getByLabel('深读默认预算').count(), 0)
    assert.equal(await page.getByLabel('每日采集时间').count(), 0)
    await page.locator('.provider-layout').waitFor()
  }
  for (const path of ['pipeline', 'papers?tab=profiles']) {
    await page.goto(home + path)
    const nav = page.getByRole('navigation', { name: '论文工作台' })
    await nav.getByRole('button', { name: '论文库', exact: true }).waitFor()
    assert.equal(await nav.getByRole('button', { name: '论文库', exact: true }).getAttribute('aria-current'), 'page')
    assert.equal(await nav.getByRole('button', { name: '分析配置' }).count(), 0)
    assert.equal(await page.locator('.profiles-panel').count(), 0)
    if (path === 'pipeline') assert.equal(new URL(page.url()).pathname, '/papers')
  }
  await page.getByRole('button', { name: '采集论文', exact: true }).click()
  await page.getByLabel('自动快筛').waitFor()
  assert.equal(await page.getByLabel('自动快筛').isChecked(), false)
  await page.goto(home + 'papers/arxiv:2501.10000v1/run')
  await page.waitForFunction(() => document.querySelector('.cfg-num')?.value === '30')
  assert.equal(await page.locator('.cfg-num').inputValue(), '30')
  await exerciseChat(page, home)
  assert.deepEqual(retiredRequests, [])
  assert.deepEqual(errors, [])
  console.log('PASS · four settings tabs, retired links and editor absent, no legacy requests, collection and analysis defaults')
} finally {
  await browser?.close()
  await server?.close()
}

async function exerciseChat(page, home) {
  const observed = async () => (await page.request.get(home + 'api/test/observed')).json()
  const click = selector => page.locator(selector).first().click()
  await page.goto(home + 'assistants')
  await click('.assistant-item .item-more')
  await click('.assistant-ctx-menu .menu-item')
  const editor = page.locator('.modal-content').filter({hasText: '编辑助手'})
  const set = (label, value) => editor.locator('.form-group').filter({hasText: label}).locator('input').fill(value)
  await set('上下文轮数', '0')
  await set('最大回复', '768')
  const slider = editor.locator('input[type=range]')
  await slider.focus()
  await slider.press('Home')
  await editor.locator('.check-row').filter({hasText: '流式输出'}).locator('input').uncheck()
  const put = page.waitForResponse(r => r.request().method() === 'PUT' && r.url().includes('/api/assistants/'))
  await editor.locator('.modal-footer .btn-cyber').click()
  const saved = (await (await put).json()).assistant.settings
  assert.deepEqual([saved.contextCount, saved.temperature, saved.maxTokens, saved.streamOutput], [0, 0, 768, false])
  await page.reload()
  await page.getByText('previous-user', { exact: true }).first().waitFor()
  await click('[title="关闭联网搜索"]')
  await click('.knowledge-btn-wrapper .tool-btn')
  await click('.kb-selection-panel-teleported .base-item.selected')
  await click('.thinking-btn-wrapper .tool-btn')
  await click('.thinking-btn-wrapper .menu-option')
  await click('.mcp-tools-btn-wrapper .tool-btn')
  await click('.mcp-tools-btn-wrapper .mode-option')
  await page.locator('.chat-area textarea').first().fill('current-question')
  await click('.chat-area .action-btn.send')
  await page.getByText(/Verified reply 1/).first().waitFor()
  await page.locator('.chat-area [title="Regenerate"]').last().click()
  await page.getByText(/Verified reply 2/).first().waitFor()
  const {requests} = await observed()
  assert.equal(requests.length, 2)
  for (const body of requests) {
    assert.deepEqual([body.temperature, body.max_tokens, !!body.stream], [0, 768, false])
    assert.match(JSON.stringify(body), /current-question/)
    assert.doesNotMatch(JSON.stringify(body), /previous-user|previous-assistant|web_search|knowledge_search|reasoning_effort/)
  }
  console.log('PASS · assistant editor → SQLite → reload → SSE → provider request and regeneration')

  await page.goto(home + 'knowledge')
  const tab = name => page.locator('.tab').filter({ hasText: name }).first().click()
  await tab('设置')
  const select = page.locator('select:has(option[value="qdrant"])')
  const patch = page.waitForResponse(r => r.request().method() === 'PATCH' && r.url().includes('/api/kb/bases/'))
  await select.selectOption('qdrant')
  assert.equal((await (await patch).json()).base.vector_backend, 'qdrant')
  await page.reload()
  await tab('设置')
  assert.equal(await select.inputValue(), 'qdrant')
  await tab('检索测试')
  const search = page.locator('.search-test input')
  await search.fill('unrelated')
  await search.press('Enter')
  await page.locator('.search-results').filter({ hasText: 'Vector retrieval verified' }).waitFor()
  await page.getByText(/本次检索.*Qdrant/).waitFor()
  assert.equal((await observed()).index, 'qdrant')
  console.log('PASS · knowledge settings → reload → embedded Qdrant → original text')
}
