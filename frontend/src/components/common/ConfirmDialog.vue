<template>
  <Teleport to="body">
    <Transition name="confirm-fade">
      <div v-if="visible" class="confirm-overlay" @click.self="handleCancel">
        <div class="confirm-dialog" :class="variant">
          <div class="confirm-header">
            <span class="material-symbols-outlined confirm-icon">
              {{ iconMap[variant] }}
            </span>
            <h3>{{ title }}</h3>
          </div>

          <p class="confirm-message">{{ message }}</p>

          <div class="confirm-actions">
            <button class="btn-cancel" @click="handleCancel">
              {{ cancelText }}
            </button>
            <button class="btn-confirm" :class="variant" @click="handleConfirm">
              {{ confirmText }}
            </button>
          </div>
        </div>
      </div>
    </Transition>
  </Teleport>
</template>

<script setup lang="ts">
const props = withDefaults(defineProps<{
  visible: boolean
  title?: string
  message: string
  confirmText?: string
  cancelText?: string
  variant?: 'danger' | 'warning' | 'info'
}>(), {
  title: 'Confirm',
  confirmText: 'Confirm',
  cancelText: 'Cancel',
  variant: 'danger',
})

const emit = defineEmits<{
  (e: 'confirm'): void
  (e: 'cancel'): void
  (e: 'update:visible', value: boolean): void
}>()

const iconMap: Record<string, string> = {
  danger: 'warning',
  warning: 'help',
  info: 'info',
}

function handleConfirm() {
  emit('confirm')
  emit('update:visible', false)
}

function handleCancel() {
  emit('cancel')
  emit('update:visible', false)
}
</script>

<style scoped>
.confirm-overlay {
  position: fixed;
  top: 0;
  left: 0;
  right: 0;
  bottom: 0;
  background: rgba(0, 0, 0, 0.7);
  display: flex;
  align-items: center;
  justify-content: center;
  z-index: 2000;
  padding: 20px;
}

.confirm-dialog {
  background: var(--bg-card);
  border: 1px solid var(--c-border);
  border-radius: 12px;
  width: 400px;
  max-width: 100%;
  padding: 24px;
  box-shadow: 0 10px 40px rgba(0, 0, 0, 0.2), 0 2px 10px rgba(0, 0, 0, 0.1);
}

.confirm-header {
  display: flex;
  align-items: center;
  gap: 12px;
  margin-bottom: 12px;
}

.confirm-header h3 {
  margin: 0;
  font-size: 16px;
  color: var(--c-text-main);
}

.confirm-icon {
  font-size: 24px;
}

.confirm-dialog.danger .confirm-icon {
  color: var(--c-error, #e74c3c);
}

.confirm-dialog.warning .confirm-icon {
  color: var(--c-warning, #f39c12);
}

.confirm-dialog.info .confirm-icon {
  color: var(--c-primary, #00d4ff);
}

.confirm-message {
  margin: 0 0 20px 0;
  font-size: 14px;
  color: var(--c-text-muted);
  line-height: 1.5;
}

.confirm-actions {
  display: flex;
  justify-content: flex-end;
  gap: 8px;
}

.btn-cancel {
  padding: 8px 16px;
  background: transparent;
  border: 1px solid var(--c-border);
  border-radius: 6px;
  color: var(--c-text-muted);
  font-size: 13px;
  cursor: pointer;
  transition: all 0.2s;
}

.btn-cancel:hover {
  background: var(--bg-panel-hover);
  color: var(--c-text-main);
}

.btn-confirm {
  padding: 8px 16px;
  border: none;
  border-radius: 6px;
  font-size: 13px;
  font-weight: 500;
  cursor: pointer;
  transition: all 0.2s;
}

.btn-confirm.danger {
  background: var(--c-error, #e74c3c);
  color: #fff;
}

.btn-confirm.danger:hover {
  background: #c0392b;
}

.btn-confirm.warning {
  background: var(--c-warning, #f39c12);
  color: #fff;
}

.btn-confirm.warning:hover {
  background: #e67e22;
}

.btn-confirm.info {
  background: var(--c-primary, #00d4ff);
  color: #000;
}

.btn-confirm.info:hover {
  opacity: 0.9;
}

/* Transitions */
.confirm-fade-enter-active {
  transition: opacity 0.2s ease;
}

.confirm-fade-leave-active {
  transition: opacity 0.15s ease;
}

.confirm-fade-enter-from,
.confirm-fade-leave-to {
  opacity: 0;
}

.confirm-fade-enter-active .confirm-dialog {
  animation: confirm-scale-in 0.2s ease;
}

@keyframes confirm-scale-in {
  from {
    transform: scale(0.95);
    opacity: 0;
  }
  to {
    transform: scale(1);
    opacity: 1;
  }
}
</style>

<!-- Global styles for theme handling -->
<style>
[data-theme="light"] .confirm-overlay {
  background: transparent !important;
}
</style>
