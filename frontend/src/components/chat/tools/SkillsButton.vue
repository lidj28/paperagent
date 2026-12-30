<script setup lang="ts">
/**
 * Skills Button — .claude/skills/ 技能包范围开关
 *
 * 三档语义（技能默认常驻，这个开关只用来"少给点噪音"）：
 * - all:    全部技能进目录（默认）
 * - manual: 只把选中的技能放进目录
 * - off:    完全不注入 load_skill / read_skill_file
 *
 * 注意：manual 是**目录过滤**而非权限闸门 —— 模型仍可 load_skill 一个不在
 * 范围内的技能名，与后端 get_skill_tool_definitions 的注释保持一致。
 */
import { ref, computed, inject, watch, nextTick, onMounted, onBeforeUnmount } from 'vue'
import type { Ref } from 'vue'
import { listRegistrySkills, type RegistrySkill } from '@/api/skills'

export type SkillsMode = 'all' | 'manual' | 'off'
const MENU_ID = 'skills'

const props = defineProps<{
  mode?: SkillsMode
  selectedSkills?: string[]
  disabled?: boolean
}>()

const emit = defineEmits<{
  'update:mode': [value: SkillsMode]
  'update:selectedSkills': [value: string[]]
}>()

// 每个输入栏实例首次挂载时拉一次；后端 registry 是内存缓存，代价可忽略
const skills = ref<RegistrySkill[]>([])
const loading = ref(false)

async function loadSkills() {
  if (loading.value || skills.value.length > 0) return
  loading.value = true
  try {
    const res = await listRegistrySkills()
    if (res.success) skills.value = res.skills.filter(s => s.enabled !== false)
  } catch (e) {
    console.warn('[SkillsButton] 加载技能列表失败', e)
  } finally {
    loading.value = false
  }
}

const modes: { value: SkillsMode; label: string; icon: string; desc: string }[] = [
  { value: 'all', label: '全部技能', icon: 'auto_awesome', desc: '模型可按需加载任意技能包' },
  { value: 'manual', label: '仅这些', icon: 'checklist', desc: '只把选中的技能放进目录' },
  { value: 'off', label: '关闭', icon: 'block', desc: '不提供技能包加载能力' },
]

const currentMode = computed<SkillsMode>(() => props.mode || 'all')
const selectedList = computed(() => props.selectedSkills || [])
const currentModeInfo = computed(() => modes.find(m => m.value === currentMode.value) || modes[0])

const selectedCount = computed(() =>
  currentMode.value === 'manual' ? selectedList.value.length : 0
)

const btnTitle = computed(() => {
  if (currentMode.value === 'off') return '技能包：关闭'
  if (currentMode.value === 'manual') return `技能包：仅 ${selectedList.value.length} 个`
  return `技能包：全部（${skills.value.length}）`
})

// --- 共享菜单状态 ---
const activeMenu = inject<Ref<string | null>>('activeMenu', ref(null))
const setActiveMenu = inject<(id: string | null) => void>('setActiveMenu', () => {})

const showPanel = computed({
  get: () => activeMenu.value === MENU_ID,
  set: (val: boolean) => setActiveMenu(val ? MENU_ID : null),
})

// --- Teleport 定位 ---
const btnRef = ref<HTMLElement | null>(null)
const panelStyle = ref<Record<string, string>>({})

function updatePanelPosition() {
  if (!btnRef.value) return
  const rect = btnRef.value.getBoundingClientRect()
  const panelWidth = 268
  let left = rect.left + rect.width / 2 - panelWidth / 2
  if (left < 8) left = 8
  if (left + panelWidth > window.innerWidth - 8) left = window.innerWidth - 8 - panelWidth
  panelStyle.value = {
    position: 'fixed',
    bottom: `${window.innerHeight - rect.top + 8}px`,
    left: `${left}px`,
    width: `${panelWidth}px`,
  }
}

watch(showPanel, async (val) => {
  if (val) {
    await nextTick()
    updatePanelPosition()
  }
})

function onDocumentClick(e: MouseEvent) {
  if (!showPanel.value) return
  const target = e.target as HTMLElement
  if (btnRef.value?.contains(target)) return
  const panel = document.querySelector('.skills-selection-panel-teleported')
  if (panel?.contains(target)) return
  showPanel.value = false
}

onMounted(() => {
  document.addEventListener('click', onDocumentClick)
  loadSkills()
})

onBeforeUnmount(() => {
  document.removeEventListener('click', onDocumentClick)
})

