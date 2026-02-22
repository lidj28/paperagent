<script setup lang="ts">
/**
 * Skill List Component
 * Grid view of available skills with filtering and actions
 * 对标 Cherry-Studio 助手列表
 */
import { ref, computed } from 'vue'
import type { SkillCategory, Skill } from '@/types/skill'
import { SKILL_CATEGORIES } from '@/types/skill'

const props = defineProps<{
  skills: Skill[]
  selectedId?: string | null
}>()

const emit = defineEmits<{
  select: [skill: Skill]
  edit: [skill: Skill]
  delete: [skillId: string]
  create: []
  duplicate: [skill: Skill]
  export: [skill: Skill]
  exportAll: []
  import: []
}>()

// State
const searchQuery = ref('')
const selectedCategory = ref<SkillCategory | 'all'>('all')
const viewMode = ref<'grid' | 'list'>('grid')

// Filtered skills
const filteredSkills = computed(() => {
  let result = props.skills

  // Filter by category
  if (selectedCategory.value !== 'all') {
    result = result.filter(s => s.category === selectedCategory.value)
  }

  // Filter by search
  if (searchQuery.value) {
    const query = searchQuery.value.toLowerCase()
    result = result.filter(s =>
      s.name.toLowerCase().includes(query) ||
      s.description?.toLowerCase().includes(query) ||
      s.tags?.some(t => t.toLowerCase().includes(query))
    )
  }

  // Sort: system first, then by usage count
  return result.sort((a, b) => {
    if (a.isSystem !== b.isSystem) return a.isSystem ? -1 : 1
    return (b.usageCount || 0) - (a.usageCount || 0)
  })
})

// Category counts
const categoryCounts = computed(() => {
  const counts: Record<string, number> = { all: props.skills.length }
  for (const cat of SKILL_CATEGORIES) {
    counts[cat.id] = props.skills.filter(s => s.category === cat.id).length
  }
  return counts
})

// Get skill icon
function getSkillIcon(skill: Skill): string {
  if (skill.emoji) return skill.emoji
  if (skill.avatar) return skill.avatar

  // Default icons by category
  const categoryIcons: Record<string, string> = {
    general: 'smart_toy',
    writing: 'edit_note',
    coding: 'code',
    analysis: 'analytics',
    research: 'science',
    translation: 'translate',
    creative: 'palette',
    productivity: 'speed',
    custom: 'tune',
  }
  return categoryIcons[skill.category || 'general'] || 'psychology'
}

// Format date
function formatDate(dateStr?: string): string {
  if (!dateStr) return ''
  const date = new Date(dateStr)
  return date.toLocaleDateString('zh-CN', {
    month: 'short',
    day: 'numeric',
  })
}
</script>

