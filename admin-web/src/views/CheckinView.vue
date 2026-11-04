<script setup lang="ts">
/** 现场核销台：扫码/输码 → 学生信息 → 一键核验。 */
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import {
  CheckCircle2, Clock, Hash, Printer, RefreshCw, ScanLine, UserRound, X,
} from 'lucide-vue-next'
import PageHeader from '@/components/PageHeader.vue'
import UiButton from '@/components/ui/UiButton.vue'
import { api } from '@/lib/api'
import {
  ROSTER_TTL_MS, findStudent, flushQueue, isNetworkError, loadRoster, markLocalVerified,
  enqueue, queueCount, refreshRoster, rosterAgeMs, type RosterStudent,
} from '@/lib/offline-roster'
import { printSheet } from '@/lib/print-sheet'
import { currentSchool } from '@/lib/school'
import { reportError, toast } from '@/lib/toast'

interface NodeItem {
  node_id: string
  code: string
  name: string
  node_type: string
  status: string
  status_text: string
  need_verify: boolean
  can_confirm: boolean
  blocked_by: string[]
}

interface Resolved {
  student: {
    id: string
    student_no: string
    name: string
    gender: string
    department_name: string
    class_name: string
    dorm_name: string
    room_no: string
    bed_no: string
    checkin_status: string
    progress_percent: number
  }
  jti: string
  nodes: NodeItem[]
  operator: string
}

const code = ref('')
const loading = ref(false)
const confirming = ref('')
const error = ref('')
const result = ref<Resolved | null>(null)
const recent = ref<{ id: string; student_name: string; node_name: string; operator_name: string; created_at: string }[]>([])

const pendingNodes = computed(() => (result.value?.nodes || []).filter((n) => n.need_verify))
const doneCount = computed(() => (result.value?.nodes || []).filter((n) => n.status === 'verified' || n.status === 'completed').length)

/* ---------------- 离线兜底状态 ---------------- */
const offline = ref(typeof navigator !== 'undefined' ? !navigator.onLine : false)
const cacheCount = ref(0)
const cacheAgeMin = ref(-1)
const pendingSync = ref(0)
const syncing = ref(false)

function readCacheState(): void {
  const cached = loadRoster()
  cacheCount.value = cached?.items.length || 0
  const age = rosterAgeMs()
  cacheAgeMin.value = Number.isFinite(age) ? Math.floor(age / 60000) : -1
  pendingSync.value = queueCount()
}

function cacheStale(): boolean {
  return cacheAgeMin.value < 0 || cacheAgeMin.value * 60000 > ROSTER_TTL_MS
}

/** 拉取最新名单；失败不影响使用（可能正在断网，就用旧缓存） */
async function syncRoster(silent = false): Promise<void> {
  try {
    const data = await refreshRoster()
    offline.value = false
    readCacheState()
    if (!silent) toast.success(`名单已更新，共 ${data.items.length} 人`)
  } catch (err) {
    offline.value = true
    readCacheState()
    if (!silent) reportError(err, '名单更新失败，继续使用本地缓存')
  }
}

async function syncQueue(): Promise<void> {
  if (syncing.value || !pendingSync.value) return
  syncing.value = true
  try {
    const res = await flushQueue()
    pendingSync.value = res.remaining
    readCacheState()
    if (res.ok) toast.success(`已补传 ${res.ok} 条核验记录`)
    if (res.failed) toast.error(`${res.failed} 条被服务端拒绝`, '可能已被其他工作人员核验，请人工核对')
    if (!res.remaining) offline.value = false
  } catch (err) {
    reportError(err, '补传失败，稍后重试')
  } finally {
    syncing.value = false
  }
}

/** 断网时用本地缓存拼出与接口一致的返回结构 */
function fromCache(studentNo: string): Resolved | null {
  const hit: RosterStudent | null = findStudent(studentNo)
  if (!hit) return null
  return {
    student: {
      id: hit.student_id,
      student_no: hit.student_no,
      name: hit.name,
      gender: '',
      department_name: hit.department_name,
      class_name: hit.class_name,
      dorm_name: hit.dorm_name,
      room_no: hit.room_no,
      bed_no: hit.bed_no,
      checkin_status: hit.checkin_status,
      progress_percent: hit.progress_percent,
    },
    jti: '',
    nodes: hit.nodes.map((n) => ({
      node_id: n.node_id,
      code: '',
      name: n.name,
      node_type: 'verify',
      status: n.status,
      status_text: '离线缓存，可先行核验',
      need_verify: true,
      can_confirm: true,
      blocked_by: [],
    })),
    operator: '离线模式',
  }
}