function togglePanel() {
  if (props.disabled) return
  showPanel.value = !showPanel.value
  if (showPanel.value) loadSkills()
}

function selectMode(mode: SkillsMode) {
  emit('update:mode', mode)
  // 切到"仅这些"但一个都没选时，默认全选，避免变成静默关闭
  if (mode === 'manual' && selectedList.value.length === 0 && skills.value.length > 0) {
    emit('update:selectedSkills', skills.value.map(s => s.name))
  }
  if (mode !== 'manual') showPanel.value = false
}

function toggleSkill(name: string) {
  const current = [...selectedList.value]
  const index = current.indexOf(name)
  if (index === -1) current.push(name)
  else current.splice(index, 1)
  emit('update:selectedSkills', current)
}

function isSelected(name: string): boolean {
  return selectedList.value.includes(name)
}

function shortDesc(text: string): string {
  const t = (text || '').replace(/\s+/g, ' ').trim()
  return t.length > 70 ? `${t.slice(0, 70)}…` : t
}
</script>

<template>
  <div ref="btnRef" class="skills-btn-wrapper">
    <button
      class="tool-btn"
      :class="{ active: currentMode !== 'off', manual: currentMode === 'manual' }"
      :disabled="disabled"
      :title="btnTitle"
      @click.stop="togglePanel"
    >
      <span class="material-symbols-outlined">{{ currentModeInfo.icon }}</span>
      <span v-if="selectedCount > 0" class="count-badge">{{ selectedCount }}</span>
    </button>

    <Teleport to="body">
      <Transition name="fade-slide">
        <div
          v-if="showPanel"
          class="selection-panel skills-selection-panel-teleported"
          :style="panelStyle"
        >
          <div class="panel-header">
            <span class="material-symbols-outlined">auto_awesome</span>
            <span>技能包</span>
            <span v-if="skills.length > 0" class="skill-count">{{ skills.length }} 个</span>
          </div>

          <div class="mode-options">
            <button
              v-for="m in modes"
              :key="m.value"
              class="mode-option"
              :class="{ selected: currentMode === m.value }"
              @click="selectMode(m.value)"
            >
              <span class="material-symbols-outlined">{{ m.icon }}</span>
              <div class="mode-info">
                <span class="mode-label">{{ m.label }}</span>
                <span class="mode-desc">{{ m.desc }}</span>
              </div>
              <span v-if="currentMode === m.value" class="material-symbols-outlined check">check</span>
            </button>
          </div>

          <template v-if="currentMode === 'manual'">
            <div class="divider"></div>

            <div v-if="loading" class="empty-state">
              <span class="material-symbols-outlined">hourglass_empty</span>
              <span>加载中…</span>
            </div>

            <div v-else-if="skills.length === 0" class="empty-state">
              <span class="material-symbols-outlined">folder_off</span>
              <span>.claude/skills/ 下暂无技能包</span>
            </div>

            <div v-else class="skill-list">
              <label
                v-for="s in skills"
                :key="s.name"
                class="skill-item"
                :class="{ selected: isSelected(s.name) }"
              >
                <input type="checkbox" :checked="isSelected(s.name)" @change="toggleSkill(s.name)" />
                <div class="skill-info">
                  <span class="skill-name">{{ s.name }}</span>
                  <span class="skill-desc">{{ shortDesc(s.description) }}</span>
                </div>
              </label>
            </div>
          </template>
        </div>
      </Transition>
    </Teleport>
  </div>
</template>

<style scoped>
.skills-btn-wrapper {
  position: relative;
}

.tool-btn {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 32px;
  height: 32px;
  border: none;
  border-radius: 6px;
  background: transparent;
  color: var(--c-text-secondary);
  cursor: pointer;
  transition: all 0.2s ease;
  position: relative;
}

/* 排除 active：否则 hover 样式会盖住开启态高亮（点击后不即时变色） */
.tool-btn:hover:not(:disabled):not(.active) {
  background: var(--bg-hover);
  color: var(--c-text);
}

.tool-btn.active:hover:not(:disabled) {
  filter: brightness(1.15);
}

.tool-btn:disabled {
  opacity: 0.4;
  cursor: not-allowed;
}

.tool-btn.active {
  color: var(--c-primary);
  background: var(--c-primary-soft);
}

.tool-btn .material-symbols-outlined {
  font-size: 20px;
}

