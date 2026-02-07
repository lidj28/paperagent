<template>
  <div class="mcp-registry">
    <!-- Search and filters -->
    <div class="registry-header">
      <div class="search-box">
        <span class="material-symbols-outlined">search</span>
        <input
          v-model="searchQuery"
          type="text"
          placeholder="Search servers..."
          class="search-input"
        />
      </div>

      <select v-model="selectedCategory" class="category-select">
        <option :value="null">All categories</option>
        <option v-for="cat in categories" :key="cat.id" :value="cat.id">
          {{ cat.name }} ({{ cat.count }})
        </option>
      </select>

      <label class="checkbox-label">
        <input type="checkbox" v-model="verifiedOnly" />
        <span>Verified only</span>
      </label>
    </div>

    <!-- Loading -->
    <div v-if="loading" class="loading-state">
      <span class="material-symbols-outlined spinning text-cyan">sync</span>
      <p class="text-muted">Loading registry...</p>
    </div>

    <!-- Registry list -->
    <div v-else class="registry-grid">
      <div
        v-for="entry in filteredEntries"
        :key="entry.id"
        class="registry-card"
        :class="{ verified: entry.verified }"
      >
        <div class="card-header">
          <span class="card-icon">{{ entry.icon || '🔧' }}</span>
          <div class="card-title-section">
            <h3 class="card-title">{{ entry.name }}</h3>
            <span v-if="entry.verified" class="badge badge-success">Verified</span>
          </div>
        </div>

        <p class="card-description">{{ entry.description }}</p>

        <div class="card-tags">
          <span
            v-for="tag in entry.tags.slice(0, 4)"
            :key="tag"
            class="tag"
          >
            {{ tag }}
          </span>
        </div>

        <div class="card-footer">
          <span class="badge badge-info">{{ formatCategory(entry.category) }}</span>

          <div class="card-actions">
            <button
              v-if="entry.homepage"
              class="btn-icon"
              @click="openUrl(entry.homepage)"
              title="Open homepage"
            >
              <span class="material-symbols-outlined">open_in_new</span>
            </button>

            <button
              class="btn-cyber btn-sm"
              :class="{ 'btn-installed': isInstalled(entry.id) }"
              :disabled="installing === entry.id || isInstalled(entry.id)"
              @click="handleInstall(entry)"
            >
              <span v-if="installing === entry.id" class="material-symbols-outlined spinning">sync</span>
              <template v-else-if="isInstalled(entry.id)">
                <span class="material-symbols-outlined" style="font-size: 14px">check_circle</span>
                <span>Installed</span>
              </template>
              <span v-else>Install</span>
            </button>
          </div>
        </div>
      </div>
    </div>

    <!-- Empty state -->
    <div v-if="!loading && filteredEntries.length === 0" class="empty-state">
      <span class="material-symbols-outlined">search_off</span>
      <p>No servers found</p>
    </div>

    <!-- Install modal -->
    <Teleport to="body">
      <div v-if="showInstallModal" class="modal-overlay" @click.self="showInstallModal = false">
        <div class="modal-content">
        <div class="modal-header">
          <h2>Install MCP Server</h2>
          <button class="btn-icon" @click="showInstallModal = false">
            <span class="material-symbols-outlined">close</span>
          </button>
        </div>

        <div v-if="installEntry" class="modal-body">
          <div class="install-header">
            <span class="install-icon">{{ installEntry.icon || '🔧' }}</span>
            <div>
              <h3>{{ installEntry.name }}</h3>
              <p class="text-muted">{{ installEntry.description }}</p>
            </div>
          </div>

          <!-- Success message -->
          <div v-if="installSuccess" class="alert alert-success">
            <span class="material-symbols-outlined">check_circle</span>
            {{ installSuccess }}
          </div>

          <!-- Error message -->
          <div v-if="installError" class="alert alert-error">
            <span class="material-symbols-outlined">error</span>
            <div class="alert-content">
              <strong>Installation failed</strong>
              <p>{{ installError }}</p>
            </div>
          </div>

          <!-- Config fields -->
          <div v-if="installEntry.requires_config && !installSuccess" class="config-section">
            <div class="alert alert-info">
              <span class="material-symbols-outlined">info</span>
              This server requires configuration
            </div>

            <div
              v-for="(hint, key) in installEntry.config_hints"
              :key="key"
              class="form-group"
              :class="{ 'has-error': validationErrors[key] }"
            >
              <label>{{ key }}</label>
              <input
                v-model="installConfig.env[key]"
                type="password"
                :placeholder="hint"
                class="form-input"
                @input="delete validationErrors[key]"
              />
              <small v-if="validationErrors[key]" class="field-error">{{ validationErrors[key] }}</small>
              <small v-else class="text-muted">{{ hint }}</small>
            </div>
          </div>

          <!-- Options -->
          <div v-if="!installSuccess" class="install-options">
            <label class="checkbox-label">
              <input type="checkbox" v-model="installConfig.autoStart" />
              <span>Start server after installation</span>
            </label>
          </div>
        </div>

        <div class="modal-footer">
          <button class="btn-ghost" @click="showInstallModal = false">
            {{ installSuccess ? 'Close' : 'Cancel' }}
          </button>
          <button
            v-if="!installSuccess"
            class="btn-cyber"
            :disabled="installing !== null"
            @click="confirmInstall"
          >
            <span v-if="installing" class="material-symbols-outlined spinning">sync</span>
            <span v-else>{{ installEntry?.requires_config ? 'Install' : 'Install & Start' }}</span>
          </button>
        </div>
      </div>
    </div>
    </Teleport>
  </div>
