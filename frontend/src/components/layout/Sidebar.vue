<script setup lang="ts">
import { inject, computed, type Ref } from 'vue'
import { useRoute } from 'vue-router'
import { useLayoutStore } from '@/stores/pdfChatLayout'

const sidebarCollapsed = inject<Ref<boolean>>('sidebarCollapsed')
const route = useRoute()
const pdfLayout = useLayoutStore()

const navItems = computed(() => [
  { name: 'Dashboard', icon: 'dashboard', route: '/' },
  { name: 'Library', icon: 'library_books', route: '/library' },
  { name: 'PDF Reader', icon: 'picture_as_pdf', route: pdfLayout.lastSessionId ? `/pdf-reader/${pdfLayout.lastSessionId}` : '/pdf-reader' },
  { name: 'Assistants', icon: 'assistant', route: '/assistants', tooltip: 'Assistants — 带记忆的持久对话角色' },
  { name: 'Agents', icon: 'smart_toy', route: '/agents' },
  { name: 'MCP', icon: 'extension', route: '/mcp' },
  { name: 'Skills', icon: 'psychology', route: '/skills', tooltip: 'Skills — 可分享的行为配置模板' },
  { name: 'Knowledge', icon: 'menu_book', route: '/knowledge' },
  { name: 'Scheduler', icon: 'schedule', route: '/scheduler' },
  { name: 'Settings', icon: 'settings', route: '/settings' },
])

function isActive(path: string): boolean {
  if (path === '/') return route.path === '/'
  // PDF reader 路径包含动态 sessionId，用基础路径匹配
  if (path.startsWith('/pdf-reader')) return route.path.startsWith('/pdf-reader')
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
      :title="item.tooltip || (sidebarCollapsed ? item.name : '')"
    >
      <span class="material-symbols-outlined">{{ item.icon }}</span>
      <span class="nav-label">{{ item.name }}</span>
    </router-link>
  </aside>
</template>
