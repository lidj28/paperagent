<script setup lang="ts">
/**
 * Web Search Button Component
 * Toggle for enabling/disabling web search in chat
 */
import { ref } from 'vue'

const props = defineProps<{
  enabled?: boolean
  disabled?: boolean
}>()

const emit = defineEmits<{
  'update:enabled': [value: boolean]
}>()

const showTooltip = ref(false)

function toggle() {
  if (props.disabled) return
  emit('update:enabled', !props.enabled)
}
</script>

<template>
  <div class="tool-button-wrapper">
    <button
      class="tool-button"
      :class="{ active: enabled, disabled }"
      :disabled="disabled"
      @click="toggle"
      @mouseenter="showTooltip = true"
      @mouseleave="showTooltip = false"
    >
      <span class="material-symbols-outlined icon">travel_explore</span>
      <span class="label">联网搜索</span>
      <span v-if="enabled" class="status-dot"></span>
    </button>

    <!-- Tooltip -->
    <div v-if="showTooltip" class="tooltip">
      {{ enabled ? '点击关闭联网搜索' : '点击开启联网搜索' }}
    </div>
  </div>
</template>

<style scoped>
.tool-button-wrapper {
  position: relative;
}

.tool-button {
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
  white-space: nowrap;
}

.tool-button:hover:not(.disabled) {
  background: var(--c-primary-dim);
  border-color: var(--c-primary);
  color: var(--c-primary);
}

.tool-button.active {
  background: var(--c-primary-dim);
  border-color: var(--c-primary);
  color: var(--c-primary);
}

.tool-button.disabled {
  opacity: 0.5;
  cursor: not-allowed;
}

.icon {
  font-size: 16px;
}

.label {
  font-weight: 500;
}

.status-dot {
  width: 6px;
  height: 6px;
  background: var(--c-primary);
  border-radius: 50%;
  animation: pulse 2s infinite;
}

@keyframes pulse {
  0%, 100% { opacity: 1; }
  50% { opacity: 0.5; }
}

.tooltip {
  position: absolute;
  bottom: 100%;
  left: 50%;
  transform: translateX(-50%);
  padding: 6px 10px;
  background: var(--bg-card);
  border: 1px solid var(--c-border);
  border-radius: 6px;
  font-size: 0.75rem;
  color: var(--c-text-main);
  white-space: nowrap;
  margin-bottom: 6px;
  z-index: 100;
  box-shadow: 0 4px 12px rgba(0, 0, 0, 0.2);
}

.tooltip::after {
  content: '';
  position: absolute;
  top: 100%;
  left: 50%;
  transform: translateX(-50%);
  border: 5px solid transparent;
  border-top-color: var(--c-border);
}
</style>
