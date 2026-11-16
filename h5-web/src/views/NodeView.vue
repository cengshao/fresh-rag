<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import {
  ArrowLeft, BedDouble, Camera, Check, CreditCard, FileText, ImagePlus, MapPin, Navigation, Trash2,
} from 'lucide-vue-next'
import { api } from '@/lib/api'
import { NODE_TYPE, PROGRESS, toMobileDigits } from '@/lib/format'
import { pushToast, reportError } from '@/lib/store'
import { firstError, hasError, validateDynamicFields } from '@/lib/validate'
import type { FeeQuote, Material, PayOrder, ProgressItem } from '@/lib/types'

const route = useRoute()
const router = useRouter()
const nodeId = computed(() => String(route.params.nodeId))

const item = ref<ProgressItem | null>(null)
const materials = ref<Material[]>([])
const form = ref<Record<string, string>>({})
const loading = ref(true)
const submitting = ref(false)
const uploadingKey = ref('')
const materialsError = ref(false)
const remark = ref('')

interface DormInfo {
  my_bed: { bed_id: string; building_name: string; room_no: string; bed_no: string } | null
  locked?: boolean
  lock_reason?: string
}
const dormInfo = ref<DormInfo | null>(null)
const dormLoading = ref(false)
const dormOffline = ref(false)

const locked = computed(() => (item.value?.blocked_by.length ?? 0) > 0)
const done = computed(() => ['completed', 'verified', 'submitted'].includes(item.value?.status || ''))
const isDormNode = computed(() => item.value?.code === 'dorm')

const paying = ref(false)
const payQuote = ref<FeeQuote | null>(null)
const showPaySheet = ref(false)
// 服务端在 node_detail 里按专业/宿舍类型/减免算好 amount_fen（分）
const payAmountFen = computed(() => {
  const cfg = item.value?.config || {}
  if (cfg.amount_fen != null) return Number(cfg.amount_fen)
  return Math.round(Number(cfg.amount || 0) * 100)
})
const needPay = computed(
  () =>
    item.value?.node_type === 'payment' && payAmountFen.value > 0 && !done.value && !locked.value,
)
const payYuan = computed(() => (payAmountFen.value / 100).toFixed(2))

const uploadedKeys = computed(
  () => new Set(materials.value.filter((m) => m.status !== 'rejected').map((m) => m.material_key)),
)

const missingMaterials = computed(() =>
  (item.value?.required_materials || []).filter((m) => m.required && !uploadedKeys.value.has(m.key)),
)

/** 表单字段实时校验：必填、手机号、日期、选项与长度都在这里统一处理 */
const formErrors = computed(() =>
  validateDynamicFields(item.value?.form_fields || [], form.value),
)
const touched = ref<Record<string, boolean>>({})
const attempted = ref(false)

function visibleError(key: string): string {
  if (!attempted.value && !touched.value[key]) return ''
  return formErrors.value[key] || ''
}

function touchField(key: string): void {
  touched.value = { ...touched.value, [key]: true }
}

function onPhoneInput(key: string, event: Event): void {
  const el = event.target as HTMLInputElement
  const cleaned = toMobileDigits(el.value)
  form.value[key] = cleaned
  if (el.value !== cleaned) el.value = cleaned
}

const canSubmit = computed(() => {
  if (!item.value || locked.value || done.value) return false
  // 配了金额的缴费节点只能通过支付完成，提交按钮不生效
  if (item.value.node_type === 'payment' && payAmountFen.value > 0) return false
  if (missingMaterials.value.length) return false
  // 宿舍节点：未选床时必须显式勾选「到校后由学校分配」
  if (isDormNode.value && dormInfo.value && !dormInfo.value.my_bed && !dormOffline.value) {
    return false
  }
  return !hasError(formErrors.value)
})

/** 缴费：先查明细再让用户确认，确认后才下单 */
async function openPaySheet(): Promise<void> {
  if (!item.value || paying.value) return
  paying.value = true
  try {
    payQuote.value = await api.get<FeeQuote>('/student/payment/quote', {
      node_id: item.value.node_id,
    })
    if (payQuote.value.exempted) {
      // 全额减免：后端在订单接口里直接完成节点，这里只负责刷新
      await api.post('/student/payment/orders', { node_id: item.value.node_id })
      pushToast('已按减免政策免缴')
      await load()
      return
    }
    showPaySheet.value = true
  } catch (err) {
    reportError(err, '获取应缴金额失败')
  } finally {
    paying.value = false
  }
}

