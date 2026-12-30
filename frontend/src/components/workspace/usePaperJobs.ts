import { onMounted, onUnmounted, ref } from 'vue'
import {
  listJobs,
  getJob,
  startJob,
  retryJob,
  stopJob,
  type JobDetail,
  type JobRequest,
  type JobSummary,
  type RetryPart,
} from '@/api/discovery'
import { getActiveModel } from '@/api/llmProviders'
import { failureReason, isRunning } from './discoveryState'

export function usePaperJobs(refresh: () => void) {
  const model = ref('')
  const jobs = ref<JobSummary[]>([])
  const detail = ref<JobDetail>()
  const active = ref<JobSummary>()
  const busy = ref(false)
  const error = ref('')
  const offline = ref(false)
  let timer: ReturnType<typeof setTimeout> | undefined
  let disposed = false
  let selected = ''
  let version = 0

  async function updateModel() {
    try {
      model.value = (await getActiveModel()).activeModel?.modelId || ''
    } catch {
      model.value = ''
    }
  }
  async function load(id?: string, withHistory = false) {
    const request = ++version
    clearTimeout(timer)
    if (id && id !== selected) {
      selected = id
      detail.value = undefined
    }
    try {
      const last = active.value?.id
      const list = withHistory || !jobs.value.length ? await listJobs() : jobs.value
      if (request !== version || disposed) return
      const running = list.find((j) => isRunning(j))
      const target = selected || running?.id || list[0]?.id
      const found = target ? await getJob(target) : undefined
      if (request !== version || disposed) return
      if (found) {
        selected = found.id
        detail.value = found
      }
      jobs.value = list.map((j) => (found?.id === j.id ? found : j))
      active.value = jobs.value.find((j) => isRunning(j))
      offline.value = false
      if ((last && !active.value) || (running && !active.value)) refresh()
    } catch {
      if (request === version) offline.value = true
    } finally {
      if (request === version && !disposed && (active.value || offline.value)) {
        timer = setTimeout(
          () => load(undefined, offline.value || active.value?.id !== selected),
          offline.value || document.hidden ? 7000 : 1400,
        )
      }
    }
  }
  async function submit(action: JobRequest | string, part?: RetryPart) {
    if (busy.value) return false
    busy.value = true
    error.value = ''
    try {
      const { id } = typeof action === 'string' ? await retryJob(action, part) : await startJob(action)
      selected = id
      detail.value = undefined
      refresh()
      await load(id, true)
      if (!active.value) refresh()
      return true
    } catch (e) {
      error.value = failureReason(e)
      await load(undefined, true)
      return false
    } finally {
      busy.value = false
    }
  }
  async function stop(id: string) {
    if (busy.value) return
    busy.value = true
    error.value = ''
    try {
      await stopJob(id)
    } catch (e) {
      error.value = failureReason(e)
    } finally {
      busy.value = false
      await load(id, true)
    }
  }
  onMounted(() => {
    void load(undefined, true)
    void updateModel()
  })
  onUnmounted(() => {
    disposed = true
    clearTimeout(timer)
    ++version
  })
  return { model, updateModel, jobs, active, detail, busy, error, offline, load, submit, stop }
}
