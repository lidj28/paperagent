<script setup lang="ts">
/**
 * PanelContainer - 侧面板容器
 * 包含标题栏和内容区域的可关闭面板
 * 支持拖拽标题栏切换左右位置
 */
import { ref } from 'vue'

const props = withDefaults(defineProps<{
  title: string
  icon?: string
  /** 是否启用拖拽切换位置 */
  draggable?: boolean
  /** 当前面板位置 */
  position?: 'left' | 'right'
}>(), {
  draggable: false,
  position: 'right'
})

const emit = defineEmits<{
  (e: 'close'): void
  (e: 'togglePosition'): void
}>()

const isDragging = ref(false)
const dragStartX = ref(0)
const showDropHint = ref<'left' | 'right' | null>(null)

function onDragStart(e: DragEvent) {
  if (!props.draggable) return

  isDragging.value = true
  dragStartX.value = e.clientX

  // 设置拖拽图像为透明
  const img = new Image()
  img.src = 'data:image/gif;base64,R0lGODlhAQABAIAAAAAAAP///yH5BAEAAAAALAAAAAABAAEAAAIBRAA7'
  e.dataTransfer?.setDragImage(img, 0, 0)
  e.dataTransfer!.effectAllowed = 'move'
}

function onDrag(e: DragEvent) {
  if (!isDragging.value || e.clientX === 0) return

  // 获取视口宽度
  const viewportWidth = window.innerWidth
  const currentX = e.clientX

  // 根据拖拽位置确定目标区域
  if (currentX < viewportWidth * 0.35) {
    showDropHint.value = 'left'
  } else if (currentX > viewportWidth * 0.65) {
    showDropHint.value = 'right'
  } else {
    showDropHint.value = null
  }
}

function onDragEnd(e: DragEvent) {
  if (!isDragging.value) return

  const viewportWidth = window.innerWidth
  const endX = e.clientX

  // 如果拖拽到了另一侧，切换位置
  if (props.position === 'right' && endX < viewportWidth * 0.4) {
    emit('togglePosition')
  } else if (props.position === 'left' && endX > viewportWidth * 0.6) {
    emit('togglePosition')
  }

  isDragging.value = false
  showDropHint.value = null
}
</script>

<template>
  <div class="panel-container" :class="{ dragging: isDragging }">
    <!-- Drop zone hints (shown during drag) -->
    <Teleport to="body">
      <div v-if="isDragging" class="drop-zone-overlay">
        <div
          class="drop-zone left"
          :class="{ active: showDropHint === 'left', current: position === 'left' }"
        >
          <span class="material-symbols-outlined">dock_to_left</span>
          <span>Left</span>
        </div>
        <div
          class="drop-zone right"
          :class="{ active: showDropHint === 'right', current: position === 'right' }"
        >
          <span class="material-symbols-outlined">dock_to_right</span>
          <span>Right</span>
        </div>
      </div>
    </Teleport>

    <div
      class="panel-header"
      :class="{ 'is-draggable': draggable }"
      :draggable="draggable"
      @dragstart="onDragStart"
      @drag="onDrag"
      @dragend="onDragEnd"
    >
      <div class="panel-title">
        <span v-if="draggable" class="material-symbols-outlined drag-handle">drag_indicator</span>
        <span v-if="icon" class="material-symbols-outlined panel-icon">{{ icon }}</span>
        <h3>{{ title }}</h3>
      </div>
      <div class="panel-actions">
        <slot name="actions"></slot>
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

.panel-container.dragging {
  opacity: 0.6;
}

.panel-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 8px 12px;
  border-bottom: 1px solid var(--border-color, rgba(255, 255, 255, 0.08));
  flex-shrink: 0;
}

.panel-header.is-draggable {
  cursor: grab;
  user-select: none;
}

.panel-header.is-draggable:active {
  cursor: grabbing;
}

.panel-title {
  display: flex;
  align-items: center;
  gap: 6px;
  min-width: 0;
}

.drag-handle {
  font-size: 14px;
  color: var(--c-text-muted, #6b7280);
  opacity: 0.5;
  margin-right: 2px;
}

.panel-header.is-draggable:hover .drag-handle {
  opacity: 1;
  color: var(--c-primary);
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

/* Drop zone overlay */
.drop-zone-overlay {
  position: fixed;
  inset: 0;
  display: flex;
  pointer-events: none;
  z-index: 10000;
}

.drop-zone {
  flex: 1;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 8px;
  background: rgba(0, 0, 0, 0.3);
  border: 2px dashed transparent;
  margin: 8px;
  border-radius: 8px;
  transition: all 0.15s ease;
  color: var(--c-text-muted, #6b7280);
}

.drop-zone .material-symbols-outlined {
  font-size: 32px;
}

.drop-zone.active {
  background: rgba(0, 242, 255, 0.1);
  border-color: var(--c-primary, #00f2ff);
  color: var(--c-primary, #00f2ff);
}

.drop-zone.current {
  background: rgba(0, 255, 157, 0.05);
  border-color: rgba(0, 255, 157, 0.3);
  color: var(--c-secondary, #00ff9d);
}

.drop-zone.current::after {
  content: '(current)';
  font-size: 0.7rem;
  opacity: 0.7;
}
</style>