<template>
  <div class="skill-list">
    <!-- Header -->
    <div class="list-header">
      <div class="header-left">
        <h2>技能助手</h2>
        <span class="skill-count">{{ filteredSkills.length }} / {{ skills.length }}</span>
      </div>
      <div class="header-actions">
        <div class="view-toggle">
          <button
            class="toggle-btn"
            :class="{ active: viewMode === 'grid' }"
            @click="viewMode = 'grid'"
          >
            <span class="material-symbols-outlined">grid_view</span>
          </button>
          <button
            class="toggle-btn"
            :class="{ active: viewMode === 'list' }"
            @click="viewMode = 'list'"
          >
            <span class="material-symbols-outlined">view_list</span>
          </button>
        </div>
        <button class="btn-secondary" title="导入技能" @click="emit('import')">
          <span class="material-symbols-outlined">upload</span>
          导入
        </button>
        <button class="btn-secondary" title="导出全部" @click="emit('exportAll')">
          <span class="material-symbols-outlined">download</span>
          导出
        </button>
        <button class="btn-primary" @click="emit('create')">
          <span class="material-symbols-outlined">add</span>
          新建技能
        </button>
      </div>
    </div>

    <!-- Toolbar -->
    <div class="list-toolbar">
      <!-- Search -->
      <div class="search-box">
        <span class="material-symbols-outlined">search</span>
        <input
          v-model="searchQuery"
          type="text"
          placeholder="搜索技能..."
        />
        <button v-if="searchQuery" class="clear-btn" @click="searchQuery = ''">
          <span class="material-symbols-outlined">close</span>
        </button>
      </div>

      <!-- Category Filter -->
      <div class="category-filter">
        <button
          class="category-btn"
          :class="{ active: selectedCategory === 'all' }"
          @click="selectedCategory = 'all'"
        >
          全部
          <span class="count">{{ categoryCounts.all }}</span>
        </button>
        <button
          v-for="cat in SKILL_CATEGORIES"
          :key="cat.id"
          class="category-btn"
          :class="{ active: selectedCategory === cat.id }"
          @click="selectedCategory = cat.id"
        >
          <span class="material-symbols-outlined">{{ cat.icon }}</span>
          {{ cat.name }}
          <span v-if="categoryCounts[cat.id]" class="count">{{ categoryCounts[cat.id] }}</span>
        </button>
      </div>
    </div>

    <!-- Grid View -->
    <div v-if="viewMode === 'grid'" class="skills-grid">
      <div
        v-for="skill in filteredSkills"
        :key="skill.id"
        class="skill-card"
        :class="{ selected: selectedId === (skill.id || skill.name), system: skill.isSystem }"
        @click="emit('select', skill)"
      >
        <div class="card-header">
          <div class="skill-icon" :style="skill.color ? { background: skill.color + '20', color: skill.color } : {}">
            <span class="material-symbols-outlined">{{ getSkillIcon(skill) }}</span>
          </div>
          <div class="skill-info">
            <h3>{{ skill.name }}</h3>
            <span v-if="skill.isSystem" class="system-badge">系统</span>
          </div>
          <div class="card-menu">
            <button class="menu-btn" @click.stop>
              <span class="material-symbols-outlined">more_vert</span>
            </button>
            <div class="menu-dropdown">
              <button @click.stop="emit('edit', skill)">
                <span class="material-symbols-outlined">edit</span>
                编辑
              </button>
              <button @click.stop="emit('duplicate', skill)">
                <span class="material-symbols-outlined">content_copy</span>
                复制
              </button>
              <button @click.stop="emit('export', skill)">
                <span class="material-symbols-outlined">download</span>
                导出
              </button>
              <button v-if="!skill.isSystem" class="danger" @click.stop="emit('delete', skill.id || skill.name)">
                <span class="material-symbols-outlined">delete</span>
                删除
              </button>
            </div>
          </div>
        </div>

        <p class="description">
          {{ skill.description?.slice(0, 100) }}{{ (skill.description?.length || 0) > 100 ? '...' : '' }}
        </p>

        <div class="card-footer">
          <div class="footer-left">
            <span v-if="skill.webSearchEnabled" class="feature-badge" title="网络搜索">
              <span class="material-symbols-outlined">search</span>
            </span>
            <span v-if="skill.knowledgeBaseIds?.length" class="feature-badge" title="知识库">
              <span class="material-symbols-outlined">folder</span>
            </span>
            <span v-if="skill.toolIds?.length" class="feature-badge" title="工具">
              <span class="material-symbols-outlined">build</span>
            </span>
          </div>
          <div class="footer-right">
            <span v-if="skill.usageCount" class="usage">
              {{ skill.usageCount }} 次使用
            </span>
          </div>
        </div>
      </div>

      <!-- Empty State -->
      <div v-if="filteredSkills.length === 0" class="empty-state">
        <span class="material-symbols-outlined">psychology</span>
        <p>没有找到技能</p>
        <button class="btn-ghost" @click="emit('create')">创建新技能</button>
      </div>
    </div>

    <!-- List View -->
    <div v-else class="skills-list">
      <div
        v-for="skill in filteredSkills"
        :key="skill.id"
        class="skill-row"
        :class="{ selected: selectedId === (skill.id || skill.name) }"
        @click="emit('select', skill)"
      >
        <div class="skill-icon" :style="skill.color ? { background: skill.color + '20', color: skill.color } : {}">
          <span class="material-symbols-outlined">{{ getSkillIcon(skill) }}</span>
        </div>
        <div class="skill-info">
          <div class="skill-name">
            {{ skill.name }}
            <span v-if="skill.isSystem" class="system-badge">系统</span>
          </div>
          <div class="skill-desc">{{ skill.description?.slice(0, 80) }}</div>
        </div>
        <div class="skill-meta">
          <span v-if="skill.category" class="category-tag">
            {{ SKILL_CATEGORIES.find(c => c.id === skill.category)?.name }}
          </span>
          <span class="date">{{ formatDate(skill.updatedAt) }}</span>
        </div>
        <div class="skill-actions">
          <button class="icon-btn" title="编辑" @click.stop="emit('edit', skill)">
            <span class="material-symbols-outlined">edit</span>
          </button>
          <button class="icon-btn" title="导出" @click.stop="emit('export', skill)">
            <span class="material-symbols-outlined">download</span>
          </button>
          <button v-if="!skill.isSystem" class="icon-btn danger" title="删除" @click.stop="emit('delete', skill.id || skill.name)">
            <span class="material-symbols-outlined">delete</span>
          </button>
        </div>
      </div>
    </div>
  </div>
