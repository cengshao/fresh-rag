<script setup lang="ts">
/**
 * 报到首页：美团式信息服务聚合。
 * 结构：定位栏 → 搜索 → 金刚区 → 进度卡 → 待办 / 公告 / 热门问题 → 校园服务 → 折叠流程
 */
import { computed, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import {
  BedDouble, ChevronDown, ClipboardList, CreditCard, HeartHandshake, Map as MapIcon,
  Phone, Sparkles, Stethoscope, Train, Upload, UtensilsCrossed, Wallet,
} from 'lucide-vue-next'
import TopBar from '@/components/home/TopBar.vue'
import SearchPill from '@/components/home/SearchPill.vue'
import ServiceGrid, { type ServiceItem } from '@/components/home/ServiceGrid.vue'
import ProgressCard from '@/components/home/ProgressCard.vue'
import TodoCard from '@/components/home/TodoCard.vue'
import NoticeCard from '@/components/home/NoticeCard.vue'
import HotQuestionCard from '@/components/home/HotQuestionCard.vue'
import ServiceRail, { type RailItem } from '@/components/home/ServiceRail.vue'
import { api } from '@/lib/api'
import { PROGRESS } from '@/lib/format'
import { loadMe, session } from '@/lib/store'
import type { HomeData, ProgressItem } from '@/lib/types'

const router = useRouter()
const data = ref<HomeData | null>(null)
const loading = ref(true)
const flowOpen = ref(false)

const me = computed(() => session.me)
const badges = computed(() => data.value?.badges)
const items = computed<ProgressItem[]>(() => data.value?.progress?.items || [])

const currentStep = computed<ProgressItem | null>(
  () => items.value.find((i) => i.can_submit) || null,
)
const rejected = computed(() => items.value.some((i) => i.status === 'rejected'))
const allDone = computed(() => items.value.length > 0 && items.value.every(
  (i) => i.status === 'completed' || i.status === 'verified',
))

const countdownText = computed(() => {
  const d = data.value?.countdown_days
  if (d === null || d === undefined) return ''
  if (d > 0) return `距报到还有 ${d} 天`
  if (d === 0) return '今天开始报到'
  if (d >= -10) return `报到第 ${Math.abs(d) + 1} 天`
  return '迎新季进行中'
})

const schoolName = computed(
  () => data.value?.school?.short_name || data.value?.school?.name || me.value?.school?.short_name || '本校',
)
const campusName = computed(() => String(data.value?.campus?.name || ''))

/** 8 个业务入口：材料/缴费按当前环节打「必办」，其余按待办数打角标 */
const services = computed<ServiceItem[]>(() => {
  const mustDo = badges.value?.must_do || []
  const materialBadge = badges.value?.pending_materials
  return [
    { key: 'flow', label: '报到流程', icon: ClipboardList, to: '/flow', primary: true, badge: mustDo.includes('flow') ? '必办' : undefined },
    { key: 'material', label: '材料上传', icon: Upload, to: '/flow', hue: '#F97316', badge: materialBadge ? String(materialBadge) : undefined },
    { key: 'dorm', label: '选宿舍', icon: BedDouble, to: '/dorm', hue: '#0EA5E9' },
    { key: 'payment', label: '缴费', icon: CreditCard, to: '/flow', hue: '#22C55E', badge: mustDo.includes('payment') ? '必办' : undefined },
    { key: 'map', label: '校园地图', icon: MapIcon, to: '/map', hue: '#8B5CF6' },
    { key: 'request', label: '绿色通道', icon: HeartHandshake, to: '/request', hue: '#EC4899', badge: badges.value?.pending_requests ? String(badges.value.pending_requests) : undefined },
    { key: 'arrival', label: '到站登记', icon: Train, to: '/arrival', hue: '#14B8A6' },
    { key: 'chat', label: 'AI 问答', icon: Sparkles, to: '/chat', hue: '#6366F1' },
  ]
})

const railItems = computed<RailItem[]>(() => {
  const hotline = data.value?.school?.hotline || ''
  return [
    { key: 'canteen', label: '食堂', hint: '报到日延长营业', icon: UtensilsCrossed, hue: '#F59E0B', to: '/map' },
    { key: 'clinic', label: '校医院', hint: '体检与就诊', icon: Stethoscope, hue: '#10B981', to: '/map' },
    { key: 'hotline', label: '迎新热线', hint: hotline || '以学校公布为准', icon: Phone, hue: '#3B82F6', href: hotline ? `tel:${hotline}` : undefined, to: hotline ? undefined : '/notices' },
    { key: 'fee', label: '缴费说明', hint: '线上与现场', icon: Wallet, hue: '#8B5CF6', to: '/flow' },
  ]
})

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

function ask(question: string): void {
  router.push({ path: '/chat', query: { q: question } })
}

function openCurrent(): void {
  if (currentStep.value) router.push(`/flow/${currentStep.value.node_id}`)
  else router.push('/flow')
}

onMounted(load)
</script>

<template>
  <div class="min-h-screen bg-paper pb-4">
    <TopBar :school-name="schoolName" :campus-name="campusName" :unread="badges?.unread_messages || 0" />

    <div class="px-4 pb-1 pt-2">
      <SearchPill @submit="ask" />
    </div>

    <ServiceGrid :items="services" class="mt-4" />

    <ProgressCard
      class="mt-4 block"
      :percent="data?.progress?.percent ?? 0"
      :completed="data?.progress?.completed ?? 0"
      :total="data?.progress?.total ?? 0"
      :countdown-text="countdownText"
      @action="openCurrent"
    />

    <TodoCard
      v-if="currentStep || allDone || rejected"
      class="mt-2.5 block"
      :node-name="currentStep?.name || '当前环节'"
      :rejected="rejected"
      :done="allDone"
      :hint="rejected ? '材料被退回，请修改后重新提交' : currentStep?.description || ''"
      @action="openCurrent"
    />

    <section class="mt-2.5 grid grid-cols-2 gap-2.5 px-4">
      <NoticeCard :items="data?.notices || []" @more="router.push('/notices')" />
      <HotQuestionCard :items="data?.hot_faqs || []" @ask="ask" @more="router.push('/chat')" />
    </section>

    <ServiceRail :items="railItems" class="mt-2.5 block" />

    <!-- 折叠流程：Grid 0fr→1fr，不靠 JS 算高度 -->
    <section class="mt-2.5 px-4">
      <div class="card overflow-hidden">
        <button class="flex w-full items-center gap-2 px-3.5 py-3" @click="flowOpen = !flowOpen">
          <h3 class="flex-1 text-left text-[12.5px] font-semibold text-ink-900">
            我的报到流程
            <span class="ml-1 text-[11px] font-normal text-muted-400 tnum">
              {{ data?.progress?.completed ?? 0 }}/{{ data?.progress?.total ?? 0 }}
            </span>
          </h3>
          <ChevronDown
            class="h-4 w-4 text-muted-400 transition-transform duration-300"
            :class="flowOpen ? 'rotate-180' : ''"
          />
        </button>

        <div class="collapse-grid" :class="flowOpen ? 'is-open' : ''">
          <div>
            <ul class="space-y-0.5 px-3.5 pb-3">
              <li v-for="item in items" :key="item.node_id">
                <button
                  class="flex w-full items-center gap-2.5 rounded-lg px-1 py-2 text-left"
                  :disabled="!item.can_submit"
                  @click="router.push(`/flow/${item.node_id}`)"
                >
                  <span
                    class="h-1.5 w-1.5 shrink-0 rounded-full"
                    :style="{
                      background:
                        item.status === 'completed' || item.status === 'verified'
                          ? 'rgb(var(--brand-500))'
                          : item.status === 'rejected'
                            ? '#E5484D'
                            : 'rgb(17 17 16 / 0.18)',
                    }"
                  />
                  <span class="min-w-0 flex-1 truncate text-[12px] text-ink-800">{{ item.name }}</span>
                  <span class="shrink-0 text-[10.5px] text-muted-400">
                    {{ PROGRESS[item.status]?.label || item.status }}
                  </span>
                </button>
              </li>
            </ul>
          </div>
        </div>
      </div>
    </section>

    <p v-if="loading" class="py-6 text-center text-[11px] text-muted-400">正在加载报到信息…</p>
  </div>
</template>