async function confirmPay(): Promise<void> {
  if (!item.value || paying.value) return
  paying.value = true
  try {
    const order = await api.post<PayOrder>('/student/payment/orders', {
      node_id: item.value.node_id,
    })
    if (order.exempted) {
      pushToast('已按减免政策免缴')
      showPaySheet.value = false
      await load()
      return
    }
    await api.post(`/student/payment/orders/${order.out_trade_no}/prepay`)
    await api.post(`/student/payment/orders/${order.out_trade_no}/mock-pay`)
    showPaySheet.value = false
    pushToast('缴费成功')
    await load()
  } catch (err) {
    reportError(err, '缴费失败，请稍后重试')
  } finally {
    paying.value = false
  }
}

async function load(): Promise<void> {
  loading.value = true
  try {
    item.value = await api.get<ProgressItem>(`/student/flow/${nodeId.value}`)
    form.value = Object.fromEntries(
      Object.entries(item.value.form_data || {}).map(([k, v]) => [k, String(v ?? '')]),
    )
  } catch (err) {
    reportError(err, '加载环节失败')
  } finally {
    loading.value = false
  }
  await Promise.all([loadMaterials(), loadDorm()])
}

async function loadDorm(): Promise<void> {
  if (!isDormNode.value) return
  dormLoading.value = true
  try {
    dormInfo.value = await api.get<DormInfo>('/student/dorm/options')
    // 已提交的节点回显“到校分配”选择
    if (dormInfo.value && !dormInfo.value.my_bed) {
      dormOffline.value = String(item.value?.form_data?.dorm_assignment || '') === 'offline'
    }
  } catch {
    // 床位读取失败不阻断表单：后端提交时仍会做最终校验
    dormInfo.value = null
  } finally {
    dormLoading.value = false
  }
}

async function loadMaterials(): Promise<void> {
  materialsError.value = false
  try {
    materials.value = await api.get<Material[]>(`/student/flow/${nodeId.value}/materials`)
  } catch (err) {
    reportError(err, '加载材料失败')
    materialsError.value = true
  }
}

function pickFor(materialKey: string, label: string): void {
  const input = document.createElement('input')
  input.type = 'file'
  input.accept = 'image/*,.pdf'
  input.onchange = async () => {
    const file = input.files?.[0]
    if (!file) return
    uploadingKey.value = materialKey
    try {
      const fd = new FormData()
      fd.append('material_key', materialKey)
      fd.append('label', label)
      fd.append('file', file)
      const created = await api.upload<Material>(`/student/flow/${nodeId.value}/materials`, fd)
      materials.value.push(created)
      pushToast('材料已上传', '等待辅导员审核', 'success')
    } catch (err) {
      reportError(err, '上传失败')
    } finally {
      uploadingKey.value = ''
    }
  }
  input.click()
}

async function removeMaterial(id: string): Promise<void> {
  if (!window.confirm('删除后需要重新上传，确定删除这份材料吗？')) return
  try {
    await api.del(`/student/flow/materials/${id}`)
    materials.value = materials.value.filter((m) => m.id !== id)
    pushToast('已删除', undefined, 'success')
  } catch (err) {
    reportError(err, '删除失败')
  }
}

async function submit(): Promise<void> {
  attempted.value = true
  if (hasError(formErrors.value)) {
    pushToast('请检查填写内容', firstError(formErrors.value), 'error')
    return
  }
  submitting.value = true
  try {
    const payloadForm: Record<string, string> = { ...form.value }
    if (isDormNode.value && !dormInfo.value?.my_bed) {
      // 后端据此区分「已选床」与「到校后由学校分配」
      payloadForm.dorm_assignment = dormOffline.value ? 'offline' : ''
    }
    await api.post(`/student/flow/${nodeId.value}/submit`, {
      form_data: payloadForm,
      remark: remark.value.trim(),
    })
    pushToast(
      item.value?.need_verify ? '已提交，等待辅导员核验' : '环节已完成',
      item.value?.need_verify ? '核验结果会通过消息通知你' : undefined,
      'success',
    )
    await router.replace('/flow')
  } catch (err) {
    reportError(err, '提交失败')
  } finally {
    submitting.value = false
  }
}

