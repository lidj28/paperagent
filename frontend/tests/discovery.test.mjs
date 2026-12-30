import assert from 'node:assert/strict'
import test from 'node:test'
import * as state from '../src/components/workspace/discoveryState.ts'

test('library filters combine stage, date, full text and task scope without widening selected rows', () => {
  const f = state.newFilters()
  Object.assign(f, {
    stage: 'worth',
    source: 'arxiv',
    minScore: 0,
    from: '2025-01-01',
    pdfOnly: true,
    jobId: 'abc',
    search: '  attention  ',
  })
  assert.deepEqual(state.listParams(f, 2), {
    offset: 20,
    limit: 20,
    sort: 'newest',
    triage: 'worth',
    filter: 'analyzed:false',
    source: 'arxiv',
    published_from: '2025-01-01',
    has_pdf: true,
    job_id: 'abc',
    search: 'attention',
  })
  Object.assign(f, { stage: 'reports', minScore: 7.5 })
  assert.equal(state.listParams(f, 1).filter, 'analyzed:true,score_gte:7.5')
  assert.equal(state.listParams(f, 1).triage, undefined)
  const scoped = state.newFilters()
  scoped.subscriptionId = 'vision'
  assert.equal(state.listParams(scoped, 1).subscription_id, 'vision')
  assert.equal(state.listParams(scoped, 1).job_id, undefined)
})

test('deselecting a page retains selections made on other pages', () => {
  const selection = new Map([['old', { id: 'old' }]])
  const current = [{ id: 'one' }, { id: 'two' }]
  state.selectPage(selection, current, true)
  assert.equal(selection.size, 3)
  state.selectPage(selection, current, false)
  assert.deepEqual([...selection.keys()], ['old'])
})

test('schedule descriptions preserve local time and exact advanced cron rules', () => {
  assert.deepEqual(state.readTiming('5 6 * * *'), { mode: 'daily', time: '06:05' })
  assert.equal(state.formatTiming('5 6 * * *'), '每天 06:05')
  assert.equal(state.formatTiming('0 3 * * 0'), '每周一 03:00')
  assert.equal(state.formatTiming('0 3 * * sun'), '每周日 03:00')
  assert.equal(state.formatTiming('10 9 * * mon-fri'), '10 9 * * mon-fri')
  assert.equal(state.formatTiming('', 6), '每 6 小时')
  assert.equal(state.toCron('daily', '06:05', ''), '5 6 * * *')
  assert.equal(state.toCron('custom', '06:05', '10 9 * * mon-fri'), '10 9 * * mon-fri')
})

test('avoid re-running work without explicit consent, normalize limits and literal phrases', () => {
  assert.deepEqual(state.splitTerms(' LLM, llm， attention mechanism\n  vision  '), [
    'LLM',
    'attention mechanism',
    'vision',
  ])
  const papers = [
    { id: 'a', is_analyzed: true },
    { id: 'b', triage: { worth_reading: false } },
    { id: 'c' },
  ]
  assert.deepEqual(state.targets(papers, 'deep', false), ['b', 'c'])
  assert.deepEqual(state.targets(papers, 'triage', false), ['c'])
  assert.deepEqual(state.targets(papers, 'triage', true), ['a', 'b', 'c'])
  assert.deepEqual(state.targets(papers, 'deep', true), ['a', 'b', 'c'])
  assert.equal(state.validatePlan({ sources: [], max_results: 10 }, false).length > 0, true)
  assert.equal(state.validatePlan({ sources: ['a', 'b'], max_results: 51 }, true).length > 0, true)
  assert.equal(state.validatePlan({ sources: ['a'], max_results: 12 }, false), '')
})
