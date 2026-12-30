<script setup lang="ts">
import { computed, onActivated, onDeactivated, onMounted, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import {
  changeInterests,
  focusProject,
  forgetSelections,
  getInterests,
  saveProject,
  type Direction,
  type Interests,
  type InterestSource,
} from '@/api/research'
import { useToast } from '@/composables/useToast'
import { failureReason } from '../workspace/discoveryState'
import WorkspaceDialog from '../workspace/WorkspaceDialog.vue'

const props = defineProps<{ sourceId: string }>()
const emit = defineEmits<{ created: [id: string] }>()
const router = useRouter()
const toast = useToast()
const data = ref<Interests>()
const problem = ref('')
const busy = ref(false)
const confirmClear = ref(false)
const limit = ref(6)
const panel = ref<HTMLElement>()
let request = 0
let first = true
const related = (d: Direction) => !!props.sourceId && d.sources.some((s) => s.id === props.sourceId)
const ordered = computed(() =>
  [...(data.value?.directions || [])].sort((a, b) => Number(related(b)) - Number(related(a))),
)
const linked = computed(() => ordered.value.some(related))

async function load() {
  const version = ++request
  problem.value = ''
  try {
    const result = await getInterests()
    if (version !== request) return
    data.value = result
  } catch (error) {
    if (version === request) problem.value = failureReason(error)
  }
}
async function act(fn: () => Promise<void>) {
  if (busy.value) return
  busy.value = true
  try {
    await fn()
  } catch (error) {
    toast.error(failureReason(error))
  } finally {
    busy.value = false
  }
}
function update(changes: Parameters<typeof changeInterests>[0]) {
  void act(async () => {
    await changeInterests(changes)
    if (changes.ignore) toast.success('已忽略此来源，可在上方恢复')
    await load()
  })
}
function clear() {
  void act(async () => {
    await forgetSelections()
    confirmClear.value = false
    await load()
    toast.success('已清除临时速答的主题词指纹')
  })
}
function pin(direction: Direction) {
  void act(async () => {
    const saved = await saveProject({
      name: direction.label.slice(0, 80),
      keywords: direction.terms,
      question: '',
      active: true,
    })
    toast.success('已设为推荐课题。可在课题中编辑关键词。')
    emit('created', saved.id)
  })
}
function recommend() {
  void act(async () => {
    if (!data.value?.automatic) await focusProject(null, true)
    await router.push({ name: 'papers', query: { tab: 'recommended', matched: '1' } })
  })
}
function link(source: InterestSource) {
  return source.session_id
    ? {
        name: 'pdfSession',
        params: { sessionId: source.session_id },
        query: { page: source.page ? String(source.page) : undefined },
      }
    : { name: 'paperDetail', params: { paperId: source.paper_id } }
}
onMounted(load)
onActivated(() => {
  if (!first) void load()
  first = false
  if (props.sourceId) panel.value?.scrollTo(0, 0)
})
onDeactivated(() => {
  ++request
  confirmClear.value = false
})
watch(
  () => props.sourceId,
  () => panel.value?.scrollTo(0, 0),
)
</script>

<template>
  <section class="auto-interests research-scroll" aria-label="自动研究方向" ref="panel">
    <div v-if="problem" class="research-surface pw-between">
      <span>{{ problem }}</span
      ><button class="pw-btn small" @click="load">重试</button>
    </div>
    <div v-else-if="!data" class="research-surface pw-hint">正在整理本机阅读记录…</div>
    <template v-else>
      <div class="research-surface summary">
        <div class="pw-between">
          <div class="heading">
            <span class="material-symbols-outlined" aria-hidden="true">manage_search</span>
            <h2>近期研究方向</h2>
            <small v-if="data.enabled">{{ ordered.length }} 个</small>
          </div>
          <button
            class="auto-switch"
            role="switch"
            aria-label="自动提炼"
            :aria-checked="data.enabled"
            :disabled="busy"
            @click="update({ enabled: !data.enabled })"
          >
            自动提炼 <i />
          </button>
        </div>
        <template v-if="data.enabled">
          <div class="counter-row pw-between">
            <div class="counts">
              <span title="计入方向的已读论文和读到第 2 页或更后的在读论文"
                ><i class="material-symbols-outlined" aria-hidden="true">menu_book</i
                >{{ data.counts.read }} 篇阅读记录</span
              >
              <span
                ><i class="material-symbols-outlined" aria-hidden="true">select_all</i
                >{{ data.counts.selections }} 处选区</span
              >
              <span
                ><i class="material-symbols-outlined" aria-hidden="true">edit_note</i
                >{{ data.counts.notes }} 条笔记</span
              >
            </div>
            <button v-if="ordered.length" class="pw-btn primary" :disabled="busy" @click="recommend">
              <span class="material-symbols-outlined" aria-hidden="true">auto_awesome</span>
              {{ data.automatic ? '查看方向推荐' : '切换到自动推荐' }}
            </button>
          </div>
          <p>
            {{
              data.automatic ? '「为我推荐」会随阅读和提问自动更新。' : '当前推荐未使用自动方向。'
            }}固定为课题可单独跟踪。
          </p>
        </template>
        <div class="controls">
          <span>仅在本机匹配。速答只保留主题词指纹，不保存临时问答原文。</span>
          <button
            v-if="data.ignored"
            class="pw-link"
            :disabled="busy"
            @click="update({ restore: true })"
          >
            恢复忽略的来源
          </button>
          <button
            v-if="data.saved_selections"
            class="pw-link"
            :disabled="busy"
            @click="confirmClear = true"
          >
            清除速答线索
          </button>
        </div>
      </div>
      <div v-if="!data.enabled || !ordered.length" class="research-surface auto-empty">
        <span class="material-symbols-outlined" aria-hidden="true">{{
          data.enabled ? 'menu_book' : 'pause_circle'
        }}</span>
        <h3>{{ data.enabled ? '暂时没有研究方向' : '自动提炼已暂停' }}</h3>
        <p v-if="data.enabled">
          读一篇论文、在 PDF 里选中文字提问，或写下笔记，系统会从这些记录中提炼方向。
        </p>
        <p v-else>暂停期间不提取新的速答线索，也不会用自动方向推荐。手动课题仍然可用。</p>
        <router-link v-if="data.enabled" class="pw-btn" :to="{ name: 'papers' }">打开论文库</router-link>
      </div>
      <template v-else>
        <small v-if="sourceId && !linked">原推荐依据已更新，以下是当前方向。</small>
        <div class="direction-grid">
          <article
            v-for="direction in ordered.slice(0, limit)"
            :key="direction.sources[0].id"
            data-interest
            class="research-surface interest"
            :class="{ linked: related(direction) }"
          >
            <div class="pw-between">
              <h3>{{ direction.label }}</h3>
              <button
                class="pw-link"
                :disabled="busy"
                title="创建同名课题并启用这些关键词"
                @click="pin(direction)"
              >
                固定为课题
              </button>
            </div>
            <div class="terms">
              <span v-for="term in direction.terms" :key="term">{{ term }}</span>
            </div>
            <div class="pw-between evidence-heading">
              <small
                >{{ related(direction) ? '本次推荐依据' : '相关来源' }} ·
                {{ direction.sources.length }} 篇</small
              >
              <router-link
                class="pw-link"
                :to="{
                  name: 'papers',
                  query: { tab: 'recommended', direction: direction.sources[0].id },
                }"
                >看相关论文</router-link
              >
            </div>
            <div
              v-for="s in direction.sources"
              :key="s.id"
              class="evidence"
              :class="{ chosen: s.id === sourceId }"
            >
              <div>
                <router-link :to="link(s)" :title="s.title">{{ s.title }}</router-link>
                <div class="origins">
                  <small v-if="s.status">{{ s.status === 'read' ? '已读' : '在读' }}</small>
                  <small v-if="s.selections">{{ s.selections }} 处选区</small>
                  <small v-if="s.notes">{{ s.notes }} 条笔记</small>
                  <small v-if="s.page">第 {{ s.page }} 页</small>
                </div>
              </div>
              <button
                class="pw-icon"
                aria-label="忽略此来源"
                title="忽略此来源，保留原始记录"
                :disabled="busy"
                @click="update({ ignore: s.id })"
              >
                <span class="material-symbols-outlined">do_not_disturb_on</span>
              </button>
            </div>
          </article>
        </div>
        <button v-if="ordered.length > limit" class="pw-btn" @click="limit += 6">显示更多方向</button>
      </template>
    </template>
    <WorkspaceDialog
      v-if="confirmClear"
      title="清除速答线索"
      icon="delete_sweep"
      @close="confirmClear = false"
    >
      <p>
        清除
        {{ data?.saved_selections }}
        条临时速答的主题词指纹。已转入正式对话的选区、论文笔记和阅读进度仍会保留。
      </p>
      <template #footer>
        <button class="pw-btn" @click="confirmClear = false">取消</button>
        <button class="pw-btn primary" :disabled="busy" @click="clear">确认清除</button>
      </template>
    </WorkspaceDialog>
  </section>
