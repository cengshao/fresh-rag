<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { Pencil, Plus, Search, Trash2 } from 'lucide-vue-next'
import DataTable from '@/components/DataTable.vue'
import FormModal from '@/components/FormModal.vue'
import UiButton from '@/components/ui/UiButton.vue'
import UiBadge from '@/components/ui/UiBadge.vue'
import UiModal from '@/components/ui/UiModal.vue'
import { ApiError, api, type Paged } from '@/lib/api'
import { reportError, toast } from '@/lib/toast'
import type { ColumnSpec, FieldSpec } from '@/lib/types'
import type { Tone } from '@/lib/format'

const props = withDefaults(
  defineProps<{
    apiPath: string
    entityName: string
    columns: ColumnSpec[]
    fields: FieldSpec[]
    defaults?: Record<string, unknown>
    query?: Record<string, string | number | boolean | null | undefined>
    canWrite?: boolean
    badgeMap?: Record<string, Record<string, { label: string; tone: Tone }>>
    emptyHint?: string
    pageSize?: number
    subtitle?: string
  }>(),
  { canWrite: true, pageSize: 20 },
)

const emit = defineEmits<{ changed: [] }>()

const rows = ref<Record<string, unknown>[]>([])
const total = ref(0)
const page = ref(1)
const keyword = ref('')
const loading = ref(false)
const submitting = ref(false)
const formOpen = ref(false)
const editing = ref<Record<string, unknown> | null>(null)
const confirmTarget = ref<Record<string, unknown> | null>(null)
const serverErrors = ref<Record<string, string>>({})
const loadError = ref(false)
const removing = ref(false)

const modalTitle = computed(() =>
  editing.value ? `编辑${props.entityName}` : `新增${props.entityName}`,
)

async function load(): Promise<void> {
  loading.value = true
  loadError.value = false
  try {
    const data = await api.get<Paged<Record<string, unknown>>>(props.apiPath, {
      page: page.value,
      size: props.pageSize,
      q: keyword.value || undefined,
      ...(props.query || {}),
    })
    rows.value = data.items
    total.value = data.total
  } catch (err) {
    reportError(err, `加载${props.entityName}失败`)
    rows.value = []
    total.value = 0
    loadError.value = true
  } finally {
    loading.value = false
  }
}

function openCreate(): void {
  editing.value = null
  serverErrors.value = {}
  formOpen.value = true
}

function openEdit(row: Record<string, unknown>): void {
  editing.value = row
  serverErrors.value = {}
  formOpen.value = true
}

async function submit(payload: Record<string, unknown>): Promise<void> {
  submitting.value = true
  serverErrors.value = {}
  try {
    const body = { ...(props.defaults || {}), ...payload }
    if (editing.value) {
      await api.put(`${props.apiPath}/${editing.value.id}`, body)
      toast.success(`${props.entityName}已更新`)
    } else {
      await api.post(props.apiPath, body)
      toast.success(`${props.entityName}已创建`)
    }
    formOpen.value = false
    await load()
    emit('changed')
  } catch (err) {
    if (err instanceof ApiError) serverErrors.value = err.fieldErrors
    reportError(err, `保存${props.entityName}失败`)
  } finally {
    submitting.value = false
  }
}

async function remove(): Promise<void> {
  if (!confirmTarget.value || removing.value) return
  removing.value = true
  try {
    const res = await api.del<{ recycle_id?: string }>(
      `${props.apiPath}/${confirmTarget.value.id}`,
    )
    confirmTarget.value = null
    if (res.recycle_id) {
      const recycleId = res.recycle_id
      toast.success(`${props.entityName}已移入回收站`, '可在回收站恢复', {
        label: '撤销',
        run: async () => {
          try {
            await api.post(`/admin/recycle-bin/${recycleId}/restore`)
            toast.success('已恢复')
            await load()
            emit('changed')
          } catch (err) {
            reportError(err, '恢复失败，请到回收站重试')
          }
        },
      })
    } else {
      toast.success(`${props.entityName}已删除`)
    }
    await load()
    emit('changed')
  } catch (err) {
    reportError(err, `删除${props.entityName}失败`)
  } finally {
    removing.value = false
    confirmTarget.value = null
  }
}

