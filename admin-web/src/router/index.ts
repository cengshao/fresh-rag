import { createRouter, createWebHashHistory, type RouteRecordRaw } from 'vue-router'
import { getToken, restoreSession } from '@/lib/api'
import { auth, hasPerm, loadMe } from '@/lib/auth'
import { passwordChangeTarget } from '@/lib/guard'
import { hasSchool, loadSchools } from '@/lib/school'

const routes: RouteRecordRaw[] = [
  {
    path: '/login',
    name: 'login',
    component: () => import('@/views/LoginView.vue'),
    meta: { public: true, title: '登录' },
  },
  {
    path: '/password',
    name: 'password',
    component: () => import('@/views/PasswordView.vue'),
    meta: { title: '修改初始密码' },
  },
  {
    path: '/',
    component: () => import('@/layouts/AdminLayout.vue'),
    children: [
      {
        path: 'platform',
        name: 'platform',
        component: () => import('@/views/PlatformView.vue'),
        meta: { title: '平台总览', platformOnly: true },
      },
      {
        path: 'schools',
        name: 'schools',
        component: () => import('@/views/SchoolsView.vue'),
        meta: { title: '学校管理', platformOnly: true },
      },
      {
        path: 'checkin',
        name: 'checkin',
        component: () => import('@/views/CheckinView.vue'),
        meta: { title: '扫码核销' },
      },
      {
        path: 'dorm',
        name: 'dorm',
        component: () => import('@/views/DormView.vue'),
        meta: { title: '宿舍床位' },
      },
      {
        path: 'messages',
        name: 'messages',
        component: () => import('@/views/MessagesView.vue'),
        meta: { title: '消息与催办' },
      },
      {
        path: 'requests',
        name: 'requests',
        component: () => import('@/views/RequestsView.vue'),
        meta: { title: '申请与接站' },
      },
      {
        path: 'reports',
        name: 'reports',
        component: () => import('@/views/ReportsView.vue'),
        meta: { title: '报表与预警' },
      },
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
      {
        path: 'recycle',
        name: 'recycle',
        component: () => import('@/views/RecycleView.vue'),
        meta: { title: '回收站' },
      },
    ],
  },
  {
    path: '/board',
    name: 'board',
    component: () => import('@/views/BoardView.vue'),
    meta: { title: '现场大屏', fullscreen: true },
  },
  { path: '/:pathMatch(.*)*', redirect: '/' },
]

const router = createRouter({
  history: createWebHashHistory(),
  routes,
  scrollBehavior: () => ({ top: 0 }),
})

// 菜单与直达链接共用一套权限：缺权限时回首页，避免“菜单看不到但输 URL 能进”
const ROUTE_PERMS: Record<string, string[]> = {
  school: ['campus:read'],
  org: ['org:read'],
  checkin: ['student:review'],
  board: ['student:read'],
  dorm: ['dorm:read'],
  requests: ['student:read'],
  reports: ['student:read'],
  messages: ['student:read'],
  flows: ['flow:read'],
  'flow-editor': ['flow:read'],
  map: ['map:read'],
  knowledge: ['knowledge:read'],
  students: ['student:read'],
  notices: ['notice:read'],
  system: ['system:read'],
  recycle: ['school:write'],
}

router.beforeEach(async (to) => {
  document.title = to.meta.title ? `${to.meta.title as string} · 迎新中枢` : '迎新中枢'
  if (to.meta.public) return true
  if (!getToken() && !(await restoreSession())) {
    return { path: '/login', query: { redirect: to.fullPath } }
  }
  if (!auth.loaded) {
    const me = await loadMe()
    if (!me) return { path: '/login' }
  }

  // 首次登录/被重置密码后，必须先改密，后端也会拒绝业务接口
  const pwdTarget = passwordChangeTarget(auth.user, to.path)
  if (pwdTarget) return { path: pwdTarget }

  const platformAdmin = Boolean(auth.user?.is_platform_admin)
  // 平台级页面只允许平台超管
  if (to.meta.platformOnly && !platformAdmin) {
    return { path: '/' }
  }
  const requiredPerms = ROUTE_PERMS[String(to.name || '')]
  if (requiredPerms && !platformAdmin && !hasPerm(requiredPerms)) {
    return { path: '/' }
  }
  // 租户页面需要已选学校：平台超管未选校时回平台总览
  if (!to.meta.platformOnly && platformAdmin) {
    await loadSchools()
    if (!hasSchool.value) return { path: '/platform' }
  }
  return true
})

export default router
