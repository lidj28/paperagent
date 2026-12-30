import assert from 'node:assert/strict'
import { test } from 'node:test'
import { fileURLToPath } from 'node:url'
import { createPinia, setActivePinia } from 'pinia'
import { createServer } from 'vite'

test('active streams preserve messages and tool results without touching retired sessions', async t => {
  const server = await createServer({
    configFile: false,
    resolve: { alias: { '@': fileURLToPath(new URL('../src', import.meta.url)) } },
    server: { middlewareMode: true, hmr: false, watch: null },
    optimizeDeps: { noDiscovery: true, include: [] },
  })
  t.after(() => server.close())
  const { useMessagesStore } = await server.ssrLoadModule('/src/stores/messages.ts')
  const { createChatStream } = await server.ssrLoadModule('/src/composables/useChatStream.ts')
  const saved = new Map([['paperagent_sessions', '[{"id":"legacy"}]']])
  const accesses = []
  const storage = {
    getItem(key) { accesses.push(key); return saved.get(key) ?? null },
    setItem(key, value) { accesses.push(key); saved.set(key, value) },
  }
  for (const [name, value] of Object.entries({ localStorage: storage, window: globalThis })) {
    const old = Object.getOwnPropertyDescriptor(globalThis, name)
    Object.defineProperty(globalThis, name, { configurable: true, value })
    t.after(() => {
      if (old) Object.defineProperty(globalThis, name, old)
      else delete globalThis[name]
    })
  }
  setActivePinia(createPinia())
  const store = useMessagesStore()
  store.addMessage({ id: 'draft', sessionId: 'topic', status: 'streaming', blocks: [] })
  store.addMessage({ id: 'temp', sessionId: 'quickask-test', blocks: [] })
  const stream = createChatStream('draft')
  for (const event of [
    { type: 'message_start', message_id: 'saved' },
    { type: 'thinking_start' },
    { type: 'thinking_delta', content: 'plan' },
    { type: 'thinking_complete' },
    { type: 'tool_call', call_id: 'a', tool: 'first' },
    { type: 'tool_call', call_id: 'b', tool: 'second' },
    { type: 'tool_result', call_id: 'a', result: 'first result' },
    { type: 'tool_result', call_id: 'b', is_error: true, result: 'failed' },
    { type: 'chunk', content: 'one' },
    { type: 'chunk', content: ' two' },
    { type: 'done' },
  ]) stream.handle(event)
  stream.finish()
  setActivePinia(createPinia())
  const reloaded = useMessagesStore()
  const [message] = reloaded.getMessagesForSession('topic')
  assert.equal(message.id, 'saved')
  assert.equal(message.content, 'one two')
  assert.equal(message.status, 'complete')
  assert.equal(message.blocks[0].content, 'plan')
  assert.equal(message.blocks[0].status, 'complete')
  assert.equal(message.blocks[1].result, 'first result')
  assert.equal(message.blocks[2].status, 'error')
  assert.equal(reloaded.getMessage('temp'), undefined)
  assert.equal(accesses.includes('paperagent_sessions'), false)
  assert.equal(saved.get('paperagent_sessions'), '[{"id":"legacy"}]')
})
