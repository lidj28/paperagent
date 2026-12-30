<script setup lang="ts">
/**
 * ModelSelector - Enhanced model selection dropdown
 *
 * Features:
 * - Search filtering
 * - Recent models tracking (localStorage)
 * - Capability badges (Vision, Tools, context length)
 * - Provider grouping with model counts
 * - Keyboard navigation
 */
import { ref, computed, onMounted, onUnmounted, watch, nextTick } from 'vue'
import { useProvidersStore } from '@/stores/providers'
import type { LLMModel, LLMProvider } from '@/types/llm'

const props = withDefaults(
  defineProps<{
    showProviderName?: boolean
    compact?: boolean
  }>(),
  {
    showProviderName: true,
    compact: false,
  }
)

const emit = defineEmits<{
  change: [providerId: string, modelId: string]
}>()

const RECENT_KEY = 'pdfchat_recent_models'
const MAX_RECENT = 5

const store = useProvidersStore()
const isOpen = ref(false)
const dropdownRef = ref<HTMLElement | null>(null)
const searchQuery = ref('')
const searchInputRef = ref<HTMLInputElement | null>(null)

// Recent models: array of { providerId, modelId }
const recentModels = ref<Array<{ providerId: string; modelId: string }>>([])

onMounted(() => {
  store.initialize()
  document.addEventListener('click', handleClickOutside)
  loadRecent()
})

onUnmounted(() => {
  document.removeEventListener('click', handleClickOutside)
})

function handleClickOutside(e: MouseEvent) {
  if (dropdownRef.value && !dropdownRef.value.contains(e.target as Node)) {
    isOpen.value = false
  }
}

// Focus search input when dropdown opens
watch(isOpen, (open) => {
  if (open) {
    searchQuery.value = ''
    nextTick(() => searchInputRef.value?.focus())
  }
})

// ── Recent Models ────────────────────────────────────────────────────────────
function loadRecent() {
  try {
    const stored = localStorage.getItem(RECENT_KEY)
    if (stored) recentModels.value = JSON.parse(stored)
  } catch { /* ignore */ }
}

function addRecent(providerId: string, modelId: string) {
  recentModels.value = [
    { providerId, modelId },
    ...recentModels.value.filter(
      (r) => !(r.providerId === providerId && r.modelId === modelId)
    ),
  ].slice(0, MAX_RECENT)
  localStorage.setItem(RECENT_KEY, JSON.stringify(recentModels.value))
}

// ── Computed ─────────────────────────────────────────────────────────────────
const displayText = computed(() => {
  if (!store.currentModel || !store.currentProvider) {
    return 'Select Model'
  }
  if (props.showProviderName) {
    return `${store.currentProvider.name} / ${store.currentModel.name}`
  }
  return store.currentModel.name
})

const hasEnabledProviders = computed(() => store.enabledProviders.length > 0)

// Filter providers/models by search
const filteredProviders = computed(() => {
  const q = searchQuery.value.toLowerCase().trim()
  if (!q) return store.enabledProviders

  return store.enabledProviders
    .map((provider) => ({
      ...provider,
      models: provider.models.filter(
        (m) =>
          m.name.toLowerCase().includes(q) ||
          m.id.toLowerCase().includes(q) ||
          provider.name.toLowerCase().includes(q)
      ),
    }))
    .filter((p) => p.models.length > 0)
})

// Resolved recent models (only valid ones)
const resolvedRecent = computed(() => {
  if (searchQuery.value.trim()) return [] // hide recent when searching
  const results: Array<{ provider: LLMProvider; model: LLMModel }> = []
  for (const r of recentModels.value) {
    const provider = store.enabledProviders.find((p) => p.id === r.providerId)
    if (!provider) continue
    const model = provider.models.find((m) => m.id === r.modelId)
    if (!model) continue
    // Skip if it's the currently active model
    if (
      store.activeModel?.providerId === r.providerId &&
      store.activeModel?.modelId === r.modelId
    )
      continue
    results.push({ provider, model })
  }
  return results.slice(0, 3)
})

// ── Actions ──────────────────────────────────────────────────────────────────
async function selectModel(providerId: string, modelId: string) {
  if (!await store.setActiveModel(providerId, modelId)) return
  addRecent(providerId, modelId)
  emit('change', providerId, modelId)
  isOpen.value = false
}

function getProviderIcon(type: string): string {
  const icons: Record<string, string> = {
    openai: 'auto_awesome',
    anthropic: 'psychology',
    google: 'token',
    deepseek: 'explore',
    ollama: 'computer',
    siliconflow: 'memory',
    openrouter: 'hub',
    newapi: 'settings_ethernet',
    custom: 'settings',
  }
  return icons[type] || 'smart_toy'
}

