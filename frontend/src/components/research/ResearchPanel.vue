<script setup lang="ts">
import { computed, onActivated, onDeactivated, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import {
  focusProject,
  getMemories,
  getMemory,
  labels,
  listProjects,
  removeMemory,
  removeProject,
  reviseMemory,
  type Project,
  type Memory,
  type Kind,
} from '@/api/research'
import { importToPdfReader } from '@/api/paperFeed'
import { useToast } from '@/composables/useToast'
import { failureReason } from '../workspace/discoveryState'
import WorkspaceDialog from '../workspace/WorkspaceDialog.vue'
import ResearchEditor from './ResearchEditor.vue'
import ResearchHistory from './ResearchHistory.vue'
import AutomaticInterests from './AutomaticInterests.vue'
import './research.css'

const route = useRoute()
const router = useRouter()
const toast = useToast()
const projects = ref<Project[]>([])
const selected = ref('')
const current = computed(() => projects.value.find((p) => p.id === selected.value))
type Panel = 'automatic' | 'projects' | 'history'
const panel = ref<Panel>('projects')
let initial = true

function navigate(view: Panel) {
  panel.value = view
  reset()
  void router.replace({ name: 'papers', query: { tab: 'research', view } })
}
const history = ref<InstanceType<typeof ResearchHistory>>()
const recent = ref<InstanceType<typeof ResearchHistory>>()
const items = ref<Memory[]>([])
const total = ref(0)
const offset = ref(0)
const limit = 20
const search = ref('')
const kind = ref<Kind | ''>('')
const linked = ref('')
const editing = ref<'new' | 'edit' | Memory>()
const deleting = ref<Memory | Project>()
const loading = ref(true)
const error = ref('')
const busy = ref(false)
const scroller = ref<HTMLElement>()
const states = {
  missing: '原始来源已移除',
  changed: '原始来源已更新',
  revoked: '分析已撤销',
  available: '',
}
const icons = { excerpt: 'format_quote', note: 'edit_note', finding: 'biotech', question: 'help' }
let generation = 0
let loadingProjects = 0
let timer: ReturnType<typeof setTimeout>
let visible = false

function reset() {
  search.value = ''
  kind.value = ''
  linked.value = ''
  offset.value = 0
  clearTimeout(timer)
}
async function reload(id?: string) {
  const expected = ++loadingProjects
  loading.value = true
  error.value = ''
  try {
    const data = await listProjects()
    if (expected !== loadingProjects) return
    projects.value = data.projects
    if (initial) {
      if (!id && !data.projects.length && !route.query.view) panel.value = 'automatic'
      initial = false
    }
    const wanted = id || selected.value
    selected.value = data.projects.some((p) => p.id === wanted) ? wanted : data.projects[0]?.id || ''
    await load()
  } catch (e) {
    if (expected === loadingProjects) {
      error.value = failureReason(e)
      loading.value = false
    }
  }
}
async function load() {
  clearTimeout(timer)
  const expected = ++generation
  error.value = ''
  loading.value = true
  try {
    if (!selected.value) {
      items.value = []
      total.value = 0
      return
    }
    const result = linked.value
      ? { items: [await getMemory(linked.value)], total: 1 }
      : await getMemories(selected.value, kind.value, search.value.trim(), limit, offset.value)
    if (expected !== generation) return
    items.value = result.items.filter((m) => m.project_id === selected.value)
    total.value = result.total
    if (!items.value.length && offset.value) {
      offset.value = 0
      return load()
    }
    scroller.value?.scrollTo(0, 0)
  } catch (e) {
    if (expected === generation) {
      error.value = failureReason(e)
      items.value = []
    }
  } finally {
    if (expected === generation) loading.value = false
  }
}
function showProject(id: string) {
  panel.value = 'projects'
  selected.value = id
  reset()
  void load()
  if (route.query.memory || route.query.project)
    void router.replace({ name: 'papers', query: { tab: 'research' } })
}
function filter(k: Kind | '') {
  kind.value = k
  offset.value = 0
  void load()
}
function find() {
  clearTimeout(timer)
  timer = setTimeout(() => filter(kind.value), 240)
}
function page(delta: number) {
  offset.value += delta * limit
  void load()
}
function saved(id: string) {
  if (typeof editing.value === 'string' || panel.value === 'automatic') reset()
  editing.value = undefined
  selected.value = id
  if (panel.value !== 'projects') navigate('projects')
  panel.value = 'projects'
  void reload(id)
}
async function act(fn: () => Promise<void>) {
  if (busy.value) return
  busy.value = true
  try {
    await fn()
  } catch (e) {
    toast.error(failureReason(e))
  } finally {
    busy.value = false
  }
}
function confirmRemove() {
  const item = deleting.value
  if (!item) return
  void act(async () => {
    if ('kind' in item) {
      await removeMemory(item.id)
      linked.value = ''
    } else {
      await removeProject(item.id)
      reset()
    }
    deleting.value = undefined
    if (route.query.memory || route.query.project)
      await router.replace({ name: 'papers', query: { tab: 'research' } })
    await reload()
  })
}
function toggle(m: Memory) {
  void act(async () => {
    await reviseMemory(m.id, { resolved: !m.resolved })
    await load()
  })
}
function recommend() {
  const p = current.value
  if (!p) return
  void act(async () => {
    if (!p.active) await focusProject(p.id)
    await router.push({ name: 'papers', query: { tab: 'recommended' } })
  })
}
function original(m: Memory) {
  void act(async () => {
    let id = m.session_id
    if (!id && m.paper_id) id = (await importToPdfReader(m.paper_id)).session_id
    if (!id) throw new Error('无法打开这份 PDF')
    await router.push({
      name: 'pdfSession',
      params: { sessionId: id },
      query: { page: String(m.page), excerpt: m.rects?.length ? m.id : undefined },
    })
  })
}
function activate() {
  if (!route.query.memory && linked.value) reset()
  if (
    route.query.view === 'automatic' ||
    route.query.view === 'history' ||
    route.query.view === 'projects'
  )
    panel.value = route.query.view
  if (route.query.memory || route.query.project) {
    reset()
    linked.value = String(route.query.memory || '')
    panel.value = 'projects'
  }
  void reload(String(route.query.project || ''))
}
watch([() => route.query.memory, () => route.query.view], () => {
  if (visible && route.query.tab === 'research') activate()
})
onActivated(() => {
  if (visible) return
  visible = true
  activate()
  void history.value?.refresh()
  void recent.value?.refresh()
})
onDeactivated(() => {
  visible = false
  clearTimeout(timer)
  ++generation
  ++loadingProjects
  editing.value = undefined
  deleting.value = undefined
})
</script>

<template>
  <div class="discovery research-space">
    <div class="pw-between research-nav">
      <div class="pw-inline">
        <button
          class="research-tab"
          :aria-pressed="panel === 'automatic'"
          @click="navigate('automatic')"
        >
          自动方向
        </button>
        <button class="research-tab" :aria-pressed="panel === 'projects'" @click="navigate('projects')">
          课题记忆
        </button>
        <button class="research-tab" :aria-pressed="panel === 'history'" @click="navigate('history')">
          阅读记录
        </button>
      </div>
      <button class="pw-btn primary" aria-label="新建课题" @click="editing = 'new'">
        <span class="material-symbols-outlined">add</span>新建课题
      </button>
    </div>
    <AutomaticInterests
      v-if="panel === 'automatic'"
      :source-id="String(route.query.interest || '')"
      @created="saved"
    />
    <div v-else-if="panel === 'history'" class="research-scroll research-surface">
      <ResearchHistory ref="history" />
    </div>
    <div v-else class="research-grid">
      <aside class="research-side">
        <div class="research-surface">
          <h3 class="shelf-title">
            研究课题 <small>{{ projects.length }}</small>
          </h3>
          <div class="project-list">
            <button
              v-for="p in projects"
              :key="p.id"
              :aria-pressed="p.id === selected"
              @click="showProject(p.id)"
            >
              <span class="material-symbols-outlined" aria-hidden="true">{{
                p.id === selected ? 'folder_open' : 'folder'
              }}</span>
              <span class="project-name">{{ p.name }}</span>
              <span v-if="p.active" class="material-symbols-outlined" title="当前推荐课题"
                >auto_awesome</span
              >
              <small>{{ p.memory_count }}</small>
            </button>
          </div>
          <div v-if="!projects.length && !loading" class="pw-hint">按研究问题整理摘录和笔记。</div>
        </div>
        <ResearchHistory ref="recent" brief class="research-surface" @more="navigate('history')" />
      </aside>
      <section class="research-main research-surface" aria-label="课题记忆">
        <div v-if="current" class="research-heading">
          <div class="pw-between project-head">
            <h2>{{ current.name }}</h2>
            <div class="pw-inline">
              <button class="pw-btn small marked" :disabled="busy" @click="recommend">
                <span class="material-symbols-outlined" aria-hidden="true">auto_awesome</span>
                {{ current.active ? '查看课题推荐' : '用此课题推荐' }}
              </button>
              <button class="pw-icon" aria-label="编辑课题" title="编辑课题" @click="editing = 'edit'">
                <span class="material-symbols-outlined">edit</span>
              </button>
              <button class="pw-icon" aria-label="删除课题" title="删除课题" @click="deleting = current">
                <span class="material-symbols-outlined">delete</span>
              </button>
            </div>
          </div>
          <p v-if="current.question">{{ current.question }}</p>
          <div v-if="current.keywords.length" class="research-terms">
            <span v-for="t in current.keywords" :key="t">{{ t }}</span>
          </div>
          <div v-if="linked" class="pw-between memory-tools">
            <span class="pw-hint">本次推荐关联的研究记录</span>
            <button class="pw-link" @click="showProject(current.id)">显示全部记录</button>
          </div>
          <div v-else class="pw-between memory-tools">
            <div class="pw-inline">
              <select
                :value="kind"
                aria-label="记录类型"
                @change="filter(($event.target as HTMLSelectElement).value as Kind | '')"
              >
                <option value="">全部记录</option>
                <option v-for="(label, key) in labels" :key="key" :value="key">{{ label }}</option>
              </select>
              <small>{{ total }} 条</small>
            </div>
            <label class="pw-search">
              <span class="material-symbols-outlined" aria-hidden="true">search</span>
              <input
                v-model="search"
                type="search"
                maxlength="120"
                aria-label="搜索研究记录"
                placeholder="搜索论文、摘录或笔记"
                @input="find"
              />
            </label>
          </div>
        </div>
        <div ref="scroller" class="memory-feed">
          <div v-if="error" class="pw-error" role="alert">
            {{ error }}<button class="pw-link" @click="reload()">重试</button>
          </div>
          <div v-else-if="loading" class="pw-hint">正在读取研究记录…</div>
          <div v-else-if="!current" class="research-empty">
            <span class="material-symbols-outlined" aria-hidden="true">bookmarks</span>
            <h2>你在研究什么问题？</h2>
            <p>
              新建一个课题，把不同论文里的原文、笔记和待验证问题放在一起。启用课题推荐后，可以在论文库里找到相关工作。
            </p>
            <button class="pw-btn" @click="editing = 'new'">创建第一个课题</button>
          </div>
          <div v-else-if="!items.length" class="research-empty">
            <span class="material-symbols-outlined" aria-hidden="true">note_add</span>
            <h2>{{ kind || search ? '没有匹配的记录' : '还没有研究记录' }}</h2>
            <p v-if="!kind && !search">
              在 PDF 中选中文字，点击「摘录到课题」，或在论文详情里把阅读笔记存入这里。
            </p>
            <button v-if="kind || search || linked" class="pw-btn" @click="showProject(current.id)">
              清除筛选
            </button>
            <button v-else class="pw-btn" @click="router.push({ name: 'papers' })">去论文库</button>
          </div>
          <template v-else>
            <article v-for="m in items" :key="m.id" class="memory-item" :data-kind="m.kind">
              <div class="pw-between memory-meta">
                <div class="pw-inline">
                  <strong
                    ><span class="material-symbols-outlined" aria-hidden="true">{{ icons[m.kind] }}</span
                    >{{ m.resolved ? '已解决问题' : labels[m.kind] }}</strong
                  >
                  <span v-if="m.page">第 {{ m.page }} 页</span>
                  <time :datetime="m.updated_at">{{ m.updated_at.slice(0, 10) }}</time>
                </div>
                <div class="pw-inline">
                  <button class="pw-icon" title="编辑记录" aria-label="编辑记录" @click="editing = m">
                    <span class="material-symbols-outlined">edit</span>
                  </button>
                  <button class="pw-icon" title="删除记录" aria-label="删除记录" @click="deleting = m">
                    <span class="material-symbols-outlined">delete</span>
                  </button>
                </div>
              </div>
              <h3>{{ m.title }}</h3>
              <blockquote v-if="m.quote">{{ m.quote }}</blockquote>
              <p v-if="m.body">{{ m.body }}</p>
              <small v-if="m.source_status !== 'available'" class="pw-warn"
                >{{ states[m.source_status] }}，已排除出推荐依据</small
              >
              <div class="memory-actions">
                <button
                  v-if="m.page && m.source_status === 'available'"
                  class="pw-link"
                  :disabled="busy"
                  @click="original(m)"
                >
                  定位原文
                </button>
                <button
                  v-if="m.run_id && m.paper_id && m.source_status !== 'missing'"
                  class="pw-link"
                  @click="
                    router.push({
                      name: 'analysisRun',
                      params: { paperId: m.paper_id, runId: m.run_id },
                    })
                  "
                >
                  查看分析
                </button>
                <button
                  v-if="m.paper_id && m.source_status !== 'missing'"
                  class="pw-link"
                  @click="router.push({ name: 'paperDetail', params: { paperId: m.paper_id } })"
                >
                  论文详情
                </button>
                <button v-if="m.kind === 'question'" class="pw-link" :disabled="busy" @click="toggle(m)">
                  {{ m.resolved ? '重新打开' : '标为已解决' }}
                </button>
              </div>
            </article>
            <div v-if="total > limit" class="pw-between memory-tools">
              <button class="pw-btn small" :disabled="!offset" @click="page(-1)">上一页</button>
              <small>{{ offset + 1 }} – {{ offset + items.length }} / {{ total }}</small>
              <button class="pw-btn small" :disabled="offset + limit >= total" @click="page(1)">
                下一页
              </button>
            </div>
          </template>
        </div>
      </section>
    </div>
    <ResearchEditor
      v-if="editing"
      :project="editing === 'edit' ? current : undefined"
      :memory="typeof editing === 'string' ? undefined : editing"
      @close="editing = undefined"
      @saved="saved"
    />
    <WorkspaceDialog
      v-if="deleting"
      :title="'kind' in deleting ? '删除记录' : '删除课题'"
      icon="delete"
      @close="deleting = undefined"
    >
      <p v-if="'kind' in deleting">
        删除《{{ deleting.title }}》的这条记录？原始 PDF、论文笔记和分析报告会保留。
      </p>
      <p v-else>
        删除「{{ deleting.name }}」及其中全部
        {{ deleting.memory_count }} 条研究记录？原始论文和阅读进度会保留。删除后无法恢复。
      </p>
      <template #footer>
        <button class="pw-btn" :disabled="busy" @click="deleting = undefined">取消</button>
        <button class="pw-btn danger" :disabled="busy" @click="confirmRemove">确认删除</button>
      </template>
    </WorkspaceDialog>
  </div>
</template>
