<script setup lang="ts">
/** 绿色通道等申请：填写家庭情况与困难类型，提交后等待审批。 */
import { onMounted, reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ArrowLeft, CheckCircle2, Clock3, XCircle } from 'lucide-vue-next'
import { api } from '@/lib/api'
import { toMobileDigits } from '@/lib/format'
import { pushToast, reportError } from '@/lib/store'
import { firstError, hasError, validateGreenChannel, type FormErrors } from '@/lib/validate'

interface Req {
  id: string
  request_type: string
  type_label: string
  status: string
  form_data: Record<string, unknown>
  review_comment: string
  reviewer_name: string
  created_at: string
}

const router = useRouter()
const list = ref<Req[]>([])
const saving = ref(false)
const form = reactive({
  reason: '',
  difficulty_type: '低保家庭',
  amount: '',
  contact: '',
  note: '',
})

const DIFFICULTIES = ['低保家庭', '建档立卡', '孤儿/事实无人抚养', '残疾学生', '突发变故', '其他']

const fieldErrors = ref<FormErrors>({})

function clearError(key: string): void {
  if (!fieldErrors.value[key]) return
  const next = { ...fieldErrors.value }
  delete next[key]
  fieldErrors.value = next
}

const STATUS_META: Record<string, { label: string; tone: string; icon: typeof Clock3 }> = {
  pending: { label: '待审批', tone: 'bg-amber-50 text-amber-700', icon: Clock3 },
  approved: { label: '已通过', tone: 'bg-teal-50 text-teal-700', icon: CheckCircle2 },
  rejected: { label: '已退回', tone: 'bg-red-50 text-red-600', icon: XCircle },
  cancelled: { label: '已撤销', tone: 'bg-paper-soft text-muted-400', icon: XCircle },
}

async function load(): Promise<void> {
  try {
    const data = await api.get<{ items: Req[] }>('/student/requests')
    list.value = data.items
  } catch (err) {
    console.error('[request] 读取申请失败', err)
  }
}

async function submit(): Promise<void> {
  const problems = validateGreenChannel({
    reason: form.reason,
    amount: form.amount,
    contact: form.contact,
    note: form.note,
  })
  fieldErrors.value = problems
  if (hasError(problems)) {
    pushToast(firstError(problems), '请检查标红的输入项', 'error')
    return
  }
  saving.value = true
  try {
    await api.post('/student/requests', {
      request_type: 'green_channel',
      form_data: {
        困难类型: form.difficulty_type,
        情况说明: form.reason.trim(),
        缓交金额: form.amount || '未填写',
        联系电话: form.contact,
        备注: form.note.trim(),
      },
    })
    pushToast('申请已提交', '资助中心会在 1-2 个工作日内处理', 'success')
    form.reason = ''
    form.amount = ''
    form.note = ''
    fieldErrors.value = {}
    await load()
  } catch (err) {
    reportError(err, '提交失败')
  } finally {
    saving.value = false
  }
}

onMounted(load)
</script>