function formatContextLength(len: number): string {
  if (len >= 1000000) return `${(len / 1000000).toFixed(0)}M`
  if (len >= 1000) return `${(len / 1000).toFixed(0)}K`
  return `${len}`
}
</script>

<template>
  <div ref="dropdownRef" class="model-selector" :class="{ compact, open: isOpen }">
    <button class="selector-trigger" @click="isOpen = !isOpen">
      <span class="material-symbols-outlined icon">smart_toy</span>
      <span class="model-name">{{ displayText }}</span>
      <span class="material-symbols-outlined arrow">
        {{ isOpen ? 'expand_less' : 'expand_more' }}
      </span>
    </button>

    <Transition name="dropdown">
      <div v-if="isOpen" class="selector-dropdown">
        <!-- Search -->
        <div class="search-box">
          <span class="material-symbols-outlined search-icon">search</span>
          <input
            ref="searchInputRef"
            v-model="searchQuery"
            type="text"
            placeholder="Search models..."
            class="search-input"
            @keydown.esc="isOpen = false"
          />
        </div>

        <div class="dropdown-body">
          <template v-if="hasEnabledProviders">
            <!-- Recent Models -->
            <div v-if="resolvedRecent.length > 0" class="recent-section">
              <div class="section-header">
                <span class="material-symbols-outlined">history</span>
                <span>Recent</span>
              </div>
              <button
                v-for="r in resolvedRecent"
                :key="`${r.provider.id}-${r.model.id}`"
                class="model-option recent"
                @click="selectModel(r.provider.id, r.model.id)"
              >
                <span class="model-option-name">{{ r.model.name }}</span>
                <span class="provider-tag">{{ r.provider.name }}</span>
              </button>
            </div>

            <!-- Provider Groups -->
            <div
              v-for="provider in filteredProviders"
              :key="provider.id"
              class="provider-group"
            >
              <div class="provider-header">
                <span class="material-symbols-outlined">{{ getProviderIcon(provider.type) }}</span>
                <span>{{ provider.name }}</span>
                <span class="model-count">{{ provider.models.length }}</span>
              </div>
              <button
                v-for="model in provider.models"
                :key="model.id"
                class="model-option"
                :class="{
                  active:
                    store.activeModel?.modelId === model.id &&
                    store.activeModel?.providerId === provider.id,
                }"
                @click="selectModel(provider.id, model.id)"
              >
                <span class="model-option-name">{{ model.name }}</span>
                <div class="model-badges">
                  <span v-if="model.capabilities.vision" class="badge vision">Vision</span>
                  <span v-if="model.contextLength" class="badge ctx">
                    {{ formatContextLength(model.contextLength) }}
                  </span>
                </div>
              </button>
            </div>

            <!-- No Results -->
            <div v-if="filteredProviders.length === 0 && searchQuery" class="no-results">
              <span class="material-symbols-outlined">search_off</span>
              <span>No models match "{{ searchQuery }}"</span>
            </div>
          </template>

          <!-- No Providers -->
          <div v-else class="no-providers">
            <span class="material-symbols-outlined">warning</span>
            <span>No providers configured</span>
            <RouterLink to="/settings" class="setup-link">Go to Settings</RouterLink>
          </div>
        </div>

        <!-- Footer -->
        <div class="dropdown-footer">
          <RouterLink to="/settings" class="footer-link">
            <span class="material-symbols-outlined">settings</span>
            Manage Providers
          </RouterLink>
        </div>
      </div>
    </Transition>
  </div>
</template>

<style scoped>
.model-selector {
  position: relative;
  min-width: 0;
}

.selector-trigger {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 6px 12px;
  background: var(--bg-main);
  border: var(--border-base);
  color: var(--c-text-main);
  font-size: 0.85rem;
  cursor: pointer;
  transition: all 0.2s ease;
  min-width: 200px;
}

.model-selector.compact .selector-trigger {
  min-width: 80px;
  padding: 4px 10px;
  font-size: 0.8rem;
}

.selector-trigger:hover {
  border-color: var(--c-primary-dim);
}

.model-selector.open .selector-trigger {
  border-color: var(--c-primary);
}

.selector-trigger .icon {
  font-size: 18px;
  color: var(--c-primary);
}

