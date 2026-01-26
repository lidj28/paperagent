<script setup lang="ts">
import { computed } from 'vue'
import { useRoute, RouterLink } from 'vue-router'
import { Icon } from '@iconify/vue'
import { useUIStore } from '@/stores/ui'

const route = useRoute()
const uiStore = useUIStore()

interface NavItem {
  name: string
  path: string
  icon: string
  label: string
  badge?: number
}

const navItems: NavItem[] = [
  { name: 'dashboard', path: '/', icon: 'lucide:layout-dashboard', label: '仪表盘' },
  { name: 'papers', path: '/papers', icon: 'lucide:file-stack', label: '论文库' },
  { name: 'lectures', path: '/lectures', icon: 'lucide:book-open', label: '精讲' },
  { name: 'pdf-chat', path: '/pdf-chat', icon: 'lucide:message-circle', label: 'PDF问答' },
  { name: 'knowledge', path: '/knowledge', icon: 'lucide:brain', label: '知识库' },
  { name: 'reports', path: '/reports', icon: 'lucide:file-text', label: '报告' },
  { name: 'agents', path: '/agents', icon: 'lucide:bot', label: 'Agent' },
  { name: 'monitor', path: '/monitor', icon: 'lucide:activity', label: '监控' }
]

const secondaryNavItems: NavItem[] = [
  { name: 'crawler', path: '/crawler', icon: 'lucide:cloud-download', label: '爬虫' },
  { name: 'settings', path: '/settings', icon: 'lucide:settings', label: '设置' }
]

const sidebarClass = computed(() => ({
  'w-56': !uiStore.sidebarCollapsed,
  'w-[68px]': uiStore.sidebarCollapsed,
  'translate-x-0': uiStore.sidebarMobileOpen,
  '-translate-x-full md:translate-x-0': !uiStore.sidebarMobileOpen
}))

function isActive(name: string): boolean {
  return route.name === name || (route.meta.parent === name)
}
</script>

<template>
  <aside
    class="fixed h-full bg-slate-900 flex flex-col z-30 transition-all duration-300 shadow-xl"
    :class="sidebarClass"
  >
    <!-- Logo -->
    <div class="h-16 flex items-center px-4">
      <RouterLink to="/" class="flex items-center gap-3" :class="{ 'justify-center w-full': uiStore.sidebarCollapsed }">
        <div class="w-10 h-10 bg-gradient-to-br from-blue-500 to-purple-600 rounded-xl flex items-center justify-center flex-shrink-0 shadow-lg shadow-blue-500/25">
          <Icon icon="lucide:sparkles" class="w-5 h-5 text-white" />
        </div>
        <div v-if="!uiStore.sidebarCollapsed" class="flex flex-col">
          <span class="text-base font-bold text-white tracking-tight">PaperAgent</span>
          <span class="text-[10px] text-slate-400 -mt-0.5">AI 论文助手</span>
        </div>
      </RouterLink>
    </div>

    <!-- Navigation -->
    <nav class="flex-1 px-3 py-4 space-y-1 overflow-y-auto">
      <div v-if="!uiStore.sidebarCollapsed" class="px-3 mb-2 text-[10px] font-semibold text-slate-500 uppercase tracking-wider">
        主要功能
      </div>
      <RouterLink
        v-for="item in navItems"
        :key="item.name"
        :to="item.path"
        class="group flex items-center gap-3 px-3 py-2.5 rounded-xl text-slate-400 hover:text-white hover:bg-slate-800/80 transition-all duration-200"
        :class="{
          'bg-gradient-to-r from-blue-600/90 to-blue-500/90 text-white shadow-lg shadow-blue-500/20': isActive(item.name),
          'justify-center': uiStore.sidebarCollapsed
        }"
        :title="uiStore.sidebarCollapsed ? item.label : ''"
      >
        <Icon
          :icon="item.icon"
          class="w-5 h-5 flex-shrink-0 transition-transform group-hover:scale-110"
          :class="{ 'text-white': isActive(item.name) }"
        />
        <span v-if="!uiStore.sidebarCollapsed" class="text-sm font-medium">{{ item.label }}</span>
        <span
          v-if="item.badge && !uiStore.sidebarCollapsed"
          class="ml-auto px-2 py-0.5 text-xs font-medium bg-red-500 text-white rounded-full"
        >
          {{ item.badge }}
        </span>
      </RouterLink>

      <!-- Divider -->
      <div class="pt-4 mt-4 border-t border-slate-700/50">
        <div v-if="!uiStore.sidebarCollapsed" class="px-3 mb-2 text-[10px] font-semibold text-slate-500 uppercase tracking-wider">
          系统
        </div>
        <RouterLink
          v-for="item in secondaryNavItems"
          :key="item.name"
          :to="item.path"
          class="group flex items-center gap-3 px-3 py-2.5 rounded-xl text-slate-400 hover:text-white hover:bg-slate-800/80 transition-all duration-200"
          :class="{
            'bg-gradient-to-r from-blue-600/90 to-blue-500/90 text-white shadow-lg shadow-blue-500/20': isActive(item.name),
            'justify-center': uiStore.sidebarCollapsed
          }"
          :title="uiStore.sidebarCollapsed ? item.label : ''"
        >
          <Icon
            :icon="item.icon"
            class="w-5 h-5 flex-shrink-0 transition-transform group-hover:scale-110"
            :class="{ 'text-white': isActive(item.name) }"
          />
          <span v-if="!uiStore.sidebarCollapsed" class="text-sm font-medium">{{ item.label }}</span>
        </RouterLink>
      </div>
    </nav>

    <!-- Bottom Section -->
    <div class="p-3 border-t border-slate-700/50">
      <!-- Status -->
      <div
        v-if="!uiStore.sidebarCollapsed"
        class="mb-3 px-3 py-2.5 bg-slate-800/50 rounded-xl"
      >
        <div class="flex items-center justify-between">
          <div class="flex items-center gap-2">
            <span class="w-2 h-2 bg-green-500 rounded-full animate-pulse"></span>
            <span class="text-xs text-slate-400">系统运行中</span>
          </div>
          <Icon icon="lucide:check-circle" class="w-4 h-4 text-green-500" />
        </div>
      </div>
      <div v-else class="mb-3 flex justify-center">
        <span class="w-2.5 h-2.5 bg-green-500 rounded-full animate-pulse"></span>
      </div>

      <!-- Collapse Toggle -->
      <button
        class="w-full flex items-center justify-center gap-2 px-3 py-2 text-slate-400 hover:text-white hover:bg-slate-800 rounded-xl transition-all duration-200"
        :title="uiStore.sidebarCollapsed ? '展开侧边栏' : '收起侧边栏'"
        @click="uiStore.toggleSidebar"
      >
        <Icon
          :icon="uiStore.sidebarCollapsed ? 'lucide:panel-left-open' : 'lucide:panel-left-close'"
          class="w-5 h-5"
        />
        <span v-if="!uiStore.sidebarCollapsed" class="text-sm">收起</span>
      </button>
    </div>
  </aside>
</template>
