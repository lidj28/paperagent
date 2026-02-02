<script setup lang="ts">
/**
 * Thinking Button Component
 * Dropdown selector for reasoning intensity (Cherry-Studio style)
 *
 * Intensity levels:
 * - default: Model decides (auto)
 * - off: Disabled
 * - low: Light thinking (浮想)
 * - medium: Moderate thinking (斟酌)
 * - high: Deep thinking (沉思)
 * - very_high: Maximum thinking (穷究)
 */
import { ref, computed, onMounted, onUnmounted } from 'vue'
import type { ReasoningEffort } from '@/services/ai'

const props = defineProps<{
  effort?: ReasoningEffort
  disabled?: boolean
}>()

const emit = defineEmits<{
  'update:effort': [value: ReasoningEffort]
}>()

const showDropdown = ref(false)
const wrapperRef = ref<HTMLElement | null>(null)

interface IntensityOption {
  value: ReasoningEffort
  label: string
  labelEn: string
  description: string
  icon: string
}

const intensityOptions: IntensityOption[] = [
  {
    value: 'off',
    label: '关闭',
    labelEn: 'Off',
    description: '不使用深度推理',
    icon: 'remove_circle',
  },
  {
    value: 'low',
    label: '浮想',
    labelEn: 'Low',
    description: '轻度思考，快速响应',
    icon: 'lightbulb',
  },
  {
    value: 'medium',
    label: '斟酌',
    labelEn: 'Medium',
    description: '适度推理，平衡速度与深度',
    icon: 'psychology',
  },
  {
    value: 'high',
    label: '沉思',
    labelEn: 'High',
    description: '深度分析，适合复杂问题',
    icon: 'neurology',
  },
  {
    value: 'very_high',
    label: '穷究',
    labelEn: 'Very High',
    description: '最深度推理，追根溯源',
    icon: 'hub',
  },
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

// Close dropdown when clicking outside
function handleClickOutside(event: MouseEvent) {
  if (wrapperRef.value && !wrapperRef.value.contains(event.target as Node)) {
    showDropdown.value = false
  }
}

onMounted(() => {
  document.addEventListener('click', handleClickOutside)
})

onUnmounted(() => {
  document.removeEventListener('click', handleClickOutside)
})
</script>

<template>
  <div
    ref="wrapperRef"
    class="thinking-button-wrapper"
  >
    <button
      class="thinking-button"
      :class="{ active: isActive, disabled, open: showDropdown }"
      :disabled="disabled"
      @click="toggleDropdown"
    >
      <span class="material-symbols-outlined icon">{{ currentOption.icon }}</span>
      <span class="label">{{ currentOption.label }}</span>
      <span v-if="isActive" class="status-indicator">
        <span class="pulse-ring"></span>
        <span class="pulse-core"></span>
      </span>
      <span class="material-symbols-outlined dropdown-icon">
        {{ showDropdown ? 'expand_less' : 'expand_more' }}
      </span>
    </button>

    <!-- Dropdown Menu -->
    <Transition name="dropdown">
      <div v-if="showDropdown" class="dropdown-menu">
        <div class="dropdown-header">
          <span class="material-symbols-outlined">psychology</span>
          思考强度
        </div>
        <div class="dropdown-options">
          <button
            v-for="option in intensityOptions"
            :key="option.value"
            class="dropdown-option"
            :class="{ selected: option.value === effort }"
            @click="selectOption(option)"
          >
            <span class="material-symbols-outlined option-icon">{{ option.icon }}</span>
            <div class="option-content">
              <div class="option-label">
                {{ option.label }}
                <span class="option-label-en">{{ option.labelEn }}</span>
              </div>
              <div class="option-desc">{{ option.description }}</div>
            </div>
            <span
              v-if="option.value === effort"
              class="material-symbols-outlined check-icon"
            >check</span>
          </button>
        </div>
      </div>
    </Transition>
  </div>
</template>

<style scoped>
.thinking-button-wrapper {
  position: relative;
}

.thinking-button {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 6px 10px;
  background: transparent;
  border: 1px solid var(--c-border);
  border-radius: 16px;
  color: var(--c-text-muted);
  font-size: 0.8rem;
  cursor: pointer;
  transition: all 0.2s ease;
  white-space: nowrap;
}

.thinking-button:hover:not(.disabled) {
  background: rgba(168, 85, 247, 0.1);
  border-color: #a855f7;
  color: #a855f7;
}

.thinking-button.active {
  background: rgba(168, 85, 247, 0.15);
  border-color: #a855f7;
  color: #a855f7;
}

.thinking-button.open {
  border-color: #a855f7;
}

.thinking-button.disabled {
  opacity: 0.5;
  cursor: not-allowed;
}

.icon {
  font-size: 16px;
}

.label {
  font-weight: 500;
}

.dropdown-icon {
  font-size: 16px;
  margin-left: 2px;
  opacity: 0.7;
}

/* Status indicator */
.status-indicator {
  position: relative;
  width: 10px;
  height: 10px;
}

.pulse-core {
  position: absolute;
  top: 50%;
  left: 50%;
  transform: translate(-50%, -50%);
  width: 6px;
  height: 6px;
  background: #a855f7;
  border-radius: 50%;
}

.pulse-ring {
  position: absolute;
  top: 50%;
  left: 50%;
  transform: translate(-50%, -50%);
  width: 10px;
  height: 10px;
  border: 2px solid #a855f7;
  border-radius: 50%;
  animation: pulseRing 1.5s ease-out infinite;
}

@keyframes pulseRing {
  0% {
    transform: translate(-50%, -50%) scale(0.8);
    opacity: 1;
  }
  100% {
    transform: translate(-50%, -50%) scale(1.5);
    opacity: 0;
  }
}

/* Dropdown Menu */
.dropdown-menu {
  position: absolute;
  bottom: 100%;
  left: 0;
  margin-bottom: 8px;
  background: var(--bg-card);
  border: 1px solid var(--c-border);
  border-radius: 12px;
  box-shadow: 0 8px 24px rgba(0, 0, 0, 0.3);
  min-width: 240px;
  overflow: hidden;
  z-index: 100;
}

.dropdown-header {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 12px 14px;
  font-size: 0.85rem;
  font-weight: 600;
  color: var(--c-text-main);
  border-bottom: 1px solid var(--c-border);
}

.dropdown-header .material-symbols-outlined {
  font-size: 18px;
  color: #a855f7;
}

.dropdown-options {
  padding: 6px;
}

.dropdown-option {
  display: flex;
  align-items: center;
  gap: 10px;
  width: 100%;
  padding: 10px 12px;
  background: transparent;
  border: none;
  border-radius: 8px;
  cursor: pointer;
  transition: all 0.15s ease;
  text-align: left;
}

.dropdown-option:hover {
  background: rgba(168, 85, 247, 0.1);
}

.dropdown-option.selected {
  background: rgba(168, 85, 247, 0.15);
}

.option-icon {
  font-size: 20px;
  color: var(--c-text-muted);
}

.dropdown-option.selected .option-icon {
  color: #a855f7;
}

.option-content {
  flex: 1;
  min-width: 0;
}

.option-label {
  font-size: 0.85rem;
  font-weight: 500;
  color: var(--c-text-main);
  display: flex;
  align-items: center;
  gap: 6px;
}

.option-label-en {
  font-size: 0.7rem;
  color: var(--c-text-muted);
  font-weight: 400;
}

.option-desc {
  font-size: 0.72rem;
  color: var(--c-text-muted);
  margin-top: 2px;
}

.check-icon {
  font-size: 18px;
  color: #a855f7;
}

/* Dropdown animation */
.dropdown-enter-active,
.dropdown-leave-active {
  transition: all 0.2s ease;
}

.dropdown-enter-from,
.dropdown-leave-to {
  opacity: 0;
  transform: translateY(8px);
}
</style>
