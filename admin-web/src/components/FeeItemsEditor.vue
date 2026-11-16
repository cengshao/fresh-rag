<script setup lang="ts">
/** 收费项目编辑：一个缴费节点可配多条规则，按专业 / 宿舍类型匹配后求和。 */
import { onMounted, ref, watch } from 'vue'
import { Plus, Trash2 } from 'lucide-vue-next'
import { api, type Paged } from '@/lib/api'
import { reportError, toast } from '@/lib/toast'

interface FeeRow {
  name: string
  amount_yuan: string
  major_id: string
  room_type: string
  exempt_for_aid: boolean
}

const props = defineProps<{ nodeId: string }>()

const rows = ref<FeeRow[]>([])
const majors = ref<{ id: string; name: string }[]>([])
const loading = ref(false)
const saving = ref(false)
const loadError = ref(false)

const ROOM_TYPES = ['', '四人间', '六人间', '八人间']

async function load(): Promise<void> {
  loading.value = true
  loadError.value = false
  try {
    const [fees, list] = await Promise.all([
      api.get<
        {
          id: string
          name: string
          amount_fen: number
          major_id: string | null
          room_type: string
          exempt_for_aid: boolean
        }[]
      >(`/admin/payments/fees/${props.nodeId}`),
      api.get<Paged<{ id: string; name: string }>>('/admin/school/majors', {
        page: 1,
        size: 100,
      }),
    ])
    rows.value = fees.map((f) => ({
      name: f.name,
      amount_yuan: (f.amount_fen / 100).toFixed(2),
      major_id: f.major_id || '',
      room_type: f.room_type || '',
      exempt_for_aid: f.exempt_for_aid,
    }))
    majors.value = list.items.map((m) => ({ id: m.id, name: m.name }))
  } catch (err) {
    reportError(err, '加载收费项目失败')
    loadError.value = true
  } finally {
    loading.value = false
  }
}

function addRow(): void {
  rows.value.push({
    name: '',
    amount_yuan: '0.00',
    major_id: '',
    room_type: '',
    exempt_for_aid: false,
  })
}

function removeRow(index: number): void {
  rows.value.splice(index, 1)
}

async function save(): Promise<void> {
  // 加载失败时 rows 并非服务端真实数据，直接保存会覆盖删除既有规则
  if (loadError.value) return
  saving.value = true
  try {
    await api.put(`/admin/payments/fees/${props.nodeId}`, {
      items: rows.value
        .filter((r) => r.name.trim())
        .map((r, index) => ({
          name: r.name.trim(),
          amount_fen: Math.max(0, Math.round(Number(r.amount_yuan || 0) * 100)),
          major_id: r.major_id || null,
          room_type: r.room_type,
          exempt_for_aid: r.exempt_for_aid,
          sort_order: index,
        })),
    })
    toast.success('收费项目已保存')
    await load()
  } catch (err) {
    reportError(err, '收费项目保存失败')
  } finally {
    saving.value = false
  }
}

onMounted(load)
watch(() => props.nodeId, load)
</script>

<template>
  <div class="mt-3">
    <div class="mb-2 flex items-center justify-between">
      <p class="eyebrow">收费项目</p>
      <button
        class="flex items-center gap-1 rounded-md px-2 py-1 text-[11px] text-brand-600 transition hover:bg-brand-50"
        @click="addRow"
      >
        <Plus class="h-3 w-3" />新增
      </button>
    </div>

    <p v-if="loading" class="text-[11px] text-slateish-400">加载中…</p>

    <div v-else-if="loadError" class="rounded-lg border border-red-100 bg-red-50 px-3 py-2 text-[11px] text-red-600">
      收费项目加载失败，为避免覆盖既有配置，保存已禁用。
      <button class="ml-1 underline" @click="load">重试</button>
    </div>

    <p v-else-if="!rows.length" class="rounded-lg bg-ink-900/[0.03] px-3 py-2 text-[11px] text-slateish-500">
      未配置收费项时，按上方「应缴金额」统一收取。配置多条后按学生专业与宿舍类型匹配求和。
    </p>

    <div v-else class="space-y-2">
      <div
        v-for="(row, index) in rows"
        :key="index"
        class="rounded-lg border border-paper-line p-2"
      >
        <div class="flex items-center gap-1.5">
          <input
            v-model="row.name"
            class="field h-8 flex-1 text-[12px]"
            maxlength="40"
            placeholder="收费名称，如 学费 / 住宿费"
          />
          <input
            v-model="row.amount_yuan"
            class="field h-8 w-24 text-right text-[12px]"
            type="number"
            min="0"
            step="0.01"
            placeholder="金额"
          />
          <button
            class="rounded p-1 text-slateish-400 transition hover:bg-red-50 hover:text-red-500"
            title="删除"
            @click="removeRow(index)"
          >
            <Trash2 class="h-3.5 w-3.5" />
          </button>
        </div>
        <div class="mt-1.5 flex items-center gap-1.5">
          <select v-model="row.major_id" class="field h-7 flex-1 text-[11px]">
            <option value="">所有专业</option>
            <option v-for="m in majors" :key="m.id" :value="m.id">{{ m.name }}</option>
          </select>
          <select v-model="row.room_type" class="field h-7 w-24 text-[11px]">
            <option v-for="t in ROOM_TYPES" :key="t" :value="t">
              {{ t || '不限宿舍' }}
            </option>
          </select>
          <label class="flex shrink-0 items-center gap-1 text-[11px] text-slateish-600">
            <input v-model="row.exempt_for_aid" type="checkbox" class="h-3 w-3" />
            可减免
          </label>
        </div>
      </div>
    </div>

    <button
      v-if="rows.length"
      class="mt-2 w-full rounded-lg bg-ink-900 py-1.5 text-[11.5px] text-white transition hover:bg-ink-800 disabled:opacity-50"
      :disabled="saving || loadError"
      @click="save"
    >
      {{ saving ? '保存中…' : '保存收费项目' }}
    </button>
  </div>
</template>
