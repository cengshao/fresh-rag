<script setup lang="ts">
/** 报表与预警：院系完成率、环节漏斗、未报到名单与导出。 */
import { computed, onMounted, ref } from 'vue'
import { AlertTriangle, Download, Filter, RefreshCw } from 'lucide-vue-next'
import PageHeader from '@/components/PageHeader.vue'
import StatCard from '@/components/StatCard.vue'
import UiButton from '@/components/ui/UiButton.vue'
import { api, API_BASE, getToken } from '@/lib/api'
import { reportError } from '@/lib/toast'

interface DeptRow {
  department: string
  total: number
  checked_in: number
  in_progress: number
  not_started: number
  rate: number
  avg_percent: number
}
interface Overview {
  total: number
  checked_in: number
  in_progress: number
  not_started: number
  rate: number
  avg_percent: number
  departments: DeptRow[]
  funnel: { name: string; order_no: number; done: number }[]
  trend: { date: string; count: number }[]
}
interface Risk {
  stage: string
  count: number
  items: {
    student_id: string
    name: string
    student_no: string
    phone: string
    department: string
    class_name: string
    percent: number
    checkin_status: string
  }[]
}

const data = ref<Overview | null>(null)
const risk = ref<Risk | null>(null)
const loading = ref(false)
const onlyRisk = ref(false)

const funnelMax = computed(() => Math.max(1, ...(data.value?.funnel || []).map((f) => f.done)))
const riskRows = computed(() => risk.value?.items || [])

async function load(): Promise<void> {
  loading.value = true
  try {
    const [ov, rk] = await Promise.all([
      api.get<Overview>('/admin/reports/overview'),
      api.get<Risk>('/admin/reports/at-risk'),
    ])
    data.value = ov
    risk.value = rk
  } catch (err) {
    reportError(err, '读取报表失败')
  } finally {
    loading.value = false
  }
}

async function exportCsv(): Promise<void> {
  try {
    const res = await fetch(`${API_BASE}/admin/reports/export`, {
      headers: { Authorization: `Bearer ${getToken()}` },
    })
    if (!res.ok) throw new Error(`导出失败（${res.status}）`)
    const blob = await res.blob()
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = 'report.csv'
    a.click()
    URL.revokeObjectURL(url)
  } catch (err) {
    reportError(err, '导出失败')
  }
}

onMounted(load)
</script>

