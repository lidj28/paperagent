<script setup lang="ts">
import { useTheme } from '@/composables/useTheme'

defineProps<{
  collapsed?: boolean
  sidebarWidth?: number
}>()

const emit = defineEmits<{
  toggleSidebar: []
}>()

const { isDark, toggleTheme } = useTheme()
</script>

<template>
  <header class="top-bar">
    <div class="top-bar-left">
      <!-- Toggle area fixed at 48px -->
      <div class="toggle-area">
        <button class="toggle-btn" @click="emit('toggleSidebar')" title="Toggle Sidebar">
          <span class="material-symbols-outlined">{{ collapsed ? 'menu' : 'menu_open' }}</span>
        </button>
      </div>

      <span class="material-symbols-outlined text-cyan" style="font-size: 22px;">menu_book</span>
      <span class="brand-name">PAPER_AGENT</span>
    </div>

    <div class="top-bar-right">
      <!-- Search -->
      <div v-if="!$route.path.startsWith('/papers')" class="search-wrapper">
        <span class="material-symbols-outlined search-icon">search</span>
        <input type="text" class="search-input" placeholder="SEARCH..." />
      </div>

      <!-- Theme Toggle -->
      <button class="theme-switch" @click="toggleTheme">
        <span class="material-symbols-outlined">
          {{ isDark ? 'light_mode' : 'dark_mode' }}
        </span>
      </button>
    </div>
  </header>
</template>

<style scoped>
.top-bar-left {
  display: flex;
  align-items: center;
  gap: 12px;
}

.top-bar-right {
  display: flex;
  align-items: center;
  gap: 12px;
}

.toggle-area {
  width: 48px;
  display: flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
}

.toggle-btn {
  background: transparent;
  border: none;
  color: var(--c-text-muted);
  cursor: pointer;
  padding: 6px;
  border-radius: 4px;
  display: flex;
  align-items: center;
  justify-content: center;
  transition: all 0.2s;
}

.toggle-btn:hover {
  color: var(--c-primary);
  background: var(--c-primary-dim);
}

.toggle-btn .material-symbols-outlined {
  font-size: 20px;
}

.brand-name {
  font-family: var(--font-head);
  font-weight: 700;
  font-size: 1rem;
}

.search-wrapper {
  position: relative;
  width: 200px;
}

.search-icon {
  position: absolute;
  left: 10px;
  top: 50%;
  transform: translateY(-50%);
  color: var(--c-text-muted);
  font-size: 18px;
}

.search-wrapper .search-input {
  padding: 6px 12px 6px 34px;
  font-size: 0.8rem;
  height: 32px;
}
</style>