</template>

<style scoped>
.skill-list {
  display: flex;
  flex-direction: column;
  height: 100%;
}

/* Header */
.list-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 20px 24px;
  border-bottom: 1px solid var(--c-border);
}

.header-left {
  display: flex;
  align-items: center;
  gap: 12px;
}

.header-left h2 {
  margin: 0;
  font-size: 1.2rem;
  font-weight: 600;
  color: var(--c-text-main);
}

.skill-count {
  font-size: 0.8rem;
  color: var(--c-text-muted);
}

.header-actions {
  display: flex;
  align-items: center;
  gap: 12px;
}

.view-toggle {
  display: flex;
  background: var(--bg-main);
  border: 1px solid var(--c-border);
  border-radius: 6px;
  overflow: hidden;
}

.toggle-btn {
  width: 36px;
  height: 32px;
  display: flex;
  align-items: center;
  justify-content: center;
  background: transparent;
  border: none;
  color: var(--c-text-muted);
  cursor: pointer;
  transition: all 0.2s ease;
}

.toggle-btn:hover {
  color: var(--c-text-main);
}

.toggle-btn.active {
  background: var(--c-primary-dim);
  color: var(--c-primary);
}

.toggle-btn .material-symbols-outlined {
  font-size: 18px;
}

.btn-secondary {
  display: flex;
  align-items: center;
  gap: 5px;
  padding: 7px 12px;
  background: transparent;
  border: 1px solid var(--c-border);
  border-radius: 6px;
  color: var(--c-text-muted);
  font-size: 0.82rem;
  cursor: pointer;
  transition: all 0.2s ease;
}

.btn-secondary:hover {
  border-color: var(--c-primary);
  color: var(--c-primary);
  background: var(--c-primary-dim);
}

.btn-secondary .material-symbols-outlined {
  font-size: 16px;
}

.btn-primary {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 8px 16px;
  background: var(--c-primary);
  border: none;
  border-radius: 6px;
  color: var(--bg-main);
  font-size: 0.85rem;
  font-weight: 500;
  cursor: pointer;
  transition: all 0.2s ease;
}

.btn-primary:hover {
  opacity: 0.9;
}

.btn-primary .material-symbols-outlined {
  font-size: 18px;
}

/* Toolbar */
.list-toolbar {
  padding: 16px 24px;
  border-bottom: 1px solid var(--c-border);
}

.search-box {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 10px 14px;
  background: var(--bg-main);
  border: 1px solid var(--c-border);
  border-radius: 8px;
  margin-bottom: 12px;
}

.search-box .material-symbols-outlined {
  font-size: 20px;
  color: var(--c-text-muted);
}

.search-box input {
  flex: 1;
  background: transparent;
  border: none;
  outline: none;
  color: var(--c-text-main);
  font-size: 0.9rem;
}

.search-box input::placeholder {
  color: var(--c-text-muted);
}