</template>

<script setup lang="ts">
import { ref, computed, onMounted } from 'vue'
import {
  listRegistryEntries,
  listRegistryCategories,
  installFromRegistry,
  startServer,
  type RegistryEntry,
  type RegistryCategory,
} from '@/api/mcp'

// State
const loading = ref(false)
const entries = ref<RegistryEntry[]>([])
const categories = ref<RegistryCategory[]>([])
const searchQuery = ref('')
const selectedCategory = ref<string | null>(null)
const verifiedOnly = ref(false)
const installing = ref<string | null>(null)
const showInstallModal = ref(false)
const installEntry = ref<RegistryEntry | null>(null)
const installConfig = ref({
  env: {} as Record<string, string>,
  autoStart: true,
})

// Error state
const validationErrors = ref<Record<string, string>>({})
const installError = ref<string | null>(null)
const installSuccess = ref<string | null>(null)

// Props
const props = defineProps<{
  installedServers?: string[]
}>()

// Emits
const emit = defineEmits<{
  (e: 'installed', name: string): void
}>()

// Computed
const filteredEntries = computed(() => {
  let result = entries.value

  if (searchQuery.value) {
    const query = searchQuery.value.toLowerCase()
    result = result.filter(e =>
      e.name.toLowerCase().includes(query) ||
      e.description.toLowerCase().includes(query) ||
      e.tags.some(t => t.toLowerCase().includes(query))
    )
  }

  if (selectedCategory.value) {
    result = result.filter(e => e.category === selectedCategory.value)
  }

  if (verifiedOnly.value) {
    result = result.filter(e => e.verified)
  }

  return result
})

// Methods
function formatCategory(category: string): string {
  return category.charAt(0).toUpperCase() + category.slice(1).replace(/_/g, ' ')
}

function isInstalled(entryId: string): boolean {
  return props.installedServers?.includes(entryId) ?? false
}

function openUrl(url: string) {
  window.open(url, '_blank')
}

async function loadData() {
  loading.value = true
  try {
    const [entriesRes, categoriesRes] = await Promise.all([
      listRegistryEntries(),
      listRegistryCategories(),
    ])
    entries.value = entriesRes.entries
    categories.value = categoriesRes.categories
  } catch (err) {
    console.error('Failed to load registry:', err)
  } finally {
    loading.value = false
  }
}

function handleInstall(entry: RegistryEntry) {
  installEntry.value = entry
  installConfig.value = {
    env: {},
    autoStart: !entry.requires_config,
  }
  // Pre-fill env keys
  if (entry.config_hints) {
    for (const key of Object.keys(entry.config_hints)) {
      installConfig.value.env[key] = ''
    }
  }
  // Reset errors
  validationErrors.value = {}
  installError.value = null
  installSuccess.value = null
  showInstallModal.value = true
}

