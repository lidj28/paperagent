// Run after npm run build with node --test tests/pdf-selection.test.mjs.
import assert from 'node:assert/strict'
import { test } from 'node:test'
import { chromium } from 'playwright-core'
import { preview } from 'vite'

// Minimal real PDF, two occurrences of the same term on different lines.
function makePdf() {
  const extra = ' 0 -13 Td (Other evidence in the next sentence is only used for followups.) Tj'
  const text = 'BT /F1 12 Tf 30 340 Td (First loss means cost.) Tj 0 -60 Td (Second loss means regret.) Tj'
    + ' 0 -13 Td (The evalua-) Tj 0 -13 Td (tion contains a metric.) Tj'
    + extra.repeat(14) + ' ET'
  const objects = [
    '<< /Type /Catalog /Pages 2 0 R >>',
    '<< /Type /Pages /Count 1 /Kids [3 0 R] >>',
    '<< /Type /Page /Parent 2 0 R /MediaBox [0 0 500 400] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>',
    `<< /Length ${text.length} >>\nstream\n${text}\nendstream`,
    '<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>',
  ]
  let pdf = '%PDF-1.4\n'
  let xref = 'xref\n0 6\n0000000000 65535 f \n'
  objects.forEach((obj, i) => {
    xref += String(pdf.length).padStart(10, '0') + ' 00000 n \n'
    pdf += `${i + 1} 0 obj\n${obj}\nendobj\n`
  })
  return Buffer.from(pdf + xref + 'trailer\n<< /Size 6 /Root 1 0 R >>\nstartxref\n' + pdf.length + '\n%%EOF')
}

