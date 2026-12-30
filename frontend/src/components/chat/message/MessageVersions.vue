<script setup lang="ts">
/**
 * MessageVersions - 回答多版本切换（PDF 阅读 / 助手页公用）
 *
 * 重新生成会把旧回答保留为历史版本，这里用 ‹ n/m › 切换展示哪一版。
 */
const props = withDefaults(defineProps<{
  /** 版本总数，<2 时不渲染 */
  count: number
  /** 当前版本下标 */
  active: number
  /** 生成中时禁止切换 */
  disabled?: boolean
}>(), { disabled: false })

const emit = defineEmits<{ switch: [index: number] }>()

function go(delta: number) {
  const next = props.active + delta
  if (next < 0 || next >= props.count) return
  emit('switch', next)
}
</script>

<template>
  <div v-if="count > 1" class="version-switcher">
    <button class="version-btn" :disabled="active <= 0 || disabled" title="上一个版本" @click="go(-1)">
      <span class="material-symbols-outlined">chevron_left</span>
    </button>
    <span class="version-label">{{ active + 1 }}/{{ count }}</span>
    <button class="version-btn" :disabled="active >= count - 1 || disabled" title="下一个版本" @click="go(1)">
      <span class="material-symbols-outlined">chevron_right</span>
    </button>
  </div>
</template>

<style scoped>
.version-switcher {
  display: flex;
  align-items: center;
  gap: 2px;
  margin-top: 6px;
  color: var(--c-text-muted);
  font-size: 0.72rem;
}

.version-btn {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 20px;
  height: 20px;
  border: none;
  border-radius: 4px;
  background: transparent;
  color: var(--c-text-muted);
  cursor: pointer;
  transition: background 0.15s ease, color 0.15s ease;
}

.version-btn:hover:not(:disabled) {
  background: var(--c-primary-dim);
  color: var(--c-text-main);
}

.version-btn:disabled {
  opacity: 0.35;
  cursor: default;
}

.version-btn .material-symbols-outlined {
  font-size: 16px;
}

.version-label {
  min-width: 26px;
  text-align: center;
  font-variant-numeric: tabular-nums;
}
</style>
