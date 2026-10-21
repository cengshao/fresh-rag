<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import {
  ArrowRight, Bell, ChevronRight, CircleAlert, Clock3, MapPin, QrCode, Sparkles, Upload,
} from 'lucide-vue-next'
import ProgressRing from '@/components/ProgressRing.vue'
import { api } from '@/lib/api'
import { PROGRESS, relativeTime } from '@/lib/format'
import { loadMe, session, toasts } from '@/lib/store'
import type { HomeData, ProgressItem } from '@/lib/types'

const router = useRouter()
const data = ref<HomeData | null>(null)
const loading = ref(true)
const activeTab = ref<'steps' | 'notices'>('steps')

const me = computed(() => session.me)

const currentStep = computed<ProgressItem | null>(() => {
  const items = data.value?.progress?.items || []
  return items.find((i) => i.can_submit) || items.find((i) => i.status !== 'completed' && i.status !== 'verified') || null
})

const todoItems = computed(() =>
  (data.value?.progress?.items || []).filter((i) => i.status === 'rejected' || i.can_submit),
)

const rejected = computed(() => todoItems.value.some((t) => t.status === 'rejected'))

const countdownText = computed(() => {
  const d = data.value?.countdown_days
  if (d === null || d === undefined) return ''
  if (d > 0) return `距报到还有 ${d} 天`
  if (d === 0) return '今天开始报到'
  if (d >= -10) return `报到第 ${Math.abs(d) + 1} 天`
  return '迎新季进行中'
})

const quickActions = [
  { label: '报到码', desc: '向工作人员出示', icon: QrCode, to: '/checkin-code', color: 'from-brand-500 to-brand-600', wide: true },
  { label: '地图导航', desc: '找报到点', icon: MapPin, to: '/map', color: 'from-teal-500 to-teal-600', wide: false },
  { label: 'AI 助手', desc: '随时提问', icon: Sparkles, to: '/chat', color: 'from-amber-500 to-amber-600', wide: false },
  { label: '材料上传', desc: '证件拍照', icon: Upload, to: '/flow', color: 'from-amber-500 to-amber-600', wide: false },
  { label: '通知公告', desc: '报到须知', icon: Bell, to: '/notices', color: 'from-ink-700 to-ink-900', wide: false },
]

async function load(): Promise<void> {
  loading.value = true
  try {
    await loadMe()
    data.value = await api.get<HomeData>('/student/home')
  } catch (err) {
    console.error('[home] 加载失败', err)
  } finally {
    loading.value = false
  }
}

onMounted(load)
</script>