onMounted(load)
</script>

<template>
  <div class="min-h-screen bg-paper pb-28">
    <header class="sticky top-0 z-20 flex items-center gap-2 border-b border-paper-line bg-white/95 px-4 py-3 backdrop-blur">
      <button class="rounded-lg p-1.5 text-ink-800" @click="router.back()">
        <ArrowLeft class="h-5 w-5" />
      </button>
      <div class="min-w-0 flex-1">
        <p class="truncate text-[15px] font-semibold text-ink-900">{{ item?.name || '环节办理' }}</p>
        <p class="text-xs text-muted-500">
          第 {{ item?.order_no }} 步 · {{ NODE_TYPE[item?.node_type || ''] || '' }}
        </p>
      </div>
      <span
        v-if="item"
        class="chip shrink-0"
        :class="{
          'bg-teal-500/12 text-teal-600': ['completed', 'verified'].includes(item.status),
          'bg-amber-50 text-amber-600': item.status === 'submitted',
          'bg-red-50 text-red-500': item.status === 'rejected',
          'bg-brand-50 text-brand-600': item.can_submit,
          'bg-ink-900/[0.05] text-muted-500': item.status === 'pending',
        }"
      >
        {{ PROGRESS[item.status]?.label }}
      </span>
    </header>

    <div v-if="loading" class="space-y-3 p-4">
      <div v-for="i in 4" :key="i" class="skeleton h-24 rounded-2xl" />
    </div>

    <template v-else-if="item">
      <!-- 说明 -->
      <section class="px-4 pt-4">
        <div class="card p-4">
          <p class="text-[12px] leading-relaxed text-muted-600">{{ item.description }}</p>
          <div class="mt-2 flex flex-wrap gap-2 text-xs text-muted-500">
            <span class="chip bg-ink-900/[0.05]">预计 {{ item.estimated_minutes }} 分钟</span>
            <span v-if="item.need_verify" class="chip bg-brand-50 text-brand-600">需辅导员核验</span>
            <span v-if="item.is_required" class="chip bg-ink-900/[0.05]">计入完成度</span>
          </div>

          <button
            v-if="item.checkin_point_name"
            class="mt-3 flex w-full items-center gap-2 rounded-xl bg-brand-50 px-3 py-2.5 text-left"
            @click="router.push('/map')"
          >
            <MapPin class="h-4 w-4 shrink-0 text-brand-500" />
            <div class="min-w-0 flex-1">
              <p class="truncate text-[12px] font-medium text-brand-700">{{ item.checkin_point_name }}</p>
              <p class="text-[10px] text-brand-500/80">点击查看位置与步行路线</p>
            </div>
            <Navigation class="h-4 w-4 shrink-0 text-brand-500" />
          </button>
        </div>
      </section>

      <!-- 宿舍床位：选床是独立页面，必须在这里给出入口，不能让用户只看到备注 -->
      <section v-if="isDormNode" class="mt-4 px-4">
        <div class="card p-4">
          <div class="flex items-start justify-between gap-3">
            <div class="min-w-0">
              <p class="flex items-center gap-1.5 text-[13px] font-semibold text-ink-900">
                <BedDouble class="h-4 w-4 text-brand-500" /> 宿舍床位
              </p>
              <p v-if="dormLoading" class="mt-1 text-[12px] text-muted-500">正在读取床位…</p>
              <p v-else-if="dormInfo?.my_bed" class="mt-1 text-[12px] leading-relaxed text-ink-800">
                已选：{{ dormInfo.my_bed.building_name }} · {{ dormInfo.my_bed.room_no }} 房 ·
                {{ dormInfo.my_bed.bed_no }} 号床
              </p>
              <p
                v-else-if="String(item.form_data?.dorm_assignment || '') === 'offline'"
                class="mt-1 text-[12px] text-ink-800"
              >
                已选择：到校后由学校分配
              </p>
              <p v-else class="mt-1 text-[12px] text-muted-500">尚未选择床位</p>
            </div>
            <button
              class="tap shrink-0 rounded-lg bg-brand-50 px-3 py-1.5 text-[11px] font-medium text-brand-600"
              @click="router.push('/dorm')"
            >
              {{ dormInfo?.my_bed ? '查看/更换' : '去选床' }}
            </button>
          </div>

          <label
            v-if="!done && !dormInfo?.my_bed"
            class="mt-3 flex items-start gap-2 rounded-xl bg-paper-soft p-3"
          >
            <input
              v-model="dormOffline"
              type="checkbox"
              class="mt-0.5 h-4 w-4 accent-brand-500"
              :disabled="done || dormInfo?.locked"
            />
            <span class="text-[11px] leading-relaxed text-muted-600">
              暂不选床，到校后由学校分配（现场由宿管安排）
            </span>
          </label>

          <p v-if="dormInfo?.locked" class="mt-2 text-[11px] leading-relaxed text-amber-600">
            {{ dormInfo.lock_reason || '完成前置环节后可选床，也可勾选到校分配' }}
          </p>
          <p v-else-if="!dormInfo?.my_bed && !done" class="mt-2 text-[11px] leading-relaxed text-muted-400">
            未选床时需要勾选「到校后由学校分配」，否则无法完成本环节。
          </p>
        </div>
      </section>

      <div
        v-if="locked"
        class="mx-4 mt-3 rounded-xl border border-amber-100 bg-amber-50 px-3.5 py-2.5 text-[11px] leading-relaxed text-amber-700"
      >
        该环节尚未解锁，请先完成：{{ item.blocked_by.join('、') }}
      </div>

      <div
        v-else-if="item.reject_reason"
        class="mx-4 mt-3 rounded-xl border border-red-100 bg-red-50 px-3.5 py-2.5 text-[11px] leading-relaxed text-red-600"
      >
        上次提交被驳回：{{ item.reject_reason }}，请修改后重新提交。
      </div>

      <!-- 材料 -->
      <section v-if="item.required_materials.length" class="mt-4 px-4">
        <h2 class="mb-2 flex items-center gap-1.5 text-[13px] font-semibold text-ink-900">
          <FileText class="h-4 w-4 text-brand-500" /> 需上传材料
        </h2>
        <div v-if="materialsError" class="card flex items-center justify-between gap-2 p-3.5">
          <span class="text-[12px] text-red-600">材料列表加载失败，已上传的记录暂不可见</span>
          <button class="text-[12px] text-brand-600 underline" @click="loadMaterials">重试</button>
        </div>
        <div class="space-y-2">
          <div v-for="m in item.required_materials" :key="m.key" class="card p-3.5">
            <div class="flex items-center justify-between gap-2">
              <div class="min-w-0">
                <p class="flex items-center gap-1.5 text-[13px] font-medium text-ink-900">
                  {{ m.label }}
                  <span v-if="m.required" class="text-red-500">*</span>
                </p>
                <p class="mt-0.5 text-xs text-muted-500">
                  {{ m.accept === 'pdf' ? 'PDF 文件' : '照片或截图' }} · 不超过 8MB
                </p>
              </div>
              <button
                class="tap flex items-center gap-1 rounded-lg bg-brand-50 px-2.5 py-1.5 text-[11px] font-medium text-brand-600 disabled:opacity-50"
                :disabled="uploadingKey === m.key || done"
                @click="pickFor(m.key, m.label)"
              >
                <Camera class="h-3.5 w-3.5" />
                {{ uploadingKey === m.key ? '上传中' : uploadedKeys.has(m.key) ? '重新上传' : '拍照上传' }}
              </button>
            </div>

            <div
              v-for="file in materials.filter((x) => x.material_key === m.key)"
              :key="file.id"
              class="mt-2 flex items-center gap-2 rounded-lg bg-paper-soft px-2.5 py-2"
            >
              <ImagePlus class="h-3.5 w-3.5 shrink-0 text-muted-400" />
              <p class="min-w-0 flex-1 truncate text-[11px] text-muted-600">{{ file.file_name }}</p>
              <span
                class="chip shrink-0"
                :class="
                  file.status === 'approved'
                    ? 'bg-emerald-50 text-emerald-600'
                    : file.status === 'rejected'
                      ? 'bg-red-50 text-red-500'
                      : 'bg-amber-50 text-amber-600'
                "
              >
                {{ file.status === 'approved' ? '已通过' : file.status === 'rejected' ? '已驳回' : '待审核' }}
              </span>
              <button
                v-if="file.status !== 'approved' && !done"
                class="shrink-0 rounded p-1 text-muted-400"
                @click="removeMaterial(file.id)"
              >
                <Trash2 class="h-3.5 w-3.5" />
              </button>
            </div>
          </div>
        </div>
      </section>

      <!-- 表单 -->
      <section v-if="item.form_fields.length" class="mt-4 px-4">
        <h2 class="mb-2 text-[13px] font-semibold text-ink-900">填写信息</h2>
        <div class="card space-y-3.5 p-4">
          <label v-for="f in item.form_fields" :key="f.key" class="block">
            <span class="mb-1.5 flex items-baseline gap-1 text-[12px] font-medium text-ink-800">
              {{ f.label }}
              <span v-if="f.required" class="text-red-500">*</span>
            </span>
            <textarea
              v-if="f.type === 'textarea'"
              v-model="form[f.key]"
              rows="3"
              maxlength="1000"
              class="field resize-none"
              :class="visibleError(f.key) ? 'field-error' : ''"
              :placeholder="f.placeholder || `请输入${f.label}`"
              :disabled="done"
              @blur="touchField(f.key)"
            />
            <div v-else-if="f.type === 'radio' && (f.options || []).length" class="flex flex-wrap gap-2">
              <button
                v-for="opt in f.options || []"
                :key="opt"
                type="button"
                class="tap rounded-xl border px-3 py-2 text-[12px]"
                :class="
                  form[f.key] === opt
                    ? 'border-brand-300 bg-brand-50 text-brand-600'
                    : 'border-paper-line bg-white text-muted-500'
                "
                :disabled="done"
                @click="form[f.key] = opt; touchField(f.key)"
              >
                {{ opt }}
              </button>
            </div>
            <input
              v-else
              v-model="form[f.key]"
              :type="f.type === 'phone' ? 'tel' : f.type === 'date' ? 'date' : 'text'"
              class="field"
              :class="visibleError(f.key) ? 'field-error' : ''"
              :aria-invalid="Boolean(visibleError(f.key))"
              :inputmode="f.type === 'phone' ? 'numeric' : undefined"
              :maxlength="f.type === 'phone' ? 20 : f.type === 'date' ? undefined : 200"
              :placeholder="f.type === 'phone' ? '请输入 11 位手机号' : f.placeholder || `请输入${f.label}`"
              :disabled="done"
              @input="f.type === 'phone' ? onPhoneInput(f.key, $event) : undefined"
              @blur="touchField(f.key)"
            />
            <span v-if="visibleError(f.key)" class="mt-1 block text-[11px] text-red-500">
              {{ visibleError(f.key) }}
            </span>
          </label>
        </div>
      </section>

      <!-- 缴费 -->
      <section v-if="item.node_type === 'payment'" class="mt-4 px-4">
        <div class="card overflow-hidden">
          <div class="bg-gradient-to-br from-ink-800 to-ink-950 p-5 text-white">
            <p class="text-[11px] text-white/60">应缴金额</p>
            <p class="num mt-1 text-[30px] font-semibold leading-none">¥ {{ payYuan }}</p>
            <p class="mt-2 text-[11px] text-white/50">
              {{ item.config?.pay_channel || '线上支付' }} ·
              {{ Number(item.config?.fee_item_count || 0) > 1 ? '按专业与宿舍类型分项计费' : '可通过绿色通道申请减免' }}
            </p>
          </div>
          <div v-if="needPay" class="px-4 py-3">
            <button class="btn-primary w-full" :disabled="paying" @click="openPaySheet">
              {{ paying ? '加载中…' : `去缴费 ¥${payYuan}` }}
            </button>
            <p class="mt-2 text-center text-[11px] text-muted-400">
              演示环境使用模拟支付，不产生真实扣款
            </p>
          </div>
          <div v-else class="flex items-center gap-2 px-4 py-3 text-xs text-muted-500">
            <CreditCard class="h-3.5 w-3.5 text-brand-500" />
            {{ done ? '费用已缴纳，无需重复支付' : '该环节无需在线缴费，请按学校通知办理' }}
          </div>
        </div>
      </section>

      <!-- 备注 -->
      <section v-if="!done" class="mt-4 px-4">
        <label class="block">
          <span class="mb-1.5 block text-[12px] font-medium text-ink-800">备注（选填）</span>
          <textarea
            v-model="remark"
            rows="2"
            maxlength="100"
            class="field resize-none"
            placeholder="有特殊情况可在此说明"
          />
          <span class="mt-1 block text-right text-[10.5px] text-muted-400">{{ remark.length }}/100</span>
        </label>
      </section>

      <!-- 已提交 -->
      <section v-if="done" class="mt-4 px-4">
        <div class="card flex items-center gap-3 p-4">
          <div class="grid h-9 w-9 place-items-center rounded-full bg-teal-500/12">
            <Check class="h-4 w-4 text-teal-600" />
          </div>
          <div>
            <p class="text-[13px] font-medium text-ink-900">
              {{ item.status === 'submitted' ? '已提交，等待辅导员核验' : '该环节已完成' }}
            </p>
            <p class="mt-0.5 text-xs text-muted-500">
              {{ item.verified_at ? `核验时间 ${item.verified_at.slice(0, 16).replace('T', ' ')}` : '可在「我的」中查看处理进度' }}
            </p>
          </div>
        </div>
      </section>
    </template>

    <!-- 底部提交：需要在线缴费时由缴费卡片接管，避免出现两个「完成」入口 -->
    <footer
      v-if="item && !done && !locked && !needPay"
      class="fixed bottom-0 left-1/2 z-30 w-full max-w-[480px] -translate-x-1/2 border-t border-paper-line bg-white/95 px-4 py-3 backdrop-blur safe-bottom"
    >
      <button class="btn-primary" :disabled="!canSubmit || submitting" @click="submit">
        <template v-if="submitting">提交中…</template>
        <template v-else-if="missingMaterials.length">
          还需上传 {{ missingMaterials.length }} 份材料
        </template>
        <template v-else-if="hasError(formErrors)">请检查标红的填写项</template>
        <template v-else>{{ item.need_verify ? '提交并等待核验' : '确认完成' }}</template>
      </button>
    </footer>

    <!-- 支付确认：先看清分项与合计，再决定是否支付 -->
    <div
      v-if="showPaySheet"
      class="fixed inset-0 z-50 flex items-end justify-center bg-ink-950/45"
      @click.self="showPaySheet = false"
    >
      <div class="w-full max-w-[480px] rounded-t-2xl bg-white p-5 pb-6">
        <p class="text-[14px] font-semibold text-ink-900">确认缴费</p>
        <p class="mt-0.5 text-[11px] text-muted-500">{{ item?.name }}</p>

        <div class="mt-3 space-y-2">
          <div
            v-for="fee in payQuote?.items || []"
            :key="fee.id"
            class="flex items-center justify-between text-[12.5px]"
          >
            <span class="text-muted-500">
              {{ fee.name }}
              <span v-if="fee.exempt_for_aid" class="tag ml-1 bg-teal-500/10 px-1 py-0 text-[10px] text-teal-600">可减免</span>
            </span>
            <span class="num text-ink-800">¥ {{ fee.amount_yuan }}</span>
          </div>
        </div>

        <div class="mt-3 flex items-center justify-between border-t border-paper-line pt-3">
          <span class="text-[13px] font-medium text-ink-900">合计</span>
          <span class="num text-[20px] font-semibold text-ink-900">
            ¥ {{ payQuote?.amount_yuan || payYuan }}
          </span>
        </div>

        <div class="mt-4 flex gap-2">
          <button
            class="flex-1 rounded-xl border border-paper-line py-2.5 text-[13px] text-ink-800"
            @click="showPaySheet = false"
          >
            取消
          </button>
          <button class="btn-primary flex-1" :disabled="paying" @click="confirmPay">
            {{ paying ? '支付中…' : '确认支付' }}
          </button>
        </div>
        <p class="mt-2 text-center text-[10.5px] text-muted-400">
          演示环境使用模拟支付，不产生真实扣款
        </p>
      </div>
    </div>
  </div>
</template>
