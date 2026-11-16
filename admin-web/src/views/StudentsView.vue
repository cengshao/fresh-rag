<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import {
  BadgeCheck, CircleCheck, CircleX, Download, FileSpreadsheet, Search, Upload, X,
} from 'lucide-vue-next'
import PageHeader from '@/components/PageHeader.vue'
import DataTable from '@/components/DataTable.vue'
import UiButton from '@/components/ui/UiButton.vue'
import UiBadge from '@/components/ui/UiBadge.vue'
import UiModal from '@/components/ui/UiModal.vue'
import { api, type Paged } from '@/lib/api'
import { hasPerm } from '@/lib/auth'
import { currentCampus } from '@/lib/campus'
import { CHECKIN_STATUS, PROGRESS_STATUS, formatDateTime, truncate } from '@/lib/format'
import { shouldShowNodeReview } from '@/lib/review'
import { reportError, toast } from '@/lib/toast'
import type { ColumnSpec, Department, ProgressOverview, Student } from '@/lib/types'

interface ImportResult {
  total: number
  created: number
  updated: number
  failed: number
  errors: { row: number; student_no?: string; message: string }[]
  batch_id: string
}

const rows = ref<Student[]>([])
const total = ref(0)
const page = ref(1)
const loading = ref(true)
const loadError = ref(false)
const canWrite = computed(() => hasPerm('student:write'))
const canReview = computed(() => hasPerm('student:review'))
const keyword = ref('')
const deptFilter = ref('')
const statusFilter = ref('')
const departments = ref<Department[]>([])
const stats = ref<Record<string, unknown>>({})
const importOpen = ref(false)
const importing = ref(false)
const previewing = ref(false)
const importFile = ref<File | null>(null)
const importPreview = ref<ImportResult | null>(null)
const importResult = ref<ImportResult | null>(null)
const undoTarget = ref<string>('')
const undoing = ref(false)
const importView = computed(() => importResult.value || importPreview.value)

const resetTarget = ref<Student | null>(null)
const resetting = ref(false)

const detailOpen = ref(false)
const detail = ref<Student | null>(null)
const progress = ref<ProgressOverview | null>(null)
const materials = ref<{ id: string; label: string; file_name: string; url: string; status: string; review_comment: string; node_id: string | null }[]>([])
const detailLoading = ref(false)
const reviewing = ref('')

/** 每个环节还有多少份材料待审：直接解释「环节为什么还是待核验」 */
const pendingByNode = computed<Record<string, number>>(() => {
  const map: Record<string, number> = {}
  for (const row of materials.value) {
    if (row.status !== 'pending' || !row.node_id) continue
    map[row.node_id] = (map[row.node_id] || 0) + 1
  }
  return map
})

const columns: ColumnSpec[] = [
  { key: 'student_no', label: '学号', width: '130px', mono: true },
  { key: 'name', label: '姓名', width: '100px' },
  { key: 'department_name', label: '院系', max: 16 },
  { key: 'class_name', label: '班级', width: '130px' },
  { key: 'dorm_name', label: '宿舍', max: 14 },
  { key: 'progress_percent', label: '完成度', width: '150px' },
  { key: 'checkin_status', label: '状态', width: '100px' },
  { key: 'activation', label: '账号', width: '96px' },
]

const statCards = computed(() => [
  { label: '应报到', value: (stats.value.total as number) ?? 0, tone: 'text-ink-900' },
  { label: '已完成', value: (stats.value.checked_in as number) ?? 0, tone: 'text-emerald-600' },
  { label: '办理中', value: (stats.value.in_progress as number) ?? 0, tone: 'text-amber-600' },
  { label: '待审材料', value: (stats.value.pending_review as number) ?? 0, tone: 'text-brand-600' },
])

