<script setup lang="ts">
/**
 * 待办清单 —— 模型自己列的调查计划，实时反映勾选态
 *
 * 「重跑」走后端专用接口（作废该条名下的结论 + 置回 pending + 注入重做指令）；
 * 「加一条」没有独立接口，也不该有 —— 清单归模型维护，用户想加就是一句插话，
 * 由模型自行 update_todos。这里如实提示「已请求」，不假装本地插入成功。
 */
import { ref, computed } from 'vue'
import { findingKindMeta, type AnalysisTodo } from '@/api/analysis'

const props = defineProps<{
  todos: AnalysisTodo[]
  /** 运行进行中且在内存里，才能干预 */
  canIntervene: boolean
}>()

const emit = defineEmits<{
  rerun: [todoId: string, note: string]
  add: [text: string]
}>()

const STATUS_META: Record<string, { icon: string; label: string; cls: string }> = {
  pending: { icon: '○', label: '待查', cls: 'is-pending' },
  doing: { icon: '◐', label: '进行中', cls: 'is-doing' },
  done: { icon: '●', label: '已完成', cls: 'is-done' },
  blocked: { icon: '⊘', label: '受阻', cls: 'is-blocked' },
}

function meta(status: string) {
  return STATUS_META[status] || STATUS_META.pending
}

// expect 是模型声明「这条打算产出哪类证据」。空串 = 没声明，不显示徽章 ——
// 空串跟「背景类」不是一回事，拿 context 的灰徽章去顶会读成模型主动声明了背景
function expectMeta(todo: AnalysisTodo) {
  return todo.expect ? findingKindMeta(todo.expect) : null
}

const counts = computed(() => {
  const done = props.todos.filter(t => t.status === 'done').length
  // 硬活条数：一眼看出这份计划里有多少条打算做真核查，而不是只读背景
  const hard = props.todos.filter(t => t.expect && findingKindMeta(t.expect).substantive).length
  const declared = props.todos.filter(t => t.expect).length
  return { done, total: props.todos.length, hard, declared }
})

// ── 重跑 ──
const rerunFor = ref<string | null>(null)
const rerunNote = ref('')

function openRerun(todoId: string) {
  rerunFor.value = rerunFor.value === todoId ? null : todoId
  rerunNote.value = ''
}

function confirmRerun(todoId: string) {
  emit('rerun', todoId, rerunNote.value.trim())
  rerunFor.value = null
  rerunNote.value = ''
}

// ── 新增 ──
const adding = ref(false)
const newText = ref('')

function confirmAdd() {
  const text = newText.value.trim()
  if (!text) return
  emit('add', text)
  newText.value = ''
  adding.value = false
}
</script>

<template>
  <div class="todo-col">
    <header class="col-head">
      <span class="col-title">待办清单</span>
      <div class="col-counts">
        <span
          v-if="counts.declared"
          class="col-hard"
          :class="{ none: !counts.hard }"
          title="打算做真核查（非背景类）的待办条数"
        >硬活 {{ counts.hard }}</span>
        <span v-if="counts.total" class="col-count">{{ counts.done }}/{{ counts.total }}</span>
      </div>
    </header>

    <div class="todo-body">
      <p v-if="!todos.length" class="empty">
        模型还没提交调查清单 —— 它会先读完大纲，再决定这篇要查什么。
      </p>

      <ul v-else class="todo-list">
        <li
          v-for="todo in todos"
          :key="todo.id"
          class="todo-item"
          :class="meta(todo.status).cls"
        >
          <div class="todo-main">
            <span class="todo-icon" :title="meta(todo.status).label">{{ meta(todo.status).icon }}</span>
            <div class="todo-text-wrap">
              <span class="todo-id">{{ todo.id }}</span>
              <span
                v-if="expectMeta(todo)"
                class="todo-expect"
                :style="{ color: expectMeta(todo)!.color }"
                :title="expectMeta(todo)!.hint"
              >{{ expectMeta(todo)!.label }}</span>
              <span class="todo-text">{{ todo.text }}</span>
            </div>
          </div>

          <p v-if="todo.note" class="todo-note">{{ todo.note }}</p>

          <div v-if="canIntervene" class="todo-actions">
            <button class="mini-btn" @click="openRerun(todo.id)">
              {{ rerunFor === todo.id ? '取消' : '重跑' }}
            </button>
          </div>

          <div v-if="rerunFor === todo.id" class="rerun-box">
            <textarea
              v-model="rerunNote"
              class="rerun-input"
              rows="2"
              placeholder="这次要注意什么？（可留空）"
              @keydown.ctrl.enter="confirmRerun(todo.id)"
            />
            <div class="rerun-hint">
              这条名下已有的结论会被作废，模型重新取证。
            </div>
            <button class="mini-btn primary" @click="confirmRerun(todo.id)">确认重跑</button>
          </div>
        </li>
      </ul>
    </div>

    <footer v-if="canIntervene" class="todo-foot">
      <div v-if="adding" class="add-box">
        <textarea
          v-model="newText"
          class="rerun-input"
          rows="2"
          placeholder="想让它补查什么？写成可证伪的具体动作"
          @keydown.ctrl.enter="confirmAdd"
        />
        <div class="rerun-hint">会作为插话发给模型，由它决定加进清单的哪个位置。</div>
        <div class="add-actions">
          <button class="mini-btn" @click="adding = false">取消</button>
          <button class="mini-btn primary" @click="confirmAdd">发给模型</button>
        </div>
      </div>
      <button v-else class="add-btn" @click="adding = true">+ 加一条</button>
    </footer>
  </div>
