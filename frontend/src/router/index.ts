import { createRouter, createWebHistory } from 'vue-router'
import type { RouteRecordRaw } from 'vue-router'

const routes: RouteRecordRaw[] = [
  {
    path: '/',
    redirect: '/papers',
  },
  {
    path: '/papers',
    name: 'papers',
    component: () => import('@/views/PaperWorkspaceView.vue'),
  },
  {
    path: '/papers/:paperId',
    name: 'paperAnalysis',
    component: () => import('@/views/PaperAnalysisView.vue'),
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
    path: '/settings',
    name: 'settings',
    component: () => import('@/views/SettingsView.vue'),
  },
  {
    path: '/test-rendering',
    name: 'testRendering',
    component: () => import('@/views/TestRendering.vue'),
  },
  // Legacy redirects
  { path: '/library', redirect: '/papers' },
  { path: '/pipeline', redirect: '/papers?tab=profiles' },
  { path: '/scheduler', redirect: '/papers?tab=scheduler' },
  { path: '/analysis/:paperId', redirect: to => ({ name: 'paperAnalysis', params: { paperId: to.params.paperId } }) },
  // 404 catch-all
  { path: '/:pathMatch(.*)*', redirect: '/papers' },
]

const router = createRouter({
  history: createWebHistory(),
  routes,
})

export default router
