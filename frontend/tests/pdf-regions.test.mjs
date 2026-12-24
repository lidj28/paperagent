// node --test tests/pdf-regions.test.mjs (Node 22.18+)
import assert from 'node:assert/strict'
import { setImmediate } from 'node:timers/promises'
import { test } from 'node:test'
import { createSSRApp, ref } from 'vue'
import { renderToString } from 'vue/server-renderer'
import { usePdfRegions } from '../src/composables/usePdfRegions.ts'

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
