import assert from 'node:assert/strict'
import { test } from 'node:test'
import { createPinia, setActivePinia } from 'pinia'
import { nextTick } from 'vue'
import { useSettingsStore } from '../src/stores/settings.ts'

function openSettings(t, value) {
  const saved = new Map()
  if (value) saved.set('paperagent-settings', JSON.stringify(value))
  const oldStorage = globalThis.localStorage
  const oldDocument = globalThis.document
  globalThis.localStorage = {
    getItem: key => saved.get(key) ?? null,
    setItem: (key, data) => saved.set(key, data),
  }
  globalThis.document = { documentElement: { getAttribute: () => 'light' } }
  t.after(() => {
    if (oldStorage === undefined) delete globalThis.localStorage
    else globalThis.localStorage = oldStorage
    if (oldDocument === undefined) delete globalThis.document
    else globalThis.document = oldDocument
  })
  setActivePinia(createPinia())
  return { store: useSettingsStore(), read: () => JSON.parse(saved.get('paperagent-settings')) }
}

test('new local settings only persist the chosen MCP mode and servers', async t => {
  const { store, read } = openSettings(t)
  assert.equal(store.effectiveSyntaxTheme, 'one-light')
  store.setMcpMode('manual')
  store.setSelectedMcpServers(['server-a'])
  await nextTick()
  const mcpSettings = { mode: 'manual', selectedServers: ['server-a'] }
  assert.deepEqual(read(), { mcpSettings })
  setActivePinia(createPinia())
  assert.deepEqual(useSettingsStore().mcpSettings, mcpSettings)
})

test('changing MCP settings leaves the saved syntax theme and unrelated data intact', async t => {
  const codeBlock = { syntaxTheme: 'dracula', autoSyntaxTheme: false }
  const { store, read } = openSettings(t, {
    codeBlock,
    custom: 'preserve',
    mcpSettings: { mode: 'auto', selectedServers: ['saved'] },
  })
  assert.equal(store.effectiveSyntaxTheme, 'dracula')
  assert.equal(store.mcpSettings.mode, 'auto')
  store.setMcpMode('off')
  await nextTick()
  assert.deepEqual(read(), {
    codeBlock, custom: 'preserve', mcpSettings: { mode: 'off', selectedServers: ['saved'] },
  })
})
