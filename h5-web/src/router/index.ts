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
      { path: 'chat', name: 'chat', component: () => import('@/views/ChatView.vue'), meta: { title: 'AI 助手', tab: true } },
      { path: 'messages', name: 'messages', component: () => import('@/views/MessagesView.vue'), meta: { title: '消息中心', tab: true } },
      { path: 'map', name: 'map', component: () => import('@/views/MapView.vue'), meta: { title: '校园地图' } },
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
    path: '/activate',
    name: 'activate',
    component: () => import('@/views/ActivateView.vue'),
    meta: { public: true, title: '激活账号' },
  },
  {
    path: '/password',
    name: 'password',
    component: () => import('@/views/PasswordView.vue'),
    meta: { title: '设置新密码' },
  },
  {
    path: '/checkin-code',
    name: 'checkin-code',
    component: () => import('@/views/CheckinCodeView.vue'),
    meta: { title: '电子报到单' },
  },
  {
    path: '/dorm',
    name: 'dorm',
    component: () => import('@/views/DormView.vue'),
    meta: { title: '选择床位' },
  },
  {
    path: '/arrival',
    name: 'arrival',
    component: () => import('@/views/ArrivalView.vue'),
    meta: { title: '到站登记' },
  },
  {
    path: '/request',
    name: 'request',
    component: () => import('@/views/RequestView.vue'),
    meta: { title: '绿色通道' },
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
  // 首次登录必须改密：拦截其它所有页面
  if (session.me?.must_change_password && to.path !== '/password') {
    return { path: '/password', query: { first: '1' } }
  }
  return true
})

export default router
