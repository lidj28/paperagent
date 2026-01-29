<script setup lang="ts">
/**
 * PanelContainer - 侧面板容器
 * 包含标题栏和内容区域的可关闭面板
 * 支持按钮切换左右位置
 */

const props = withDefaults(defineProps<{
  title: string
  icon?: string
  /** 是否显示位置切换按钮 */
  showPositionToggle?: boolean
  /** 当前面板位置 */
  position?: 'left' | 'right'
}>(), {
  showPositionToggle: false,
  position: 'right'
})

const emit = defineEmits<{
  (e: 'close'): void
  (e: 'togglePosition'): void
}>()
</script>

<template>
  <div class="panel-container">
    <div class="panel-header">
      <div class="panel-title">
        <span v-if="icon" class="material-symbols-outlined panel-icon">{{ icon }}</span>
        <h3>{{ title }}</h3>
      </div>
      <div class="panel-actions">
        <slot name="actions"></slot>
        <!-- 位置切换按钮 -->
        <button
          v-if="showPositionToggle"
          class="hdr-btn"
          :title="position === 'right' ? 'Move to Left' : 'Move to Right'"
          @click="emit('togglePosition')"
        >
          <span class="material-symbols-outlined">
            {{ position === 'right' ? 'dock_to_left' : 'dock_to_right' }}
          </span>
        </button>
        <button class="hdr-btn" title="Close" @click="emit('close')">
          <span class="material-symbols-outlined">close</span>
        </button>
      </div>
    </div>
    <div class="panel-body">
      <slot></slot>
    </div>
  </div>
</template>

<style scoped>
.panel-container {
  display: flex;
  flex-direction: column;
  height: 100%;
  overflow: hidden;
  background: var(--bg-panel, #111822);
}

.panel-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 8px 12px;
  border-bottom: 1px solid var(--border-color, rgba(255, 255, 255, 0.08));
  flex-shrink: 0;
}

.panel-title {
  display: flex;
  align-items: center;
  gap: 6px;
  min-width: 0;
}

.panel-title h3 {
  font-size: 0.75rem;
  font-weight: 600;
  margin: 0;
  text-transform: uppercase;
  letter-spacing: 0.5px;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
  color: var(--c-text-muted, #6b7280);
}

.panel-icon {
  font-size: 16px;
  color: var(--c-text-muted, #6b7280);
}

.panel-actions {
  display: flex;
  align-items: center;
  gap: 2px;
}

.hdr-btn {
  width: 24px;
  height: 24px;
  display: flex;
  align-items: center;
  justify-content: center;
  background: transparent;
  border: none;
  color: var(--c-text-muted, #6b7280);
  cursor: pointer;
  border-radius: 4px;
  transition: all 0.12s ease;
}

.hdr-btn:hover {
  background: rgba(255, 255, 255, 0.08);
  color: var(--c-text-main, #e6e6e6);
}

.hdr-btn .material-symbols-outlined {
  font-size: 16px;
}

.panel-body {
  flex: 1;
  overflow-y: auto;
  overflow-x: hidden;
}
</style>
