<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import UiModal from '@/components/ui/UiModal.vue'
import UiButton from '@/components/ui/UiButton.vue'
import UiField from '@/components/ui/UiField.vue'
import { validateField, validateFields } from '@/lib/validation'
import { isBlank } from '@shared/validation'
import type { FieldSpec } from '@/lib/types'

const props = withDefaults(
  defineProps<{
    modelValue: boolean
    title: string
    subtitle?: string
    fields: FieldSpec[]
    initial?: Record<string, unknown> | null
    submitting?: boolean
    submitText?: string
    width?: 'sm' | 'md' | 'lg' | 'xl'
    /** 后端 422 返回的字段错误：key 与 field.key 对齐 */
    serverErrors?: Record<string, string>
    /** 跨字段校验（如结束日期不能早于开始日期），返回 key → 提示 */
    crossValidate?: (form: Record<string, unknown>) => Record<string, string>
  }>(),
  { submitText: '保存', width: 'md', submitting: false, serverErrors: () => ({}) },
)

const emit = defineEmits<{
  'update:modelValue': [value: boolean]
  submit: [payload: Record<string, unknown>]
}>()

const form = ref<Record<string, unknown>>({})
const errors = ref<Record<string, string>>({})
/** 提交过一次后开始实时校验，用户边改边看到红字消失 */
const attempted = ref(false)
const touched = ref<Record<string, boolean>>({})

watch(
  () => [props.modelValue, props.initial] as const,
  ([open]) => {
    if (!open) return
    const base: Record<string, unknown> = {}
    props.fields.forEach((f) => {
      base[f.key] = f.type === 'switch' ? false : f.type === 'tags' ? [] : f.type === 'number' ? null : ''
    })
    form.value = { ...base, ...(props.initial || {}) }
    errors.value = {}
    touched.value = {}
    attempted.value = false
  },
  { immediate: true },
)

function collectErrors(): Record<string, string> {
  return {
    ...validateFields(props.fields, form.value),
    ...(props.crossValidate?.(form.value) || {}),
  }
}

function validate(): boolean {
  const next = collectErrors()
  errors.value = next
  attempted.value = true
  return Object.keys(next).length === 0
}

/** 失焦即校验单个字段；已提交过的表单随输入实时复检 */
function onFieldBlur(field: FieldSpec): void {
  touched.value[field.key] = true
  const problem = validateField(field, form.value[field.key])
  if (!problem) {
    const rest = { ...errors.value }
    delete rest[field.key]
    errors.value = rest
    return
  }
  // 还没提交过时，只提示「填了但填错」，不在空表单上来就满屏红字
  if (!attempted.value && isBlank(form.value[field.key])) return
  errors.value = { ...errors.value, [field.key]: problem }
}

watch(
  form,
  () => {
    if (!attempted.value) return
    const next = collectErrors()
    // 只保留用户已经碰过的字段，避免一打开就满屏红字
    const merged: Record<string, string> = {}
    Object.entries(next).forEach(([key, msg]) => {
      if (touched.value[key] || errors.value[key]) merged[key] = msg
    })
    errors.value = merged
  },
  { deep: true },
)

const normalFields = computed(() => props.fields.filter((f) => !f.advanced))
const advancedFields = computed(() => props.fields.filter((f) => f.advanced))

const serverSummary = computed(() => {
  const keys = Object.keys(props.serverErrors || {})
  if (!keys.length) return ''
  const labels = keys.map((key) => props.fields.find((f) => f.key === key)?.label || key)
  return `请检查：${labels.slice(0, 4).join('、')}${labels.length > 4 ? ' 等' : ''}`
})

const advancedHasError = computed(() =>
  advancedFields.value.some((f) => Boolean(errors.value[f.key] || props.serverErrors?.[f.key])),
)

function errorOf(key: string): string | undefined {
  return errors.value[key] || props.serverErrors?.[key]
}

/** 提交被拦下时给一句总述，长表单里不容易找不到出错的地方 */
const clientSummary = computed(() => {
  if (!attempted.value) return ''
  const keys = Object.keys(errors.value)
  if (!keys.length) return ''
  return `有 ${keys.length} 项需要检查：${errors.value[keys[0]]}`
})

function submit(): void {
  if (!validate()) return
  emit('submit', { ...form.value })
}
</script>

<template>
  <UiModal
    :model-value="modelValue"
    :title="title"
    :subtitle="subtitle"
    :width="width"
    @update:model-value="emit('update:modelValue', $event)"
  >
    <form class="grid grid-cols-12 gap-4" @submit.prevent="submit">
      <p
        v-if="serverSummary"
        class="col-span-12 rounded-lg bg-red-50 px-3 py-2 text-[12px] leading-relaxed text-red-600"
      >
        {{ serverSummary }}
      </p>
      <p
        v-else-if="clientSummary"
        class="col-span-12 rounded-lg bg-red-50 px-3 py-2 text-[12px] leading-relaxed text-red-600"
      >
        {{ clientSummary }}
      </p>
      <div
        v-for="field in normalFields"
        :key="field.key"
        :class="field.span === 12 ? 'col-span-12' : field.span === 6 ? 'col-span-12 sm:col-span-6' : field.span === 4 ? 'col-span-12 sm:col-span-4' : 'col-span-12 sm:col-span-6'"
      >
        <UiField
          v-model="form[field.key]"
          :field="field"
          :error="errorOf(field.key)"
          @blur="onFieldBlur(field)"
        />
      </div>

      <details
        v-if="advancedFields.length"
        :open="advancedHasError || undefined"
        class="col-span-12 rounded-xl border border-paper-line bg-paper-soft/40 px-3.5 py-3"
      >
        <summary class="cursor-pointer text-[12.5px] font-medium text-slateish-600">
          高级设置（信息中心填写，不确定请保持默认）
        </summary>
        <div class="mt-3 grid grid-cols-12 gap-4">
          <div
            v-for="field in advancedFields"
            :key="field.key"
            :class="field.span === 12 ? 'col-span-12' : field.span === 6 ? 'col-span-12 sm:col-span-6' : field.span === 4 ? 'col-span-12 sm:col-span-4' : 'col-span-12 sm:col-span-6'"
          >
            <UiField
              v-model="form[field.key]"
              :field="field"
              :error="errorOf(field.key)"
              @blur="onFieldBlur(field)"
            />
          </div>
        </div>
      </details>
    </form>

    <template #footer>
      <UiButton variant="ghost" @click="emit('update:modelValue', false)">取消</UiButton>
      <UiButton :loading="submitting" @click="submit">{{ submitText }}</UiButton>
    </template>
  </UiModal>
</template>
