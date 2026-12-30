// python -m tests.discovery_browser --controls [--dist]
import assert from 'node:assert/strict'
import { resolve } from 'node:path'
import { chromium } from 'playwright-core'
import { createServer } from 'vite'

const [port, tmp, mode] = process.argv.slice(2)
const backend = 'http://127.0.0.1:' + port
const server = mode === '--dist' ? null : await createServer({
  root: resolve('frontend'), configFile: resolve('frontend/vite.config.ts'),
  cacheDir: resolve(tmp, 'vite'), logLevel: 'error',
  server: { host: '127.0.0.1', port: 15141, open: false, proxy: { '/api': { target: backend } } },
})
let browser, page
try {
  await server?.listen()
  const home = server ? server.resolvedUrls.local[0] : backend + '/'
  browser = await chromium.launch({ channel: 'chrome', headless: true })
  page = await browser.newPage({ viewport: { width: 1440, height: 925 } })
  page.setDefaultTimeout(12000)
  page.setDefaultNavigationTimeout(30000)
  const errors = []
  page.on('pageerror', e => errors.push(e.message))
  await page.route('**/*', r => r.request().url().startsWith(home) ? r.continue() : r.abort())
  const api = async path => (await page.request.get(home + 'api/' + path)).json()
  const checks = {profiles: checkProfiles, prompts: checkPromptAndMemory, search: checkSearch, providers: checkProviders}
  const only = process.argv.slice(4).filter(s => !s.startsWith('--'))
  for (const [name, check] of Object.entries(checks)) {
    if (!only.length || only.includes(name)) await check(page, home, api)
  }
  assert.deepEqual(errors, [])
} catch (e) {
  if (page) console.error(page.url(), (await page.locator('body').innerText()).slice(0, 850))
  throw e
} finally {
  await browser?.close()
  await server?.close()
}

async function checkProfiles(page, home, api) {
  const p = (await api('agent-profiles')).profiles.find(p => p.name === '验证方案')
  assert.ok(p)
  assert.deepEqual(Object.keys(p).sort(), ['complexity_level', 'description', 'icon', 'id', 'name'])
  const { defaults } = await api('agent-profiles/' + p.id + '/analysis-defaults')
  assert.equal(defaults.model_id, 'test-large')
  assert.equal(defaults.reasoning_effort, 'high')
  assert.equal(defaults.budget, 47)
  assert.equal(defaults.skills, false)
  await page.goto(home + 'papers/arxiv:2501.10000v1/run')
  const budget = page.locator('.cfg-num')
  await page.waitForFunction(() => document.querySelector('.cfg-num')?.value === '30')
  const pick = async (name, rounds) => {
    await page.locator('.profile-btn').click()
    await page.locator('button.profile-card').filter({hasText: name}).click()
    await page.waitForFunction(n => document.querySelector('.cfg-num')?.value === n, rounds)
  }
  const web = page.locator('.cfg-row').filter({hasText: '联网搜索'}).locator('input')
  const skills = page.locator('.cfg-row').filter({hasText: '技能包'}).locator('input')
  await pick('快速扫描', '12')
  assert.equal(await web.isChecked(), false)
  await pick('验证方案', '47')
  assert.equal(await web.isChecked(), true, 'old profile must not leak an unspecified switch')
  assert.equal(await skills.isChecked(), false)
  assert.match(await page.locator('.profile-extras').innerText(), /test-large/)
  await page.locator('.profile-clear').click()
  assert.equal(await budget.inputValue(), '30')
  assert.ok(await skills.isChecked())
  await pick('验证方案', '47')
  await budget.fill('19')
  const launched = page.waitForResponse(r => r.url().endsWith('/api/analysis/runs') && r.request().method() === 'POST')
  await page.locator('.start-btn').click()
  const response = await launched
  const payload = response.request().postDataJSON()
  assert.deepEqual([payload.profile_id, payload.budget, payload.skills, payload.web_search], [p.id, 19, false, true])
  assert.ok(response.ok(), await response.text())
  console.log('PASS · saved profile model, effort, ability, budget, switch, clear and run')
}