.clear-btn {
  width: 24px;
  height: 24px;
  display: flex;
  align-items: center;
  justify-content: center;
  background: transparent;
  border: none;
  color: var(--c-text-muted);
  cursor: pointer;
  border-radius: 4px;
}

.clear-btn:hover {
  background: var(--c-primary-dim);
  color: var(--c-primary);
}

.clear-btn .material-symbols-outlined {
  font-size: 16px;
}

.category-filter {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

.category-btn {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 6px 12px;
  background: transparent;
  border: 1px solid var(--c-border);
  border-radius: 16px;
  color: var(--c-text-muted);
  font-size: 0.8rem;
  cursor: pointer;
  transition: all 0.2s ease;
}

.category-btn:hover {
  border-color: var(--c-primary-dim);
  color: var(--c-text-main);
}

.category-btn.active {
  background: var(--c-primary-dim);
  border-color: var(--c-primary);
  color: var(--c-primary);
}

.category-btn .material-symbols-outlined {
  font-size: 16px;
}

.category-btn .count {
  padding: 2px 6px;
  background: rgba(0, 0, 0, 0.2);
  border-radius: 8px;
  font-size: 0.7rem;
}

/* Grid View */
.skills-grid {
  flex: 1;
  overflow-y: auto;
  padding: 20px 24px;
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(280px, 1fr));
  gap: 16px;
  align-content: start;
}

.skill-card {
  background: var(--bg-panel);
  border: 1px solid var(--c-border);
  border-radius: 12px;
  padding: 16px;
  cursor: pointer;
  transition: all 0.2s ease;
  position: relative;
}

.skill-card:hover {
  border-color: var(--c-primary-dim);
  box-shadow: 0 4px 12px rgba(0, 0, 0, 0.1);
}

.skill-card.selected {
  border-color: var(--c-primary);
  background: var(--c-primary-dim);
}

.skill-card.system {
  border-left: 3px solid var(--c-secondary);
}

.card-header {
  display: flex;
  align-items: flex-start;
  gap: 12px;
  margin-bottom: 12px;
}

.skill-icon {
  width: 44px;
  height: 44px;
  display: flex;
  align-items: center;
  justify-content: center;
  background: var(--c-primary-dim);
  border-radius: 10px;
  flex-shrink: 0;
}

.skill-icon .material-symbols-outlined {
  font-size: 24px;
  color: var(--c-primary);
}

.skill-info {
  flex: 1;
  min-width: 0;
}

.skill-info h3 {
  margin: 0 0 4px 0;
  font-size: 1rem;
  font-weight: 600;
  color: var(--c-text-main);
}

.system-badge {
  display: inline-block;
  padding: 2px 6px;
  background: rgba(0, 255, 150, 0.15);
  border-radius: 4px;
  font-size: 0.65rem;
  font-weight: 600;
  color: var(--c-secondary);
  margin-left: 6px;
}

.card-menu {
  position: relative;
}

.menu-btn {
  width: 28px;
  height: 28px;
  display: flex;
  align-items: center;
  justify-content: center;
  background: transparent;
  border: none;
  color: var(--c-text-muted);
  cursor: pointer;
  border-radius: 4px;
  opacity: 0;
  transition: all 0.2s ease;
}

.skill-card:hover .menu-btn {
  opacity: 1;
}

.menu-btn:hover {
  background: var(--bg-main);
}

.menu-btn .material-symbols-outlined {
  font-size: 18px;
}

.menu-dropdown {
  position: absolute;
  top: 100%;
  right: 0;
  background: var(--bg-card);
  border: 1px solid var(--c-border);
  border-radius: 8px;
  padding: 4px;
  min-width: 120px;
  display: none;
  z-index: 10;
  box-shadow: 0 4px 12px rgba(0, 0, 0, 0.2);
}

.card-menu:hover .menu-dropdown {
  display: block;
}

.menu-dropdown button {
  display: flex;
  align-items: center;
  gap: 8px;
  width: 100%;
  padding: 8px 12px;
  background: transparent;
  border: none;
  color: var(--c-text-main);
  font-size: 0.85rem;
  cursor: pointer;
  border-radius: 4px;
  text-align: left;
}

