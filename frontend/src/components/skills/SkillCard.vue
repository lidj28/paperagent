<script setup lang="ts">
import type { Skill } from '@/types/skill'

defineProps<{
  skill: Skill
  selected?: boolean
}>()

const emit = defineEmits<{
  select: [skill: Skill]
}>()
</script>

<template>
  <div
    class="skill-card"
    :class="{ selected }"
    @click="emit('select', skill)"
  >
    <div class="card-header">
      <span class="skill-emoji">{{ skill.emoji || '🤖' }}</span>
      <div class="skill-info">
        <h3>{{ skill.name }}</h3>
        <span v-if="skill.category" class="category">{{ skill.category }}</span>
      </div>
    </div>

    <p v-if="skill.description" class="description">
      {{ skill.description.slice(0, 120) }}{{ skill.description.length > 120 ? '...' : '' }}
    </p>

    <div class="card-footer">
      <div v-if="skill.knowledgeBaseIds?.length" class="meta-item">
        <span class="material-symbols-outlined">menu_book</span>
        {{ skill.knowledgeBaseIds.length }} KB
      </div>
      <div v-if="skill.mcpMode && skill.mcpMode !== 'off'" class="meta-item">
        <span class="material-symbols-outlined">hub</span>
        MCP
      </div>
      <div v-if="skill.promptVariables?.length" class="meta-item">
        <span class="material-symbols-outlined">data_object</span>
        {{ skill.promptVariables.length }} vars
      </div>
    </div>

    <div v-if="skill.tags?.length" class="tags">
      <span v-for="tag in skill.tags.slice(0, 3)" :key="tag" class="tag">
        {{ tag }}
      </span>
    </div>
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
  gap: 10px;
  margin-bottom: 10px;
}

.skill-emoji {
  font-size: 1.4rem;
}

.skill-info {
  flex: 1;
}

.skill-info h3 {
  font-size: 0.95rem;
  margin: 0 0 2px 0;
}

.category {
  font-size: 0.65rem;
  color: var(--c-text-muted);
  text-transform: uppercase;
  letter-spacing: 0.05em;
}

.description {
  font-size: 0.8rem;
  color: var(--c-text-muted);
  line-height: 1.5;
  margin: 0 0 10px 0;
}

.card-footer {
  display: flex;
  gap: 12px;
  font-size: 0.7rem;
  color: var(--c-text-muted);
  margin-bottom: 8px;
}

.meta-item {
  display: flex;
  align-items: center;
  gap: 3px;
}

.meta-item .material-symbols-outlined {
  font-size: 13px;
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
