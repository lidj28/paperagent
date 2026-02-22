<script setup lang="ts">
/**
 * Skills View — Full CRUD Management
 *
 * Uses SkillList (grid/list with search + category filter)
 * and SkillEditor modal for create/edit.
 * Second tab: Agent Mappings (read-only).
 */
import { ref, computed, onMounted } from 'vue'
import SkillList from '@/components/skills/SkillList.vue'
import SkillEditor from '@/components/skills/SkillEditor.vue'
import AgentMappingTable from '@/components/skills/AgentMappingTable.vue'
import { useSkillsStore } from '@/stores/skills'
import type { Skill } from '@/types/skill'

const skillsStore = useSkillsStore()

const loading = computed(() => skillsStore.isLoading)
const skills = computed(() => skillsStore.allSkills)

const activeTab = ref<'skills' | 'mappings'>('skills')

// Editor state
const showEditor = ref(false)
const editingSkill = ref<Skill | null>(null)

// Delete confirmation
const deletingSkillId = ref<string | null>(null)
const deletingSkillName = ref('')

// CRUD handlers
function handleCreate() {
  editingSkill.value = null
  showEditor.value = true
}

function handleEdit(skill: Skill) {
  editingSkill.value = skill
  showEditor.value = true
}

async function handleSave(skill: Skill) {
  if (editingSkill.value) {
    await skillsStore.updateSkill(editingSkill.value.id, skill)
  } else {
    await skillsStore.addSkill(skill)
  }
  showEditor.value = false
  editingSkill.value = null
}

function handleDeleteRequest(skillId: string) {
  const skill = skillsStore.getSkill(skillId)
  if (skill?.isSystem) return
  deletingSkillId.value = skillId
  deletingSkillName.value = skill?.name ?? skillId
}

async function confirmDelete() {
  if (deletingSkillId.value) {
    await skillsStore.deleteSkill(deletingSkillId.value)
  }
  deletingSkillId.value = null
  deletingSkillName.value = ''
}

function cancelDelete() {
  deletingSkillId.value = null
  deletingSkillName.value = ''
}

async function handleDuplicate(skill: Skill) {
  await skillsStore.duplicateSkill(skill.id)
}

// ==================== Import / Export ====================

const fileInputRef = ref<HTMLInputElement | null>(null)
const importStatus = ref<string | null>(null)

function downloadJson(data: string, filename: string) {
  const blob = new Blob([data], { type: 'application/json' })
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = filename
  a.click()
  URL.revokeObjectURL(url)
}

async function handleExportSingle(skill: Skill) {
  const json = await skillsStore.exportSkill(skill.id)
  if (json) {
    downloadJson(json, `skill-${skill.name}.json`)
  }
}

async function handleExportAll() {
  const json = await skillsStore.exportAllSkills()
  downloadJson(json, `skills-export-${new Date().toISOString().split('T')[0]}.json`)
}

function handleImportClick() {
  fileInputRef.value?.click()
}

async function handleFileImport(event: Event) {
  const input = event.target as HTMLInputElement
  const file = input.files?.[0]
  if (!file) return

  try {
    const text = await file.text()
    // Try to detect if it's an array (batch) or single object
    const parsed = JSON.parse(text)
    let count = 0
    if (Array.isArray(parsed)) {
      count = await skillsStore.importSkills(text)
    } else {
      const result = await skillsStore.importSkill(text)
      count = result ? 1 : 0
    }
    importStatus.value = count > 0 ? `成功导入 ${count} 个技能` : '导入失败，请检查文件格式'
    setTimeout(() => { importStatus.value = null }, 3000)
  } catch {
    importStatus.value = '文件解析失败，请确认是 JSON 格式'
    setTimeout(() => { importStatus.value = null }, 3000)
  }

  // Reset file input
  input.value = ''
}

onMounted(() => {
  if (!skillsStore.isInitialized) {
    skillsStore.initialize()
  }
})
</script>