async function confirmInstall() {
  if (!installEntry.value) return

  const entry = installEntry.value

  // Reset errors
  validationErrors.value = {}
  installError.value = null

  // Validate required fields
  if (entry.requires_config) {
    let hasErrors = false
    for (const key of Object.keys(entry.config_hints)) {
      if (!installConfig.value.env[key]) {
        validationErrors.value[key] = `${key} is required`
        hasErrors = true
      }
    }
    if (hasErrors) {
      return
    }
  }

  installing.value = entry.id

  try {
    const result = await installFromRegistry(entry.id, {
      env: installConfig.value.env,
      auto_start: false,
    })

    // Start if requested
    if (installConfig.value.autoStart) {
      try {
        await startServer(result.name)
        installSuccess.value = `${entry.name} installed and started successfully!`
      } catch (startErr) {
        installSuccess.value = `${entry.name} installed but failed to start. Check configuration and try starting manually.`
      }
    } else {
      installSuccess.value = `${entry.name} installed successfully!`
    }

    // Wait a moment to show success, then close
    setTimeout(() => {
      emit('installed', result.name)
      showInstallModal.value = false
    }, 1500)
  } catch (err: unknown) {
    const error = err as { response?: { data?: { detail?: string | { message?: string } } }, message?: string }
    const detail = error.response?.data?.detail
    if (typeof detail === 'object' && detail?.message) {
      installError.value = detail.message
    } else if (typeof detail === 'string') {
      installError.value = detail
    } else if (error.message) {
      installError.value = error.message
    } else {
      installError.value = 'Installation failed. Please check the server logs for details.'
    }
  } finally {
    installing.value = null
  }
}

onMounted(() => {
  loadData()
})
</script>

<style scoped>
.mcp-registry {
  padding: 16px 0;
}

.registry-header {
  display: flex;
  gap: 12px;
  align-items: center;
  margin-bottom: 20px;
  flex-wrap: wrap;
}

.search-box {
  flex: 1;
  min-width: 200px;
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 8px 12px;
  background: var(--bg-panel);
  border: var(--border-base);
}

.search-box .material-symbols-outlined {
  color: var(--c-text-muted);
  font-size: 20px;
}

.search-input {
  flex: 1;
  background: transparent;
  border: none;
  outline: none;
  color: var(--c-text);
  font-size: 14px;
}

.category-select {
  padding: 8px 12px;
  background: var(--bg-panel);
  border: var(--border-base);
  color: var(--c-text);
  font-size: 14px;
  cursor: pointer;
}

.checkbox-label {
  display: flex;
  align-items: center;
  gap: 6px;
  cursor: pointer;
  font-size: 14px;
  color: var(--c-text-muted);
}

.checkbox-label input[type="checkbox"] {
  accent-color: var(--c-primary);
}

.loading-state,
.empty-state {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  padding: 60px 20px;
  text-align: center;
}

.loading-state .material-symbols-outlined,
.empty-state .material-symbols-outlined {
  font-size: 48px;
  margin-bottom: 16px;
  color: var(--c-text-muted);
}

.registry-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(320px, 1fr));
  gap: 16px;
}

.registry-card {
  background: var(--bg-panel);
  border: var(--border-base);
  padding: 16px;
  display: flex;
  flex-direction: column;
  gap: 12px;
  transition: border-color 0.2s;
}

.registry-card:hover {
  border-color: var(--c-primary);
}

.registry-card.verified {
  border-color: var(--c-success);
}

.card-header {
  display: flex;
  gap: 12px;
  align-items: flex-start;
}

.card-icon {
  font-size: 28px;
  line-height: 1;
}

.card-title-section {
  flex: 1;
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}

.card-title {
  margin: 0;
  font-size: 16px;
  font-weight: 600;
}

.card-description {
  margin: 0;
  font-size: 13px;
  color: var(--c-text-muted);
  line-height: 1.5;
  flex: 1;
}

.card-tags {
  display: flex;
  flex-wrap: wrap;
  gap: 4px;
}

