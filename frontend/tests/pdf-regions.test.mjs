// node --test tests/pdf-regions.test.mjs (Node 22.18+)
import assert from 'node:assert/strict'
import { setImmediate } from 'node:timers/promises'
import { test } from 'node:test'
import { createSSRApp, ref } from 'vue'
import { renderToString } from 'vue/server-renderer'
import { usePdfRegions } from '../src/composables/usePdfRegions.ts'
import { attachmentBase64 } from '../src/composables/useAttachments.ts'

test('PDF crops and regular attachments send raw base64 without changing the preview', () => {
  const raw = 'iVBORw0KGgoAAA=='
  const preview = 'data:image/png;base64,' + raw
  assert.equal(attachmentBase64(preview), raw)
  assert.equal(attachmentBase64(raw), raw)
  assert.equal(attachmentBase64('data:text/plain;charset=utf-8;base64,SGk='), 'SGk=')
})

test('removed PDF panels reopen as the document library without losing session and split', async () => {
  const { createPinia, setActivePinia } = await import('pinia')
  const { useLayoutStore } = await import('../src/stores/pdfChatLayout.ts')
  const previous = globalThis.localStorage
  try {
    for (const sidePanel of ['search', 'knowledge', 'tools', 'analysis', 'prompts', null]) {
      globalThis.localStorage = {
        getItem: () => JSON.stringify({ sidePanel, lastSessionId: 'pdf-1', splitSize: 63 }),
        setItem() {},
      }
      setActivePinia(createPinia())
      const store = useLayoutStore()
      assert.equal(store.sidePanel, ['search', 'knowledge', 'tools'].includes(sidePanel) ? 'documents' : sidePanel)
      assert.equal(store.lastSessionId, 'pdf-1')
      assert.equal(store.splitSize, 63)
    }
  } finally {
    if (previous === undefined) delete globalThis.localStorage
    else globalThis.localStorage = previous
  }
})

test('heavy parsing remembers opt-in separately for each method', async t => {
  const map = new Map()
  const storage = {
    getItem: k => map.get(k) ?? null, setItem: (k, v) => map.set(k, v),
  }
  let reader
  await renderToString(createSSRApp({
    setup() {
      reader = usePdfRegions(() => 'paper', ref(1), storage)
      return () => null
    },
  }))
  const posts = []
  t.mock.method(globalThis, 'fetch', async (url, init) => {
    if (url.endsWith('/structure')) return Response.json({regions: []})
    if (url.endsWith('/parse-methods')) return Response.json({methods: [
      {id: 'pix2text', available: true}, {id: 'mineru', available: true},
    ]})
    posts.push(JSON.parse(init.body))
    return new Response('data: {"type":"done"}\n\n', {headers: {'content-type': 'text/event-stream'}})
  })
  await reader.checkParseMethods()
  reader.requestReparse('pix2text')
  assert.equal(reader.pendingParseMethod.value, 'pix2text')
  assert.equal(posts.length, 0)
  reader.confirmDurationWarning(true)
  await setImmediate()
  reader.requestReparse('pix2text')
  await setImmediate()
  assert.equal(posts.length, 2)
  reader.requestReparse('mineru')
  assert.equal(reader.pendingParseMethod.value, 'mineru')
  assert.equal(map.get('paperagent-pdf-warning-hidden:pix2text'), '1')
  assert.equal(map.has('paperagent-pdf-warning-hidden:mineru'), false)
  assert.equal(posts.length, 2)
})

test('native cache is reused until the reader explicitly requests a refresh', async t => {
  let reader
  const app = createSSRApp({
    setup() {
      reader = usePdfRegions(() => 'paper', ref(6))
      return () => null
    },
  })
  await renderToString(app)
  const posts = []
  t.mock.method(globalThis, 'fetch', async (url, init) => {
    if (url.endsWith('/parse-methods')) {
      return Response.json({ methods: [{ id: 'native', available: true }] })
    }
    if (url.endsWith('/structure')) {
      return Response.json({
        current_parse_method: 'native', structure_status: 'completed',
        regions: [{ id: 'old', page: 6, type: 'text' }],
      })
    }
    assert.ok(url.endsWith('/reparse'))
    posts.push(JSON.parse(init.body))
    const events = [
      { type: 'start', elements: [], parsedPages: [] },
      { type: 'pages_done', pages: [6], elements: [{ id: 'updated', page: 6, type: 'formula' }] },
      { type: 'done' },
    ]
    return new Response(events.map(event => 'data: ' + JSON.stringify(event) + '\n\n').join(''), {
      headers: { 'content-type': 'text/event-stream' },
    })
  })
  reader.toggleStructured()
  await setImmediate()
  reader.toggleStructured()
  reader.toggleStructured()
  await reader.checkParseMethods()
  assert.equal(reader.structuredRegions.value[0].id, 'old')
  assert.equal(posts.length, 0)
  reader.requestReparse('native')
  await setImmediate()
  assert.equal(posts.length, 1)
  assert.equal(posts[0].currentPage, 6)
  assert.equal(posts[0].force, true)
  assert.equal(reader.structuredRegions.value[0].type, 'formula')
})