async function load(): Promise<void> {
  loading.value = true
  loadError.value = false
  try {
    const data = await api.get<Paged<Student>>('/admin/students', {
      page: page.value,
      size: 20,
      q: keyword.value || undefined,
      campus_id: currentCampus.value?.id,
      department_id: deptFilter.value || undefined,
      checkin_status: statusFilter.value || undefined,
    })
    rows.value = data.items
    total.value = data.total
  } catch (err) {
    reportError(err, '加载新生列表失败')
    loadError.value = true
  } finally {
    loading.value = false
  }
}

async function loadMeta(): Promise<void> {
  if (!currentCampus.value) return
  try {
    const [ds, st] = await Promise.all([
      api.get<Paged<Department>>('/admin/school/departments', { campus_id: currentCampus.value.id, size: 100 }),
      api.get<Record<string, unknown>>('/admin/students/stats', { campus_id: currentCampus.value.id }),
    ])
    departments.value = ds.items
    stats.value = st
  } catch (err) {
    console.error('[students] 加载统计失败', err)
  }
}

async function doResetActivation(): Promise<void> {
  if (!resetTarget.value) return
  resetting.value = true
  try {
    await api.post(`/admin/students/${resetTarget.value.id}/reset-activation`)
    toast.success('已重置为待激活', `${resetTarget.value.name} 需重新激活账号`)
    resetTarget.value = null
    await load()
  } catch (err) {
    reportError(err, '重置失败')
  } finally {
    resetting.value = false
  }
}

let timer: number | undefined
function onSearch(): void {
  window.clearTimeout(timer)
  timer = window.setTimeout(() => {
    page.value = 1
    load()
  }, 280)
}

async function openDetail(row: Record<string, unknown>): Promise<void> {
  detailOpen.value = true
  detail.value = row as unknown as Student
  detailLoading.value = true
  progress.value = null
  materials.value = []
  try {
    await refreshDetail()
  } catch (err) {
    reportError(err, '加载报到详情失败')
  } finally {
    detailLoading.value = false
  }
}

/** 详情区的进度与材料必须一起刷新：材料通过会联动环节状态 */
async function refreshDetail(): Promise<void> {
  if (!detail.value) return
  const [p, m] = await Promise.all([
    api.get<ProgressOverview>(`/admin/students/${detail.value.id}/progress`),
    api.get<typeof materials.value>(`/admin/students/${detail.value.id}/materials`),
  ])
  progress.value = p
  materials.value = m
}

const pendingMaterials = computed(() => materials.value.filter((m) => m.status === 'pending'))
const approvingAll = ref(false)

async function approveAllMaterials(): Promise<void> {
  if (!pendingMaterials.value.length || !detail.value) return
  const targets = pendingMaterials.value.slice()
  approvingAll.value = true
  try {
    for (const row of targets) {
      await api.post(`/admin/students/materials/${row.id}/review`, {
        status: 'approved',
        comment: '',
      })
    }
    await refreshDetail()
    await load()
    await loadMeta()
    toast.success(
      `已通过 ${targets.length} 份材料`,
      '必填材料齐全的环节已自动核验，新生可继续下一步',
    )
  } catch (err) {
    reportError(err, '批量审核材料失败')
    await refreshDetail().catch(() => undefined)
  } finally {
    approvingAll.value = false
  }
}

async function reviewNode(nodeId: string, status: 'verified' | 'rejected'): Promise<void> {
  if (!detail.value) return
  let reason = ''
  if (status === 'rejected') {
    reason = (window.prompt('请填写驳回原因，便于新生修改：') || '').trim()
    if (!reason) {
      toast.error('请填写驳回原因', '新生需要知道要补什么')
      return
    }
    if (reason.length > 200) {
      toast.error('驳回原因过长', '请控制在 200 个字符以内')
      return
    }
  }
  reviewing.value = nodeId
  try {
    progress.value = await api.post<ProgressOverview>(
      `/admin/students/${detail.value.id}/nodes/${nodeId}/review`,
      { status, reason },
    )
    toast.success(status === 'verified' ? '环节已通过' : '已驳回并通知新生')
    await load()
    await loadMeta()
  } catch (err) {
    reportError(err, '审核失败')
  } finally {
    reviewing.value = ''
  }
}

