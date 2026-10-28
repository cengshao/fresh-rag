<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import {
  BarChart3, BedDouble, BellRing, BookOpen, Building2, ChevronDown, ClipboardList, GitBranch,
  HelpCircle, LayoutDashboard, LogOut, Map as MapIcon, Megaphone, Menu, Monitor, Network,
  PanelLeftClose, QrCode, School, ShieldCheck, Trash2, Users,
} from 'lucide-vue-next'
import HelpCenter from '@/components/HelpCenter.vue'
import SchoolSwitcher from '@/components/SchoolSwitcher.vue'
import { auth, displayName, hasPerm, logout, roleName } from '@/lib/auth'
import { campusState, currentCampus, loadCampuses, setCampus } from '@/lib/campus'
import { currentSchool, hasSchool, isPlatformAdmin, loadSchools } from '@/lib/school'
import { toast } from '@/lib/toast'

const route = useRoute()
const router = useRouter()
const collapsed = ref(false)
const menuOpen = ref(false)
const helpOpen = ref(false)

const PLATFORM_PATHS = ['/platform', '/schools']

const groups = [
  {
    label: '平台运营',
    platformOnly: true,
    items: [
      { to: '/platform', label: '平台总览', icon: LayoutDashboard, hint: '跨校汇总与状态', perms: [] },
      { to: '/schools', label: '学校管理', icon: Building2, hint: '建校、启停与配置克隆', perms: [] },
    ],
  },
  {
    label: '本校运营',
    platformOnly: false,
    items: [{ to: '/', label: '数据概览', icon: LayoutDashboard, hint: '报到进度与系统状态', perms: [] }],
  },
  {
    label: '学校配置',
    platformOnly: false,
    items: [
      { to: '/school', label: '学校信息', icon: School, hint: '校名、校区与报到时间', perms: ['campus:read'] },
      { to: '/org', label: '组织架构', icon: Network, hint: '院系、专业、宿舍、报到点', perms: ['org:read'] },
    ],
  },
  {
    label: '迎新现场',
    platformOnly: false,
    items: [
      { to: '/checkin', label: '扫码核销', icon: QrCode, hint: '扫码或输码快速核验', perms: ['student:review'] },
      { to: '/board', label: '现场大屏', icon: Monitor, hint: '实时人数与环节积压', perms: ['student:read'] },
      { to: '/dorm', label: '宿舍床位', icon: BedDouble, hint: '床位占用与分配', perms: ['dorm:read'] },
      { to: '/requests', label: '申请与接站', icon: ClipboardList, hint: '绿色通道审批与接站名单', perms: ['student:read'] },
      { to: '/reports', label: '报表与预警', icon: BarChart3, hint: '完成率与未报到名单', perms: ['student:read'] },
      { to: '/messages', label: '消息与催办', icon: BellRing, hint: '群发通知与催办', perms: ['student:read'] },
    ],
  },
  {
    label: '迎新业务',
    platformOnly: false,
    items: [
      { to: '/flows', label: '迎新流程', icon: GitBranch, hint: '编排环节与依赖', perms: ['flow:read'] },
      { to: '/map', label: '校园地图', icon: MapIcon, hint: '点位、路线与导航', perms: ['map:read'] },
      { to: '/students', label: '新生管理', icon: Users, hint: '名单、进度与审核', perms: ['student:read'] },
    ],
  },
  {
    label: '智能服务',
    platformOnly: false,
    items: [
      { to: '/knowledge', label: '知识库', icon: BookOpen, hint: '文档索引与问答测试', perms: ['knowledge:read'] },
      { to: '/notices', label: '公告与 FAQ', icon: Megaphone, hint: '对外信息发布', perms: ['notice:read'] },
    ],
  },
  {
    label: '系统',
    platformOnly: false,
    items: [
      { to: '/system', label: '账号与审计', icon: ShieldCheck, hint: '角色权限与操作留痕', perms: ['system:read'] },
      { to: '/recycle', label: '回收站', icon: Trash2, hint: '恢复误删的点位、路线和公告', perms: ['school:write'] },
    ],
  },
]

const visibleGroups = computed(() =>
  groups
    .filter((g) => !g.platformOnly || isPlatformAdmin.value)
    .map((group) => ({
      ...group,
      items: group.items.filter(
        (item) => !item.perms.length || item.perms.some((code) => hasPerm(code)),
      ),
    }))
    .filter((group) => group.items.length > 0),
)