async function checkPromptAndMemory(page, home, api) {
  const assistant = home + 'api/assistants/asst_default'
  const enable = await page.request.put(assistant, {data: {
    memoryEnabled: true, mcpMode: 'off', mcpServers: [],
    settings: {streamOutput: false, webSearchEnabled: false, knowledgeBaseIds: []},
  }})
  assert.ok(enable.ok(), await enable.text())
  for (const [assistantId, content] of [['asst_default', 'PRIVATE-ENABLED'], ['other', 'NOT-FOR-US']]) {
    const added = await page.request.post(home + 'api/memory/facts', {data: {assistantId, content}})
    assert.ok(added.ok(), await added.text())
  }
  await page.goto(home + 'settings')
  const tab = text => page.locator('.tab-btn').filter({hasText: text}).first().click()
  await tab('全局记忆')
  await page.getByRole('button', {name: /添加记忆/}).click()
  await page.locator('.memory-panel .add-input').fill('GLOBAL-RULE')
  await page.locator('.memory-panel .btn-save').click()
  await page.getByText('GLOBAL-RULE', {exact: true}).first().waitFor()
  assert.doesNotMatch(await page.locator('.memory-panel').innerText(), /PRIVATE-ENABLED|NOT-FOR-US/)
  await tab('提示词库')
  await page.locator('.btn-create').click()
  await page.getByPlaceholder('Template title').fill('自定义核对')
  await page.getByPlaceholder('Prompt content...').fill('PINNED-TEMPLATE-RULE')
  await page.locator('.modal-overlay .btn-cyber').click()
  await page.locator('.template-title').filter({hasText: '自定义核对'}).click()
  await page.locator('.template-item.expanded .template-actions .btn-action').nth(1).click()
  const picker = page.getByRole('dialog', {name: /系统提示词/})
  await picker.getByLabel('目标助手').selectOption('asst_default')
  await picker.getByRole('button', {name: '应用到助手'}).click()
  await picker.waitFor({state: 'hidden'})
  assert.equal((await api('assistants/asst_default')).assistant.systemPrompt, 'PINNED-TEMPLATE-RULE')
  await page.goto(home + 'assistants')
  await page.getByText('previous-user', {exact: true}).first().waitFor()
  await page.locator('.chat-area textarea').first().fill('start verification')
  await page.locator('.chat-area .action-btn.send').first().click()
  await page.getByText(/Verified reply 1/).first().waitFor()
  const sent = JSON.stringify((await api('test/observed')).requests[0])
  for (const text of ['PINNED-TEMPLATE-RULE', 'GLOBAL-RULE', 'PRIVATE-ENABLED']) assert.ok(sent.includes(text), text)
  assert.ok(!sent.includes('NOT-FOR-US'))
  await page.goto(home + 'settings')
  await tab('全局记忆')
  page.once('dialog', d => d.accept())
  await page.getByRole('button', {name: /清空全局记忆/}).click()
  await page.getByText('GLOBAL-RULE', {exact: true}).waitFor({state: 'hidden'})
  assert.equal((await api('memory/facts')).facts.length, 0)
  assert.equal((await api('memory/facts?assistant_id=asst_default')).facts.length, 1)
  console.log('PASS · create and bind prompt, shared and private memory in model request, isolated clearing')
}

async function checkSearch(page, home, api) {
  await page.goto(home + 'settings')
  const tab = async text => page.locator('.tab-btn').filter({hasText: text}).first().click()
  await tab('联网搜索')
  const panel = page.locator('.websearch-settings')
  const provider = panel.locator('select').first()
  const count = panel.locator('input[type=number]')
  const saved = () => page.waitForResponse(r => r.url().endsWith('/api/web-search/config') && r.request().method() === 'PUT')
  await provider.waitFor()
  let reject = true
  await page.route('**/api/web-search/config', r => {
    if (r.request().method() !== 'PUT' || !reject) return r.continue()
    reject = false
    return r.fulfill({status: 500, json: {detail: '存储拒绝写入'}})
  })
  await provider.selectOption('tavily')
  await panel.getByRole('alert').filter({hasText: '存储拒绝写入'}).waitFor()
  assert.equal(await provider.inputValue(), 'auto')
  await Promise.all([saved(), provider.selectOption('brave')])
  const key = panel.locator('.key-row').filter({hasText: 'Brave'}).locator('input')
  await key.fill('local-test-key')
  await Promise.all([saved(), key.blur()])
  await count.fill('7')
  await Promise.all([saved(), count.blur()])
  await page.reload()
  await tab('联网搜索')
  await provider.waitFor()
  assert.equal(await provider.inputValue(), 'brave')
  assert.equal(await count.inputValue(), '7')
  assert.equal(await key.inputValue(), '')
  assert.doesNotMatch(JSON.stringify(await api('web-search/config')), /local-test-key/)
  await panel.locator('.test-row button').click()
  await panel.locator('.test-outcome.success').waitFor()
  assert.equal(await panel.locator('.result-item').count(), 7)
  await Promise.all([saved(), panel.locator('.key-row').filter({hasText:'Brave'}).getByRole('button', {name:/清除/}).click()])
  assert.ok(!(await api('web-search/config')).providers.find(p => p.id === 'brave').hasKey)
  console.log('PASS · web search rollback, saved key handling and search limits')
}

