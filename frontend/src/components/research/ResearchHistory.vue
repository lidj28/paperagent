<script setup lang="ts">
import { onMounted, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { getHistory, type History, type HistoryItem } from '@/api/research'
import { failureReason } from '../workspace/discoveryState'

const props = defineProps<{ brief?: boolean }>()
const emit = defineEmits<{ more: [] }>()
const state = ref<'all' | 'reading' | 'read'>('all')
const router = useRouter()
const data = ref<History>()
const problem = ref('')
const offset = ref(0)
const loading = ref(true)
const limit = props.brief ? 3 : 20
let request = 0
async function refresh() {
  const key = ++request
  problem.value = ''
  loading.value = true
  try {
    const result = await getHistory(state.value, limit, offset.value)
    if (key !== request) return
    if (!result.items.length && offset.value) {
      offset.value = 0
      return
    }
    data.value = result
  } catch (e) {
    if (key === request) problem.value = failureReason(e)
  } finally {
    if (key === request) loading.value = false
  }
}
function resume(item: HistoryItem) {
  if (item.session_id) void router.push({ name: 'pdfSession', params: { sessionId: item.session_id } })
  else if (item.paper_id) void router.push({ name: 'paperAnalysis', params: { paperId: item.paper_id } })
}
watch(state, () => {
  offset.value = 0
})
watch([state, offset], refresh)
onMounted(refresh)
defineExpose({ refresh })
</script>

<template>
  <section class="reading-list" :class="{ brief }" aria-label="最近阅读">
    <div v-if="brief" class="pw-between">
      <h3>最近阅读</h3>
      <button class="pw-link" @click="emit('more')">全部</button>
    </div>
    <div v-else class="filters pw-inline">
      <button class="pw-btn small" :class="{ marked: state === 'all' }" @click="state = 'all'">
        全部
      </button>
      <button class="pw-btn small" :class="{ marked: state === 'reading' }" @click="state = 'reading'">
        在读 {{ data?.reading_count || 0 }}
      </button>
      <button class="pw-btn small" :class="{ marked: state === 'read' }" @click="state = 'read'">
        已读 {{ data?.read_count || 0 }}
      </button>
    </div>
    <div v-if="problem" role="alert" class="pw-error">
      {{ problem }}<button class="pw-link" @click="refresh">重试</button>
    </div>
    <div v-else-if="!data?.items.length" class="blank pw-hint">
      {{
        loading
          ? '正在读取…'
          : state === 'read'
            ? '还没有标为已读的论文。'
            : state === 'reading'
              ? '暂无在读论文。'
              : '从论文库打开 PDF，即可在这里继续阅读。'
      }}
    </div>
    <template v-else>
      <article v-for="item in data.items" :key="item.session_id || item.paper_id || item.title">
        <div>
          <button class="title" :title="item.title" @click="resume(item)">{{ item.title }}</button>
          <div class="meta">
            <span :class="{ done: item.finished }">{{ item.finished ? '已读' : '在读' }}</span>
            <span v-if="item.page">第 {{ item.page }} 页 / 共 {{ item.page_count }} 页</span>
            <span v-if="!brief">{{ item.opened_at.slice(0, 10) }}</span>
          </div>
          <div v-if="item.page && item.page_count" class="place" aria-hidden="true">
            <div :style="{ width: Math.min(100, (item.page * 100) / item.page_count) + '%' }"></div>
          </div>
        </div>
        <button v-if="!brief" class="pw-btn small" @click="resume(item)">
          {{ item.session_id ? '继续阅读' : '查看论文' }}
        </button>
      </article>
      <div v-if="!brief && data.total > limit" class="pw-between pager">
        <button class="pw-btn small" :disabled="!offset || loading" @click="offset -= limit">
          上一页
        </button>
        <small>{{ 1 + offset }} – {{ offset + data.items.length }} / {{ data.total }}</small>
        <button
          class="pw-btn small"
          :disabled="offset + limit >= data.total || loading"
          @click="offset += limit"
        >
          下一页
        </button>
      </div>
    </template>
  </section>
</template>

<style scoped>
.reading-list {
  min-width: 0;
}
h3 {
  font-size: 14px;
  margin: 0;
}
article {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 20px;
  padding: 17px 0;
  border-bottom: 1px solid var(--line);
}
article > div {
  min-width: 0;
}
article .pw-btn {
  flex: none;
}
article:last-child {
  border-bottom: 0;
}
.title {
  display: -webkit-box;
  -webkit-box-orient: vertical;
  -webkit-line-clamp: 2;
  overflow: hidden;
  font: inherit;
  text-align: left;
  overflow-wrap: anywhere;
  color: var(--ink);
  background: none;
  border: none;
  padding: 0;
  font-weight: 500;
}
.title:hover {
  color: var(--accent);
}
.meta {
  display: flex;
  flex-wrap: wrap;
  gap: 6px 12px;
  color: var(--muted);
  font-size: 12px;
  align-items: center;
  margin-top: 6px;
}
.done {
  color: var(--good);
}
.place {
  margin-top: 10px;
  max-width: 235px;
  border-radius: 8px;
  height: 3px;
  background: var(--line);
  overflow: hidden;
}
.place div {
  background: var(--accent);
  height: 100%;
  border-radius: inherit;
}
.pager,
.blank {
  margin-top: 15px;
}
.brief article {
  padding: 13px 0;
}
.brief .title {
  font-size: 13px;
}
.brief .meta {
  gap: 6px;
}
.brief .place {
  max-width: 100%;
}
.filters {
  flex-wrap: wrap;
}
</style>
