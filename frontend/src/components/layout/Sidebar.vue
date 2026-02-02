<script setup lang="ts">
import { inject, type Ref } from 'vue'
import { useRoute } from 'vue-router'

const sidebarCollapsed = inject<Ref<boolean>>('sidebarCollapsed')
const route = useRoute()

const navItems = [
  { name: 'Dashboard', icon: 'dashboard', route: '/' },
  { name: 'Library', icon: 'library_books', route: '/library' },
  { name: 'PDF Reader', icon: 'picture_as_pdf', route: '/pdf-reader' },
  { name: 'Agents', icon: 'smart_toy', route: '/agents' },
  { name: 'MCP', icon: 'extension', route: '/mcp' },
  { name: 'Skills', icon: 'psychology', route: '/skills' },
  { name: 'Knowledge', icon: 'menu_book', route: '/knowledge' },
  { name: 'Scheduler', icon: 'schedule', route: '/scheduler' },
  { name: 'Settings', icon: 'settings', route: '/settings' },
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
      :key="item.name"
      :to="item.route"
      class="nav-btn"
      :class="{ active: isActive(item.route) }"
      :title="sidebarCollapsed ? item.name : ''"
    >
      <span class="material-symbols-outlined">{{ item.icon }}</span>
      <span class="nav-label">{{ item.name }}</span>
    </router-link>
  </aside>
</template>
