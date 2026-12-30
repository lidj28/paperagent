// Run from frontend with node tests/assistant-controls.e2e.mjs. No real model or MCP calls.
import assert from 'node:assert/strict'
import { chromium } from 'playwright-core'
import { createServer } from 'vite'

const server = await createServer({ server: { host: '127.0.0.1', port: 15158, open: false }, logLevel: 'error' })
let browser
try {
  await server.listen()
  browser = await chromium.launch({ channel: 'chrome', headless: true })
  const page = await browser.newPage({ viewport: { width: 1440, height: 950 } })
  page.setDefaultTimeout(15000)
  page.on('pageerror', err => console.error(err))
  const a = {
    id: 'a', name: 'Reviewer', tags: [], isDefault: true, mcpMode: 'manual', mcpServers: ['server'],
    settings: { webSearchEnabled: true, knowledgeBaseIds: ['kb'], reasoningEffort: 'high' },
  }
  const topic = { id: 't', assistantId: 'a', name: 'test', updatedAt: new Date().toISOString() }
  let history = []
  let servers = [{ name: 'server', running: true }]
  await page.route(server.resolvedUrls.local[0] + 'api/**', async route => {
    const url = new URL(route.request().url())
    if (url.pathname === '/api/topics/t/chat') {
      return route.fulfill({ contentType: 'text/event-stream', body: 'data: {"type":"done"}\n\n' })
    }
    const data = {
      '/api/assistants': { assistants: [a] },
      '/api/assistants/a/topics': { topics: [topic], topic },
      '/api/topics/t/messages': { messages: history },
      '/api/kb/bases': { bases: [{ id: 'kb', name: 'Library' }] },
      '/api/mcp/servers': { servers, initialized: true },
    }[url.pathname] || { tools: [], providers: [], skills: [], active: false }
    await route.fulfill({ json: { success: true, ...data } })
  })
  await page.goto(server.resolvedUrls.local[0] + 'assistants')
  const click = sel => page.locator(sel).first().click()
  const turnOff = async () => {
    await click('[title="关闭联网搜索"]')
    await click('.knowledge-btn-wrapper .tool-btn')
    await click('.kb-selection-panel-teleported .base-item.selected')
    await click('.thinking-btn-wrapper .tool-btn')
    await click('.thinking-btn-wrapper .menu-option')
    const mcp = page.locator('.mcp-tools-btn-wrapper .tool-btn')
    assert.ok(await mcp.isEnabled(), 'Must allow turning off inherited MCP while its server is stopped')
    await mcp.click()
    await click('.mcp-tools-btn-wrapper .mode-option')
  }
  await turnOff()
  const send = async text => {
    await page.locator('.chat-area textarea').first().fill(text)
    const request = page.waitForRequest(r => r.url().endsWith('/api/topics/t/chat'))
    await click('.chat-area .action-btn.send')
    return (await request).postDataJSON()
  }
  const sent = await send('disabled')
  assert.deepEqual(
    [sent.web_search_enabled, sent.knowledge_base_ids, sent.reasoning_effort, sent.mcp_mode, sent.mcp_servers],
    [false, [], 'off', 'off', []],
  )
  await click('[title="开启联网搜索"]')
  await click('.knowledge-btn-wrapper .tool-btn')
  await click('.kb-selection-panel-teleported .base-item')
  const enabled = await send('enabled')
  assert.equal(enabled.web_search_enabled, true)
  assert.deepEqual(enabled.knowledge_base_ids, ['kb'])
  servers = []
  history.push({ id: 'u', role: 'user', content: 'Last question', timestamp: topic.updatedAt })
  for (const title of ['Retry', 'Regenerate']) {
    await page.reload()
    await turnOff()
    const request = page.waitForRequest(r => r.url().endsWith('/api/topics/t/chat'))
    await click('.chat-area [title="' + title + '"]')
    assert.deepEqual((await request).postDataJSON(), { ...sent, message: '', regenerate: true })
    history.push({ id: 'r', role: 'assistant', content: 'Last answer', timestamp: topic.updatedAt })
  }
  console.log('Assistant toolbar: explicit off and re-enable verified in browser requests')
  const base = { id: 'kb', name: 'Library', vector_backend: 'faiss', document_count: 0,
    embedding_provider_id: 'openai', embedding_model_id: 'example-embedding' }
  const changes = []
  await page.route(server.resolvedUrls.local[0] + 'api/kb/**', async route => {
    if (route.request().method() === 'PATCH') {
      const change = route.request().postDataJSON()
      changes.push(change)
      Object.assign(base, change)
      if (base.qdrant_api_key) {
        delete base.qdrant_api_key
        base.qdrant_api_key_configured = true
      }
      if (base.embedding_api_key) {
        delete base.embedding_api_key
        base.embedding_api_key_configured = true
      }
    }
    await route.fulfill({ json: { success: true, bases: [base], base, items: [] } })
  })
  await page.goto(server.resolvedUrls.local[0] + 'knowledge')
  const settings = () => page.locator('.tab').filter({ hasText: '设置' }).first().click()
  await settings()
  const select = page.locator('select:has(option[value="qdrant"])')
  const change = async (action, expected) => {
    const wait = page.waitForResponse(r => r.request().method() === 'PATCH')
    await action()
    await wait
    assert.deepEqual(changes.at(-1), expected)
  }
  await change(() => select.selectOption('qdrant'), { vector_backend: 'qdrant' })
  const url = page.locator('input[placeholder*="6333"]')
  const key = page.locator('.setting-item').filter({hasText: 'Qdrant API Key'}).locator('input')
  await change(async () => { await url.fill('https://host.invalid'); await url.blur() },
    { qdrant_url: 'https://host.invalid' })
  await change(async () => { await key.fill('dummy'); await key.blur() }, { qdrant_api_key: 'dummy' })
  const embed = page.getByLabel('嵌入服务地址')
  const embedKey = page.getByLabel('嵌入服务密钥')
  assert.equal(await embed.count(), 1)
  await change(async () => { await embed.fill('https://embed.invalid/v1'); await embed.blur() },
    { embedding_base_url: 'https://embed.invalid/v1' })
  await change(async () => { await embedKey.fill('write-only'); await embedKey.blur() },
    { embedding_api_key: 'write-only' })
  await page.reload()
  await settings()
  assert.equal(await select.inputValue(), 'qdrant')
  assert.equal(await url.inputValue(), 'https://host.invalid')
  assert.equal(await key.inputValue(), '')
  assert.match(await key.getAttribute('placeholder'), /已设置/)
  assert.equal(await embed.inputValue(), 'https://embed.invalid/v1')
  assert.equal(await embedKey.inputValue(), '')
  assert.match(await embedKey.getAttribute('placeholder'), /已设置/)
  console.log('Knowledge settings: Qdrant switch, endpoint and write-only key verified')
} finally {
  await browser?.close()
  await server.close()
}