async function checkProviders(page, home, api) {
  const path = 'llm-providers'
  const panel = page.locator('.provider-detail')
  const select = async () => {
    await page.goto(home + 'settings')
    await page.locator('.provider-nav .nav-item').filter({hasText: 'offline'}).click()
    await panel.locator('h3').filter({hasText:'offline'}).waitFor()
  }
  const star = panel.locator('.model-row').filter({hasText: 'test-large'}).locator('.star-btn')
  const active = async () => (await api(path + '/active-model')).activeModel
  await select()
  let fail = true
  const syncs = []
  await page.route('**/api/llm-providers/sync', r => {
    syncs.push(r.request().postDataJSON())
    if (!fail) return r.continue()
    fail = false
    return r.fulfill({status:500, json:{detail:'模型配置保存失败'}})
  })
  const toggle = panel.locator('.toggle-btn')
  await toggle.click()
  await page.locator('[role=alert]').filter({hasText: '模型配置保存失败'}).first().waitFor()
  assert.equal((await toggle.innerText()).trim(), '已启用')
  assert.equal((await active()).modelId, 'test-model')
  const host = panel.locator('input[placeholder*="https://"]').first()
  await host.fill('https://updated.invalid/v1')
  const save = () => page.waitForResponse(r => r.url().endsWith('/api/llm-providers/sync'))
  await Promise.all([save(), host.blur()])
  assert.deepEqual(syncs.at(-1).providers.map(p => p.id), ['p'])
  await star.click()
  await panel.locator('.model-row.is-default').filter({hasText:'test-large'}).waitFor()
  assert.equal((await active()).modelId, 'test-large')
  const row = panel.locator('.model-row').filter({hasText:'test-large'})
  const edit = async () => {
    await row.hover()
    await row.locator('[title="编辑模型"]').click()
  }
  const dialog = page.locator('.modal-content').filter({has: page.locator('h2', {hasText:'编辑模型'})})
  const limits = dialog.locator('input[type=number]')
  const submit = dialog.locator('.btn-cyber')
  await edit()
  await limits.first().fill('0')
  const before = syncs.length
  await submit.click()
  await dialog.locator('.error-msg').filter({hasText: '正整数'}).waitFor()
  assert.equal(syncs.length, before)
  await limits.first().fill('32768')
  await limits.nth(1).fill('257')
  await dialog.locator('select').selectOption('anthropic')
  await dialog.locator('.capability-chip').filter({hasText:'视觉'}).click()
  await Promise.all([save(), submit.click()])
  await dialog.waitFor({state:'hidden'})
  await select()
  assert.equal(await host.inputValue(), 'https://updated.invalid/v1')
  await edit()
  assert.equal(await limits.first().inputValue(), '32768')
  assert.equal(await limits.nth(1).inputValue(), '257')
  assert.equal(await dialog.locator('select').inputValue(), 'anthropic')
  assert.equal(await dialog.locator('.capability-chip.active').filter({hasText:'视觉'}).count(), 1)
  await dialog.locator('.close-btn').click()
  await Promise.all([save(), toggle.click()])
  assert.equal(await active(), null)
  await select()
  assert.equal((await toggle.innerText()).trim(), '未启用')
  assert.equal(await panel.locator('.star-btn.active').count(), 0)
  console.log('PASS · rejected provider save, changed rows only, model selection, reload and disable')
}