async function reviewMaterial(id: string, status: 'approved' | 'rejected'): Promise<void> {
  let comment = ''
  if (status === 'rejected') {
    comment = (window.prompt('请填写材料驳回原因：') || '').trim()
    if (!comment) {
      toast.error('请填写驳回原因')
      return
    }
    if (comment.length > 200) {
      toast.error('驳回原因过长', '请控制在 200 个字符以内')
      return
    }
  }
  const nodeId = materials.value.find((m) => m.id === id)?.node_id || ''
  reviewing.value = id
  try {
    await api.post(`/admin/students/materials/${id}/review`, { status, comment })
    // 必填材料全部通过时后端会自动核验环节，这里必须同时刷新流程区，
    // 否则界面还停在「待核验」，看起来像审核没生效
    await refreshDetail()
    await load()
    await loadMeta()
    const node = progress.value?.items.find((i) => i.node_id === nodeId)
    if (status === 'approved' && node?.status === 'verified') {
      toast.success('材料已全部通过', `「${node.name}」已自动核验通过，新生可继续下一步`)
      return
    }
    toast.success(status === 'approved' ? '材料已通过' : '材料已驳回')
  } catch (err) {
    reportError(err, '材料审核失败')
  } finally {
    reviewing.value = ''
  }
}

function openImport(): void {
  importFile.value = null
  importPreview.value = null
  importResult.value = null
  importOpen.value = true
}

function pickImport(e: Event): void {
  const input = e.target as HTMLInputElement
  const file = input.files?.[0] || null
  importPreview.value = null
  importResult.value = null
  if (!file) {
    importFile.value = null
    return
  }
  const ext = file.name.split('.').pop()?.toLowerCase() || ''
  if (!['xlsx', 'csv'].includes(ext)) {
    toast.error('文件格式不支持', '请上传 .xlsx 或 .csv 名单文件')
    input.value = ''
    importFile.value = null
    return
  }
  if (!file.size) {
    toast.error('文件是空的', '请检查导出的名单文件')
    input.value = ''
    importFile.value = null
    return
  }
  if (file.size > 20 * 1024 * 1024) {
    toast.error('名单文件过大', '单个文件不能超过 20MB，请拆分后分批导入')
    input.value = ''
    importFile.value = null
    return
  }
  importFile.value = file
  void doPreview()
}

function importForm(): FormData | null {
  if (!importFile.value || !currentCampus.value) return null
  const form = new FormData()
  form.append('campus_id', currentCampus.value.id)
  form.append('file', importFile.value)
  return form
}

async function doPreview(): Promise<void> {
  const form = importForm()
  if (!form) {
    toast.error('请选择名单文件')
    return
  }
  previewing.value = true
  try {
    importPreview.value = await api.upload<ImportResult>('/admin/students/import/preview', form)
    toast.info(
      `预检完成：将新增 ${importPreview.value.created}，更新 ${importPreview.value.updated}，${importPreview.value.failed} 行有问题`,
    )
  } catch (err) {
    reportError(err, '预检失败')
  } finally {
    previewing.value = false
  }
}

async function doImport(): Promise<void> {
  const form = importForm()
  if (!form) {
    toast.error('请选择名单文件')
    return
  }
  importing.value = true
  importResult.value = null
  try {
    const res = await api.upload<ImportResult>('/admin/students/import', form)
    importResult.value = res
    importPreview.value = null
    toast.success(`导入完成：新增 ${res?.created ?? 0}，更新 ${res?.updated ?? 0}`)
    await load()
    await loadMeta()
  } catch (err) {
    reportError(err, '导入失败')
  } finally {
    importing.value = false
  }
}

async function downloadErrors(): Promise<void> {
  const form = importForm()
  if (!form) return
  try {
    await api.downloadUpload('/admin/students/import/error-report', form, '导入错误清单.csv')
  } catch (err) {
    reportError(err, '下载错误清单失败')
  }
}

