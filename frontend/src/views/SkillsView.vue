<script setup lang="ts">
/**
 * Skills View
 * 展示从 .claude/skills/ 目录加载的技能列表
 * 当前为只读展示，后端仅支持 GET 操作
 */
import { ref, onMounted, computed } from 'vue'
import HudCard from '@/components/common/HudCard.vue'
import SkillCard from '@/components/skills/SkillCard.vue'
import AgentMappingTable from '@/components/skills/AgentMappingTable.vue'
import { listSkills, AGENT_SKILL_MAPPINGS, type Skill } from '@/api/skills'

const loading = ref(true)
const error = ref<string | null>(null)
const skills = ref<Skill[]>([])
const selectedSkill = ref<Skill | null>(null)

const activeTab = ref<'skills' | 'mappings'>('skills')

// Stats
const totalSkills = computed(() => skills.value.length)
const totalAgents = computed(() => AGENT_SKILL_MAPPINGS.length)
const uniqueAllowedTools = computed(() => {
  const tools = new Set<string>()
  skills.value.forEach(s => s.allowedTools?.forEach(t => tools.add(t)))
  return tools.size
})

async function loadSkills() {
  try {
    loading.value = true
    error.value = null
    const result = await listSkills()
    skills.value = result.skills
  } catch (err) {
    error.value = err instanceof Error ? err.message : 'Failed to load skills'
  } finally {
    loading.value = false
  }
}

function selectSkill(skill: Skill) {
  const skillId = skill.id || skill.name
  const selectedId = selectedSkill.value?.id || selectedSkill.value?.name
  selectedSkill.value = selectedId === skillId ? null : skill
}

onMounted(loadSkills)
</script>

<template>
  <div class="skills-view">
    <!-- Header -->
    <div class="view-header">
      <div>
        <h1>SKILLS & AGENTS</h1>
        <p class="text-muted">View agent skills and capability mappings</p>
      </div>
      <button class="btn-ghost" @click="loadSkills">
        <span class="material-symbols-outlined">refresh</span>
        REFRESH
      </button>
    </div>

    <!-- Stats -->
    <div class="stats-bar">
      <div class="stat">
        <span class="stat-value text-cyan">{{ totalSkills }}</span>
        <span class="stat-label">SKILLS</span>
      </div>
      <div class="stat">
        <span class="stat-value text-green">{{ totalAgents }}</span>
        <span class="stat-label">AGENTS</span>
      </div>
      <div class="stat">
        <span class="stat-value">{{ uniqueAllowedTools }}</span>
        <span class="stat-label">ALLOWED TOOLS</span>
      </div>
    </div>

    <!-- Tabs -->
    <div class="tabs">
      <button
        class="tab"
        :class="{ active: activeTab === 'skills' }"
        @click="activeTab = 'skills'"
      >
        <span class="material-symbols-outlined">psychology</span>
        SKILLS
      </button>
      <button
        class="tab"
        :class="{ active: activeTab === 'mappings' }"
        @click="activeTab = 'mappings'"
      >
        <span class="material-symbols-outlined">account_tree</span>
        AGENT MAPPINGS
      </button>
    </div>

    <!-- Loading -->
    <div v-if="loading" class="loading-state">
      <span class="material-symbols-outlined spinning text-cyan">sync</span>
      <p class="text-muted">Loading skills...</p>
    </div>

    <!-- Error -->
    <HudCard v-else-if="error" class="error-state">
      <span class="material-symbols-outlined text-red">error</span>
      <p>{{ error }}</p>
      <button class="btn-cyber" @click="loadSkills">Retry</button>
    </HudCard>

    <!-- Skills Tab -->
    <template v-else-if="activeTab === 'skills'">
      <div v-if="skills.length === 0" class="empty-state">
        <span class="material-symbols-outlined">psychology_alt</span>
        <p>No skills found</p>
        <p class="text-muted">Skills are loaded from .claude/skills/ directory</p>
      </div>

      <div v-else class="skills-layout">
        <div class="skills-grid">
          <SkillCard
            v-for="skill in skills"
            :key="skill.id || skill.name"
            :skill="skill"
            :selected="(selectedSkill?.id || selectedSkill?.name) === (skill.id || skill.name)"
            @select="selectSkill"
          />
        </div>

        <!-- Skill Detail Panel -->
        <div v-if="selectedSkill" class="skill-detail">
          <div class="detail-header">
            <h3>{{ selectedSkill.name }}</h3>
            <button class="close-btn" @click="selectedSkill = null">
              <span class="material-symbols-outlined">close</span>
            </button>
          </div>

          <div class="detail-content">
            <div v-if="selectedSkill.description" class="detail-section">
              <h4>DESCRIPTION</h4>
              <p>{{ selectedSkill.description }}</p>
            </div>

            <div class="detail-row">
              <div v-if="selectedSkill.author" class="detail-section">
                <h4>AUTHOR</h4>
                <p>{{ selectedSkill.author }}</p>
              </div>
              <div v-if="selectedSkill.version" class="detail-section">
                <h4>VERSION</h4>
                <p>{{ selectedSkill.version }}</p>
              </div>
              <div v-if="selectedSkill.license" class="detail-section">
                <h4>LICENSE</h4>
                <p>{{ selectedSkill.license }}</p>
              </div>
            </div>

            <div v-if="selectedSkill.allowedTools?.length" class="detail-section">
              <h4>ALLOWED TOOLS</h4>
              <div class="tool-chips">
                <span v-for="tool in selectedSkill.allowedTools" :key="tool" class="tool-chip">
                  {{ tool }}
                </span>
              </div>
            </div>

            <div v-if="selectedSkill.references?.length" class="detail-section">
              <h4>REFERENCES</h4>
              <div class="ref-list">
                <span v-for="ref in selectedSkill.references" :key="ref" class="ref-item">
                  {{ ref }}
                </span>
              </div>
            </div>

            <div v-if="selectedSkill.category" class="detail-section">
              <h4>CATEGORY</h4>
              <span class="category-badge">{{ selectedSkill.category }}</span>
            </div>
          </div>
        </div>
      </div>
    </template>

    <!-- Mappings Tab -->
    <template v-else-if="activeTab === 'mappings'">
      <AgentMappingTable :skills="skills" />
    </template>
  </div>