.menu-dropdown button:hover {
  background: var(--c-primary-dim);
}

.menu-dropdown button.danger:hover {
  background: rgba(255, 62, 62, 0.1);
  color: var(--c-alert);
}

.menu-dropdown button .material-symbols-outlined {
  font-size: 16px;
}

.description {
  font-size: 0.85rem;
  color: var(--c-text-muted);
  line-height: 1.5;
  margin: 0 0 12px 0;
  min-height: 40px;
}

.card-footer {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding-top: 12px;
  border-top: 1px solid rgba(255, 255, 255, 0.05);
}

.footer-left {
  display: flex;
  gap: 6px;
}

.feature-badge {
  width: 24px;
  height: 24px;
  display: flex;
  align-items: center;
  justify-content: center;
  background: var(--bg-main);
  border-radius: 4px;
}

.feature-badge .material-symbols-outlined {
  font-size: 14px;
  color: var(--c-text-muted);
}

.usage {
  font-size: 0.75rem;
  color: var(--c-text-muted);
}

/* List View */
.skills-list {
  flex: 1;
  overflow-y: auto;
  padding: 16px 24px;
}

.skill-row {
  display: flex;
  align-items: center;
  gap: 16px;
  padding: 14px 16px;
  background: var(--bg-panel);
  border: 1px solid var(--c-border);
  border-radius: 8px;
  margin-bottom: 8px;
  cursor: pointer;
  transition: all 0.2s ease;
}

.skill-row:hover {
  border-color: var(--c-primary-dim);
}

.skill-row.selected {
  border-color: var(--c-primary);
  background: var(--c-primary-dim);
}

.skill-row .skill-icon {
  width: 40px;
  height: 40px;
}

.skill-row .skill-icon .material-symbols-outlined {
  font-size: 22px;
}

.skill-row .skill-info {
  flex: 1;
  min-width: 0;
}

.skill-name {
  font-size: 0.95rem;
  font-weight: 500;
  color: var(--c-text-main);
  margin-bottom: 4px;
}

.skill-desc {
  font-size: 0.8rem;
  color: var(--c-text-muted);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.skill-meta {
  display: flex;
  align-items: center;
  gap: 12px;
}

.category-tag {
  padding: 4px 10px;
  background: var(--c-primary-dim);
  border-radius: 12px;
  font-size: 0.75rem;
  color: var(--c-primary);
}

.date {
  font-size: 0.75rem;
  color: var(--c-text-muted);
}

.skill-actions {
  display: flex;
  gap: 4px;
  opacity: 0;
  transition: opacity 0.2s ease;
}

.skill-row:hover .skill-actions {
  opacity: 1;
}

.icon-btn {
  width: 32px;
  height: 32px;
  display: flex;
  align-items: center;
  justify-content: center;
  background: transparent;
  border: 1px solid var(--c-border);
  border-radius: 6px;
  color: var(--c-text-muted);
  cursor: pointer;
  transition: all 0.2s ease;
}

.icon-btn:hover {
  background: var(--c-primary-dim);
  color: var(--c-primary);
  border-color: var(--c-primary);
}

.icon-btn.danger:hover {
  background: rgba(255, 62, 62, 0.1);
  color: var(--c-alert);
  border-color: var(--c-alert);
}

.icon-btn .material-symbols-outlined {
  font-size: 16px;
}

/* Empty State */
.empty-state {
  grid-column: 1 / -1;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  padding: 60px 24px;
  text-align: center;
  color: var(--c-text-muted);
}

.empty-state .material-symbols-outlined {
  font-size: 64px;
  opacity: 0.3;
  margin-bottom: 16px;
}

.empty-state p {
  font-size: 1rem;
  margin: 0 0 20px 0;
}

.btn-ghost {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 10px 20px;
  background: transparent;
  border: 1px solid var(--c-primary);
  border-radius: 6px;
  color: var(--c-primary);
  font-size: 0.9rem;
  cursor: pointer;
  transition: all 0.2s ease;
}

.btn-ghost:hover {
  background: var(--c-primary-dim);
}
</style>
