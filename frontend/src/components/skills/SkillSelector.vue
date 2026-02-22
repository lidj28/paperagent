<script setup lang="ts">
/**
 * SkillSelector — ChatPanel 内嵌的 Skill 下拉选择器
 *
 * 替代 AssistantSelector，从 skillsStore 获取数据，
 * 显示 emoji + name，选中后通知父组件。
 */
import { computed } from 'vue'
import { useSkillsStore } from '@/stores/skills'

const props = defineProps<{
  modelValue: string | null
}>()

const emit = defineEmits<{
  'update:modelValue': [value: string | null]
}>()

const skillsStore = useSkillsStore()

const enabledSkills = computed(() => skillsStore.enabledSkills)

const selected = computed(() =>
  props.modelValue ? skillsStore.getSkill(props.modelValue) ?? null : null,
)
</script>

<template>
  <div class="skill-selector">
    <span class="selector-icon material-symbols-outlined" title="技能">psychology</span>
    <select
      class="selector-select"
      :value="modelValue ?? ''"
      @change="emit('update:modelValue', ($event.target as HTMLSelectElement).value || null)"
      title="选择技能"
    >
      <option value="">无 Skill</option>
      <option v-for="s in enabledSkills" :key="s.id" :value="s.id">
        {{ s.emoji || s.avatar || '🤖' }} {{ s.name }}
      </option>
    </select>
    <div v-if="selected" class="selector-badges">
      <span
        v-if="selected.knowledgeBaseIds?.length"
        class="badge badge-kb"
        :title="`已绑定 ${selected.knowledgeBaseIds.length} 个知识库`"
      >
        <span class="material-symbols-outlined">menu_book</span>
        {{ selected.knowledgeBaseIds.length }}
      </span>
      <span
        v-if="selected.mcpMode && selected.mcpMode !== 'off'"
        class="badge badge-mcp"
        :title="`MCP: ${selected.mcpMode}`"
      >
        <span class="material-symbols-outlined">hub</span>
      </span>
      <span
        v-if="selected.promptVariables?.length"
        class="badge badge-var"
        :title="`${selected.promptVariables.length} 个变量`"
      >
        <span class="material-symbols-outlined">data_object</span>
      </span>
    </div>
  </div>
</template>

<style scoped>
.skill-selector {
  display: flex;
  align-items: center;
  gap: 4px;
  min-width: 0;
}

.selector-icon {
  font-size: 16px;
  color: var(--c-text-muted);
  flex-shrink: 0;
}

.selector-select {
  background: var(--bg-panel);
  border: 1px solid var(--c-border);
  border-radius: 4px;
  padding: 4px 6px;
  color: var(--c-text);
  font-size: 12px;
  cursor: pointer;
  outline: none;
  max-width: 140px;
  min-width: 0;
  text-overflow: ellipsis;
  overflow: hidden;
}

.selector-select:hover {
  border-color: var(--c-primary);
}

.selector-select:focus {
  border-color: var(--c-primary);
  box-shadow: 0 0 0 1px var(--c-primary-dim);
}

.selector-badges {
  display: flex;
  align-items: center;
  gap: 4px;
}

.badge {
  display: flex;
  align-items: center;
  gap: 2px;
  padding: 2px 4px;
  border-radius: 3px;
  font-size: 10px;
  line-height: 1;
}

.badge .material-symbols-outlined {
  font-size: 12px;
}

.badge-kb {
  background: rgba(0, 200, 255, 0.1);
  color: var(--c-primary);
}

.badge-mcp {
  background: rgba(0, 255, 150, 0.1);
  color: var(--c-secondary, #00ff96);
}

.badge-var {
  background: rgba(255, 200, 0, 0.1);
  color: #ffcc00;
}
</style>