.tag {
  padding: 2px 8px;
  background: var(--c-primary-dim);
  font-size: 11px;
  color: var(--c-text-muted);
}

.card-footer {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-top: auto;
  padding-top: 8px;
  border-top: var(--border-base);
}

.card-actions {
  display: flex;
  gap: 8px;
  align-items: center;
}

.badge {
  padding: 2px 8px;
  font-size: 11px;
  font-weight: 500;
  text-transform: uppercase;
}

.badge-success {
  background: var(--c-success);
  color: var(--bg-base);
}

.badge-info {
  background: var(--c-primary-dim);
  color: var(--c-primary);
}

.btn-icon {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 32px;
  height: 32px;
  background: transparent;
  border: var(--border-base);
  color: var(--c-text-muted);
  cursor: pointer;
  transition: all 0.2s;
}

.btn-icon:hover {
  background: var(--c-primary-dim);
  color: var(--c-primary);
  border-color: var(--c-primary);
}

.btn-sm {
  padding: 6px 12px;
  font-size: 12px;
}

.btn-installed {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  background: var(--c-success) !important;
  border-color: var(--c-success) !important;
  color: var(--bg-base) !important;
  opacity: 0.85;
  cursor: default;
}

/* Modal */
.modal-overlay {
  position: fixed;
  top: 0;
  left: 0;
  right: 0;
  bottom: 0;
  background: rgba(0, 0, 0, 0.7);
  display: flex;
  align-items: center;
  justify-content: center;
  z-index: 1000;
  padding: 20px;
}

:global([data-theme="light"]) .modal-overlay {
  background: transparent;
}

.modal-content {
  background: var(--bg-panel);
  border: var(--border-base);
  width: 500px;
  max-width: 100%;
  max-height: calc(100vh - 40px);
  overflow-y: auto;
  margin: auto;
}

:global([data-theme="light"]) .modal-content {
  background: #ffffff;
  border: 1px solid #e5e7eb;
  box-shadow: 0 10px 40px rgba(0, 0, 0, 0.15), 0 2px 10px rgba(0, 0, 0, 0.1);
}

.modal-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 16px;
  border-bottom: var(--border-base);
}

.modal-header h2 {
  margin: 0;
  font-size: 18px;
}

.modal-body {
  padding: 16px;
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.modal-footer {
  display: flex;
  justify-content: flex-end;
  gap: 8px;
  padding: 16px;
  border-top: var(--border-base);
}

.install-header {
  display: flex;
  gap: 12px;
  align-items: flex-start;
}

.install-icon {
  font-size: 32px;
}

.install-header h3 {
  margin: 0 0 4px 0;
}

.config-section {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.alert {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 12px;
}

.alert-info {
  background: var(--c-primary-dim);
  border: 1px solid var(--c-primary);
  color: var(--c-primary);
}

.alert-error {
  background: rgba(231, 76, 60, 0.1);
  border: 1px solid var(--c-error, #e74c3c);
  color: var(--c-error, #e74c3c);
}

.alert-success {
  background: rgba(46, 204, 113, 0.1);
  border: 1px solid var(--c-success);
  color: var(--c-success);
}

.alert-content {
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.alert-content strong {
  font-size: 13px;
}

.alert-content p {
  margin: 0;
  font-size: 12px;
  opacity: 0.85;
  word-break: break-word;
}

.alert .material-symbols-outlined {
  font-size: 20px;
}

.form-group {
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.form-group label {
  font-size: 12px;
  font-weight: 500;
  text-transform: uppercase;
  color: var(--c-text-muted);
}

.form-input {
  padding: 8px 12px;
  background: var(--bg-base);
  border: var(--border-base);
  color: var(--c-text);
  font-size: 14px;
}

.form-input:focus {
  outline: none;
  border-color: var(--c-primary);
}

.form-group.has-error .form-input {
  border-color: var(--c-error, #e74c3c);
}

.field-error {
  color: var(--c-error, #e74c3c);
  font-size: 12px;
}

.install-options {
  padding-top: 8px;
}

.spinning {
  animation: spin 1s linear infinite;
}

@keyframes spin {
  from { transform: rotate(0deg); }
  to { transform: rotate(360deg); }
}
</style>
