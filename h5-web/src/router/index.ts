import { createRouter, createWebHashHistory, type RouteRecordRaw } from 'vue-router'
import { getToken } from '@/lib/api'
import { loadMe, session } from '@/lib/store'

const routes: RouteRecordRaw[] = [
  {
    path: '/login',
    name: 'login',
    component: () => import('@/views/LoginView.vue'),
    meta: { public: true, title: '新生登录' },
  },
  {
    path: '/',
    component: () => import('@/layouts/H5Layout.vue'),
    children: [
      { path: '', name: 'home', component: () => import('@/views/HomeView.vue'), meta: { title: '报到首页', tab: true } },
      { path: 'flow', name: 'flow', component: () => import('@/views/FlowView.vue'), meta: { title: '报到流程', tab: true } },
      { path: 'map', name: 'map', component: () => import('@/views/MapView.vue'), meta: { title: '校园地图', tab: true } },
      { path: 'me', name: 'me', component: () => import('@/views/ProfileView.vue'), meta: { title: '我的', tab: true } },
    ],
  },
  {
    path: '/flow/:nodeId',
    name: 'node',
    component: () => import('@/views/NodeView.vue'),
    meta: { title: '环节办理' },
  },
  {
    path: '/chat',
    name: 'chat',
    component: () => import('@/views/ChatView.vue'),
    meta: { title: 'AI 助手' },
  },
  {
    path: '/notices',
    name: 'notices',
    component: () => import('@/views/NoticeView.vue'),
    meta: { title: '通知公告' },
  },
  { path: '/:pathMatch(.*)*', redirect: '/' },
]

const router = createRouter({
  history: createWebHashHistory(),
  routes,
  scrollBehavior: () => ({ top: 0 }),
})

router.beforeEach(async (to) => {
  document.title = to.meta.title ? `${to.meta.title} · 新生报到` : '新生报到'
  if (to.meta.public) return true
  if (!getToken()) return { path: '/login', query: { redirect: to.fullPath } }
  if (!session.loaded) {
    const me = await loadMe()
    if (!me) return { path: '/login' }
  }
  return true
})

export default router
