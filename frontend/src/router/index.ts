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
    name: 'paperDetail',
    component: () => import('@/views/PaperDetailView.vue'),
  },
  {
    // 深度分析运行中心（三栏）。runId 可选：不带时接上该论文最近一次运行
    path: '/papers/:paperId/run/:runId?',
    name: 'analysisRun',
    component: () => import('@/views/AnalysisRunView.vue'),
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
  { path: '/scheduler', redirect: '/papers?tab=scheduler' },
  { path: '/analysis/:paperId', redirect: to => ({ name: 'paperDetail', params: { paperId: to.params.paperId } }) },
  // 404 catch-all
  { path: '/:pathMatch(.*)*', redirect: '/papers' },
]

const router = createRouter({
  history: createWebHistory(),
  routes,
})

export default router
