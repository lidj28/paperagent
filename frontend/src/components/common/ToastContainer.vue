<template>
  <Teleport to="body">
    <div class="toast-container">
      <TransitionGroup name="toast">
        <div
          v-for="toast in toasts"
          :key="toast.id"
          class="toast-item"
          :class="toast.type"
          @click="remove(toast.id)"
        >
          <span class="material-symbols-outlined toast-icon">
            {{ iconMap[toast.type] }}
          </span>
          <span class="toast-message">{{ toast.message }}</span>
          <button class="toast-close" @click.stop="remove(toast.id)">
            <span class="material-symbols-outlined">close</span>
          </button>
        </div>
      </TransitionGroup>
    </div>
  </Teleport>
</template>

<script setup lang="ts">
import { useToast } from '@/composables/useToast'

const { toasts, remove } = useToast()

const iconMap: Record<string, string> = {
  success: 'check_circle',
  error: 'error',
  warning: 'warning',
  info: 'info',
}
</script>

<style scoped>
.toast-container {
  position: fixed;
  top: 16px;
  right: 16px;
  z-index: 9999;
  display: flex;
  flex-direction: column;
  gap: 8px;
  pointer-events: none;
}

.toast-item {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 14px 16px;
  min-width: 300px;
  max-width: 420px;
  background: var(--bg-card);
  border: 1px solid var(--c-border);
  border-left: 4px solid var(--c-text-muted, #666);
  border-radius: 6px;
  box-shadow: 0 4px 16px rgba(0, 0, 0, 0.12), 0 1px 3px rgba(0, 0, 0, 0.08);
  pointer-events: auto;
  cursor: pointer;
  transition: all 0.3s ease;
}

.toast-item:hover {
  transform: translateX(-4px);
  box-shadow: 0 6px 20px rgba(0, 0, 0, 0.2);
}

.toast-item.success {
  border-left-color: var(--c-success, #2ecc71);
}

.toast-item.error {
  border-left-color: var(--c-error, #e74c3c);
}

.toast-item.warning {
  border-left-color: var(--c-warning, #f39c12);
}

.toast-item.info {
  border-left-color: var(--c-primary, #00d4ff);
}

.toast-icon {
  font-size: 22px;
  flex-shrink: 0;
}

.toast-item.success .toast-icon {
  color: var(--c-success, #2ecc71);
}

.toast-item.error .toast-icon {
  color: var(--c-error, #e74c3c);
}

.toast-item.warning .toast-icon {
  color: var(--c-warning, #f39c12);
}

.toast-item.info .toast-icon {
  color: var(--c-primary, #00d4ff);
}

.toast-message {
  flex: 1;
  font-size: 14px;
  font-weight: 500;
  color: var(--c-text-main);
  line-height: 1.4;
}

.toast-close {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 24px;
  height: 24px;
  background: transparent;
  border: none;
  color: var(--c-text-muted);
  cursor: pointer;
  flex-shrink: 0;
  border-radius: 4px;
  transition: all 0.2s;
}

.toast-close:hover {
  color: var(--c-text-main);
  background: var(--c-primary-dim);
}

.toast-close .material-symbols-outlined {
  font-size: 16px;
}

/* Transitions */
.toast-enter-active {
  transition: all 0.3s ease;
}

.toast-leave-active {
  transition: all 0.2s ease;
}

.toast-enter-from {
  opacity: 0;
  transform: translateX(100px);
}

.toast-leave-to {
  opacity: 0;
  transform: translateX(100px);
}

.toast-move {
  transition: transform 0.3s ease;
}
</style>