const isPlatformPage = computed(() => PLATFORM_PATHS.includes(route.path))

const currentTitle = computed(() => (route.meta.title as string) || '数据概览')

const contextLabel = computed(() => {
  if (isPlatformPage.value) return '多校平台 · 运营中'
  const name = currentSchool.value?.name
  return name ? `${name} · 迎新管理` : '未选择学校'
})

async function doLogout(): Promise<void> {
  await logout()
  toast.info('已退出登录')
  router.replace('/login')
}

onMounted(async () => {
  await loadSchools()
  // 平台超管没有选中学校且不在平台页时，引导去平台总览选择
  if (isPlatformAdmin.value && !hasSchool.value && !isPlatformPage.value) {
    router.replace('/platform')
    return
  }
  if (!isPlatformPage.value && hasSchool.value && hasPerm('campus:read')) {
    await loadCampuses()
  }
})

function pickCampus(id: string): void {
  setCampus(id)
  menuOpen.value = false
  if (route.name !== 'dashboard') {
    router.go(0)
  }
}
</script>

<template>
  <div class="flex min-h-screen">
    <!-- 侧栏 -->
    <aside
      class="sticky top-0 hidden h-screen shrink-0 flex-col bg-ink-900 text-white/90 transition-[width] duration-300 lg:flex"
      :class="collapsed ? 'w-[76px]' : 'w-[248px]'"
    >
      <div class="grid-paper absolute inset-0 opacity-40" />
      <div class="relative flex items-center gap-2.5 px-5 py-5">
        <div class="relative grid h-9 w-9 shrink-0 place-items-center rounded-xl bg-gradient-to-br from-brand-400 to-brand-600 shadow-glow">
          <span class="font-display text-[15px] font-semibold text-white">迎</span>
          <span class="absolute inset-0 rounded-xl ring-1 ring-white/25" />
        </div>
        <div v-if="!collapsed" class="min-w-0 animate-fade-in">
          <p class="display truncate text-[15px] leading-tight text-white">迎新中枢</p>
          <p class="truncate text-[10px] uppercase tracking-[0.22em] text-white/40">Freshman OS</p>
        </div>
      </div>

      <nav class="relative flex-1 overflow-y-auto scrollbar-none px-2.5 pb-4">
        <div v-for="group in visibleGroups" :key="group.label" class="mb-4">
          <p v-if="!collapsed" class="mb-1.5 px-2.5 text-[10px] font-semibold uppercase tracking-[0.18em] text-white/30">
            {{ group.label }}
          </p>
          <RouterLink
            v-for="item in group.items"
            :key="item.to"
            :to="item.to"
            class="group relative mb-0.5 flex items-center gap-2.5 rounded-lg px-2.5 py-2 text-[13px] transition-colors"
            :class="
              route.path === item.to || (item.to !== '/' && route.path.startsWith(item.to))
                ? 'bg-white/[0.09] text-white'
                : 'text-white/60 hover:bg-white/[0.05] hover:text-white/90'
            "
            :title="collapsed ? item.label : undefined"
          >
            <span
              v-if="route.path === item.to || (item.to !== '/' && route.path.startsWith(item.to))"
              class="absolute left-0 top-1/2 h-4 w-[2px] -translate-y-1/2 rounded-full bg-brand-400"
            />
            <component :is="item.icon" class="h-4 w-4 shrink-0" :stroke-width="1.8" />
            <span v-if="!collapsed" class="truncate">{{ item.label }}</span>
          </RouterLink>
        </div>
      </nav>

      <button
        class="relative m-2.5 flex items-center gap-2 rounded-lg px-2.5 py-2 text-[12px] text-white/40 transition hover:bg-white/5 hover:text-white/70"
        @click="collapsed = !collapsed"
      >
        <PanelLeftClose class="h-4 w-4 transition-transform" :class="collapsed ? 'rotate-180' : ''" />
        <span v-if="!collapsed">收起侧栏</span>
      </button>
    </aside>

    <!-- 主区 -->
    <div class="flex min-w-0 flex-1 flex-col">
      <header class="sticky top-0 z-30 glass border-b border-paper-line">
        <div class="flex h-16 items-center gap-3 px-4 sm:px-7">
          <button class="btn-ghost p-2 lg:hidden" aria-label="菜单" @click="menuOpen = !menuOpen">
            <Menu class="h-5 w-5" />
          </button>

          <div class="min-w-0 flex-1">
            <p class="eyebrow hidden truncate sm:block">{{ contextLabel }}</p>
            <h2 class="truncate text-[15px] font-semibold text-ink-900">{{ currentTitle }}</h2>
          </div>

          <button
            class="flex items-center gap-1.5 rounded-lg border border-paper-line bg-white/80 px-2.5 py-1.5 text-[12.5px] text-slateish-500 transition hover:border-brand-200 hover:text-brand-600"
            title="帮助中心：快速开始、术语表、常见问题"
            @click="helpOpen = true"
          >
            <HelpCircle class="h-3.5 w-3.5" />
            <span class="hidden sm:inline">帮助</span>
          </button>

          <!-- 学校切换（仅平台超管） -->
          <SchoolSwitcher v-if="isPlatformAdmin" />

          <!-- 校区切换 -->
          <div v-if="!isPlatformPage && hasPerm('campus:read') && campusState.items.length" class="relative">
            <select
              :value="currentCampus?.id || ''"
              class="cursor-pointer appearance-none rounded-lg border border-paper-line bg-white/80 py-1.5 pl-8 pr-8 text-[13px] text-ink-800 transition hover:border-brand-200 focus:border-brand-300 focus:outline-none focus:ring-4 focus:ring-brand-500/10"
              @change="pickCampus(($event.target as HTMLSelectElement).value)"
            >
              <option v-for="c in campusState.items" :key="c.id" :value="c.id">{{ c.name }}</option>
            </select>
            <span class="pointer-events-none absolute left-2.5 top-1/2 h-2 w-2 -translate-y-1/2 rounded-full bg-teal-500" />
            <ChevronDown class="pointer-events-none absolute right-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-slateish-400" />
          </div>

          <div class="hidden items-center gap-2 border-l border-paper-line pl-3 sm:flex">
            <div class="grid h-8 w-8 place-items-center rounded-full bg-gradient-to-br from-ink-700 to-ink-900 text-[12px] font-medium text-white">
              {{ displayName.slice(0, 1) }}
            </div>
            <div class="leading-tight">
              <p class="text-[13px] font-medium text-ink-900">{{ displayName }}</p>
              <p class="text-xs text-slateish-500">{{ roleName }}</p>
            </div>
            <button
              class="ml-1 rounded-md p-1.5 text-slateish-400 transition hover:bg-red-50 hover:text-red-500"
              title="退出登录"
              @click="doLogout"
            >
              <LogOut class="h-4 w-4" />
            </button>
          </div>
        </div>

        <!-- 移动端菜单 -->
        <div v-if="menuOpen" class="animate-fade-in border-t border-paper-line bg-white px-4 py-3 lg:hidden">
          <div v-for="group in visibleGroups" :key="group.label" class="mb-2">
            <p class="mb-1 text-[10px] font-semibold uppercase tracking-widest text-slateish-400">{{ group.label }}</p>
            <RouterLink
              v-for="item in group.items"
              :key="item.to"
              :to="item.to"
              class="flex items-center gap-2 rounded-lg px-2 py-2 text-sm text-slateish-600 hover:bg-brand-50 hover:text-brand-600"
              @click="menuOpen = false"
            >
              <component :is="item.icon" class="h-4 w-4" />
              {{ item.label }}
            </RouterLink>
          </div>
        </div>
      </header>

      <main class="mx-auto w-full max-w-[1440px] flex-1 px-4 py-6 sm:px-7 sm:py-8">
        <RouterView v-slot="{ Component }">
          <Transition
            enter-active-class="transition duration-300 ease-out"
            enter-from-class="opacity-0 translate-y-2"
            mode="out-in"
          >
            <component :is="Component" />
          </Transition>
        </RouterView>
      </main>

      <HelpCenter v-model="helpOpen" />

      <footer class="border-t border-paper-line/70 px-7 py-4 text-xs text-slateish-500">
        <div class="mx-auto flex max-w-[1440px] flex-wrap items-center justify-between gap-2">
          <span>迎新中枢 v1.0 · 配置化迎新流程与 RAG 智能问答</span>
          <span class="flex items-center gap-1.5">
            <span class="h-1.5 w-1.5 rounded-full bg-emerald-500" />
            服务运行中
            <span class="mx-1 text-paper-line">|</span>
            {{ auth.user?.last_login_at ? '最近登录已记录' : '首次登录' }}
          </span>
        </div>
      </footer>
    </div>
  </div>
</template>
