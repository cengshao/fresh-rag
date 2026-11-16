<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import {
  ArrowLeft, ArrowDown, ArrowUp, CircleAlert, GitBranch, Plus, Rocket, Save, ShieldCheck, Users,
} from 'lucide-vue-next'
import UiButton from '@/components/ui/UiButton.vue'
import UiBadge from '@/components/ui/UiBadge.vue'
import FlowNodePanel from '@/components/FlowNodePanel.vue'
import UiConfirm from '@/components/ui/UiConfirm.vue'
import { api, type Paged } from '@/lib/api'
import { hasPerm } from '@/lib/auth'
import { FLOW_STATUS, NODE_TYPE } from '@/lib/format'
import { reportError, toast } from '@/lib/toast'
import type { CheckinPoint, FlowNode, FlowTemplate } from '@/lib/types'

const route = useRoute()
const router = useRouter()
const templateId = computed(() => String(route.params.id))

const template = ref<FlowTemplate | null>(null)
const nodes = ref<FlowNode[]>([])
const points = ref<CheckinPoint[]>([])
const loading = ref(true)
const saving = ref(false)
const publishing = ref(false)
const selected = ref(0)
const dirty = ref(false)
const canWrite = computed(() => hasPerm('flow:write'))
const confirmAction = ref<'activate' | 'remove' | null>(null)
// 已发布、生效中或已有新生绑定：后端拒绝改节点，前端必须同步进入只读，否则修改会全部丢失
const readonly = computed(() => {
  const tpl = template.value
  if (!tpl) return false
  return Boolean(tpl.is_active || tpl.status === 'published' || (tpl.student_count || 0) > 0)
})
const advanced = ref(false)
interface FlowError {
  nodeCode: string
  message: string
}
const errors = ref<FlowError[]>([])

const current = computed<FlowNode | null>(() => nodes.value[selected.value] || null)

const totalMinutes = computed(() =>
  nodes.value.reduce((sum, n) => sum + (n.estimated_minutes || 0), 0),
)

function depNames(codes: string[]): string {
  return (codes || [])
    .map((code) => nodes.value.find((n) => n.code === code)?.name || code)
    .join('、')
}

function iconOf(type: string): string {
  return (
    {
      form: '01',
      material: '02',
      verify: '03',
      payment: '04',
      offline: '05',
      notice: '06',
    }[type] || '00'
  )
}

async function load(): Promise<void> {
  loading.value = true
  try {
    const detail = await api.get<FlowTemplate>(`/admin/flow/templates/${templateId.value}`)
    template.value = detail
    nodes.value = (detail.nodes || []).map((n) => ({ ...n, depends_on: [...(n.depends_on || [])] }))
    if (!nodes.value.length) {
      nodes.value = [blankNode('info', '信息确认', 'form')]
    }
    selected.value = 0
    dirty.value = false
  } catch (err) {
    reportError(err, '加载流程详情失败')
  } finally {
    loading.value = false
  }
}

function blankNode(code: string, name: string, type = 'form'): FlowNode {
  return {
    code,
    name,
    order_no: 1,
    node_type: type,
    description: '',
    icon: '',
    is_required: true,
    form_fields: [],
    required_materials: [],
    need_verify: false,
    verifier_role: 'counselor',
    checkin_point_id: null,
    estimated_minutes: 5,
    config: {},
    depends_on: [],
  }
}

function addNode(): void {
  const idx = nodes.value.length + 1
  nodes.value.push(blankNode(`step${idx}`, `新环节 ${idx}`))
  selected.value = nodes.value.length - 1
  dirty.value = true
  renumber()
}

function removeNode(): void {
  const target = nodes.value[selected.value]
  if (!target) return
  nodes.value = nodes.value.filter((_, i) => i !== selected.value)
  nodes.value.forEach((n) => {
    n.depends_on = (n.depends_on || []).filter((c) => c !== target.code)
  })
  selected.value = Math.max(0, Math.min(selected.value, nodes.value.length - 1))
  dirty.value = true
  renumber()
}

function move(offset: number): void {
  const from = selected.value
  const to = from + offset
  if (to < 0 || to >= nodes.value.length) return
  const list = [...nodes.value]
  const [item] = list.splice(from, 1)
  list.splice(to, 0, item)
  nodes.value = list
  selected.value = to
  dirty.value = true
  renumber()
}

function renumber(): void {
  nodes.value = nodes.value.map((n, i) => ({ ...n, order_no: i + 1 }))
}

function patch(partial: Partial<FlowNode>): void {
  const target = nodes.value[selected.value]
  if (!target) return
  nodes.value[selected.value] = { ...target, ...partial }
  dirty.value = true
}