async function undoImport(): Promise<void> {
  if (!undoTarget.value) return
  undoing.value = true
  try {
    const res = await api.post<{ deleted: number; skipped: number }>(
      `/admin/students/import/${undoTarget.value}/undo`,
    )
    undoTarget.value = ''
    importResult.value = null
    importOpen.value = false
    toast.success(
      `已撤销 ${res.deleted} 名新生`,
      res.skipped ? `${res.skipped} 名已激活或已办理，未删除` : '名单已恢复为导入前状态',
    )
    await load()
    await loadMeta()
  } catch (err) {
    reportError(err, '撤销导入失败')
  } finally {
    undoing.value = false
  }
}

function downloadTemplate(): void {
  void api.download('/admin/students/import-template', {}, '新生导入模板.xlsx').catch((err) => {
    reportError(err, '下载模板失败')
  })
}

function exportList(): void {
  void api
    .download('/admin/students/export', { campus_id: currentCampus.value?.id }, '新生报到情况.xlsx')
    .catch((err) => reportError(err, '导出失败'))
}

// 校区首次就绪或切换时重新拉院系与统计，否则首屏「院系」下拉为空
watch(
  () => currentCampus.value?.id,
  (id, old) => {
    if (id && id !== old) void loadMeta()
  },
)

watch([() => currentCampus.value?.id, page, deptFilter, statusFilter], (now, before) => {
  const filtersChanged =
    before && (now[0] !== before[0] || now[2] !== before[2] || now[3] !== before[3])
  if (filtersChanged && page.value !== 1) {
    page.value = 1
    return
  }
  void load()
})
onMounted(() => {
  load()
  loadMeta()
})
</script>