<template>
  <div class="skills-view">
    <!-- Header -->
    <header class="view-header">
      <div class="header-left">
        <div class="header-title">
          <h1>
            <span class="material-symbols-outlined title-icon">psychology</span>
            技能管理
          </h1>
          <div class="header-badges">
            <span class="badge">
              <span class="material-symbols-outlined">psychology</span>
              {{ skills.length }}
            </span>
            <span class="badge">
              <span class="material-symbols-outlined">check_circle</span>
              {{ skills.filter(s => s.enabled).length }} 启用
            </span>
          </div>
        </div>
      </div>
      <div class="header-actions">
        <div class="tab-switch">
          <button
            class="tab-btn"
            :class="{ active: activeTab === 'skills' }"
            @click="activeTab = 'skills'"
          >
            <span class="material-symbols-outlined">psychology</span>
            技能
          </button>
          <button
            class="tab-btn"
            :class="{ active: activeTab === 'mappings' }"
            @click="activeTab = 'mappings'"
          >
            <span class="material-symbols-outlined">account_tree</span>
            Agent 映射
          </button>
        </div>
      </div>
    </header>

    <!-- Main Content -->
    <div class="view-content">
      <!-- Loading -->
      <div v-if="loading && skills.length === 0" class="loading-state">
        <span class="material-symbols-outlined spinning">progress_activity</span>
        <p>加载技能...</p>
      </div>

      <!-- Skills Tab -->
      <template v-else-if="activeTab === 'skills'">
        <SkillList
          :skills="skills"
          @create="handleCreate"
          @edit="handleEdit"
          @delete="handleDeleteRequest"
          @duplicate="handleDuplicate"
          @select="handleEdit"
          @export="handleExportSingle"
          @export-all="handleExportAll"
          @import="handleImportClick"
        />
      </template>

      <!-- Mappings Tab -->
      <template v-else-if="activeTab === 'mappings'">
        <div class="mappings-wrapper">
          <AgentMappingTable :skills="skills" />
        </div>
      </template>
    </div>

    <!-- Skill Editor Modal -->
    <SkillEditor
      :skill="editingSkill"
      :is-open="showEditor"
      @close="showEditor = false; editingSkill = null"
      @save="handleSave"
    />

    <!-- Delete Confirmation Dialog -->
    <Teleport to="body">
      <Transition name="modal">
        <div v-if="deletingSkillId" class="modal-overlay" @click.self="cancelDelete">
          <div class="confirm-dialog">
            <div class="confirm-icon">
              <span class="material-symbols-outlined">warning</span>
            </div>
            <h3>确认删除</h3>
            <p>确定要删除技能 <strong>{{ deletingSkillName }}</strong> 吗？此操作不可撤销。</p>
            <div class="confirm-actions">
              <button class="cancel-btn" @click="cancelDelete">取消</button>
              <button class="delete-btn" @click="confirmDelete">
                <span class="material-symbols-outlined">delete</span>
                删除
              </button>
            </div>
          </div>
        </div>
      </Transition>
    </Teleport>

    <!-- Hidden file input for import -->
    <input
      ref="fileInputRef"
      type="file"
      accept=".json"
      style="display: none;"
      @change="handleFileImport"
    />

    <!-- Import status toast -->
    <Transition name="toast">
      <div v-if="importStatus" class="import-toast" :class="{ success: importStatus.startsWith('成功') }">
        <span class="material-symbols-outlined">{{ importStatus.startsWith('成功') ? 'check_circle' : 'error' }}</span>
        {{ importStatus }}
      </div>
    </Transition>
  </div>
</template>

<style scoped>
.skills-view {
  display: flex;
  flex-direction: column;
  height: 100%;
  background: var(--bg-main);
}

/* Header */
.view-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 0 20px;
  height: 52px;
  min-height: 52px;
  border-bottom: 1px solid var(--c-border);
  background: var(--bg-panel);
  gap: 16px;
}

.header-left {
  display: flex;
  align-items: center;
  gap: 12px;
  min-width: 0;
}

.header-title {
  display: flex;
  align-items: center;
  gap: 16px;
  min-width: 0;
}

.header-title h1 {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 1.05rem;
  font-weight: 600;
  margin: 0;
  color: var(--c-text-main);
  white-space: nowrap;
}

.title-icon {
  font-size: 22px;
  color: var(--c-primary);
}

.header-badges {
  display: flex;
  gap: 8px;
}

.badge {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 3px 10px;
  background: var(--bg-main);
  border: 1px solid var(--c-border);
  border-radius: 12px;
  font-size: 0.75rem;
  color: var(--c-text-muted);
  font-variant-numeric: tabular-nums;
}

.badge .material-symbols-outlined {
  font-size: 14px;
}

.header-actions {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-shrink: 0;
}

/* Tab Switch */
.tab-switch {
  display: flex;
  background: var(--bg-main);
  border: 1px solid var(--c-border);
  border-radius: 8px;
  overflow: hidden;
}

.tab-btn {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 6px 14px;
  background: transparent;
  border: none;
  color: var(--c-text-muted);
  font-size: 0.8rem;
  cursor: pointer;
  transition: all 0.2s ease;
  white-space: nowrap;
}

.tab-btn:hover {
  color: var(--c-text-main);
}

.tab-btn.active {
  background: var(--c-primary-dim);
  color: var(--c-primary);
}

.tab-btn .material-symbols-outlined {
  font-size: 16px;
}