function payloadNodes(): Record<string, unknown>[] {
  return nodes.value.map((n, i) => ({
    code: n.code,
    name: n.name,
    order_no: i + 1,
    node_type: n.node_type,
    description: n.description || '',
    icon: n.icon || '',
    is_required: n.is_required,
    form_fields: n.form_fields || [],
    required_materials: n.required_materials || [],
    need_verify: n.need_verify,
    verifier_role: n.verifier_role || 'counselor',
    checkin_point_id: n.checkin_point_id || null,
    estimated_minutes: n.estimated_minutes || 0,
    config: n.config || {},
    depends_on: n.depends_on || [],
  }))
}

function selectError(item: FlowError): void {
  if (!item.nodeCode) return
  const index = nodes.value.findIndex((n) => n.code === item.nodeCode)
  if (index >= 0) selected.value = index
}

async function save(silent = false): Promise<boolean> {
  saving.value = true
  errors.value = []
  try {
    const detail = await api.put<FlowTemplate>(`/admin/flow/templates/${templateId.value}`, {
      nodes: payloadNodes(),
    })
    template.value = detail
    nodes.value = (detail.nodes || []).map((n) => ({ ...n, depends_on: [...(n.depends_on || [])] }))
    dirty.value = false
    if (!silent) toast.success('流程已保存')
    return true
  } catch (err) {
    const detail = (err as { detail?: unknown }).detail
    if (Array.isArray(detail)) {
      errors.value = detail.map((d) => {
        const row = d as { node_code?: string; message?: string }
        return {
          nodeCode: String(row.node_code || ''),
          message: row.message || '流程配置不符合要求',
        }
      })
    } else {
      errors.value = [{ nodeCode: '', message: err instanceof Error ? err.message : '保存失败' }]
    }
    reportError(err, '保存失败，请检查流程配置')
    return false
  } finally {
    saving.value = false
  }
}

async function publish(): Promise<void> {
  if (dirty.value && !(await save(true))) return
  publishing.value = true
  try {
    await api.post(`/admin/flow/templates/${templateId.value}/publish`)
    toast.success('流程已发布')
    await load()
  } catch (err) {
    const detail = (err as { detail?: unknown }).detail
    if (Array.isArray(detail)) {
      errors.value = detail.map((d) => {
        const row = d as { node_code?: string; message?: string }
        return { nodeCode: String(row.node_code || ''), message: row.message || '流程配置不符合要求' }
      })
    }
    reportError(err, '发布失败')
  } finally {
    publishing.value = false
  }
}

async function runConfirm(): Promise<void> {
  const action = confirmAction.value
  confirmAction.value = null
  if (action === 'activate') await activate()
  else if (action === 'remove') removeNode()
}

async function activate(): Promise<void> {
  if (dirty.value && !(await save(true))) return
  publishing.value = true
  try {
    const res = await api.post<{ message: string }>(`/admin/flow/templates/${templateId.value}/activate`)
    toast.success('流程已启用', res.message)
    await load()
  } catch (err) {
    reportError(err, '启用失败')
  } finally {
    publishing.value = false
  }
}

onMounted(async () => {
  await load()
  try {
    const res = await api.get<Paged<CheckinPoint>>('/admin/school/checkin-points', {
      campus_id: template.value?.campus_id,
      size: 100,
    })
    points.value = res.items
  } catch (err) {
    console.error('[flow] 加载报到点失败', err)
  }
})
</script>

