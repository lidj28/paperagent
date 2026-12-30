<script setup lang="ts">
/**
 * Web Search Button Component
 * Compact icon toggle for enabling/disabling web search
 */
const props = defineProps<{
  enabled?: boolean
  disabled?: boolean
}>()

const emit = defineEmits<{
  'update:enabled': [value: boolean]
}>()

function toggle() {
  if (props.disabled) return
  emit('update:enabled', !props.enabled)
}
</script>

<template>
  <button
    class="tool-btn"
    :class="{ active: enabled }"
    :disabled="disabled"
    :title="enabled ? '关闭联网搜索' : '开启联网搜索'"
    @click="toggle"
  >
    <span class="material-symbols-outlined">travel_explore</span>
  </button>
</template>

<style scoped>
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
}

/* 排除 active：否则 hover 样式（更高特异性）会盖住开启态高亮，
   导致点击后必须移开鼠标才看到状态变化 */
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
</style>