</template>

<style scoped>
.skills-view {
  padding: 0;
}

.view-header {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  margin-bottom: 24px;
}

.view-header h1 {
  font-size: 1.8rem;
  margin-bottom: 4px;
}

.btn-ghost {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 8px 12px;
  background: transparent;
  border: var(--border-base);
  color: var(--c-text-muted);
  font-size: 0.75rem;
  cursor: pointer;
  transition: all 0.2s ease;
}

.btn-ghost:hover {
  background: var(--c-primary-dim);
  color: var(--c-primary);
  border-color: var(--c-primary);
}

.stats-bar {
  display: flex;
  gap: 32px;
  padding: 16px 24px;
  background: var(--bg-panel);
  border: var(--border-base);
  margin-bottom: 24px;
}

.stat {
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.stat-value {
  font-size: 1.5rem;
  font-weight: 700;
}

.stat-label {
  font-size: 0.7rem;
  color: var(--c-text-muted);
  letter-spacing: 0.05em;
}

.tabs {
  display: flex;
  gap: 4px;
  margin-bottom: 24px;
}

.tab {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 10px 20px;
  background: transparent;
  border: var(--border-base);
  color: var(--c-text-muted);
  font-size: 0.8rem;
  cursor: pointer;
  transition: all 0.2s ease;
}

.tab:hover {
  background: var(--c-primary-dim);
}

.tab.active {
  background: var(--c-primary-dim);
  color: var(--c-primary);
  border-color: var(--c-primary);
}

.tab .material-symbols-outlined {
  font-size: 18px;
}

.loading-state,
.error-state,
.empty-state {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  padding: 60px 20px;
  text-align: center;
}

.loading-state .material-symbols-outlined,
.error-state .material-symbols-outlined,
.empty-state .material-symbols-outlined {
  font-size: 48px;
  margin-bottom: 16px;
}

.empty-state .material-symbols-outlined {
  color: var(--c-text-muted);
}

.skills-layout {
  display: grid;
  grid-template-columns: 1fr 380px;
  gap: 20px;
}

.skills-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(280px, 1fr));
  gap: 16px;
}

.skill-detail {
  background: var(--bg-panel);
  border: var(--border-base);
  position: sticky;
  top: 20px;
  max-height: calc(100vh - 200px);
  overflow-y: auto;
}

.detail-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 16px;
  border-bottom: var(--border-base);
}

.detail-header h3 {
  font-size: 1.1rem;
  margin: 0;
}

.close-btn {
  background: transparent;
  border: none;
  color: var(--c-text-muted);
  cursor: pointer;
  padding: 4px;
}

.close-btn:hover {
  color: var(--c-primary);
}

.detail-content {
  padding: 16px;
}

.detail-section {
  margin-bottom: 20px;
}

.detail-section h4 {
  font-size: 0.7rem;
  color: var(--c-text-muted);
  margin: 0 0 8px 0;
  letter-spacing: 0.05em;
}

.detail-section p {
  font-size: 0.9rem;
  line-height: 1.5;
  margin: 0;
}

.detail-row {
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: 16px;
}

.tool-chips {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.tool-chip {
  font-size: 0.75rem;
  padding: 4px 8px;
  background: var(--c-primary-dim);
  color: var(--c-primary);
  font-family: monospace;
}

.ref-list {
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.ref-item {
  font-size: 0.8rem;
  color: var(--c-text-muted);
  font-family: monospace;
}

.category-badge {
  display: inline-block;
  padding: 4px 10px;
  background: var(--c-secondary-dim, rgba(0, 255, 150, 0.1));
  color: var(--c-secondary);
  font-size: 0.8rem;
  border-radius: 4px;
}

.spinning {
  animation: spin 1s linear infinite;
}

@keyframes spin {
  from { transform: rotate(0deg); }
  to { transform: rotate(360deg); }
}
</style>
