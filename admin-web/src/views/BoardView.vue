<script setup lang="ts">
/** 现场大屏：全屏只读，10 秒轮询预聚合指标。 */
import { computed, onMounted, onUnmounted, ref } from 'vue'
import { ArrowLeft, Users } from 'lucide-vue-next'
import { useRouter } from 'vue-router'
import { api } from '@/lib/api'
import { currentSchool } from '@/lib/school'

interface Metrics {
  students_total: number
  checked_in: number
  submitted: number
  by_department: { name: string; total: number; checked_in: number }[]
  node_backlog: { name: string; count: number }[]
  cached?: boolean
}

interface BoardData {
  school_name: string
  metrics: Metrics
  recent: { id: string; student_name: string; node_name: string; operator_name: string; created_at: string }[]
  queue: { today_total: number; waiting: number; current: { queue_no: number } | null }
  pending_materials: number
}

const router = useRouter()
const data = ref<BoardData | null>(null)
const loading = ref(true)
const now = ref(new Date())
let timer: number | undefined
let clock: number | undefined

const percent = computed(() => {
  const m = data.value?.metrics
  if (!m || !m.students_total) return 0
  return Math.round((m.checked_in / m.students_total) * 100)
})

const maxDept = computed(() =>
  Math.max(1, ...(data.value?.metrics.by_department || []).map((d) => d.total)),
)

function fmtTime(iso: string): string {
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return iso.slice(11, 16)
  return d.toLocaleTimeString('zh-CN', { hour: '2-digit', minute: '2-digit', hour12: false })
}

const backlogTone = (count: number): string =>
  count >= 20 ? 'text-red-400' : count >= 8 ? 'text-amber-300' : 'text-teal-300'

async function load(): Promise<void> {
  try {
    data.value = await api.get<BoardData>('/admin/checkin/board')
    loading.value = false
  } catch (err) {
    console.error('[board] 加载失败', err)
    loading.value = false
  }
}

onMounted(() => {
  void load()
  timer = window.setInterval(load, 10000)
  clock = window.setInterval(() => (now.value = new Date()), 1000)
})

onUnmounted(() => {
  if (timer) window.clearInterval(timer)
  if (clock) window.clearInterval(clock)
})
</script>

