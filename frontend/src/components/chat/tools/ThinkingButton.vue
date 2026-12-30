<script setup lang="ts">
/**
 * Thinking Button Component
 * Compact icon button with dropdown for reasoning intensity
 */
import { ref, computed, inject } from 'vue'
import type { Ref } from 'vue'
import type { ReasoningEffort } from '@/types/llm'

const MENU_ID = 'thinking'

const props = defineProps<{
  effort?: ReasoningEffort
  disabled?: boolean
}>()

const emit = defineEmits<{
  'update:effort': [value: ReasoningEffort]
}>()

// Inject shared menu state
const activeMenu = inject<Ref<string | null>>('activeMenu', ref(null))
const setActiveMenu = inject<(id: string | null) => void>('setActiveMenu', () => {})

const showDropdown = computed({
  get: () => activeMenu.value === MENU_ID,
  set: (val: boolean) => setActiveMenu(val ? MENU_ID : null)
})

interface IntensityOption {
  value: ReasoningEffort
  label: string
  icon: string
}

const intensityOptions: IntensityOption[] = [
  { value: 'off', label: '关闭', icon: 'remove_circle' },
  { value: 'low', label: '浮想', icon: 'lightbulb' },
  { value: 'medium', label: '斟酌', icon: 'psychology' },
  { value: 'high', label: '沉思', icon: 'neurology' },
  { value: 'very_high', label: '穷究', icon: 'hub' },
]

const currentOption = computed(() => {
  return intensityOptions.find(o => o.value === props.effort) || intensityOptions[0]
})

const isActive = computed(() => props.effort && props.effort !== 'off')

function selectOption(option: IntensityOption) {
  emit('update:effort', option.value)
  showDropdown.value = false
}

function toggleDropdown() {
  if (props.disabled) return
  showDropdown.value = !showDropdown.value
}
</script>

<template>
  <div class="thinking-btn-wrapper">
    <button
      class="tool-btn"
      :class="{ active: isActive }"
      :disabled="disabled"
      :title="`思考强度: ${currentOption.label}`"
      @click="toggleDropdown"
    >
      <span class="material-symbols-outlined">{{ currentOption.icon }}</span>
    </button>

    <!-- Dropdown Menu -->
    <Transition name="fade-slide">
      <div v-if="showDropdown" class="dropdown-menu">
        <div class="menu-header">
          <span class="material-symbols-outlined">psychology</span>
          <span>思考强度</span>
        </div>
        <div class="menu-options">
          <button
            v-for="option in intensityOptions"
            :key="option.value"
            class="menu-option"
            :class="{ selected: option.value === effort }"
            @click="selectOption(option)"
          >
            <span class="material-symbols-outlined option-icon">{{ option.icon }}</span>
            <span class="option-label">{{ option.label }}</span>
            <span v-if="option.value === effort" class="material-symbols-outlined check">check</span>
          </button>
        </div>
      </div>
    </Transition>
  </div>
</template>

<style scoped>
.thinking-btn-wrapper {
  position: relative;
}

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

/* 排除 active：否则 hover 样式会盖住开启态高亮（点击后不即时变色） */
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
  color: #a855f7;
  background: rgba(168, 85, 247, 0.15);
}

.tool-btn .material-symbols-outlined {
  font-size: 20px;
}

/* Dropdown Menu */
.dropdown-menu {
  position: absolute;
  bottom: 100%;
  left: 50%;
  transform: translateX(-50%);
  margin-bottom: 8px;
  min-width: 140px;
  background: var(--bg-card);
  border: 1px solid var(--c-border);
  border-radius: 10px;
  box-shadow: 0 8px 24px rgba(0, 0, 0, 0.3);
  overflow: hidden;
  z-index: 100;
}

.menu-header {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 10px 12px;
  font-size: 13px;
  font-weight: 600;
  color: var(--c-text-main);
  border-bottom: 1px solid var(--c-border);
  background: var(--bg-panel);
}

.menu-header .material-symbols-outlined {
  font-size: 18px;
  color: #a855f7;
}

.menu-options {
  padding: 6px;
}

.menu-option {
  display: flex;
  align-items: center;
  gap: 10px;
  width: 100%;
  padding: 8px 10px;
  background: transparent;
  border: none;
  border-radius: 6px;
  cursor: pointer;
  transition: background 0.15s ease;
  text-align: left;
}

.menu-option:hover {
  background: var(--bg-panel-hover);
}

.menu-option.selected {
  background: rgba(168, 85, 247, 0.15);
}

.option-icon {
  font-size: 18px;
  color: var(--c-text-muted);
}

.menu-option.selected .option-icon {
  color: #a855f7;
}

.option-label {
  flex: 1;
  font-size: 13px;
  font-weight: 500;
  color: var(--c-text-main);
}

.check {
  font-size: 16px;
  color: #a855f7;
}

/* Transitions */
.fade-slide-enter-active,
.fade-slide-leave-active {
  transition: all 0.2s ease;
}

.fade-slide-enter-from,
.fade-slide-leave-to {
  opacity: 0;
  transform: translateX(-50%) translateY(8px);
}
</style>
