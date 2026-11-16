<script setup lang="ts">
/** 电子报到单：60 秒动态二维码 + 学号，供现场工作人员核验。 */
import { computed, onMounted, onUnmounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ArrowLeft, Check, RefreshCw } from 'lucide-vue-next'
import { api } from '@/lib/api'
import { reportError } from '@/lib/store'

interface NodeItem {
  node_id: string
  name: string
  status: string
  status_text: string
  need_verify: boolean
}

interface Card {
  token: string
  expires_in: number
  qr_svg: string
  student_no: string
  student_name: string
  department_name: string
  class_name: string
  dorm_name: string
  room_no: string
  bed_no: string
  checkin_status: string
  progress_percent: number
  nodes: NodeItem[]
}

const router = useRouter()
const card = ref<Card | null>(null)
const left = ref(0)
const loading = ref(false)
let ticker: number | undefined

const verifiedNodes = computed(() =>
  (card.value?.nodes || []).filter((n) => n.status === 'verified' || n.status === 'completed'),
)
const expired = computed(() => left.value <= 0)
const progress = computed(() => Math.max(0, Math.min(100, (left.value / (card.value?.expires_in || 60)) * 100)))

async function load(): Promise<void> {
  loading.value = true
  try {
    card.value = await api.get<Card>('/student/checkin/qr')
    left.value = card.value.expires_in
  } catch (err) {
    reportError(err, '获取报到码失败')
  } finally {
    loading.value = false
  }
}

onMounted(() => {
  void load()
  ticker = window.setInterval(() => {
    if (left.value <= 0) return
    left.value -= 1
    // 文案承诺「N 秒后自动刷新」，归零时主动换一张码，避免现场卡在过期页
    if (left.value === 0) void load()
  }, 1000)
})

onUnmounted(() => {
  if (ticker) window.clearInterval(ticker)
})
</script>

<template>
  <div class="min-h-screen bg-paper-soft pb-8">
    <header class="flex items-center gap-2 px-4 pt-5">
      <button class="rounded-lg p-1.5 text-muted-500 active:bg-ink-900/5" @click="router.back()">
        <ArrowLeft class="h-[18px] w-[18px]" />
      </button>
      <h1 class="text-[16px] font-semibold text-ink-900">电子报到单</h1>
      <button class="ml-auto flex items-center gap-1 text-[12px] text-brand-600" @click="load">
        <RefreshCw class="h-3.5 w-3.5" :class="loading ? 'animate-spin' : ''" />
        刷新
      </button>
    </header>

    <div class="px-4 pt-3">
      <div
        class="overflow-hidden rounded-[20px] text-white shadow-[0_18px_40px_-24px_rgba(11,18,32,0.6)]"
        :style="{ background: 'linear-gradient(150deg,#1E5EFF 0%, #0B2A76 70%, #070C16 100%)' }"
      >
        <div class="px-5 pt-5">
          <p class="text-[10px] uppercase tracking-[0.28em] text-white/50">Check-in Pass</p>
          <p class="mt-1 text-[20px] font-semibold">{{ card?.student_name || '—' }}</p>
          <p class="mt-0.5 text-[11.5px] text-white/60">
            {{ card?.department_name || '—' }}<template v-if="card?.class_name"> · {{ card.class_name }}</template>
          </p>
        </div>

        <div class="mx-5 mt-4 rounded-2xl bg-white p-4">
          <div v-if="card && !expired" class="flex justify-center">
            <img :src="card.qr_svg" alt="报到二维码" class="h-[210px] w-[210px]" />
          </div>
          <div v-else class="grid h-[210px] place-items-center">
            <div class="text-center">
              <p class="text-[13px] text-ink-800">二维码已过期</p>
              <p class="mt-1 text-xs text-muted-500">点击下方按钮刷新后再出示</p>
              <button class="btn-primary mt-3 !py-2 text-[12px]" @click="load">重新生成</button>
            </div>
          </div>

          <div class="mt-3 h-1 w-full overflow-hidden rounded-full bg-ink-900/[0.08]">
            <div
              class="h-full rounded-full bg-brand-500 transition-[width] duration-1000 ease-linear"
              :style="{ width: `${progress}%` }"
            />
          </div>
          <p class="mt-2 text-center text-[11.5px] text-muted-500">
            {{ expired ? '已过期，请刷新' : `${left} 秒后自动刷新` }}
          </p>
        </div>

        <div class="grid grid-cols-2 gap-3 px-5 py-4 text-[11.5px]">
          <div>
            <p class="text-white/45">学号</p>
            <p class="num mt-0.5">{{ card?.student_no || '—' }}</p>
          </div>
          <div>
            <p class="text-white/45">床位</p>
            <p class="mt-0.5">
              {{ card?.dorm_name || '未分配' }}
              <span class="num">{{ card?.room_no || '' }}{{ card?.bed_no ? ` · ${card.bed_no}` : '' }}</span>
            </p>
          </div>
        </div>
      </div>

      <p class="mt-3 text-center text-xs text-muted-500">
        向工作人员出示此码，或直接报出学号即可核验
      </p>

      <section class="card mt-4 p-4">
        <div class="flex items-center justify-between">
          <h2 class="text-[13px] font-semibold text-ink-900">已核验环节</h2>
          <span class="tag bg-teal-50 text-[10px] text-teal-700">
            {{ verifiedNodes.length }} / {{ card?.nodes?.length || 0 }}
          </span>
        </div>
        <ul class="mt-2.5 space-y-1.5">
          <li
            v-for="n in verifiedNodes"
            :key="n.node_id"
            class="flex items-center gap-1.5 text-[12px] text-teal-700"
          >
            <Check class="h-3.5 w-3.5" />
            {{ n.name }}
          </li>
          <li v-if="!verifiedNodes.length" class="text-[11.5px] text-muted-400">
            还没有已核验的环节，请到报到点出示此码
          </li>
        </ul>
      </section>
    </div>
  </div>
</template>
