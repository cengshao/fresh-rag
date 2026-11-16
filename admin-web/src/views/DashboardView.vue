<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import {
  ArrowUpRight, BadgeCheck, BookOpen, ClipboardCheck, GitBranch, MapPin, RefreshCw, Sparkles, Users,
} from 'lucide-vue-next'
import PageHeader from '@/components/PageHeader.vue'
import StatCard from '@/components/StatCard.vue'
import AreaChart from '@/components/AreaChart.vue'
import SetupChecklist from '@/components/SetupChecklist.vue'
import UiButton from '@/components/ui/UiButton.vue'
import UiBadge from '@/components/ui/UiBadge.vue'
import { api } from '@/lib/api'
import { auth } from '@/lib/auth'
import { currentCampus, hasCampus } from '@/lib/campus'
import { currentSchool } from '@/lib/school'
import { formatDate, relativeTime } from '@/lib/format'
import { reportError } from '@/lib/toast'

interface Dashboard {
  student: { total: number; checked_in: number; in_progress: number; not_started: number; avg_percent: number }
  pending_materials: number
  knowledge: { documents: number; chunks: number }
  map: { points: number }
  notice_count: number
  active_flow: { id: string | null; name: string; version: number; nodes: number }
  chat: { total_queries: number; avg_latency_ms: number; provider: string; vector_backend: string }
  trend: { date: string; count: number }[]
  recent_audit: { id: string; username: string; action: string; module: string; target: string; created_at: string }[]
  system: { vector_backend: string; llm_provider: string; env: string; version: string }
}

const router = useRouter()
const data = ref<Dashboard | null>(null)
const loading = ref(true)
const loadError = ref(false)
const reviews = ref<{ materials: Record<string, unknown>[]; nodes: Record<string, unknown>[] }>({
  materials: [],
  nodes: [],
})

const school = currentSchool

const checkinRate = computed(() => {
  const s = data.value?.student
  if (!s || !s.total) return 0
  return Math.round((s.checked_in / s.total) * 100)
})

const today = new Date()
const greeting = computed(() => {
  const h = today.getHours()
  if (h < 6) return '夜深了'
  if (h < 11) return '早上好'
  if (h < 14) return '中午好'
  if (h < 18) return '下午好'
  return '晚上好'
})

async function load(): Promise<void> {
  loading.value = true
  try {
    const [dash, reveal] = await Promise.all([
      api.get<Dashboard>('/admin/system/dashboard', { campus_id: currentCampus.value?.id }),
      api
        .get<{ materials: Record<string, unknown>[]; nodes: Record<string, unknown>[] }>(
          '/admin/students/pending/reviews',
          { campus_id: currentCampus.value?.id },
        )
        .catch(() => ({ materials: [], nodes: [] })),
    ])
    data.value = dash
    reviews.value = reveal
  } catch (err) {
    reportError(err, '加载概览数据失败')
    loadError.value = true
  } finally {
    loading.value = false
  }
}

watch(() => currentCampus.value?.id, load)
onMounted(load)
</script>

