import { createRouter, createWebHistory } from 'vue-router'
import type { RouteRecordRaw } from 'vue-router'

const routes: RouteRecordRaw[] = [
  {
    path: '/',
    name: 'dashboard',
    component: () => import('@/views/DashboardView.vue'),
  },
  {
    path: '/library',
    name: 'library',
    component: () => import('@/views/LibraryView.vue'),
  },
  {
    path: '/reader/:paperId',
    name: 'reader',
    component: () => import('@/views/ReaderView.vue'),
  },
  {
    path: '/analysis/:paperId',
    name: 'analysis',
    component: () => import('@/views/AnalysisView.vue'),
  },
  {
    path: '/pdf-reader',
    name: 'pdfReader',
    component: () => import('@/views/PdfChatView.vue'),
  },
  {
    path: '/pdf-reader/:sessionId',
    name: 'pdfSession',
    component: () => import('@/views/PdfChatView.vue'),
  },
  {
    path: '/assistants',
    name: 'assistants',
    component: () => import('@/views/AssistantsView.vue'),
  },
  {
    path: '/agents',
    name: 'agents',
    component: () => import('@/views/AgentsView.vue'),
  },
  {
    path: '/mcp',
    name: 'mcp',
    component: () => import('@/views/McpView.vue'),
  },
  {
    path: '/skills',
    name: 'skills',
    component: () => import('@/views/SkillsView.vue'),
  },
  {
    path: '/knowledge',
    name: 'knowledge',
    component: () => import('@/views/KnowledgeView.vue'),
  },
  {
    path: '/scheduler',
    name: 'scheduler',
    component: () => import('@/views/SchedulerView.vue'),
  },
  {
    path: '/settings',
    name: 'settings',
    component: () => import('@/views/SettingsView.vue'),
  },
  {
    path: '/test-rendering',
    name: 'testRendering',
    component: () => import('@/views/TestRendering.vue'),
  },
]

const router = createRouter({
  history: createWebHistory(),
  routes,
})

export default router
