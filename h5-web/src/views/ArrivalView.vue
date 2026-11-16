<script setup lang="ts">
/** 行程登记：到站时间、车次、随行人数，用于接站安排。 */
import { onMounted, reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ArrowLeft, Train } from 'lucide-vue-next'
import { api } from '@/lib/api'
import { pushToast, reportError } from '@/lib/store'
import { firstError, hasError, validateArrival, type FormErrors } from '@/lib/validate'

const router = useRouter()
const saving = ref(false)
const loadError = ref(false)
const fieldErrors = ref<FormErrors>({})

function clearError(key: string): void {
  if (!fieldErrors.value[key]) return
  const next = { ...fieldErrors.value }
  delete next[key]
  fieldErrors.value = next
}
const form = reactive({
  arrive_at: '',
  transport_type: 'train',
  transport_no: '',
  station: '',
  companions: 0,
  need_pickup: false,
  note: '',
})

async function load(): Promise<void> {
  loadError.value = false
  try {
    const data = await api.get<Record<string, unknown>>('/student/requests/arrival')
    if (data && data.arrive_at) {
      const d = new Date(String(data.arrive_at))
      if (!Number.isNaN(d.getTime())) {
        const pad = (n: number) => String(n).padStart(2, '0')
        form.arrive_at = `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`
      }
      form.transport_type = String(data.transport_type || 'train')
      form.transport_no = String(data.transport_no || '')
      form.station = String(data.station || '')
      form.companions = Number(data.companions || 0)
      form.need_pickup = Boolean(data.need_pickup)
      form.note = String(data.note || '')
    }
  } catch (err) {
    console.error('[arrival] 读取失败', err)
    loadError.value = true
  }
}

async function submit(): Promise<void> {
  if (loadError.value) {
    pushToast('行程尚未加载成功，保存会覆盖原记录', '请先点击重新加载', 'error')
    return
  }
  const problems = validateArrival({
    arriveAt: form.arrive_at,
    transportNo: form.transport_no,
    station: form.station,
    companions: form.companions,
    note: form.note,
  })
  fieldErrors.value = problems
  if (hasError(problems)) {
    pushToast(firstError(problems), '请检查标红的输入项', 'error')
    return
  }
  saving.value = true
  try {
    await api.post('/student/requests/arrival', {
      ...form,
      transport_no: form.transport_no.trim(),
      station: form.station.trim(),
      note: form.note.trim(),
      arrive_at: form.arrive_at ? new Date(form.arrive_at).toISOString() : '',
    })
    pushToast('行程已保存', form.need_pickup ? '志愿者会按车次到站迎接' : '可随时修改', 'success')
    router.back()
  } catch (err) {
    reportError(err, '保存失败')
  } finally {
    saving.value = false
  }
}

onMounted(load)
</script>

<template>
  <div class="min-h-screen bg-paper-soft pb-10">
    <div
      v-if="loadError"
      class="mx-4 mt-3 flex items-center justify-between gap-2 rounded-xl border border-red-100 bg-red-50 px-3.5 py-2.5 text-[11.5px] text-red-600"
    >
      <span>行程读取失败，为避免覆盖原记录已暂停保存</span>
      <button class="shrink-0 underline" @click="load">重新加载</button>
    </div>
    <header class="flex items-center gap-2 px-4 pt-5">
      <button class="rounded-lg p-1.5 text-muted-500 active:bg-ink-900/5" @click="router.back()">
        <ArrowLeft class="h-[18px] w-[18px]" />
      </button>
      <h1 class="text-[16px] font-semibold text-ink-900">登记到站信息</h1>
    </header>

    <div class="px-4 pt-3">
      <p class="rounded-xl bg-brand-50 px-3 py-2.5 text-[11.5px] leading-relaxed text-brand-700">
        填写到站信息后，学校可安排接站班车与志愿者；如需接站请勾选「需要接站」。
      </p>

      <div class="card mt-3 space-y-3.5 p-4">
        <label class="block">
          <span class="mb-1.5 block text-[12px] font-medium text-ink-800">到站时间 <span class="text-red-500">*</span></span>
          <input
            v-model="form.arrive_at"
            type="datetime-local"
            class="field"
            :class="fieldErrors.arriveAt ? 'field-error' : ''"
            :aria-invalid="Boolean(fieldErrors.arriveAt)"
            @input="clearError('arriveAt')"
          />
          <span v-if="fieldErrors.arriveAt" class="mt-1 block text-[11px] text-red-500">{{ fieldErrors.arriveAt }}</span>
        </label>

        <div class="grid grid-cols-2 gap-3">
          <label class="block">
            <span class="mb-1.5 block text-[12px] font-medium text-ink-800">交通方式</span>
            <select v-model="form.transport_type" class="field">
              <option value="train">火车</option>
              <option value="high_speed">高铁</option>
              <option value="plane">飞机</option>
              <option value="bus">大巴</option>
              <option value="car">自驾</option>
            </select>
          </label>
          <label class="block">
            <span class="mb-1.5 block text-[12px] font-medium text-ink-800">车次 / 航班号</span>
            <input
              v-model="form.transport_no"
              class="field num"
              maxlength="20"
              placeholder="G7022"
              :class="fieldErrors.transportNo ? 'field-error' : ''"
              @input="clearError('transportNo')"
            />
            <span v-if="fieldErrors.transportNo" class="mt-1 block text-[11px] text-red-500">{{ fieldErrors.transportNo }}</span>
          </label>
        </div>

        <label class="block">
          <span class="mb-1.5 block text-[12px] font-medium text-ink-800">到达站点</span>
          <input
            v-model="form.station"
            class="field"
            maxlength="40"
            placeholder="南京南站"
            :class="fieldErrors.station ? 'field-error' : ''"
            @input="clearError('station')"
          />
          <span v-if="fieldErrors.station" class="mt-1 block text-[11px] text-red-500">{{ fieldErrors.station }}</span>
        </label>

        <div class="flex items-center gap-3">
          <span class="text-[12px] font-medium text-ink-800">随行人数</span>
          <div class="flex items-center gap-2">
            <button
              class="grid h-8 w-8 place-items-center rounded-lg border border-paper-line text-ink-800"
              @click="form.companions = Math.max(0, form.companions - 1)"
            >
              −
            </button>
            <span class="num w-8 text-center text-[14px]">{{ form.companions }}</span>
            <button
              class="grid h-8 w-8 place-items-center rounded-lg border border-paper-line text-ink-800"
              @click="form.companions = Math.min(6, form.companions + 1)"
            >
              +
            </button>
          </div>
        </div>

        <label class="flex items-center justify-between rounded-xl border border-paper-line px-3 py-2.5">
          <span class="flex items-center gap-2 text-[12.5px] text-ink-800">
            <Train class="h-4 w-4 text-brand-500" />
            需要学校接站
          </span>
          <input v-model="form.need_pickup" type="checkbox" class="h-4 w-4 rounded border-paper-line" />
        </label>

        <label class="block">
          <span class="mb-1.5 block text-[12px] font-medium text-ink-800">备注</span>
          <input
            v-model="form.note"
            class="field"
            maxlength="100"
            placeholder="如行李较多、老人同行"
            :class="fieldErrors.note ? 'field-error' : ''"
            @input="clearError('note')"
          />
          <span v-if="fieldErrors.note" class="mt-1 block text-[11px] text-red-500">{{ fieldErrors.note }}</span>
        </label>

        <button class="btn-primary" :disabled="saving" @click="submit">
          {{ saving ? '保存中…' : '保存行程' }}
        </button>
      </div>
    </div>
  </div>
</template>
