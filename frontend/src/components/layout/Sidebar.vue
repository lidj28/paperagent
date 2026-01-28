<script setup lang="ts">
import { useRoute } from 'vue-router'

const route = useRoute()

const navItems = [
  { path: '/', icon: 'dashboard', label: 'DASHBOARD' },
  { path: '/library', icon: 'library_books', label: 'LIBRARY' },
  { path: '/pdf-reader', icon: 'picture_as_pdf', label: 'PDF READER' },
  { path: '/agents', icon: 'smart_toy', label: 'AGENTS' },
  { path: '/mcp', icon: 'extension', label: 'MCP' },
  { path: '/skills', icon: 'psychology', label: 'SKILLS' },
  { path: '/scheduler', icon: 'schedule', label: 'SCHEDULER' },
  { path: '/settings', icon: 'settings', label: 'SETTINGS' },
]

function isActive(path: string): boolean {
  if (path === '/') return route.path === '/'
  return route.path.startsWith(path)
}
</script>

<template>
  <aside class="sidebar">
    <router-link
      v-for="item in navItems"
      :key="item.path"
      :to="item.path"
      class="nav-btn"
      :class="{ active: isActive(item.path) }"
      :title="item.label"
    >
      <span class="material-symbols-outlined">{{ item.icon }}</span>
      <span class="nav-label">{{ item.label }}</span>
    </router-link>
  </aside>
</template>
