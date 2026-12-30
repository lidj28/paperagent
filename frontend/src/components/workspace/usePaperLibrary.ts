import {
  computed,
  onActivated,
  onBeforeUnmount,
  onDeactivated,
  onMounted,
  reactive,
  ref,
  watch,
} from 'vue'
import { useRouter } from 'vue-router'
import {
  getPapers,
  getRecommendations,
  getStats,
  importToPdfReader,
  recordInteraction,
  toggleFavorite,
  updateReadingStatus,
  type Paper,
  type ReadingStatus,
  type RecommendedPaper,
} from '@/api/paperFeed'
import { useToast } from '@/composables/useToast'
import {
  failureReason,
  listParams,
  newFilters,
  pageSize,
  selectPage,
  stages,
  type LibraryFilters,
} from './discoveryState'

type Stage = LibraryFilters['stage']
type Stats = Partial<Record<(typeof stages)[number][2], number>> & {
  sources?: Record<string, number>
  trending_topics?: { name: string; count: number }[]
}
const stateKey = 'discovery:session'
export function usePaperLibrary(isRecommended: () => boolean) {
  const router = useRouter()
  const toast = useToast()
  const filters = reactive(newFilters())
  const page = ref(1)
  const selectedId = ref('')
  try {
    const cached = JSON.parse(sessionStorage.getItem(stateKey) || 'null')
    if (cached?.filters) {
      Object.assign(filters, cached.filters)
      page.value = cached.page || 1
      selectedId.value = cached.id || ''
    }
  } catch {
    /* Storage is optional. */
  }

  const stats = ref<Stats>({})
  const papers = ref<RecommendedPaper[]>([])
  const total = ref(0)
  const pages = computed(() => Math.max(1, Math.ceil(total.value / pageSize)))
  const current = computed(() => papers.value.find((p) => p.id === selectedId.value) || papers.value[0])
  const selection = reactive(new Map<string, Paper>())
  const checked = computed(() => papers.value.filter((p) => selection.has(p.id)).length)
  const allChecked = computed(() => !!papers.value.length && checked.value === papers.value.length)
  const loading = ref(true)
  const projectOnly = ref(false)
  const direction = computed(() => {
    const { query } = router.currentRoute.value
    return query.tab === 'recommended' && typeof query.direction === 'string' ? query.direction : ''
  })
  const directionLabel = ref('')
  const error = ref('')
  const working = ref('')
  const compact = ref(false)
  const showPreview = ref(false)
  const list = ref<HTMLElement>()
  const search = ref(filters.search)
  const advanced = computed(
    () =>
      [
        filters.triage,
        filters.reading,
        filters.topic,
        filters.from,
        filters.to,
        filters.analyzed,
        filters.minScore > 0,
        filters.pdfOnly,
      ].filter(Boolean).length,
  )
  const filtered = computed(
    () =>
      advanced.value ||
      filters.stage !== 'all' ||
      filters.search ||
      filters.source ||
      filters.jobId ||
      filters.subscriptionId,
  )
  let debounce: ReturnType<typeof setTimeout>
  let request = 0
  let statsRequest = 0
  let visible = true
  let observer: ResizeObserver | undefined

  function remember() {
    try {
      sessionStorage.setItem(
        stateKey,
        JSON.stringify({ filters, page: page.value, id: isRecommended() ? '' : selectedId.value }),
      )
    } catch {
      /* Storage is optional. */
    }
  }
  async function load(resetScroll = false) {
    const recommended = isRecommended()
    const route = router.currentRoute.value
    // KeepAlive watchers still see route changes on hidden tabs. The panel
    // refreshes once on reactivation, with the destination's final props.
    if (!visible || (recommended && route.query.tab !== 'recommended')) return
    const id = ++request
    if (recommended && route.name === 'papers' && route.query.matched === '1') {
      projectOnly.value = true
      selection.clear()
      void router.replace({ name: 'papers', query: { ...route.query, matched: undefined } })
    }
    error.value = ''
    loading.value = true
    try {
      const response = recommended
        ? await getRecommendations(30, projectOnly.value, direction.value || undefined)
        : await getPapers(listParams(filters, page.value))
      if (id !== request) return
      directionLabel.value = 'direction_label' in response ? response.direction_label || '' : ''
      total.value = recommended ? response.papers.length : response.total
      if (!recommended && page.value > pages.value) {
        page.value = pages.value
        return load(true)
      }
      papers.value = response.papers
      for (const p of papers.value) {
        if (selection.has(p.id)) selection.set(p.id, p)
      }
      selectedId.value = current.value?.id || ''
      if (resetScroll) list.value?.scrollTo(0, 0)
      remember()
    } catch (e) {
      if (id === request) {
        error.value = failureReason(e)
        papers.value = []
        total.value = 0
      }
    } finally {
      if (id === request) loading.value = false
    }
  }
  async function refreshStats() {
    const id = ++statsRequest
    try {
      const result = await getStats()
      if (id === statsRequest) stats.value = result
    } catch {
      /* A stats failure should not hide a usable library. */
    }
  }
  function refresh() {
    void refreshStats()
    void load()
  }
  function reset() {
    clearTimeout(debounce)
    search.value = ''
    Object.assign(filters, newFilters())
  }
  function stage(value: Stage) {
    Object.assign(filters, { stage: value, triage: '', analyzed: '', reading: '' })
  }
  function apply(f: LibraryFilters) {
    Object.assign(filters, f, { stage: 'all' })
  }
  function choose(p: Paper) {
    selectedId.value = p.id
    showPreview.value = true
    remember()
  }
  function changePage(value: number) {
    if (loading.value || value < 1 || value > pages.value) return
    page.value = value
    showPreview.value = false
    void load(true)
  }
  function togglePage() {
    selectPage(selection, papers.value, !allChecked.value)
  }
  function toggle(p: Paper) {
    selectPage(selection, [p], !selection.has(p.id))
  }
  function details(id: string, runId?: string) {
    if (runId) return router.push({ name: 'analysisRun', params: { paperId: id, runId } })
    return router.push({
      name: 'paperDetail',
      params: { paperId: id },
      query: isRecommended() ? { from: 'recommended' } : {},
    })
  }
  function changeFocus(only: boolean) {
    projectOnly.value = only
    papers.value = []
    selectedId.value = ''
    total.value = 0
    selection.clear()
    showPreview.value = false
    void load(true)
  }
  async function act(p: Paper, action: ReadingStatus | 'dismiss' | 'pdf' | 'unfavorite') {
    if (working.value) return
    working.value = p.id
    try {
      if (action === 'pdf') {
        const result = await importToPdfReader(p.id)
        if (!result.session_id) throw new Error('没有找到可用的阅读会话')
        await router.push({ name: 'pdfSession', params: { sessionId: result.session_id } })
        return
      }
      if (action === 'unfavorite') {
        await toggleFavorite(p.id)
        selection.delete(p.id)
      } else if (action === 'dismiss') {
        await recordInteraction(p.id, 'dismiss')
        toast.success('已从推荐移除，论文仍保留在库中')
        selection.delete(p.id)
      } else {
        await updateReadingStatus(p.id, action)
        p.reading_status = action
        if (isRecommended() || filters.reading || filters.stage === 'later') selection.delete(p.id)
      }
      refresh()
    } catch (e) {
      toast.error(failureReason(e))
    } finally {
      working.value = ''
    }
  }
  watch(search, (text) => {
    clearTimeout(debounce)
    debounce = setTimeout(() => {
      filters.search = text.trim()
    }, 280)
  })
  watch([filters, isRecommended, direction], () => {
    if (!isRecommended()) projectOnly.value = false
    directionLabel.value = ''
    page.value = 1
    // Never let a new scope (especially a paid batch) display the previous selection.
    papers.value = []
    total.value = 0
    selectedId.value = ''
    selection.clear()
    showPreview.value = false
    void load(true)
  })
  onMounted(() => {
    refresh()
    observer = new ResizeObserver(([entry]) => {
      const narrow = entry.contentRect.width < 880
      if (compact.value !== narrow) showPreview.value = false
      compact.value = narrow
    })
    if (list.value?.parentElement) observer.observe(list.value.parentElement.parentElement!)
  })
  onActivated(() => {
    visible = true
  })
  onDeactivated(() => {
    visible = false
    ++request
  })
  onBeforeUnmount(() => {
    ++request
    ++statsRequest
    observer?.disconnect()
    clearTimeout(debounce)
  })
  return {
    projectOnly,
    direction,
    directionLabel,
    changeFocus,
    filters,
    stats,
    search,
    page,
    pages,
    total,
    papers,
    current,
    loading,
    error,
    working,
    selectedId,
    compact,
    showPreview,
    selection,
    allChecked,
    checked,
    list,
    advanced,
    filtered,
    load,
    refresh,
    reset,
    stage,
    apply,
    choose,
    changePage,
    toggle,
    togglePage,
    details,
    act,
  }
}
