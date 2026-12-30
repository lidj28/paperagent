<script setup lang="ts">
/**
 * 证据卡 —— 一条结论 + 它的锚点
 *
 * 锚点分两种：[p.N] 点击跳 pdf-reader 对应页；URL / paper_id 是外部证据，
 * 点击开新标签或什么都不做。无锚点的结论会显式标出来 —— 那种判断按纪律
 * 本来就不该提交，藏起来只会让报告看着更可信。
 */
import { ref, computed, watch } from 'vue'
import {
  anchorPage,
  findingKindMeta,
  FINDING_KIND_META,
  FINDING_KIND_ORDER,
  type AnalysisFinding,
} from '@/api/analysis'

const props = defineProps<{
  finding: AnalysisFinding
  /** 运行还活着才能改 */
  editable?: boolean
  /** 父组件回灌的保存失败原因（如锚点越界），非空时重新打开编辑框 */
  saveError?: string
}>()

const emit = defineEmits<{
  remember: [finding: AnalysisFinding]
  anchor: [anchor: string]
  save: [findingId: string, updates: Record<string, unknown>]
}>()

const CONFIDENCE_META: Record<string, { label: string; cls: string }> = {
  high: { label: '高', cls: 'conf-high' },
  medium: { label: '中', cls: 'conf-medium' },
  low: { label: '低', cls: 'conf-low' },
}

const conf = computed(() => CONFIDENCE_META[props.finding.confidence] || CONFIDENCE_META.medium)

// 核查类型徽章。谎报是可能的（硬校验只保证证据形状配得上声明），
// 所以这里必须一直露出来 —— 用户看得见每条结论声称做了哪种核查，才有的核对
const kind = computed(() => findingKindMeta(props.finding.kind))

const expanded = ref(false)
const editing = ref(false)
const draft = ref({ claim: '', detail: '', anchors: '', confidence: 'medium', kind: 'context' })

function startEdit() {
  draft.value = {
    claim: props.finding.claim,
    detail: props.finding.detail || '',
    anchors: (props.finding.anchors || []).join(' '),
    confidence: props.finding.confidence || 'medium',
    kind: props.finding.kind || 'context',
  }
  editing.value = true
  expanded.value = true
}

function submit() {
  const anchors = draft.value.anchors.split(/[\s,，]+/).map(a => a.trim()).filter(Boolean)
  emit('save', props.finding.id, {
    claim: draft.value.claim.trim(),
    detail: draft.value.detail.trim(),
    anchors,
    confidence: draft.value.confidence,
    kind: draft.value.kind,
  })
  editing.value = false
}

// 后端拒了（锚点越界之类）→ 把编辑框重新打开，草稿还在，用户改一处就能重提
watch(
  () => props.saveError,
  message => {
    if (message) editing.value = true
  }
)

function onAnchor(a: string) {
  emit('anchor', a)
}

function anchorLabel(a: string): string {
  const page = anchorPage(a)
  if (page !== null) return `p.${page}`
  try {
    return new URL(a).hostname.replace(/^www\./, '')
  } catch {
    return a.length > 24 ? a.slice(0, 24) + '…' : a
  }
}
</script>