<template>
  <div>
    <PageHeader
      eyebrow="ANALYTICS"
      title="报表与预警"
      description="按院系查看报到完成率与环节漏斗，定位进度落后院系；未完成度低于 60% 的新生会进入预警名单。"
    >
      <UiButton variant="outline" :loading="loading" @click="load">
        <template #icon><RefreshCw class="h-3.5 w-3.5" /></template>
        刷新
      </UiButton>
      <UiButton @click="exportCsv">
        <template #icon><Download class="h-3.5 w-3.5" /></template>
        导出 CSV
      </UiButton>
    </PageHeader>

    <div class="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
      <StatCard label="应报到" :value="data?.total ?? '—'" unit="人" accent="brand" />
      <StatCard
        label="已报到"
        :value="data?.checked_in ?? '—'"
        unit="人"
        accent="teal"
        :progress="data?.rate ?? 0"
        :hint="`完成率 ${data?.rate ?? 0}%`"
      />
      <StatCard label="办理中" :value="data?.in_progress ?? '—'" unit="人" accent="amber" />
      <StatCard
        label="未开始"
        :value="data?.not_started ?? '—'"
        unit="人"
        accent="ink"
        :hint="`平均完成度 ${data?.avg_percent ?? 0}%`"
      />
    </div>

    <div class="mt-5 grid gap-4 lg:grid-cols-[1.15fr_1fr]">
      <section class="card overflow-hidden">
        <div class="flex items-center justify-between border-b border-paper-line/70 px-5 py-3.5">
          <h2 class="text-[14px] font-semibold text-ink-900">院系完成率</h2>
          <span class="tag bg-paper-soft text-[10px] text-slateish-500">{{ data?.departments.length ?? 0 }} 个院系</span>
        </div>
        <table class="w-full text-left">
          <thead>
            <tr class="border-b border-paper-line/60 text-[11px] uppercase tracking-wider text-slateish-400">
              <th class="px-5 py-2 font-medium">院系</th>
              <th class="px-2 py-2 text-right font-medium">应到</th>
              <th class="px-2 py-2 text-right font-medium">已到</th>
              <th class="px-2 py-2 text-right font-medium">未开始</th>
              <th class="px-5 py-2 text-right font-medium">完成率</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="d in data?.departments || []" :key="d.department" class="border-b border-paper-line/50 last:border-0">
              <td class="px-5 py-2.5 text-[12.5px] text-ink-900">{{ d.department }}</td>
              <td class="num px-2 py-2.5 text-right text-[12.5px]">{{ d.total }}</td>
              <td class="num px-2 py-2.5 text-right text-[12.5px] text-teal-700">{{ d.checked_in }}</td>
              <td class="num px-2 py-2.5 text-right text-[12.5px]" :class="d.not_started ? 'text-amber-600' : 'text-slateish-400'">
                {{ d.not_started }}
              </td>
              <td class="px-5 py-2.5 text-right">
                <div class="flex items-center justify-end gap-2">
                  <div class="h-1.5 w-16 overflow-hidden rounded-full bg-ink-900/[0.06]">
                    <div class="h-full rounded-full bg-brand-500" :style="{ width: `${d.rate}%` }" />
                  </div>
                  <span class="num w-10 text-right text-[11.5px] text-slateish-500">{{ d.rate }}%</span>
                </div>
              </td>
            </tr>
            <tr v-if="!data?.departments.length">
              <td colspan="5" class="px-5 py-12 text-center text-[12px] text-slateish-400">导入新生名单后自动生成</td>
            </tr>
          </tbody>
        </table>
      </section>

      <section class="card p-5">
        <h2 class="text-[14px] font-semibold text-ink-900">环节漏斗</h2>
        <p class="mt-0.5 text-[11px] text-slateish-400">每个环节已通过（核验/完成）的人数</p>
        <div class="mt-4 space-y-2.5">
          <div v-for="f in data?.funnel || []" :key="f.name">
            <div class="flex items-center justify-between text-[12px]">
              <span class="text-ink-800">{{ f.order_no }}. {{ f.name }}</span>
              <span class="num text-slateish-500">{{ f.done }}</span>
            </div>
            <div class="mt-1 h-2 w-full overflow-hidden rounded-full bg-ink-900/[0.05]">
              <div
                class="h-full rounded-full bg-gradient-to-r from-brand-500 to-teal-500"
                :style="{ width: `${(f.done / funnelMax) * 100}%` }"
              />
            </div>
          </div>
          <p v-if="!data?.funnel.length" class="py-8 text-center text-[12px] text-slateish-400">暂无环节数据</p>
        </div>
      </section>
    </div>

    <section class="card mt-5 overflow-hidden">
      <div class="flex items-center justify-between border-b border-paper-line/70 px-5 py-3.5">
        <div class="flex items-center gap-2">
          <AlertTriangle class="h-4 w-4 text-amber-500" />
          <h2 class="text-[14px] font-semibold text-ink-900">未报到预警</h2>
          <span class="tag bg-amber-50 text-[10px] text-amber-700">{{ risk?.count ?? 0 }} 人</span>
          <span class="tag bg-paper-soft text-[10px] text-slateish-500">{{ risk?.stage }}</span>
        </div>
        <button
          class="flex items-center gap-1 text-[11.5px]"
          :class="onlyRisk ? 'text-brand-600' : 'text-slateish-400'"
          @click="onlyRisk = !onlyRisk"
        >
          <Filter class="h-3.5 w-3.5" />
          {{ onlyRisk ? '显示全部预警' : '只看未开始' }}
        </button>
      </div>
      <div class="max-h-[360px] overflow-y-auto">
        <table class="w-full text-left">
          <thead class="sticky top-0 bg-white">
            <tr class="border-b border-paper-line/60 text-[11px] uppercase tracking-wider text-slateish-400">
              <th class="px-5 py-2 font-medium">新生</th>
              <th class="px-3 py-2 font-medium">院系班级</th>
              <th class="px-3 py-2 font-medium">联系电话</th>
              <th class="px-3 py-2 text-right font-medium">完成度</th>
              <th class="px-5 py-2 text-right font-medium">状态</th>
            </tr>
          </thead>
          <tbody>
            <tr
              v-for="s in riskRows.filter((x) => !onlyRisk || x.percent === 0)"
              :key="s.student_id"
              class="border-b border-paper-line/50 last:border-0"
            >
              <td class="px-5 py-2.5">
                <span class="mr-2 inline-block h-1.5 w-1.5 rounded-full bg-amber-500 align-middle" />
                <span class="text-[12.5px] text-ink-900">{{ s.name }}</span>
                <span class="num ml-1.5 text-[11px] text-slateish-400">{{ s.student_no }}</span>
              </td>
              <td class="px-3 py-2.5 text-[12px] text-slateish-500">{{ s.department }} {{ s.class_name }}</td>
              <td class="num px-3 py-2.5 text-[12px] text-slateish-500">{{ s.phone || '—' }}</td>
              <td class="num px-3 py-2.5 text-right text-[12px]">{{ s.percent }}%</td>
              <td class="px-5 py-2.5 text-right">
                <span class="tag bg-paper-soft text-[10px] text-slateish-500">
                  {{ s.checkin_status === 'in_progress' ? '办理中' : '未开始' }}
                </span>
              </td>
            </tr>
            <tr v-if="!riskRows.filter((x) => !onlyRisk || x.percent === 0).length">
              <td colspan="5" class="px-5 py-12 text-center text-[12px] text-slateish-400">没有命中预警的新生</td>
            </tr>
          </tbody>
        </table>
      </div>
    </section>
  </div>
</template>