<template>
  <div>
    <div
      v-if="loadError"
      class="mb-4 flex flex-wrap items-center justify-between gap-2 rounded-xl border border-red-100 bg-red-50 px-4 py-3 text-[12px] text-red-600"
    >
      <span>概览数据加载失败，下方指标可能显示为 0，请勿据此判断迎新进度。</span>
      <button class="underline" @click="load">重新加载</button>
    </div>
    <PageHeader
      eyebrow="Operation Overview"
      :title="`${greeting}，${auth.user?.name || '管理员'}`"
      :description="`${school?.name || '本校'} 迎新季配置与报到进度一览${school?.report_start ? `，报到窗口 ${formatDate(school.report_start)} 至 ${formatDate(school.report_end || '')}` : ''}。`"
    >
      <UiButton variant="outline" size="sm" :loading="loading" @click="load">
        <template #icon><RefreshCw class="h-3.5 w-3.5" /></template>
        刷新数据
      </UiButton>
      <UiButton size="sm" @click="router.push('/knowledge')">
        <template #icon><Sparkles class="h-3.5 w-3.5" /></template>
        问答测试台
      </UiButton>
    </PageHeader>

    <SetupChecklist
      :student-total="data?.student.total ?? 0"
      :active-flow-id="data?.active_flow.id ?? null"
    />

    <!-- 指标卡 -->
    <div class="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
      <template v-if="loading">
        <div v-for="i in 4" :key="i" class="card p-5">
          <div class="skeleton h-3 w-20" />
          <div class="skeleton mt-3 h-7 w-24" />
          <div class="skeleton mt-3 h-2 w-full" />
        </div>
      </template>
      <template v-else>
        <StatCard
          label="应报到新生"
          :value="data?.student.total ?? 0"
          unit="人"
          :hint="`未开始 ${data?.student.not_started ?? 0} · 办理中 ${data?.student.in_progress ?? 0}`"
          :icon="Users"
          accent="brand"
        />
        <StatCard
          label="已完成报到"
          :value="data?.student.checked_in ?? 0"
          unit="人"
          :hint="`完成率 ${checkinRate}%`"
          :icon="BadgeCheck"
          accent="teal"
          :progress="checkinRate"
        />
        <StatCard
          label="平均完成度"
          :value="`${data?.student.avg_percent ?? 0}%`"
          :hint="`流程节点 ${data?.active_flow.nodes ?? 0} 个`"
          :icon="GitBranch"
          accent="ink"
          :progress="data?.student.avg_percent ?? 0"
        />
        <StatCard
          label="待审核材料"
          :value="data?.pending_materials ?? 0"
          unit="份"
          hint="材料审核通过后环节才能核验"
          :icon="ClipboardCheck"
          accent="amber"
        />
      </template>
    </div>

    <!-- 图表 + 流程 -->
    <div class="mt-4 grid grid-cols-1 gap-4 xl:grid-cols-3">
      <section class="card p-5 xl:col-span-2">
        <header class="mb-4 flex items-start justify-between">
          <div>
            <h3 class="text-[15px] font-semibold text-ink-900">近 7 天报到趋势</h3>
            <p class="mt-0.5 text-xs text-slateish-400">按新生完成全部环节的时间统计</p>
          </div>
          <UiBadge tone="blue" dot>实时</UiBadge>
        </header>
        <AreaChart v-if="data" :points="data.trend" />
        <div v-else class="skeleton h-[158px] w-full" />
      </section>

      <section class="card relative overflow-hidden p-5">
        <div class="pointer-events-none absolute -right-12 -top-12 h-36 w-36 rounded-full bg-brand-500/10 blur-2xl" />
        <header class="relative flex items-start justify-between">
          <div>
            <h3 class="text-[15px] font-semibold text-ink-900">生效中的迎新流程</h3>
            <p class="mt-0.5 text-xs text-slateish-400">新生打开 H5 即按此流程办理</p>
          </div>
          <UiBadge :tone="data?.active_flow.id ? 'green' : 'amber'" dot>
            {{ data?.active_flow.id ? '已启用' : '未启用' }}
          </UiBadge>
        </header>

        <div v-if="data?.active_flow.id" class="relative mt-4">
          <p class="display text-[17px] text-ink-900">{{ data.active_flow.name }}</p>
          <p class="mt-1 text-xs text-slateish-400">
            v{{ data.active_flow.version }} · {{ data.active_flow.nodes }} 个环节
          </p>
          <div class="mt-4 flex items-center gap-1.5">
            <span
              v-for="i in Math.min(data.active_flow.nodes, 9)"
              :key="i"
              class="h-1.5 flex-1 rounded-full"
              :class="i <= 3 ? 'bg-brand-500' : i <= 6 ? 'bg-brand-300' : 'bg-brand-100'"
            />
          </div>
          <UiButton
            variant="outline"
            size="sm"
            class="mt-4"
            @click="router.push(`/flows/${data.active_flow.id}`)"
          >
            查看编排
            <ArrowUpRight class="h-3.5 w-3.5" />
          </UiButton>
        </div>
        <div v-else class="mt-6 rounded-xl border border-dashed border-paper-line px-4 py-6 text-center">
          <p class="text-sm font-medium text-ink-800">还没有启用任何流程</p>
          <p class="mt-1 text-xs text-slateish-400">编排好节点并启用后，新生才能开始报到</p>
          <UiButton size="sm" class="mt-3" @click="router.push('/flows')">去配置流程</UiButton>
        </div>

        <div class="mt-5 grid grid-cols-2 gap-2 border-t border-paper-line pt-4 text-xs">
          <div class="flex items-center gap-1.5 text-slateish-500">
            <MapPin class="h-3.5 w-3.5 text-slateish-400" />
            地图点位 <span class="num font-semibold text-ink-800">{{ data?.map.points ?? 0 }}</span>
          </div>
          <div class="flex items-center gap-1.5 text-slateish-500">
            <BookOpen class="h-3.5 w-3.5 text-slateish-400" />
            知识文档 <span class="num font-semibold text-ink-800">{{ data?.knowledge.documents ?? 0 }}</span>
          </div>
        </div>
      </section>
    </div>

    <!-- 审核 + 日志 -->
    <div class="mt-4 grid grid-cols-1 gap-4 xl:grid-cols-2">
      <section class="card overflow-hidden">
        <header class="flex items-center justify-between border-b border-paper-line px-5 py-3.5">
          <div>
            <h3 class="text-[15px] font-semibold text-ink-900">待处理事项</h3>
            <p class="mt-0.5 text-xs text-slateish-400">材料审核与现场核验等待你处理</p>
          </div>
          <UiButton variant="ghost" size="sm" @click="router.push('/students')">全部</UiButton>
        </header>
        <div v-if="!reviews.materials.length && !reviews.nodes.length" class="px-5 py-10 text-center">
          <p class="text-sm text-slateish-500">暂无待处理事项，迎新进行得很顺利。</p>
        </div>
        <ul v-else class="divide-y divide-paper-line/70">
          <li
            v-for="m in reviews.materials.slice(0, 4)"
            :key="String(m.id)"
            class="flex items-center justify-between gap-3 px-5 py-3"
          >
            <div class="min-w-0">
              <p class="truncate text-[13px] font-medium text-ink-800">
                {{ m.student_name }} · {{ m.label }}
              </p>
              <p class="mt-0.5 text-xs text-slateish-500">材料待审核 · 学号 {{ m.student_no }}</p>
            </div>
            <UiBadge tone="amber" dot>待审核</UiBadge>
          </li>
          <li
            v-for="n in reviews.nodes.slice(0, 3)"
            :key="String(n.id)"
            class="flex items-center justify-between gap-3 px-5 py-3"
          >
            <div class="min-w-0">
              <p class="truncate text-[13px] font-medium text-ink-800">
                {{ n.student_name }} · {{ n.node_name || '环节核验' }}
              </p>
              <p class="mt-0.5 text-xs text-slateish-500">
                已提交，等待辅导员确认{{ n.student_no ? ` · 学号 ${n.student_no}` : '' }}
              </p>
            </div>
            <UiBadge tone="blue" dot>待核验</UiBadge>
          </li>
        </ul>
      </section>

      <section class="card overflow-hidden">
        <header class="flex items-center justify-between border-b border-paper-line px-5 py-3.5">
          <div>
            <h3 class="text-[15px] font-semibold text-ink-900">最近操作</h3>
            <p class="mt-0.5 text-xs text-slateish-400">关键配置变更均已留痕</p>
          </div>
          <UiButton variant="ghost" size="sm" @click="router.push('/system')">审计日志</UiButton>
        </header>
        <ul v-if="data?.recent_audit.length" class="divide-y divide-paper-line/70">
          <li v-for="log in data.recent_audit" :key="log.id" class="flex items-center gap-3 px-5 py-2.5">
            <span class="grid h-6 w-6 shrink-0 place-items-center rounded-md bg-ink-900/[0.04] text-[10px] font-medium text-slateish-500">
              {{ log.username.slice(0, 1).toUpperCase() }}
            </span>
            <p class="min-w-0 flex-1 truncate text-[12px] text-slateish-600">
              <span class="font-medium text-ink-800">{{ log.username }}</span>
              {{ log.action }} · {{ log.target || log.module }}
            </p>
            <span class="shrink-0 text-xs text-slateish-500">{{ relativeTime(log.created_at) }}</span>
          </li>
        </ul>
        <div v-else class="px-5 py-10 text-center text-sm text-slateish-500">还没有操作记录</div>

        <div class="flex flex-wrap gap-2 border-t border-paper-line bg-paper-soft/60 px-5 py-3 text-xs text-slateish-500">
          <span class="tag bg-white">向量后端 {{ data?.system.vector_backend || '—' }}</span>
          <span class="tag bg-white">模型 {{ data?.system.llm_provider || '—' }}</span>
          <span class="tag bg-white">问答 {{ data?.chat.total_queries ?? 0 }} 次</span>
          <span class="tag bg-white">平均耗时 {{ data?.chat.avg_latency_ms ?? 0 }} ms</span>
        </div>
      </section>
    </div>

    <div v-if="!hasCampus" class="mt-4 rounded-xl border border-amber-200 bg-amber-50 px-4 py-3 text-[13px] text-amber-700">
      当前账号没有校区查看权限，或该校尚未创建校区。
      <button class="ml-1 font-medium underline" @click="router.push('/school')">去添加</button>
    </div>
  </div>
</template>
