<script setup lang="ts">
import { computed } from 'vue'
import { AGENT_SKILL_MAPPINGS } from '@/api/skills'
import type { Skill } from '@/types/skill'

const props = defineProps<{
  skills: Skill[]
}>()

const mappingsWithSkillInfo = computed(() => {
  return AGENT_SKILL_MAPPINGS.map(mapping => ({
    ...mapping,
    skillDetails: mapping.skills.map(skillName => {
      const skill = props.skills.find(s => s.name === skillName)
      return {
        name: skillName,
        found: !!skill,
        description: skill?.description,
      }
    }),
  }))
})

function getAgentIcon(agentName: string): string {
  const name = agentName.toLowerCase()
  if (name.includes('reader')) return 'menu_book'
  if (name.includes('analyst')) return 'analytics'
  if (name.includes('critic')) return 'rate_review'
  if (name.includes('evaluator')) return 'grade'
  if (name.includes('reporter')) return 'edit_document'
  if (name.includes('pdf')) return 'picture_as_pdf'
  return 'smart_toy'
}
</script>

<template>
  <div class="mapping-table">
    <div class="table-header">
      <h3>
        <span class="material-symbols-outlined">account_tree</span>
        AGENT → SKILL MAPPINGS
      </h3>
      <p class="text-muted">How agents utilize skills in the analysis pipeline</p>
    </div>

    <div class="table-content">
      <div class="table-row header-row">
        <div class="col-agent">AGENT</div>
        <div class="col-role">ROLE</div>
        <div class="col-skills">ASSIGNED SKILLS</div>
        <div class="col-status">STATUS</div>
      </div>

      <div
        v-for="mapping in mappingsWithSkillInfo"
        :key="mapping.agentId"
        class="table-row"
      >
        <div class="col-agent">
          <span class="agent-icon material-symbols-outlined">
            {{ getAgentIcon(mapping.agentName) }}
          </span>
          <span class="agent-name">{{ mapping.agentName }}</span>
        </div>

        <div class="col-role">
          <span class="role-badge">{{ mapping.role }}</span>
        </div>

        <div class="col-skills">
          <div class="skills-list">
            <div
              v-for="skill in mapping.skillDetails"
              :key="skill.name"
              class="skill-item"
              :class="{ missing: !skill.found }"
              :title="skill.description"
            >
              <span class="material-symbols-outlined">
                {{ skill.found ? 'check_circle' : 'cancel' }}
              </span>
              {{ skill.name }}
            </div>
          </div>
        </div>

        <div class="col-status">
          <span
            class="status-badge"
            :class="{
              active: mapping.skillDetails.every(s => s.found),
              partial: mapping.skillDetails.some(s => s.found) && !mapping.skillDetails.every(s => s.found),
              missing: mapping.skillDetails.every(s => !s.found),
            }"
          >
            {{
              mapping.skillDetails.every(s => s.found)
                ? 'READY'
                : mapping.skillDetails.some(s => s.found)
                  ? 'PARTIAL'
                  : 'MISSING'
            }}
          </span>
        </div>
      </div>
    </div>

    <!-- Legend -->
    <div class="table-footer">
      <div class="legend">
        <div class="legend-item">
          <span class="status-badge active">READY</span>
          <span>All skills available</span>
        </div>
        <div class="legend-item">
          <span class="status-badge partial">PARTIAL</span>
          <span>Some skills missing</span>
        </div>
        <div class="legend-item">
          <span class="status-badge missing">MISSING</span>
          <span>No skills available</span>
        </div>
      </div>
    </div>
  </div>
</template>

<style scoped>
.mapping-table {
  background: var(--bg-panel);
  border: var(--border-base);
}

.table-header {
  padding: 20px;
  border-bottom: var(--border-base);
}

.table-header h3 {
  display: flex;
  align-items: center;
  gap: 10px;
  font-size: 1rem;
  margin: 0 0 8px 0;
}

.table-header .material-symbols-outlined {
  font-size: 20px;
  color: var(--c-primary);
}

.table-header p {
  margin: 0;
  font-size: 0.85rem;
}

.table-content {
  overflow-x: auto;
}

.table-row {
  display: grid;
  grid-template-columns: 180px 160px 1fr 100px;
  gap: 16px;
  padding: 16px 20px;
  border-bottom: 1px solid rgba(255, 255, 255, 0.05);
  align-items: center;
}

.table-row:last-child {
  border-bottom: none;
}

.header-row {
  background: rgba(0, 0, 0, 0.3);
  font-size: 0.7rem;
  color: var(--c-text-muted);
  letter-spacing: 0.05em;
  padding: 12px 20px;
}

.col-agent {
  display: flex;
  align-items: center;
  gap: 10px;
}

.agent-icon {
  font-size: 20px;
  color: var(--c-primary);
  padding: 6px;
  background: var(--c-primary-dim);
  border-radius: 6px;
}

.agent-name {
  font-weight: 600;
  font-size: 0.9rem;
}

.role-badge {
  font-size: 0.75rem;
  padding: 4px 10px;
  background: rgba(255, 255, 255, 0.1);
  border-radius: 4px;
}

.skills-list {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

.skill-item {
  display: flex;
  align-items: center;
  gap: 4px;
  font-size: 0.8rem;
  padding: 4px 10px;
  background: var(--c-primary-dim);
  color: var(--c-primary);
  font-family: monospace;
}

.skill-item .material-symbols-outlined {
  font-size: 14px;
}

.skill-item.missing {
  background: rgba(255, 100, 100, 0.1);
  color: var(--c-alert);
}

.status-badge {
  font-size: 0.7rem;
  padding: 4px 10px;
  letter-spacing: 0.05em;
  text-align: center;
}

.status-badge.active {
  background: rgba(0, 255, 150, 0.1);
  color: var(--c-secondary);
  border: 1px solid var(--c-secondary);
}

.status-badge.partial {
  background: rgba(255, 200, 0, 0.1);
  color: #ffc800;
  border: 1px solid #ffc800;
}

.status-badge.missing {
  background: rgba(255, 100, 100, 0.1);
  color: var(--c-alert);
  border: 1px solid var(--c-alert);
}

.table-footer {
  padding: 16px 20px;
  border-top: var(--border-base);
  background: rgba(0, 0, 0, 0.2);
}

.legend {
  display: flex;
  gap: 24px;
}

.legend-item {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 0.75rem;
  color: var(--c-text-muted);
}
</style>