let timer: number | undefined
function onSearch(): void {
  window.clearTimeout(timer)
  timer = window.setTimeout(() => {
    page.value = 1
    load()
  }, 260)
}

watch(
  () => [page.value, JSON.stringify(props.query || {})],
  () => load(),
)

onMounted(load)

defineExpose({ load })
</script>

<template>
  <section class="card overflow-hidden">
    <header class="flex flex-wrap items-center justify-between gap-3 border-b border-paper-line px-5 py-4">
      <div>
        <h3 class="text-[15px] font-semibold text-ink-900">{{ entityName }}</h3>
        <p v-if="subtitle" class="mt-0.5 text-xs text-slateish-400">{{ subtitle }}</p>
      </div>
      <div class="flex items-center gap-2">
        <div class="relative">
          <Search class="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-slateish-400" />
          <input
            v-model="keyword"
            class="field w-52 py-1.5 pl-8 text-[13px]"
            maxlength="40"
            :placeholder="`搜索${entityName}`"
            @input="onSearch"
          />
        </div>
        <UiButton v-if="canWrite" size="sm" @click="openCreate">
          <template #icon><Plus class="h-3.5 w-3.5" /></template>
          新增
        </UiButton>
      </div>
    </header>

    <div
      v-if="loadError"
      class="flex flex-col items-center gap-2 px-4 py-14 text-center"
    >
      <p class="text-sm font-medium text-ink-800">加载{{ entityName }}失败</p>
      <p class="text-xs text-slateish-400">可能是网络中断或权限不足，请重试</p>
      <UiButton size="sm" variant="outline" @click="load">重新加载</UiButton>
    </div>
    <DataTable
      v-else
      :columns="columns"
      :rows="rows"
      :loading="loading"
      :page="page"
      :size="pageSize"
      :total="total"
      :empty-text="`还没有${entityName}`"
      :empty-hint="emptyHint"
      @update:page="page = $event"
    >
      <template v-for="(dict, key) in badgeMap || {}" #[`cell-${key}`]="{ value }" :key="key">
        <UiBadge v-if="dict[String(value)]" :tone="dict[String(value)].tone" dot>
          {{ dict[String(value)].label }}
        </UiBadge>
        <span v-else class="text-slateish-400">—</span>
      </template>

      <template #actions="{ row }">
        <div class="flex items-center justify-end gap-1">
          <button
            v-if="canWrite"
            class="rounded-md p-1.5 text-slateish-400 transition hover:bg-brand-50 hover:text-brand-600"
            title="编辑"
            @click="openEdit(row as Record<string, unknown>)"
          >
            <Pencil class="h-3.5 w-3.5" />
          </button>
          <button
            v-if="canWrite"
            class="rounded-md p-1.5 text-slateish-400 transition hover:bg-red-50 hover:text-red-500"
            title="删除"
            @click="confirmTarget = row as Record<string, unknown>"
          >
            <Trash2 class="h-3.5 w-3.5" />
          </button>
        </div>
      </template>
    </DataTable>

    <FormModal
      v-model="formOpen"
      :title="modalTitle"
      :fields="fields"
      :initial="editing"
      :submitting="submitting"
      :server-errors="serverErrors"
      @submit="submit"
    />

    <UiModal
      :model-value="Boolean(confirmTarget)"
      title="确认删除"
      width="sm"
      @update:model-value="confirmTarget = null"
    >
      <p class="text-sm leading-relaxed text-slateish-600">
        确定删除
        <span class="font-medium text-ink-900">{{ confirmTarget?.name || confirmTarget?.title || confirmTarget?.question }}</span>
        吗？该操作不可撤销，关联数据可能一并失效。
      </p>
      <template #footer>
        <UiButton variant="ghost" @click="confirmTarget = null">取消</UiButton>
        <UiButton variant="danger" :loading="removing" @click="remove">确认删除</UiButton>
      </template>
    </UiModal>
  </section>
</template>
