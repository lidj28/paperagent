<script setup lang="ts">
/**
 * AssistantSelector — PDF 聊天头部的助手下拉选择器
 *
 * 选中助手后，其人格提示词 / 绑定模型 / 记忆 / 联网·知识库·MCP 能力
 * 由后端在 PDF 问答时真正生效（见 pdf_chat.chat 的助手配置块）。
 */
import { computed, onMounted } from 'vue'
import { useAssistantsStore } from '@/stores/assistants'

const props = defineProps<{ modelValue: string | null }>()
const emit = defineEmits<{ 'update:modelValue': [value: string | null] }>()

const store = useAssistantsStore()

onMounted(() => { store.initialize() })

const selected = computed(() =>
  props.modelValue ? store.getAssistantById(props.modelValue) ?? null : null,
)
</script>

<template>
  <div class="assistant-selector">
    <span class="selector-icon material-symbols-outlined" title="助手">assistant</span>
    <select
      class="selector-select"
      :value="modelValue ?? ''"
      title="选择助手（人格/模型/记忆/能力将生效）"
      @change="emit('update:modelValue', ($event.target as HTMLSelectElement).value || null)"
    >
      <option value="">不使用助手</option>
      <option v-for="a in store.assistants" :key="a.id" :value="a.id">
        {{ a.emoji || '🤖' }} {{ a.name }}
      </option>
    </select>
    <div v-if="selected" class="selector-badges">
      <span v-if="selected.memoryEnabled" class="badge badge-mem" title="已启用记忆">
        <span class="material-symbols-outlined">psychology_alt</span>
      </span>
      <span
        v-if="selected.settings?.knowledgeBaseIds?.length"
        class="badge badge-kb"
        :title="`已绑定 ${selected.settings.knowledgeBaseIds.length} 个知识库`"
      >
        <span class="material-symbols-outlined">menu_book</span>
        {{ selected.settings.knowledgeBaseIds.length }}
      </span>
      <span v-if="selected.settings?.webSearchEnabled" class="badge badge-web" title="已启用联网搜索">
        <span class="material-symbols-outlined">travel_explore</span>
      </span>
      <span
        v-if="selected.mcpMode && selected.mcpMode !== 'off'"
        class="badge badge-mcp"
        :title="`MCP: ${selected.mcpMode}`"
      >
        <span class="material-symbols-outlined">hub</span>
      </span>
      <span v-if="selected.modelId" class="badge badge-model" :title="`绑定模型: ${selected.modelId}`">
        <span class="material-symbols-outlined">smart_toy</span>
      </span>
    </div>
  </div>
</template>

<style scoped>
.assistant-selector {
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
  max-width: 140px;
  padding: 3px 6px;
  border: 1px solid var(--c-border);
  border-radius: 6px;
  background: var(--c-bg-elevated, rgba(255, 255, 255, 0.06));
  color: var(--c-text-main);
  font-size: 0.75rem;
  cursor: pointer;
  outline: none;
}

.selector-select:hover {
  border-color: var(--c-primary);
}

/* 原生下拉列表：显式给底/字色，避免暗色主题下白底白字 */
.selector-select option {
  background: var(--bg-dropdown);
  color: var(--c-text-main);
}

.selector-badges {
  display: flex;
  align-items: center;
  gap: 3px;
}

.badge {
  display: inline-flex;
  align-items: center;
  gap: 2px;
  padding: 1px 4px;
  border-radius: 5px;
  font-size: 0.62rem;
  background: var(--c-primary-dim);
  color: var(--c-text-muted);
}

.badge .material-symbols-outlined {
  font-size: 12px;
}
</style>
