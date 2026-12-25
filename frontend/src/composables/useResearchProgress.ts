import {
  nextTick,
  onActivated,
  onBeforeUnmount,
  onDeactivated,
  onMounted,
  ref,
  watch,
  type Ref,
} from 'vue'
import { getProgress, putProgress } from '@/api/research'
import { useToast } from './useToast'

// A KeepAlive session can remount before its previous viewer has finished saving.
const saving = new Map<string, Promise<void>>()

export function useResearchProgress(sessionId: string, page: Ref<number>) {
  const toast = useToast()
  const finished = ref(false)
  const ready = ref(false)
  const changing = ref(false)
  const failed = ref(false)
  let active = true
  let dirty = false
  let timer: ReturnType<typeof setTimeout> | undefined
  let request = 0

  async function restore() {
    const previous = saving.get(sessionId)
    if (previous) await previous
    try {
      const progress = await getProgress(sessionId)
      finished.value = progress.finished
      failed.value = false
      return progress.page
    } catch {
      // Never reset an existing bookmark when restoration is unavailable.
      failed.value = true
      return null
    }
  }
  function save(completed?: boolean) {
    clearTimeout(timer)
    if (!ready.value || (!dirty && completed === undefined)) return
    const selected = page.value
    const order = ++request
    dirty = false
    const previous = saving.get(sessionId)
    const next = (async () => {
      if (previous) await previous
      try {
        const progress = await putProgress(sessionId, selected, completed)
        if (order === request || completed !== undefined) finished.value = progress.finished
        failed.value = false
      } catch {
        if (order === request) {
          dirty = true
          failed.value = true
          if (active) toast.error('未能保存阅读进度，请重试')
        }
      }
    })()
    saving.set(sessionId, next)
    return next.finally(() => {
      if (saving.get(sessionId) === next) saving.delete(sessionId)
    })
  }
  function schedule() {
    if (!ready.value || !active) return
    clearTimeout(timer)
    dirty = true
    timer = setTimeout(() => void save(), 450)
  }
  function start() {
    if (failed.value) return
    ready.value = true
    schedule()
  }
  async function toggle() {
    if (changing.value || !ready.value) return
    changing.value = true
    try {
      await save(!finished.value)
    } finally {
      changing.value = false
    }
  }
  function leave() {
    active = false
    void save()
  }
  function hide() {
    if (!ready.value || !active || !dirty) return
    // Ordinary XHR can be cancelled on a reload. This small same-origin write
    // has no completion flag, so it cannot override an explicit read action.
    void fetch('/api/research/reading/' + encodeURIComponent(sessionId), {
      method: 'PUT',
      keepalive: true,
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ page: page.value }),
    }).catch(() => {})
  }
  watch(page, schedule)
  onMounted(() => window.addEventListener('pagehide', hide))
  onActivated(async () => {
    if (active) return
    active = true
    if (!ready.value) return
    // A cached reader may have been marked read in the library. Record this
    // visit after any explicit jump and let the server return its current flag.
    changing.value = true
    try {
      await nextTick()
      if (!active) return
      dirty = true
      await save()
    } finally {
      changing.value = false
    }
  })
  onDeactivated(leave)
  onBeforeUnmount(() => {
    leave()
    window.removeEventListener('pagehide', hide)
  })
  return { finished, ready, failed, changing, restore, start, toggle, save }
}