<template>
  <div class="min-h-screen bg-paper">
    <!-- 欢迎卡 -->
    <section class="relative overflow-hidden rounded-b-[28px] px-5 pb-16 pt-10 text-white">
      <div
        class="absolute inset-0"
        :style="{
          background: `linear-gradient(150deg, ${data?.school?.theme_color || '#1E5EFF'} 0%, #123a9e 55%, #0B1220 100%)`,
        }"
      />
      <div class="grain absolute inset-0 opacity-30" />
      <div class="absolute -right-10 -top-6 h-40 w-40 rounded-full bg-teal-400/25 blur-2xl" />
      <div class="absolute -bottom-6 -left-8 h-28 w-28 rounded-full bg-brand-300/20 blur-2xl" />

      <div class="relative">
        <div class="flex items-start justify-between gap-3">
          <div class="min-w-0">
            <p class="text-[11px] uppercase tracking-[0.26em] text-white/50">
              {{ data?.school?.short_name || '启大' }} · 2026 迎新
            </p>
            <h1 class="display mt-2 truncate text-[26px] leading-tight">
              {{ me?.name || '同学' }}，欢迎回家
            </h1>
            <p class="mt-1 truncate text-[12px] text-white/60">
              {{ me?.department_name }} · {{ me?.class_name || me?.major_name }}
            </p>
          </div>
          <div class="shrink-0">
            <ProgressRing
              :value="data?.progress?.percent ?? 0"
              :sub="`${data?.progress?.completed ?? 0}/${data?.progress?.total ?? 0} 环节`"
            />
          </div>
        </div>

        <div class="mt-4 flex flex-wrap items-center gap-2">
          <span class="chip bg-white/15 text-white/85">
            <Clock3 class="h-3 w-3" />
            {{ countdownText || '报到进行中' }}
          </span>
          <span v-if="me?.dorm_name" class="chip bg-white/15 text-white/85">
            {{ me.dorm_name }} {{ me.room_no }}
          </span>
        </div>
      </div>
    </section>

    <!-- 当前待办 -->
    <section class="relative -mt-11 px-4">
      <button
        class="card flex w-full animate-pop-in items-center gap-3 p-4 text-left"
        @click="currentStep ? router.push(`/flow/${currentStep.node_id}`) : router.push('/flow')"
      >
        <div class="grid h-11 w-11 shrink-0 place-items-center rounded-xl" :class="rejected ? 'bg-red-50' : 'bg-brand-50'">
          <CircleAlert v-if="rejected" class="h-5 w-5 text-red-500" />
          <ArrowRight v-else class="h-5 w-5 text-brand-500" />
        </div>
        <div class="min-w-0 flex-1">
          <p class="text-[11px] font-medium" :class="rejected ? 'text-red-500' : 'text-brand-600'">
            {{ rejected ? '有环节被驳回，请修改后重新提交' : '当前待办' }}
          </p>
          <p class="mt-0.5 truncate text-[15px] font-semibold text-ink-900">
            {{ currentStep ? currentStep.name : '全部环节已办理完成' }}
          </p>
          <p class="mt-0.5 truncate text-[11px] text-muted-500">
            {{ currentStep ? currentStep.description : '可以前往宿舍整理行李，参加新生班会' }}
          </p>
        </div>
        <ChevronRight class="h-4 w-4 shrink-0 text-muted-300" />
      </button>
    </section>

    <!-- 快捷入口 -->
    <section class="mt-4 grid grid-cols-2 gap-3 px-4">
      <RouterLink
        v-for="a in quickActions"
        :key="a.label"
        :to="a.to"
        class="card tap flex items-center gap-3 p-3.5"
        :class="a.wide ? 'col-span-2' : ''"
      >
        <div class="grid h-10 w-10 shrink-0 place-items-center rounded-xl bg-gradient-to-br text-white" :class="a.color">
          <component :is="a.icon" class="h-[18px] w-[18px]" />
        </div>
        <div class="min-w-0">
          <p class="truncate text-[13px] font-semibold text-ink-900">{{ a.label }}</p>
          <p class="truncate text-[10px] text-muted-400">{{ a.desc }}</p>
        </div>
      </RouterLink>
    </section>

    <!-- 进度 / 公告 -->
    <section class="mt-5 px-4">
      <div class="flex items-center gap-4 border-b border-paper-line">
        <button
          v-for="t in [
            { key: 'steps', label: '报到进度' },
            { key: 'notices', label: '通知公告' },
          ]"
          :key="t.key"
          class="relative pb-2 text-[14px] font-medium transition-colors"
          :class="activeTab === t.key ? 'text-ink-900' : 'text-muted-400'"
          @click="activeTab = t.key as 'steps' | 'notices'"
        >
          {{ t.label }}
          <span v-if="activeTab === t.key" class="absolute inset-x-0 -bottom-px h-[2px] rounded-full bg-brand-500" />
        </button>
        <button
          class="ml-auto pb-2 text-[11px] text-brand-600"
          @click="router.push(activeTab === 'steps' ? '/flow' : '/notices')"
        >
          全部
        </button>
      </div>

      <div v-if="activeTab === 'steps'" class="mt-3 space-y-2">
        <button
          v-for="(item, idx) in (data?.progress?.items || []).slice(0, 5)"
          :key="item.node_id"
          class="card tap flex w-full items-center gap-3 p-3.5 text-left"
          @click="router.push(`/flow/${item.node_id}`)"
        >
          <div
            class="grid h-8 w-8 shrink-0 place-items-center rounded-full text-[12px] font-semibold"
            :class="
              item.status === 'completed' || item.status === 'verified'
                ? 'bg-teal-500/15 text-teal-600'
                : item.can_submit
                  ? 'bg-brand-500 text-white shadow-float'
                  : 'bg-ink-900/[0.05] text-muted-400'
            "
          >
            <span v-if="item.status === 'completed' || item.status === 'verified'">✓</span>
            <span v-else>{{ idx + 1 }}</span>
          </div>
          <div class="min-w-0 flex-1">
            <div class="flex items-center gap-1.5">
              <p class="truncate text-[13.5px] font-medium text-ink-900">{{ item.name }}</p>
              <span class="chip shrink-0 bg-ink-900/[0.05] text-muted-500">
                {{ PROGRESS[item.status]?.label }}
              </span>
            </div>
            <p class="mt-0.5 truncate text-[11px] text-muted-400">
              {{ item.reject_reason || item.description }}
            </p>
          </div>
          <ChevronRight class="h-4 w-4 shrink-0 text-muted-300" />
        </button>
        <p v-if="!(data?.progress?.items || []).length" class="py-8 text-center text-[12px] text-muted-400">
          还没有分配到报到流程，请联系辅导员
        </p>
      </div>

      <div v-else class="mt-3 space-y-2">
        <button
          v-for="n in data?.notices || []"
          :key="n.id"
          class="card w-full p-4 text-left"
          @click="router.push('/notices')"
        >
          <div class="flex items-start gap-2">
            <span v-if="n.is_top" class="chip shrink-0 bg-brand-50 text-brand-600">置顶</span>
            <span
              v-else
              class="chip shrink-0"
              :class="n.notice_type === 'urgent' ? 'bg-red-50 text-red-600' : 'bg-ink-900/[0.05] text-muted-500'"
            >
              {{ n.notice_type === 'urgent' ? '紧急' : n.notice_type === 'guide' ? '指引' : '通知' }}
            </span>
            <p class="min-w-0 flex-1 truncate text-[13.5px] font-medium text-ink-900">{{ n.title }}</p>
          </div>
          <p class="mt-1.5 line-clamp-2 text-[11px] leading-relaxed text-muted-500">{{ n.summary }}</p>
          <p class="mt-1.5 text-[10px] text-muted-400">{{ relativeTime(n.published_at) }}</p>
        </button>
        <p v-if="!(data?.notices || []).length" class="py-8 text-center text-[12px] text-muted-400">
          暂无公告
        </p>
      </div>
    </section>

    <!-- 热点问答 -->
    <section class="mt-5 px-4 pb-4">
      <div class="mb-2 flex items-center justify-between">
        <h2 class="flex items-center gap-1.5 text-[14px] font-semibold text-ink-900">
          <Sparkles class="h-4 w-4 text-teal-500" />
          大家都在问
        </h2>
        <button class="text-[11px] text-brand-600" @click="router.push('/chat')">去提问</button>
      </div>
      <div class="flex gap-2 overflow-x-auto no-scrollbar">
        <button
          v-for="f in data?.hot_faqs || []"
          :key="f.id"
          class="shrink-0 rounded-xl border border-paper-line bg-white px-3 py-2 text-left"
          @click="router.push({ path: '/chat', query: { q: f.question } })"
        >
          <p class="max-w-[13rem] truncate text-[12px] text-ink-800">{{ f.question }}</p>
          <p class="mt-0.5 text-[10px] text-muted-400">{{ f.category }}</p>
        </button>
      </div>
    </section>

    <p v-if="loading" class="pb-6 text-center text-[11px] text-muted-400">正在同步报到信息…</p>
    <p v-else class="pb-8 text-center text-[10px] text-muted-400">
      数据实时同步学校迎新平台
    </p>
  </div>
</template>