test('PDF.js selection, companion and follow-up requests', async t => {
  const server = await preview({
    build: { outDir: process.env.TEST_DIST || 'dist' },
    preview: { host: '127.0.0.1', port: 15387 },
  })
  t.after(() => server.close())
  const browser = await chromium.launch(process.env.CHROME_PATH
    ? { executablePath: process.env.CHROME_PATH } : { channel: 'chrome' })
  t.after(() => browser.close())
  const page = await browser.newPage({ viewport: { width: 1440, height: 900 } })
  page.setDefaultTimeout(6000)
  const session = { id: 's1', title: 'Fixture', filename: 'demo.pdf', page_count: 1 }
  const requests = []
  const transfers = []
  const retries = []
  const textRequests = []
  const errors = []
  page.on('pageerror', e => errors.push(e.message))
  await page.route('**/api/**', async route => {
    const path = new URL(route.request().url()).pathname
    if (path.endsWith('/text')) textRequests.push(path)
    if (path.endsWith('/pdf')) {
      return route.fulfill({ contentType: 'application/pdf', body: makePdf() })
    }
    if (path.endsWith('/quick-ask')) {
      const body = route.request().postDataJSON()
      requests.push(body)
      if (body.message === 'legacy server' && body.context.after.length > 360) {
        return route.fulfill({ status: 422, json: {
          detail: [{ type: 'string_too_long', loc: ['body', 'context', 'after'], ctx: { max_length: 360 } }],
        } })
      }
      if (body.message === 'invalid page') {
        return route.fulfill({ status: 422, json: {
          detail: [{ type: 'greater_than_equal', loc: ['body', 'page'] }],
        } })
      }
      const chunk = { type: 'chunk', content: 'reply ' + requests.length }
      const done = { type: 'done', context_used: body.action === 'translate'
        ? { before: 0, after: 0 } : { before: 5, after: 11 } }
      const events = body.message === 'broken' ? [chunk] : [chunk, done]
      return route.fulfill({
        contentType: 'text/event-stream',
        body: events.map(e => 'data: ' + JSON.stringify(e) + '\n\n').join(''),
      })
    }
    if (path.endsWith('/quick-ask/attach')) {
      transfers.push(route.request().postDataJSON())
      return route.fulfill({ json: { success: true, created: true, thread_id: 'discussion' } })
    }
    if (path.endsWith('/threads') && transfers.length) {
      return route.fulfill({ json: {
        success: true, threads: [{ id: 'discussion', title: 'Test', session_id: 's1', message_count: 2 }],
      } })
    }
    if (path.endsWith('/threads/discussion/messages')) {
      return route.fulfill({ json: { success: true, messages: [
        { id: 'q', role: 'user', content: 'explain', timestamp: '2026-01-01T00:00:00' },
        { id: 'a', role: 'assistant', content: 'original answer', timestamp: '2026-01-01T00:00:01' },
      ] } })
    }
    if (path.endsWith('/chat')) {
      retries.push(route.request().postDataJSON())
      return route.fulfill({
        contentType: 'text/event-stream',
        body: 'data: {"type":"chunk","content":"partial"}\n\ndata: {"type":"error","content":"offline"}\n\n',
      })
    }
    return route.fulfill({ json: {
      success: true, session, sessions: [session], threads: [], messages: [], providers: [],
      folders: [], assistants: [], servers: [], regions: [], skills: [], total: 1,
    } })
  })
  await page.goto(server.resolvedUrls.local[0] + 'pdf-reader/s1')
  const selectTerm = async line => {
    await page.locator('.textLayer span').filter({ hasText: line }).first().evaluate(span => {
      const text = span.firstChild
      const start = text.textContent.indexOf('loss')
      // Backwards native selection must be anchored at the range start.
      window.getSelection().setBaseAndExtent(text, start + 4, text, start)
      span.dispatchEvent(new MouseEvent('mouseup', { bubbles: true }))
    })
    await page.locator('.selection-popup button[title^="解释"]').click()
    await page.locator('.companion .icon-btn.send').waitFor()
  }
  await selectTerm('First')
  await page.getByText('reply 1', { exact: true }).first().waitFor()
  await t.test('captures an exact, one-based reference', () => {
    assert.equal(requests[0].page, 1)
    assert.equal(requests[0].text, 'loss')
    assert.match(requests[0].context?.before || '', /First/)
    assert.match(requests[0].context.after, /means cost/)
    assert.ok(requests[0].context.after.length > 600 && requests[0].context.after.length <= 720)
  })
  await t.test('shows only the nearby words actually included in this reply', async () => {
    const quote = page.locator('.companion .cmp-quote')
    await quote.click()
    const text = await quote.innerText()
    assert.match(text, /前文 5 字.*后文 11 字/)
    assert.match(text, /First\s*loss\s*means cost\./)
    assert.doesNotMatch(text, /Second|Other evidence/)
    await quote.click()
  })
  await t.test('keeps temporary messages out of storage', async () => {
    const saved = await page.evaluate(() => localStorage.getItem('paperagent_messages') || '')
    assert.doesNotMatch(saved, /quickask-/)
  })
  await t.test('same word in another location gets a fresh answer', async () => {
    await selectTerm('Second')
    assert.equal(requests.length, 2)
    assert.match(requests[1].context.before, /Second/)
    assert.match(requests[1].context.after, /means regret/)
  })
  const ask = async text => {
    await page.locator('.companion textarea').fill(text)
    await page.locator('.companion .icon-btn.send').click()
    await page.locator('.companion .icon-btn.send').waitFor()
  }
  await t.test('only sends the last two complete pairs', async () => {
    for (const q of ['one', 'two', 'three']) await ask(q)
    const history = requests.at(-1).history
    assert.equal(history.length, 4)
    assert.equal(history[0].content, 'one')
  })
  await t.test('an interrupted stream is not attachable', async () => {
    await ask('broken')
    assert.ok(await page.locator('.cmp-error').isVisible())
    assert.ok(await page.locator('.companion .foot-btn.primary').isDisabled())
  })
  await t.test('transfers all complete pairs once, excluding failed attempts', async () => {
    await ask('resume')
    await page.locator('.companion .foot-btn.primary').click()
    await page.locator('.companion').waitFor({ state: 'hidden' })
    assert.equal(transfers.length, 1)
    assert.equal(transfers[0].selection.text, 'loss')
    assert.equal(transfers[0].selection.context, undefined)
    assert.deepEqual(transfers[0].followups.map(x => x.question), ['one', 'two', 'three', 'resume'])
  })
  await t.test('keeps the previous answer visible when regeneration fails', async () => {
    await page.getByText('original answer', { exact: true }).first().hover()
    await page.locator('button[title="Regenerate"]').last().click()
    await page.locator('.error-bar').filter({ hasText: 'offline' }).waitFor()
    assert.equal(retries[0].regenerate_message_id, 'a')
    assert.ok(await page.getByText('original answer', { exact: true }).first().isVisible())
  })
  await t.test('opens the conversation without downloading the full text', () => {
    assert.deepEqual(textRequests, [])
  })
  await t.test('separate tabs preserve the paper context of their last reply', async () => {
    await selectTerm('First')
    await page.locator('.cmp-tab').filter({ hasText: '翻译' }).click()
    await page.locator('.companion .icon-btn.send').waitFor()
    const quote = page.locator('.companion .cmp-quote')
    await quote.click()
    assert.match(await quote.innerText(), /仅选区原文/)
    assert.doesNotMatch(await quote.innerText(), /means cost/)
    await page.locator('.cmp-tab').filter({ hasText: '解释' }).click()
    assert.match(await quote.innerText(), /means cost/)
  })
  await t.test('a selection over PDF line breaks separates words and joins broken words', async () => {
    await page.locator('.textLayer').evaluate(layer => {
      const lines = Array.from(layer.querySelectorAll('span'))
      const from = lines.find(el => el.textContent.includes('Second loss')).firstChild
      const to = lines.find(el => el.textContent.includes('tion contains')).firstChild
      window.getSelection().setBaseAndExtent(from, 7, to, to.length)
      from.parentElement.dispatchEvent(new MouseEvent('mouseup', { bubbles: true }))
    })
    await page.locator('.selection-popup button[title^="解释"]').click()
    await page.locator('.companion .icon-btn.send').waitFor()
    assert.equal(requests.at(-1).text, 'loss means regret. The evaluation contains a metric.')
    assert.match(requests.at(-1).context.before, /Second$/)
    assert.match(requests.at(-1).context.after, /^Other evidence/)
  })
  await t.test('only retries a legacy context length rejection, before any generation', async () => {
    const n = requests.length
    await ask('legacy server')
    assert.equal(requests.length, n + 2)
    assert.equal(requests.at(-1).context.after.length, 360)
    assert.equal(requests.at(-1).text, requests[n].text)
    await ask('invalid page')
    assert.equal(requests.length, n + 3)
    assert.ok(await page.locator('.cmp-error').isVisible())
  })
  assert.deepEqual(errors, [])
})