<template>
  <div class="min-h-screen bg-paper-soft pb-10">
    <header class="flex items-center gap-2 px-4 pt-5">
      <button class="rounded-lg p-1.5 text-muted-500 active:bg-ink-900/5" @click="router.back()">
        <ArrowLeft class="h-[18px] w-[18px]" />
      </button>
      <h1 class="text-[16px] font-semibold text-ink-900">绿色通道申请</h1>
    </header>

    <div class="px-4 pt-3">
      <p class="rounded-xl bg-teal-50 px-3 py-2.5 text-[11.5px] leading-relaxed text-teal-700">
        家庭经济困难新生可申请缓交学费与住宿费，先办理报到入学。审核通过后缴费环节自动解锁。
      </p>

      <!-- 已提交记录 -->
      <section v-if="list.length" class="mt-3 space-y-2">
        <article v-for="item in list" :key="item.id" class="card p-3.5">
          <div class="flex items-center justify-between">
            <p class="text-[12.5px] font-medium text-ink-900">{{ item.type_label }}</p>
            <span class="tag text-[10px]" :class="STATUS_META[item.status]?.tone">
              <component :is="STATUS_META[item.status]?.icon || Clock3" class="mr-1 h-3 w-3" />
              {{ STATUS_META[item.status]?.label || item.status }}
            </span>
          </div>
          <p class="mt-1 text-[11px] leading-relaxed text-muted-500">
            {{ Object.entries(item.form_data || {}).map(([k, v]) => `${k}：${v}`).join(' · ') }}
          </p>
          <p v-if="item.review_comment" class="mt-1.5 rounded-lg bg-amber-50 px-2 py-1.5 text-[10.5px] text-amber-700">
            {{ item.reviewer_name || '审核人' }}：{{ item.review_comment }}
          </p>
        </article>
      </section>

      <div class="card mt-3 space-y-3.5 p-4">
        <h2 class="text-[13px] font-semibold text-ink-900">填写申请</h2>
        <label class="block">
          <span class="mb-1.5 block text-[12px] font-medium text-ink-800">困难类型</span>
          <select v-model="form.difficulty_type" class="field">
            <option v-for="d in DIFFICULTIES" :key="d" :value="d">{{ d }}</option>
          </select>
        </label>
        <label class="block">
          <span class="mb-1.5 block text-[12px] font-medium text-ink-800">情况说明</span>
          <textarea
            v-model="form.reason"
            rows="3"
            maxlength="500"
            class="field resize-none"
            :class="fieldErrors.reason ? 'field-error' : ''"
            :aria-invalid="Boolean(fieldErrors.reason)"
            placeholder="简要说明家庭经济状况，例如主要收入来源、劳动力情况（至少 10 个字）"
            @input="clearError('reason')"
          />
          <span class="mt-1 flex items-start justify-between text-[10.5px]">
            <span v-if="fieldErrors.reason" class="text-red-500">{{ fieldErrors.reason }}</span>
            <span v-else class="text-muted-400">至少 10 个字，最多 500 字</span>
            <span class="num shrink-0 text-muted-400">{{ form.reason.length }}/500</span>
          </span>
        </label>
        <div class="grid grid-cols-2 gap-3">
          <label class="block">
            <span class="mb-1.5 block text-[12px] font-medium text-ink-800">缓交金额（元）</span>
            <input
              v-model="form.amount"
              inputmode="decimal"
              maxlength="10"
              class="field num"
              :class="fieldErrors.amount ? 'field-error' : ''"
              placeholder="如 6800"
              @input="clearError('amount')"
            />
            <span v-if="fieldErrors.amount" class="mt-1 block text-[11px] text-red-500">{{ fieldErrors.amount }}</span>
          </label>
          <label class="block">
            <span class="mb-1.5 block text-[12px] font-medium text-ink-800">联系电话</span>
            <input
              v-model="form.contact"
              inputmode="tel"
              maxlength="20"
              class="field num"
              :class="fieldErrors.contact ? 'field-error' : ''"
              :aria-invalid="Boolean(fieldErrors.contact)"
              placeholder="本人 11 位手机号"
              @input="form.contact = toMobileDigits(($event.target as HTMLInputElement).value); clearError('contact')"
            />
            <span v-if="fieldErrors.contact" class="mt-1 block text-[11px] text-red-500">{{ fieldErrors.contact }}</span>
          </label>
        </div>
        <label class="block">
          <span class="mb-1.5 block text-[12px] font-medium text-ink-800">备注</span>
          <input
            v-model="form.note"
            class="field"
            maxlength="100"
            :class="fieldErrors.note ? 'field-error' : ''"
            placeholder="已办理助学贷款等补充说明"
            @input="clearError('note')"
          />
          <span v-if="fieldErrors.note" class="mt-1 block text-[11px] text-red-500">{{ fieldErrors.note }}</span>
        </label>

        <button class="btn-primary" :disabled="saving" @click="submit">
          {{ saving ? '提交中…' : '提交申请' }}
        </button>
        <p class="text-center text-[11.5px] text-muted-500">
          提交即表示同意学校为资助评审使用上述信息
        </p>
      </div>
    </div>
  </div>
</template>