.count-badge {
  position: absolute;
  top: -4px;
  right: -4px;
  min-width: 16px;
  height: 16px;
  padding: 0 4px;
  font-size: 10px;
  font-weight: 600;
  line-height: 16px;
  text-align: center;
  color: white;
  background: var(--c-primary);
  border-radius: 8px;
}
</style>

<!-- Unscoped styles for teleported panel -->
<style>
.skills-selection-panel-teleported {
  max-height: 420px;
  display: flex;
  flex-direction: column;
  background: var(--bg-card, #1a1a2e);
  border: 1px solid var(--c-border);
  border-radius: 10px;
  overflow: hidden;
  box-shadow: 0 8px 24px rgba(0, 0, 0, 0.3);
  z-index: 10000;
}

.skills-selection-panel-teleported .panel-header {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 10px 12px;
  border-bottom: 1px solid var(--c-border);
  font-size: 13px;
  font-weight: 600;
  color: var(--c-text-main, #fff);
  background: var(--bg-panel);
}

.skills-selection-panel-teleported .panel-header .material-symbols-outlined {
  font-size: 18px;
}

.skills-selection-panel-teleported .skill-count {
  margin-left: auto;
  font-size: 11px;
  font-weight: 500;
  color: var(--c-text-muted);
}

.skills-selection-panel-teleported .mode-options {
  padding: 6px;
}

.skills-selection-panel-teleported .mode-option {
  display: flex;
  align-items: center;
  gap: 10px;
  width: 100%;
  padding: 8px 10px;
  border: none;
  border-radius: 6px;
  background: transparent;
  color: var(--c-text-main, #fff);
  text-align: left;
  cursor: pointer;
  transition: background 0.15s ease;
}

.skills-selection-panel-teleported .mode-option:hover {
  background: var(--bg-panel-hover);
}

.skills-selection-panel-teleported .mode-option.selected {
  background: var(--c-primary-soft, var(--c-primary-dim));
}

.skills-selection-panel-teleported .mode-option > .material-symbols-outlined {
  font-size: 18px;
  color: var(--c-text-muted);
}

.skills-selection-panel-teleported .mode-option.selected > .material-symbols-outlined {
  color: var(--c-primary);
}

.skills-selection-panel-teleported .mode-info {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.skills-selection-panel-teleported .mode-label {
  font-size: 13px;
  font-weight: 500;
}

.skills-selection-panel-teleported .mode-desc {
  font-size: 11px;
  color: var(--c-text-muted);
}

.skills-selection-panel-teleported .check {
  color: var(--c-primary);
}

.skills-selection-panel-teleported .divider {
  height: 1px;
  margin: 2px 10px;
  background: var(--c-border);
}

.skills-selection-panel-teleported .empty-state {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 8px;
  padding: 20px;
  color: var(--c-text-muted);
  font-size: 12px;
  text-align: center;
}

.skills-selection-panel-teleported .empty-state .material-symbols-outlined {
  font-size: 28px;
  opacity: 0.5;
}

.skills-selection-panel-teleported .skill-list {
  flex: 1;
  min-height: 0;
  max-height: 210px;
  overflow-y: auto;
  padding: 6px;
}

.skills-selection-panel-teleported .skill-item {
  display: flex;
  align-items: flex-start;
  gap: 10px;
  padding: 8px 10px;
  border-radius: 6px;
  cursor: pointer;
  transition: background 0.15s ease;
}

.skills-selection-panel-teleported .skill-item:hover {
  background: var(--bg-panel-hover);
}

.skills-selection-panel-teleported .skill-item.selected {
  background: var(--c-primary-soft, var(--c-primary-dim));
}

.skills-selection-panel-teleported .skill-item input[type='checkbox'] {
  margin-top: 2px;
  width: 16px;
  height: 16px;
  flex-shrink: 0;
  accent-color: var(--c-primary);
}

.skills-selection-panel-teleported .skill-info {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.skills-selection-panel-teleported .skill-name {
  font-size: 13px;
  font-weight: 500;
  color: var(--c-text-main, #fff);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.skills-selection-panel-teleported .skill-desc {
  font-size: 11px;
  line-height: 1.4;
  color: var(--c-text-muted);
}

/* Transitions（面板 Teleport 到 body，过渡类必须是全局的） */
.fade-slide-enter-active,
.fade-slide-leave-active {
  transition: all 0.2s ease;
}

.fade-slide-enter-from,
.fade-slide-leave-to {
  opacity: 0;
  transform: translateY(8px);
}
</style>
