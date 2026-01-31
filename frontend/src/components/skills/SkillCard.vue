<script setup lang="ts">
import type { Skill } from '@/api/skills'

const props = defineProps<{
  skill: Skill
  selected?: boolean
}>()

const emit = defineEmits<{
  select: [skill: Skill]
}>()

function getSkillIcon(): string {
  const name = props.skill.name.toLowerCase()
  if (name.includes('literature') || name.includes('review')) return 'menu_book'
  if (name.includes('statistic') || name.includes('analysis')) return 'analytics'
  if (name.includes('peer') || name.includes('critic')) return 'rate_review'
  if (name.includes('evaluat') || name.includes('scholar')) return 'grade'
  if (name.includes('writing') || name.includes('scientific')) return 'edit_document'
  if (name.includes('transform')) return 'memory'
  return 'psychology'
}
</script>

<template>
  <div
    class="skill-card"
    :class="{ selected }"
    @click="emit('select', skill)"
  >
    <div class="card-header">
      <span class="skill-icon material-symbols-outlined">{{ getSkillIcon() }}</span>
      <div class="skill-info">
        <h3>{{ skill.name }}</h3>
        <span v-if="skill.version" class="version">v{{ skill.version }}</span>
      </div>
    </div>

    <p v-if="skill.description" class="description">
      {{ skill.description.slice(0, 120) }}{{ skill.description.length > 120 ? '...' : '' }}
    </p>

    <div class="card-footer">
      <div v-if="skill.allowedTools?.length" class="tools-count">
        <span class="material-symbols-outlined">build</span>
        {{ skill.allowedTools.length }} tools
      </div>
      <div v-if="skill.author" class="author">
        <span class="material-symbols-outlined">person</span>
        {{ skill.author }}
      </div>
    </div>

    <!-- tags property not in Skill type yet, commented out for now -->
    <!-- <div v-if="skill.tags?.length" class="tags">
      <span v-for="tag in skill.tags.slice(0, 3)" :key="tag" class="tag">
        {{ tag }}
      </span>
    </div> -->
  </div>
</template>

<style scoped>
.skill-card {
  background: var(--bg-panel);
  border: var(--border-base);
  padding: 16px;
  cursor: pointer;
  transition: all 0.2s ease;
}

.skill-card:hover {
  border-color: var(--c-primary-dim);
}

.skill-card.selected {
  border-color: var(--c-primary);
  background: var(--c-primary-dim);
}

.card-header {
  display: flex;
  align-items: flex-start;
  gap: 12px;
  margin-bottom: 12px;
}

.skill-icon {
  font-size: 28px;
  color: var(--c-primary);
  padding: 8px;
  background: var(--c-primary-dim);
  border-radius: 8px;
}

.skill-info {
  flex: 1;
}

.skill-info h3 {
  font-size: 0.95rem;
  margin: 0 0 4px 0;
}

.version {
  font-size: 0.7rem;
  color: var(--c-text-muted);
}

.description {
  font-size: 0.8rem;
  color: var(--c-text-muted);
  line-height: 1.5;
  margin: 0 0 12px 0;
}

.card-footer {
  display: flex;
  gap: 16px;
  font-size: 0.75rem;
  color: var(--c-text-muted);
  margin-bottom: 12px;
}

.card-footer > div {
  display: flex;
  align-items: center;
  gap: 4px;
}

.card-footer .material-symbols-outlined {
  font-size: 14px;
}

.tags {
  display: flex;
  flex-wrap: wrap;
  gap: 4px;
}

.tag {
  font-size: 0.65rem;
  padding: 2px 6px;
  background: rgba(255, 255, 255, 0.1);
  color: var(--c-text-muted);
  border-radius: 8px;
}
</style>