<template>
  <div class="finding-card" :class="{ edited: finding.edited_by_user, context: !kind.substantive }">
    <div class="fc-head">
      <span class="fc-id">{{ finding.id }}</span>
      <span class="fc-kind" :style="{ color: kind.color }" :title="kind.hint">{{ kind.label }}</span>
      <span class="fc-conf" :class="conf.cls">置信 {{ conf.label }}</span>
      <span v-if="finding.todo_id" class="fc-todo">← {{ finding.todo_id }}</span>
      <span
        v-if="finding.near_duplicate_of"
        class="fc-dup"
        :title="`与 ${finding.near_duplicate_of} 说的几乎是同一件事，两条都保留了`"
      >≈ {{ finding.near_duplicate_of }}</span>
      <span v-if="finding.edited_by_user" class="fc-edited">已由你修改</span>
      <div class="fc-spacer" />
      <button v-if="!editing" class="fc-btn" aria-label="保存分析结论" @click="emit('remember',finding)">存入课题</button>
      <button v-if="editable && !editing" class="fc-btn" @click="startEdit">编辑</button>
    </div>

    <template v-if="!editing">
      <p class="fc-claim">{{ finding.claim }}</p>

      <div class="fc-anchors">
        <button
          v-for="a in finding.anchors"
          :key="a"
          class="anchor-chip"
          :class="{ external: anchorPage(a) === null }"
          :title="a"
          @click="onAnchor(a)"
        >
          {{ anchorLabel(a) }}
        </button>
        <span v-if="!finding.anchors?.length" class="no-anchor">无锚点</span>
      </div>

      <template v-if="finding.detail">
        <p v-if="expanded" class="fc-detail">{{ finding.detail }}</p>
        <button class="fc-more" @click="expanded = !expanded">
          {{ expanded ? '收起' : '展开说明' }}
        </button>
      </template>
    </template>

    <div v-else class="fc-edit">
      <label class="fc-label">结论</label>
      <textarea v-model="draft.claim" class="fc-input" rows="3" />
      <label class="fc-label">说明</label>
      <textarea v-model="draft.detail" class="fc-input" rows="2" />
      <label class="fc-label">锚点（空格分隔，页码写 [p.7]）</label>
      <input v-model="draft.anchors" class="fc-input" />
      <label class="fc-label">核查类型</label>
      <select v-model="draft.kind" class="fc-input">
        <option v-for="k in FINDING_KIND_ORDER" :key="k" :value="k">
          {{ FINDING_KIND_META[k].label }}{{ FINDING_KIND_META[k].substantive ? '' : '（不计入实质核查）' }}
        </option>
      </select>
      <!-- 改类型要连带过后端的证据形状校验（如 contradiction 至少两个不同页锚点），
           不合规会被拒回来，错误信息落在下面的 fc-error 里 -->
      <p class="fc-kind-hint">{{ FINDING_KIND_META[draft.kind]?.hint }}</p>
      <label class="fc-label">置信度</label>
      <select v-model="draft.confidence" class="fc-input">
        <option value="high">高</option>
        <option value="medium">中</option>
        <option value="low">低</option>
      </select>
      <p v-if="saveError" class="fc-error">{{ saveError }}</p>      <p class="fc-hint">保存后会如实告诉模型「这条被你改过」，后续引用以改后版本为准。</p>
      <div class="fc-edit-actions">
        <button class="fc-btn" @click="editing = false">取消</button>
        <button class="fc-btn primary" @click="submit">保存</button>
      </div>
    </div>
  </div>
</template>

<style scoped>
.finding-card {
  border: var(--border-base);
  border-left: 2px solid rgba(0, 242, 255, 0.5);
  border-radius: 8px;
  background: var(--bg-card);
  padding: 0.55rem 0.65rem;
}

.finding-card.edited {
  border-left-color: var(--c-warning);
}

/* 背景类不构成判断，压低存在感 —— 但不隐藏，它仍是有用的上下文 */
.finding-card.context {
  border-left-color: var(--c-border);
}

.fc-head {
  display: flex;
  align-items: center;
  gap: 0.4rem;
  margin-bottom: 0.3rem;
  flex-wrap: wrap;
}

.fc-id {
  font-family: var(--font-head);
  font-size: 0.72rem;
  letter-spacing: 0.05em;
  color: var(--c-primary);
}

.fc-conf {
  font-size: 0.65rem;
  padding: 0.05rem 0.3rem;
  border-radius: 4px;
  border: var(--border-base);
  color: var(--c-text-muted);
}

/* 前景色由 FINDING_KIND_META 逐条给（跟随主题的 CSS 变量），边框跟着取同色淡版 */
.fc-kind {
  font-size: 0.65rem;
  padding: 0.05rem 0.32rem;
  border-radius: 4px;
  border: 1px solid color-mix(in srgb, currentColor 35%, transparent);
  background: color-mix(in srgb, currentColor 8%, transparent);
  cursor: help;
  white-space: nowrap;
}