function fmtTime(iso: string): string {
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return iso.slice(11, 16)
  return d.toLocaleTimeString('zh-CN', { hour: '2-digit', minute: '2-digit', hour12: false })
}

async function loadRecent(): Promise<void> {
  try {
    const data = await api.get<{ recent: typeof recent.value }>('/admin/checkin/board')
    recent.value = data.recent
  } catch (err) {
    console.error('[checkin] 读取最近核销失败', err)
  }
}

async function resolve(): Promise<void> {
  const q = code.value.trim()
  if (!q) {
    error.value = '请扫描二维码或输入学号'
    return
  }
  // 扫码枪输入的是 JWT（eyJ 开头）；手输的是学号，长度和字符都要卡住
  const isToken = q.startsWith('eyJ')
  if (isToken && q.length < 20) {
    error.value = '报到码不完整，请重新扫码'
    return
  }
  if (!isToken && (q.length < 4 || q.length > 40)) {
    error.value = '学号应为 4-40 位，请核对后重新输入'
    return
  }
  if (!isToken && !/^[A-Za-z0-9_-]+$/.test(q)) {
    error.value = '学号只能包含字母、数字和 - _'
    return
  }
  loading.value = true
  error.value = ''
  try {
    // 扫码枪输入的是 JWT（eyJ 开头），手输的是学号
    const payload = isToken ? { token: q, student_no: '' } : { token: '', student_no: q }
    result.value = await api.post<Resolved>('/admin/checkin/resolve', payload)
    toast.success(`已找到 ${result.value.student.name}`)
  } catch (err) {
    if (isNetworkError(err)) {
      const local = fromCache(q)
      if (local) {
        result.value = local
        offline.value = true
        error.value = ''
        toast.info('当前无网络，已从本地名单读取', '核验会先暂存，恢复后自动补传')
        return
      }
    }
    result.value = null
    error.value = isNetworkError(err)
      ? `网络不可用，且本地名单里没有「${q}」，请确认学号或等待网络恢复`
      : err instanceof Error ? err.message : '查询失败'
  } finally {
    loading.value = false
  }
}

async function confirm(node: NodeItem): Promise<void> {
  if (!result.value) return
  confirming.value = node.node_id
  const raw = code.value.trim()
  const isQr = raw.startsWith('eyJ')
  try {
    const data = await api.post<{ nodes: NodeItem[]; progress_percent: number; checkin_status: string }>(
      '/admin/checkin/confirm',
      {
        student_id: result.value.student.id,
        node_id: node.node_id,
        method: isQr ? 'qr' : 'code',
        // 扫码必须回传原始报到码：服务端验签并做一次性校验
        token: isQr ? raw : '',
      },
    )
    result.value.nodes = data.nodes
    result.value.student.progress_percent = data.progress_percent
    result.value.student.checkin_status = data.checkin_status
    toast.success(`${result.value.student.name} · ${node.name} 已核验`)
    await loadRecent()
  } catch (err) {
    if (isNetworkError(err) && result.value) {
      enqueue({
        student_id: result.value.student.id,
        student_no: result.value.student.student_no,
        student_name: result.value.student.name,
        node_id: node.node_id,
        node_name: node.name,
        method: 'manual',
        jti: '',
      })
      markLocalVerified(result.value.student.id, node.node_id)
      result.value.nodes = (result.value.nodes || []).map((n) =>
        n.node_id === node.node_id ? { ...n, status: 'verified', status_text: '已暂存，待补传' } : n,
      )
      // 进度由 markLocalVerified 统一 +10，避免本地重复累加
      pendingSync.value = queueCount()
      offline.value = true
      toast.info('核验已暂存', '网络恢复后会自动补传，可继续处理下一位')
      return
    }
    reportError(err, '核验失败')
  } finally {
    confirming.value = ''
  }
}

function reset(): void {
  code.value = ''
  result.value = null
  error.value = ''
}

/** 导出纸质核验单：用本地缓存，断网也能打 */
function exportSheet(): void {
  const cached = loadRoster()
  if (!cached?.items.length) {
    toast.error('没有可打印的名单', '请先在联网状态下打开本页完成缓存')
    return
  }
  const opened = printSheet(cached.items, {
    schoolName: currentSchool.value?.name || '本校',
    campusName: '',
    generatedAt: cached.generated_at,
  })
  if (!opened) toast.error('浏览器拦截了新窗口', '请允许弹窗后重试')
}

function handleOnline(): void {
  offline.value = false
  void syncRoster(true)
  void syncQueue()
}

function handleOffline(): void {
  offline.value = true
  readCacheState()
}

