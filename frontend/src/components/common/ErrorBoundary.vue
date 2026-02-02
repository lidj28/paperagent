<script setup lang="ts">
/**
 * Error Boundary Component
 * Catches rendering errors in child components and displays fallback UI
 * Prevents single component crashes from affecting the entire application
 */
import { ref, onErrorCaptured, type Component } from 'vue'

const props = withDefaults(defineProps<{
  /** Fallback message to display */
  fallbackMessage?: string
  /** Show error details (for development) */
  showDetails?: boolean
  /** Custom fallback component */
  fallback?: Component
}>(), {
  fallbackMessage: '渲染出错',
  showDetails: import.meta.env.DEV
})

const emit = defineEmits<{
  error: [error: Error, info: string]
}>()

const error = ref<Error | null>(null)
const errorInfo = ref<string>('')
const showErrorDetails = ref(false)

onErrorCaptured((err, instance, info) => {
  error.value = err
  errorInfo.value = info
  console.error('[ErrorBoundary] Caught error:', err)
  console.error('[ErrorBoundary] Component:', instance)
  console.error('[ErrorBoundary] Info:', info)

  emit('error', err, info)

  // Return false to prevent the error from propagating further
  return false
})

function retry() {
  error.value = null
  errorInfo.value = ''
  showErrorDetails.value = false
}

function toggleDetails() {
  showErrorDetails.value = !showErrorDetails.value
}
</script>

<template>
  <div v-if="error" class="error-boundary">
    <!-- Custom fallback component -->
    <component
      v-if="fallback"
      :is="fallback"
      :error="error"
      :error-info="errorInfo"
      @retry="retry"
    />

    <!-- Default fallback UI -->
    <template v-else>
      <div class="error-container">
        <div class="error-icon">
          <span class="material-symbols-outlined">error</span>
        </div>

        <div class="error-content">
          <h4 class="error-title">{{ fallbackMessage }}</h4>
          <p class="error-message">{{ error.message }}</p>

          <!-- Error details (dev mode) -->
          <div v-if="showDetails" class="error-details-section">
            <button class="details-toggle" @click="toggleDetails">
              <span class="material-symbols-outlined">
                {{ showErrorDetails ? 'expand_less' : 'expand_more' }}
              </span>
              {{ showErrorDetails ? '隐藏详情' : '查看详情' }}
            </button>

            <div v-if="showErrorDetails" class="error-details">
              <div class="detail-item">
                <span class="detail-label">错误信息:</span>
                <pre class="detail-value">{{ error.message }}</pre>
              </div>
              <div class="detail-item">
                <span class="detail-label">生命周期:</span>
                <span class="detail-value">{{ errorInfo }}</span>
              </div>
              <div v-if="error.stack" class="detail-item">
                <span class="detail-label">堆栈:</span>
                <pre class="detail-value stack-trace">{{ error.stack }}</pre>
              </div>
            </div>
          </div>
        </div>

        <div class="error-actions">
          <button class="retry-btn" @click="retry">
            <span class="material-symbols-outlined">refresh</span>
            重试
          </button>
        </div>
      </div>
    </template>
  </div>

  <!-- Render children when no error -->
  <slot v-else />
</template>

<style scoped>
.error-boundary {
  width: 100%;
}

.error-container {
  display: flex;
  flex-direction: column;
  align-items: center;
  padding: 20px;
  background: rgba(239, 68, 68, 0.1);
  border: 1px solid rgba(239, 68, 68, 0.3);
  border-radius: 12px;
  text-align: center;
}

.error-icon {
  width: 48px;
  height: 48px;
  display: flex;
  align-items: center;
  justify-content: center;
  background: rgba(239, 68, 68, 0.2);
  border-radius: 50%;
  margin-bottom: 12px;
}

.error-icon .material-symbols-outlined {
  font-size: 28px;
  color: #ef4444;
}

.error-content {
  max-width: 100%;
}

.error-title {
  margin: 0 0 8px 0;
  font-size: 1rem;
  font-weight: 600;
  color: #ef4444;
}

.error-message {
  margin: 0;
  font-size: 0.875rem;
  color: var(--c-text-muted);
  word-break: break-word;
}

.error-details-section {
  margin-top: 12px;
  text-align: left;
}

.details-toggle {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 4px 8px;
  background: transparent;
  border: none;
  color: var(--c-text-muted);
  font-size: 0.75rem;
  cursor: pointer;
  border-radius: 4px;
  transition: all 0.2s;
}

.details-toggle:hover {
  background: rgba(0, 0, 0, 0.1);
  color: var(--c-text-main);
}

.details-toggle .material-symbols-outlined {
  font-size: 16px;
}

.error-details {
  margin-top: 8px;
  padding: 12px;
  background: rgba(0, 0, 0, 0.2);
  border-radius: 8px;
  font-size: 0.75rem;
}

.detail-item {
  margin-bottom: 8px;
}

.detail-item:last-child {
  margin-bottom: 0;
}

.detail-label {
  display: block;
  font-weight: 500;
  color: var(--c-text-muted);
  margin-bottom: 2px;
}

.detail-value {
  margin: 0;
  padding: 4px 8px;
  background: rgba(0, 0, 0, 0.2);
  border-radius: 4px;
  font-family: 'Fira Code', 'Consolas', monospace;
  font-size: 0.7rem;
  color: var(--c-text-main);
  white-space: pre-wrap;
  word-break: break-all;
}

.stack-trace {
  max-height: 150px;
  overflow: auto;
}

.error-actions {
  margin-top: 16px;
}

.retry-btn {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 8px 16px;
  background: var(--c-primary);
  border: none;
  border-radius: 8px;
  color: white;
  font-size: 0.875rem;
  font-weight: 500;
  cursor: pointer;
  transition: all 0.2s;
}

.retry-btn:hover {
  background: var(--c-primary-hover, var(--c-primary));
  transform: translateY(-1px);
}

.retry-btn .material-symbols-outlined {
  font-size: 18px;
}

/* Light theme */
[data-theme="light"] .error-container {
  background: rgba(239, 68, 68, 0.08);
}

[data-theme="light"] .error-icon {
  background: rgba(239, 68, 68, 0.15);
}

[data-theme="light"] .error-details {
  background: rgba(0, 0, 0, 0.05);
}

[data-theme="light"] .detail-value {
  background: rgba(0, 0, 0, 0.05);
}

[data-theme="light"] .details-toggle:hover {
  background: rgba(0, 0, 0, 0.05);
}
</style>