.fc-dup {
  font-size: 0.65rem;
  color: var(--c-text-muted);
  cursor: help;
}

.conf-high {
  color: var(--c-success);
  border-color: rgba(82, 196, 26, 0.4);
}

.conf-low {
  color: var(--c-warning);
  border-color: rgba(250, 173, 20, 0.4);
}

.fc-todo,
.fc-edited {
  font-size: 0.65rem;
  color: var(--c-text-muted);
}

.fc-edited {
  color: var(--c-warning);
}

.fc-spacer {
  flex: 1;
}

.fc-btn {
  background: transparent;
  border: var(--border-base);
  color: var(--c-text-muted);
  font-size: 0.68rem;
  font-family: var(--font-body);
  padding: 0.1rem 0.4rem;
  border-radius: 5px;
  cursor: pointer;
  transition: all 0.15s;
}

.fc-btn:hover {
  color: var(--c-primary);
  border-color: var(--c-primary);
}

.fc-btn.primary {
  color: var(--c-primary);
  border-color: rgba(0, 242, 255, 0.4);
}

.fc-claim {
  margin: 0;
  font-size: 0.82rem;
  line-height: 1.6;
  color: var(--c-text-main);
  word-break: break-word;
}

.fc-anchors {
  display: flex;
  flex-wrap: wrap;
  gap: 0.25rem;
  margin-top: 0.35rem;
}

.anchor-chip {
  background: var(--c-primary-dim);
  border: 1px solid rgba(0, 242, 255, 0.35);
  color: var(--c-primary);
  font-family: var(--font-head);
  font-size: 0.68rem;
  letter-spacing: 0.03em;
  padding: 0.05rem 0.35rem;
  border-radius: 4px;
  cursor: pointer;
  transition: all 0.15s;
}

.anchor-chip:hover {
  background: rgba(0, 242, 255, 0.28);
}

.anchor-chip.external {
  background: transparent;
  border-color: var(--c-border);
  color: var(--c-text-muted);
}

.no-anchor {
  font-size: 0.68rem;
  color: var(--c-alert);
}

.fc-detail {
  margin: 0.35rem 0 0;
  font-size: 0.75rem;
  line-height: 1.6;
  color: var(--c-text-muted);
  white-space: pre-wrap;
  word-break: break-word;
}

.fc-more {
  background: none;
  border: none;
  color: var(--c-text-muted);
  font-size: 0.68rem;
  padding: 0.2rem 0;
  cursor: pointer;
}

.fc-more:hover {
  color: var(--c-primary);
}

.fc-edit {
  display: flex;
  flex-direction: column;
  gap: 0.25rem;
}

.fc-label {
  font-size: 0.68rem;
  color: var(--c-text-muted);
  margin-top: 0.2rem;
}

.fc-input {
  width: 100%;
  background: var(--bg-main);
  border: var(--border-base);
  border-radius: 6px;
  color: var(--c-text-main);
  font-family: var(--font-body);
  font-size: 0.76rem;
  line-height: 1.5;
  padding: 0.3rem 0.4rem;
  resize: vertical;
}

.fc-input:focus {
  outline: none;
  border-color: var(--c-primary);
}

.fc-error {
  margin: 0.2rem 0 0;
  font-size: 0.7rem;
  color: var(--c-alert);
  line-height: 1.45;
}

.fc-hint {
  margin: 0.2rem 0 0;
  font-size: 0.68rem;
  color: var(--c-text-muted);
  line-height: 1.45;
}

.fc-kind-hint {
  margin: 0.15rem 0 0;
  font-size: 0.66rem;
  color: var(--c-text-muted);
  line-height: 1.4;
}

.fc-edit-actions {
  display: flex;
  gap: 0.35rem;
  justify-content: flex-end;
  margin-top: 0.3rem;
}
</style>
