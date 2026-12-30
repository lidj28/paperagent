<script setup lang="ts">
import { reactive } from 'vue'
import WorkspaceDialog from './WorkspaceDialog.vue'
import { readingLabels, newFilters, type LibraryFilters } from './discoveryState'
const props = defineProps<{ filters: LibraryFilters; topics: string[] }>()
const emit = defineEmits<{ apply: [value: LibraryFilters]; close: [] }>()
const draft = reactive({ ...props.filters })
function changeTriage() {
  if (draft.triage === 'pending') {
    draft.analyzed = 'false'
    draft.minScore = 0
  }
}
function changeAnalysis() {
  if (draft.analyzed === 'true' && draft.triage === 'pending') draft.triage = ''
  if (draft.analyzed === 'false') draft.minScore = 0
}
function changeScore() {
  if (draft.minScore > 0) {
    draft.analyzed = 'true'
    changeAnalysis()
  }
}
function reset() {
  Object.assign(draft, newFilters(), {
    source: draft.source,
    search: draft.search,
    jobId: draft.jobId,
    subscriptionId: draft.subscriptionId,
    subscriptionName: draft.subscriptionName,
    sort: draft.sort,
  })
}
</script>

<template>
  <WorkspaceDialog title="筛选论文" icon="tune" @close="emit('close')">
    <form id="library-filters" class="pw-form" @submit.prevent="emit('apply', draft)">
      <div class="pw-fields">
        <label
          >快筛结论
          <select v-model="draft.triage" @change="changeTriage">
            <option value="">不限</option>
            <option value="pending">待快筛</option>
            <option value="worth">建议深读</option>
            <option value="skip">建议暂缓</option>
          </select>
        </label>
        <label
          >深读进度
          <select v-model="draft.analyzed" @change="changeAnalysis">
            <option value="">不限</option>
            <option value="true">已分析</option>
            <option value="false">未分析</option>
          </select>
        </label>
        <label
          >阅读状态
          <select v-model="draft.reading">
            <option value="">不限</option>
            <option v-for="(label, key) in readingLabels" :key="key" :value="key">{{ label }}</option>
          </select>
        </label>
        <label
          >最低深读评分<input
            v-model.number="draft.minScore"
            @change="changeScore"
            type="number"
            required
            step="0.1"
            min="0"
            max="10"
        /></label>
        <label>发表起始日<input v-model="draft.from" type="date" :max="draft.to || undefined" /></label>
        <label>发表截止日<input v-model="draft.to" type="date" :min="draft.from || undefined" /></label>
      </div>
      <label>研究主题<input v-model="draft.topic" placeholder="例如 cs.AI" /></label>
      <div class="pw-inline topics">
        <button
          v-for="t in topics"
          :key="t"
          type="button"
          class="pw-btn"
          :class="{ on: draft.topic === t }"
          @click="draft.topic = t === draft.topic ? '' : t"
        >
          {{ t }}
        </button>
      </div>
      <label class="pw-check"
        ><input v-model="draft.pdfOnly" type="checkbox" />仅显示有 PDF 文件或链接的论文</label
      >
    </form>
    <template #footer>
      <button class="pw-link" style="margin-right: auto" @click="reset">重置条件</button>
      <button class="pw-btn" @click="emit('close')">取消</button>
      <button type="submit" class="pw-btn primary" form="library-filters">应用筛选</button>
    </template>
  </WorkspaceDialog>
</template>
<style scoped>
.topics {
  flex-wrap: wrap;
}
.topics .pw-btn {
  min-height: 26px;
  font-size: 12px;
}
.on {
  background: var(--tint);
  color: var(--accent);
}
</style>
