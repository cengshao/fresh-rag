<script setup lang="ts">
/** 申请审批 / 接站名单 / 物资统计。 */
import { computed, onMounted, ref } from 'vue'
import { Check, Download, RefreshCw, Train, X } from 'lucide-vue-next'
import PageHeader from '@/components/PageHeader.vue'
import UiButton from '@/components/ui/UiButton.vue'
import { api } from '@/lib/api'
import { hasPerm } from '@/lib/auth'
import { reportError, toast } from '@/lib/toast'

interface Req {
  id: string
  request_type: string
  type_label: string
  status: string
  form_data: Record<string, unknown>
  review_comment: string
  reviewer_name: string
  created_at: string
  student_id: string
  student_name: string
  student_no: string
  department_name: string
  class_name: string
}
interface Arrival {
  id: string
  student_name: string
  student_no: string
  phone: string
  arrive_at: string
  transport_type: string
  transport_no: string
  station: string
  companions: number
  need_pickup: boolean
  note: string
}
interface Supply {
  total_orders: number
  total_items: number
  by_size: Record<string, number>
  by_department: { department: string; sizes: Record<string, number>; total: number }[]
}

const TABS = [
  { key: 'requests', label: '申请审批' },
  { key: 'arrivals', label: '接站名单' },
  { key: 'supplies', label: '物资统计' },
] as const

const tab = ref<'requests' | 'arrivals' | 'supplies'>('requests')
const statusFilter = ref('pending')
const list = ref<Req[]>([])
const total = ref(0)
const arrivals = ref<{ total: number; pickup_count: number; companions: number; items: Arrival[] } | null>(null)
const supplies = ref<Supply | null>(null)
const loading = ref(false)
const acting = ref('')

const STATUS_LABEL: Record<string, string> = {
  pending: '待审批',
  approved: '已通过',
  rejected: '已退回',
  cancelled: '已撤销',
}

const pendingCount = computed(() => list.value.filter((r) => r.status === 'pending').length)
const canReview = computed(() => hasPerm('student:review'))
const loadError = ref(false)
const page = ref(1)
const loadingMore = ref(false)

async function load(append = false): Promise<void> {
  loading.value = !append
  loadError.value = false
  try {
    if (tab.value === 'requests') {
      const data = await api.get<{ items: Req[]; total: number }>('/admin/requests', {
        status: statusFilter.value,
        page: page.value,
        size: 50,
      })
      list.value = append ? [...list.value, ...data.items] : data.items
      total.value = data.total
    } else if (tab.value === 'arrivals') {
      arrivals.value = await api.get('/admin/requests/arrivals')
    } else {
      supplies.value = await api.get('/admin/requests/supplies')
    }
  } catch (err) {
    reportError(err, '加载失败')
    loadError.value = true
  } finally {
    loading.value = false
  }
}

function resetAndLoad(): void {
  page.value = 1
  void load()
}

async function loadMore(): Promise<void> {
  if (loadingMore.value || list.value.length >= total.value) return
  loadingMore.value = true
  const next = page.value + 1
  page.value = next
  try {
    await load(true)
    // 失败时回退页码，避免下次「加载更多」跳过一整页
    if (loadError.value) page.value = next - 1
  } finally {
    loadingMore.value = false
  }
}

async function review(item: Req, status: 'approved' | 'rejected'): Promise<void> {
  let comment = ''
  if (status === 'rejected') {
    const raw = window.prompt('请填写退回原因（会推送给学生）', '材料不清晰，请重新上传')
    if (raw === null) return
    comment = raw.trim()
    if (!comment) {
      toast.error('请填写退回原因', '学生需要知道要改哪里')
      return
    }
    if (comment.length > 200) {
      toast.error('退回原因过长', '请控制在 200 个字符以内')
      return
    }
  }
  acting.value = item.id
  try {
    await api.post(`/admin/requests/${item.id}/review`, { status, comment })
    toast.success(status === 'approved' ? '已通过' : '已退回')
    await load()
  } catch (err) {
    reportError(err, '审批失败')
  } finally {
    acting.value = ''
  }
}

async function exportArrivals(): Promise<void> {
  try {
    await api.download('/admin/requests/arrivals/export', undefined, 'arrivals.csv')
  } catch (err) {
    reportError(err, '导出失败')
  }
}