/* Content */
.view-content {
  flex: 1;
  overflow: hidden;
  display: flex;
  flex-direction: column;
}

.mappings-wrapper {
  flex: 1;
  overflow-y: auto;
  padding: 20px;
}

/* Loading */
.loading-state {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  flex: 1;
  color: var(--c-text-muted);
}

.loading-state .material-symbols-outlined {
  font-size: 48px;
  margin-bottom: 12px;
  color: var(--c-primary);
}

.loading-state p {
  font-size: 0.9rem;
  margin: 0;
}

/* Delete Confirmation */
.modal-overlay {
  position: fixed;
  top: 0;
  left: 0;
  right: 0;
  bottom: 0;
  background: rgba(0, 0, 0, 0.6);
  display: flex;
  align-items: center;
  justify-content: center;
  z-index: 9999;
  backdrop-filter: blur(4px);
}

:global([data-theme="light"]) .modal-overlay {
  background: rgba(0, 0, 0, 0.3);
}

.confirm-dialog {
  background: var(--bg-panel);
  border: 1px solid var(--c-border);
  border-radius: 16px;
  padding: 28px 32px;
  text-align: center;
  max-width: 400px;
  box-shadow: 0 24px 48px rgba(0, 0, 0, 0.3);
}

:global([data-theme="light"]) .confirm-dialog {
  background: #ffffff;
  border: 1px solid #e5e7eb;
  box-shadow: 0 16px 48px rgba(0, 0, 0, 0.12);
}

.confirm-icon {
  width: 56px;
  height: 56px;
  margin: 0 auto 16px;
  display: flex;
  align-items: center;
  justify-content: center;
  background: rgba(255, 62, 62, 0.1);
  border-radius: 14px;
}

.confirm-icon .material-symbols-outlined {
  font-size: 28px;
  color: var(--c-alert);
}

.confirm-dialog h3 {
  font-size: 1.1rem;
  font-weight: 600;
  margin: 0 0 8px 0;
  color: var(--c-text-main);
}

.confirm-dialog p {
  font-size: 0.9rem;
  color: var(--c-text-muted);
  margin: 0 0 24px 0;
  line-height: 1.5;
}

.confirm-dialog strong {
  color: var(--c-text-main);
}

.confirm-actions {
  display: flex;
  gap: 10px;
  justify-content: center;
}

.cancel-btn,
.delete-btn {
  padding: 9px 20px;
  border-radius: 8px;
  font-size: 0.88rem;
  font-weight: 500;
  cursor: pointer;
  transition: all 0.15s;
}

.cancel-btn {
  background: transparent;
  border: 1px solid var(--c-border);
  color: var(--c-text-muted);
}

.cancel-btn:hover {
  border-color: var(--c-text-muted);
  color: var(--c-text-main);
}

.delete-btn {
  display: flex;
  align-items: center;
  gap: 6px;
  background: var(--c-alert);
  border: none;
  color: #fff;
}

.delete-btn:hover {
  opacity: 0.9;
}

.delete-btn .material-symbols-outlined {
  font-size: 18px;
}

/* Transitions */
.modal-enter-active,
.modal-leave-active {
  transition: opacity 0.2s ease;
}

.modal-enter-active .confirm-dialog,
.modal-leave-active .confirm-dialog {
  transition: transform 0.2s ease, opacity 0.2s ease;
}

.modal-enter-from,
.modal-leave-to {
  opacity: 0;
}

.modal-enter-from .confirm-dialog {
  transform: scale(0.95) translateY(10px);
  opacity: 0;
}

.modal-leave-to .confirm-dialog {
  transform: scale(0.95);
  opacity: 0;
}

.spinning {
  animation: spin 1s linear infinite;
}

@keyframes spin {
  from { transform: rotate(0deg); }
  to { transform: rotate(360deg); }
}

@media (max-width: 768px) {
  .header-badges {
    display: none;
  }
}

/* Import Toast */
.import-toast {
  position: fixed;
  bottom: 24px;
  left: 50%;
  transform: translateX(-50%);
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 12px 24px;
  background: var(--bg-panel);
  border: 1px solid var(--c-border);
  border-radius: 10px;
  color: var(--c-text-main);
  font-size: 0.9rem;
  box-shadow: 0 8px 32px rgba(0, 0, 0, 0.3);
  z-index: 9999;
}

.import-toast .material-symbols-outlined {
  font-size: 20px;
  color: var(--c-alert);
}

.import-toast.success .material-symbols-outlined {
  color: var(--c-secondary, #00ff96);
}

.toast-enter-active,
.toast-leave-active {
  transition: all 0.3s ease;
}

.toast-enter-from,
.toast-leave-to {
  opacity: 0;
  transform: translateX(-50%) translateY(20px);
}
</style>
