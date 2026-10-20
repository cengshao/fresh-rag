import { createRouter, createWebHashHistory, type RouteRecordRaw } from 'vue-router'
import { getToken } from '@/lib/api'
import { auth, loadMe } from '@/lib/auth'

const routes: RouteRecordRaw[] = [
  {
    path: '/login',
    name: 'login',
    component: () => import('@/views/LoginView.vue'),
    meta: { public: true, title: '登录' },
  },
  {
    path: '/',
    component: () => import('@/layouts/AdminLayout.vue'),
    children: [
      {
        path: '',
        name: 'dashboard',
        component: () => import('@/views/DashboardView.vue'),
        meta: { title: '数据概览' },
      },
      {
        path: 'school',
        name: 'school',
        component: () => import('@/views/SchoolView.vue'),
        meta: { title: '学校信息配置' },
      },
      {
        path: 'org',
        name: 'org',
        component: () => import('@/views/OrgView.vue'),
        meta: { title: '组织架构配置' },
      },
      {
        path: 'flows',
        name: 'flows',
        component: () => import('@/views/FlowListView.vue'),
        meta: { title: '迎新流程' },
      },
      {
        path: 'flows/:id',
        name: 'flow-editor',
        component: () => import('@/views/FlowEditorView.vue'),
        meta: { title: '流程编排' },
      },
      {
        path: 'map',
        name: 'map',
        component: () => import('@/views/MapView.vue'),
        meta: { title: '校园地图配置' },
      },
      {
        path: 'knowledge',
        name: 'knowledge',
        component: () => import('@/views/KnowledgeView.vue'),
        meta: { title: '知识库管理' },
      },
      {
        path: 'students',
        name: 'students',
        component: () => import('@/views/StudentsView.vue'),
        meta: { title: '新生管理' },
      },
      {
        path: 'notices',
        name: 'notices',
        component: () => import('@/views/NoticeView.vue'),
        meta: { title: '公告与常见问题' },
      },
      {
        path: 'system',
        name: 'system',
        component: () => import('@/views/SystemView.vue'),
        meta: { title: '账号权限与审计' },
      },
    ],
  },
  { path: '/:pathMatch(.*)*', redirect: '/' },
]

const router = createRouter({
  history: createWebHashHistory(),
  routes,
  scrollBehavior: () => ({ top: 0 }),
})

router.beforeEach(async (to) => {
  document.title = to.meta.title ? `${to.meta.title as string} · 迎新中枢` : '迎新中枢'
  if (to.meta.public) return true
  if (!getToken()) {
    return { path: '/login', query: { redirect: to.fullPath } }
  }
  if (!auth.loaded) {
    const me = await loadMe()
    if (!me) return { path: '/login' }
  }
  return true
})

export default router