function fmt(iso: string): string {
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return iso
  return d.toLocaleString('zh-CN', { month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', hour12: false })
}

onMounted(load)
</script>

<template>
  <div>
    <PageHeader
      eyebrow="SERVICE DESK"
      title="申请与接站"
      description="绿色通道等申请在此审批；接站名单可导出给司机与志愿者；物资统计用于按尺码采购军训服装。"
    >
      <UiButton variant="outline" :loading="loading" @click="load">
        <template #icon><RefreshCw class="h-3.5 w-3.5" /></template>
        刷新
      </UiButton>
      <UiButton v-if="tab === 'arrivals'" @click="exportArrivals">
        <template #icon><Download class="h-3.5 w-3.5" /></template>
        导出名单
      </UiButton>
    </PageHeader>

    <div class="mb-4 flex flex-wrap items-center gap-2">
      <button
        v-for="t in TABS"
        :key="t.key"
        class="rounded-lg border px-3 py-1.5 text-[12px] transition"
        :class="tab === t.key ? 'border-brand-300 bg-brand-50 text-brand-600' : 'border-paper-line bg-white text-slateish-500'"
        @click="tab = t.key; resetAndLoad()"
      >
        {{ t.label }}
      </button>
      <template v-if="tab === 'requests'">
        <span class="mx-1 h-4 w-px bg-paper-line" />
        <button
          v-for="s in ['pending', 'approved', 'rejected', '']"
          :key="s"
          class="rounded-lg px-2.5 py-1 text-[11.5px]"
          :class="statusFilter === s ? 'bg-ink-900 text-white' : 'text-slateish-500'"
          @click="statusFilter = s; resetAndLoad()"
        >
          {{ s ? STATUS_LABEL[s] : '全部' }}
        </button>
        <span v-if="pendingCount" class="tag bg-amber-50 text-[10px] text-amber-700">{{ pendingCount }} 待处理</span>
      </template>
    </div>

    <!-- 申请 -->
    <div v-if="tab === 'requests'" class="card overflow-hidden">
      <table class="w-full text-left">
        <thead>
          <tr class="border-b border-paper-line/70 text-[11px] uppercase tracking-wider text-slateish-400">
            <th class="px-5 py-2.5 font-medium">新生</th>
            <th class="px-3 py-2.5 font-medium">类型</th>
            <th class="px-3 py-2.5 font-medium">申请内容</th>
            <th class="px-3 py-2.5 font-medium">提交时间</th>
            <th class="px-3 py-2.5 font-medium">状态</th>
            <th class="px-5 py-2.5 text-right font-medium">操作</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="item in list" :key="item.id" class="border-b border-paper-line/50 last:border-0">
            <td class="px-5 py-3">
              <p class="text-[12.5px] text-ink-900">{{ item.student_name }}</p>
              <p class="num text-xs text-slateish-500">{{ item.student_no }} · {{ item.department_name }}</p>
            </td>
            <td class="px-3 py-3">
              <span class="tag bg-brand-50 text-[10px] text-brand-600">{{ item.type_label }}</span>
            </td>
            <td class="max-w-[260px] px-3 py-3">
              <p class="truncate text-[11.5px] text-slateish-500">
                {{ Object.entries(item.form_data || {}).map(([k, v]) => `${k}: ${v}`).join(' · ') || '未填写' }}
              </p>
              <p v-if="item.review_comment" class="mt-0.5 truncate text-[10.5px] text-amber-600">
                审核意见：{{ item.review_comment }}
              </p>
            </td>
            <td class="num px-3 py-3 text-[11.5px] text-slateish-500">{{ fmt(item.created_at) }}</td>
            <td class="px-3 py-3">
              <span
                class="tag text-[10px]"
                :class="item.status === 'approved' ? 'bg-teal-50 text-teal-700' : item.status === 'rejected' ? 'bg-red-50 text-red-600' : 'bg-amber-50 text-amber-700'"
              >
                {{ STATUS_LABEL[item.status] }}
              </span>
            </td>
            <td class="px-5 py-3 text-right">
              <div v-if="item.status === 'pending'" class="flex justify-end gap-1.5">
                <button v-if="canReview" class="btn-outline !px-2 !py-1 text-[11px]" :disabled="acting === item.id" @click="review(item, 'approved')">
                  <Check class="h-3 w-3" /> 通过
                </button>
                <button v-if="canReview" class="btn-ghost !px-2 !py-1 text-[11px] text-red-600" :disabled="acting === item.id" @click="review(item, 'rejected')">
                  <X class="h-3 w-3" /> 退回
                </button>
              </div>
              <span v-else class="text-xs text-slateish-500">{{ item.reviewer_name || '—' }}</span>
            </td>
          </tr>
          <tr v-if="loadError">
            <td colspan="6" class="px-5 py-14 text-center text-[12px] text-slateish-500">
              加载申请失败，<button class="text-brand-600 underline" @click="resetAndLoad">点击重试</button>
            </td>
          </tr>
          <tr v-else-if="!list.length">
            <td colspan="6" class="px-5 py-14 text-center text-[12px] text-slateish-400">
              暂无{{ statusFilter ? STATUS_LABEL[statusFilter] : '' }}申请
            </td>
          </tr>
        </tbody>
      </table>
      <div v-if="list.length < total" class="border-t border-paper-line px-5 py-3 text-center">
        <button class="btn-outline !px-3 !py-1.5 text-[12px]" :disabled="loadingMore" @click="loadMore">
          {{ loadingMore ? '加载中…' : `加载更多（已显示 ${list.length}/${total}）` }}
        </button>
      </div>
    </div>

    <!-- 接站 -->
    <div v-else-if="tab === 'arrivals'" class="space-y-4">
      <div class="grid gap-4 sm:grid-cols-3">
        <div class="card p-4">
          <p class="text-xs text-slateish-500">登记行程</p>
          <p class="num mt-1 text-[24px] font-semibold text-ink-900">{{ arrivals?.total ?? 0 }} 人</p>
        </div>
        <div class="card p-4">
          <p class="text-xs text-slateish-500">需要接站</p>
          <p class="num mt-1 text-[24px] font-semibold text-brand-600">{{ arrivals?.pickup_count ?? 0 }} 人</p>
        </div>
        <div class="card p-4">
          <p class="text-xs text-slateish-500">随行家属</p>
          <p class="num mt-1 text-[24px] font-semibold text-teal-600">{{ arrivals?.companions ?? 0 }} 人</p>
        </div>
      </div>
      <div class="card overflow-hidden">
        <table class="w-full text-left">
          <thead>
            <tr class="border-b border-paper-line/70 text-[11px] uppercase tracking-wider text-slateish-400">
              <th class="px-5 py-2.5 font-medium">新生</th>
              <th class="px-3 py-2.5 font-medium">到站时间</th>
              <th class="px-3 py-2.5 font-medium">车次 / 站点</th>
              <th class="px-3 py-2.5 text-right font-medium">随行</th>
              <th class="px-5 py-2.5 text-right font-medium">接站</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="a in arrivals?.items || []" :key="a.id" class="border-b border-paper-line/50 last:border-0">
              <td class="px-5 py-3">
                <p class="text-[12.5px] text-ink-900">{{ a.student_name }}</p>
                <p class="num text-xs text-slateish-500">{{ a.student_no }} · {{ a.phone || '无手机号' }}</p>
              </td>
              <td class="num px-3 py-3 text-[11.5px] text-slateish-500">{{ a.arrive_at ? fmt(a.arrive_at) : '未填写' }}</td>
              <td class="px-3 py-3 text-[11.5px] text-slateish-500">
                <span class="mr-1 inline-flex items-center gap-1 text-brand-600"><Train class="h-3 w-3" />{{ a.transport_no || a.transport_type }}</span>
                {{ a.station }}
              </td>
              <td class="num px-3 py-3 text-right text-[11.5px]">{{ a.companions }}</td>
              <td class="px-5 py-3 text-right">
                <span class="tag text-[10px]" :class="a.need_pickup ? 'bg-brand-50 text-brand-600' : 'bg-paper-soft text-slateish-400'">
                  {{ a.need_pickup ? '需要' : '不需要' }}
                </span>
              </td>
            </tr>
            <tr v-if="!arrivals?.items.length">
              <td colspan="5" class="px-5 py-14 text-center text-[12px] text-slateish-400">还没有新生登记行程</td>
            </tr>
          </tbody>
        </table>
      </div>
    </div>

    <!-- 物资 -->
    <div v-else class="grid gap-4 lg:grid-cols-[320px_1fr]">
      <section class="card p-5">
        <h2 class="text-[14px] font-semibold text-ink-900">尺码分布</h2>
        <p class="mt-0.5 text-xs text-slateish-500">共 {{ supplies?.total_items ?? 0 }} 件，用于采购</p>
        <div class="mt-4 space-y-2">
          <div v-for="(count, size) in supplies?.by_size || {}" :key="size" class="flex items-center gap-2">
            <span class="w-10 text-[12px] text-ink-800">{{ size }}</span>
            <div class="h-2 flex-1 overflow-hidden rounded-full bg-ink-900/[0.05]">
              <div class="h-full rounded-full bg-brand-500" :style="{ width: `${(count / Math.max(1, supplies?.total_items || 1)) * 100}%` }" />
            </div>
            <span class="num w-8 text-right text-[11.5px] text-slateish-500">{{ count }}</span>
          </div>
          <p v-if="!Object.keys(supplies?.by_size || {}).length" class="py-6 text-center text-[12px] text-slateish-400">
            暂无登记
          </p>
        </div>
      </section>

      <section class="card overflow-hidden">
        <div class="border-b border-paper-line/70 px-5 py-3.5">
          <h2 class="text-[14px] font-semibold text-ink-900">按院系统计</h2>
        </div>
        <table class="w-full text-left">
          <thead>
            <tr class="border-b border-paper-line/60 text-[11px] uppercase tracking-wider text-slateish-400">
              <th class="px-5 py-2 font-medium">院系</th>
              <th class="px-3 py-2 font-medium">尺码明细</th>
              <th class="px-5 py-2 text-right font-medium">合计</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="d in supplies?.by_department || []" :key="d.department" class="border-b border-paper-line/50 last:border-0">
              <td class="px-5 py-2.5 text-[12.5px] text-ink-900">{{ d.department }}</td>
              <td class="px-3 py-2.5 text-[11.5px] text-slateish-500">
                {{ Object.entries(d.sizes).map(([k, v]) => `${k}×${v}`).join('、') }}
              </td>
              <td class="num px-5 py-2.5 text-right text-[12.5px]">{{ d.total }}</td>
            </tr>
            <tr v-if="!supplies?.by_department.length">
              <td colspan="3" class="px-5 py-14 text-center text-[12px] text-slateish-400">暂无物资登记</td>
            </tr>
          </tbody>
        </table>
      </section>
    </div>
  </div>
</template>