<template>
  <div class="relative min-h-screen overflow-hidden bg-[#0B1220] text-white">
    <div class="pointer-events-none absolute inset-0">
      <div class="absolute -left-40 top-0 h-[520px] w-[520px] rounded-full bg-brand-500/20 blur-[120px]" />
      <div class="absolute -right-40 bottom-0 h-[520px] w-[520px] rounded-full bg-teal-500/15 blur-[120px]" />
    </div>

    <header class="relative flex items-center justify-between px-8 py-5">
      <div class="flex items-center gap-3">
        <button
          class="grid h-9 w-9 place-items-center rounded-lg border border-white/15 text-white/60 transition hover:text-white"
          @click="router.push('/')"
        >
          <ArrowLeft class="h-4 w-4" />
        </button>
        <div>
          <p class="text-[11px] uppercase tracking-[0.3em] text-white/40">Freshman Check-in</p>
          <h1 class="text-[18px] font-semibold">
            {{ data?.school_name || currentSchool?.name || '迎新现场' }}
          </h1>
        </div>
      </div>
      <div class="text-right">
        <p class="num text-[22px] font-semibold tabular-nums">{{ now.toLocaleTimeString('zh-CN', { hour12: false }) }}</p>
        <p class="text-[11px] text-white/40">
          {{ now.toLocaleDateString('zh-CN', { month: 'long', day: 'numeric', weekday: 'long' }) }}
        </p>
      </div>
    </header>

    <main class="relative px-8 pb-10">
      <!-- 主指标 -->
      <section class="grid gap-6 lg:grid-cols-[1.1fr_1fr]">
        <div class="rounded-2xl border border-white/10 bg-white/[0.03] p-8 backdrop-blur">
          <p class="text-[12px] uppercase tracking-[0.25em] text-white/40">已报到新生</p>
          <div class="mt-3 flex items-end gap-3">
            <span class="num text-[76px] font-semibold leading-none tabular-nums">
              {{ data?.metrics.checked_in ?? '—' }}
            </span>
            <span class="mb-3 text-[22px] text-white/40">/ {{ data?.metrics.students_total ?? '—' }}</span>
          </div>
          <div class="mt-6 h-2 w-full overflow-hidden rounded-full bg-white/10">
            <div
              class="h-full rounded-full bg-gradient-to-r from-brand-400 to-teal-400 transition-[width] duration-700"
              :style="{ width: `${percent}%` }"
            />
          </div>
          <div class="mt-3 flex items-center justify-between text-[12px] text-white/50">
            <span>报到完成率 {{ percent }}%</span>
            <span>待核验 {{ data?.metrics.submitted ?? 0 }} · 待审材料 {{ data?.pending_materials ?? 0 }}</span>
          </div>
        </div>

        <div class="grid grid-cols-2 gap-4">
          <div class="rounded-2xl border border-white/10 bg-white/[0.03] p-5">
            <p class="text-[11px] uppercase tracking-[0.2em] text-white/40">今日预约</p>
            <p class="num mt-2 text-[34px] font-semibold">{{ data?.queue.today_total ?? 0 }}</p>
            <p class="mt-1 text-[11px] text-white/40">排队 {{ data?.queue.waiting ?? 0 }} 人</p>
          </div>
          <div class="rounded-2xl border border-white/10 bg-white/[0.03] p-5">
            <p class="text-[11px] uppercase tracking-[0.2em] text-white/40">当前叫号</p>
            <p class="num mt-2 text-[34px] font-semibold text-teal-300">
              {{ data?.queue.current?.queue_no ?? '—' }}
            </p>
            <p class="mt-1 text-[11px] text-white/40">请留意现场广播</p>
          </div>
          <div class="col-span-2 rounded-2xl border border-white/10 bg-white/[0.03] p-5">
            <div class="flex items-center gap-2 text-[11px] uppercase tracking-[0.2em] text-white/40">
              <Users class="h-3.5 w-3.5" />
              院系报到排行
            </div>
            <div class="mt-3 space-y-2">
              <div v-for="d in (data?.metrics.by_department || []).slice(0, 5)" :key="d.name">
                <div class="flex items-center justify-between text-[12px]">
                  <span class="truncate text-white/70">{{ d.name }}</span>
                  <span class="num text-white/50">{{ d.checked_in }}/{{ d.total }}</span>
                </div>
                <div class="mt-1 h-1.5 w-full overflow-hidden rounded-full bg-white/10">
                  <div
                    class="h-full rounded-full bg-gradient-to-r from-brand-400/80 to-teal-400/80"
                    :style="{ width: `${(d.total / maxDept) * 100}%` }"
                  />
                </div>
              </div>
              <p v-if="!data?.metrics.by_department?.length" class="text-[12px] text-white/30">暂无数据</p>
            </div>
          </div>
        </div>
      </section>

      <!-- 环节积压 + 播报 -->
      <section class="mt-6 grid gap-6 lg:grid-cols-[1fr_1.2fr]">
        <div class="rounded-2xl border border-white/10 bg-white/[0.03] p-6">
          <p class="text-[11px] uppercase tracking-[0.2em] text-white/40">环节积压（待核验）</p>
          <div class="mt-4 grid grid-cols-2 gap-3">
            <div
              v-for="item in data?.metrics.node_backlog || []"
              :key="item.name"
              class="rounded-xl border border-white/10 px-3 py-2.5"
            >
              <p class="num text-[22px] font-semibold" :class="backlogTone(item.count)">{{ item.count }}</p>
              <p class="mt-0.5 truncate text-[11.5px] text-white/50">{{ item.name }}</p>
            </div>
          </div>
          <p v-if="!data?.metrics.node_backlog?.length" class="mt-4 text-[12px] text-white/30">
            暂无积压，现场通畅
          </p>
        </div>

        <div class="rounded-2xl border border-white/10 bg-white/[0.03] p-6">
          <p class="text-[11px] uppercase tracking-[0.2em] text-white/40">实时核销播报</p>
          <div class="mt-4 space-y-2">
            <div
              v-for="item in data?.recent || []"
              :key="item.id"
              class="flex items-center justify-between rounded-lg bg-white/[0.04] px-3 py-2"
            >
              <p class="truncate text-[13px] text-white/80">
                {{ item.student_name }} <span class="text-white/35">·</span> {{ item.node_name }}
              </p>
              <span class="num shrink-0 text-[11px] text-white/35">{{ fmtTime(item.created_at) }}</span>
            </div>
            <p v-if="!data?.recent?.length" class="text-[12px] text-white/30">等待第一条核销记录…</p>
          </div>
        </div>
      </section>

      <p v-if="loading" class="mt-6 text-center text-[12px] text-white/30">数据加载中…</p>
      <p v-else class="mt-6 text-center text-[11px] text-white/25">
        每 10 秒自动刷新 · 数据来自本校迎新库
      </p>
    </main>
  </div>
</template>