</template>

<style scoped>
.auto-interests {
  display: flex;
  flex: 1;
  min-height: 0;
  flex-direction: column;
  gap: 16px;
  padding: 0 2px 12px 0;
  container-type: inline-size;
}
.summary {
  padding: 20px 22px 16px;
}
.heading,
.auto-switch,
.counts,
.counts span,
.controls,
.terms,
.origins {
  display: flex;
  align-items: center;
  gap: 9px;
  flex-wrap: wrap;
}
.heading > span,
.auto-empty > span {
  color: var(--accent);
}
h2,
h3,
p {
  margin: 0;
}
h2 {
  font-size: 18px;
}
h3 {
  font-size: 16px;
  line-height: 1.45;
  overflow-wrap: anywhere;
}
p,
.controls,
.auto-switch {
  font-size: 13px;
  color: var(--muted);
  line-height: 1.65;
}
.auto-switch {
  background: none;
  border: none;
  cursor: pointer;
  padding: 5px 0;
  color: var(--ink);
}
.auto-switch i {
  width: 33px;
  border-radius: 24px;
  background: var(--muted);
  padding: 3px;
  box-sizing: border-box;
}
.auto-switch i::after {
  display: block;
  content: '';
  width: 14px;
  height: 14px;
  background: var(--surface);
  border-radius: 100%;
}
.auto-switch[aria-checked='true'] i {
  background: var(--accent);
}
.auto-switch[aria-checked='true'] i::after {
  margin-left: auto;
}
.counter-row {
  margin: 14px 0 8px;
  flex-wrap: wrap;
  gap: 16px;
}
.counts {
  gap: 20px;
  font-size: 14px;
}
.counts span {
  gap: 7px;
}
.counts i {
  font-size: 18px;
  color: var(--accent);
}
.controls {
  gap: 14px;
  border-top: 1px solid var(--line);
  margin-top: 14px;
  padding-top: 12px;
  font-size: 12px;
}
.controls span {
  margin-right: auto;
}
.direction-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(345px, 100%), 1fr));
  gap: 14px;
  align-items: stretch;
}
.interest.linked {
  border-color: var(--accent);
}
.interest .pw-between {
  gap: 12px;
  align-items: baseline;
}
.interest .pw-link {
  white-space: nowrap;
  font-size: 12px;
}
.terms {
  gap: 6px;
  margin: 12px 0 14px;
  min-height: 46px;
  align-content: flex-start;
}
.terms span {
  font-size: 12px;
  padding: 4px 8px;
  color: var(--accent);
  background: color-mix(in srgb, var(--accent) 9%, transparent);
  border-radius: 6px;
  overflow-wrap: anywhere;
}
.evidence-heading {
  display: flex;
  border-bottom: 1px solid var(--line);
  padding-bottom: 8px;
}
.evidence {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding: 12px 0 0;
}
.evidence + .evidence {
  margin-top: 10px;
  border-top: 1px solid var(--line);
}
.evidence a {
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
  font-size: 13px;
  line-height: 1.55;
  text-decoration: none;
  color: var(--ink);
  overflow-wrap: anywhere;
}
.evidence.chosen a,
.evidence a:hover {
  color: var(--accent);
}
.evidence .pw-icon {
  flex-shrink: 0;
}
.origins {
  margin-top: 5px;
  gap: 12px;
}
.auto-empty {
  min-height: 230px;
  display: flex;
  align-items: center;
  justify-content: center;
  flex-direction: column;
  gap: 12px;
  text-align: center;
}
.auto-empty > span {
  font-size: 34px;
}
.auto-empty p {
  max-width: 430px;
}
.auto-empty a {
  text-decoration: none;
}
@container (max-width:480px) {
  .summary {
    padding: 14px;
  }
  .heading {
    gap: 6px;
  }
  .heading small {
    display: none;
  }
  .counts {
    gap: 10px;
  }
  .counts span {
    font-size: 12px;
  }
  .interest {
    padding: 14px;
  }
}
</style>
