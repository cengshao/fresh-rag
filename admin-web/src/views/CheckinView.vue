<script setup lang="ts">
/** 现场核销台：扫码/输码 → 学生信息 → 一键核验。 */
import { computed, onMounted, ref } from 'vue'
import {
  CheckCircle2, Clock, Hash, RefreshCw, ScanLine, UserRound, X,
} from 'lucide-vue-next'
import PageHeader from '@/components/PageHeader.vue'
import UiButton from '@/components/ui/UiButton.vue'
import { api } from '@/lib/api'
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
  loading.value = true
  error.value = ''
  try {
    // 扫码枪输入的是 JWT（eyJ 开头），手输的是学号
    const payload = q.startsWith('eyJ') ? { token: q, student_no: '' } : { token: '', student_no: q }
    result.value = await api.post<Resolved>('/admin/checkin/resolve', payload)
    toast.success(`已找到 ${result.value.student.name}`)
  } catch (err) {
    result.value = null
    error.value = err instanceof Error ? err.message : '查询失败'
  } finally {
    loading.value = false
  }
}

async function confirm(node: NodeItem): Promise<void> {
  if (!result.value) return
  confirming.value = node.node_id
  try {
    const data = await api.post<{ nodes: NodeItem[]; progress_percent: number; checkin_status: string }>(
      '/admin/checkin/confirm',
      {
        student_id: result.value.student.id,
        node_id: node.node_id,
        method: code.value.trim().startsWith('eyJ') ? 'qr' : 'code',
        jti: result.value.jti,
      },
    )
    result.value.nodes = data.nodes
    result.value.student.progress_percent = data.progress_percent
    result.value.student.checkin_status = data.checkin_status
    toast.success(`${result.value.student.name} · ${node.name} 已核验`)
    await loadRecent()
  } catch (err) {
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

onMounted(loadRecent)
</script>

<template>
  <div>
    <PageHeader
      eyebrow="ON-SITE CHECK-IN"
      title="现场核销"
      description="扫描新生电子报到单二维码，或直接输入学号，快速确认身份并核验环节。核验结果实时同步到学生端。"
    >
      <UiButton variant="outline" @click="loadRecent">
        <template #icon><RefreshCw class="h-3.5 w-3.5" /></template>
        刷新记录
      </UiButton>
    </PageHeader>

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
              <p class="text-[11px] text-slateish-400">已完成 {{ doneCount }} 个环节</p>
            </div>
          </div>

          <div class="mt-4 grid grid-cols-3 gap-2 rounded-xl bg-paper-soft px-3 py-2.5 text-[12px]">
            <div>
              <p class="text-[10px] text-slateish-400">宿舍</p>
              <p class="mt-0.5 text-ink-800">{{ result.student.dorm_name || '未分配' }}</p>
            </div>
            <div>
              <p class="text-[10px] text-slateish-400">房间 / 床位</p>
              <p class="num mt-0.5 text-ink-800">
                {{ result.student.room_no || '—' }} / {{ result.student.bed_no || '—' }}
              </p>
            </div>
            <div>
              <p class="text-[10px] text-slateish-400">报到状态</p>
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
          <p class="mt-1 text-[11px] text-slateish-400">核验成功后会自动记入下方记录，可连续处理下一位</p>
        </section>
      </div>

      <!-- 最近核销 -->
      <aside class="card flex max-h-[620px] flex-col overflow-hidden">
        <div class="flex items-center justify-between border-b border-paper-line/70 px-4 py-3">
          <h2 class="text-[13px] font-semibold text-ink-900">最近核销</h2>
          <span class="tag bg-paper-soft text-[10px] text-slateish-500">{{ recent.length }} 条</span>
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
            <p class="mt-0.5 truncate text-[10.5px] text-slateish-400">
              {{ item.operator_name || '工作人员' }} · {{ fmtTime(item.created_at) }}
            </p>
          </div>
        </div>
      </aside>
    </div>
  </div>
</template>