<template>
  <div>
    <PageHeader
      eyebrow="Freshman Records"
      title="新生管理"
      description="导入新生名单、查看报到进度、审核材料与现场核验。身份证号等敏感信息已加密存储并脱敏展示。"
    >
      <UiButton v-if="canWrite" variant="outline" size="sm" @click="downloadTemplate">
        <template #icon><FileSpreadsheet class="h-3.5 w-3.5" /></template>
        导入模板
      </UiButton>
      <UiButton variant="outline" size="sm" @click="exportList">
        <template #icon><Download class="h-3.5 w-3.5" /></template>
        导出
      </UiButton>
      <UiButton v-if="canWrite" size="sm" @click="openImport">
        <template #icon><Upload class="h-3.5 w-3.5" /></template>
        导入名单
      </UiButton>
    </PageHeader>

    <div class="mb-4 grid grid-cols-2 gap-3 sm:grid-cols-4">
      <div v-for="c in statCards" :key="c.label" class="card px-4 py-3">
        <p class="text-xs text-slateish-500">{{ c.label }}</p>
        <p class="num mt-1 text-xl font-semibold" :class="c.tone">{{ c.value }}</p>
      </div>
    </div>

    <section class="card overflow-hidden">
      <header class="flex flex-wrap items-center gap-2 border-b border-paper-line px-4 py-3">
        <div class="relative">
          <Search class="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-slateish-400" />
          <input
            v-model="keyword"
            class="field w-56 py-1.5 pl-8 text-[13px]"
            maxlength="40"
            placeholder="学号 / 姓名 / 手机号"
            @input="onSearch"
          />
        </div>
        <select v-model="deptFilter" class="field w-44 cursor-pointer py-1.5 text-[13px]">
          <option value="">全部院系</option>
          <option v-for="d in departments" :key="d.id" :value="d.id">{{ d.name }}</option>
        </select>
        <select v-model="statusFilter" class="field w-36 cursor-pointer py-1.5 text-[13px]">
          <option value="">全部状态</option>
          <option value="not_started">未开始</option>
          <option value="in_progress">办理中</option>
          <option value="checked_in">已完成</option>
        </select>
        <span class="ml-auto text-xs text-slateish-500">共 {{ total }} 名新生</span>
      </header>

      <div v-if="loadError" class="flex flex-col items-center gap-2 px-4 py-16 text-center">
        <p class="text-sm font-medium text-ink-800">加载新生列表失败</p>
        <p class="text-xs text-slateish-400">可能是网络中断或当前账号权限不足</p>
        <UiButton size="sm" variant="outline" @click="load">重新加载</UiButton>
      </div>
      <DataTable
        v-else
        :columns="columns"
        :rows="rows as unknown as Record<string, unknown>[]"
        :loading="loading"
        :page="page"
        :total="total"
        empty-text="还没有新生数据"
        empty-hint="下载导入模板填写名单后上传，或先手动新增一名新生试跑流程。"
        @update:page="page = $event"
      >
        <template #cell-progress_percent="{ row }">
          <div class="flex items-center gap-2">
            <div class="h-1.5 w-20 overflow-hidden rounded-full bg-ink-900/[0.07]">
              <div
                class="h-full rounded-full bg-gradient-to-r from-brand-500 to-teal-500 transition-[width] duration-500"
                :style="{ width: `${(row as unknown as Student).progress_percent}%` }"
              />
            </div>
            <span class="num text-xs text-slateish-500">{{ (row as unknown as Student).progress_percent }}%</span>
          </div>
        </template>

        <template #cell-checkin_status="{ row }">
          <UiBadge
            :tone="CHECKIN_STATUS[(row as unknown as Student).checkin_status]?.tone || 'slate'"
            dot
          >
            {{ CHECKIN_STATUS[(row as unknown as Student).checkin_status]?.label || '未开始' }}
          </UiBadge>
        </template>

        <template #cell-activation="{ row }">
          <UiBadge :tone="(row as unknown as Student).activated_at ? 'green' : 'amber'" dot>
            {{ (row as unknown as Student).activated_at ? '已激活' : '待激活' }}
          </UiBadge>
        </template>

        <template #actions="{ row }">
          <button
            class="rounded-md px-2 py-1 text-[12px] text-brand-600 transition hover:bg-brand-50"
            @click="openDetail(row as Record<string, unknown>)"
          >
            详情
          </button>
          <button
            v-if="(row as unknown as Student).activated_at && canWrite"
            class="rounded-md px-2 py-1 text-[12px] text-amber-700 transition hover:bg-amber-50"
            @click="resetTarget = row as unknown as Student"
          >
            重置激活
          </button>
        </template>
      </DataTable>
    </section>

    <!-- 详情抽屉 -->
    <Teleport to="body">
      <Transition
        enter-active-class="transition duration-250 ease-out"
        enter-from-class="opacity-0"
        leave-active-class="transition duration-150 ease-in"
        leave-to-class="opacity-0"
      >
        <div v-if="detailOpen" class="fixed inset-0 z-50 flex justify-end">
          <div class="absolute inset-0 bg-ink-950/40 backdrop-blur-[2px]" @click="detailOpen = false" />
          <aside class="relative flex h-full w-full max-w-[560px] animate-fade-up flex-col bg-white shadow-lift">
            <header class="flex items-start justify-between border-b border-paper-line px-6 py-4">
              <div>
                <div class="flex items-center gap-2">
                  <h3 class="display text-lg text-ink-900">{{ detail?.name }}</h3>
                  <UiBadge :tone="CHECKIN_STATUS[detail?.checkin_status || '']?.tone || 'slate'" dot>
                    {{ CHECKIN_STATUS[detail?.checkin_status || '']?.label }}
                  </UiBadge>
                </div>
                <p class="num mt-0.5 text-xs text-slateish-500">
                  {{ detail?.student_no }} · {{ detail?.department_name }} · {{ detail?.class_name }}
                </p>
              </div>
              <button class="rounded p-1.5 text-slateish-400 hover:bg-ink-900/5" @click="detailOpen = false">
                <X class="h-4 w-4" />
              </button>
            </header>

            <div class="min-h-0 flex-1 overflow-y-auto px-6 py-4">
              <div v-if="detailLoading" class="space-y-3">
                <div v-for="i in 5" :key="i" class="skeleton h-16 w-full" />
              </div>

              <template v-else>
                <dl class="grid grid-cols-2 gap-x-4 gap-y-2.5 text-[12px]">
                  <div><dt class="text-slateish-400">身份证号</dt><dd class="num mt-0.5 text-ink-800">{{ detail?.id_card_mask }}</dd></div>
                  <div><dt class="text-slateish-400">联系电话</dt><dd class="num mt-0.5 text-ink-800">{{ detail?.phone || '—' }}</dd></div>
                  <div><dt class="text-slateish-400">专业</dt><dd class="mt-0.5 text-ink-800">{{ detail?.major_name || '—' }}</dd></div>
                  <div><dt class="text-slateish-400">宿舍</dt><dd class="mt-0.5 text-ink-800">{{ detail?.dorm_name }} {{ detail?.room_no }}-{{ detail?.bed_no }}</dd></div>
                  <div><dt class="text-slateish-400">生源地</dt><dd class="mt-0.5 text-ink-800">{{ detail?.hometown || '—' }}</dd></div>
                  <div><dt class="text-slateish-400">报到时间</dt><dd class="mt-0.5 text-ink-800">{{ detail?.checkin_at ? formatDateTime(detail.checkin_at) : '—' }}</dd></div>
                </dl>

                <div class="mt-5">
                  <div class="mb-2 flex items-center justify-between">
                    <p class="eyebrow">报到流程</p>
                    <span class="num text-xs text-slateish-500">
                      {{ progress?.completed }}/{{ progress?.total }} · {{ progress?.percent }}%
                    </span>
                  </div>
                  <div class="space-y-1.5">
                    <div
                      v-for="item in progress?.items || []"
                      :key="item.node_id"
                      class="rounded-lg border border-paper-line px-3 py-2"
                    >
                      <div class="flex items-center justify-between gap-2">
                        <div class="min-w-0">
                          <p class="flex items-center gap-1.5 text-[12px] font-medium text-ink-800">
                            <span class="num text-slateish-400">{{ item.order_no }}</span>
                            {{ item.name }}
                            <span v-if="item.material_count" class="tag bg-ink-900/[0.04] text-[10px]">
                              {{ item.material_count }} 份材料
                            </span>
                          </p>
                          <p v-if="item.reject_reason" class="mt-0.5 text-[11px] text-red-500">
                            驳回原因：{{ item.reject_reason }}
                          </p>
                          <p
                            v-else-if="pendingByNode[item.node_id]"
                            class="mt-0.5 text-[11px] text-amber-600"
                          >
                            还有 {{ pendingByNode[item.node_id] }} 份材料待审核，审核通过后本环节自动核验
                          </p>
                        </div>
                        <div class="flex shrink-0 items-center gap-1.5">
                          <UiBadge :tone="PROGRESS_STATUS[item.status]?.tone || 'slate'">
                            {{ PROGRESS_STATUS[item.status]?.label || item.status }}
                          </UiBadge>
                          <template
                            v-if="shouldShowNodeReview(item, pendingByNode, item.node_id)"
                          >
                            <button
                              class="rounded p-1 text-emerald-600 hover:bg-emerald-50 disabled:opacity-40"
                              title="通过"
                              :disabled="reviewing === item.node_id"
                              @click="reviewNode(item.node_id, 'verified')"
                            >
                              <CircleCheck class="h-3.5 w-3.5" />
                            </button>
                            <button
                              class="rounded p-1 text-red-500 hover:bg-red-50 disabled:opacity-40"
                              title="驳回"
                              :disabled="reviewing === item.node_id"
                              @click="reviewNode(item.node_id, 'rejected')"
                            >
                              <CircleX class="h-3.5 w-3.5" />
                            </button>
                          </template>
                        </div>
                      </div>
                      <p v-if="item.form_data && Object.keys(item.form_data).length" class="mt-1 text-xs text-slateish-500">
                        {{ truncate(Object.entries(item.form_data).map(([k, v]) => `${k}:${v}`).join(' · '), 70) }}
                      </p>
                    </div>
                  </div>
                </div>

                <div class="mt-5">
                  <div class="mb-2 flex items-center justify-between gap-2">
                    <p class="eyebrow">提交材料</p>
                    <div class="flex items-center gap-2">
                      <span class="hidden text-[11px] text-slateish-400 sm:inline">
                        必填材料全部通过后，环节自动核验
                      </span>
                      <UiButton
                        v-if="pendingMaterials.length && canReview"
                        size="sm"
                        variant="outline"
                        :loading="approvingAll"
                        @click="approveAllMaterials"
                      >
                        全部通过（{{ pendingMaterials.length }}）
                      </UiButton>
                    </div>
                  </div>
                  <div v-if="!materials.length" class="rounded-lg border border-dashed border-paper-line px-3 py-4 text-center text-xs text-slateish-500">
                    该新生尚未上传材料
                  </div>
                  <div v-else class="space-y-1.5">
                    <div
                      v-for="m in materials"
                      :key="m.id"
                      class="flex items-center justify-between gap-2 rounded-lg border border-paper-line px-3 py-2"
                    >
                      <div class="min-w-0">
                        <a
                          :href="m.url || '#'"
                          target="_blank"
                          rel="noopener"
                          class="truncate text-[12px] font-medium text-brand-600 hover:underline"
                        >
                          {{ m.label || m.file_name }}
                        </a>
                        <p class="truncate text-xs text-slateish-500">{{ m.file_name }}</p>
                      </div>
                      <div class="flex shrink-0 items-center gap-1">
                        <UiBadge
                          :tone="m.status === 'approved' ? 'green' : m.status === 'rejected' ? 'red' : 'amber'"
                        >
                          {{ m.status === 'approved' ? '已通过' : m.status === 'rejected' ? '已驳回' : '待审核' }}
                        </UiBadge>
                        <template v-if="m.status === 'pending' && canReview">
                          <button
                            class="rounded p-1 text-emerald-600 hover:bg-emerald-50 disabled:opacity-40"
                            :disabled="approvingAll"
                            @click="reviewMaterial(m.id, 'approved')"
                          >
                            <CircleCheck class="h-3.5 w-3.5" />
                          </button>
                          <button
                            class="rounded p-1 text-red-500 hover:bg-red-50 disabled:opacity-40"
                            :disabled="approvingAll"
                            @click="reviewMaterial(m.id, 'rejected')"
                          >
                            <CircleX class="h-3.5 w-3.5" />
                          </button>
                        </template>
                      </div>
                    </div>
                  </div>
                </div>
              </template>
            </div>

            <footer class="flex items-center justify-between border-t border-paper-line px-6 py-3">
              <p class="text-xs text-slateish-500">完成度 {{ progress?.percent ?? 0 }}%</p>
              <UiButton variant="outline" size="sm" @click="detailOpen = false">关闭</UiButton>
            </footer>
          </aside>
        </div>
      </Transition>
    </Teleport>

    <!-- 导入 -->
    <UiModal v-model="importOpen" title="批量导入新生名单" subtitle="选文件后会先预检，确认没问题再正式导入" width="md">
      <div class="space-y-4">
        <input
          type="file"
          accept=".xlsx,.csv"
          class="field cursor-pointer py-2 text-[12px] file:mr-3 file:rounded-md file:border-0 file:bg-brand-50 file:px-3 file:py-1 file:text-[12px] file:text-brand-600"
          @change="pickImport"
        />
        <div class="rounded-lg bg-paper-soft px-3 py-2.5 text-[12px] leading-relaxed text-slateish-500">
          必填列：<span class="num text-ink-800">学号、姓名</span>；可选列：性别、身份证号、手机号、院系、专业、班级、宿舍楼、房间号、床位号、生源地。
          学号已存在时按更新处理；院系、专业、宿舍楼必须先在组织架构中建好。
        </div>

        <p v-if="previewing" class="text-[12px] text-brand-600">正在检查名单，请稍候…</p>

        <div v-if="importView" class="rounded-lg border border-paper-line p-3">
          <div class="flex flex-wrap gap-3 text-[13px]">
            <span>总计 <b class="num">{{ importView.total }}</b></span>
            <span class="text-emerald-600">新增 <b class="num">{{ importView.created }}</b></span>
            <span class="text-brand-600">更新 <b class="num">{{ importView.updated }}</b></span>
            <span class="text-red-500">有问题 <b class="num">{{ importView.failed }}</b></span>
          </div>
          <p class="mt-1 text-[11.5px] text-slateish-500">
            {{ importResult ? `正式导入完成，批次号 ${importResult.batch_id}` : '这是预检结果，还没有写入系统；有问题可以先改文件再重新选择。' }}
          </p>
          <ul v-if="importView.errors.length" class="mt-2 max-h-36 space-y-1 overflow-y-auto text-[12px] text-red-600">
            <li v-for="(e, i) in importView.errors" :key="i">
              第 {{ e.row }} 行<template v-if="e.student_no">（{{ e.student_no }}）</template>：{{ e.message }}
            </li>
          </ul>
          <button
            v-if="importView.errors.length"
            class="mt-2 text-[12px] text-brand-600 underline-offset-2 hover:underline"
            @click="downloadErrors"
          >
            下载完整错误清单（CSV）
          </button>
        </div>

        <div v-if="importResult?.created" class="rounded-lg bg-teal-50 px-3 py-2 text-[12px] leading-relaxed text-teal-700">
          本次新建了 {{ importResult.created }} 名新生。如果名单选错了，可以撤销本次导入；已激活或已办理的新生会保留。
        </div>
      </div>
      <template #footer>
        <UiButton variant="ghost" @click="importOpen = false">关闭</UiButton>
        <UiButton
          v-if="importFile && !importResult"
          variant="outline"
          :loading="previewing"
          @click="doPreview"
        >
          重新预检
        </UiButton>
        <UiButton
          v-if="importResult?.created"
          variant="danger"
          @click="undoTarget = importResult.batch_id"
        >
          撤销本次导入
        </UiButton>
        <UiButton v-else :loading="importing" :disabled="!importFile || previewing" @click="doImport">
          <template #icon><BadgeCheck class="h-3.5 w-3.5" /></template>
          确认无误，开始导入
        </UiButton>
      </template>
    </UiModal>

    <UiModal
      :model-value="Boolean(undoTarget)"
      title="撤销本次导入"
      width="sm"
      @update:model-value="undoTarget = ''"
    >
      <p class="text-sm leading-relaxed text-slateish-600">
        将删除本次导入新建的新生，并恢复导入前的名单。已激活账号、已上传材料或已办理环节的新生会被跳过。
      </p>
      <template #footer>
        <UiButton variant="ghost" @click="undoTarget = ''">取消</UiButton>
        <UiButton variant="danger" :loading="undoing" @click="undoImport">确认撤销</UiButton>
      </template>
    </UiModal>

    <!-- 重置为待激活 -->
    <UiModal
      :model-value="Boolean(resetTarget)"
      title="重置为待激活"
      width="sm"
      @update:model-value="resetTarget = null"
    >
      <p class="text-[12.5px] leading-relaxed text-slateish-600">
        将把
        <b class="text-ink-900">{{ resetTarget?.name }}</b>
        <span class="num">（{{ resetTarget?.student_no }}）</span>
        退回「名单已导入、未激活」状态：
      </p>
      <ul class="mt-2.5 list-disc space-y-1 pl-4 text-[12px] leading-relaxed text-slateish-500">
        <li>密码恢复为初始密码（学号后 6 位 + Qm），当前登录会话立即失效</li>
        <li>学生需重新用「姓名 + 身份证后 6 位」激活并设置新密码</li>
        <li>报到进度、材料与床位不受影响</li>
      </ul>
      <template #footer>
        <UiButton variant="ghost" @click="resetTarget = null">取消</UiButton>
        <UiButton :loading="resetting" @click="doResetActivation">确认重置</UiButton>
      </template>
    </UiModal>
  </div>
</template>