<template>
  <div>
    <header class="mb-5 flex flex-wrap items-start justify-between gap-4">
      <div class="min-w-0">
        <button class="mb-2 flex items-center gap-1 text-[12px] text-slateish-500 hover:text-brand-600" @click="router.push('/flows')">
          <ArrowLeft class="h-3.5 w-3.5" /> 返回流程列表
        </button>
        <div class="flex flex-wrap items-center gap-2">
          <h1 class="display text-[24px] leading-tight text-ink-900">{{ template?.name || '流程编排' }}</h1>
          <UiBadge v-if="template" :tone="FLOW_STATUS[template.status]?.tone || 'slate'">
            {{ FLOW_STATUS[template.status]?.label }}
          </UiBadge>
          <UiBadge v-if="template?.is_active" tone="green" dot>生效中</UiBadge>
          <UiBadge v-if="dirty" tone="amber" dot>未保存</UiBadge>
        </div>
        <p class="mt-1 text-[12px] text-slateish-400">
          <span class="num">{{ template?.code }}</span> · v{{ template?.version }} ·
          {{ nodes.length }} 个环节 · 预计 {{ totalMinutes }} 分钟
          <span v-if="template?.student_count" class="ml-1">· {{ template.student_count }} 名新生使用</span>
        </p>
      </div>

      <div class="flex flex-wrap items-center gap-2">
        <button
          class="rounded-lg border border-paper-line px-2.5 py-1.5 text-[12px] text-slateish-500 transition hover:border-brand-200 hover:text-brand-600"
          @click="advanced = !advanced"
        >
          {{ advanced ? '切回简单模式' : '高级设置' }}
        </button>
        <UiButton
          variant="outline"
          size="sm"
          :loading="saving"
          :disabled="readonly || !canWrite"
          @click="save()"
        >
          <template #icon><Save class="h-3.5 w-3.5" /></template>
          保存
        </UiButton>
        <UiButton
          variant="outline"
          size="sm"
          :loading="publishing"
          :disabled="readonly || !canWrite"
          @click="publish"
        >
          <template #icon><ShieldCheck class="h-3.5 w-3.5" /></template>
          发布
        </UiButton>
        <UiButton size="sm" :loading="publishing" :disabled="!canWrite" @click="confirmAction = 'activate'">
          <template #icon><Rocket class="h-3.5 w-3.5" /></template>
          启用此版本
        </UiButton>
      </div>
    </header>

    <div
      v-if="readonly"
      class="mb-4 rounded-xl border border-amber-100 bg-amber-50 px-4 py-3 text-[12px] leading-relaxed text-amber-700"
    >
      该版本已发布或已被新生使用，环节配置不可直接修改（保存会被服务端拒绝）。
      请先在流程列表「复制新版本」，再到新版本上编辑。
    </div>

    <div
      v-if="errors.length"
      class="mb-4 rounded-xl border border-red-100 bg-red-50/80 px-4 py-3"
    >
      <p class="flex items-center gap-1.5 text-[12px] font-medium text-red-600">
        <CircleAlert class="h-3.5 w-3.5" /> 流程校验未通过
      </p>
      <ul class="mt-1.5 space-y-0.5 pl-5 text-[12px] leading-relaxed text-red-500">
        <li v-for="(e, i) in errors" :key="i" class="list-disc">
          <button
            v-if="e.nodeCode"
            class="text-left underline-offset-2 hover:underline"
            @click="selectError(e)"
          >
            {{ e.message }}（点击定位）
          </button>
          <span v-else>{{ e.message }}</span>
        </li>
      </ul>
    </div>

    <div class="grid grid-cols-1 gap-4 xl:grid-cols-[380px_1fr]">
      <!-- 时间线 -->
      <section class="card overflow-hidden">
        <header class="flex items-center justify-between border-b border-paper-line px-4 py-3">
          <div>
            <h2 class="text-[14px] font-semibold text-ink-900">环节时间线</h2>
            <p class="mt-0.5 text-xs text-slateish-500">按顺序办理，依赖关系在右侧设置</p>
          </div>
          <UiButton size="sm" variant="soft" :disabled="readonly || !canWrite" @click="addNode">
            <template #icon><Plus class="h-3.5 w-3.5" /></template>
            添加
          </UiButton>
        </header>

        <div v-if="loading" class="space-y-3 p-4">
          <div v-for="i in 5" :key="i" class="skeleton h-16 w-full" />
        </div>

        <ol v-else class="relative px-4 py-4">
          <div class="absolute bottom-6 left-[30px] top-6 w-px bg-paper-line" />
          <li v-for="(node, idx) in nodes" :key="node.code" class="relative mb-2.5 last:mb-0">
            <button
              class="group flex w-full items-start gap-3 rounded-xl border px-3 py-2.5 text-left transition"
              :class="
                selected === idx
                  ? 'border-brand-300 bg-brand-50/60 shadow-[0_0_0_3px_rgba(30,94,255,0.06)]'
                  : 'border-transparent hover:border-paper-line hover:bg-paper-soft'
              "
              @click="selected = idx"
            >
              <span
                class="relative z-10 grid h-6 w-6 shrink-0 place-items-center rounded-full border text-[10px] font-semibold transition"
                :class="
                  selected === idx
                    ? 'border-brand-500 bg-brand-500 text-white'
                    : 'border-paper-line bg-white text-slateish-500 group-hover:border-brand-200'
                "
              >
                {{ idx + 1 }}
              </span>
              <span class="min-w-0 flex-1">
                <span class="flex items-center gap-1.5">
                  <span class="truncate text-[13px] font-medium text-ink-900">{{ node.name }}</span>
                  <span class="tag bg-ink-900/[0.05] text-xs text-slateish-500">
                    {{ NODE_TYPE[node.node_type]?.label || node.node_type }}
                  </span>
                </span>
                <span class="mt-0.5 flex flex-wrap items-center gap-1 text-xs text-slateish-500">
                  <span class="num">{{ iconOf(node.node_type) }}</span>
                  <span v-if="node.need_verify" class="tag bg-brand-50 px-1 py-0 text-[10px] text-brand-500">需核验</span>
                  <span v-if="node.required_materials.length" class="tag bg-teal-500/10 px-1 py-0 text-[10px] text-teal-600">
                    {{ node.required_materials.length }} 份材料
                  </span>
                  <span
                    v-if="node.depends_on.length"
                    class="tag max-w-[11rem] truncate bg-amber-50 px-1 py-0 text-[10px] text-amber-600"
                    :title="`依赖：${depNames(node.depends_on)}`"
                  >
                    依赖 {{ depNames(node.depends_on) }}
                  </span>
                  <span v-else class="tag bg-ink-900/[0.04] px-1 py-0 text-[10px]">起始环节</span>
                </span>
              </span>
            </button>
          </li>
        </ol>

        <footer class="flex items-center justify-between border-t border-paper-line px-4 py-2.5">
          <span class="text-xs text-slateish-500">共 {{ nodes.length }} 个环节</span>
          <div class="flex gap-1">
            <button
              class="rounded-md p-1.5 text-slateish-400 transition hover:bg-ink-900/5 disabled:opacity-35"
              :disabled="readonly || !canWrite || selected === 0"
              title="上移"
              @click="move(-1)"
            >
              <ArrowUp class="h-3.5 w-3.5" />
            </button>
            <button
              class="rounded-md p-1.5 text-slateish-400 transition hover:bg-ink-900/5 disabled:opacity-35"
              :disabled="readonly || !canWrite || selected === nodes.length - 1"
              title="下移"
              @click="move(1)"
            >
              <ArrowDown class="h-3.5 w-3.5" />
            </button>
          </div>
        </footer>
      </section>

      <!-- 属性面板 -->
      <section class="card p-5">
        <header class="mb-4 flex items-center justify-between border-b border-paper-line pb-3">
          <div>
            <h2 class="text-[14px] font-semibold text-ink-900">
              环节属性<span v-if="current" class="ml-1.5 text-slateish-400">#{{ current.order_no }}</span>
            </h2>
            <p class="mt-0.5 text-xs text-slateish-500">修改后记得点击右上角保存</p>
          </div>
          <div class="flex items-center gap-3 text-xs text-slateish-500">
            <span class="flex items-center gap-1"><GitBranch class="h-3 w-3" />{{ nodes.length }} 节点</span>
            <span class="flex items-center gap-1"><Users class="h-3 w-3" />{{ template?.student_count || 0 }} 新生</span>
          </div>
        </header>

        <div v-if="loading" class="space-y-3">
          <div v-for="i in 6" :key="i" class="skeleton h-9 w-full" />
        </div>
        <FlowNodePanel
          v-else-if="current"
          :node="current"
          :nodes="nodes"
          :points="points"
          :advanced="advanced"
          :readonly="readonly || !canWrite"
          @patch="patch"
          @remove="confirmAction = 'remove'"
        />
        <div v-else class="py-16 text-center text-sm text-slateish-400">
          左侧还没有环节，点击「添加」创建第一个环节。
        </div>
      </section>
    </div>

    <UiConfirm
      :model-value="Boolean(confirmAction)"
      :title="confirmAction === 'activate' ? '启用流程版本' : '删除环节'"
      :message="
        confirmAction === 'activate'
          ? `确定启用「${template?.name}」v${template?.version}？启用后该校新生按此版本办理报到。`
          : `确定删除环节「${current?.name || ''}」？保存后该环节的表单字段与材料配置将一并移除。`
      "
      :hint="
        confirmAction === 'activate'
          ? '其它已发布版本会被归档，已产生进度的新生会按新版本重建待办。'
          : '删除只在保存后生效，但保存会覆盖当前版本，无法撤销。'
      "
      :danger="confirmAction === 'remove'"
      :confirm-text="confirmAction === 'activate' ? '确认启用' : '确认删除'"
      @update:model-value="confirmAction = null"
      @confirm="runConfirm"
    />

    <p class="mt-4 flex items-start gap-1.5 text-[11px] leading-relaxed text-slateish-400">
      <CircleAlert class="mt-0.5 h-3 w-3 shrink-0" />
      提示：修改已启用流程的环节不会影响已提交的进度记录，但新增环节会自动加到所有新生的待办里；如需大改，建议复制为新版本后重新启用。
    </p>
  </div>
</template>