.model-name {
  flex: 1;
  text-align: left;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.arrow {
  font-size: 18px;
  color: var(--c-text-muted);
}

/* Dropdown */
.selector-dropdown {
  position: absolute;
  top: calc(100% + 4px);
  left: 0;
  right: auto;
  min-width: 320px;
  max-width: 400px;
  background: var(--bg-dropdown);
  border: var(--border-accent);
  z-index: 9999;
  box-shadow: 0 8px 32px rgba(0, 0, 0, 0.3);
  display: flex;
  flex-direction: column;
  overflow: hidden;
}

/* Dropdown transition */
.dropdown-enter-active,
.dropdown-leave-active {
  transition: all 0.15s ease;
}

.dropdown-enter-from,
.dropdown-leave-to {
  opacity: 0;
  transform: translateY(-4px);
}

/* Search */
.search-box {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 8px 12px;
  border-bottom: var(--border-base);
}

.search-icon {
  font-size: 18px;
  color: var(--c-text-muted);
}

.search-input {
  flex: 1;
  background: transparent;
  border: none;
  outline: none;
  color: var(--c-text-main);
  font-size: 0.85rem;
  font-family: inherit;
}

.search-input::placeholder {
  color: var(--c-text-muted);
  opacity: 0.6;
}

/* Scrollable body */
.dropdown-body {
  max-height: 360px;
  overflow-y: auto;
}

/* Recent section */
.recent-section {
  padding: 4px 0;
  border-bottom: var(--border-base);
}

.section-header {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 6px 12px;
  font-size: 0.7rem;
  color: var(--c-text-muted);
  text-transform: uppercase;
  letter-spacing: 0.05em;
}

.section-header .material-symbols-outlined {
  font-size: 14px;
}

.model-option.recent {
  padding-left: 32px;
}

.provider-tag {
  font-size: 0.65rem;
  color: var(--c-text-muted);
  background: rgba(255, 255, 255, 0.05);
  padding: 1px 6px;
  border-radius: 3px;
}

/* Provider groups */
.provider-group {
  padding: 4px 0;
  border-bottom: var(--border-base);
}

.provider-group:last-child {
  border-bottom: none;
}

.provider-header {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 6px 12px;
  font-size: 0.75rem;
  color: var(--c-text-muted);
  text-transform: uppercase;
  letter-spacing: 0.05em;
}

.provider-header .material-symbols-outlined {
  font-size: 16px;
}

.model-count {
  margin-left: auto;
  font-size: 0.65rem;
  color: var(--c-text-muted);
  opacity: 0.5;
}

.model-option {
  display: flex;
  align-items: center;
  justify-content: space-between;
  width: 100%;
  padding: 8px 12px 8px 36px;
  background: transparent;
  border: none;
  color: var(--c-text-main);
  font-size: 0.85rem;
  text-align: left;
  cursor: pointer;
  transition: background 0.12s ease;
  gap: 8px;
}

.model-option:hover {
  background: var(--c-primary-dim);
}

.model-option.active {
  background: var(--c-primary-dim);
  color: var(--c-primary);
}

.model-option-name {
  flex: 1;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.model-badges {
  display: flex;
  gap: 4px;
  flex-shrink: 0;
}

.badge {
  padding: 1px 5px;
  font-size: 0.6rem;
  text-transform: uppercase;
  letter-spacing: 0.03em;
  border-radius: 3px;
}

.badge.vision {
  background: rgba(139, 92, 246, 0.15);
  color: #a78bfa;
}

.badge.ctx {
  background: rgba(255, 255, 255, 0.06);
  color: var(--c-text-muted);
}

/* No results */
.no-results {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 20px 16px;
  color: var(--c-text-muted);
  font-size: 0.85rem;
}

.no-results .material-symbols-outlined {
  font-size: 20px;
  opacity: 0.5;
}

/* No Providers */
.no-providers {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 8px;
  padding: 24px;
  color: var(--c-text-muted);
  text-align: center;
}

.no-providers .material-symbols-outlined {
  font-size: 32px;
  color: var(--c-alert);
}

.setup-link {
  color: var(--c-primary);
  font-size: 0.85rem;
  text-decoration: none;
}

.setup-link:hover {
  text-decoration: underline;
}

/* Footer */
.dropdown-footer {
  border-top: var(--border-base);
  padding: 6px 12px;
}

.footer-link {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 0.75rem;
  color: var(--c-text-muted);
  text-decoration: none;
  padding: 4px 0;
  transition: color 0.12s ease;
}

.footer-link:hover {
  color: var(--c-primary);
}

.footer-link .material-symbols-outlined {
  font-size: 14px;
}
</style>