onMounted(() => {
  readCacheState()
  // 预热名单：断网时才有东西可查；静默失败，不打断首屏
  void syncRoster(true)
  void loadRecent()
  window.addEventListener('online', handleOnline)
  window.addEventListener('offline', handleOffline)
})

onBeforeUnmount(() => {
  window.removeEventListener('online', handleOnline)
  window.removeEventListener('offline', handleOffline)
})
</script>

<template>
  <div>
    <PageHeader
      eyebrow="ON-SITE CHECK-IN"
      title="现场核销"
      description="扫描新生电子报到单二维码，或直接输入学号，快速确认身份并核验环节。核验结果实时同步到学生端。"
    >
      <UiButton variant="outline" @click="exportSheet">
        <template #icon><Printer class="h-3.5 w-3.5" /></template>
        纸质核验单
      </UiButton>
      <UiButton variant="outline" @click="loadRecent">
        <template #icon><RefreshCw class="h-3.5 w-3.5" /></template>
        刷新记录
      </UiButton>
    </PageHeader>

    <!-- 离线状态条：现场断网时这里是唯一的「系统还能用多久」提示 -->
    <section
      class="mb-3 flex flex-wrap items-center gap-x-4 gap-y-2 rounded-xl px-3.5 py-2.5 text-[12px]"
      :class="offline ? 'bg-amber-50 text-amber-700' : 'bg-paper-soft text-slateish-500'"
    >
      <span class="flex items-center gap-1.5 font-medium">
        <span
          class="h-2 w-2 rounded-full"
          :class="offline ? 'bg-amber-500' : 'bg-teal-500'"
        />
        {{ offline ? '离线模式' : '在线' }}
      </span>

      <span v-if="cacheCount" class="text-slateish-500">
        本地名单 <span class="num">{{ cacheCount }}</span> 人
        <span v-if="cacheAgeMin >= 0"> · {{ cacheAgeMin }} 分钟前更新</span>
        <span v-if="cacheStale()" class="ml-1 text-amber-600">（偏旧，建议联网刷新）</span>
      </span>
      <span v-else class="text-slateish-400">尚未缓存名单，断网将无法查询</span>

      <span v-if="pendingSync" class="font-medium text-amber-600">
        待补传 <span class="num">{{ pendingSync }}</span> 条
      </span>

      <div class="ml-auto flex items-center gap-2">
        <UiButton size="sm" variant="outline" :loading="syncing" @click="syncQueue">
          立即补传
        </UiButton>
        <UiButton size="sm" variant="ghost" @click="syncRoster()">刷新名单</UiButton>
      </div>
    </section>

    <div class="grid gap-4 lg:grid-cols-[minmax(0,1fr)_360px]">
      <div class="space-y-4">
        <!-- 取景框 -->
        <section class="card relative overflow-hidden p-6">
          <div class="pointer-events-none absolute -right-16 -top-20 h-56 w-56 rounded-full bg-brand-500/10 blur-3xl" />
          <div class="relative flex flex-col items-center">
            <div
              class="relative grid h-40 w-40 place-items-center rounded-2xl border-2 border-dashed transition"
              :class="result ? 'border-teal-400 bg-teal-50/40' : 'border-brand-300 bg-brand-50/40'"
            >
              <CheckCircle2 v-if="result" class="h-14 w-14 text-teal-500" />
              <ScanLine v-else class="h-14 w-14 animate-pulse text-brand-500" />
              <span v-if="!result" class="absolute inset-x-6 top-1/2 h-0.5 animate-pulse bg-brand-400/70" />
            </div>
            <p class="mt-4 text-[12px] text-slateish-500">
              {{ result ? '已识别，请核对信息后核验环节' : '将二维码对准扫码枪，或在下方输入学号' }}
            </p>

            <form class="mt-4 flex w-full max-w-lg items-center gap-2" @submit.prevent="resolve">
              <div class="relative flex-1">
                <Hash class="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slateish-400" />
                <input
                  v-model="code"
                  class="field pl-9 text-[15px] tracking-wide"
                  maxlength="2000"
                  placeholder="输入学号，或粘贴报到码"
                  autocomplete="off"
                />
              </div>
              <UiButton type="submit" :loading="loading">查询</UiButton>
              <UiButton v-if="result" variant="outline" @click="reset">
                <template #icon><X class="h-3.5 w-3.5" /></template>
                下一位
              </UiButton>
            </form>

            <p v-if="error" class="mt-3 rounded-lg bg-red-50 px-3 py-2 text-[12px] text-red-600">{{ error }}</p>
          </div>
        </section>

        <!-- 学生与环节 -->
        <section v-if="result" class="card animate-fade-up p-5">
          <div class="flex flex-wrap items-start justify-between gap-3">
            <div class="flex items-center gap-3">
              <span class="grid h-12 w-12 place-items-center rounded-xl bg-gradient-to-br from-brand-500 to-teal-500 text-[16px] font-semibold text-white">
                {{ result.student.name.slice(0, 1) }}
              </span>
              <div>
                <p class="text-[16px] font-semibold text-ink-900">
                  {{ result.student.name }}
                  <span class="num ml-1 text-[12px] font-normal text-slateish-400">{{ result.student.student_no }}</span>
                </p>
                <p class="mt-0.5 text-[12px] text-slateish-500">
                  {{ result.student.department_name || '未分配院系' }} · {{ result.student.class_name || '未分班' }}
                </p>
              </div>
            </div>
            <div class="text-right">
              <p class="num text-[22px] font-semibold text-ink-900">{{ result.student.progress_percent }}%</p>
              <p class="text-xs text-slateish-500">已完成 {{ doneCount }} 个环节</p>
            </div>
          </div>

          <div class="mt-4 grid grid-cols-3 gap-2 rounded-xl bg-paper-soft px-3 py-2.5 text-[12px]">
            <div>
              <p class="text-xs text-slateish-500">宿舍</p>
              <p class="mt-0.5 text-ink-800">{{ result.student.dorm_name || '未分配' }}</p>
            </div>
            <div>
              <p class="text-xs text-slateish-500">房间 / 床位</p>
              <p class="num mt-0.5 text-ink-800">
                {{ result.student.room_no || '—' }} / {{ result.student.bed_no || '—' }}
              </p>
            </div>
            <div>
              <p class="text-xs text-slateish-500">报到状态</p>
              <p class="mt-0.5 text-ink-800">
                {{ result.student.checkin_status === 'checked_in' ? '已完成' : '办理中' }}
              </p>
            </div>
          </div>

          <div class="mt-4 space-y-2">
            <p class="text-[12px] font-medium text-ink-800">待核验环节</p>
            <div
              v-for="node in pendingNodes"
              :key="node.node_id"
              class="flex items-center justify-between rounded-xl border border-paper-line px-3 py-2.5"
            >
              <div class="min-w-0">
                <p class="truncate text-[13px] text-ink-900">{{ node.name }}</p>
                <p class="mt-0.5 flex items-center gap-1 text-[11px]" :class="node.can_confirm ? 'text-teal-600' : 'text-slateish-400'">
                  <Clock class="h-3 w-3" />
                  {{ node.status_text }}
                  <span v-if="node.blocked_by.length"> · 待完成 {{ node.blocked_by.join('、') }}</span>
                </p>
              </div>
              <UiButton
                v-if="node.status !== 'verified' && node.status !== 'completed'"
                size="sm"
                :disabled="!node.can_confirm"
                :loading="confirming === node.node_id"
                @click="confirm(node)"
              >
                核验
              </UiButton>
              <span v-else class="tag bg-teal-50 text-teal-700">已核验</span>
            </div>
            <p v-if="!pendingNodes.length" class="rounded-lg bg-paper-soft px-3 py-3 text-center text-[12px] text-slateish-400">
              该新生没有需要人工核验的环节
            </p>
          </div>
        </section>

        <section v-else class="card px-5 py-10 text-center">
          <UserRound class="mx-auto h-8 w-8 text-slateish-300" />
          <p class="mt-3 text-[13px] text-slateish-500">等待扫入第一位新生</p>
          <p class="mt-1 text-xs text-slateish-500">核验成功后会自动记入下方记录，可连续处理下一位</p>
        </section>
      </div>

      <!-- 最近核销 -->
      <aside class="card flex max-h-[620px] flex-col overflow-hidden">
        <div class="flex items-center justify-between border-b border-paper-line/70 px-4 py-3">
          <h2 class="text-[13px] font-semibold text-ink-900">最近核销</h2>
          <span class="tag bg-paper-soft text-xs text-slateish-500">{{ recent.length }} 条</span>
        </div>
        <div class="flex-1 overflow-y-auto p-2">
          <p v-if="!recent.length" class="py-8 text-center text-[12px] text-slateish-400">暂无记录</p>
          <div
            v-for="item in recent"
            :key="item.id"
            class="mb-1 rounded-lg px-2.5 py-2 hover:bg-brand-50/50"
          >
            <p class="truncate text-[12.5px] text-ink-900">
              {{ item.student_name }} · {{ item.node_name }}
            </p>
            <p class="mt-0.5 truncate text-[11.5px] text-slateish-500">
              {{ item.operator_name || '工作人员' }} · {{ fmtTime(item.created_at) }}
            </p>
          </div>
        </div>
      </aside>
    </div>
  </div>
</template>
