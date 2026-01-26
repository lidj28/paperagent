import { createRouter, createWebHistory } from 'vue-router'
import type { RouteRecordRaw } from 'vue-router'

const routes: RouteRecordRaw[] = [
  {
    path: '/',
    name: 'dashboard',
    component: () => import('@/views/DashboardView.vue'),
    meta: { title: '仪表盘', icon: 'dashboard' }
  },
  {
    path: '/papers',
    name: 'papers',
    component: () => import('@/views/PapersView.vue'),
    meta: { title: '论文库', icon: 'papers' }
  },
  {
    path: '/papers/:id',
    name: 'paper-detail',
    component: () => import('@/views/PaperDetailView.vue'),
    meta: { title: '论文详情', parent: 'papers' }
  },
  {
    path: '/lectures',
    name: 'lectures',
    component: () => import('@/views/LectureView.vue'),
    meta: { title: '论文精讲', icon: 'lectures' }
  },
  {
    path: '/lectures/:id',
    name: 'lecture-detail',
    component: () => import('@/views/LectureDetailView.vue'),
    meta: { title: '精讲详情', parent: 'lectures' }
  },
  {
    path: '/pdf-chat',
    name: 'pdf-chat',
    component: () => import('@/views/PDFChatView.vue'),
    meta: { title: 'PDF问答', icon: 'chat' }
  },
  {
    path: '/knowledge',
    name: 'knowledge',
    component: () => import('@/views/KnowledgeView.vue'),
    meta: { title: '知识库', icon: 'knowledge' }
  },
  {
    path: '/reports',
    name: 'reports',
    component: () => import('@/views/ReportsView.vue'),
    meta: { title: '报告', icon: 'reports' }
  },
  {
    path: '/agents',
    name: 'agents',
    component: () => import('@/views/AgentsView.vue'),
    meta: { title: 'Agent状态', icon: 'agents' }
  },
  {
    path: '/monitor',
    name: 'monitor',
    component: () => import('@/views/MonitorView.vue'),
    meta: { title: '监控中心', icon: 'monitor' }
  },
  {
    path: '/crawler',
    name: 'crawler',
    component: () => import('@/views/CrawlerView.vue'),
    meta: { title: '爬虫管理', icon: 'crawler' }
  },
  {
    path: '/settings',
    name: 'settings',
    component: () => import('@/views/SettingsView.vue'),
    meta: { title: '设置', icon: 'settings' }
  }
]

const router = createRouter({
  history: createWebHistory('/app/'),
  routes
})

router.beforeEach((to, _from, next) => {
  document.title = `${to.meta.title || 'PaperAgent'} - PaperAgent`
  next()
})

export default router
