import { createRouter, createWebHistory } from 'vue-router'

const router = createRouter({
  history: createWebHistory(),
  routes: [
    {
      path: '/',
      name: 'Dashboard',
      component: () => import('@/views/DashboardView.vue'),
    },
    {
      path: '/library',
      name: 'Library',
      component: () => import('@/views/LibraryView.vue'),
    },
    {
      path: '/pdf-reader',
      name: 'PdfReader',
      component: () => import('@/views/PdfReaderView.vue'),
    },
    {
      path: '/pdf-reader/:sessionId',
      name: 'PdfSession',
      component: () => import('@/views/PdfReaderView.vue'),
    },
    {
      path: '/agents',
      name: 'Agents',
      component: () => import('@/views/AgentsView.vue'),
    },
    {
      path: '/mcp',
      name: 'Mcp',
      component: () => import('@/views/McpView.vue'),
    },
    {
      path: '/skills',
      name: 'Skills',
      component: () => import('@/views/SkillsView.vue'),
    },
    {
      path: '/scheduler',
      name: 'Scheduler',
      component: () => import('@/views/SchedulerView.vue'),
    },
    {
      path: '/settings',
      name: 'Settings',
      component: () => import('@/views/SettingsView.vue'),
    },
    {
      path: '/analysis/:paperId',
      name: 'Analysis',
      component: () => import('@/views/AnalysisView.vue'),
    },
    {
      path: '/reader',
      name: 'Reader',
      component: () => import('@/views/ReaderView.vue'),
    },
  ],
})

export default router