</template>

<style scoped>
.todo-col {
  display: flex;
  flex-direction: column;
  height: 100%;
  min-height: 0;
  background: var(--bg-panel);
  border-right: var(--border-base);
}

.col-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 0.75rem 0.9rem;
  border-bottom: var(--border-base);
  flex-shrink: 0;
}

.col-title {
  font-family: var(--font-head);
  font-size: 0.95rem;
  font-weight: 600;
  letter-spacing: 0.04em;
  color: var(--c-text-main);
}

.col-counts {
  display: flex;
  align-items: center;
  gap: 0.35rem;
}

.col-count {
  font-size: 0.75rem;
  color: var(--c-primary);
  font-family: var(--font-head);
}

/* 一条硬活都没有时转成警示色 —— harness 那边也会为此注入一次提醒 */
.col-hard {
  font-size: 0.66rem;
  font-family: var(--font-head);
  color: var(--c-success);
  border: 1px solid color-mix(in srgb, currentColor 35%, transparent);
  border-radius: 4px;
  padding: 0.02rem 0.28rem;
  cursor: help;
}

.col-hard.none {
  color: var(--c-warning);
}

.todo-body {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
  padding: 0.6rem;
}

.empty {
  font-size: 0.8rem;
  line-height: 1.6;
  color: var(--c-text-muted);
  padding: 0.5rem;
  margin: 0;
}

.todo-list {
  list-style: none;
  margin: 0;
  padding: 0;
  display: flex;
  flex-direction: column;
  gap: 0.4rem;
}

.todo-item {
  border: var(--border-base);
  border-radius: 8px;
  padding: 0.5rem 0.55rem;
  background: var(--bg-card);
  transition: border-color 0.15s;
}

.todo-item.is-doing {
  border-color: rgba(0, 242, 255, 0.45);
}

.todo-item.is-done {
  opacity: 0.72;
}

.todo-item.is-blocked {
  border-color: rgba(250, 173, 20, 0.45);
}

.todo-main {
  display: flex;
  gap: 0.45rem;
}

.todo-icon {
  font-size: 0.8rem;
  line-height: 1.5;
  flex-shrink: 0;
  color: var(--c-text-muted);
}

.is-doing .todo-icon {
  color: var(--c-primary);
}

.is-done .todo-icon {
  color: var(--c-success);
}

.is-blocked .todo-icon {
  color: var(--c-warning);
}

.todo-text-wrap {
  min-width: 0;
}

.todo-id {
  font-family: var(--font-head);
  font-size: 0.7rem;
  color: var(--c-primary);
  margin-right: 0.35rem;
  letter-spacing: 0.05em;
}

.todo-text {
  font-size: 0.8rem;
  line-height: 1.55;
  color: var(--c-text-main);
  word-break: break-word;
}

/* 颜色逐条来自 FINDING_KIND_META，与证据卡上的 kind 徽章同一套配色 */
.todo-expect {
  font-size: 0.64rem;
  border: 1px solid color-mix(in srgb, currentColor 35%, transparent);
  background: color-mix(in srgb, currentColor 8%, transparent);
  border-radius: 4px;
  padding: 0.02rem 0.26rem;
  margin-right: 0.35rem;
  cursor: help;
  white-space: nowrap;
}

.is-done .todo-text {
  text-decoration: line-through;
  text-decoration-color: rgba(148, 163, 184, 0.5);
}

.todo-note {
  margin: 0.35rem 0 0 1.25rem;
  font-size: 0.72rem;
  line-height: 1.5;
  color: var(--c-text-muted);
  border-left: 2px solid var(--c-border);
  padding-left: 0.4rem;
}

.todo-actions {
  display: flex;
  justify-content: flex-end;
  margin-top: 0.3rem;
}

.mini-btn {
  background: transparent;
  border: var(--border-base);
  color: var(--c-text-muted);
  font-size: 0.7rem;
  font-family: var(--font-body);
  padding: 0.15rem 0.5rem;
  border-radius: 5px;
  cursor: pointer;
  transition: all 0.15s;
}

.mini-btn:hover {
  color: var(--c-primary);
  border-color: var(--c-primary);
}

.mini-btn.primary {
  color: var(--c-primary);
  border-color: rgba(0, 242, 255, 0.4);
}

.rerun-box,
.add-box {
  margin-top: 0.4rem;
  display: flex;
  flex-direction: column;
  gap: 0.3rem;
}

.rerun-input {
  width: 100%;
  background: var(--bg-main);
  border: var(--border-base);
  border-radius: 6px;
  color: var(--c-text-main);
  font-family: var(--font-body);
  font-size: 0.75rem;
  line-height: 1.5;
  padding: 0.35rem 0.45rem;
  resize: vertical;
}

.rerun-input:focus {
  outline: none;
  border-color: var(--c-primary);
}

.rerun-hint {
  font-size: 0.68rem;
  color: var(--c-text-muted);
  line-height: 1.45;
}

.add-actions {
  display: flex;
  gap: 0.35rem;
  justify-content: flex-end;
}

.todo-foot {
  flex-shrink: 0;
  padding: 0.5rem 0.6rem;
  border-top: var(--border-base);
}

.add-btn {
  width: 100%;
  background: transparent;
  border: 1px dashed var(--c-border);
  color: var(--c-text-muted);
  font-size: 0.75rem;
  font-family: var(--font-body);
  padding: 0.35rem;
  border-radius: 6px;
  cursor: pointer;
  transition: all 0.15s;
}

.add-btn:hover {
  color: var(--c-primary);
  border-color: var(--c-primary);
}
</style>
