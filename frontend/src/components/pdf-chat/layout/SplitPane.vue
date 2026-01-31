<script setup lang="ts">
import { ref, computed, onMounted, onUnmounted, watch } from 'vue'

const props = withDefaults(defineProps<{
  direction?: 'horizontal' | 'vertical'
  initialSize?: number  // 左/上面板的初始百分比
  minSize?: number      // 最小百分比
  maxSize?: number      // 最大百分比
  resizerSize?: number  // 分割线宽度
  storageKey?: string   // localStorage 存储键
  reversed?: boolean    // 是否反转面板顺序（第二面板在左/上）
}>(), {
  direction: 'horizontal',
  initialSize: 50,
  minSize: 20,
  maxSize: 80,
  resizerSize: 4,
  storageKey: '',
  reversed: false
})

const emit = defineEmits<{
  (e: 'resize', size: number): void
  (e: 'resizeStart'): void
  (e: 'resizeEnd', size: number): void
}>()

const containerRef = ref<HTMLDivElement | null>(null)
const isDragging = ref(false)
const panelSize = ref(props.initialSize)

// 从 localStorage 恢复
onMounted(() => {
  if (props.storageKey) {
    const saved = localStorage.getItem(`splitpane_${props.storageKey}`)
    if (saved) {
      const size = parseFloat(saved)
      if (!isNaN(size) && size >= props.minSize && size <= props.maxSize) {
        panelSize.value = size
      }
    }
  }
})

// 保存到 localStorage
watch(panelSize, (size) => {
  if (props.storageKey) {
    localStorage.setItem(`splitpane_${props.storageKey}`, size.toString())
  }
})

const isHorizontal = computed(() => props.direction === 'horizontal')

const containerStyle = computed(() => {
  if (isHorizontal.value) {
    if (props.reversed) {
      return { flexDirection: 'row-reverse' as const }
    }
    return { flexDirection: 'row' as const }
  }
  if (props.reversed) {
    return { flexDirection: 'column-reverse' as const }
  }
  return { flexDirection: 'column' as const }
})

const firstPaneStyle = computed(() => {
  const prop = isHorizontal.value ? 'width' : 'height'
  return { [prop]: `calc(${panelSize.value}% - ${props.resizerSize / 2}px)` }
})

const secondPaneStyle = computed(() => {
  const prop = isHorizontal.value ? 'width' : 'height'
  return { [prop]: `calc(${100 - panelSize.value}% - ${props.resizerSize / 2}px)` }
})

const resizerStyle = computed(() => ({
  width: isHorizontal.value ? `${props.resizerSize}px` : '100%',
  height: isHorizontal.value ? '100%' : `${props.resizerSize}px`,
  cursor: isHorizontal.value ? 'col-resize' : 'row-resize'
}))

function startDrag(e: MouseEvent) {
  e.preventDefault()
  isDragging.value = true
  emit('resizeStart')

  document.addEventListener('mousemove', onDrag)
  document.addEventListener('mouseup', stopDrag)
  document.body.style.cursor = isHorizontal.value ? 'col-resize' : 'row-resize'
  document.body.style.userSelect = 'none'
}

function onDrag(e: MouseEvent) {
  if (!isDragging.value || !containerRef.value) return

  const rect = containerRef.value.getBoundingClientRect()
  let newSize: number

  if (isHorizontal.value) {
    newSize = ((e.clientX - rect.left) / rect.width) * 100
  } else {
    newSize = ((e.clientY - rect.top) / rect.height) * 100
  }

  // 反转模式下，计算逆向位置
  if (props.reversed) {
    newSize = 100 - newSize
  }

  // 限制范围
  newSize = Math.max(props.minSize, Math.min(props.maxSize, newSize))
  panelSize.value = newSize
  emit('resize', newSize)
}

function stopDrag() {
  isDragging.value = false
  document.removeEventListener('mousemove', onDrag)
  document.removeEventListener('mouseup', stopDrag)
  document.body.style.cursor = ''
  document.body.style.userSelect = ''
  emit('resizeEnd', panelSize.value)
}

// 双击重置
function resetSize() {
  panelSize.value = props.initialSize
  emit('resize', props.initialSize)
}

onUnmounted(() => {
  document.removeEventListener('mousemove', onDrag)
  document.removeEventListener('mouseup', stopDrag)
})

// 暴露方法
defineExpose({
  setSize: (size: number) => {
    panelSize.value = Math.max(props.minSize, Math.min(props.maxSize, size))
  },
  getSize: () => panelSize.value
})
</script>

<template>
  <div
    ref="containerRef"
    class="split-pane"
    :class="{ 'is-dragging': isDragging, [direction]: true }"
    :style="containerStyle"
  >
    <!-- First Pane -->
    <div class="pane first-pane" :style="firstPaneStyle">
      <slot name="first"></slot>
    </div>

    <!-- Resizer -->
    <div
      class="resizer"
      :style="resizerStyle"
      @mousedown="startDrag"
      @dblclick="resetSize"
    >
      <div class="resizer-line"></div>
    </div>

    <!-- Second Pane -->
    <div class="pane second-pane" :style="secondPaneStyle">
      <slot name="second"></slot>
    </div>
  </div>
</template>

<style scoped>
.split-pane {
  display: flex;
  width: 100%;
  height: 100%;
  overflow: hidden;
}

.split-pane.horizontal {
  flex-direction: row;
}

.split-pane.vertical {
  flex-direction: column;
}

.pane {
  overflow: hidden;
  position: relative;
}

.resizer {
  flex-shrink: 0;
  background: transparent;
  position: relative;
  z-index: 10;
  display: flex;
  align-items: center;
  justify-content: center;
  transition: background-color 0.15s ease;
}

.resizer:hover,
.is-dragging .resizer {
  background: var(--c-primary-dim, rgba(0, 242, 255, 0.1));
}

.resizer-line {
  background: var(--border-color, rgba(255, 255, 255, 0.1));
  transition: background-color 0.15s ease;
}

.horizontal .resizer-line {
  width: 1px;
  height: 100%;
}

.vertical .resizer-line {
  width: 100%;
  height: 1px;
}

.resizer:hover .resizer-line,
.is-dragging .resizer-line {
  background: var(--c-primary, #00f2ff);
}

/* 拖拽时禁用面板内的指针事件 */
.is-dragging .pane {
  pointer-events: none;
}
</style>
