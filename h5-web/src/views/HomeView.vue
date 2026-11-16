<script setup lang="ts">
/**
 * 报到首页：美团式信息服务聚合。
 * 结构：定位栏 → 搜索 → 金刚区 → 进度卡 → 待办 / 公告 / 热门问题 → 校园服务 → 折叠流程
 */
import { computed, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import {
  BedDouble, ChevronDown, ClipboardList, Copy, CreditCard, HeartHandshake, Map as MapIcon,
  Phone, PhoneCall, Sparkles, Stethoscope, Train, Upload, UtensilsCrossed, Wallet,
} from 'lucide-vue-next'
import TopBar from '@/components/home/TopBar.vue'
import SearchPill from '@/components/home/SearchPill.vue'
import ServiceGrid, { type ServiceItem } from '@/components/home/ServiceGrid.vue'
import ProgressCard from '@/components/home/ProgressCard.vue'
import TodoCard from '@/components/home/TodoCard.vue'
import NoticeCard from '@/components/home/NoticeCard.vue'
import HotQuestionCard from '@/components/home/HotQuestionCard.vue'
import ServiceRail, { type RailItem } from '@/components/home/ServiceRail.vue'
import InfoSheet from '@/components/home/InfoSheet.vue'
import { api } from '@/lib/api'
import { PROGRESS, normalizeTel, telHref } from '@/lib/format'
import { loadMe, pushToast, session } from '@/lib/store'
import type { HomeData, ProgressItem } from '@/lib/types'

const router = useRouter()
const data = ref<HomeData | null>(null)
const loading = ref(true)
const loadError = ref(false)
const flowOpen = ref(false)
const sheet = ref<'' | 'hotline' | 'fee'>('')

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

const hotline = computed(() => String(data.value?.school?.hotline || '').trim())
const hotlineTel = computed(() => telHref(hotline.value))
const serviceHours = computed(() => String(data.value?.school?.service_hours || '').trim())

/** 缴费说明取流程里的缴费环节配置，没有配置时给一份通用口径 */
const payNode = computed<ProgressItem | null>(
  () => items.value.find((i) => i.node_type === 'payment') || null,
)
const paid = computed(() => ['completed', 'verified'].includes(payNode.value?.status || ''))
const feeAmount = computed(() => Number(payNode.value?.config?.amount || 0))
const feeChannel = computed(() => String(payNode.value?.config?.pay_channel || '线上支付 / 现场缴费'))

const railItems = computed<RailItem[]>(() => [
  { key: 'canteen', label: '食堂', hint: '报到日延长营业', icon: UtensilsCrossed, hue: '#F59E0B', to: '/map' },
  { key: 'clinic', label: '校医院', hint: '体检与就诊', icon: Stethoscope, hue: '#10B981', to: '/map' },
  { key: 'hotline', label: '迎新热线', hint: hotline.value || '以学校公布为准', icon: Phone, hue: '#3B82F6' },
  { key: 'fee', label: '缴费说明', hint: feeAmount.value ? `应缴 ¥${feeAmount.value.toLocaleString()}` : '线上与现场', icon: Wallet, hue: '#8B5CF6' },
])

function onRailSelect(item: RailItem): void {
  if (item.key === 'hotline' || item.key === 'fee') sheet.value = item.key
}

async function copyHotline(): Promise<void> {
  const tel = normalizeTel(hotline.value)
  if (!tel) return
  try {
    await navigator.clipboard.writeText(tel)
    pushToast('号码已复制', tel, 'success')
  } catch {
    pushToast('复制失败，请手动记录', tel, 'error')
  }
}

function goPay(): void {
  sheet.value = ''
  const node = payNode.value
  if (node && !paid.value) router.push(`/flow/${node.node_id}`)
  else router.push('/flow')
}

async function load(): Promise<void> {
  loading.value = true
  try {
    await loadMe()
    data.value = await api.get<HomeData>('/student/home')
  } catch (err) {
    console.error('[home] 加载失败', err)
    loadError.value = true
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
    <div
      v-if="loadError"
      class="mx-4 mt-3 flex items-center justify-between gap-2 rounded-xl border border-red-100 bg-red-50 px-3.5 py-2.5 text-[11.5px] text-red-600"
    >
      <span>加载失败，可能是网络中断，请重试</span>
      <button class="shrink-0 underline" @click="load">重新加载</button>
    </div>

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

    <ServiceRail :items="railItems" class="mt-2.5 block" @select="onRailSelect" />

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
                  <span class="shrink-0 text-[11.5px] text-muted-500">
                    {{ PROGRESS[item.status]?.label || item.status }}
                  </span>
                </button>
              </li>
            </ul>
          </div>
        </div>
      </div>
    </section>

    <p v-if="loading" class="py-6 text-center text-xs text-muted-500">正在加载报到信息…</p>

    <!-- 迎新热线 -->
    <InfoSheet
      :open="sheet === 'hotline'"
      title="迎新热线"
      :subtitle="serviceHours ? `服务时间 ${serviceHours}` : '报到期间如遇问题，可直接致电学校迎新办'"
      @close="sheet = ''"
    >
      <template #icon>
        <span class="grid h-9 w-9 place-items-center rounded-full bg-brand-50 text-brand-600">
          <PhoneCall class="h-4 w-4" />
        </span>
      </template>

      <div v-if="hotline" class="rounded-2xl bg-paper-soft px-4 py-4 text-center">
        <p class="text-[11px] text-muted-500">学校迎新热线</p>
        <p class="num mt-1 text-[24px] font-semibold tracking-wide text-ink-900">{{ hotline }}</p>
      </div>
      <div v-else class="rounded-2xl bg-amber-50 px-4 py-3.5 text-[11.5px] leading-relaxed text-amber-700">
        学校暂未公布迎新热线。可先在「AI 助手」中提问，或到报到点咨询辅导员与迎新志愿者。
      </div>

      <ul class="mt-3 space-y-1.5 text-[11.5px] leading-relaxed text-muted-600">
        <li>· 账号激活、材料审核、缴费状态等问题均可致电咨询。</li>
        <li>· 报到高峰时段线路较忙，建议先看「通知公告」里的常见问题。</li>
      </ul>

      <template #footer>
        <div class="flex gap-2">
          <a
            v-if="hotlineTel"
            :href="hotlineTel"
            class="btn-primary !w-auto flex-1"
          >
            拨打 {{ hotline }}
          </a>
          <button
            v-if="hotline"
            type="button"
            class="btn-primary !w-auto shrink-0 !bg-white px-4 !text-brand-600 ring-1 ring-brand-200"
            @click="copyHotline"
          >
            <Copy class="h-3.5 w-3.5" />复制
          </button>
          <RouterLink
            v-else
            to="/chat"
            class="btn-primary !w-auto flex-1"
            @click="sheet = ''"
          >
            去 AI 助手问问
          </RouterLink>
        </div>
      </template>
    </InfoSheet>

    <!-- 缴费说明 -->
    <InfoSheet
      :open="sheet === 'fee'"
      title="缴费说明"
      :subtitle="paid ? '你已完成缴费登记，以下为收费标准与缴费方式说明' : '学费、住宿费与代收费按学校标准一次性缴纳'"
      @close="sheet = ''"
    >
      <template #icon>
        <span class="grid h-9 w-9 place-items-center rounded-full bg-emerald-50 text-emerald-600">
          <Wallet class="h-4 w-4" />
        </span>
      </template>

      <div class="rounded-2xl bg-gradient-to-br from-ink-800 to-ink-950 px-4 py-4 text-white">
        <p class="text-[11px] text-white/60">应缴金额</p>
        <p class="num mt-1 text-[26px] font-semibold leading-none">
          <template v-if="feeAmount">¥ {{ feeAmount.toLocaleString() }}</template>
          <span v-else class="font-sans text-[15px] font-medium text-white/85">以学校通知为准</span>
        </p>
        <p class="mt-2 text-[11px] text-white/55">
          {{ feeChannel }}<span v-if="paid" class="ml-2 text-emerald-300">已缴费登记</span>
        </p>
      </div>

      <ul class="mt-3 space-y-2 text-[11.5px] leading-relaxed text-muted-600">
        <li>· 缴费入口在「报到流程」的「{{ payNode?.name || '费用缴纳' }}」环节，按页面提示完成即可。</li>
        <li>· 报到当天也可在报到点财务窗口现场缴费，现场缴费后由老师登记。</li>
        <li>· 已申请绿色通道（助学贷款、缓缴）的同学，可先办理入学，缴费时间以学校通知为准。</li>
        <li>· 缴费状态一般实时同步；如长时间显示未缴费，请致电迎新热线核对。</li>
      </ul>

      <template #footer>
        <button type="button" class="btn-primary" @click="goPay">
          {{ paid ? '查看报到流程' : payNode ? '前往缴费' : '查看报到流程' }}
        </button>
      </template>
    </InfoSheet>
  </div>
</template>
